import argparse
import base64
import hmac
import ipaddress
import json
import mimetypes
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from cli_i18n import LocalizedArgumentParser, activate_cli_locale

from archive_pages import ArchivePages, CHAIN_COLORS, account_dirs, extract_author, extract_text
from archive_core import (
    load_targets,
    run_gallery_dl,
    BASE_DIR,
    CONTENT_ROOT,
    MEDIA_EXTS,
    SYNC_LOCK_FILE,
    SYNC_LOG_FILE,
    TARGETS_FILE,
    auto_organize,
    delete_account_everywhere,
    estimate_sync_workload,
    get_pending_resume_targets,
    get_targets_summary,
    get_token_status,
    load_sync_state,
    parse_targets_batch,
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

WEB_DIR = BASE_DIR / "web"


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
        self.pages = None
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
                if self.pages:
                    self.pages.rescan()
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
    content_root = content_root.resolve()
    pages = task_mgr.pages = ArchivePages(content_root)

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
                self._send_json({"online": True, "archive_cache": pages.status()})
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
                directories = account_dirs(content_root)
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
                    fallback = pages.profiles()
                    details = []
                    for directory in ordered:
                        name = directory.name
                        profile = lookup.get(name.lower(), {})
                        uid, nick = str(profile.get("user_id") or ""), profile.get("nick") or ""
                        cached = fallback.get(name, {})
                        uid = uid or cached.get("user_id", "")
                        nick = nick or cached.get("nick", "")
                        details.append({"name": name, "user_id": uid, "nick": nick})
                    users = details
                self._send_json(users)
                return

            if path in {"/api/data", "/api/search"}:
                try:
                    offset = max(0, int(qs.get("offset", ["0"])[0]))
                    limit = min(100, max(1, int(qs.get("limit", ["40"])[0])))
                except ValueError:
                    self._send_json({"error": "Invalid page range"}, status=400)
                    return
                if path == "/api/search":
                    self._send_json(pages.search({k: v[0] for k, v in qs.items()}, offset, limit))
                    return
                user = qs.get("user", [""])[0].lstrip("@").strip()
                if not user or user.startswith(".") or user == "comments" or Path(user).name != user:
                    self._send_json({"error": "Invalid archive account"}, status=400)
                    return
                directory = content_root / user
                if not directory.is_dir():
                    directory = content_root / resolve_disk_dir_name(content_root, user)
                try:
                    page = pages.page(directory, offset, limit, qs.get("generation", [""])[0],
                                      info_only=qs.get("info") == ["1"], compact=qs.get("compact") == ["1"])
                except FileNotFoundError:
                    self._send_json({"error": "Archive account not found"}, status=404)
                    return
                if page.get("indexing") and page["failed"]:
                    self._send_json({"error": "Archive index unavailable. Retrying in the background."}, status=503)
                    return
                self._send_json(page, status=202 if page.get("indexing") else 200)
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
                if content_root not in target.parents or target.suffix.lower() not in MEDIA_EXTS or not target.is_file():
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
                    tid = str(body.get("tweet_id") or "")
                    # Other accounts may have finished indexing since the list was opened.
                    replies = pages.replies(tid, str(body.get("handle") or ""))
                    if not replies and not body.get("local_only"):
                        replies = fetch_conversation_replies(tid)
                    self._send_json({"replies": replies})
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
                        result = auto_organize(content_root, TARGETS_FILE, refresh_manifests=True)
                    pages.rescan()
                    self._send_json(result)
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
                    result = delete_account_everywhere(username, delete_files=delete_files, content_root=content_root)
                    if result["deleted_dir"]:
                        pages.forget(result["username"])
                    self._send_json(result)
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
    print(f"Server ready: http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        web_schedule.stop()
        server.server_close()
        tasks.pages.close()


if __name__ == "__main__":
    main()
