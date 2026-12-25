# Xrack — X/Twitter Local Archive and Tracker

Xrack is a local archive and sync tool built around `gallery-dl`. It downloads posts and media, organizes account data, keeps profile history, and provides a local web console for browsing and scheduled tracking.

**English is the default language for the application and the primary development documentation.** This `README.md` is maintained in English. A Chinese translation is available in [README.zh-CN.md](README.zh-CN.md).

See [CHANGELOG.md](CHANGELOG.md) for the shipped feature baseline and planned version milestones. Planned milestones are not available features until implemented.

## What is supported

### Archive and download

- Download one or multiple X accounts or post/profile URLs.
- Read batches from a text file with `-f` / `--file`; targets can be separated by lines, commas, or spaces.
- Incremental sync with early stop after already archived items; use `--abort` to set the threshold.
- Full-history scans with `--full`, resume interrupted work with `--resume`, and sync every registered target with `--all`.
- Automatically organize downloaded files and maintain an append-only `archive_manifest.json` for each account.
- Keep replies and comments in a `comments/` subtree so they remain linked to the account that authored them.

### Local web console

Run the server and open the timeline, profile archive, or account manager:

- **Timeline (`/`)**: browse posts, replies, and media; open post details and inspect archived reply chains.
- **Paged loading**: choose 20, 40, 80, or 100 items per batch. Each account has persistent page files under `.archive-index/` inside its local archive folder. The server reads requested pages instead of sending every item to the browser.
- **Background index maintenance**: the server checks account indexes asynchronously and rebuilds stale indexes after archive updates. Existing indexed pages remain available while a refresh runs. A first-time index build still has to read that account's archive once; the status indicator shows indexing progress.
- **Search**: filter by text or `@handle`, date range, media presence, and post/reply type. Enable **Global** to search indexed accounts across the archive.
- **Account ordering**: retain fetch order or sort by numeric user ID or username.
- **Profiles (`/profiles`)**: import following lists, fetch profile details without downloading posts, preserve former names/descriptions, search history, maintain notes/tags, and refresh or fetch selected accounts in batches.
- **Account manager (`/manage`)**: remove selected accounts from tracking/profile/resume records. Deleting local files and gallery-dl download memory is an explicit separate option.
- **Operation feedback**: button spinners, progress animation, and a service indicator report connectivity, scheduled work, and page-index preparation.
- **Language**: English and Chinese UI are supported. English is selected by default; the choice is stored in the browser.

### Scheduled tracking

- **Smart** mode estimates activity from each account's posting history.
- **Custom** mode uses a fixed interval; the web UI supports per-account intervals and bulk apply/reset.
- **Daily** mode runs at a selected local time.
- The web server checks due work every 30 seconds while it is running. This in-process loop stops with the server.
- `schedule_sync.py install` configures a macOS `launchd` job for CLI-based scheduling.

### CLI and language

CLI help and output use English by default. Set `XRACK_LANG=zh` for Chinese or `XRACK_LANG=en` for English.

Supported commands include downloading targets, syncing all targets, resuming a batch, importing a following list, fetching profile-only data, checking token status, organizing an archive, and installing/removing the CLI schedule.

## Requirements

- macOS is the supported environment for the `launchd` scheduler. The web server and archive commands use Python and `gallery-dl`.
- [`uv`](https://docs.astral.sh/uv/) for dependency management.
- An X `auth_token` and `ct0` when the requested X data requires authentication.

## Quick start

### 1. Install dependencies

```bash
uv sync
```

### 2. Create local configuration

```bash
cp config.example.json config.json
cp tokens.example.json tokens.json
```

Add credentials to `tokens.json`, set `X_AUTH_TOKEN` / `X_CT0`, or save them through the web console. `config.json` and `tokens.json` are local files and are ignored by Git.

### 3. Start the web console

```bash
uv run python viewer_server.py
```

Open <http://127.0.0.1:8765>.

To read a different archive root, pass `--content-dir`:

```bash
uv run python viewer_server.py --content-dir "/path/to/content"
```

This selects the folder the server reads; it does not move or copy archive files.

### 4. Common commands

```bash
# Download one or more accounts
uv run python fetch.py user1 user2

# Read targets from a file
uv run python fetch.py --file targets.txt

# Incrementally sync all registered accounts
uv run python fetch.py --all

# Resume the previous unfinished batch
uv run python fetch.py --resume

# Scan full history
uv run python fetch.py user1 --full

# Import the following list for an account
uv run python fetch.py --import-following your_handle

# Fetch profile data only
uv run python fetch.py user1 --profiles-only

# Analyze and install smart CLI scheduling
uv run python schedule_sync.py analyze
uv run python schedule_sync.py install --mode smart
```

## Network access

The web server binds to loopback by default. A non-loopback bind requires both `XRACK_WEB_USER` and `XRACK_WEB_PASSWORD`:

```bash
XRACK_WEB_USER=archive XRACK_WEB_PASSWORD='replace-with-a-long-password' \
  uv run python viewer_server.py --host 0.0.0.0
```

Basic Auth does not encrypt HTTP traffic. Put the server behind an HTTPS reverse proxy before exposing it to a network.

## Repository privacy and sync checklist

The repository should contain source code, documentation, and example configuration only. Do not commit credentials, downloaded posts/media, account lists, local databases, logs, or generated archive indexes. The root `.gitignore` excludes `config.json`, `tokens.json`, `cookies.txt`, `content/`, account/profile state files, databases, and logs. Per-account `.archive-index/` folders live inside the ignored archive tree.

Before a future repository sync, inspect the candidate files and verify ignore rules:

```bash
foolgit status
git status --short
git check-ignore -v config.json tokens.json cookies.txt profiles.json archive_targets.json schedule_config.json sync_state.json content logs
```

Do not include real X user IDs, post IDs, usernames, or private conversation text in code comments, sample data, screenshots, or documentation. Use clearly fictional placeholders. Exclude unrelated projects and local data from the sync candidate list.

## Development notes

- Keep English as the default for UI labels, CLI messages, and primary documentation. Add or update Chinese translations alongside English changes.
- Keep user-specific paths and credentials in ignored local files; commit only sanitized examples.
- Page-index files are runtime data and must remain outside source-control sync.
