"""Run:  python test_api.py   (uses a temporary folder; never touches your real data)"""
import os, sys, io, json, time, shutil, tempfile, subprocess, urllib.request, urllib.error, http.cookiejar
from pathlib import Path
TMP = Path(tempfile.mkdtemp(prefix="pf_test_"))
for k in [k for k in os.environ if "MONGO" in k]: del os.environ[k]
from werkzeug.security import generate_password_hash
HASH = generate_password_hash("correct-horse-1", method="pbkdf2:sha256")
ENV = dict(SECRET_KEY="t", MYSPACE_PASSWORD_HASH=HASH, PORTFOLIO_DB=str(TMP / "inst" / "portfolio.db"), UPLOAD_DIR=str(TMP / "up"))
os.environ.update(ENV)
import app as A, db
c = A.app.test_client()
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 50; PDF = b"%PDF-1.4 test"
fails = []
def ok(n, cond):
    print(("PASS " if cond else "FAIL ") + n)
    if not cond: fails.append(n)
def up(data, name, kind="image", folder=None, H=None, alt="a"):
    d = {"file": (io.BytesIO(data), name), "kind": kind, "alt": alt}
    if folder: d["folder"] = folder
    return c.post("/api/upload", data=d, headers=H or {}, content_type="multipart/form-data")

ok("DB created automatically in instance dir", (TMP / "inst" / "portfolio.db").exists())
ok("public content, no login", c.get("/api/content").status_code == 200 and c.get("/").status_code == 200)
ok("PUT content unauth 401", c.put("/api/content", json={"projects": []}).status_code == 401)
ok("private GET unauth 401", c.get("/api/private").status_code == 401)
ok("private PUT unauth 401", c.put("/api/private", json={"goals": "x"}).status_code == 401)
ok("upload unauth 401", up(PNG, "a.png").status_code == 401)
ok("media delete unauth 401", c.delete("/api/media/" + "a" * 32 + ".png").status_code == 401)
ok("wrong password 401", c.post("/api/auth/login", json={"password": "nope"}).status_code == 401)
r = c.post("/api/auth/login", json={"password": "correct-horse-1"}); ok("login ok", r.status_code == 200)
H = {"X-CSRF-Token": r.json["csrf"]}
ok("PUT without CSRF 403", c.put("/api/content", json={"projects": []}).status_code == 403)
ok("upload without CSRF 403", up(PNG, "a.png").status_code == 403)

# projects CRUD
P = {"id": "aqua", "title": "AquaAI", "sub": "s", "cat": ["Featured", "AI & Machine Learning"], "tech": ["Flask"], "features": ["f1"], "objectives": ["o"], "shots": [{"url": "/uploads/projects/x.png", "alt": "shot"}], "cover": "/uploads/projects/c.png", "coverAlt": "cov"}
ok("project create", c.put("/api/content", json={"projects": [P, {"id": "aqua", "title": "Dup id"}]}, headers=H).status_code == 200)
g = c.get("/api/content").json["projects"]
ok("project read back with categories, shots, cover", g[0]["cat"] == ["Featured", "AI & Machine Learning"] and g[0]["shots"][0]["alt"] == "shot" and g[0]["cover"] == "/uploads/projects/c.png" and g[0]["tech"] == ["Flask"])
ok("duplicate project ids made unique", g[1]["id"] == "aqua-2")
P["title"] = "AquaAI v2"; c.put("/api/content", json={"projects": [P]}, headers=H)
g = c.get("/api/content").json["projects"]; ok("project edit", len(g) == 1 and g[0]["title"] == "AquaAI v2")
ok("bad data rolls back, old data kept", c.put("/api/content", json={"projects": [{"id": "z", "title": "Z"}, {"id": "bad"}]}, headers=H).status_code == 400 and c.get("/api/content").json["projects"][0]["title"] == "AquaAI v2")
ok("SQL-injection-looking text stored literally", c.put("/api/content", json={"projects": [dict(P, title="x'); DROP TABLE projects;--")]}, headers=H).status_code == 200 and c.get("/api/content").json["projects"][0]["title"].startswith("x')"))
c.put("/api/content", json={"projects": []}, headers=H); ok("project delete (empty list kept)", c.get("/api/content").json["projects"] == [])
ok("javascript: URL rejected", c.put("/api/content", json={"projects": [dict(P, repo="javascript:alert(1)")]}, headers=H).status_code == 400)
ok("non-list rejected", c.put("/api/content", json={"projects": "x"}, headers=H).status_code == 400)

# other sections
body = {"config": {"name": "T", "resumeUrl": "/uploads/resume/r.pdf"}, "experience": [{"id": "e", "title": "Bluestock", "tech": ["AWS"]}], "skills": [{"t": "Web", "v": ["React", "Flask"]}],
        "edu": [{"t": "B.Sc.", "s": "College", "m": "May 2027"}], "certs": [{"title": "Cert", "issuer": "X", "url": "https://e.com", "image": "/uploads/certifications/c.png"}],
        "journal": [{"id": 5, "day": 1, "date": "2026-11-11", "topic": "Git", "cat": "Git & GitHub", "image": "/uploads/journal/j.png", "imageAlt": "term"}]}
