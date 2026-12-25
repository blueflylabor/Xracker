"""Local Redditracker console and CLI."""
import argparse
import contextlib
import json
import mimetypes
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
import time
import urllib.parse
import tracker as t

WEB = Path(__file__).parent / "web"

def archive(key, view, query="", order="desc", limit=60, offset=0):
    table = "comments" if view == "comments" else "posts"
    direction = "ASC" if order == "asc" else "DESC"
    with contextlib.closing(t.connect()) as db:
        rows = db.execute(f"SELECT data FROM {table} WHERE target=? ORDER BY created {direction}", (key,)).fetchall()
    items = [json.loads(r[0]) for r in rows]
    if view == "media": items = [d for d in items if d.get("local_media")]
    if query:
        q = query.casefold()
        items = [d for d in items if q in json.dumps(d, ensure_ascii=False).casefold()]
    return {"items":items[offset:offset+limit], "total":len(items)}

def profiles():
    with contextlib.closing(t.connect()) as db:
        rows = db.execute("SELECT * FROM profiles ORDER BY name").fetchall()
        hist = db.execute("SELECT name,count(*) n FROM history GROUP BY name").fetchall()
    counts = {r["name"]:r["n"] for r in hist}
    return [dict(r) | {"data":json.loads(r["data"]), "tags":json.loads(r["tags"]), "changes":counts.get(r["name"],0)} for r in rows]

def history(key):
    with contextlib.closing(t.connect()) as db:
        rows = db.execute("SELECT stamp,data FROM history WHERE name=? ORDER BY stamp DESC",(key,)).fetchall()
    return [{"stamp":r["stamp"],"data":json.loads(r["data"])} for r in rows]

def update_target(key, active):
    key,_,_ = t.parse_target(key)
    with contextlib.closing(t.connect()) as db, db:
        db.execute("UPDATE targets SET active=? WHERE key=?",(bool(active),key))

def remove_target(key, purge):
    key,_,_ = t.parse_target(key)
    if purge and not isinstance(purge,bool): raise ValueError("Invalid purge")
    with contextlib.closing(t.connect()) as db, db:
        db.execute("DELETE FROM targets WHERE key=?",(key,))
        if purge:
            for table, col in (("posts","target"),("comments","target"),("profiles","name"),("history","name")):
                db.execute(f"DELETE FROM {table} WHERE {col}=?",(key,))

def note(key, text, tags):
    with contextlib.closing(t.connect()) as db, db:
        db.execute("UPDATE profiles SET note=?,tags=? WHERE name=?",(str(text),json.dumps(tags),key))

def refresh_profile(key):
    key,name,kind = t.parse_target(key)
    prefix = "/r/" if kind=="subreddit" else "/user/"
    t.profile(key,t.api(prefix+urllib.parse.quote(name)+"/about")["data"])
    t.log("Profile refreshed: "+key)

def run_extra(fn):
    if not t.RUN_LOCK.acquire(blocking=False): raise ValueError("A sync is already running")
    with t.STATE_LOCK: t.STATE.update(running=True,pending=[])
    def work():
        try: fn()
        except Exception as e: t.log(str(e))
        finally:
            with t.STATE_LOCK: t.STATE["running"]=False
            t.RUN_LOCK.release()
    threading.Thread(target=work,daemon=True).start()

