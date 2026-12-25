import argparse
import base64
import hashlib
import hmac
import ipaddress
import json
import mimetypes
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse
from cli_i18n import LocalizedArgumentParser, activate_cli_locale

from archive_core import (
    load_targets,
    run_gallery_dl,
    BASE_DIR,
    CONTENT_ROOT,
    MANIFEST_FILENAME,
    MEDIA_EXTS,
    SYNC_LOCK_FILE,
    SYNC_LOG_FILE,
    TARGETS_FILE,
    TWEET_ID_RE,
    VIDEO_EXTS,
    auto_organize,
    delete_account_everywhere,
    estimate_sync_workload,
    get_pending_resume_targets,
    get_targets_summary,
    get_token_status,
    load_sync_state,
    parse_targets_batch,
    refresh_user_manifest,
    resolve_disk_dir_name,
    resume_previous_sync,
    run_batch_targets,
    save_tokens,
    sync_all_targets,
    sync_lock,
)
from schedule_sync import (
    get_schedule_status,
    install_schedule,
    run_due_smart_sync,
    uninstall_schedule,
    update_schedule_config,
)
from profile_store import (
    load_profiles_store,
    fetch_profiles_online,
    import_following_profiles,
    list_profiles_for_api,
    purge_non_following_profiles,
    refresh_all_profiles_online,
    sync_profiles_from_local,
    update_profile_note,
)

_archive_locks_guard = threading.Lock()
_archive_key_locks: dict[tuple, threading.Lock] = {}
_archive_warm_lock = threading.Lock()
_archive_warm_state = {"total": 0, "ready": 0, "active": 0, "complete": False}
_archive_warm_ready_paths: set[str] = set()
_archive_warm_executor = None
_archive_content_root = CONTENT_ROOT
_archive_index_lock = threading.RLock()
_archive_index_meta: dict[str, dict] = {}
_archive_index_futures: dict[str, object] = {}
_ARCHIVE_PAGE_SIZE = 100

WEB_DIR = BASE_DIR / "web"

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


def _collect_files_from_manifest(user_dir: Path) -> tuple[list[Path], list[Path]]:
    """优先从 archive_manifest.json 读取在盘文件；若无则自动扫描并生成清单。"""
    manifest_path = user_dir / MANIFEST_FILENAME
    manifest_data = None
    if manifest_path.exists():
        try:
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest_data = None

    if not manifest_data or not isinstance(manifest_data.get("files"), list):
        manifest_data = refresh_user_manifest(user_dir) or {"files": []}

    all_media: list[Path] = []
    json_files: list[Path] = []
    for item in manifest_data.get("files", []):
        if not item.get("present_on_disk", True):
            continue
        rel = item.get("rel_in_user")
        if not rel:
            continue
        fp = user_dir / rel
        if not fp.is_file():
            continue
        ext = fp.suffix.lower()
        if ext == ".json":
            json_files.append(fp)
        elif ext in MEDIA_EXTS:
            all_media.append(fp)

    all_media.sort(key=lambda p: p.name)
    return all_media, json_files


def fetch_conversation_replies(tweet_id: str) -> list[dict]:
    if not tweet_id.isdigit() or len(tweet_id) > 25:
        raise ValueError("Invalid tweet ID")
    proc = run_gallery_dl(
        f"https://x.com/i/web/status/{tweet_id}",
        extra_args=["-j", "-o", "extractor.twitter.conversations=accessible"],
    )
    if proc.returncode:
        raise RuntimeError("Unable to fetch conversation from X. Check your token and connection.")
    entries = json.loads(proc.stdout)
    nodes = {}
    for entry in entries:
        if not isinstance(entry, list) or not isinstance(entry[-1], dict):
            continue
        raw = entry[-1]
        tid = str(raw.get("tweet_id") or "")
        parent = str(raw.get("reply_id") or "")
        if not tid or tid == "0":
            continue
        author = extract_author(raw, "unknown")
        nodes[tid] = {
            "tweet_id": tid, "id": tid, "parent_tweet_id": parent,
            "handle": author["handle"], "nick": author["nick"],
            "content": extract_text(raw, ""), "date": str(raw.get("date") or ""),
            "media": [], "reply_count": raw.get("reply_count"),
            "retweet_count": raw.get("retweet_count"), "favorite_count": raw.get("favorite_count"),
            "view_count": raw.get("view_count"),
        }
    result = []
    seen = {tweet_id}
    queue = [(tweet_id, 0)]
    while queue:
        parent, depth = queue.pop(0)
        for tid, node in nodes.items():
            if tid in seen or node["parent_tweet_id"] != parent:
                continue
            seen.add(tid)
            result.append({**node, "chain_step": depth + 1, "chain_id": depth + 1,
                           "chain_color": CHAIN_COLORS[(depth) % len(CHAIN_COLORS)],
                           "reply_target_handle": nodes.get(parent, {}).get("handle", "")})
            queue.append((tid, depth + 1))
    return result


@lru_cache(maxsize=128)
def _cached_archive_items(directory: str, manifest_stamp: int) -> list[dict]:
    return build_archive_data(Path(directory), include_external=False)["items"]


