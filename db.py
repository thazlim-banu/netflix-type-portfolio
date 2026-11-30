"""SQLite storage for the portfolio (standard library only)."""
import json, os, sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.getenv("PORTFOLIO_DB") or Path(__file__).parent / "instance" / "portfolio.db")
ITEM_COLS = ["title", "sub", "summary", "problem", "contribution", "challenges", "results", "note", "repo", "demo", "color", "icon"]
_ITEM = ",".join(f"{c} TEXT NOT NULL DEFAULT ''" for c in ITEM_COLS)
SCHEMA = f"""
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS media(id TEXT PRIMARY KEY, folder TEXT NOT NULL, url TEXT NOT NULL, alt TEXT NOT NULL DEFAULT '',
  original TEXT, size INTEGER, kind TEXT, created_at REAL);
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, position INTEGER NOT NULL, {_ITEM},
  cover_url TEXT NOT NULL DEFAULT '', cover_alt TEXT NOT NULL DEFAULT '',
  objectives TEXT NOT NULL DEFAULT '[]', features TEXT NOT NULL DEFAULT '[]', tech TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS project_categories(project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE ON UPDATE CASCADE,
  category TEXT NOT NULL, PRIMARY KEY(project_id, category));
CREATE TABLE IF NOT EXISTS project_images(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE ON UPDATE CASCADE,
  position INTEGER NOT NULL, url TEXT NOT NULL, alt TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS experience(id TEXT PRIMARY KEY, position INTEGER NOT NULL, {_ITEM},
  cover_url TEXT NOT NULL DEFAULT '', cover_alt TEXT NOT NULL DEFAULT '',
  objectives TEXT NOT NULL DEFAULT '[]', features TEXT NOT NULL DEFAULT '[]', tech TEXT NOT NULL DEFAULT '[]');
CREATE TABLE IF NOT EXISTS skill_groups(id INTEGER PRIMARY KEY AUTOINCREMENT, position INTEGER NOT NULL, title TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS skills(id INTEGER PRIMARY KEY AUTOINCREMENT, group_id INTEGER NOT NULL REFERENCES skill_groups(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS education(id INTEGER PRIMARY KEY AUTOINCREMENT, position INTEGER NOT NULL, title TEXT NOT NULL, school TEXT NOT NULL DEFAULT '', detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS certifications(id INTEGER PRIMARY KEY AUTOINCREMENT, position INTEGER NOT NULL, title TEXT NOT NULL, issuer TEXT NOT NULL DEFAULT '',
  credential_url TEXT NOT NULL DEFAULT '', image_url TEXT NOT NULL DEFAULT '', image_alt TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS journal(id INTEGER PRIMARY KEY, position INTEGER NOT NULL, day INTEGER, date TEXT NOT NULL DEFAULT '', topic TEXT NOT NULL, cat TEXT NOT NULL DEFAULT '',
  understood TEXT NOT NULL DEFAULT '', practised TEXT NOT NULL DEFAULT '', task TEXT NOT NULL DEFAULT '', next TEXT NOT NULL DEFAULT '', link TEXT NOT NULL DEFAULT '',
  image TEXT NOT NULL DEFAULT '', image_alt TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, position INTEGER NOT NULL, text TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0);
"""

class BadData(ValueError): pass

