# Xrack：X/Twitter 本地归档与跟踪工具

Xrack 基于 `gallery-dl`，用于抓取 X 账号贴文与媒体、整理本地归档、保存关注账号档案历史，并通过 Web 控制台浏览和安排定时跟踪。

**应用界面、CLI 输出和主开发文档默认使用英文。** 根目录的 [README.md](README.md) 是英文主文档；本文件为中文说明。

已交付功能和后续版本规划见 [CHANGELOG.md](CHANGELOG.md)。规划中的功能尚未实现前，不会标记为已支持。

## 当前支持功能

### 抓取与归档

- 单个或批量抓取 X 用户名、账号链接及贴文/主页链接。
- 用 `-f` / `--file` 从文本文件读取批量目标，支持按行、逗号或空格分隔。
- 默认增量抓取并在连续遇到已归档内容后提前停止；可用 `--abort` 调整阈值。
- 使用 `--full` 扫描完整历史，使用 `--resume` 继续未完成任务，使用 `--all` 同步已登记的全部目标。
- 抓取后自动整理文件，并维护每个账号只增不减的 `archive_manifest.json`。
- 将回复和评论整理到 `comments/` 子目录，保留其作者与所属归档关系。

### Web 页面

- **时间线（`/`）**：浏览贴文、回复和媒体；查看归档回复链及贴文详情。图片保持完整比例，可放大并用键盘切换；视频可直接在媒体格内播放。
- **分页加载**支持每批 20、40、80 或 100 条。打开账号后，后台优先处理该账号。首次建索引时，首批最多提供 20 条记录，后续数据就绪后自动补足所选批量。
- **后台分页**会在服务运行期间持续工作。侧栏显示已就绪的记录数和当前账号的处理进度，加载下一批时可以继续浏览当前列表。
- **多条件搜索**：按文本或 `@用户名`、日期范围、是否含媒体、贴文/回复类型筛选；开启“全局”可跨已索引账号搜索。
- **账号排序**：按抓取顺序、数字用户 ID 或用户名排列。
- **关注档案（`/profiles`）**：导入关注列表、仅抓取用户档案、保存曾用名/旧简介、搜索档案历史、添加备注/标签，并批量刷新或抓取选中账号。
- **账号管理（`/manage`）**：批量从跟踪列表、档案和续传记录中移除账号；删除本地文件和 gallery-dl 下载记忆需要单独勾选。
- **操作反馈**：按钮旋转提示、进度动画和服务状态灯显示连接状态、后台任务和分页索引准备状态。
- **语言**：界面支持英文和中文，默认英文；选择保存在当前浏览器。

### 分页缓存和中断恢复

服务会在启动、同步完成后和空闲期间检查各账号的归档清单。首次处理账号时先读取清单确定顺序，没有清单时先列出文件名，再由后台线程分批读取贴文正文。全局搜索和本地回复链只包含当前已就绪的记录。重新打开详情时会再次查询新归档的回复。

每个归档根目录使用独立的 `.archive-pages.sqlite3`。每批贴文、媒体关联和进度一同提交。重启后，服务根据归档清单和已保存的进度恢复队列，重新处理上次未提交的批次。旧版 v3 分页仍有效时，首次转换期间可以直接读取。

手动抓取或定时同步期间，后台会暂停分页写入，已就绪的页面仍可浏览。已有清单但还没有索引的账号可以先展示只读预览。归档更新后，服务复用未变更的记录，在后台准备新版本。新版本就绪后点击“刷新列表”切换，避免两版数据混在一起。

如果在程序外手动增删或修改文件，请用“整理目录”更新清单。该操作也会整理归档目录。遇到无法读取的贴文时，程序会尽量保留上次可读的缓存，并在侧栏显示异常文件数量，修复文件后可重新整理目录。

### 定时跟踪

- **智能模式**：按账号历史发帖频率估算跟踪间隔。
- **自定义间隔**：设置固定时间间隔；Web 界面支持每账号单独设置，也支持批量应用和恢复默认。
- **每日定时**：设置每天的执行时间。
- Web 服务运行时每 30 秒检查一次到期任务；关闭服务后循环停止。
- CLI 的 `schedule_sync.py install` 使用 macOS `launchd` 安装独立定时任务。

