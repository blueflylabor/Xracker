(() => {
  const translations = {
    "本地归档系统":"Local Archive", "关注档案库":"Profile Archive", "账号管理":"Account Management",
    "切换主账号":"Select account", "加载中...":"Loading...", "空闲":"Idle", "检查中":"Checking...", "批量抓取与续传":"Batch Download & Resume",
    "输入用户名或链接（支持多行 / 逗号 / 空格批量）":"Enter usernames or URLs (multiple lines, commas, or spaces supported)",
    "全量回溯（不勾选则仅抓最新，命中旧归档即停）":"Full archive (otherwise fetch recent posts and stop at existing items)",
    "批量抓取":"Download Batch", "继续上次":"Resume", "同步全部":"Sync All", "整理目录":"Organize Files",
    "勾选同步列表中的指定账号":"Choose accounts from the sync list", "全选/反选":"Select / Invert", "同步选中":"Sync Selected",
    "就绪":"Ready", "查看/隐藏同步日志":"Show / Hide Sync Log", "Token / Cookie 管理":"Token / Cookie Settings",
    "更新 auth_token / ct0":"Update auth_token / ct0", "新的 auth_token":"New auth_token", "新的 ct0":"New ct0", "保存 Token":"Save Token",
    "智能定时跟踪":"Smart Scheduler", "倒计时: -":"Countdown: -", "智能跟踪（按发帖频率自动分配）":"Smart schedule (based on posting frequency)",
    "自定义固定间隔（小时）":"Custom interval (hours)", "每天固定时间":"Daily at a fixed time", "间隔小时数（如 0.5 / 2 / 6）":"Interval in hours (e.g. 0.5 / 2 / 6)",
    "每天时间 HH:MM（如 03:00）":"Daily time HH:MM (e.g. 03:00)", "本次跟踪账号与频率倒计时":"Tracked accounts and countdowns", "启用定时":"Enable Schedule", "停用":"Disable", "立即执行到期任务":"Run Due Tasks Now",
    "返回列表":"Back to List", "搜索推文内容 / @用户名...":"Search posts / @username...", "最新优先":"Newest First", "最早优先":"Oldest First", "推文":"Posts", "回复":"Replies", "媒体":"Media", "大图":"Full size image",
    "关注档案库":"Profile Archive", "账号管理":"Account Management", "返回时间线":"← Back to Timeline", "删除选项（全部记录与记忆）":"Deletion Options (records and history)",
    "同时删除本地":"Also delete local ", "说明：":"Note: ", "删除选中账号":"Delete Selected Accounts", "已登记账号与本地归档管理":"Registered Accounts & Local Archives", "搜索账号名...":"Search accounts...",
    "关注档案库":"Profile Archive", "导入 X 关注列表":"Import X Following", "导入 / 更新全部关注":"Import / Update Following", "说明：仅抓取关注列表的基础资料与简介，不下载推文和媒体。":"Note: Imports profile details and bios only; posts and media are not downloaded.",
    "跟进与刷新资料":"Follow Up & Refresh Profiles", "刷新关注中资料":"Refresh Followed", "刷新全部档案":"Refresh All Profiles", "从本地 content/ 回溯同步":"Sync from local content/", "获取指定账号名片（支持批量，不下载媒体）":"Fetch profile details (batch supported; no media)", "仅抓指定名片":"Fetch Profiles Only", "关注账号与关系档案（历史留存）":"Following & Relationship Archive (with history)",
    "默认排序":"Default Order", "粉丝最多":"Most Followers", "最近变更优先":"Recently Changed", "全部":"All", "关注中":"Following", "已归档媒体":"Media Archived", "有历史变更":"History Changed", "全选当前":"Select Visible", "清空":"Clear", "刷新选中资料":"Refresh Selected", "抓取选中(增量)":"Download Selected (Recent)", "拉取选中(全部)":"Download Selected (All)",
    "未找到该推文":"Post not found", "对话回复流":"Conversation replies", "这条推文下暂无归档回复":"No archived replies for this post", "视频":"Video", "读取失败":"Failed to load", "点击查看详情与对话链":"Open details and conversation", "关联回复":"related replies", "暂无匹配的档案。":"No matching profiles.", "暂无匹配的账号":"No matching accounts", "历史变更记录":"Change history", "关注中":"Following", "已归档":"Archived", "变更":"Changes", "粉丝":"Followers", "关注":"Following", "媒体":"Media", "添加备注":"Add note", "保存备注":"Save Note", "刷新资料":"Refresh Profile", "抓取最新":"Fetch Recent", "拉取全部推特":"Fetch All Posts", "查看本地归档":"View Local Archive", "X 主页":"X Profile", "加载更多":"Load More", "已显示全部":"Showing all", "已选":"Selected", "运行中":"Running", "出错":"Error", "失败":"Failed", "同步":"Sync", "成功":"Succeeded", "待继续":"Pending", "倒计时":"Countdown", "已到期":"Due", "最近下次同步":"Next sync", "等待首次同步":"Waiting for first sync", "已启用":"Enabled", "未启用":"Disabled", "未加载":"Not loaded", "未配置":"Not configured", "已配置":"Configured", "来源":"Source", "请填写 auth_token 与 ct0":"Enter auth_token and ct0", "保存失败":"Save failed", "删除失败":"Delete failed", "请先勾选":"Select at least one account first", "此操作不可恢复":"This action cannot be undone", "已移除":"Removed", "备注已保存":"Note saved", "请输入":"Enter ", "已提交":"Submitted", "已开始":"Started", "任务完成":"Task completed", "已扫描":"Scanned", "个文件":" files", "个档案":" profiles", "个账号":" accounts", "人":" people", "就绪":"Ready", "全量同步":"Full sync", "定时任务":"Scheduled task", "启用失败":"Failed to enable", "停用失败":"Failed to disable", "确认开始执行吗？":"Start this task?", "预估数据量":"Estimated workload", "涉及账号":"Accounts", "已有归档":"archived", "新账号":"new", "本地已有":"Local", "预计扫描推文":"Estimated posts to scan", "预计新增媒体":"Estimated new media", "确认":"Confirm", "文件":"Files", "回复":"Replies", "含媒体条目":"Items with media", "磁盘媒体文件":"Media files on disk", "主账号":"accounts", "暂无已登记主账号":"No registered accounts", "查看":"View", "彻底移除":"Remove Permanently", "在更新列表中":"In sync list", "未在更新列表":"Not in sync list", "最近更新":"Last updated", "输入 @用户名 或 https://x.com/用户名/following":"Enter @username or https://x.com/username/following", "搜索昵称 / @用户名 / 曾用名 / 简介 / 关联账号 / 备注...":"Search name / @username / former name / bio / linked accounts / notes...", "请输入至少一个用户名":"Enter at least one username", "请输入你的 X 用户名":"Enter your X username", "点击检索":"Click to search", "关联":"Linked", "本地归档":"Local archive", "保存备注":"Save Note", "立即执行":"Run Now"
  };
  Object.assign(translations, {
    "本地推文 / 回复 / 媒体归档系统":"Local Posts, Replies & Media Archive", "账号与记忆管理 · 本地 X 归档系统":"Account & History Management · Local X Archive", "关注档案库 · 本地 X 归档系统":"Profile Archive · Local X Archive",
    "总账号数:":"Total accounts:", "总档案数:":"Total profiles:", "本地文件总数:":"Local files:", "总磁盘占用:":"Disk usage:",
    "关注中:":"Following:", "已归档媒体:":"Media archived:", "有历史变更:":"With changes:", "推文:":"Posts:", "回复:":"Replies:",
    "含媒体条目:":"Items with media:", "磁盘媒体文件:":"Media files on disk:", "账号":"accounts", "文件:":"File:", "该分类下没有内容":"No content in this category",
    "新增媒体":"new media", "当前目录下检测到 JSON ":"Found ", " 个，但图片/视频文件为 0 个。":" JSON files in this directory, but no image or video files.",
    "切换主账号":"Select account", "返回时间线":"← Back to Timeline", "推文内容":"post text", "账号与记忆管理":"Account & History Management",
    "删除选项（全部记录与记忆）":"Deletion options (records and history)", "同时删除本地 ":"Also delete local ", " 文件夹与 ":" folder and ", " 下载记忆":" download history",
    "不勾选时，仅从更新列表":"When unchecked, remove only from the sync list", "断点续传记忆":"resume history", "关注档案":"profile archive", "保留本地已下载文件":"keep downloaded files",
    "账号名...":"account name...", "账号名":"account name", "输入 @用户名 或 https://x.com/用户名/following":"Enter @username or https://x.com/username/following",
    "输入你的 @用户名 导入关注列表 (/following)":"Enter your @username to import following (/following)", "获取单个/批量名片（@用户名，不下载媒体）":"Fetch one or more profiles (@username; no media)",
    "仅抓名片":"Fetch Profiles", "从本地同步":"Sync Local", "导入关注列表":"Import Following", "已关注":"Following", "关联 @":"Linked @", "点击搜索或填充 @":"Search or fill @",
    "历史变更记录（":"Change history (", "条旧版本：保留曾用名 / 旧简介 / 旧头像）":" older versions: former names, bios, and avatars retained)",
    "条旧版本：保留曾用名 / 旧简介 / 旧头像":" older versions: former names, bios, and avatars retained", "保留曾用名/旧简介/旧头像":"former names, bios, and avatars retained",
    "抓取该账号媒体":"Download account media", "打开 X 主页":"Open X profile", "查看本地归档":"View Local Archive", "添加个人备注（如：大号/小号/画师）":"Add a note (e.g. main, alt, artist)",
    "请选择要删除的账号":"Select accounts to delete", "确定要删除 @":"Delete all records, history, and local files for @", "的全部记录、记忆以及本地 ./content/":"? This cannot be undone.",
    "确定要将 @":"Remove @", "从更新列表、断点记忆与关注档案中全部移除吗？（保留本地文件）":" from sync list, resume history, and profile archive? (Local files will be kept)",
    "确定要删除选中的 ":"Delete the selected ", " 个账号及其本地文件夹和数据库记忆吗？此操作不可恢复！":" accounts, local folders, and database history? This cannot be undone!",
    "个账号从所有更新列表与记忆中移除吗？":" accounts from all sync lists and history?", "请先勾选要删除的账号":"Select accounts to delete first", "请先勾选要刷新的账号":"Select accounts to refresh first", "请先勾选要拉取的账号":"Select accounts to download first",
    "请输入至少一个用户名或链接":"Enter at least one username or URL", "请输入要获取名片的用户名":"Enter usernames to fetch profiles", "请输入至少一个用户名":"Enter at least one username", "请输入你的 X 用户名":"Enter your X username",
    "任务完成，已刷新档案列表":"Task complete. Profile list refreshed.", "已开始导入":"Import started", "已开始刷新":"Refresh started", "已加入抓取队列":"Added to download queue", "已提交刷新":"Refresh submitted", "已提交抓取":"Download submitted", "已提交导入":"Import submitted", "已提交续传":"Resume submitted", "已提交选中同步":"Selected accounts submitted for sync", "已触发到期任务":"Due tasks started",
    "同步与整理已完成，已刷新时间线":"Sync and organization complete. Timeline refreshed.", "智能定时任务已启用":"Smart schedule enabled", "定时任务已停用":"Schedule disabled", "Token 已保存到 tokens.json":"Token saved to tokens.json", "请同时填写 auth_token 和 ct0":"Enter both auth_token and ct0",
    "确定要将选中的 ":"Remove the selected ", "个账号从所有更新列表与记忆中移除吗？":" accounts from all sync lists and history?", "已扫描 ":"Scanned ", " 个文件，共维护 ":" files; maintaining ", " 个档案":" profiles",
    "已扫描 ":"Scanned ", " 个文件，共 ":" files; total ", "个档案":" profiles", "当前目录下没有内容":"No content found in this directory", "暂无匹配的账号档案":"No matching account profiles",
    "暂无匹配的档案。如尚未导入关注列表，请在左侧输入你的 @用户名 点击「导入 / 更新全部关注」。":"No matching profiles. To import a list, enter your @username on the left and choose Import / Update Following.",
    "暂无匹配的账号档案，可点击「从本地同步」或「导入关注列表」":"No matching profiles. Choose Sync Local or Import Following.", "暂无匹配的档案。如尚未导入关注列表":"No matching profiles. If you have not imported a following list yet",
    "历史变更记录（":"Change history (", "已显示全部 ":"Showing all ", " 条档案":" profiles", "加载更多（已显示 ":"Load more (showing ", " / ":" / ", "）":" )",
    "本次跟踪账号与频率倒计时":"Tracked accounts and countdowns", "查看/隐藏同步日志":"Show / hide sync log", "查看/隐藏":"Show / hide", "整理完成:":"Organization complete:", "移动 ":" moved ", "个文件，刷新 ":" files, refreshed ", "个清单":" manifests",
    "失败: ":"Failed: ", "倒计时: 已有 ":"Countdown: ", " 个账号到期":" accounts due", "最近下次同步: ":"Next scheduled sync: ", "倒计时: 等待首次同步":"Countdown: waiting for first sync",
    "未配置":"Not configured", "未知 action":"Unknown action", "缺少 target 参数":"Missing target parameter", "auth_token 和 ct0 不能为空":"auth_token and ct0 are required", "请输入要导入关注列表的 X 账号":"Enter the X account whose following list you want to import", "没有待继续的未完成列表":"No unfinished list to resume", "已有任务运行中":"A task is already running"
  });
  Object.assign(translations, {
    "全选/反选":"Select / Invert", "全量回溯（不勾选则仅抓最新，命中旧归档即停）":"Full archive (otherwise download recent posts and stop at existing items)",
    "说明：不勾选时，仅从更新列表":"Note: When unchecked, remove only from the sync list", "、断点续传记忆":" and resume history", "与关注档案":" and profile archive",
    "回复 @":"Reply to @", "回复 #":"Reply to #", "点击查看详情与对话链（共 ":"Open details and conversation (", " 条关联回复）":" related replies)",
    "对话回复流（同颜色为同一条回复链，按 ":"Threaded replies (same color marks a chain; steps increase from ", " 递增 · 共 ":" · total ", " 条）":" replies)", "→ 回复 ":"→ Reply to ",
    "粉丝 ":"Followers ", "关注 ":"Following ", "媒体 ":"Media ", "变更 ":"Changes ", "关联 @":"Linked @", "抓取该账号媒体":"Download account media", "打开 X 主页":"Open X profile",
    "历史变更记录（":"Change history (", "条旧版本：保留曾用名/旧简介/旧头像）":" older versions: former names, bios, and avatars retained)", "保留曾用名/旧简介/旧头像":"former names, bios, and avatars retained",
    "已显示全部 ":"Showing all ", " 条档案":" profiles", "加载更多（已显示 ":"Load more (showing ", "已选 ":"Selected ", " 人":" people", "新账号":"new account", "个账号":" accounts", " 个文件":" files",
    "暂无已登记主账号":"No accounts registered yet", "同步与整理已完成":"Sync and organization complete", "Token 已保存到 tokens.json":"Token saved to tokens.json", "整理完成:":"Organization complete:",
    "失败: ":"Failed: ", "出错":"Error", "已启用":"Enabled", "未启用":"Disabled", "未加载":"Not loaded", "已配置":"Configured", "来源:":"Source:", " auth:":" auth:",
    "说明：仅抓取关注列表的基础资料与简介，不下载推文和媒体。":"Note: Imports profile details and bios only; posts and media are not downloaded.", "暂无匹配的档案。如尚未导入关注列表":"No matching profiles. If you have not imported a following list yet", "暂无匹配的账号档案":"No matching profiles",
    "从本地 content/ 回溯同步":"Sync from local content/", "获取指定账号名片":"Fetch profile details", "仅抓指定名片":"Fetch profiles only", "刷新全部档案":"Refresh all profiles", "刷新关注中资料":"Refresh followed profiles",
    "本地已有":"Local", "涉及账号":"Accounts", "预计扫描推文":"Estimated posts to scan", "预计新增媒体":"Estimated new media", "已有归档":"already archived", "确认开始执行吗？":"Start this task?", "约 ":"about ",
    "模式":"Mode", "每 ":"Every ", "小时":"hours", "每天固定时间":"Daily at a fixed time", "自定义固定间隔":"Custom interval", "检查中":"Checking...", "空闲":"Idle",
    "忙碌":"Busy", "加载中...":"Loading...", "已提交":"Submitted", "已开始":"Started", "已扫描":"Scanned", "已移除":"Removed", "保存失败":"Save failed", "删除失败":"Delete failed"
  });

  const originals = new WeakMap();
  Object.assign(translations, {"选中账号的间隔（小时）":"Selected accounts interval (hours)", "例如 0.5 或 6":"e.g. 0.5 or 6", "批量应用":"Apply to selected", "恢复默认":"Reset to default", "保存账号间隔":"Save account intervals", "请输入有效的间隔小时数":"Enter a valid interval in hours", "账号间隔已保存":"Account intervals saved"});
  Object.assign(translations, {"账号排序":"Account order", "抓取顺序":"Fetch order", "用户 ID":"User ID", "用户名":"Username"});
  Object.assign(translations, {"搜索内容 / @用户名...":"Search text / @handle...", "开始日期":"From date", "结束日期":"To date", "全部内容":"All content", "含媒体":"With media", "纯文字":"Text only", "全部类型":"All types", "贴文":"Posts", "全局":"Global", "每批":"Per batch", "正在全局检索归档…":"Searching all archives…", "加载下一批":"Load next batch", "共 ":"Total ", " 条":" items", " 个媒体文件":" media files", "正在连接服务":"Connecting to service", "服务离线":"Service offline", "服务连接中断":"Service connection lost", "服务在线 · 空闲":"Service online · idle", "正在读取本地归档":"Loading local archive", "正在工作":"Working", "正在加载 @":"Loading @", " 的归档…":" archive…", "正在构建分页属性 ":"Building page indexes ", "服务在线 · 分页属性 ":"Service online · page indexes ", "本批推文":"Posts in this batch", "本批回复":"Replies in this batch", "已载入记忆":"Loaded in memory", "媒体无法加载":"Media unavailable", "图片读取失败":"Image load failed"});
  Object.assign(translations, {"全局归档":"All archives", "本批 ":"This batch: ", " 个媒体":" media", "图片点开放大 · 视频可直接播放":"Open images in the viewer · play videos inline", "当前批次共 ":"This batch contains "});
  Object.assign(translations, {
    "新分页已就绪":"Updated pages are ready", "刷新列表":"Refresh list", "重试":"Retry",
    "正在加载回复…":"Loading replies…", "无法读取的文件":"Unreadable files",
    "正在准备首批贴文…":"Preparing the first posts…", "后台准备中 · 已就绪 ":"Preparing pages · Ready ",
    "正在后台更新分页":"Updating pages in the background", "同步完成后继续准备分页":"Indexing will resume after sync",
    "分页准备失败，稍后自动重试":"Indexing failed. Retrying shortly.", "分页准备失败 ":"Indexing failed ",
    "当前批次暂无匹配内容":"No matches in this batch yet", "该分类下没有内容":"No items in this category",
    "已加载 ":"Loaded ", "准备下一批":"Prepare next batch", "加载下一批失败：":"Could not load the next batch · ",
    "同步与整理已完成":"Sync and organization complete", " 个账号等待重试":" accounts awaiting retry"
  });
  const langKey = "gallery-dl-ui-language";
  let language = localStorage.getItem(langKey) || "en";
  const translationEntries = Object.entries(translations).sort((a, b) => b[0].length - a[0].length);
  const translationCache = new Map();
  const translate = (text) => {
    if (language !== "en") return text;
    if (translationCache.has(text)) return translationCache.get(text);
    let result = text;
    for (const [source, target] of translationEntries) result = result.split(source).join(target);
    translationCache.set(text, result);
    return result;
  };
  function visit(root) {
    if (root.nodeType === Node.TEXT_NODE) {
      if (root.parentElement?.closest(".text, .nick, .handle, .date, .hist-item")) return;
      if (!originals.has(root)) originals.set(root, root.nodeValue);
      const next = translate(originals.get(root));
      if (root.nodeValue !== next) root.nodeValue = next;
      return;
    }
    if (root.nodeType !== Node.ELEMENT_NODE && root.nodeType !== Node.DOCUMENT_NODE) return;
    if (root.nodeType === Node.ELEMENT_NODE && ["SCRIPT", "STYLE"].includes(root.tagName)) return;
    if (root.nodeType === Node.ELEMENT_NODE) {
      for (const attr of ["placeholder", "title", "aria-label", "alt"]) {
        if (root.hasAttribute(attr)) {
          const key = `attr:${attr}`;
          let values = originals.get(root);
          if (!values) { values = {}; originals.set(root, values); }
          if (!(key in values)) values[key] = root.getAttribute(attr);
          root.setAttribute(attr, translate(values[key]));
        }
      }
    }
    for (const child of root.childNodes) visit(child);
  }
  function setLanguage(next) {
    language = next === "zh" ? "zh" : "en";
    translationCache.clear();
    localStorage.setItem(langKey, language);
    document.documentElement.lang = language === "en" ? "en" : "zh-CN";
    visit(document);
    document.querySelectorAll("[data-language-select]").forEach(el => { el.value = language; });
  }
  window.t = (value) => translate(String(value ?? ""));
  window.getLanguage = () => language;
  const nativeFetch = window.fetch.bind(window);
  window.fetch = (input, init = {}) => {
    const headers = new Headers(init.headers || (input instanceof Request ? input.headers : undefined));
    headers.set("Accept-Language", language);
    return nativeFetch(input, { ...init, headers });
  };
  const nativeConfirm = window.confirm.bind(window);
  window.confirm = (message) => nativeConfirm(translate(String(message ?? "")));
  document.addEventListener("change", (event) => {
    if (event.target.matches("[data-language-select]")) setLanguage(event.target.value);
  });
  const observer = new MutationObserver(records => records.forEach(record => {
    if (record.type === "childList") record.addedNodes.forEach(visit);
    else if (record.type === "characterData") visit(record.target);
  }));
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-language-select]").forEach(el => { el.value = language; });
    setLanguage(language);
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
  }, { once: true });
})();