def build_archive_data(user_dir: Path, include_external: bool = True) -> dict:
    """Return cached archive data until the user's archive manifest changes."""
    if not user_dir.exists() or not user_dir.is_dir():
        return {"items": [], "thread_replies": {}, "disk_media_count": 0, "disk_json_count": 0}
    manifest = user_dir / MANIFEST_FILENAME
    try:
        stamp = manifest.stat().st_mtime_ns if manifest.exists() else user_dir.stat().st_mtime_ns
    except OSError:
        stamp = 0
    sibling_stamps = ()
    if include_external:
        siblings = []
        try:
            for sibling in user_dir.parent.iterdir():
                if sibling.is_dir() and sibling != user_dir and sibling.name != "comments":
                    sibling_manifest = sibling / MANIFEST_FILENAME
                    siblings.append((str(sibling), sibling_manifest.stat().st_mtime_ns if sibling_manifest.exists() else sibling.stat().st_mtime_ns))
        except OSError:
            pass
        sibling_stamps = tuple(sorted(siblings))
    key = (str(user_dir), include_external, stamp, sibling_stamps)
    lock_key = (str(user_dir), include_external)
    with _archive_locks_guard:
        key_lock = _archive_key_locks.setdefault(lock_key, threading.Lock())
    with key_lock:
        result = _cached_build_archive_data(*key)
    if include_external:
        with _archive_warm_lock:
            _archive_warm_ready_paths.add(str(user_dir))
            _archive_warm_state["ready"] = len(_archive_warm_ready_paths)
            _archive_warm_state["active"] = max(0, _archive_warm_state["total"] - _archive_warm_state["ready"])
            _archive_warm_state["complete"] = _archive_warm_state["ready"] >= _archive_warm_state["total"]
    return result


@lru_cache(maxsize=256)
def _cached_build_archive_data(user_dir: str, include_external: bool, stamp: int, sibling_stamps: tuple) -> dict:
    return _build_archive_data_uncached(Path(user_dir), include_external)


def warm_archive_cache(content_root: Path) -> None:
    """Maintain per-account disk page indexes without blocking HTTP requests."""
    global _archive_warm_executor, _archive_content_root
    _archive_content_root = content_root
    directories = [p for p in content_root.iterdir() if p.is_dir() and p.name != "comments"]
    with _archive_warm_lock:
        _archive_warm_ready_paths.clear()
        _archive_warm_state.update(total=len(directories), ready=0, active=int(bool(directories)), complete=not directories)
    if not directories:
        return
    if _archive_warm_executor is None or getattr(_archive_warm_executor, "_shutdown", False):
        _archive_warm_executor = ThreadPoolExecutor(max_workers=min(4, len(directories)), thread_name_prefix="archive-index")
    threading.Thread(target=_check_archive_indexes, args=(directories,), daemon=True, name="archive-index-check").start()


def _check_archive_indexes(directories: list[Path]) -> None:
    for directory in directories:
        index = _get_archive_index(directory)
        if index and _archive_index_is_current(directory, index):
            with _archive_warm_lock:
                _archive_warm_ready_paths.add(str(directory))
                _archive_warm_state["ready"] = len(_archive_warm_ready_paths)
            continue
        _queue_archive_index(directory)
    with _archive_warm_lock:
        _archive_warm_state["active"] = max(0, _archive_warm_state["active"] - 1)
        _archive_warm_state["complete"] = _archive_warm_state["active"] == 0


def _archive_signature(user_dir: Path) -> tuple[int, tuple]:
    stamp = _archive_user_stamp(user_dir)
    siblings = []
    try:
        for sibling in user_dir.parent.iterdir():
            if sibling.is_dir() and sibling != user_dir and sibling.name != "comments":
                mf = sibling / MANIFEST_FILENAME
                siblings.append((str(sibling), mf.stat().st_mtime_ns if mf.exists() else sibling.stat().st_mtime_ns))
    except OSError:
        pass
    return stamp, tuple(sorted(siblings))


def _archive_user_stamp(user_dir: Path) -> int:
    manifest = user_dir / MANIFEST_FILENAME
    try:
        return manifest.stat().st_mtime_ns if manifest.exists() else user_dir.stat().st_mtime_ns
    except OSError:
        return 0


def _archive_index_dir(user_dir: Path) -> Path:
    return user_dir / ".archive-index"


def _get_archive_index(user_dir: Path) -> dict | None:
    key = str(user_dir)
    with _archive_index_lock:
        cached = _archive_index_meta.get(key)
        if cached is not None:
            return cached
        index_path = _archive_index_dir(user_dir) / "index.json"
        try:
            cached = json.loads(index_path.read_text(encoding="utf-8"))
            if cached.get("version") == 1:
                _archive_index_meta[key] = cached
                return cached
        except (OSError, ValueError, AttributeError):
            return None
    return None


def _archive_index_is_current(user_dir: Path, index: dict, check_siblings: bool = True) -> bool:
    if index.get("source_stamp") != _archive_user_stamp(user_dir):
        return False
    if not check_siblings:
        return True
    _, siblings = _archive_signature(user_dir)
    return not check_siblings or index.get("sibling_stamps") == [list(v) for v in siblings]


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + f".{threading.get_ident()}.tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(temp, path)


def _queue_archive_index(user_dir: Path) -> None:
    key = str(user_dir)
    with _archive_index_lock:
        existing = _archive_index_futures.get(key)
        if existing and not existing.done():
            return
        global _archive_warm_executor
        if _archive_warm_executor is None or getattr(_archive_warm_executor, "_shutdown", False):
            _archive_warm_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="archive-index")
        stamp, siblings = _archive_signature(user_dir)
        generation = hashlib.sha256(json.dumps([stamp, siblings], ensure_ascii=False).encode()).hexdigest()[:20]
        with _archive_warm_lock:
            _archive_warm_state["active"] += 1
            _archive_warm_state["complete"] = False
        future = _archive_warm_executor.submit(_build_archive_index, user_dir, stamp, siblings, generation)
        _archive_index_futures[key] = future
        future.add_done_callback(lambda f, k=key: _archive_index_finished(k, f))


