# Changelog

## Unreleased (`feat/exercise-manifest-and-aar`)

- **Exercise Manifest & Isolated Fixtures (`app/exercise.py`):** Added spoiler-free JSON manifest (`/admin/manifest`, optional `?download=1`) covering public artifact SHA-256 digests, session lifecycle, 4-dimension defensive scoring rubric, and `HANDSHAKE.SYS` judge-step retention without exposing `flag_hash` or `.hashes.json`. Added `generate_isolated_fixtures()` for synthetic lab sets.
- **Session & Registration Lifecycle (`app/db.py`, `app/app.py`, `app/templates/`):** Added idempotent `ensure_lifecycle_defaults()` (`session_label`, `registration_open`, `reset_count`, `last_reset_at`), closed-registration `403` enforcement in `/register`, and reset tracking in `/admin/reset` and `/admin/restore`.
- **Instructor After-Action Summary:** Added admin-only `/admin/after-action` (`?format=json` and `?format=md` download) measuring evidence-handling precision and squadron teamwork while excluding admin test solves (`is_test = 1`).
- **Report safety:** Callsigns and squadron names are written as plain text in the after-action Markdown, so a name cannot add table rows, links or HTML.
- **Squadron score:** The after-action net score of a squadron now includes the manual score adjustments of its members, like the contestant scores.
- **Docs & Tests:** Added `tests/test_exercise_lifecycle.py`, `docs/EXERCISE_LIFECYCLE_AND_REPLAY.md`, `docs/AI_HANDOFF.md`, and updated `ADMIN-GUIDE.md` (`README.md` left untouched to avoid conflicting with open PR #4).

## 2.2.0 (2026-11-27)

- **Built-in Mission Control CTF Platform:** Added SQLite-backed contestant registration, login/logout, individual and squadron (team) participation, Mission Board (`/board`) with prerequisite unlocking, hint unlocking with point deductions, live Leaderboard (`/leaderboard`), competition timer, and completion banner.
- **Admin Console (`/admin`):** Added challenge CRUD, hint management, contestant/squadron management, score adjustments, competition start/pause/end/reset, submissions & suspicious activity monitor, JSON/CSV export, SQLite hot backup/restore, and Admin Practice/Test Mode.
- **Windows Launchers & Native Runner:** Added `Start-GHOST-VECTOR.bat`, `Stop-GHOST-VECTOR.bat`, `Reset-GHOST-VECTOR.bat`, `Test-GHOST-VECTOR.bat`, and `tools/run_local.py` for one-click Windows setup and play.
- **Docker Windows CRLF Fix:** Added `.gitattributes` and `sed -i 's/\r$//' /entrypoint.sh` in `Dockerfile` so Docker builds on Windows never fail with `exec /entrypoint.sh: no such file or directory`.
- **Concurrency & Load Hardening:** Configured SQLite WAL mode, `busy_timeout=10000`, and pre-transaction PBKDF2-SHA256 hashing. Verified up to 100 concurrent simulated contestants.
- **Documentation & Tests:** Added `INSTALLATION.md`, `PLAYER-GUIDE.md`, `ADMIN-GUIDE.md`, `SECURITY.md`, `TEST-REPORT.md`, `KNOWN-ISSUES.md`, and `tests/test_platform.py`.

## 2.1.0 (2026-11-18)

- **Locked up:** the walkthrough, solver, judge guide, slate card and tested flags are now stored only in `staff/ghost-vector-staff.7z` (AES-256, encrypted file names). `tools/staff_vault.py` unlocks and locks it. The plain-text copies and the tested marker codes were scrubbed from the git history.
- **Hardened terminal:** a strict CSP with no inline script, security headers, per-client rate limits, JSON-only APIs with size and input caps, HttpOnly and SameSite=Strict cookies, weak-key protection, and JSON error pages.
- **Hardened container:** read-only filesystem, all capabilities dropped, no-new-privileges, memory, process and CPU caps, pinned and audited dependencies (Pillow 13.0.0).
- **CI security job:** bandit, pip-audit, a Trivy image scan, a spoiler guard and a live hardening check.
- **Illustrated Setup Guide** with 16 real screenshots, plus a new Security doc.
- The example config now uses placeholder marker codes (`NAV_CHANGEME_...`).
- 52 unit tests. Solver tests skip while the staff pack is locked.

## 2.0.0 (2026-11-18)

- **CTFd integration:** `tools/build_ctfd.py` builds a ctfcli pack (8 challenges, hints with costs, prerequisites, files, optional dynamic scoring) and a manual entry sheet.
- **FINAL is scoreable in CTFd:** HANDSHAKE.SYS reveals `FLAG_FINAL` after a correct master coordinate. Leave it blank for judge-only scoring.
- **Player smoke test:** `tools/ctfd_smoke_test.py` plays the whole CTF against a live CTFd (32 checks).
- **41-test pytest suite** and **GitHub Actions CI**, which builds the Docker image, imports into a real CTFd and plays it end to end.
- `PHASE2_GATE` now defaults to `open`, because CTFd handles unlocking.
- New docs: CTFd Setup and Testing. Updated README, Deployment, Architecture, Player Briefing, Hints and Walkthrough.

## 1.1.0 (2026-11-18)

- Added the Learning Guide: concepts, tools, practice exercises, learning path and instructor notes.
- Added the full Walkthrough with tested code for every challenge.
- Added the reference solver in `solutions/`.
- README now has a docs table and practice-mode instructions.

## 1.0.0 (2026-11-13)

- Merged Ghost Satellite and Project Silent Vector into one app, GHOST VECTOR.
- Ghost Satellite's three tiers are now all active at once as G1, G2 and G3 (previously one tier at a time).
- Silent Vector's four tiers are kept as V1 to V4, with the judge and slate final stage.
- Phase 2 unlocks once any Phase 1 flag is submitted (set `PHASE2_GATE=open` to skip the gate).
- All flags now come from `config/flags.env`. No real flag is in the source code.
- Marker codes and the master coordinate are checked against SHA256 hashes only.
- One port (8080), one container, one setup script.
