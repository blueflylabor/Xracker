"""Disk-backed archive pages. Source files are owned exclusively by the downloader."""

import fcntl
import json
import logging
import sqlite3
import threading
import time
from collections import OrderedDict, defaultdict
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from archive_core import MANIFEST_FILENAME, MEDIA_EXTS, SYNC_LOCK_FILE, TWEET_ID_RE, VIDEO_EXTS, archive_files


CHAIN_COLORS = [
    "#1d9bf0",
    "#00ba7c",
    "#f91880",
    "#ff7a00",
    "#7856ff",
    "#ffd400",
    "#00d4ff",
    "#f4212e",
]


def extract_text(raw: dict, fallback_txt: str) -> str:
    for key in ("content", "text", "full_text", "tweet"):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return fallback_txt.strip() if fallback_txt.strip() else ""


def extract_author(raw: dict, default_name: str) -> dict:
    author = raw.get("author")
    if isinstance(author, dict):
        handle = author.get("name") or author.get("screen_name") or default_name
        nick = author.get("nick") or handle
        return {"handle": str(handle), "nick": str(nick)}
    if isinstance(author, str) and author:
        return {"handle": author, "nick": author}
    return {"handle": default_name, "nick": default_name}


def to_file_url(rel_posix: str) -> str:
    return "/files/" + "/".join(quote(part) for part in rel_posix.split("/"))