### CLI 与语言

CLI 帮助和输出默认英文。运行前设置 `XRACK_LANG=zh` 使用中文，设置 `XRACK_LANG=en` 使用英文。

CLI 支持抓取账号、从文件批量读取目标、同步所有账号、续传、导入关注列表、仅抓取档案、检查 Token 状态、整理归档，以及安装/卸载 CLI 定时任务。

## 运行要求

- `launchd` 定时功能面向 macOS；Web 服务和归档命令使用 Python 与 `gallery-dl`。
- 使用 [`uv`](https://docs.astral.sh/uv/) 安装和管理依赖。
- 访问需要认证的 X 数据时，需要 `auth_token` 和 `ct0`。

## 快速开始

### 1. 安装依赖

```bash
uv sync
```

### 2. 创建本机配置

```bash
cp config.example.json config.json
cp tokens.example.json tokens.json
```

在 `tokens.json` 中填写凭证，设置环境变量 `X_AUTH_TOKEN` / `X_CT0`，或通过 Web 界面保存。`config.json` 和 `tokens.json` 都是本地文件，已加入 Git 忽略规则。

### 3. 启动 Web 控制台

```bash
uv run python viewer_server.py
```

打开 <http://127.0.0.1:8765>。

可以指定另一个归档目录：

```bash
uv run python viewer_server.py --content-dir "/path/to/content"
```

该参数用于选择服务读取的目录，不会移动或复制归档文件。

### 4. 常用 CLI 命令

```bash
# 抓取一个或多个账号
uv run python fetch.py user1 user2

# 从文件读取批量目标
uv run python fetch.py --file targets.txt

# 增量同步全部已登记账号
uv run python fetch.py --all

# 继续上次未完成的任务
uv run python fetch.py --resume

# 扫描账号完整历史
uv run python fetch.py user1 --full

# 导入指定账号的关注列表
uv run python fetch.py --import-following your_handle

# 只抓用户档案，不下载贴文与媒体
uv run python fetch.py user1 --profiles-only

# 分析并安装智能 CLI 定时任务
uv run python schedule_sync.py analyze
uv run python schedule_sync.py install --mode smart
```

## 网络访问

Web 服务默认只监听本机。监听非本机地址时，必须同时设置 `XRACK_WEB_USER` 和 `XRACK_WEB_PASSWORD`：

```bash
XRACK_WEB_USER=archive XRACK_WEB_PASSWORD='replace-with-a-long-password' \
  uv run python viewer_server.py --host 0.0.0.0
```

Basic Auth 不会加密 HTTP 流量。对外开放前应通过 HTTPS 反向代理访问。

## 仓库同步与隐私检查

仓库只应包含源代码、文档和示例配置。不要提交凭证、下载的贴文/媒体、账号列表、本地数据库、日志或生成的分页索引。根目录 `.gitignore` 会忽略 `config.json`、`tokens.json`、`cookies.txt`、`content/`、账号/档案状态文件、数据库和日志。分页缓存含有私密贴文数据，数据库及其附属文件 `.archive-pages.sqlite3*` 和旧版 `.archive-index/` 目录也已忽略。

未来同步前检查候选文件和忽略规则：

```bash
foolgit status
git status --short
git check-ignore -v config.json tokens.json cookies.txt profiles.json archive_targets.json schedule_config.json sync_state.json content logs
```

不要在代码注释、示例数据、截图或文档中放入真实 X 用户 ID、贴文 ID、用户名或私密对话内容。示例请使用明显虚构的占位值；同步列表中若含无关项目或本地数据，应先排除。

## 开发约定

- 界面文案、CLI 消息和主文档默认英文；修改时同步维护中文翻译。
- 用户路径和凭证保存在被忽略的本机文件中，仓库只提交脱敏示例。
- 分页索引属于运行数据，不应纳入源代码仓库。
