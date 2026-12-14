"""Folio local server. Run with python serve.py."""
import base64
import json
import os
from pathlib import Path
import secrets
import sqlite3
import time
import webbrowser

from flask import Flask, abort, g, request, jsonify, send_from_directory, session
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parent
DB = Path(os.environ.get("FOLIO_DB", Path.home()/".folio"/"files.sqlite3"))
DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
LIMIT = 32*1024*1024
app = Flask(__name__, static_folder=None)
app.config.update(SECRET_KEY=secrets.token_hex(32), MAX_CONTENT_LENGTH=48*1024*1024,
                  SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_NAME="folio_session",
                  TRUSTED_HOSTS=["localhost","127.0.0.1"])
with sqlite3.connect(DB) as conn:
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, login TEXT UNIQUE, display TEXT, password TEXT,
    revision INTEGER DEFAULT 0, records TEXT DEFAULT '{}', sid TEXT);
    """)

def fail(message,status=400):
    abort(status,description=message)

@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(403)
@app.errorhandler(409)
@app.errorhandler(413)
def error(e):
    return jsonify(error=e.description),e.code

@app.before_request
def before():
    if request.method=="POST" and (not request.is_json or request.headers.get("X-Folio")!="1"):
        fail("Invalid request",403)
    g.db=sqlite3.connect(DB,timeout=10)
    g.db.row_factory=sqlite3.Row
    if request.method=="POST":
        g.db.execute("BEGIN IMMEDIATE")
    g.user=g.db.execute("SELECT * FROM users WHERE sid=?",(session.get("sid"),)).fetchone()

@app.teardown_request
def end(exc):
    if "db" in g:g.db.close()

@app.after_request
def headers(response):
    response.headers["Cache-Control"]="no-store"
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["X-Frame-Options"]="DENY"
    response.headers["Content-Security-Policy"]="default-src 'self'; img-src 'self' blob:; media-src blob:; frame-src blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"
    return response

@app.get("/")
@app.get("/<name>")
def assets(name="index.html"):
    if name not in {"index.html","app.js","fflate.js","style.css","folder.svg"}:abort(404)
    return send_from_directory(ROOT,name)

def need_user():
    if not g.user:fail("Please sign in again",401)

def password(value):
    if not isinstance(value,str) or not 8<=len(value)<=128:fail("Use 8 to 128 characters")
    return generate_password_hash(value,method="pbkdf2:sha256:1000000")

@app.post("/auth/<mode>")
def auth(mode):
    data=request.get_json()
    if mode=="logout":
        g.db.execute("UPDATE users SET sid=NULL WHERE sid=?",(session.get("sid"),))
        session.clear()
    elif mode=="profile":
        need_user()
        display=data["display"].strip()
        if not 1<=len(display)<=40:fail("Enter a display name up to 40 characters")
        g.db.execute("UPDATE users SET display=? WHERE id=?",(display,g.user["id"]))
    else:
        login=data["login"].strip().lower()
        if not 1<=len(login)<=40:fail("Enter a username up to 40 characters")
        user=g.db.execute("SELECT * FROM users WHERE login=?",(login,)).fetchone()
        if mode=="register":
            if user:fail("Username already taken")
            g.db.execute("INSERT INTO users(login,display,password) VALUES (?,?,?)",(login,login,password(data["password"])))
        elif mode!="login" or not user or not check_password_hash(user["password"],data["password"]):
            fail("Incorrect username or password")
        session.clear()
        session["sid"]=secrets.token_urlsafe()
        g.db.execute("UPDATE users SET sid=? WHERE login=?",(session["sid"],login))
    g.db.commit()
    return jsonify(ok=True)

def chain(records,x):
    seen=set()
    while x["parentId"] is not None:
        pid=x["parentId"]
        if pid in seen or pid not in records or len(seen)>=48:fail("Invalid folder or too many levels")
        seen.add(pid)
        x=records[pid]
        if x["file"] is not None:fail("Invalid destination")
        yield x

def locked(x):
    return bool(x.get("hash") and x["id"] not in session.get("opened",[]))

def hidden(records,x):
    return any(locked(a) for a in chain(records,x))

def usage(records):
    return sum(len(base64.b64decode(x["file"]["data"])) for x in records.values() if x["file"])

@app.get("/state")
def state():
    need_user()
    records=json.loads(g.user["records"])
    visible=[]
    for x in records.values():
        if not hidden(records,x):
            visible.append(dict({k:v for k,v in x.items() if k!="hash"},protected=bool(x.get("hash")),locked=locked(x)))
    return jsonify(items=visible,display=g.user["display"],login=g.user["login"],revision=g.user["revision"],used=usage(records),limit=LIMIT)

def validate(raw):
    try:
        x={k:raw[k] for k in ("id","name","file","time","parentId")}
        if not isinstance(x["id"],str) or len(x["id"])!=36:fail("Invalid ID")
        if not isinstance(x["time"],int) or abs(x["time"])>10**15:fail("Invalid date")
        if x["parentId"] is not None and not isinstance(x["parentId"],str):fail("Invalid folder")
        name=x["name"]
        if not isinstance(name,str) or not 1<=len(name)<=255 or name in (".","..") or any(c in name for c in "/\\\0\r\n"):fail("Invalid name")
        x.update(star=bool(raw.get("star")),deleted=bool(raw.get("deleted")))
        f=x["file"]
        if f is not None:
            base64.b64decode(f["data"],validate=True)
            if not isinstance(f["type"],str) or len(f["type"])>128:fail("Invalid type")
            x["file"]={"type":f["type"],"data":f["data"]}
        return x
    except (KeyError,ValueError,TypeError):
        fail("Invalid file data")

@app.post("/change")
def change():
    need_user()
    data=request.get_json()
    if data.get("login")!=g.user["login"] or data.get("revision")!=g.user["revision"]:fail("Workspace changed. Reload and retry.",409)
    records=json.loads(g.user["records"])
    action=data["action"]
    if action in ("protect","unlock","lock","unprotect"):
        x=records.get(data["id"])
        if not x or x["file"] or hidden(records,x):fail("Folder unavailable",403)
        opened=set(session.get("opened",[]))
        if action=="protect" and not x.get("hash"):
            x["hash"]=password(data["password"])
        elif action=="unlock" and x.get("hash"):
            if not check_password_hash(x["hash"],data["password"]):fail("Incorrect folder password",403)
            if len(opened)>=40:fail("Lock another folder first")
            opened.add(x["id"])
        elif action=="lock":
            opened.clear()
        elif action=="unprotect" and not locked(x):
            x.pop("hash",None)
            opened.discard(x["id"])
        else:fail("Invalid lock action")
        session["opened"]=list(opened)
    elif action in ("save","remove"):
        for raw in data["records"]:
            old=records.get(raw["id"])
            if old and (locked(old) or hidden(records,old)):fail("Unlock the folder first",403)
            if action=="remove":
                if not old:fail("Missing item")
                # Validate deletion as a set below.
                continue
            x=validate(raw)
            if old and old.get("hash"):x["hash"]=old["hash"]
            records[x["id"]]=x
            if hidden(records,x):fail("Unlock the folder first",403)
        if action=="remove":
            for raw in data["records"]: records.pop(raw["id"],None)
        if len(records)>1500 or usage(records)>LIMIT:fail("Storage limit reached (32 MB or 1,500 items)")
        for x in records.values():list(chain(records,x))
    else:fail("Unknown operation")
    g.db.execute("UPDATE users SET records=?,revision=revision+1 WHERE id=?",(json.dumps(records),g.user["id"]))
    g.db.commit()
    return jsonify(ok=True)

if __name__=="__main__":
    server=make_server("127.0.0.1",8000,app)
    print("Open http://localhost:8000 and press Ctrl+C here to stop.")
    webbrowser.open("http://localhost:8000/")
    server.serve_forever()