def _archive_index_finished(key: str, future) -> None:
    with _archive_index_lock:
        _archive_index_futures.pop(key, None)
    with _archive_warm_lock:
        _archive_warm_state["active"] = max(0, _archive_warm_state["active"] - 1)
        _archive_warm_state["complete"] = _archive_warm_state["active"] == 0


def _build_archive_index(user_dir: Path, stamp: int, siblings: tuple, generation: str) -> None:
    built = _build_archive_data_uncached(user_dir, include_external=True)
    items = built.get("items", [])
    generation_dir = _archive_index_dir(user_dir) / generation
    page_count = (len(items) + _ARCHIVE_PAGE_SIZE - 1) // _ARCHIVE_PAGE_SIZE
    for page_no in range(page_count):
        page_items = items[page_no * _ARCHIVE_PAGE_SIZE:(page_no + 1) * _ARCHIVE_PAGE_SIZE]
        replies = {item["tweet_id"]: built.get("thread_replies", {}).get(item["tweet_id"], [])
                   for item in page_items if item.get("tweet_id") and item["tweet_id"] in built.get("thread_replies", {})}
        _write_json_atomic(generation_dir / f"page-{page_no:06d}.json", {"items": page_items, "thread_replies": replies})
    actual_stamp, actual_siblings = _archive_signature(user_dir)
    index = {"version": 1, "generation": generation, "source_stamp": actual_stamp,
             "sibling_stamps": [list(v) for v in actual_siblings], "count": len(items),
             "disk_media_count": built.get("disk_media_count", 0), "disk_json_count": built.get("disk_json_count", 0),
             "page_size": _ARCHIVE_PAGE_SIZE, "page_count": page_count}
    _write_json_atomic(_archive_index_dir(user_dir) / "index.json", index)
    with _archive_index_lock:
        _archive_index_meta[str(user_dir)] = index
    with _archive_warm_lock:
        _archive_warm_ready_paths.add(str(user_dir))
        _archive_warm_state["ready"] = len(_archive_warm_ready_paths)


def _read_archive_page(user_dir: Path, index: dict, offset: int, limit: int) -> dict:
    first_page = offset // _ARCHIVE_PAGE_SIZE
    last_page = (offset + limit - 1) // _ARCHIVE_PAGE_SIZE if limit else first_page
    items, replies = [], {}
    for page_no in range(first_page, min(last_page + 1, int(index.get("page_count", 0)))):
        path = _archive_index_dir(user_dir) / index["generation"] / f"page-{page_no:06d}.json"
        try:
            page = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"ready": False}
        items.extend(page.get("items", []))
        replies.update(page.get("thread_replies", {}))
    local_offset = offset - first_page * _ARCHIVE_PAGE_SIZE
    selected = items[local_offset:local_offset + limit]
    ids = {str(item.get("tweet_id", "")) for item in selected}
    return {"ready": True, "items": selected, "thread_replies": {tid: replies[tid] for tid in ids if tid in replies},
            "total_items": int(index.get("count", 0)), "disk_media_count": int(index.get("disk_media_count", 0)),
            "disk_json_count": int(index.get("disk_json_count", 0))}