ok("save all sections", c.put("/api/content", json=body, headers=H).status_code == 200)
g = c.get("/api/content").json
ok("config/experience/skills/education/certs/journal round-trip", g["config"]["name"] == "T" and g["experience"][0]["tech"] == ["AWS"] and g["skills"] == body["skills"] and g["edu"] == body["edu"] and g["certs"][0]["issuer"] == "X" and g["journal"][0]["image"].endswith("j.png"))
ok("tasks and goals save", c.put("/api/private", json={"tasks": [{"id": 1, "t": "a", "d": True}, {"id": 2, "t": "b", "d": False}], "goals": "learn SQL"}, headers=H).status_code == 200)
p = c.get("/api/private").json; ok("tasks and goals read back", p["goals"] == "learn SQL" and p["tasks"][0]["d"] is True and len(p["tasks"]) == 2)

# uploads
r = up(PDF, "r.pdf", "pdf", "resume", H); ok("resume PDF upload -> uploads/resume", r.status_code == 200 and (TMP / "up" / "resume" / r.json["id"]).exists())
rid, rurl = r.json["id"], r.json["url"]; ok("resume served", c.get(rurl).data == PDF)
r = up(PNG, "me.png", folder="profile", H=H); ok("profile photo -> uploads/profile", r.status_code == 200 and (TMP / "up" / "profile" / r.json["id"]).exists())
s1 = up(PNG, "s1.png", folder="projects", H=H).json; ok("screenshot -> uploads/projects", (TMP / "up" / "projects" / s1["id"]).exists())
ok("journal image -> uploads/journal", up(PNG, "j.png", folder="journal", H=H).status_code == 200)
ok("certification image -> uploads/certifications", up(PNG, "c.png", folder="certifications", H=H).status_code == 200)
ok("fake exe renamed .png rejected", up(b"MZ" + b"0" * 50, "a.png", H=H).status_code == 400)
ok("PDF sent as image rejected", up(PDF, "a.png", H=H).status_code == 400)
ok("image sent as PDF rejected", up(PNG, "a.pdf", "pdf", "resume", H).status_code == 400)
ok("image into resume folder rejected", up(PNG, "a.png", folder="resume", H=H).status_code == 400)
ok("PDF into profile folder rejected", up(PDF, "a.pdf", "pdf", "profile", H).status_code == 400)
ok("unknown folder rejected", up(PNG, "a.png", folder="../..", H=H).status_code == 400)
ok("oversize image rejected", up(PNG + b"0" * (6 * 1024 ** 2), "big.png", H=H).status_code == 400)
ok("path traversal GET blocked", c.get("/uploads/projects/..%2f..%2fapp.py").status_code in (400, 404) and c.get("/uploads/resume/../../app.py").status_code == 404)
ok("traversal delete id rejected", c.delete("/api/media/..%2fapp.py", headers=H).status_code in (400, 404, 405) and (Path(A.ROOT) / "app.py").exists())
ok("unknown media id 404", c.delete("/api/media/" + "a" * 32 + ".png", headers=H).status_code == 404)
ok("screenshot delete removes file", c.delete("/api/media/" + s1["id"], headers=H).status_code == 200 and not (TMP / "up" / "projects" / s1["id"]).exists())
ok("deleted image no longer served", c.get(s1["url"]).status_code == 404)

# logout / rate limit
c.post("/api/auth/logout"); ok("after logout writes 401", c.put("/api/content", json={}, headers=H).status_code == 401)
for i in range(6): c.post("/api/auth/login", json={"password": "x"})
ok("login rate limit 429", c.post("/api/auth/login", json={"password": "correct-horse-1"}).status_code == 429)

# restart persistence + startup without MongoDB, using a real server process
env = {k: v for k, v in os.environ.items() if "MONGO" not in k}; env.update(ENV, PYTHONUNBUFFERED="1")
code = "import app; app.app.run(port=5099)"
def start():
    p = subprocess.Popen([sys.executable, "-c", code], cwd=A.ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        try: urllib.request.urlopen("http://127.0.0.1:5099/api/content"); return p
        except Exception: time.sleep(.25)
    return p
def get(path):
    return urllib.request.urlopen("http://127.0.0.1:5099" + path).read()
srv = start(); ok("app starts with no MongoDB variables", srv.poll() is None)
d1 = json.loads(get("/api/content")); srv.terminate(); srv.wait(); time.sleep(.3)
srv = start(); d2 = json.loads(get("/api/content"))
ok("content survives restart", d1 == d2 and d2["experience"][0]["title"] == "Bluestock" and d2["config"]["name"] == "T")
ok("uploaded resume available after restart", get(rurl) == PDF)
cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
lg = json.loads(op.open(urllib.request.Request("http://127.0.0.1:5099/api/auth/login", json.dumps({"password": "correct-horse-1"}).encode(), {"Content-Type": "application/json"})).read())
pv = json.loads(op.open(urllib.request.Request("http://127.0.0.1:5099/api/private", headers={"X-CSRF-Token": lg["csrf"]})).read())
ok("tasks and goals survive restart", pv["goals"] == "learn SQL" and len(pv["tasks"]) == 2)
srv.terminate(); srv.wait()
shutil.rmtree(TMP, ignore_errors=True)
print("\n%d failed" % len(fails) if fails else "\nALL PASSED"); sys.exit(1 if fails else 0)
