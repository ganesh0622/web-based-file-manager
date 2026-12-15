"""Immutable local files with a SQLite index. Paths never come from API clients."""

import base64
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3

CATEGORIES = ("Incoming", "Documents", "Images", "Videos", "Music", "Archives", "Other")
EXTENSIONS = {
    "Images": "png jpg jpeg gif webp bmp heic avif tiff",
    "Videos": "mp4 mov mkv webm avi m4v",
    "Music": "mp3 wav flac ogg opus m4a aac",
    "Documents": "txt md pdf csv doc docx rtf odt xls xlsx ppt pptx json",
    "Archives": "zip rar gz tar 7z",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def backup_legacy(path):
    """Take a consistent, separate pre-upgrade snapshot before schema changes."""
    if not path.is_file():
        return
    with sqlite3.connect(path) as source:
        tables = {
            r[0]
            for r in source.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "users" not in tables or "file_index" in tables:
            return
        directory = path.parent / "Backups"
        directory.mkdir(mode=0o700, exist_ok=True)
        snapshot = directory / ("before-011-" + secrets.token_hex(6) + ".sqlite3")
        with sqlite3.connect(snapshot) as dest:
            source.backup(dest)
            if dest.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("Pre-upgrade database check failed")
        print("Pre-upgrade backup:", snapshot)


class Storage:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.created = []
        self.retired = []

    def folder(self, uid):
        return self.root / f"Account-{int(uid)}"

    def prepare(self, uid):
        if not self.root.is_dir() or self.root.resolve() != self.root:
            raise OSError("Storage drive unavailable")
        for category in CATEGORIES:
            self.path(uid, category).mkdir(mode=0o700, parents=True, exist_ok=True)

    def path(self, uid, relative):
        target = self.folder(uid) / relative
        if (
            target.resolve() != target
            or not target.is_relative_to(self.folder(uid))
            or ".." in target.parts
        ):
            raise OSError("Unsafe storage path")
        return target

    def write(self, db, uid, data, mime, name, incoming=False):
        key = secrets.token_hex(20)
        stem, dot, ext = name.rpartition(".")
        ext = ext.lower() if dot else ""
        category = next(
            (c for c, types in EXTENSIONS.items() if ext in types.split()), "Other"
        )
        if category == "Other":
            stem, ext = name, "bin"
        stem = re.sub(r"[^\w .()-]", "_", stem)[:64].strip(" .") or "file"
        relative = f"{'Incoming' if incoming else category}/{stem}-{key[:12]}.{ext}"
        target = self.path(uid, relative)
        if not self.root.is_dir():
            raise OSError("Storage drive unavailable")
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with target.open("xb") as output:
            self.created.append(target)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        checksum = digest(data)
        if digest(target.read_bytes()) != checksum:
            raise OSError("File verification failed")
        db.execute(
            "INSERT INTO file_index VALUES(?,?,?,?)", (uid, key, relative, checksum)
        )
        return {"key": key, "type": mime, "size": len(data)}

    def read(self, db, uid, info):
        row = db.execute(
            "SELECT relative,checksum FROM file_index WHERE owner=? AND key=?",
            (uid, info["key"]),
        ).fetchone()
        if not row:
            raise OSError("Missing file index entry")
        data = self.path(uid, row[0]).read_bytes()
        if len(data) != info["size"] or digest(data) != row[1]:
            raise OSError("Stored file changed")
        return data

    def release(self, db, uid, records):
        live = {x["file"]["key"] for x in records.values() if x["file"]}
        for key, relative, checksum in db.execute(
            "SELECT key,relative,checksum FROM file_index WHERE owner=?", (uid,)
        ).fetchall():
            if key not in live:
                self.retired.append((self.path(uid, relative), checksum))
                db.execute("DELETE FROM file_index WHERE owner=? AND key=?", (uid, key))

    def finish(self, committed):
        # Never remove an earlier version until SQLite has committed the new one.
        targets = self.retired if committed else [(p, None) for p in self.created]
        for path, checksum in targets:
            try:
                if path.resolve() == path and (
                    not checksum or digest(path.read_bytes()) == checksum
                ):
                    path.unlink(missing_ok=True)
            except OSError:
                logging.warning("Storage cleanup deferred for %s", path)
        self.created.clear()
        self.retired.clear()


def migrate(db, default_root):
    """Convert old inline and BLOB records, retaining shared references and trash."""
    db.execute("BEGIN IMMEDIATE")
    db.execute("CREATE TABLE IF NOT EXISTS storage_config(root TEXT NOT NULL)")
    current = db.execute("SELECT root FROM storage_config").fetchone()
    configured = os.environ.get("FOLIO_STORAGE")
    if configured and not Path(configured).is_absolute():
        raise ValueError("FOLIO_STORAGE must be an absolute path")
    store = Storage(configured or (current[0] if current else default_root))
    try:
        if current:
            if Path(current[0]) != store.root or not store.root.is_dir():
                raise RuntimeError(
                    f"Reconnect the original Folio storage folder at {current[0]}"
                )
        else:
            store.root.mkdir(mode=0o700, parents=True, exist_ok=True)
            db.execute("INSERT INTO storage_config VALUES(?)", (str(store.root),))
        db.execute(
            "CREATE TABLE IF NOT EXISTS file_index(owner INTEGER,key TEXT,relative TEXT,checksum TEXT, PRIMARY KEY(owner,key), UNIQUE(owner,relative))"
        )
        has_blobs = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='blobs'"
        ).fetchone()
        if has_blobs or not current:
            for uid, raw in db.execute("SELECT id,records FROM users").fetchall():
                records = json.loads(raw)
                converted = {}
                for x in records.values():
                    f = x.get("file")
                    if not f:
                        continue
                    if "data" in f:
                        data = base64.b64decode(f["data"], validate=True)
                    else:
                        key = f["key"]
                        if key in converted:
                            x["file"] = converted[key]
                            continue
                        row = db.execute(
                            "SELECT data FROM blobs WHERE owner=? AND key=?", (uid, key)
                        ).fetchone()
                        if not row or len(row[0]) != f["size"]:
                            raise RuntimeError(
                                "Legacy file missing or incomplete. Upgrade cancelled."
                            )
                        data = row[0]
                    x["file"] = store.write(db, uid, data, f["type"], x["name"])
                    if "key" in f:
                        converted[f["key"]] = x["file"]
                db.execute(
                    "UPDATE users SET records=?,revision=revision+1 WHERE id=?",
                    (json.dumps(records), uid),
                )
            if has_blobs:
                db.execute("PRAGMA secure_delete=ON")
                db.execute("DROP TABLE blobs")
        db.commit()
    except BaseException:
        db.rollback()
        store.finish(False)
        raise
    store.finish(True)
    return store.root
