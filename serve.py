"""Folio local server. Run with python serve.py."""

import base64, hashlib, io, zipfile, zlib
from flask import send_file
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
import webbrowser

from flask import Flask, abort, g, request, jsonify, send_from_directory, session
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.serving import make_server, WSGIRequestHandler


class LocalHandler(WSGIRequestHandler):
    def log_request(self, *args, **kwargs):
        # Keep bearer links out of the terminal history.
        if not self.path.startswith("/download/"):
            super().log_request(*args, **kwargs)


ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("FOLIO_DB", Path.home() / ".folio" / "files.sqlite3"))
DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
LIMIT = 1024**3
app = Flask(__name__, static_folder=None)
app.config.update(
    SECRET_KEY=secrets.token_hex(32),
    MAX_CONTENT_LENGTH=48 * 1024 * 1024,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_NAME="folio_session",
    TRUSTED_HOSTS=["localhost", "127.0.0.1"],
)
with sqlite3.connect(DB) as conn:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS history(owner INTEGER, stamp INTEGER, event TEXT);
    CREATE TABLE IF NOT EXISTS links(owner INTEGER, item TEXT, digest TEXT UNIQUE, expires REAL);
    CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, login TEXT UNIQUE, display TEXT, password TEXT,
    revision INTEGER DEFAULT 0, records TEXT DEFAULT '{}', sid TEXT);
    """)


def fail(message, status=400):
    abort(status, description=message)


@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(403)
@app.errorhandler(409)
@app.errorhandler(413)
def error(e):
    return jsonify(error=e.description), e.code


@app.before_request
def before():
    if request.method == "POST" and (
        not request.is_json or request.headers.get("X-Folio") != "1"
    ):
        fail("Invalid request", 403)
    g.db = sqlite3.connect(DB, timeout=10)
    g.db.row_factory = sqlite3.Row
    if request.method == "POST":
        g.db.execute("BEGIN IMMEDIATE")
    g.user = g.db.execute(
        "SELECT * FROM users WHERE sid=?", (session.get("sid"),)
    ).fetchone()


@app.teardown_request
def end(exc):
    if "db" in g:
        g.db.close()


@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' blob:; media-src blob:; frame-src blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"
    )
    return response


@app.get("/")
@app.get("/<name>")
def assets(name="index.html"):
    if name not in {"index.html", "app.js", "fflate.js", "style.css", "folder.svg"}:
        abort(404)
    return send_from_directory(ROOT, name)


def need_user():
    if not g.user:
        fail("Please sign in again", 401)


def password(value):
    if not isinstance(value, str) or not 8 <= len(value) <= 128:
        fail("Use 8 to 128 characters")
    return generate_password_hash(value, method="pbkdf2:sha256:1000000")


@app.post("/auth/<mode>")
def auth(mode):
    data = request.get_json()
    if mode == "logout":
        g.db.execute("UPDATE users SET sid=NULL WHERE sid=?", (session.get("sid"),))
        session.clear()
    elif mode == "profile":
        need_user()
        display = data["display"].strip()
        if not 1 <= len(display) <= 40:
            fail("Enter a display name up to 40 characters")
        g.db.execute("UPDATE users SET display=? WHERE id=?", (display, g.user["id"]))
    else:
        login = data["login"].strip().lower()
        if not 1 <= len(login) <= 40:
            fail("Enter a username up to 40 characters")
        user = g.db.execute("SELECT * FROM users WHERE login=?", (login,)).fetchone()
        if mode == "register":
            if user:
                fail("Username already taken")
            g.db.execute(
                "INSERT INTO users(login,display,password) VALUES (?,?,?)",
                (login, login, password(data["password"])),
            )
        elif (
            mode != "login"
            or not user
            or not check_password_hash(user["password"], data["password"])
        ):
            fail("Incorrect username or password")
        session.clear()
        session["sid"] = secrets.token_urlsafe()
        g.db.execute("UPDATE users SET sid=? WHERE login=?", (session["sid"], login))
    g.db.commit()
    return jsonify(ok=True)


def chain(records, x):
    seen = set()
    while x["parentId"] is not None:
        pid = x["parentId"]
        if pid in seen or pid not in records or len(seen) >= 48:
            fail("Invalid folder or too many levels")
        seen.add(pid)
        x = records[pid]
        if x["file"] is not None:
            fail("Invalid destination")
        yield x


def locked(x):
    return bool(x.get("hash") and x["id"] not in session.get("opened", []))


def hidden(records, x):
    return any(locked(a) for a in chain(records, x))


def store_blob(db, owner, data, mime):
    key = secrets.token_hex(20)
    db.execute("INSERT INTO blobs VALUES(?,?,?)", (owner, key, data))
    return {"key": key, "type": mime, "size": len(data)}


def migrate(db):
    """Upgrade legacy inline data atomically, including trash and locked folders."""
    db.execute("BEGIN IMMEDIATE")
    db.execute(
        "CREATE TABLE IF NOT EXISTS blobs(owner INTEGER, key TEXT, data BLOB NOT NULL, PRIMARY KEY(owner,key))"
    )
    for uid, raw in db.execute("SELECT id,records FROM users").fetchall():
        records = json.loads(raw)
        changed = False
        for x in records.values():
            f = x.get("file")
            if f and "data" in f:
                x["file"] = store_blob(
                    db, uid, base64.b64decode(f["data"], validate=True), f["type"]
                )
                changed = True
        if changed:
            db.execute(
                "UPDATE users SET records=?, revision=revision+1 WHERE id=?",
                (json.dumps(records), uid),
            )
    db.commit()


def contents(owner, x):
    row = g.db.execute(
        "SELECT data FROM blobs WHERE owner=? AND key=?", (owner, x["file"]["key"])
    ).fetchone()
    if not row:
        abort(404)
    return row[0]


@app.get("/content/<item>")
def content(item):
    need_user()
    records = json.loads(g.user["records"])
    x = records.get(item)
    if not x or not x["file"] or hidden(records, x):
        abort(404)
    return send_file(
        io.BytesIO(contents(g.user["id"], x)),
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=x["name"],
    )


with sqlite3.connect(DB) as db:
    migrate(db)


def usage(records):
    return sum(x["file"]["size"] for x in records.values() if x["file"])


@app.get("/state")
def state():
    need_user()
    records = json.loads(g.user["records"])
    shared_ids = {
        row["item"]
        for row in g.db.execute(
            "SELECT item FROM links WHERE owner=? AND expires>?",
            (g.user["id"], time.time()),
        )
    }
    visible = []
    for x in records.values():
        if not hidden(records, x):
            visible.append(
                dict(
                    {k: v for k, v in x.items() if k != "hash"},
                    shared=x["id"] in shared_ids,
                    protected=bool(x.get("hash")),
                    locked=locked(x),
                )
            )
    return jsonify(
        items=visible,
        display=g.user["display"],
        login=g.user["login"],
        revision=g.user["revision"],
        used=usage(records),
        limit=LIMIT,
    )


def validate(raw, records):
    try:
        x = {k: raw[k] for k in ("id", "name", "file", "time", "parentId")}
        if not isinstance(x["id"], str) or len(x["id"]) != 36:
            fail("Invalid ID")
        if not isinstance(x["time"], int) or abs(x["time"]) > 10**15:
            fail("Invalid date")
        if x["parentId"] is not None and not isinstance(x["parentId"], str):
            fail("Invalid folder")
        name = x["name"]
        if (
            not isinstance(name, str)
            or not 1 <= len(name) <= 255
            or name in (".", "..")
            or any(c in name for c in "/\\\0\r\n")
        ):
            fail("Invalid name")
        x.update(star=bool(raw.get("star")), deleted=bool(raw.get("deleted")))
        f = x["file"]
        if f is not None:

            if not isinstance(f["type"], str) or len(f["type"]) > 128:
                fail("Invalid type")
            if "data" in f:
                data = base64.b64decode(f["data"], validate=True)
                if len(data) > 32 * 1024**2:
                    fail("32 MiB file limit")
                x["file"] = store_blob(g.db, g.user["id"], data, f["type"])
            else:
                src = records.get(f["source"])
                if not src or not src["file"] or hidden(records, src):
                    fail("Source unavailable", 403)
                x["file"] = src["file"]
        return x
    except (KeyError, ValueError, TypeError):
        fail("Invalid file data")


@app.post("/change")
def change():
    need_user()
    data = request.get_json()
    if (
        data.get("login") != g.user["login"]
        or data.get("revision") != g.user["revision"]
    ):
        fail("Workspace changed. Reload and retry.", 409)
    records = json.loads(g.user["records"])
    action = data["action"]
    if action in ("protect", "unlock", "lock", "unprotect"):
        x = records.get(data["id"])
        if not x or x["file"] or hidden(records, x):
            fail("Folder unavailable", 403)
        opened = set(session.get("opened", []))
        if action == "protect" and not x.get("hash"):
            x["hash"] = password(data["password"])
        elif action == "unlock" and x.get("hash"):
            if not check_password_hash(x["hash"], data["password"]):
                fail("Incorrect folder password", 403)
            if len(opened) >= 40:
                fail("Lock another folder first")
            opened.add(x["id"])
        elif action == "lock":
            opened.clear()
        elif action == "unprotect" and not locked(x):
            x.pop("hash", None)
            opened.discard(x["id"])
        else:
            fail("Invalid lock action")
        session["opened"] = list(opened)
        # Invalidate previous session cookies after changing folder permissions.
        session["sid"] = secrets.token_urlsafe()
        g.db.execute(
            "UPDATE users SET sid=? WHERE id=?", (session["sid"], g.user["id"])
        )
    elif action in ("save", "remove"):
        events = set()
        for raw in data["records"]:
            old = records.get(raw["id"])
            if old and (locked(old) or hidden(records, old)):
                fail("Unlock the folder first", 403)
            if action == "remove":
                if not old:
                    fail("Missing item")
                # Validate deletion as a set below.
                continue
            x = validate(raw, records)
            if old and bool(old["file"]) != bool(x["file"]):
                fail("Item type cannot change")
            if old and old.get("hash"):
                x["hash"] = old["hash"]
            if not old:
                events.add("Added files" if x["file"] else "Created folders")
            elif x["deleted"] != old["deleted"]:
                events.add("Moved to trash" if x["deleted"] else "Restored from trash")
            elif x["parentId"] != old["parentId"]:
                events.add("Moved items")
            elif x["name"] != old["name"]:
                events.add("Renamed")
            elif x["star"] != old["star"]:
                events.add("Starred" if x["star"] else "Unstarred")
            else:
                events.add("Saved edits")
            records[x["id"]] = x
            if hidden(records, x):
                fail("Unlock the folder first", 403)
        if action == "remove":
            for raw in data["records"]:
                records.pop(raw["id"], None)
        if len(records) > 1500 or usage(records) > LIMIT:
            fail("Storage limit reached (1 GiB or 1,500 items)")
        for x in records.values():
            list(chain(records, x))
    else:
        fail("Unknown operation")
    for link in g.db.execute(
        "SELECT item FROM links WHERE owner=?", (g.user["id"],)
    ).fetchall():
        if not shareable(records, records.get(link["item"])):
            g.db.execute(
                "DELETE FROM links WHERE owner=? AND item=?",
                (g.user["id"], link["item"]),
            )
    if action in ("save", "remove"):
        count = len(data["records"])
        if count:
            label = (
                "Permanently deleted"
                if action == "remove"
                else ", ".join(sorted(events))
            )
            log_event(f"{label} · {count} total")
    else:
        log_event(
            {
                "unlock": "Unlocked folder",
                "protect": "Protected folder",
                "lock": "Locked folders",
                "unprotect": "Removed folder password",
            }[action]
        )
    live = {x["file"]["key"] for x in records.values() if x["file"]}
    obsolete = [
        (g.user["id"], r[0])
        for r in g.db.execute("SELECT key FROM blobs WHERE owner=?", (g.user["id"],))
        if r[0] not in live
    ]
    g.db.executemany("DELETE FROM blobs WHERE owner=? AND key=?", obsolete)
    g.db.execute(
        "UPDATE users SET records=?,revision=revision+1 WHERE id=?",
        (json.dumps(records), g.user["id"]),
    )
    g.db.commit()
    return jsonify(ok=True)


def log_event(text):
    uid = g.user["id"]
    g.db.execute("INSERT INTO history VALUES(?,?,?)", (uid, int(time.time()), text))
    g.db.execute(
        "DELETE FROM history WHERE owner=? AND rowid NOT IN (SELECT rowid FROM history WHERE owner=? ORDER BY rowid DESC LIMIT 100)",
        (uid, uid),
    )


@app.get("/activity")
def activity():
    need_user()
    return jsonify(
        [
            dict(row)
            for row in g.db.execute(
                "SELECT stamp,event FROM history WHERE owner=? ORDER BY rowid DESC LIMIT 100",
                (g.user["id"],),
            )
        ]
    )


def shareable(records, x):
    return (
        x
        and x["file"]
        and not x.get("deleted")
        and not any(a.get("deleted") or a.get("hash") for a in chain(records, x))
    )


@app.post("/share")
def share():
    need_user()
    data = request.get_json()
    uid = g.user["id"]
    records = json.loads(g.user["records"])
    x = records.get(data["id"])
    if not shareable(records, x):
        fail("Only active files outside protected folders can be shared")
    g.db.execute("DELETE FROM links WHERE owner=? AND item=?", (uid, x["id"]))
    token = None
    if not data.get("revoke"):
        token = secrets.token_urlsafe(32)
        g.db.execute(
            "INSERT INTO links VALUES(?,?,?,?)",
            (
                uid,
                x["id"],
                hashlib.sha256(token.encode()).hexdigest(),
                time.time() + 86400,
            ),
        )
    log_event("Created a 24-hour download link" if token else "Revoked download link")
    g.db.commit()
    return jsonify(token=token)


@app.get("/download/<token>")
def shared(token):
    row = g.db.execute(
        "SELECT owner,item,records FROM links JOIN users ON users.id=links.owner WHERE digest=? AND expires>?",
        (hashlib.sha256(token.encode()).hexdigest(), time.time()),
    ).fetchone()
    if not row:
        abort(404)
    records = json.loads(row["records"])
    x = records.get(row["item"])
    if not shareable(records, x):
        abort(404)
    return send_file(
        io.BytesIO(contents(row["owner"], x)),
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=x["name"],
    )


@app.post("/extract")
def extract():
    need_user()
    records = json.loads(g.user["records"])
    x = records.get(request.json["id"])
    if not x or not x["file"] or hidden(records, x):
        fail("File unavailable", 403)
    try:
        archive = zipfile.ZipFile(io.BytesIO(contents(g.user["id"], x)))
        files = archive.infolist()
        if len(files) > 300 or sum(f.file_size for f in files) > 20 * 1024 * 1024:
            fail("ZIP exceeds extraction limits")
        result = []
        for f in files:
            parts = f.filename.rstrip("/").split("/")
            if (
                f.compress_type not in (0, 8)
                or len(parts) > 24
                or "\\" in f.filename
                or any(p in ("", ".", "..") for p in parts)
            ):
                fail("Unsupported ZIP entry")
            result.append([f.filename, base64.b64encode(archive.read(f)).decode()])
        return jsonify(result)
    except (zipfile.BadZipFile, RuntimeError, ValueError, EOFError, zlib.error):
        fail("Cannot read this ZIP archive")


if __name__ == "__main__":
    server = make_server("127.0.0.1", 8000, app, request_handler=LocalHandler)
    print("Open http://localhost:8000 and press Ctrl+C here to stop.")
    webbrowser.open("http://localhost:8000/")
    server.serve_forever()
