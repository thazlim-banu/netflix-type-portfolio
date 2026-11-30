import os, re, secrets, sqlite3, time, uuid
from functools import wraps
from pathlib import Path
from dotenv import load_dotenv
from flask import Flask, request, jsonify, session, send_from_directory
from werkzeug.security import check_password_hash
load_dotenv()
import db

ROOT = Path(__file__).parent
UPLOADS = Path(os.getenv("UPLOAD_DIR") or ROOT / "uploads").resolve()
FOLDERS = {"profile", "projects", "journal", "certifications", "resume"}
for f in FOLDERS: (UPLOADS / f).mkdir(parents=True, exist_ok=True)
if not os.getenv("SECRET_KEY"): raise SystemExit("SECRET_KEY is missing. Run:  python setup.py")
app = Flask(__name__, static_folder=str(ROOT / "static"), static_url_path="")
app.config.update(SECRET_KEY=os.environ["SECRET_KEY"], SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("PRODUCTION") == "1", MAX_CONTENT_LENGTH=12 * 1024 * 1024, PERMANENT_SESSION_LIFETIME=8 * 3600)
db.init()
tries = {}

@app.after_request
def hdr(r):
    r.headers["X-Content-Type-Options"] = "nosniff"; r.headers["X-Frame-Options"] = "DENY"; return r

@app.errorhandler(sqlite3.Error)
def dberr(e): app.logger.exception(e); return jsonify(error="Database error. Nothing was changed."), 500
@app.errorhandler(db.BadData)
def bad(e): return jsonify(error=str(e)), 400
@app.errorhandler(413)
def big(e): return jsonify(error="File too large."), 413

def private(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("auth"): return jsonify(error="Please log in."), 401
        if request.method in ("POST", "PUT", "DELETE") and not secrets.compare_digest(request.headers.get("X-CSRF-Token", ""), session.get("csrf", "")):
            return jsonify(error="Invalid CSRF token."), 403
        return f(*a, **k)
    return w

def unsafe(v):
    if isinstance(v, str): return v.strip().lower().startswith(("javascript:", "data:", "vbscript:"))
    if isinstance(v, dict): return any(unsafe(x) for x in v.values())
    if isinstance(v, list): return any(unsafe(x) for x in v)
    return False

@app.get("/")
def index(): return app.send_static_file("index.html")

@app.post("/api/auth/login")
def login():
    ip, now = request.remote_addr, time.time()
    tries[ip] = [t for t in tries.get(ip, []) if now - t < 900]
    if len(tries[ip]) >= 5: return jsonify(error="Too many attempts. Try again in 15 minutes."), 429
    h = os.getenv("MYSPACE_PASSWORD_HASH")
    if not h: return jsonify(error="Password not configured. Run: python setup.py"), 503
    pw = (request.get_json(silent=True) or {}).get("password", "")
    if not isinstance(pw, str) or not check_password_hash(h, pw):
        tries[ip].append(now); return jsonify(error="Incorrect password. Please try again."), 401
    session.clear(); session.permanent = True; session["auth"] = True; session["csrf"] = secrets.token_hex(16)
    return jsonify(ok=True, csrf=session["csrf"])

@app.post("/api/auth/logout")
def logout(): session.clear(); return jsonify(ok=True)

@app.get("/api/auth/me")
def me(): return jsonify(authed=bool(session.get("auth")), csrf=session.get("csrf") if session.get("auth") else None)

@app.get("/api/content")
def content_get(): return jsonify(db.load_content())

@app.put("/api/content")
@private
def content_put():
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or len(request.data) > 1_000_000: return jsonify(error="Invalid or too large."), 400
    if unsafe(d): return jsonify(error="Unsafe URL scheme rejected."), 400
    db.save_content(d); return jsonify(ok=True)

@app.get("/api/private")
@private
def priv_get(): return jsonify(db.load_private())

@app.put("/api/private")
@private
def priv_put():
    d = request.get_json(silent=True)
    if not isinstance(d, dict): return jsonify(error="Invalid data."), 400
    db.save_private(d); return jsonify(ok=True)

def sniff(h):
    if h.startswith(b"\x89PNG\r\n\x1a\n"): return "png"
    if h.startswith(b"\xff\xd8\xff"): return "jpg"
    if h.startswith(b"GIF8"): return "gif"
    if h[:4] == b"RIFF" and h[8:12] == b"WEBP": return "webp"
    if h.startswith(b"%PDF"): return "pdf"

@app.post("/api/upload")
@private
def upload():
    f = request.files.get("file"); kind = request.form.get("kind", "image")
    folder = request.form.get("folder") or ("resume" if kind == "pdf" else "projects")
    if not f: return jsonify(error="No file received."), 400
    if folder not in FOLDERS: return jsonify(error="Unknown upload folder."), 400
    data = f.read(); ext = sniff(data[:16])
    if kind == "pdf":
        if folder not in ("resume", "certifications"): return jsonify(error="PDFs can only go in resume or certifications."), 400
        if ext != "pdf": return jsonify(error="Please upload a PDF file."), 400
        if len(data) > 10 * 1024 ** 2: return jsonify(error="PDF is larger than 10 MB."), 400
    else:
        if folder == "resume": return jsonify(error="The resume must be a PDF."), 400
        if ext in (None, "pdf"): return jsonify(error="Unsupported file. Use PNG, JPG, WEBP or GIF."), 400
        if len(data) > 5 * 1024 ** 2: return jsonify(error="Image is larger than 5 MB."), 400
    name = f"{uuid.uuid4().hex}.{ext}"; (UPLOADS / folder / name).write_bytes(data)
    m = {"id": name, "folder": folder, "url": f"/uploads/{folder}/{name}", "alt": request.form.get("alt", "")[:300],
         "original": os.path.basename((f.filename or "").replace("\\", "/"))[:100], "size": len(data), "kind": kind, "at": time.time()}
    try: db.add_media(m)
    except sqlite3.Error: (UPLOADS / folder / name).unlink(missing_ok=True); raise
    return jsonify(m)

@app.delete("/api/media/<mid>")
@private
def media_del(mid):
    if not re.fullmatch(r"[0-9a-f]{32}\.(png|jpg|gif|webp|pdf)", mid): return jsonify(error="Invalid file id."), 400
    folder = db.pop_media(mid)
    if not folder: return jsonify(error="Not found."), 404
    p = (UPLOADS / folder / mid).resolve()
    if UPLOADS in p.parents: p.unlink(missing_ok=True)
    return jsonify(ok=True)

@app.get("/uploads/<folder>/<name>")
def uploaded(folder, name):
    if folder not in FOLDERS: return jsonify(error="Not found."), 404
    return send_from_directory(UPLOADS / folder, name)

if __name__ == "__main__":
    print("Open http://127.0.0.1:5000 in your browser"); app.run(host="127.0.0.1", port=5000, debug=os.getenv("PRODUCTION") != "1")
