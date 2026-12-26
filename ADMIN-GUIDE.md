# Administrator Guide: GHOST VECTOR

## Accessing the Admin Console

1. Configure `ADMIN_USER` and `ADMIN_PASS` in `config/flags.env` (or check the console output of `Start-GHOST-VECTOR.bat` / `tools/run_local.py` for the auto-generated initial password).
2. Log in at `/login` and open **ADMIN** (`/admin`).
3. Contestant accounts receive `403 ACCESS DENIED` on all `/admin*` routes.

## Admin Capabilities

- **Competition Control:** Set status (`RUNNING`, `PAUSED`, `ENDED`, `NOT_STARTED`), scoring mode (`INDIVIDUAL` / `TEAM`), optional UTC end timer (`YYYY-MM-DDTHH:MM:SSZ`), session label (`SESSION-01`), and registration lifecycle (`OPEN` / `CLOSED`).
- **Admin Practice / Test Mode:** Toggle **ENABLE TEST MODE** in `/admin` to solve challenges and unlock hints on `/board` without affecting the public leaderboard or after-action summary. Use **RESET MY TEST SOLVES** when finished.
- **Challenge Management:** Edit existing challenges (name, category, description, points, prerequisites, flag, enabled/disabled), create new custom challenges, and add or delete hints.
- **Contestant & Squadron Management:** Enable/disable contestant accounts, adjust scores (`+50` or custom), or delete accounts.
- **Monitoring & Suspicious Activity:** Review the live submission feed and automatically flagged suspicious events (rapid wrong attempts, locked-challenge attempts, multi-account solves from a shared IP).
- **Exercise Manifest & After-Action Summary:** Download the spoiler-free exercise manifest (`/admin/manifest?download=1`) or the instructor-only after-action summary measuring evidence handling and teamwork (`/admin/after-action?format=json` or `?format=md`). See `docs/EXERCISE_LIFECYCLE_AND_REPLAY.md` for the reset/replay checklist.
- **Export, Backup & Restore:** Export results as JSON (`/admin/export?format=json`) or CSV (`/admin/export?format=csv`), download a hot SQLite backup (`/admin/backup`), or restore from a `.db` backup (`/admin/restore`).
- **Reset Competition:** Type `RESET` in the Reset box to wipe all solves, hint unlocks, and submissions (optionally wiping contestant accounts and squadrons). Resets increment `reset_count` and record `last_reset_at`.

## Using with CTFd

If you prefer an external CTFd server, `tools/build_ctfd.py` and `tools/ctfd_smoke_test.py` remain fully supported. See `docs/CTFD_SETUP.md`.