@contextmanager
def tx():
    """One connection per unit of work: commit on success, roll back on error, always close."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=10); c.row_factory = sqlite3.Row; c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c; c.commit()
    except BaseException:
        c.rollback(); raise
    finally:
        c.close()

def init():
    with tx() as c: c.executescript(SCHEMA)

def _s(v, n=5000): return v[:n] if isinstance(v, str) else ""
def _l(v): return [_s(x, 1000) for x in v[:100]] if isinstance(v, list) else []
def _list(d, k):
    v = d.get(k)
    if not isinstance(v, list): raise BadData(f"'{k}' must be a list")
    if len(v) > 500: raise BadData(f"'{k}' has too many items")
    if not all(isinstance(x, dict) for x in v): raise BadData(f"'{k}' items must be objects")
    return v

def _item_row(it, table, pos, used):
    title = _s(it.get("title"), 300).strip()
    if not title: raise BadData("Every item needs a title")
    base = _s(it.get("id"), 100) or "item"; iid, n = base, 2
    while iid in used: iid, n = f"{base}-{n}", n + 1
    used.add(iid)
    return iid, [iid, pos] + [_s(it.get(k)) for k in ITEM_COLS] + [_s(it.get("cover"), 500), _s(it.get("coverAlt"), 300),
        json.dumps(_l(it.get("objectives"))), json.dumps(_l(it.get("features"))), json.dumps(_l(it.get("tech")))]

_INS = lambda t: f"INSERT INTO {t}(id,position,{','.join(ITEM_COLS)},cover_url,cover_alt,objectives,features,tech) VALUES({','.join('?' * (2 + len(ITEM_COLS) + 5))})"

def save_content(d):
    with tx() as c:
        saved = []
        if "config" in d:
            if not isinstance(d["config"], dict): raise BadData("'config' must be an object")
            c.execute("DELETE FROM settings WHERE key LIKE 'config.%'")
            c.executemany("INSERT INTO settings VALUES(?,?)", [("config." + _s(k, 60), json.dumps(_s(v, 1000))) for k, v in d["config"].items() if isinstance(v, str)])
            saved.append("config")
        if "projects" in d:
            c.execute("DELETE FROM projects"); used = set()
            for i, p in enumerate(_list(d, "projects")):
                pid, row = _item_row(p, "projects", i, used); c.execute(_INS("projects"), row)
                c.executemany("INSERT OR IGNORE INTO project_categories VALUES(?,?)", [(pid, _s(x, 80)) for x in _l(p.get("cat"))])
                shots = [s for s in (p.get("shots") or [])[:50] if isinstance(s, dict) and _s(s.get("url"))]
                c.executemany("INSERT INTO project_images(project_id,position,url,alt) VALUES(?,?,?,?)", [(pid, j, _s(s["url"], 500), _s(s.get("alt"), 300)) for j, s in enumerate(shots)])
            saved.append("projects")
        if "experience" in d:
            c.execute("DELETE FROM experience"); used = set()
            for i, p in enumerate(_list(d, "experience")):
                c.execute(_INS("experience"), _item_row(p, "experience", i, used)[1])
            saved.append("experience")
        if "skills" in d:
            c.execute("DELETE FROM skill_groups")
            for i, g in enumerate(_list(d, "skills")):
                gid = c.execute("INSERT INTO skill_groups(position,title) VALUES(?,?)", (i, _s(g.get("t"), 200) or "Skills")).lastrowid
                c.executemany("INSERT INTO skills(group_id,position,name) VALUES(?,?,?)", [(gid, j, n) for j, n in enumerate(_l(g.get("v")))])
            saved.append("skills")
        if "edu" in d:
            c.execute("DELETE FROM education")
            c.executemany("INSERT INTO education(position,title,school,detail) VALUES(?,?,?,?)", [(i, _s(e.get("t"), 300), _s(e.get("s"), 300), _s(e.get("m"), 1000)) for i, e in enumerate(_list(d, "edu"))])
            saved.append("edu")
        if "certs" in d:
            c.execute("DELETE FROM certifications")
            c.executemany("INSERT INTO certifications(position,title,issuer,credential_url,image_url,image_alt) VALUES(?,?,?,?,?,?)",
                [(i, _s(e.get("title"), 300), _s(e.get("issuer"), 300), _s(e.get("url"), 500), _s(e.get("image"), 500), _s(e.get("imageAlt"), 300)) for i, e in enumerate(_list(d, "certs"))])
            saved.append("certs")
        if "journal" in d:
            c.execute("DELETE FROM journal"); seen = set()
            for i, j in enumerate(_list(d, "journal")):
                jid = j.get("id") if isinstance(j.get("id"), int) and j.get("id") not in seen else None
                if jid is None: jid = max(seen | {0}) + 1
                seen.add(jid)
                c.execute("INSERT INTO journal VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (jid, i, j.get("day") if isinstance(j.get("day"), int) else i + 1, _s(j.get("date"), 20), _s(j.get("topic"), 300) or "Untitled",
                    _s(j.get("cat"), 80), _s(j.get("understood")), _s(j.get("practised")), _s(j.get("task")), _s(j.get("next")), _s(j.get("link"), 500), _s(j.get("image"), 500), _s(j.get("imageAlt"), 300)))
            saved.append("journal")
        for k in saved: c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", ("saved." + k, "1"))

def _item(r):
    o = {"id": r["id"], "cover": r["cover_url"], "coverAlt": r["cover_alt"]}
    o.update({k: r[k] for k in ITEM_COLS}); o.update({k: json.loads(r[k]) for k in ("objectives", "features", "tech")})
    if not o["cover"]: del o["cover"], o["coverAlt"]
    return o

def load_content():
    with tx() as c:
        saved = {r["key"][6:] for r in c.execute("SELECT key FROM settings WHERE key LIKE 'saved.%'")}
        out = {}
        if "config" in saved: out["config"] = {r["key"][7:]: json.loads(r["value"]) for r in c.execute("SELECT key,value FROM settings WHERE key LIKE 'config.%'")}
        if "projects" in saved:
            out["projects"] = []
            for r in c.execute("SELECT * FROM projects ORDER BY position"):
                o = _item(r); o["cat"] = [x["category"] for x in c.execute("SELECT category FROM project_categories WHERE project_id=? ORDER BY rowid", (r["id"],))]
                o["shots"] = [{"url": x["url"], "alt": x["alt"]} for x in c.execute("SELECT url,alt FROM project_images WHERE project_id=? ORDER BY position", (r["id"],))]
                out["projects"].append(o)
        if "experience" in saved: out["experience"] = [_item(r) for r in c.execute("SELECT * FROM experience ORDER BY position")]
        if "skills" in saved:
            out["skills"] = [{"t": g["title"], "v": [x["name"] for x in c.execute("SELECT name FROM skills WHERE group_id=? ORDER BY position", (g["id"],))]} for g in c.execute("SELECT * FROM skill_groups ORDER BY position")]
        if "edu" in saved: out["edu"] = [{"t": r["title"], "s": r["school"], "m": r["detail"]} for r in c.execute("SELECT * FROM education ORDER BY position")]
        if "certs" in saved: out["certs"] = [{"title": r["title"], "issuer": r["issuer"], "url": r["credential_url"], "image": r["image_url"], "imageAlt": r["image_alt"]} for r in c.execute("SELECT * FROM certifications ORDER BY position")]
        if "journal" in saved:
            out["journal"] = [{"id": r["id"], "day": r["day"], "date": r["date"], "topic": r["topic"], "cat": r["cat"], "understood": r["understood"], "practised": r["practised"], "task": r["task"], "next": r["next"], "link": r["link"], "image": r["image"], "imageAlt": r["image_alt"]} for r in c.execute("SELECT * FROM journal ORDER BY position")]
        return out

def save_private(d):
    with tx() as c:
        if isinstance(d.get("tasks"), list):
            c.execute("DELETE FROM tasks"); seen = set()
            for i, t in enumerate(d["tasks"][:500]):
                if not isinstance(t, dict): continue
                tid = t.get("id") if isinstance(t.get("id"), int) and t["id"] not in seen else max(seen | {0}) + 1
                seen.add(tid); c.execute("INSERT INTO tasks VALUES(?,?,?,?)", (tid, i, _s(t.get("t"), 500), 1 if t.get("d") else 0))
            c.execute("INSERT OR REPLACE INTO settings VALUES('saved.tasks','1')")
        if isinstance(d.get("goals"), str): c.execute("INSERT OR REPLACE INTO settings VALUES('goals',?)", (json.dumps(d["goals"][:5000]),))

def load_private():
    with tx() as c:
        out = {}
        if c.execute("SELECT 1 FROM settings WHERE key='saved.tasks'").fetchone():
            out["tasks"] = [{"id": r["id"], "t": r["text"], "d": bool(r["done"])} for r in c.execute("SELECT * FROM tasks ORDER BY position")]
        g = c.execute("SELECT value FROM settings WHERE key='goals'").fetchone()
        if g: out["goals"] = json.loads(g["value"])
        return out

def add_media(m):
    with tx() as c: c.execute("INSERT INTO media VALUES(?,?,?,?,?,?,?,?)", (m["id"], m["folder"], m["url"], m["alt"], m["original"], m["size"], m["kind"], m["at"]))

def pop_media(mid):
    with tx() as c:
        r = c.execute("SELECT folder FROM media WHERE id=?", (mid,)).fetchone()
        if r: c.execute("DELETE FROM media WHERE id=?", (mid,))
        return r["folder"] if r else None
