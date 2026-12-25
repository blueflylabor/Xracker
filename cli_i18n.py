"""Small locale helper for command-line help and progress output."""

import argparse
import builtins
import os
import re
import sys


_EN = {
    "增量抓取（只加不删）+ 批量/断点续传 + Token 管理 + 自动目录整理": "Incremental downloads (append only), batch/resume, token management, and automatic organization",
    "一个或多个用户名（如 Lucy_Y888 / @Lucy_Y888）或完整链接": "One or more usernames (e.g. Lucy_Y888 / @Lucy_Y888) or full URLs",
    "从文本文件读取批量目标列表（支持换行/逗号/空格分隔）": "Read targets from a text file (newline, comma, or space separated)",
    "增量抓取 archive_targets.json 中全部主账号": "Incrementally download all accounts in archive_targets.json",
    "继续抓取上次未完成或失败的账号列表": "Resume the previous unfinished or failed account list",
    "关闭增量早停（扫描完整历史）": "Disable incremental early stop and scan full history",
    "增量模式下连续跳过多少个已归档文件后停止（默认 20）": "Stop after this many consecutive archived items (default: 20)",
    "gallery-dl 配置文件路径": "Path to the gallery-dl configuration file",
    "不写入主账号历史列表": "Do not update the registered account list",
    "抓取后跳过自动目录整理": "Skip automatic organization after downloading",
    "查看当前 X Token/Cookie 配置状态": "Show X token/cookie configuration status",
    "保存/更新 auth_token 与 ct0 到 tokens.json": "Save or update auth_token and ct0 in tokens.json",
    "仅轻量抓取目标账号的主页档案（不下载推文与媒体）": "Fetch profile details only (no posts or media)",
    "导入指定账号的关注列表（/following）基础档案": "Import basic profiles from an account's following list (/following)",
    "智能多线程定时同步与 launchd 管理": "Smart concurrent scheduled sync and launchd management",
    "查看定时任务、频率分析与倒计时状态": "Show scheduled tasks, frequency analysis, and countdowns",
    "分析各账号发帖频率并输出推荐间隔": "Analyze posting frequency and recommend intervals",
    "多线程执行当前到期的定时跟踪任务": "Run currently due scheduled tracking tasks concurrently",
    "忽略倒计时，强制执行全部已勾选账号": "Ignore countdowns and force all selected accounts to run",
    "安装并启用定时自动同步": "Install and enable scheduled sync",
    "自定义间隔小时数": "Custom interval in hours",
    "每天固定时间（HH:MM）": "Daily run time (HH:MM)",
    "加载后立即执行一次": "Run once immediately after loading",
    "停用并移除定时任务": "Disable and remove the scheduled task",
    "全自动检测并整理 ./content 目录结构": "Detect and organize the ./content directory",
    "内容根目录": "Content root directory", "主账号历史记录文件路径": "Path to the registered accounts file",
    "可选：指定兜底主账号名": "Optional fallback account name", "整理后不刷新 archive_manifest.json": "Do not refresh archive_manifest.json after organizing",
    "Token 已保存": "Token saved", "Token 状态": "Token status", "已配置": "configured", "未配置": "not configured",
    "关注列表导入完成": "Following list import complete", "账号=": "account=", "获取=": "fetched=", "变更=": "changed=", "总档案=": "total profiles=",
    "名片抓取完成": "Profile fetch complete", "更新=": "updated=", "目标列表文件不存在": "Target list file does not exist",
    "请提供至少一个 target，或使用 --file / --all / --resume / --import-following": "Provide at least one target or use --file / --all / --resume / --import-following",
    "自动整理完成：主账号 ": "Organization complete: ", "个，移动文件 ": " accounts, moved ", "个，刷新清单 ": " files, refreshed ",
    "归类目录": "Organized directory", "任务标识": "Task", "状态": "Status", "已安装": "Installed", "未安装": "Not installed", "运行中": "Running", "未加载": "Not loaded",
    "模式": "Mode", "到期账号": "Accounts due", "定时任务已启用": "Schedule enabled", "定时任务已停用并移除": "Schedule disabled and removed",
    "智能跟踪（每 ": "Smart schedule (every ", "h 检查到期账号）": "h; check due accounts)", "自定义间隔（每 ": "Custom interval (every ", " 小时）": " hours)",
    "每天 ": "Daily at ", " 自动同步": " scheduled sync", "未配置系统定时": "No system schedule configured", "调度模式": "Schedule mode",
    "样本": "Samples", "到期": "Due", "是": "Yes", "否": "No", "新账号": "New", "未知": "Unknown", "低频/休眠": "Low / dormant",
    "高频活跃": "High / active", "中频日常": "Medium / daily", "低频周更": "Low / weekly", "极低频": "Very low",
    "启动成功，浏览器访问": "Server ready, open", "已停止": "Stopped", "Non-loopback hosts require XRACK_WEB_USER and XRACK_WEB_PASSWORD": "Non-loopback hosts require XRACK_WEB_USER and XRACK_WEB_PASSWORD",
}

_entries = sorted(_EN.items(), key=lambda item: len(item[0]), reverse=True)


def translate(value):
    if not isinstance(value, str) or os.environ.get("XRACK_LANG", "en").lower().startswith("zh"):
        return value
    for source, target in _entries:
        value = value.replace(source, target)
    return value


class LocalizedArgumentParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("formatter_class", argparse.RawDescriptionHelpFormatter)
        examples = {
            "fetch.py": "  fetch.py user1 user2\n  fetch.py --all\n  fetch.py --resume",
            "schedule_sync.py": "  schedule_sync.py status\n  schedule_sync.py analyze",
            "organize_content.py": "  organize_content.py --content-dir ./content",
            "viewer_server.py": "  viewer_server.py --port 8765",
        }
        import sys
        example = examples.get(os.path.basename(sys.argv[0]))
        if example and not kwargs.get("epilog"):
            heading = "示例" if os.environ.get("XRACK_LANG", "en").lower().startswith("zh") else "Examples"
            kwargs["epilog"] = f"{heading}\n{example}"
        for key in ("description", "epilog"):
            if kwargs.get(key):
                kwargs[key] = translate(kwargs[key])
        super().__init__(*args, **kwargs)

    def add_argument(self, *args, **kwargs):
        if kwargs.get("help"):
            kwargs["help"] = translate(kwargs["help"])
        return super().add_argument(*args, **kwargs)

    def error(self, message):
        return super().error(translate(message))


def activate_cli_locale():
    if getattr(builtins.print, "_xrack_localized", False):
        return
    native_print = builtins.print

    def style(value, stream):
        if not isinstance(value, str) or not getattr(stream, "isatty", lambda: False)() or "NO_COLOR" in os.environ:
            return value
        def badge(match):
            label = match.group(0)
            color = "\033[31m" if re.search(r"error|failed|错误|失败", label, re.I) else "\033[36m"
            return f"{color}{label}\033[0m"
        return re.sub(r"\[[^\]\n]{1,32}\]", badge, value, count=1)

    def localized_print(*args, **kwargs):
        if os.environ.get("XRACK_LANG", "en").lower().startswith("zh"):
            return native_print(*args, **kwargs)
        stream = kwargs.get("file") or sys.stdout
        translated = tuple(style(translate(arg), stream) for arg in args)
        return native_print(*translated, **kwargs)

    localized_print._xrack_localized = True
    builtins.print = localized_print
