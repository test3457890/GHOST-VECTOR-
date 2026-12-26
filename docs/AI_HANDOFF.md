# AI-to-AI Handoff: GHOST VECTOR

## Completed work

- Reviewed `main` baseline (`54a1c7f3959c66d31c7390f891a0a45076c7df24`), open PR `#4` (`docs/standardize-update-history` modifying `README.md`), `ADMIN-GUIDE.md`, `SECURITY.md`, `docs/SECURITY.md`, and `tests/test_repo.py`.
- Added `app/exercise.py` providing:
  - `SCORING_RUBRIC` (4 defensive dimensions: Telemetry & Signal Evidence Handling, Verification Discipline vs. Guessing, Hint Stewardship, Squadron Teamwork & Judge Briefing Readiness).
  - `generate_isolated_fixtures(target_dir, seed)` creating standalone synthetic lab fixtures (`ghost_telemetry.csv`, `vector_telemetry.csv`, `starmap.png`) without touching live `config/flags.env` or emitting `.hashes.json`.
  - `build_exercise_manifest(...)` producing a spoiler-free JSON manifest retaining `HANDSHAKE.SYS` judge step and omitting `flag_hash`, `alt_flag_hash`, and `.hashes.json`.
  - `build_after_action_summary(...)` and `format_after_action_markdown(...)` measuring evidence handling and squadron teamwork while excluding admin test solves (`is_test = 1`).
- Updated `app/db.py` with idempotent `ensure_lifecycle_defaults(conn, env)` adding `session_label`, `registration_open`, `reset_count`, and `last_reset_at` to `competition_state` (invoked on startup and after `/admin/restore`).
- Updated `app/app.py`, `app/templates/admin.html`, and `app/templates/register.html`:
  - Enforced closed-registration `403` guard on `POST /register` (and banner on `GET /register`).
  - Added optional `session_label` and `registration_open` persistence to `POST /admin/competition`.
  - Incremented `reset_count` and recorded `last_reset_at` on `POST /admin/reset`.
  - Added `@admin_required` routes `GET /admin/manifest` (JSON, optional `?download=1`) and `GET /admin/after-action` (`?format=json` and `?format=md` download).
- Added `tests/test_exercise_lifecycle.py`, `docs/EXERCISE_LIFECYCLE_AND_REPLAY.md`, and updated `ADMIN-GUIDE.md` and `CHANGELOG.md` (`README.md` untouched to avoid conflicting with open PR `#4`).

## Remaining work

- Review GitHub Actions CI (`security`, `tests`, `end-to-end` with Trivy and real CTFd) on the Draft PR.
- Complete owner Windows and event-VM manual checks listed in `docs/Windows Test Checklist.md`.
- Maintain prototype framing: not a hardened production internet-facing service.

## Files modified

- Added: `app/exercise.py`
- Added: `docs/AI_HANDOFF.md`
- Added: `docs/EXERCISE_LIFECYCLE_AND_REPLAY.md`
- Added: `tests/test_exercise_lifecycle.py`
- Modified: `ADMIN-GUIDE.md`
- Modified: `CHANGELOG.md`
- Modified: `app/app.py`
- Modified: `app/db.py`
- Modified: `app/templates/admin.html`
- Modified: `app/templates/register.html`

## Current branch and commit SHA

- Branch: `feat/exercise-manifest-and-aar`
- Baseline `main` SHA: `54a1c7f3959c66d31c7390f891a0a45076c7df24`
- Feature commit SHA: `f3739d72b5ca8b87705dadbefed36a4bb2646391`

## Pull request link

- Draft PR #6: https://github.com/test3457890/GHOST-VECTOR-/pull/6

## Tests performed and actual results

- Baseline (`main`): `pytest -v` -> `51 passed, 6 skipped in 7.30s` (6 solver tests skip while encrypted staff pack is locked); `bandit -r app tools` -> `No issues identified.`; `node --check app/static/terminal.js` -> exit `0`.
- Feature branch: `pytest -v` -> `53 passed, 6 skipped in 8.58s` (includes `test_no_em_or_en_dashes` and spoiler guards); `bandit -r app tools` -> `No issues identified.`; `node --check app/static/terminal.js` -> exit `0`; explicit Unicode dash scan across all new/modified files -> `NO EM/EN DASHES`.

## Known limitations

- Docker + real CTFd end-to-end smoke test and Trivy scan were not executed in this turn (covered by GitHub Actions `end-to-end` job).
- Reference solver tests skip because `STAFF_PACK_PASSWORD` is intentionally not present in this environment.

## Exact next steps

1. Verify GitHub Actions CI passes on the Draft PR.
2. Perform event-VM and manual judge walkthrough verification before merging or running a live training event.
