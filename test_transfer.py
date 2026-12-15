"""Exercise the transfer-only WSGI gateway without a network or real accounts."""

import io
import os
import sqlite3
import time
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from werkzeug.test import Client

temp = TemporaryDirectory()
os.environ["FOLIO_DB"] = temp.name + "/files.sqlite3"
os.environ.pop("FOLIO_STORAGE", None)
os.environ["FOLIO_TRANSFER_URL"] = "https://box.example.test"
from serve import app, DB
from transfers import gateway

phone = Client(gateway(app))
local = app.test_client()


def post(path, **values):
    result = local.post(path, headers={"X-Folio": "1"}, json=values)
    assert result.status_code == 200, result.data
    return result.json


def invite():
    result = post("/transfer")
    assert result["url"].startswith("https://box.example.test/receive/")
    assert result["qr"].startswith("data:image/svg+xml;base64,")
    return urlsplit(result["url"]).path


def send(path):
    return phone.post(path, data={"file": (io.BytesIO(b"from phone"), "file.txt")})


post("/auth/register", login="owner", password="example-pass")
for path in (
    "/",
    "/auth/login",
    "/state",
    "/share",
    "/transfer",
    "/app.js",
    "/activity",
):
    assert phone.get(path).status_code == 404
    assert phone.post(path).status_code == 404
cancelled = invite()
post("/transfer", cancel=True, token=cancelled.split("/")[-1])
assert send(cancelled).status_code == 404
expired = invite()
with sqlite3.connect(DB) as db:
    db.execute("UPDATE inbox SET expires=0")
assert send(expired).status_code == 404
path = invite()
assert phone.get(path).status_code == 200
assert send(path).status_code == 200
assert send(path).status_code == 404
state = local.get("/state").json
assert len(state["items"]) == 1
item = state["items"][0]
assert item["name"] == "file.txt"
from pathlib import Path

received = Path(item["diskPath"])
assert received.parent.name == "Incoming" and received.read_bytes() == b"from phone"
assert phone.get("/content/" + item["id"]).status_code == 404
link = post("/share", id=item["id"], count=1, hours=1, password="example-password")
path = urlsplit(link["url"]).path
assert b"Protected download" in phone.get(path).data
for attempt in range(5):
    assert phone.post(path, data={"password": "no"}).status_code == 403
assert phone.post(path, data={"password": "example-password"}).status_code == 404
link = post("/share", id=item["id"], count=1, hours=1)
path = urlsplit(link["url"]).path
assert phone.head(path).status_code == 200
assert phone.get(path).data == b"from phone"
assert phone.get(path).status_code == 404
print("Private transfer routes, QR generation, cancellation, expiry and limits passed")