def _build_archive_data_uncached(user_dir: Path, include_external: bool = True) -> dict:
    if not user_dir.exists() or not user_dir.is_dir():
        return {"items": [], "thread_replies": {}, "disk_media_count": 0, "disk_json_count": 0}

    content_root = user_dir.parent
    all_media, json_files = _collect_files_from_manifest(user_dir)

    media_by_tweet_id: dict[str, list[Path]] = {}
    media_by_dir_stem: dict[tuple[Path, str], list[Path]] = {}
    for mf in all_media:
        m = TWEET_ID_RE.search(mf.stem)
        if m:
            media_by_tweet_id.setdefault(m.group(1), []).append(mf)
        stem_prefix = mf.stem.rsplit("_", 1)[0] if "_" in mf.stem else mf.stem
        media_by_dir_stem.setdefault((mf.parent, mf.stem), []).append(mf)
        media_by_dir_stem.setdefault((mf.parent, stem_prefix), []).append(mf)

    items = []
    used_media: set[Path] = set()

    for jf in json_files:
        try:
            raw = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            raw = {}

        rel_parts = jf.relative_to(user_dir).parts
        is_comment = len(rel_parts) >= 3 and rel_parts[0] == "comments"
        folder_speaker = rel_parts[1] if is_comment else user_dir.name

        tweet_id = str(raw.get("tweet_id") or raw.get("id") or "")
        if not tweet_id and "_" in jf.stem:
            tail = jf.stem.rsplit("_", 1)[-1]
            if tail.isdigit():
                tweet_id = tail

        parent_id_raw = (
            raw.get("reply_id")
            or raw.get("in_reply_to_status_id")
            or raw.get("reply_to_tweet_id")
        )
        parent_tweet_id = str(parent_id_raw) if parent_id_raw else ""
        reply_to_user = str(raw.get("reply_to") or "")

        txt_file = jf.with_suffix(".txt")
        txt_content = ""
        if txt_file.is_file():
            try:
                txt_content = txt_file.read_text(encoding="utf-8")
            except Exception:
                pass

        matched_files: list[Path] = []
        seen_mf: set[Path] = set()
        if tweet_id and tweet_id in media_by_tweet_id:
            for mf in media_by_tweet_id[tweet_id]:
                rp = mf.resolve()
                if rp not in seen_mf:
                    seen_mf.add(rp)
                    matched_files.append(mf)
        for mf in media_by_dir_stem.get((jf.parent, jf.stem), []):
            rp = mf.resolve()
            if rp not in seen_mf:
                seen_mf.add(rp)
                matched_files.append(mf)

        media_list = []
        for mf in matched_files:
            used_media.add(mf.resolve())
            rel_posix = mf.relative_to(content_root).as_posix()
            media_list.append({
                "url": to_file_url(rel_posix),
                "is_video": mf.suffix.lower() in VIDEO_EXTS,
                "name": mf.name,
                "rel": rel_posix,
            })

        author_info = extract_author(raw, folder_speaker)
        items.append({
            "id": tweet_id or jf.stem,
            "tweet_id": tweet_id,
            "handle": author_info["handle"],
            "nick": author_info["nick"],
            "folder_speaker": folder_speaker,
            "is_comment": is_comment,
            "is_reply": bool(parent_tweet_id or reply_to_user or is_comment),
            "parent_tweet_id": parent_tweet_id,
            "reply_to_user": reply_to_user,
            "date": str(raw.get("date") or jf.name[:19].replace("_", " ")),
            "sort_key": jf.name,
            "content": extract_text(raw, txt_content),
            "media": media_list,
            "rel_file": jf.relative_to(content_root).as_posix(),
            "favorite_count": raw.get("favorite_count"),
            "retweet_count": raw.get("retweet_count"),
            "reply_count": raw.get("reply_count"),
            "view_count": raw.get("view_count"),
        })

    for mf in sorted(all_media, key=lambda p: p.name, reverse=True):
        if mf.resolve() in used_media:
            continue
        rel_parts = mf.relative_to(user_dir).parts
        is_comment = len(rel_parts) >= 3 and rel_parts[0] == "comments"
        folder_speaker = rel_parts[1] if is_comment else user_dir.name
        rel_posix = mf.relative_to(content_root).as_posix()
        items.append({
            "id": f"media_{rel_posix}",
            "tweet_id": "",
            "handle": folder_speaker,
            "nick": folder_speaker,
            "folder_speaker": folder_speaker,
            "is_comment": is_comment,
            "is_reply": False,
            "parent_tweet_id": "",
            "reply_to_user": "",
            "date": mf.name[:19].replace("_", " "),
            "sort_key": mf.name,
            "content": "",
            "media": [{
                "url": to_file_url(rel_posix),
                "is_video": mf.suffix.lower() in VIDEO_EXTS,
                "name": mf.name,
                "rel": rel_posix,
            }],
            "rel_file": rel_posix,
            "favorite_count": None,
            "retweet_count": None,
            "reply_count": None,
            "view_count": None,
        })

    items.sort(key=lambda x: x["sort_key"], reverse=True)

    if not include_external:
        return {"items": items}

    # Replies can be archived under another account's directory. Keep the
    # timeline scoped to the selected account, while linking all archived replies.
    thread_items = list(items)
    if include_external:
        for sibling in content_root.iterdir():
            if sibling.is_dir() and sibling != user_dir and sibling.name != "comments":
                manifest = sibling / MANIFEST_FILENAME
                stamp = manifest.stat().st_mtime_ns if manifest.exists() else sibling.stat().st_mtime_ns
                thread_items.extend(_cached_archive_items(str(sibling), stamp))
    by_tweet_id = {it["tweet_id"]: it for it in thread_items if it["tweet_id"]}
    children_map: dict[str, list[dict]] = {}
    seen_reply_ids: set[str] = set()
    for it in thread_items:
        if it["tweet_id"] and it["tweet_id"] in seen_reply_ids:
            continue
        if it["tweet_id"]:
            seen_reply_ids.add(it["tweet_id"])
        pid = it["parent_tweet_id"]
        if pid and pid != it["tweet_id"]:
            children_map.setdefault(pid, []).append(it)
    for pid in children_map:
        children_map[pid].sort(key=lambda x: x["sort_key"])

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

    return {
        "items": items,
        "thread_replies": thread_replies,
        "disk_media_count": len(all_media),
        "disk_json_count": len(json_files),
    }


class WebSchedule:
    def __init__(self, tasks):
        self.tasks = tasks
        self.stop_event = threading.Event()
        self.thread = None

    @property
    def running(self):
        return bool(self.thread and self.thread.is_alive() and not self.stop_event.is_set())

    def start(self):
        if self.running:
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread and self.thread is not threading.current_thread():
            self.thread.join()

    def _loop(self):
        from datetime import datetime
        from schedule_sync import load_schedule_config, _compute_per_user_schedule
        while not self.stop_event.is_set():
            try:
                cfg = load_schedule_config()
                now = datetime.now()
                daily_ready = cfg["mode"] != "daily" or now.strftime("%H:%M") >= cfg["daily_time"]
                if daily_ready and not self.tasks.status()["running"] and any(r["is_due"] for r in _compute_per_user_schedule(cfg)):
                    self.tasks.start_due_smart_sync()
            except Exception:
                import logging
                logging.exception("Scheduled sync check failed")
            self.stop_event.wait(30)


