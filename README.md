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

- **Timeline (`/`)**: browse posts, replies, and media; open post details and inspect archived reply chains. Media thumbnails preserve image proportions, open in a keyboard-navigable full-size viewer, and play videos inline.
- **Paged loading** lets you choose 20, 40, 80, or 100 items per batch. Opening an account moves it ahead of background work. On a first visit, up to 20 posts become available in the first transaction. The viewer fills the rest of the selected batch as more records become available.
- **Background indexing** runs while the server is open. The sidebar shows the number of records ready and the progress of the selected account. Loading the next batch keeps the current list visible.
- **Search**: filter by text or `@handle`, date range, media presence, and post/reply type. Enable **Global** to search indexed accounts across the archive.
- **Account ordering**: retain fetch order or sort by numeric user ID or username.
- **Profiles (`/profiles`)**: import following lists, fetch profile details without downloading posts, preserve former names/descriptions, search history, maintain notes/tags, and refresh or fetch selected accounts in batches.
- **Account manager (`/manage`)**: remove selected accounts from tracking/profile/resume records. Deleting local files and gallery-dl download memory is an explicit separate option.
- **Operation feedback**: button spinners, progress animation, and a service indicator report connectivity, scheduled work, and page-index preparation.
- **Language**: English and Chinese UI are supported. English is selected by default; the choice is stored in the browser.

### How the page cache works

The viewer checks account manifests at startup, after sync and periodically while idle. It reads a file inventory to establish the order of a new account. If a manifest is missing, it lists the account's files. A separate worker processes the post bodies in small batches. Archive searches and local reply chains cover the records published so far. Reopening a post checks for replies that have since been indexed.

Each archive root has a local `.archive-pages.sqlite3` database. Each batch commits its records, media associations and resume position together. After a restart, the viewer rebuilds the queue from the manifests and saved positions. It repeats any interrupted batch. A valid older version 3 page can still open while the new cache is being prepared.

During a manual or scheduled sync, the worker yields to the writer. Existing pages stay readable. An account with a manifest and no indexed pages can show a read-only preview. When the source changes, the worker reuses unchanged records and builds a replacement in the background. The viewer offers **Refresh list** once the replacement is ready so two versions never get appended to one list.

If you change files outside Xrack, refresh the manifests with **Organize Files**. This command also organizes the archive directories. An unreadable post keeps its last cached copy when available. The sidebar reports unreadable files so you can repair them and refresh the manifest.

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

The repository should contain source code, documentation, and example configuration only. Do not commit credentials, downloaded posts/media, account lists, local databases, logs, or generated archive indexes. The root `.gitignore` excludes `config.json`, `tokens.json`, `cookies.txt`, `content/`, account/profile state files, databases, and logs. The page cache contains private post data. Its database and companion files (`.archive-pages.sqlite3*`) and legacy `.archive-index/` folders are ignored.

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
