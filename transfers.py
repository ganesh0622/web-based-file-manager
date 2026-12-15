"""Capability links. Only the two recipient routes reach the private HTTPS proxy."""

import base64
import hashlib
import io
import json
import os
import re
import secrets
import time
import uuid

import qrcode
from qrcode.image.svg import SvgPathImage
from flask import abort, g, jsonify, render_template_string, request, send_file
from werkzeug.security import check_password_hash
from werkzeug.wrappers import Response

ORIGIN = os.environ.get("FOLIO_TRANSFER_URL", "").rstrip("/")
if ORIGIN and not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", ORIGIN):
    raise ValueError("FOLIO_TRANSFER_URL must be an HTTPS origin without a path")


def gateway(app):
    """Never forward workspace sessions, asset requests or workspace APIs."""

    def handle(env, start):
        if not re.fullmatch(r"/(receive|download)/[A-Za-z0-9_-]{43}", env["PATH_INFO"]):
            return Response(status=404)(env, start)
        env["folio.gateway"] = True
        env.pop("HTTP_COOKIE", None)
        env["HTTP_HOST"] = "127.0.0.1"
        return app(env, start)

    return handle


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS inbox(
      owner INTEGER PRIMARY KEY,digest TEXT UNIQUE,expires REAL,received TEXT)""")
    cols = {r[1] for r in db.execute("PRAGMA table_info(links)")}
    for column, spec in (
        ("password", "TEXT"),
        ("remaining", "INTEGER"),
        ("failures", "INTEGER DEFAULT 0"),
        ("remote", "INTEGER DEFAULT 0"),
    ):
        if column not in cols:
            db.execute(f"ALTER TABLE links ADD COLUMN {column} {spec}")


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def invitation(token, kind):
    path = f"/{kind}/{token}"
    qr = None
    if ORIGIN:
        image = qrcode.make(ORIGIN + path, image_factory=SvgPathImage, box_size=6)
        qr = "data:image/svg+xml;base64," + base64.b64encode(image.to_string()).decode()
    return jsonify(
        token=token, url=(ORIGIN or request.host_url.rstrip("/")) + path, qr=qr
    )


def recipient(title, message, mode=None):
    return render_template_string(
        """<!doctype html>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Folio · {{ title }}</title>
    <style>
    body{font:16px system-ui;background:#faf7f1;color:#27251f;margin:12vh auto;width:min(90%,420px)}
    main{background:white;border-radius:24px;padding:30px;box-shadow:0 15px 60px #50270011}
    b{font-size:23px;color:#c14e14}p{line-height:1.6}input,button{box-sizing:border-box;width:100%;padding:14px;border-radius:10px;border:1px solid #dedad2;font:inherit}
    button{background:#252521;color:white;margin-top:12px}
    </style><main><b>Folio</b><h1>{{ title }}</h1><p>{{ message }}</p>
    {% if mode %}<form method="post" {% if mode=='upload' %}enctype="multipart/form-data"{% endif %}>
    {% if mode=='upload' %}<input type="file" name="file" required><button>Send file</button>
    {% else %}<input type="password" required maxlength="128" name="password" placeholder="Link password"><button>Download</button>{% endif %}
    </form>{% endif %}</main>""",
        title=title,
        message=message,
        mode=mode,
    )


def install(
    app,
    need_user,
    log_event,
    usage,
    store_file,
    limit,
    contents,
    shareable,
    password,
    fail,
):
    @app.post("/transfer")
    def create():
        need_user()
        uid = g.user["id"]
        if request.json.get("cancel"):
            g.db.execute(
                "DELETE FROM inbox WHERE owner=? AND digest=?",
                (uid, digest(request.json["token"])),
            )
            g.db.commit()
            return jsonify(ok=True)
        g.db.execute("DELETE FROM inbox WHERE owner=?", (uid,))
        token = secrets.token_urlsafe(32)
        g.db.execute(
            "INSERT INTO inbox VALUES (?,?,?,NULL)",
            (uid, digest(token), time.time() + 600),
        )
        g.db.commit()
        return invitation(token, "receive")

    @app.get("/transfer")
    def status():
        need_user()
        row = g.db.execute(
            "SELECT received,expires FROM inbox WHERE owner=?", (g.user["id"],)
        ).fetchone()
        return jsonify(
            received=row["received"] if row else None,
            active=bool(row and not row["received"] and row["expires"] > time.time()),
        )

    @app.route("/receive/<token>", methods=["GET", "POST"])
    def receive(token):
        key = digest(token)

        def ticket():
            row = g.db.execute(
                "SELECT owner FROM inbox WHERE digest=? AND expires>? AND received IS NULL",
                (key, time.time()),
            ).fetchone()
            if not row:
                abort(404)
            return row["owner"]

        ticket()
        if request.method != "POST":
            return recipient(
                "Send a file",
                "Choose one file up to 32 MiB. This invitation works once.",
                "upload",
            )
        # Read the body before taking the write lock, then recheck the ticket.
        upload = request.files.get("file")
        if not upload or not upload.filename:
            abort(400)
        name = upload.filename
        if (
            not name.strip()
            or any(ord(c) < 32 for c in name)
            or len(name) > 255
            or name in (".", "..")
            or any(c in name for c in "/\\\r\n\0")
        ):
            abort(400)
        data = upload.read(32 * 1024**2 + 1)
        if len(data) > 32 * 1024**2:
            abort(413)
        g.db.execute("BEGIN IMMEDIATE")
        uid = ticket()
        g.user = g.db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        records = json.loads(g.user["records"])
        if len(records) >= 1500 or usage(records) + len(data) > limit:
            return (
                recipient("Storage full", "The recipient needs to free up space."),
                409,
            )
        new_id = str(uuid.uuid4())
        f = store_file(g.db, uid, data, upload.mimetype[:128], name, incoming=True)
        records[new_id] = dict(
            id=new_id,
            parentId=None,
            name=name,
            file=f,
            time=int(time.time() * 1000),
            star=False,
            deleted=False,
        )
        g.db.execute(
            "UPDATE users SET records=?,revision=revision+1 WHERE id=?",
            (json.dumps(records), uid),
        )
        g.db.execute("UPDATE inbox SET received=? WHERE owner=?", (new_id, uid))
        log_event("Received a file via one-time transfer")
        g.db.commit()
        g.files_committed = True
        return recipient(
            "File sent", "The file is now in My files. You can close this page."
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
        if data.get("revoke"):
            log_event("Revoked download link")
            g.db.commit()
            return jsonify(token=None)
        hours = data.get("hours", 24)
        count = data.get("count", 0)
        if hours not in (1, 24, 168) or count not in (0, 1, 5, 10):
            fail("Invalid limits")
        hashed = password(data["password"]) if data.get("password") else None
        token = secrets.token_urlsafe(32)
        g.db.execute(
            "INSERT INTO links(owner,item,digest,expires,password,remaining,remote) VALUES(?,?,?,?,?,?,?)",
            (
                uid,
                x["id"],
                digest(token),
                time.time() + hours * 3600,
                hashed,
                count or None,
                bool(ORIGIN),
            ),
        )
        log_event("Created download link")
        g.db.commit()
        return invitation(token, "download")

    @app.route("/download/<token>", methods=["GET", "POST"])
    def shared(token):
        key = digest(token)
        if request.method == "POST":
            supplied = request.form.get("password", "")[:128]
        g.db.execute("BEGIN IMMEDIATE")
        row = g.db.execute(
            "SELECT links.*,users.records FROM links JOIN users ON users.id=links.owner WHERE digest=? AND expires>?",
            (key, time.time()),
        ).fetchone()
        if not row or (request.environ.get("folio.gateway") and not row["remote"]):
            abort(404)
        records = json.loads(row["records"])
        x = records.get(row["item"])
        if not shareable(records, x):
            abort(404)
        if row["password"]:
            if request.method != "POST":
                return recipient(
                    "Protected download",
                    "Enter the password provided by the sender.",
                    "password",
                )
            if not check_password_hash(row["password"], supplied):
                g.db.execute(
                    "UPDATE links SET failures=failures+1 WHERE digest=?", (key,)
                )
                g.db.execute("DELETE FROM links WHERE digest=? AND failures>=5", (key,))
                g.db.commit()
                return (
                    recipient(
                        "Incorrect password",
                        "Links expire after five failed attempts.",
                        "password",
                    ),
                    403,
                )
        data = contents(row["owner"], x)
        if row["remaining"] and request.method != "HEAD":
            g.db.execute(
                "UPDATE links SET remaining=remaining-1 WHERE digest=?", (key,)
            )
            g.db.execute("DELETE FROM links WHERE digest=? AND remaining=0", (key,))
        g.db.commit()
        return send_file(
            io.BytesIO(data),
            mimetype="application/octet-stream",
            as_attachment=True,
            download_name=x["name"],
            conditional=False,
        )