class TaskManager:
    """管理 Web 端触发的后台抓取/批量/续传任务状态。"""

    def __init__(self):
        self._lock = threading.Lock()
        self.running = False
        self.task_name = ""
        self.last_result: dict | None = None
        self.last_error: str | None = None

    def _spawn(self, label: str, fn) -> tuple[bool, str]:
        with self._lock:
            if self.running:
                return False, f"已有任务运行中: {self.task_name}"
            self.running = True
            self.task_name = label
            self.last_error = None

        def _runner():
            try:
                res = fn()
                with self._lock:
                    self.last_result = res
            except Exception as exc:
                with self._lock:
                    self.last_error = str(exc)
            finally:
                try:
                    warm_archive_cache(_archive_content_root)
                except Exception:
                    pass
                with self._lock:
                    self.running = False

        threading.Thread(target=_runner, daemon=True).start()
        return True, f"已开始后台{label}"

    def start_fetch(self, raw_target: str, incremental: bool = True) -> tuple[bool, str]:
        targets = parse_targets_batch(raw_target)
        if not targets:
            return False, "请输入至少一个用户名或链接"
        label = f"抓取 {targets[0]}" if len(targets) == 1 else f"批量抓取 ({len(targets)} 个)"
        return self._spawn(label, lambda: run_batch_targets(targets, incremental=incremental, mode_label=label))

    def start_sync_all(self, incremental: bool = True) -> tuple[bool, str]:
        return self._spawn("全量增量同步", lambda: sync_all_targets(incremental=incremental))

    def start_resume(self, incremental: bool = True) -> tuple[bool, str]:
        pending = get_pending_resume_targets()
        if not pending:
            return False, "没有待继续的未完成列表"
        return self._spawn(f"继续上次 ({len(pending)} 个)", lambda: resume_previous_sync(incremental=incremental))

    def start_profile_fetch(self, raw_target: str) -> tuple[bool, str]:
        targets = parse_targets_batch(raw_target)
        if not targets:
            return False, "请输入至少一个用户名"
        label = f"获取名片 ({len(targets)} 个)"
        return self._spawn(label, lambda: fetch_profiles_online(targets))

    def start_following_import(self, account: str) -> tuple[bool, str]:
        clean = account.strip()
        if not clean:
            return False, "请输入要导入关注列表的 X 账号"
        return self._spawn(f"导入 {clean} 关注列表", lambda: import_following_profiles(clean))

    def start_refresh_all_profiles(self, only_following: bool = True) -> tuple[bool, str]:
        label = "刷新已关注资料" if only_following else "刷新全部档案资料"
        return self._spawn(label, lambda: refresh_all_profiles_online(only_following=only_following))

    def start_due_smart_sync(self, force_all: bool = False) -> tuple[bool, str]:
        label = "执行全部定时列表" if force_all else "执行到期智能同步"
        return self._spawn(label, lambda: run_due_smart_sync(force_all=force_all))

    def status(self) -> dict:
        logs = []
        if SYNC_LOG_FILE.exists():
            try:
                logs = SYNC_LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-30:]
            except Exception:
                pass
        with self._lock:
            return {
                "running": self.running,
                "task_name": self.task_name,
                "last_result": self.last_result,
                "last_error": self.last_error,
                "sync_state": load_sync_state(),
                "pending_resume": get_pending_resume_targets(),
                "recent_logs": logs,
            }


def _parse_range_header(range_header: str, file_size: int) -> tuple[int, int] | None:
    if not range_header or not range_header.startswith("bytes="):
        return None
    spec = range_header[len("bytes="):].split(",")[0].strip()
    if "-" not in spec:
        return None
    start_s, end_s = spec.split("-", 1)
    try:
        if not start_s:
            suffix = int(end_s)
            if suffix <= 0:
                return None
            start, end = max(0, file_size - suffix), file_size - 1
        else:
            start = int(start_s)
            end = int(end_s) if end_s else file_size - 1
        if start < 0 or start >= file_size or end < start:
            return None
        return start, min(end, file_size - 1)
    except ValueError:
        return None


_API_EN_TRANSLATIONS = {
    "缺少 target 参数": "Missing target parameter",
    "auth_token 和 ct0 不能为空": "auth_token and ct0 are required",
    "未知 action": "Unknown action",
    "请输入至少一个用户名或链接": "Enter at least one username or URL",
    "请输入至少一个用户名": "Enter at least one username",
    "请输入要导入关注列表的 X 账号": "Enter the X account whose following list you want to import",
    "没有待继续的未完成列表": "There is no unfinished list to resume",
    "已有任务运行中": "A task is already running",
    "已开始后台": "Background task started: ",
    "抓取": "Download",
    "批量抓取": "Batch download",
    "全量增量同步": "Sync all accounts",
    "刷新已关注资料": "Refresh followed profiles",
    "刷新全部档案资料": "Refresh all profiles",
    "执行全部定时列表": "Run all scheduled accounts",
    "执行到期智能同步": "Run due scheduled syncs",
    "获取名片": "Fetch profiles",
    "导入": "Import",
    "关注列表": "following list",
    "继续上次": "Resume previous task",
    "智能跟踪（每 ": "Smart schedule (every ",
    "h 检查到期账号）": "h; check due accounts)",
    "自定义间隔（每 ": "Custom interval (every ",
    " 小时）": " hours)",
    "每天 ": "Daily at ",
    " 自动同步": " scheduled sync",
    "未配置系统定时": "No system schedule configured",
    " 个": " accounts",
}


