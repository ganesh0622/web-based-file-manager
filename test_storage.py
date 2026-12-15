"""Upgrade and recovery tests using disposable folders only."""

import base64
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from uuid import uuid4

import storage

temp = TemporaryDirectory()
root = Path(temp.name)
path = root / "files.sqlite3"
folder = root / "Custom storage"
os.environ["FOLIO_DB"] = str(path)
os.environ["FOLIO_STORAGE"] = str(folder)
os.environ.pop("FOLIO_TRANSFER_URL", None)


def fixture(db):
    db.executescript("""
    CREATE TABLE users(id INTEGER PRIMARY KEY,login TEXT UNIQUE, display TEXT,password TEXT,revision INTEGER DEFAULT 0,records TEXT,sid TEXT);
    CREATE TABLE blobs(owner INTEGER,key TEXT,data BLOB NOT NULL,PRIMARY KEY(owner,key));
    """)
    db.execute(
        "INSERT INTO users(login,records,sid) VALUES (?,?,?)",
        ("owner", json.dumps(records), "test"),
    )
    db.execute("INSERT INTO blobs VALUES(1,'legacy',?)", (b"hello",))


first, copy, third = [str(uuid4()) for _ in range(3)]


def item(key):
    return dict(
        id=key,
        name="photo.jpg",
        parentId=None,
        time=10,
        star=False,
        deleted=False,
        file=dict(type="image/jpeg", size=5, key="legacy"),
    )


records = {key: item(key) for key in (first, copy, third)}
records[copy]["deleted"] = True
records[third]["file"] = dict(
    type="image/jpeg", data=base64.b64encode(b"world").decode()
)
with sqlite3.connect(path) as db:
    fixture(db)

# Import runs the same startup path used by the launcher.
from serve import app, DB, STORAGE_ROOT

assert STORAGE_ROOT == folder
(backup,) = (root / "Backups").glob("*.sqlite3")
with sqlite3.connect(backup) as db:
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.execute("SELECT data FROM blobs").fetchone()[0] == b"hello"
    assert json.loads(db.execute("SELECT records FROM users").fetchone()[0]) == records
os.environ.pop("FOLIO_STORAGE")
with sqlite3.connect(DB) as db:
    assert storage.migrate(db, root / "other") == folder
    assert db.execute("SELECT count(*) FROM file_index").fetchone()[0] == 2
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='blobs'").fetchone()

with app.test_client() as client:
    assert client.get("/content/" + first).status_code == 401
    with client.session_transaction() as session:
        session["sid"] = "test"

    def state():
        return client.get("/state").json

    def change(action, rows):
        return client.post(
            "/change",
            headers={"X-Folio": "1"},
            json=dict(
                action=action, login="owner", revision=state()["revision"], records=rows
            ),
        )

    data = state()
    assert data["used"] == 15
    a, b, c = [Path(x["diskPath"]) for x in data["items"]]
    assert a == b and a != c and a.parent.name == "Images"
    assert a.read_bytes() == b"hello" and c.read_bytes() == b"world"
    assert client.get("/content/" + first).data == b"hello"
    assert change("remove", [{"id": copy}]).status_code == 200 and a.exists()
    assert change("save", [dict(records[third], parentId="missing")]).status_code == 400
    assert len(list(a.parent.iterdir())) == 2
    assert change("save", [dict(records[third], id=first)]).status_code == 200
    assert not a.exists() and c.exists()
    assert client.get("/content/" + first).data == b"world"
    c.write_bytes(b"other")
    assert client.get("/content/" + third).status_code == 503

# A conversion error must leave legacy data and unrelated files intact.
failed = root / "failed"
os.environ["FOLIO_STORAGE"] = str(failed)
with sqlite3.connect(":memory:") as db:
    fixture(db)
    db.execute(
        "UPDATE users SET records=?",
        (json.dumps({third: records[third], first: records[first]}),),
    )
    db.execute("UPDATE blobs SET data=?", (b"incomplete",))
    db.commit()
    try:
        storage.migrate(db, failed)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Invalid migration should fail")
    assert db.execute("SELECT data FROM blobs").fetchone()[0] == b"incomplete"
    assert not any(p.is_file() for p in failed.rglob("*"))
print("Upgrade, backup, reference tracking, rollback and integrity checks passed")
