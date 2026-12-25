# Changelog and development log

This file records shipped changes separately from planned work. A planned section is not a released feature. The repository's package version remains the source of truth for the current version.

## Unreleased

- Prioritize the open account and publish the first batch before the rest of the archive finishes indexing.
- Save page progress in SQLite, resume interrupted work, reuse unchanged posts and switch to new account snapshots atomically after sync.
- Keep existing pages available during sync, show indexing progress and look up cross-account replies through an index.
- Improved media presentation with responsive tiles, full-image viewing, keyboard navigation, loading feedback, and inline video playback that keeps each video's original landscape or portrait ratio.
- Prevented archive page-index files from being treated as posts, invalidated older polluted indexes, and restored lazy in-view video previews.

## 0.1.0 — Current baseline

### Archive and sync

- Batch account and URL downloads, incremental scans, full-history scans, and resume support.
- Automatic folder organization and append-only per-account archive manifests.
- Following-list import and profile-only refresh workflows.
- Smart, fixed-interval, and daily scheduled sync, including per-account interval overrides in the web UI.

### Web application

- Timeline, reply-chain details, media gallery, profile archive, and account management pages.
- English-first UI and CLI with Chinese translations.
- Per-account persistent archive page indexes, configurable page size, multi-condition local/global search, and asynchronous index maintenance.
- Service and task indicators, loading spinners, and progress animation.
- Local-only server binding by default; non-loopback hosting requires Basic Auth credentials.

### Privacy baseline

- Local credentials, archive data, logs, databases, and per-account index files are excluded from source-control sync.
- The checked-in configuration is an example; `config.json` remains local.

## 0.2.0 — Planned: data location controls

- Add a Web control to inspect the active archive folder and select a new destination.
- Support copy/move as an asynchronous job with visible progress and a final integrity check.
- Prevent sync, organization, deletion, and archive browsing operations from using a folder while migration is active.
- Keep the previous location available until validation succeeds, and provide a clear recovery path for interrupted migration.
- Persist the selected location so restart does not require command-line reconfiguration.

## 0.3.0 — Planned: task and search workflows

- Add a visible task queue with queued/running/completed/failed states and per-task progress.
- Improve global search over large archives with incremental results and clearer indexing coverage.
- Add saved search presets and exports for selected result sets.
- Surface index freshness and repair controls per account.

## 1.0.0 — Planned: stable operations

- Document backup and restore for archive data, profiles, schedule state, and indexes.
- Add a migration preview and recovery procedure for supported storage layouts.
- Establish a release checklist for compatibility, privacy scanning, and upgrade notes.
- Freeze the supported CLI and Web API behavior for the first stable release.

## Development log policy

- Add an entry when a feature is implemented and reviewed; keep future work under **Planned** until it ships.
- Keep English as the primary development language and update [README.zh-CN.md](README.zh-CN.md) alongside user-facing documentation.
- Do not add real X IDs, account names, cookies, tokens, private comments, or downloaded content to examples or release notes.
- Do not create artificial commits to make the history look larger. Use meaningful commits for real changes, and create release tags only after a version is ready.
