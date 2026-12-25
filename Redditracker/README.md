# Redditracker

Reddit 本地归档与追踪工具。独立运行，数据保存在本目录的 `data/`。

## 启动

需要 Python 3.10+（macOS / Linux）。

```bash
cd Redditracker
python3 server.py serve
```

打开 http://127.0.0.1:8766 。可用 `--port 9000` 修改端口。页面支持中英文切换。

## Cookie 登录

在网页的 **Reddit 登录 → 配置凭据** 中选择 **Cookie**。

1. 在浏览器登录 Reddit，打开开发者工具的 Application / Storage → Cookies。
2. 选择 `reddit.com`，找到 `reddit_session`。将其填为 `reddit_session=对应的值`。也支持包含 `token_v2` 的 Reddit Cookie 请求头。
3. 保存凭据，点击 **检查已保存的登录**，确认显示自己的用户名。

`csrf_token` 单独使用无法登录。不要填写 Google Cookie。Cookie 具有登录权限，请勿分享。会话过期时重新登录并更新 Cookie。

Cookie 模式可能收到 403 或被重定向，部分 Reddit 接口也可能不接受该会话。Reddit 的自动化访问仍受 [Responsible Builder Policy](https://support.reddithelp.com/hc/en-us/articles/42728983564564-Responsible-Builder-Policy) 约束，要求事先获得批准。

## Reddit OAuth

### 1. 获取 Client ID 和 Client Secret

1. 登录 Reddit，按 [Reddit Data API 访问说明](https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki) 申请所需权限。是否获准由 Reddit 决定。
2. 打开 [Reddit 应用管理](https://www.reddit.com/prefs/apps)。如账号有创建应用权限，选择创建应用，填写名称 `Redditracker`，选择 **script**，Redirect URI 填 `http://localhost:8767/callback`，创建应用。
3. 应用名称下方的短字符串是 **Client ID**；标为 **secret** 的值是 **Client Secret**。若页面不允许创建，请先按上述说明申请访问。
4. 启动网页，展开左侧 **Reddit API → 配置凭据**，分别填入 ID、Secret 和你的 Reddit 用户名，点击保存凭据。
5. 添加 `u/用户名` 或 `r/社区名`，点击添加并抓取。公开内容默认通过应用凭据自动获取短期 access token，无需手动填写。

### 2. 可选：授权个人订阅导入

先按上一步保存 ID 和 Secret，然后在终端运行：

```bash
cd Redditracker
python3 authorize.py
```

脚本会打开浏览器，请登录要导入订阅的 Reddit 账号并允许授权。回调地址必须与应用设置中的 `http://localhost:8767/callback` 完全一致，授权期间保持终端运行。脚本会自动将 refresh token 保存到本地数据库。随后在网页 **档案库 → 导入订阅社区**，再同步目标。

已有 refresh token 也可直接填入网页的可选字段。它需要 `read`、`identity` 和 `mysubreddits` 权限。授权失效时重新运行脚本。详见 [Reddit OAuth 文档](https://github.com/reddit-archive/reddit/wiki/oauth2)。

### 常见问题

- **401 / invalid_client**：检查 ID、Secret 是否对应同一个应用。
- **403**：检查 Data API 访问权限及目标社区的访问权限。
- **redirect_uri 不匹配**：在应用管理页核对回调地址和端口。
- **429**：请求达到限额，稍后继续同步。
- 不要把 Secret 或 Refresh Token 发到聊天、截图或提交到 Git。

凭据保存在本地 SQLite 中，数据库权限设为仅当前用户可读写。请保护数据目录及备份。

## 功能

- 批量添加 u/用户名、r/社区或 Reddit 链接；增量同步、全量回溯、失败后继续。
- 帖子、评论和媒体浏览，搜索、排序、分页和原帖链接。
- 保存可下载的 Reddit 图片、相册和视频文件；视频使用 Reddit 提供的 fallback 文件，可能没有音轨。外部网站媒体不会下载。
- 新帖子自动抓取评论，可在侧栏关闭；也可按帖子手动刷新评论。每帖最多扩展约 500 条评论。
- 保存用户与社区档案快照、历史、备注和标签；支持单独获取档案。
- 目标暂停、恢复、批量同步与移除；移除时可选择删除数据库记录。共享媒体文件保留在 `data/media/`。
- 智能、固定间隔和每天定时同步。网页服务运行时每 30 秒检查到期目标。智能模式按最近七天的帖子数量选择 1、6 或 24 小时间隔。

Reddit 的列表接口限制可访问的历史范围，全量回溯会读取接口提供的所有分页，无法保证取得账号完整历史。删除、私有或无权限内容可能无法获取。请求失败和限流信息显示在任务日志中。

## 命令行

```bash
python3 server.py sync u/example r/example
python3 server.py sync --full u/example
python3 server.py sync                 # 同步启用的目标
python3 server.py status
```

先在网页保存 API 凭据。同步过程使用文件锁，避免多个进程同时写入同步任务。

### macOS 后台定时

```bash
python3 schedule.py install
python3 schedule.py status
python3 schedule.py uninstall
```

安装后由当前用户的 launchd 每 30 分钟检查到期任务，关闭网页服务后仍可运行。日志在 `data/launchd.log`。卸载会停用定时。也可用 `python3 schedule.py due` 手动执行到期任务。
