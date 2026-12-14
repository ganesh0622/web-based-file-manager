import base64
import json
import os
import sqlite3
from tempfile import TemporaryDirectory

temp = TemporaryDirectory()
os.environ["FOLIO_DB"] = temp.name + "/test.sqlite3"
from serve import DB, app, migrate

with sqlite3.connect(DB) as db:
    raw = {
        "sample": {
            "id": "sample",
            "name": "sample.txt",
            "parentId": None,
            "file": {"type": "text/plain", "data": base64.b64encode(b"hello").decode()},
        }
    }
    db.execute(
        "INSERT INTO users(login,sid,records) VALUES (?,?,?)",
        ("owner", "test", json.dumps(raw)),
    )
    db.commit()
    migrate(db)
    migrate(db)
    assert db.execute("SELECT count(*) FROM blobs").fetchone()[0] == 1
with app.test_client() as client:
    assert client.get("/content/sample").status_code == 401
    with client.session_transaction() as session:
        session["sid"] = "test"
    state = client.get("/state").json
    assert state["used"] == 5 and "data" not in state["items"][0]["file"]
    assert client.get("/content/sample").data == b"hello"
print("Legacy conversion and on-demand file checks passed")
