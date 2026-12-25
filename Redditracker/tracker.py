"""Reddit archive, API client and scheduler."""
import base64
import contextlib
import datetime as dt
import hashlib
import fcntl
import json
import mimetypes
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MEDIA = DATA / "media"
LOCK = threading.Lock()
RUN_LOCK = threading.Lock()
STOP = threading.Event()
STATE_LOCK = threading.Lock()
STATE = {"running": False, "logs": [], "pending": []}
TOKEN = {"value": "", "until": 0}
RATE = {"until": 0}
NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,39}$")
DEFAULTS = {"auth_method": "oauth", "reddit_cookie": "", "client_id": "", "client_secret": "", "refresh_token": "", "username": "", "mode": "smart", "hours": 6, "daily": "03:00", "enabled": False, "fetch_comments": True}

def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / "archive.sqlite3", timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    return db

def init():
    MEDIA.mkdir(parents=True, exist_ok=True)
    with contextlib.closing(connect()) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS targets (key TEXT PRIMARY KEY, name TEXT, kind TEXT, active INTEGER DEFAULT 1, next_run REAL DEFAULT 0, last_run REAL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS posts (target TEXT, id TEXT, created REAL, data TEXT, PRIMARY KEY(target,id));
        CREATE TABLE IF NOT EXISTS comments (target TEXT, id TEXT, post_id TEXT, created REAL, data TEXT, PRIMARY KEY(target,id));
        CREATE TABLE IF NOT EXISTS profiles (name TEXT PRIMARY KEY, data TEXT, note TEXT DEFAULT '', tags TEXT DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS history (name TEXT, stamp REAL, data TEXT);
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
        CREATE INDEX IF NOT EXISTS posts_time ON posts(target,created);
        CREATE INDEX IF NOT EXISTS comments_time ON comments(target,created);
        """)
    p = DATA / "archive.sqlite3"
    os.chmod(p, 0o600)
    with contextlib.closing(connect()) as db:
        row = db.execute("SELECT value FROM settings WHERE key='pending'").fetchone()
    if row:
        STATE["pending"] = json.loads(row[0])

def save_pending(keys):
    with contextlib.closing(connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('pending',?)",(json.dumps(keys),))

def settings():
    with contextlib.closing(connect()) as db:
        row = db.execute("SELECT value FROM settings WHERE key='config'").fetchone()
    return DEFAULTS | (json.loads(row[0]) if row else {})

def save_settings(changes):
    cfg = settings()
    for k in DEFAULTS:
        if k in changes:
            cfg[k] = changes[k]
    if cfg["mode"] not in ("smart", "custom", "daily"):
        raise ValueError("Invalid schedule mode")
    if cfg["auth_method"] not in ("oauth", "cookie"):
        raise ValueError("Invalid authentication method")
    cfg["reddit_cookie"] = normalize_cookie(cfg["reddit_cookie"])
    cfg["hours"] = float(cfg["hours"])
    if not 0.1 <= cfg["hours"] <= 8760:
        raise ValueError("Interval must be 0.1–8760 hours")
    dt.datetime.strptime(cfg["daily"], "%H:%M")
    cfg["enabled"] = bool(cfg["enabled"])
    with contextlib.closing(connect()) as db, db:
        db.execute("INSERT OR REPLACE INTO settings VALUES ('config',?)", (json.dumps(cfg),))
    with LOCK:
        TOKEN.update(value="", until=0)
    return cfg

def public_settings():
    cfg = settings()
    cfg["has_secret"] = bool(cfg.pop("client_secret"))
    cfg["has_refresh"] = bool(cfg.pop("refresh_token"))
    cfg["has_cookie"] = bool(cfg.pop("reddit_cookie"))
    return cfg

def normalize_cookie(value):
    if not value: return ""
    if not isinstance(value,str) or "\r" in value or "\n" in value:
        raise ValueError("Paste a single Reddit Cookie header")
    allowed = {"reddit_session", "token_v2", "csrf_token"}
    pairs = {}
    for part in value.split(";"):
        name, sep, val = part.strip().partition("=")
        if sep and name in allowed and val:
            pairs[name] = val
    if not (pairs.get("reddit_session") or pairs.get("token_v2")):
        raise ValueError("Cookie must contain reddit_session or token_v2")
    return "; ".join(k+"="+v for k,v in pairs.items())

def log(msg):
    with STATE_LOCK:
        STATE["logs"].append(f"{dt.datetime.now():%H:%M:%S} {msg}")
        STATE["logs"] = STATE["logs"][-250:]

def parse_target(raw):
    s = raw.strip().strip(",").strip()
    if "://" in s:
        u = urllib.parse.urlparse(s)
        if u.hostname not in ("reddit.com", "www.reddit.com", "old.reddit.com"):
            raise ValueError("Only reddit.com URLs are supported")
        s = u.path
    parts = s.strip("/").split("/")
    if len(parts) == 1:
        kind, name = "user", parts[0].lstrip("@")
    elif len(parts) >= 2 and parts[0].lower() in ("u", "user", "r"):
        kind = "subreddit" if parts[0].lower() == "r" else "user"
        name = parts[1]
    else:
        raise ValueError("Use u/name or r/name")
    if not NAME.fullmatch(name):
        raise ValueError("Invalid Reddit name")
    return f"{'r' if kind == 'subreddit' else 'u'}/{name.lower()}", name, kind

def add_targets(raw):
    items = [parse_target(x) for x in re.split(r"[\s,]+", raw.strip()) if x]
    with contextlib.closing(connect()) as db, db:
        for key, name, kind in items:
            db.execute("INSERT INTO targets(key,name,kind) VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET active=1", (key,name,kind))
    return list(dict.fromkeys(x[0] for x in items))

def targets():
    with contextlib.closing(connect()) as db:
        rows = db.execute("""SELECT t.*, (SELECT count(*) FROM posts p WHERE p.target=t.key) AS posts,
        (SELECT count(*) FROM comments c WHERE c.target=t.key) AS comments FROM targets t ORDER BY t.rowid""").fetchall()
    return [dict(r) for r in rows]

def request(url, headers, body=None):
    req = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=35) as res:
            return res.read(), res.headers
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise RuntimeError("Reddit rate limit; retry later") from e
        raise RuntimeError(f"Reddit HTTP {e.code}") from e

def api(path, params=None):
    cfg = settings()
    if cfg["auth_method"] == "cookie":
        if not cfg["reddit_cookie"]:
            raise RuntimeError("Configure a Reddit session Cookie first")
        if not path.startswith("/") or path.startswith("//") or "?" in path:
            raise ValueError("Invalid Reddit path")
        delay = RATE["until"] - time.time()
        if delay > 0: time.sleep(delay)
        query = urllib.parse.urlencode({"raw_json":1, **(params or {})})
        url = "https://www.reddit.com"+path+".json?"+query
        req = urllib.request.Request(url, headers={
            "Cookie":cfg["reddit_cookie"], "User-Agent":"Mozilla/5.0 Redditracker/1.0"})
        try:
            with urllib.request.build_opener(NoRedirect).open(req, timeout=35) as res:
                raw, headers = res.read(), res.headers
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Reddit Cookie HTTP {e.code}; check session and access permissions") from e
        update_rate(headers)
        return json.loads(raw)
    if not cfg["client_id"] or not cfg["client_secret"]:
        raise RuntimeError("Configure Reddit client ID and secret first")
    delay = RATE["until"] - time.time()
    if delay > 0:
        time.sleep(delay)
    agent = f"python:Redditracker:1.0 (by u/{cfg['username'] or 'local_archive'})"
    with LOCK:
        if TOKEN["until"] < time.time():
            auth = base64.b64encode(f"{cfg['client_id']}:{cfg['client_secret']}".encode()).decode()
            raw, _ = request("https://www.reddit.com/api/v1/access_token",
                             {"Authorization": "Basic " + auth, "User-Agent": agent,
                              "Content-Type": "application/x-www-form-urlencoded"},
                             urllib.parse.urlencode({"grant_type":"refresh_token","refresh_token":cfg["refresh_token"]} if cfg["refresh_token"] else {"grant_type":"client_credentials"}).encode())
            tok = json.loads(raw)
            TOKEN.update(value=tok["access_token"], until=time.time()+max(30,int(tok.get("expires_in",3600))-60))
        token = TOKEN["value"]
    query = urllib.parse.urlencode({"raw_json": 1, **(params or {})})
    raw, headers = request("https://oauth.reddit.com"+path+"?"+query,
                     {"Authorization": "Bearer "+token, "User-Agent": agent})
    update_rate(headers)
    return json.loads(raw)

def update_rate(headers):
    try:
        if float(headers.get("x-ratelimit-remaining","100")) < 2:
            RATE["until"] = time.time() + max(1,min(3600,float(headers.get("x-ratelimit-reset","60"))))
    except ValueError:
        pass

def safe_media_url(url):
    u = urllib.parse.urlparse(url)
    return u.scheme == "https" and u.hostname in ("i.redd.it", "v.redd.it", "preview.redd.it", "external-preview.redd.it", "i.imgur.com", "a.thumbs.redditmedia.com", "b.thumbs.redditmedia.com") and not u.username and not u.port

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

def download(url):
    if not safe_media_url(url):
        return None
    digest = hashlib.sha256(url.encode()).hexdigest()
    for p in MEDIA.glob(digest+".*"):
        return p.name
    try:
        opener = urllib.request.build_opener(NoRedirect)
        req = urllib.request.Request(url, headers={"User-Agent":"Redditracker/1.0"})
        with opener.open(req, timeout=35) as res:
            mime = res.headers.get_content_type()
            ext = {"image/jpeg":".jpg","image/png":".png","image/webp":".webp","image/gif":".gif","video/mp4":".mp4"}.get(mime)
            if not ext:
                return None
            raw = res.read(100*1024*1024+1)
            if len(raw)>100*1024*1024:
                return None
        p = MEDIA / (digest+ext)
        tmp = p.with_suffix(ext+".tmp")
        tmp.write_bytes(raw)
        tmp.replace(p)
        return p.name
    except (OSError, ValueError):
        return None

def media_urls(d):
    urls = []
    for item in (d.get("media_metadata") or {}).values():
        u = (item.get("s") or {}).get("u") or (item.get("s") or {}).get("gif")
        if u: urls.append(u.replace("&amp;","&"))
    url = d.get("url_overridden_by_dest") or d.get("url") or ""
    if safe_media_url(url):
        urls.append(url)
    preview = ((d.get("preview") or {}).get("reddit_video_preview") or {})
    video = ((d.get("media") or {}).get("reddit_video") or preview).get("fallback_url")
    if video: urls.append(video)
    return list(dict.fromkeys(urls))

def enrich(d):
    files = []
    for url in media_urls(d):
        f = download(url)
        if f: files.append(f)
    return d | {"local_media": files}

def profile(name, raw):
    clean = {k:raw.get(k) for k in ("name","id","created_utc","icon_img","snoovatar_img","subreddit","total_karma","link_karma","comment_karma","subscribers","title","public_description","description","community_icon","display_name")}
    payload = json.dumps(clean, sort_keys=True)
    with contextlib.closing(connect()) as db, db:
        old = db.execute("SELECT data FROM profiles WHERE name=?",(name,)).fetchone()
        if not old or old[0] != payload:
            db.execute("INSERT INTO history VALUES (?,?,?)",(name,time.time(),payload))
            db.execute("INSERT INTO profiles(name,data) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET data=excluded.data",(name,payload))

def save_item(target, kind, d):
    with contextlib.closing(connect()) as db, db:
        if kind == "post":
            db.execute("INSERT OR REPLACE INTO posts VALUES (?,?,?,?)",(target,d["id"],d.get("created_utc",0),json.dumps(d)))
        else:
            db.execute("INSERT OR REPLACE INTO comments VALUES (?,?,?,?,?)",(target,d["id"],d.get("link_id","").removeprefix("t3_"),d.get("created_utc",0),json.dumps(d)))

def exists(target, kind, id):
    table = "posts" if kind == "post" else "comments"
    with contextlib.closing(connect()) as db:
        return bool(db.execute(f"SELECT 1 FROM {table} WHERE target=? AND id=?",(target,id)).fetchone())

def stored_post(target, id):
    with contextlib.closing(connect()) as db:
        row = db.execute("SELECT data FROM posts WHERE target=? AND id=?",(target,id)).fetchone()
    return json.loads(row[0]) if row else None

def interval(cfg, key):
    if cfg["mode"] == "daily":
        now = dt.datetime.now()
        h,m = map(int,cfg["daily"].split(":"))
        nxt = now.replace(hour=h,minute=m,second=0,microsecond=0)
        if nxt <= now: nxt += dt.timedelta(days=1)
        return nxt.timestamp()-time.time()
    if cfg["mode"] == "custom":
        return cfg["hours"]*3600
    with contextlib.closing(connect()) as db:
        row = db.execute("SELECT count(*) FROM posts WHERE target=? AND created>?",(key,time.time()-7*86400)).fetchone()
    return 3600 if row[0]>=24 else 6*3600 if row[0]>=4 else 24*3600

@contextlib.contextmanager
def process_lock():
    DATA.mkdir(parents=True, exist_ok=True)
    with (DATA / "sync.lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as e:
            raise RuntimeError("Another process is syncing") from e
        yield

def sync_one(key, full=False):
    with process_lock():
        return _sync_one(key, full)

def _sync_one(key, full=False):
    key, name, kind = parse_target(key)
    prefix = "/"+("r" if kind=="subreddit" else "user")+"/"+urllib.parse.quote(name)
    info = api(prefix+"/about")["data"]
    profile(key, info)
    paths = [("post",prefix+"/new")] if kind=="subreddit" else [("post",prefix+"/submitted"),("comment",prefix+"/comments")]
    for item_kind, path in paths:
        after = None
        seen_cursors = set()
        count = 0
        while True:
            listing = api(path, {"limit":100, "after":after} if after else {"limit":100})["data"]
            children = listing.get("children",[])
            old = 0
            for child in children:
                d = child.get("data") or {}
                if child.get("kind") != ("t3" if item_kind=="post" else "t1") or not d.get("id"):
                    continue
                if exists(key,item_kind,d["id"]):
                    old += 1
                    if item_kind=="post":
                        previous = stored_post(key,d["id"])
                        merged = previous | d
                        merged["local_media"] = previous.get("local_media",[])
                        if settings()["fetch_comments"] and d.get("num_comments",0)>previous.get("comments_synced",0):
                            try:
                                comments_for(key,d["id"])
                                merged["comments_synced"] = d.get("num_comments",0)
                            except Exception as e:
                                log(f"{key} comments {d['id']}: {e}")
                        save_item(key,item_kind,merged)
                else:
                    if item_kind=="post": d = enrich(d)
                    save_item(key,item_kind,d)
                    count += 1
                    if item_kind=="post" and settings()["fetch_comments"] and d.get("num_comments",0):
                        try:
                            comments_for(key,d["id"])
                            d["comments_synced"] = d.get("num_comments",0)
                            save_item(key,item_kind,d)
                        except Exception as e:
                            log(f"{key} comments {d['id']}: {e}")
            after = listing.get("after")
            if not after or after in seen_cursors or (not full and old>=20):
                break
            seen_cursors.add(after)
        log(f"{key} {item_kind}: +{count}")
    cfg = settings()
    with contextlib.closing(connect()) as db, db:
        db.execute("UPDATE targets SET last_run=?,next_run=? WHERE key=?",(time.time(),time.time()+interval(cfg,key),key))

def start(keys, full=False):
    if not RUN_LOCK.acquire(blocking=False):
        raise ValueError("A sync is already running")
    with STATE_LOCK:
        STATE.update(running=True,pending=list(keys))
        save_pending(STATE["pending"])
    def work():
        try:
            while True:
                with STATE_LOCK:
                    if not STATE["pending"]: break
                    key = STATE["pending"][0]
                try:
                    log("Sync "+key)
                    sync_one(key,full)
                    with STATE_LOCK:
                        STATE["pending"].pop(0)
                        save_pending(STATE["pending"])
                except Exception as e:
                    log(f"{key}: {e}")
                    break
        finally:
            with STATE_LOCK: STATE["running"] = False
            RUN_LOCK.release()
    threading.Thread(target=work,daemon=True).start()

def scheduler():
    while not STOP.wait(30):
        try:
            cfg = settings()
            if cfg["enabled"]:
                due = [t["key"] for t in targets() if t["active"] and t["next_run"]<=time.time()]
                if due: start(due)
        except Exception as e:
            log(str(e))

def comments_for(key, post_id):
    if not re.fullmatch(r"[a-z0-9]+",post_id): raise ValueError("Invalid post ID")
    result = api("/comments/"+post_id,{"limit":100,"sort":"new"})
    pending = []
    seen = set()
    def walk(children):
        for child in children:
            d = child.get("data") or {}
            if child.get("kind")=="t1" and d.get("id"):
                if d["id"] in seen: continue
                seen.add(d["id"])
                replies = d.get("replies")
                save_item(key,"comment",{k:v for k,v in d.items() if k!="replies"})
                if isinstance(replies,dict): walk(replies.get("data",{}).get("children",[]))
            elif child.get("kind")=="more":
                pending.extend(x for x in d.get("children",[]) if re.fullmatch(r"[a-z0-9]+",x))
    walk(result[1]["data"]["children"])
    requested = set()
    while pending and len(seen)<500 and len(requested)<500:
        queue = list(dict.fromkeys(x for x in pending if x not in requested))
        batch, pending = queue[:100], queue[100:]
        if not batch: break
        requested.update(batch)
        more = api("/api/morechildren",{"api_type":"json","link_id":"t3_"+post_id,
                                       "children":",".join(batch),"sort":"new"})
        errors = more.get("json",{}).get("errors",[])
        if errors: raise RuntimeError("Reddit could not expand comments")
        walk(more.get("json",{}).get("data",{}).get("things",[]))

def import_subscriptions():
    cfg = settings()
    if cfg["auth_method"] == "cookie" and not cfg["reddit_cookie"]:
        raise ValueError("A Reddit session Cookie is required")
    if cfg["auth_method"] == "oauth" and not cfg["refresh_token"]:
        raise ValueError("A user OAuth refresh token is required")
    after = None
    seen = set()
    names = []
    while True:
        listing = api("/subreddits/mine/subscriber", {"limit":100, **({"after":after} if after else {})})["data"]
        for child in listing.get("children",[]):
            name = child.get("data",{}).get("display_name")
            if name and NAME.fullmatch(name):
                names.append("r/"+name)
        after = listing.get("after")
        if not after or after in seen: break
        seen.add(after)
    if names: add_targets(" ".join(names))
    log(f"Imported {len(names)} subscribed communities")