# A live version is readable after its first transaction. A replacement stays
# hidden until its last transaction, including during a restart.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, account TEXT NOT NULL, stamp TEXT NOT NULL,
    live INTEGER NOT NULL, done INTEGER NOT NULL DEFAULT 0,
    cursor INTEGER NOT NULL DEFAULT 0, count INTEGER NOT NULL DEFAULT 0, issues INTEGER NOT NULL DEFAULT 0,
    json_count INTEGER NOT NULL, media_count INTEGER NOT NULL,
    nick TEXT DEFAULT '', user_id TEXT DEFAULT '',
    UNIQUE(account, live)
);
CREATE TABLE IF NOT EXISTS items (
    version INTEGER REFERENCES versions(id) ON DELETE CASCADE,
    pos INTEGER NOT NULL, path TEXT NOT NULL, fingerprint TEXT,
    sort_key TEXT NOT NULL, parent TEXT NOT NULL, payload TEXT NOT NULL,
    PRIMARY KEY(version, pos), UNIQUE(version, path)
);
CREATE INDEX IF NOT EXISTS timeline ON items(sort_key DESC, version, pos);
CREATE INDEX IF NOT EXISTS replies ON items(parent) WHERE parent != '';
CREATE TABLE IF NOT EXISTS matched (
    version INTEGER REFERENCES versions(id) ON DELETE CASCADE, path TEXT NOT NULL,
    PRIMARY KEY(version, path)
) WITHOUT ROWID;
"""


def account_dirs(root):
    return [p for p in root.iterdir() if p.name != "comments" and not p.name.startswith(".")
            and p.is_dir() and not p.is_symlink()]


def source_stamp(directory):
    if directory.is_symlink() or not directory.is_dir():
        raise FileNotFoundError(directory)
    try:
        stat = (directory / MANIFEST_FILENAME).stat()
        return f"manifest:{stat.st_ino}:{stat.st_mtime_ns}:{stat.st_size}"
    except FileNotFoundError:
        stat = directory.stat()
        return f"directory:{stat.st_ino}:{stat.st_mtime_ns}"


def _inventory(directory, stamp):
    """Use just the file inventory for ordering. Never open every post up front."""
    if stamp.startswith("manifest:"):
        data = json.loads((directory / MANIFEST_FILENAME).read_bytes())
        if not isinstance(data, dict) or not isinstance(data.get("files"), list):
            raise ValueError("Invalid archive manifest")
        for entry in data["files"]:
            if not entry.get("present_on_disk", True):
                continue
            path = Path(entry["rel_in_user"])
            if path.is_absolute() or ".." in path.parts or ".archive-index" in path.parts:
                continue
            if path.name != MANIFEST_FILENAME and not path.name.startswith("._"):
                yield path, (entry.get("size"), entry.get("mtime_ns", entry.get("mtime")))
        return

    for path in archive_files(directory):
        yield path.relative_to(directory), None


class _Plan:
    def __init__(self, directory, stamp):
        self.directory = directory
        self.stamp = stamp
        self.files = dict(_inventory(directory, stamp))
        self.posts = []
        self.media = []
        self.by_id = defaultdict(list)
        self.by_stem = defaultdict(list)
        for path in self.files:
            ext = path.suffix.lower()
            if ext == ".json":
                self.posts.append(path)
            elif ext in MEDIA_EXTS:
                self.media.append(path)
                match = TWEET_ID_RE.search(path.stem)
                if match:
                    self.by_id[match[1]].append(path)
                self.by_stem[path.parent, path.stem].append(path)
                if "_" in path.stem:
                    self.by_stem[path.parent, path.stem.rsplit("_", 1)[0]].append(path)
        # A stable tiebreaker is essential for resuming at a persisted cursor.
        self.posts.sort(key=lambda p: (p.name, p.as_posix()), reverse=True)
        self.media.sort(key=lambda p: (p.name, p.as_posix()), reverse=True)

    def attachments(self, path, tid):
        return sorted(set(self.by_id.get(tid, ())).union(self.by_stem.get((path.parent, path.stem), ())))

    def fingerprint(self, path, tid):
        # Without a manifest we can resume a stable directory, but cannot reuse
        # individual records across different directory revisions.
        meta = self.files[path]
        if not meta or None in meta:
            return None
        return json.dumps([meta, self.files.get(path.with_suffix(".txt")),
                           [str(p) for p in self.attachments(path, tid)]])

    def _read(self, path):
        target = (self.directory / path).resolve()
        if self.directory not in target.parents:
            raise ValueError("Archive path outside account")
        return target.read_text(encoding="utf-8")

    def record(self, path, previous):
        folder = self.directory.name
        is_comment = len(path.parts) >= 3 and path.parts[0] == "comments"
        speaker = path.parts[1] if is_comment else folder
        raw = {}
        tid = content = uid = fingerprint = ""
        if path.suffix.lower() == ".json":
            if previous and previous["fingerprint"]:
                cached = json.loads(previous["payload"])
                if previous["fingerprint"] == self.fingerprint(path, cached["tweet_id"]):
                    return cached, previous["fingerprint"], ""
            raw = json.loads(self._read(path))
            if not isinstance(raw, dict):
                raise ValueError("Invalid archive post")
            tail = path.stem.rsplit("_", 1)[-1]
            tid = str(raw.get("tweet_id") or raw.get("id") or (tail if tail.isdigit() else ""))
            content = extract_text(raw, "")
            txt = path.with_suffix(".txt")
            if not content and txt in self.files:
                content = self._read(txt).strip()
            files = self.attachments(path, tid)
            fingerprint = self.fingerprint(path, tid)
            if isinstance(raw.get("author"), dict):
                uid = str(raw["author"].get("id") or "")
        else:
            files = [path]
        author = extract_author(raw, speaker)
        parent = str(raw.get("reply_id") or raw.get("in_reply_to_status_id") or raw.get("reply_to_tweet_id") or "")
        reply_to = str(raw.get("reply_to") or "")
        rel = f"{folder}/{path.as_posix()}"
        media = []
        for file in files:
            name = f"{folder}/{file.as_posix()}"
            media.append({"url": to_file_url(name), "is_video": file.suffix.lower() in VIDEO_EXTS,
                          "name": file.name, "rel": name})
        item = {
            "id": (tid or path.stem) if path.suffix.lower() == ".json" else f"media_{rel}", "tweet_id": tid, **author,
            "folder_speaker": speaker, "is_comment": is_comment,
            "is_reply": bool(parent or reply_to or is_comment), "parent_tweet_id": parent,
            "reply_to_user": reply_to, "date": str(raw.get("date") or path.name[:19].replace("_", " ")),
            "sort_key": path.name, "content": content, "media": media, "rel_file": rel,
            **{key: raw.get(key) for key in ("favorite_count", "retweet_count", "reply_count", "view_count")},
        }
        return item, fingerprint, uid


class ArchivePages:
    """One cooperative writer per viewer. HTTP threads read independent WAL snapshots."""

    def __init__(self, root):
        self.root = root.resolve()
        self.path = self.root / ".archive-pages.sqlite3"
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._scan = threading.Event()
        self._priority = OrderedDict()
        self._plans = OrderedDict()
        self._previews = OrderedDict()
        self._failed = set()
        self._stats = dict(total=0, ready=0, active=1, complete=False, paused=False, failed=0, revision=0)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
        self._worker = threading.Thread(target=self._run, name="archive-pages", daemon=True)
        self._worker.start()

    @contextmanager
    def connection(self, *, read=False):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            if read:
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")
            with db:
                yield db
        finally:
            db.close()

    def close(self):
        self._stop.set()
        self._wake.set()
        self._worker.join(timeout=3)

    def rescan(self):
        self._scan.set()
        self._wake.set()

    def prioritize(self, account):
        with self._lock:
            self._priority[account] = None
            self._priority.move_to_end(account, last=False)
        self._wake.set()

    def status(self):
        with self._lock:
            return dict(self._stats)

    def _wait(self, seconds):
        self._wake.wait(seconds)
        self._wake.clear()

    def _run(self):
        # Keep WAL open between small batches instead of forcing a checkpoint
        # on each last-connection close.
        with self.connection():
            self._process_queue()

    def _process_queue(self):
        jobs = OrderedDict()
        accounts = set()
        ready = set()
        next_scan = 0
        unchecked = OrderedDict()
        while not self._stop.is_set():
            try:
                # The downloader, organizer and deleter take the exclusive side
                # of this gate. Read-only previews can still use a published manifest.
                with SYNC_LOCK_FILE.with_suffix(".pages.lock").open("a") as gate:
                    try:
                        fcntl.flock(gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    except BlockingIOError:
                        with self._lock:
                            self._stats.update(paused=True, complete=False)
                            requested = next(iter(self._priority), None)
                        if requested:
                            self._preview(self.root / requested)
                        self._wait(0.5)
                        continue
                with self._lock:
                    if self._stats["paused"]:
                        self._previews.clear()
                        self._stats["paused"] = False
                        self._scan.set()
                if self._scan.is_set() or (time.monotonic() >= next_scan and not unchecked):
                    self._scan.clear()
                    directories = account_dirs(self.root)
                    accounts = {p.name for p in directories}
                    with self.connection() as db:
                        indexed = {r["account"]: r["stamp"] for r in db.execute(
                            "SELECT account, stamp FROM versions WHERE live AND done")}
                        for row in db.execute("SELECT DISTINCT account FROM versions").fetchall():
                            if row[0] not in accounts and not (self.root / row[0]).exists():
                                db.execute("DELETE FROM versions WHERE account=?", (row[0],))
                    # Check one source at a time so a click can preempt a scan
                    # of thousands of cached accounts on a slow volume.
                    ready = set()
                    unchecked = OrderedDict.fromkeys(p.name for p in directories if p.name in indexed)
                    jobs = OrderedDict.fromkeys([n for n in jobs if n in accounts and n not in unchecked] +
                                                [p.name for p in directories if p.name not in unchecked])
                    with self._lock:
                        self._failed.clear()
                    next_scan = time.monotonic() + 30

                for _ in range(min(16, len(unchecked))):
                    name, _ = unchecked.popitem(last=False)
                    try:
                        if indexed[name] == source_stamp(self.root / name):
                            ready.add(name)
                        else:
                            jobs[name] = None
                    except FileNotFoundError:
                        continue
                with self._lock:
                    name = self._priority.popitem(last=False)[0] if self._priority else None
                if name and (self.root / name).is_dir():
                    unchecked.pop(name, None)
                    accounts.add(name)
                    ready.discard(name)
                    jobs[name] = None
                    jobs.move_to_end(name, last=False)
                with self._lock:
                    self._stats.update(total=len(accounts), ready=len(ready), active=len(jobs) + len(unchecked),
                                       complete=not jobs and not unchecked and not self._failed, failed=len(self._failed), paused=False)
                if not jobs:
                    if unchecked:
                        continue
                    self._wait(max(0, next_scan - time.monotonic()))
                    continue

                name = next(iter(jobs))
                try:
                    if self._step(self.root / name):
                        jobs.pop(name)
                        ready.add(name)
                        self._plans.pop(name, None)
                        with self._lock:
                            self._stats["revision"] += 1
                except FileNotFoundError:
                    jobs.pop(name)
                    self._plans.pop(name, None)
                    if (self.root / name).is_dir():
                        with self._lock:
                            self._failed.add(name)
                except Exception:
                    logging.exception("Archive page batch failed. Will retry on the next scan")
                    jobs.pop(name)
                    self._plans.pop(name, None)
                    with self._lock:
                        self._failed.add(name)
                # Regularly yield to requests and incoming work, even on large archives.
                self._wait(0.025)
            except Exception:
                logging.exception("Unable to check archive pages")
                self._wait(2)

    def _preview(self, directory):
        """Show a small read-only snapshot during a long sync. Never checkpoint it."""
        try:
            stamp = source_stamp(directory)
            if not stamp.startswith("manifest:"):
                return
            name = directory.name
            with self._lock:
                if self._previews.get(name, {}).get("generation") == "preview-" + stamp:
                    return
            with self.connection(read=True) as db:
                if self._versions(db, name).get(1):
                    return
            plan = _Plan(directory, stamp)
            items = []
            for path in (plan.posts or plan.media)[:20]:
                try:
                    items.append(plan.record(path, None)[0])
                except (ValueError, FileNotFoundError):
                    continue
            if items and source_stamp(directory) == stamp:
                with self._lock:
                    self._previews[name] = dict(generation="preview-" + stamp, items=items,
                        disk_json_count=len(plan.posts), disk_media_count=len(plan.media),
                        total_items=len(items), partial=True, refreshing=True, paused=True, ready=True)
                    if len(self._previews) > 2:
                        self._previews.popitem(last=False)
        except (ValueError, OSError):
            # Sources may be in transit. Wait for the normal post-sync scan.
            return

    @staticmethod
    def _versions(db, name):
        return {r["live"]: r for r in db.execute("SELECT * FROM versions WHERE account=?", (name,))}

    def _step(self, directory):
        name = directory.name
        stamp = source_stamp(directory)
        with self.connection(read=True) as db:
            versions = self._versions(db, name)
        live = versions.get(1)
        if live and live["stamp"] == stamp and live["done"]:
            return True

        version = next((v for v in versions.values() if v["stamp"] == stamp), None)
        cursor = version["cursor"] if version else 0
        plan = self._plans.get(name)
        if not plan or plan.stamp != stamp:
            plan = self._plans[name] = _Plan(directory, stamp)
            self._plans.move_to_end(name)
            if len(self._plans) > 2:
                self._plans.popitem(last=False)
        total = len(plan.posts) + len(plan.media)
        if version and (len(plan.posts), len(plan.media)) != (version["json_count"], version["media_count"]):
            raise ValueError("Archive inventory changed during resume")

        # Process posts first. A media file is an independent gallery item only
        # after all posts have had a chance to claim it.
        posts = cursor < len(plan.posts)
        end = min(len(plan.posts), cursor + (64 if cursor else 20)) if posts else min(total, cursor + 256)
        records, matched = [], []
        issues = 0
        nick = uid = ""
        with self.connection(read=True) as db:
            for pos in range(cursor, end):
                if self._stop.is_set():
                    return False
                path = plan.posts[pos] if posts else plan.media[pos - len(plan.posts)]
                rel = f"{name}/{path.as_posix()}"
                if not posts and version and db.execute(
                    "SELECT 1 FROM matched WHERE version=? AND path=?", (version["id"], rel)
                ).fetchone():
                    continue
                previous = None
                if posts and live and live["stamp"] != stamp:
                    previous = db.execute("SELECT payload, fingerprint FROM items WHERE version=? AND path=?",
                                          (live["id"], rel)).fetchone()
                try:
                    item, fingerprint, author_id = plan.record(path, previous)
                except (ValueError, FileNotFoundError):
                    # Isolate a malformed post. Retain its last readable value
                    # on refresh and force a re-read on the next source change.
                    issues += 1
                    if not previous:
                        continue
                    item, fingerprint, author_id = json.loads(previous["payload"]), None, ""
                if posts:
                    matched.extend(m["rel"] for m in item["media"])
                    if item["handle"].lower() == name.lower():
                        nick, uid = item["nick"], author_id or uid
                records.append((rel, fingerprint, item["sort_key"], item["parent_tweet_id"],
                                json.dumps(item, ensure_ascii=False, separators=(",", ":"))))

        # Source parsing is speculative. Validate both the input revision and
        # the checkpoint again before committing, including with two viewers.
        with SYNC_LOCK_FILE.with_suffix(".pages.lock").open("a") as gate:
            try:
                fcntl.flock(gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            with self.connection() as db:
                db.execute("BEGIN IMMEDIATE")
                if self._stop.is_set() or source_stamp(directory) != stamp or self._versions(db, name) != versions:
                    return False
                if version:
                    vid, count = version["id"], version["count"]
                else:
                    db.execute("DELETE FROM versions WHERE account=? AND NOT live", (name,))
                    vid = db.execute(
                        "INSERT INTO versions(account,stamp,live,json_count,media_count,nick,user_id) VALUES(?,?,?,?,?,?,?)",
                        (name, stamp, int(live is None), len(plan.posts), len(plan.media),
                         live["nick"] if live else "", live["user_id"] if live else "")
                    ).lastrowid
                    count = 0
                db.executemany("INSERT INTO items VALUES(?,?,?,?,?,?,?)",
                               ((vid, count + i, *row) for i, row in enumerate(records)))
                db.executemany("INSERT OR IGNORE INTO matched VALUES(?,?)", ((vid, p) for p in matched))
                done = end == total
                db.execute("""UPDATE versions SET cursor=?, count=?, done=?, issues=issues+?,
                              nick=coalesce(nullif(?,''),nick), user_id=coalesce(nullif(?,''),user_id)
                              WHERE id=?""", (end, count + len(records), done, issues, nick, uid, vid))
                if done:
                    db.execute("DELETE FROM matched WHERE version=?", (vid,))
                    db.execute("DELETE FROM versions WHERE account=? AND id!=?", (name, vid))
                    db.execute("UPDATE versions SET live=1 WHERE id=?", (vid,))
                return done

    def profiles(self):
        with self.connection(read=True) as db:
            return {r["account"]: dict(r) for r in db.execute(
                "SELECT account, nick, user_id FROM versions WHERE live")}

    def replies(self, tid, handle):
        with self.connection(read=True) as db:
            return _threads(db, [{"tweet_id": tid, "handle": handle}]).get(tid, [])

    def forget(self, account):
        with self.connection() as db:
            db.execute("DELETE FROM versions WHERE account=?", (account,))
        self.rescan()

    def page(self, directory, offset, limit, generation="", info_only=False, compact=False):
        name = directory.name
        stamp = source_stamp(directory)
        with self.connection(read=True) as db:
            versions = self._versions(db, name)
            live = versions.get(1)
            refreshing = not live or live["stamp"] != stamp or not live["done"]
            with self._lock:
                failed = name in self._failed
                paused = self._stats["paused"]
                preview = self._previews.get(name)
            if refreshing and not failed and not info_only and (not live or offset >= live["count"] or not offset):
                self.prioritize(name)
            if not live or (not live["done"] and generation in ("", "legacy")):
                legacy = _legacy_page(directory, offset, limit, info_only)
                if legacy:
                    return {**legacy, "refreshing": True, "generation": "legacy", "failed": failed,
                            "changed": bool(generation and generation != "legacy")}
            if not live:
                if preview and preview["generation"] == "preview-" + stamp and offset < preview["total_items"]:
                    return {**preview, "items": preview["items"][offset:offset + limit],
                            "changed": bool(generation and generation != preview["generation"])}
                return {"indexing": True, "failed": failed, "paused": paused}
            building = versions.get(0) or live
            result = {
                "paused": paused and refreshing, "issues": live["issues"],
                "generation": str(live["id"]), "refreshing": refreshing, "failed": failed,
                "processed": building["cursor"], "sources": building["json_count"] + building["media_count"],
                "total_items": live["count"], "disk_media_count": live["media_count"],
                "disk_json_count": live["json_count"], "partial": not live["done"],
            }
            if generation and generation != result["generation"]:
                return {**result, "changed": True}
            if info_only:
                return result
            if offset >= live["count"] and not live["done"]:
                return {**result, "indexing": True}
            rows = db.execute("SELECT payload FROM items WHERE version=? AND pos>=? ORDER BY pos LIMIT ?",
                              (live["id"], offset, limit))
            items = [json.loads(r[0]) for r in rows]
            return {**result, "ready": True, "items": items,
                    "thread_replies": {} if compact else _threads(db, items)}

    def search(self, filters, offset, limit):
        query, handle = filters.get("q", "").lower().strip(), filters.get("handle", "").lower().strip().lstrip("@")
        after, before = filters.get("from", ""), filters.get("to", "")
        media, kind, view = (filters.get(key, "") for key in ("media", "kind", "view"))
        conditions = ["v.live"]
        params = []
        if query:
            conditions.append("instr(fold(json_extract(i.payload,'$.content') || ' ' || "
                              "json_extract(i.payload,'$.nick') || ' ' || json_extract(i.payload,'$.handle')), ?)")
            params.append(query)
        if handle:
            conditions.append("instr(fold(json_extract(i.payload,'$.handle')), ?)")
            params.append(handle)
        for operator, value in ((">=", after), ("<=", before)):
            if value:
                conditions.append(f"substr(json_extract(i.payload,'$.date'),1,10) {operator} ?")
                params.append(value)
        if media == "media" or view == "media":
            conditions.append("json_array_length(i.payload,'$.media') > 0")
        if media == "text":
            conditions.append("json_array_length(i.payload,'$.media') = 0")
        if kind == "post" or view == "tweets":
            conditions.append("NOT json_extract(i.payload,'$.is_reply') AND json_extract(i.payload,'$.id') NOT GLOB 'media_*'")
        if kind == "reply" or view == "replies":
            conditions.append("json_extract(i.payload,'$.is_reply')")
        source = " FROM items i JOIN versions v ON v.id=i.version WHERE " + " AND ".join(conditions)
        with self.connection(read=True) as db:
            db.create_function("fold", 1, lambda text: (text or "").lower())
            total = db.execute("SELECT COUNT(*)" + source, params).fetchone()[0]
            rows = db.execute("SELECT v.account, i.payload" + source +
                              " ORDER BY i.sort_key DESC, i.version, i.pos LIMIT ? OFFSET ?", [*params, limit, offset])
            selected = [{**json.loads(r["payload"]), "archive_user": r["account"]} for r in rows]
            return {"items": selected, "thread_replies": {} if filters.get("compact") == "1" else _threads(db, selected),
                    "total": total,
                    "offset": offset, "indexing_accounts": self.status()["active"]}


def _legacy_page(directory, offset, limit, info_only):
    """Serve a valid v3 page immediately while converting an existing archive."""
    cache = directory / ".archive-index"
    try:
        index = json.loads((cache / "index.json").read_bytes())
        if index.get("version") != 3 or index["source_stamp"] != (directory / MANIFEST_FILENAME).stat().st_mtime_ns:
            return None
        gen = str(index["generation"])
        if len(gen) != 20 or not all(c in "0123456789abcdef" for c in gen):
            return None
        size = index["page_size"]
        start = offset // size
        items, replies = [], {}
        stop = start if info_only else min(index["page_count"], (offset + limit - 1) // size + 1)
        for page in range(start, stop):
            data = json.loads((cache / gen / f"page-{page:06d}.json").read_bytes())
            items.extend(data["items"])
            replies.update(data["thread_replies"])
        selected = items[offset % size:offset % size + limit]
        return {"items": selected, "thread_replies": {i["tweet_id"]: replies[i["tweet_id"]] for i in selected
                                                     if i["tweet_id"] in replies},
                "total_items": index["count"], "disk_media_count": index["disk_media_count"],
                "disk_json_count": index["disk_json_count"], "ready": True}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError):
        return None


def _threads(db, items):
    """Follow indexed parents for the requested page, across published accounts."""
    children_map = defaultdict(list)
    parents = {item["tweet_id"] for item in items if item["tweet_id"]}
    visited_parents = set()
    seen = set()
    while parents:
        batch = list(parents)[:400]
        visited_parents.update(batch)
        parents.difference_update(batch)
        marks = ",".join("?" for _ in batch)
        rows = db.execute(f"""SELECT i.payload FROM items i JOIN versions v ON v.id=i.version
                             WHERE v.live AND i.parent!='' AND i.parent IN ({marks}) ORDER BY i.sort_key""", batch)
        for row in rows:
            child = json.loads(row[0])
            tid = child["tweet_id"]
            if tid and tid in seen:
                continue
            seen.add(tid)
            children_map[child["parent_tweet_id"]].append(child)
            if tid and tid not in visited_parents:
                parents.add(tid)

    thread_replies = {}

    def walk_chain(node: dict, chain_id: int, color: str, step: int, parent_handle: str, out_list: list, visited: set[str]):
        tid = node.get("tweet_id") or node.get("id")
        if tid in visited:
            return
        visited.add(tid)
        entry = dict(node)
        entry["chain_id"] = chain_id
        entry["chain_color"] = color
        entry["chain_step"] = step
        entry["reply_target_handle"] = parent_handle
        out_list.append(entry)

        for idx, kid in enumerate(children_map.get(node["tweet_id"], []) if node["tweet_id"] else []):
            if idx == 0:
                walk_chain(kid, chain_id, color, step + 1, node["handle"], out_list, visited)
            else:
                sub_id = chain_id * 100 + idx
                walk_chain(kid, sub_id, CHAIN_COLORS[sub_id % len(CHAIN_COLORS)], 1, node["handle"], out_list, visited)

    for root in items:
        rid = root["tweet_id"]
        if not rid:
            continue
        direct_kids = children_map.get(rid, [])
        if not direct_kids:
            continue
        flat_list: list[dict] = []
        visited = {rid}
        for c_idx, first_reply in enumerate(direct_kids, start=1):
            walk_chain(first_reply, c_idx, CHAIN_COLORS[(c_idx - 1) % len(CHAIN_COLORS)], 1, root["handle"], flat_list, visited)
        flat_list.sort(key=lambda x: (x["chain_id"], x["chain_step"], x["sort_key"]))
        thread_replies[rid] = flat_list

    return thread_replies