class Handler(BaseHTTPRequestHandler):
    def send_media(self, path):
        size = path.stat().st_size
        start, end = 0, size-1
        header = self.headers.get("Range")
        if header:
            match = re.fullmatch(r"bytes=(\d+)-(\d*)",header)
            if not match:
                return self.json({"error":"Invalid range"},416)
            start = int(match[1])
            end = min(int(match[2]) if match[2] else end,end)
            if start>end:
                return self.json({"error":"Invalid range"},416)
        self.send_response(206 if header else 200)
        self.send_header("Content-Type",mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges","bytes")
        self.send_header("Content-Length",str(end-start+1))
        if header: self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        try:
            with path.open("rb") as f:
                f.seek(start)
                remaining = end-start+1
                while remaining>0:
                    chunk = f.read(min(65536,remaining))
                    if not chunk: break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError,ConnectionResetError):
            pass
    def send(self, code, body, mime):
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(body)))
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' https:; media-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)
    def json(self, data, code=200):
        self.send(code,json.dumps(data,ensure_ascii=False).encode(),"application/json; charset=utf-8")
    def allowed(self):
        host = self.headers.get("Host","").split(":")[0]
        if host not in ("127.0.0.1","localhost"): return False
        origin = self.headers.get("Origin")
        return not origin or origin in ("http://"+self.headers["Host"],)
    def do_GET(self):
        if not self.allowed(): return self.json({"error":"Forbidden"},403)
        u = urllib.parse.urlsplit(self.path)
        q = {k:v[0] for k,v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path=="/api/state":
                with t.STATE_LOCK: state = dict(t.STATE)
                return self.json({"targets":t.targets(),"settings":t.public_settings(),"task":state})
            if u.path=="/api/archive":
                return self.json(archive(q.get("key",""),q.get("view","posts"),q.get("q",""),q.get("order","desc"),60,max(0,int(q.get("offset",0)))))
            if u.path=="/api/profiles": return self.json(profiles())
            if u.path=="/api/history": return self.json(history(q.get("key","")))
            if u.path=="/": path = WEB / "index.html"
            elif u.path in ("/app.js","/lang.js","/styles.css"): path = WEB / u.path[1:]
            elif u.path.startswith("/media/"):
                name = u.path.removeprefix("/media/")
                if not __import__("re").fullmatch(r"[a-f0-9]{64}\.(jpg|png|webp|gif|mp4)",name): return self.json({"error":"Not found"},404)
                path = t.MEDIA / name
            else: return self.json({"error":"Not found"},404)
            if not path.is_file(): return self.json({"error":"Not found"},404)
            if u.path.startswith("/media/"): return self.send_media(path)
            self.send(200,path.read_bytes(),mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        except (ValueError,KeyError,OSError) as e: self.json({"error":str(e)},400)
    def do_POST(self):
        if not self.allowed() or self.headers.get_content_type()!="application/json":
            return self.json({"error":"Forbidden"},403)
        try:
            size = int(self.headers.get("Content-Length","0"))
            if not 0<size<=65536: raise ValueError("Invalid request size")
            d = json.loads(self.rfile.read(size))
            path = urllib.parse.urlsplit(self.path).path
            if path=="/api/add":
                keys = t.add_targets(d["input"])
                if d.get("sync",True): t.start(keys,bool(d.get("full")))
            elif path=="/api/sync":
                keys = d.get("keys") or [r["key"] for r in t.targets() if r["active"]]
                keys = [t.parse_target(k)[0] for k in keys]
                t.start(keys,bool(d.get("full")))
            elif path=="/api/resume":
                with t.STATE_LOCK: keys = list(t.STATE["pending"])
                t.start(keys)
            elif path=="/api/due":
                keys = [r["key"] for r in t.targets() if r["active"] and r["next_run"]<=time.time()]
                if keys: t.start(keys)
                else: raise ValueError("No targets are due")
            elif path=="/api/settings": t.save_settings(d)
            elif path=="/api/check-cookie":
                if t.settings()["auth_method"] != "cookie":
                    raise ValueError("Select and save Cookie authentication first")
                me = t.api("/api/v1/me")
                if not me.get("name"):
                    raise ValueError("Reddit did not recognize the login session")
                return self.json({"ok":True,"username":me["name"]})
            elif path=="/api/target": update_target(d["key"],d["active"])
            elif path=="/api/remove":
                if t.STATE["running"]: raise ValueError("Wait for the current sync")
                remove_target(d["key"],bool(d.get("purge")))
            elif path=="/api/note": note(d["key"],d.get("note",""),d.get("tags",[]))
            elif path=="/api/refresh":
                keys = d.get("keys") or [r["name"] for r in profiles()]
                run_extra(lambda: [refresh_profile(k) for k in keys])
            elif path=="/api/import":
                run_extra(t.import_subscriptions)
            elif path=="/api/comments":
                key,_,_ = t.parse_target(d["key"])
                run_extra(lambda: (t.comments_for(key,d["id"]),t.log("Comments saved")))
            else: return self.json({"error":"Not found"},404)
            self.json({"ok":True})
        except (ValueError,KeyError,TypeError,RuntimeError) as e: self.json({"error":str(e)},400)
    def log_message(self, fmt, *args): pass

def main():
    parser = argparse.ArgumentParser(description="Redditracker local archive")
    sub = parser.add_subparsers(dest="cmd")
    serve = sub.add_parser("serve")
    serve.add_argument("--port",type=int,default=8766)
    sync = sub.add_parser("sync")
    sync.add_argument("targets",nargs="*")
    sync.add_argument("--full",action="store_true")
    sub.add_parser("status")
    args = parser.parse_args()
    t.init()
    if args.cmd=="sync":
        keys = t.add_targets(" ".join(args.targets)) if args.targets else [r["key"] for r in t.targets() if r["active"]]
        for key in keys:
            t.sync_one(key,args.full)
        print("\n".join(t.STATE["logs"]))
    elif args.cmd=="status":
        print(json.dumps(t.targets(),ensure_ascii=False,indent=2))
    else:
        port = getattr(args,"port",8766)
        threading.Thread(target=t.scheduler,daemon=True).start()
        print(f"Redditracker: http://127.0.0.1:{port}",flush=True)
        try:
            with ThreadingHTTPServer(("127.0.0.1",port),Handler) as server:
                server.serve_forever()
        except KeyboardInterrupt: pass
        finally: t.STOP.set()

if __name__=="__main__": main()