def _translate_api_message(value: str) -> str:
    result = value
    for source, target in sorted(_API_EN_TRANSLATIONS.items(), key=lambda item: len(item[0]), reverse=True):
        result = result.replace(source, target)
    return result


def make_handler(content_root: Path, task_mgr: TaskManager, web_schedule=None):
    web_schedule = web_schedule or WebSchedule(task_mgr)

    def schedule_status():
        status = get_schedule_status()
        if web_schedule.running:
            status.update(loaded=True, installed=False, schedule_desc="Web schedule running until server exits")
        return status
    web_user = os.environ.get("XRACK_WEB_USER", "")
    web_password = os.environ.get("XRACK_WEB_PASSWORD", "")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                if not self._authorized():
                    return
                self._handle_get()
            except (BrokenPipeError, ConnectionResetError):
                return

        def do_POST(self):
            try:
                if not self._authorized():
                    return
                self._handle_post()
            except (BrokenPipeError, ConnectionResetError):
                return

        def _authorized(self) -> bool:
            if not web_user and not web_password:
                return True
            header = self.headers.get("Authorization", "")
            scheme, _, encoded = header.partition(" ")
            try:
                decoded = base64.b64decode(encoded, validate=True).decode("utf-8") if scheme.lower() == "basic" else ""
            except (ValueError, UnicodeDecodeError):
                decoded = ""
            expected = f"{web_user}:{web_password}"
            if hmac.compare_digest(decoded, expected):
                return True
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="XRack", charset="UTF-8"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False

        def _handle_get(self):
            parsed = urlparse(self.path)
            path = parsed.path
            qs = parse_qs(parsed.query)
            if path == "/api/health":
                with _archive_warm_lock:
                    cache = dict(_archive_warm_state)
                self._send_json({"online": True, "archive_cache": cache})
                return

            if path == "/":
                self._serve_file_direct(WEB_DIR / "index.html", "text/html; charset=utf-8")
                return

            if path == "/profiles":
                self._serve_file_direct(WEB_DIR / "profiles.html", "text/html; charset=utf-8")
                return

            if path == "/manage":
                self._serve_file_direct(WEB_DIR / "manage.html", "text/html; charset=utf-8")
                return

            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                target = (WEB_DIR / rel).resolve()
                if WEB_DIR.resolve() not in target.parents or not target.is_file():
                    self.send_error(404)
                    return
                ctype, _ = mimetypes.guess_type(str(target))
                if target.suffix == ".js":
                    ctype = "application/javascript; charset=utf-8"
                elif target.suffix == ".css":
                    ctype = "text/css; charset=utf-8"
                self._serve_file_direct(target, ctype or "application/octet-stream")
                return

            if path == "/api/users":
                directories = [p for p in content_root.iterdir() if p.is_dir() and p.name != "comments"]
                disk = {p.name.lower(): p for p in directories}
                ordered = []
                for name in load_targets(content_root=content_root):
                    directory = disk.pop(name.lower(), None)
                    if directory:
                        ordered.append(directory)
                ordered.extend(sorted(disk.values(), key=lambda p: (getattr(p.stat(), "st_birthtime", p.stat().st_mtime), p.name.lower())))
                users = [p.name for p in ordered]
                if qs.get("details") == ["1"]:
                    profiles = load_profiles_store().get("profiles", {}).values()
                    lookup = {str(p.get("current", {}).get("name", "")).lower(): p.get("current", {}) for p in profiles}
                    details = []
                    for directory in ordered:
                        name = directory.name
                        profile = lookup.get(name.lower(), {})
                        uid, nick = str(profile.get("user_id") or ""), profile.get("nick") or ""
                        if not uid or not nick:
                            for file in directory.glob("*.json"):
                                if file.name == MANIFEST_FILENAME:
                                    continue
                                try:
                                    author = json.loads(file.read_text(encoding="utf-8")).get("author", {})
                                    if isinstance(author, dict) and str(author.get("name", "")).lower() == name.lower():
                                        uid = uid or str(author.get("id") or "")
                                        nick = nick or author.get("nick") or ""
                                        break
                                except (OSError, ValueError, AttributeError):
                                    continue
                        details.append({"name": name, "user_id": uid, "nick": nick})
                    users = details
                self._send_json(users)
                return

            if path == "/api/data":
                user = qs.get("user", [""])[0]
                resolved = resolve_disk_dir_name(content_root, user)
                user_dir = content_root / resolved
                offset = max(0, int(qs.get("offset", ["0"])[0]))
                limit = min(100, max(1, int(qs.get("limit", ["40"])[0])))
                index = _get_archive_index(user_dir)
                if index is None:
                    _queue_archive_index(user_dir)
                    self._send_json({"indexing": True, "message": "Preparing archive pages"}, status=202)
                    return
                if not _archive_index_is_current(user_dir, index, check_siblings=False):
                    _queue_archive_index(user_dir)
                page = _read_archive_page(user_dir, index, offset, limit)
                if not page.get("ready"):
                    _queue_archive_index(user_dir)
                    self._send_json({"indexing": True, "message": "Refreshing archive pages"}, status=202)
                    return
                self._send_json(page)
                return

            if path == "/api/search":
                query = qs.get("q", [""])[0].strip().lower()
                handle = qs.get("handle", [""])[0].strip().lstrip("@").lower()
                date_from = qs.get("from", [""])[0]
                date_to = qs.get("to", [""])[0]
                media = qs.get("media", [""])[0]
                kind = qs.get("kind", [""])[0]
                view = qs.get("view", [""])[0]
                offset = max(0, int(qs.get("offset", ["0"])[0]))
                limit = min(100, max(1, int(qs.get("limit", ["40"])[0])))
                users = [p for p in content_root.iterdir() if p.is_dir() and p.name != "comments"]
                matches = []
                indexing_accounts = 0
                for directory in users:
                    index = _get_archive_index(directory)
                    if index is None:
                        indexing_accounts += 1
                        _queue_archive_index(directory)
                        continue
                    if not _archive_index_is_current(directory, index, check_siblings=False):
                        indexing_accounts += 1
                        _queue_archive_index(directory)
                    for page_no in range(int(index.get("page_count", 0))):
                        page = _read_archive_page(directory, index, page_no * _ARCHIVE_PAGE_SIZE, _ARCHIVE_PAGE_SIZE)
                        if not page.get("ready"):
                            indexing_accounts += 1
                            break
                        for item in page.get("items", []):
                            if query and query not in (str(item.get("content", "")).lower() + " " + str(item.get("nick", "")).lower() + " " + str(item.get("handle", "")).lower()):
                                continue
                            if handle and handle not in str(item.get("handle", "")).lower():
                                continue
                            date = str(item.get("date", ""))[:10]
                            if date_from and date < date_from or date_to and date > date_to:
                                continue
                            if media == "media" and not item.get("media") or media == "text" and item.get("media"):
                                continue
                            if kind == "post" and (item.get("is_reply") or item.get("is_comment")) or kind == "reply" and not (item.get("is_reply") or item.get("is_comment")):
                                continue
                            if not kind and view == "tweets" and (item.get("is_reply") or item.get("is_comment")):
                                continue
                            if not kind and view == "replies" and not (item.get("is_reply") or item.get("is_comment")):
                                continue
                            if view == "media" and not item.get("media"):
                                continue
                            matches.append({**item, "archive_user": directory.name})
                matches.sort(key=lambda item: item.get("sort_key", ""), reverse=True)
                self._send_json({"items": matches[offset:offset + limit], "total": len(matches), "offset": offset, "indexing_accounts": indexing_accounts})
                return

            if path == "/api/sync-status":
                self._send_json(task_mgr.status())
                return

            if path == "/api/schedule":
                self._send_json(schedule_status())
                return

            if path == "/api/tokens":
                self._send_json(get_token_status())
                return

            if path == "/api/profiles":
                self._send_json(list_profiles_for_api(content_root))
                return

            if path == "/api/targets":
                self._send_json(get_targets_summary(content_root))
                return

            if path.startswith("/files/"):
                rel = unquote(path[len("/files/"):])
                target = (content_root / rel).resolve()
                if content_root.resolve() not in target.parents or not target.is_file():
                    self.send_error(404)
                    return
                self._serve_media_with_range(target)
                return

            self.send_error(404)

        def _handle_post(self):
            path = urlparse(self.path).path
            body = self._read_json_body()

            if path == "/api/conversation":
                try:
                    self._send_json({"replies": fetch_conversation_replies(str(body.get("tweet_id") or ""))})
                except (ValueError, RuntimeError, json.JSONDecodeError) as exc:
                    self._send_json({"error": str(exc)}, status=400)
                return

            if path == "/api/fetch":
                target = str(body.get("target") or "").strip()
                if not target:
                    self._send_json({"error": "缺少 target 参数"}, status=400)
                    return
                ok, msg = task_mgr.start_fetch(target, incremental=not bool(body.get("full", False)))
                self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                return

            if path == "/api/resume":
                ok, msg = task_mgr.start_resume(incremental=not bool(body.get("full", False)))
                self._send_json({"ok": ok, "message": msg}, status=200 if ok else 400)
                return

            if path == "/api/sync-all":
                ok, msg = task_mgr.start_sync_all(incremental=not bool(body.get("full", False)))
                self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                return

            if path == "/api/organize":
                try:
                    with sync_lock(SYNC_LOCK_FILE, non_blocking=True):
                        self._send_json(auto_organize(content_root, TARGETS_FILE, refresh_manifests=True))
                except RuntimeError as exc:
                    self._send_json({"error": str(exc)}, status=409)
                return

            if path == "/api/estimate":
                raw_target = str(body.get("target") or "").strip()
                targets = parse_targets_batch(raw_target) if raw_target else None
                incremental = not bool(body.get("full", False))
                self._send_json(estimate_sync_workload(targets=targets, incremental=incremental, content_root=content_root))
                return

            if path == "/api/tokens":
                auth = str(body.get("auth_token") or "").strip()
                ct0 = str(body.get("ct0") or "").strip()
                if not auth or not ct0:
                    self._send_json({"error": "auth_token 和 ct0 不能为空"}, status=400)
                    return
                self._send_json(save_tokens(auth, ct0))
                return

            if path == "/api/profiles/sync-local":
                self._send_json(sync_profiles_from_local(content_root))
                return

            if path == "/api/profiles/purge-non-following":
                self._send_json(purge_non_following_profiles())
                return

            if path == "/api/targets/delete":
                username = str(body.get("username") or "").strip()
                delete_files = bool(body.get("delete_files", False))
                try:
                    self._send_json(delete_account_everywhere(username, delete_files=delete_files, content_root=content_root))
                except RuntimeError as exc:
                    self._send_json({"error": str(exc)}, status=409)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, status=400)
                return

            if path == "/api/profiles/fetch":
                target = str(body.get("target") or "").strip()
                ok, msg = task_mgr.start_profile_fetch(target)
                self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                return

            if path == "/api/profiles/following":
                account = str(body.get("account") or "").strip()
                ok, msg = task_mgr.start_following_import(account)
                self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                return

            if path == "/api/profiles/refresh-all":
                only_following = bool(body.get("only_following", True))
                ok, msg = task_mgr.start_refresh_all_profiles(only_following=only_following)
                self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                return

            if path == "/api/profiles/note":
                key = str(body.get("key") or "").strip()
                note = str(body.get("note") or "")
                raw_tags = body.get("tags") or []
                if isinstance(raw_tags, str):
                    tags = [t.strip() for t in raw_tags.split(",") if t.strip()]
                elif isinstance(raw_tags, list):
                    tags = [str(t).strip() for t in raw_tags if str(t).strip()]
                else:
                    tags = []
                try:
                    self._send_json(update_profile_note(key, note, tags))
                except KeyError as exc:
                    self._send_json({"error": str(exc)}, status=404)
                return

            if path == "/api/schedule":
                action = body.get("action")
                try:
                    if action == "save_config":
                        update_schedule_config(
                            mode=body.get("mode"),
                            custom_interval_hours=float(body["interval_hours"]) if body.get("interval_hours") else None,
                            daily_time=body.get("daily_time"),
                            enabled_targets=body.get("enabled_targets"),
                            user_overrides=body.get("user_overrides"),
                            max_workers=int(body["max_workers"]) if body.get("max_workers") else None,
                        )
                        self._send_json(schedule_status())
                    elif action == "install":
                        update_schedule_config(
                            mode=str(body.get("mode") or "smart"),
                            custom_interval_hours=float(body.get("interval_hours") or 6.0),
                            daily_time=body.get("daily_time"),
                            enabled_targets=body.get("enabled_targets"),
                        )
                        if get_schedule_status()["installed"]:
                            uninstall_schedule()
                        web_schedule.start()
                        self._send_json(schedule_status())
                    elif action == "uninstall":
                        web_schedule.stop()
                        if get_schedule_status()["installed"]:
                            uninstall_schedule()
                        self._send_json(schedule_status())
                    elif action == "run_due":
                        ok, msg = task_mgr.start_due_smart_sync(force_all=bool(body.get("force_all", False)))
                        self._send_json({"ok": ok, "message": msg}, status=200 if ok else 409)
                    else:
                        self._send_json({"error": "未知 action"}, status=400)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=400)
                return

            self.send_error(404)

        def _serve_file_direct(self, target: Path, content_type: str):
            if not target.is_file():
                self.send_error(404)
                return
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _serve_media_with_range(self, target: Path):
            ctype, _ = mimetypes.guess_type(str(target))
            file_size = target.stat().st_size
            range_hdr = self.headers.get("Range")
            byte_range = _parse_range_header(range_hdr, file_size) if range_hdr else None

            if range_hdr and byte_range is None:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{file_size}")
                self.end_headers()
                return

            if byte_range:
                start, end = byte_range
                length = end - start + 1
                self.send_response(206)
                self.send_header("Content-Type", ctype or "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                self._stream_file(target, start, length)
            else:
                self.send_response(200)
                self.send_header("Content-Type", ctype or "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(file_size))
                self.end_headers()
                self._stream_file(target, 0, file_size)

        def _stream_file(self, path: Path, start: int, length: int):
            chunk_size = 64 * 1024
            remaining = length
            with open(path, "rb") as f:
                f.seek(start)
                while remaining > 0:
                    data = f.read(min(chunk_size, remaining))
                    if not data:
                        break
                    self.wfile.write(data)
                    remaining -= len(data)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8"))
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

        def _send_json(self, payload, status: int = 200):
            if self.headers.get("Accept-Language", "").lower().startswith("en"):
                def localize(obj):
                    if isinstance(obj, dict):
                        return {
                            key: _translate_api_message(value) if key in {"message", "error", "last_error", "task_name", "schedule_desc"} and isinstance(value, str) else localize(value)
                            for key, value in obj.items()
                        }
                    if isinstance(obj, list):
                        return [localize(item) for item in obj]
                    return obj
                payload = localize(payload)
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format, *args):
            return

    return Handler


def main():
    activate_cli_locale()
    parser = LocalizedArgumentParser(description="本地推文/回复/媒体展示与同步服务")
    parser.add_argument("--content-dir", default=str(CONTENT_ROOT))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()

    web_user = os.environ.get("XRACK_WEB_USER", "")
    web_password = os.environ.get("XRACK_WEB_PASSWORD", "")
    try:
        is_loopback = ipaddress.ip_address(args.host).is_loopback
    except ValueError:
        is_loopback = args.host.lower() == "localhost"
    if not is_loopback and (not web_user or not web_password):
        parser.error("Non-loopback hosts require XRACK_WEB_USER and XRACK_WEB_PASSWORD")
    if bool(web_user) != bool(web_password):
        parser.error("Set both XRACK_WEB_USER and XRACK_WEB_PASSWORD")

    root = Path(args.content_dir)
    root.mkdir(parents=True, exist_ok=True)
    tasks = TaskManager()
    web_schedule = WebSchedule(tasks)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(root, tasks, web_schedule))
    warm_archive_cache(root)
    print(f"Server ready: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        web_schedule.stop()
        server.server_close()
        if _archive_warm_executor is not None:
            _archive_warm_executor.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    main()
