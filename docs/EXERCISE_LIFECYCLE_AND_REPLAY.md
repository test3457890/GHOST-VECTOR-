# Exercise Lifecycle, Manifest, Rubric, and Replay Checklist

Prototype notice: GHOST VECTOR is an educational training prototype by Stuff Studios, not a hardened production service. Run offline or on an isolated event network with synthetic fixtures.

## Session and Registration Lifecycle

Administrators control lifecycle state from `/admin`:

- **Session Label (`session_label`):** identifies the cohort or rehearsal (default `SESSION-01`).
- **Registration Lifecycle (`registration_open`):** set to `OPEN` during onboarding and `CLOSED` once the exercise begins. While closed, `POST /register` returns HTTP `403` and blocks new signups; existing contestants and admins can continue logging in normally.
- **Reset Counter (`reset_count`, `last_reset_at`):** automatically incremented every time `/admin/reset` clears a run, giving instructors an auditable replay record.
- **Judge-Led Final Step:** `HANDSHAKE.SYS` and the physical judge/slate verification step remain strictly intact.

## Reusable Exercise Manifest (`/admin/manifest`)

Admin-only JSON export (append `?download=1` for attachment download) containing:

- `schema_version`, `prototype_notice`, and session lifecycle fields.
- `judge_final_step` confirmation (`retained: true`, `component: "HANDSHAKE.SYS"`).
- Public downloadable artifact inventory (`ghost_telemetry.csv`, `vector_telemetry.csv`, `starmap.png`) with byte sizes and SHA-256 digests. `.hashes.json` is never listed or exposed.
- Challenge metadata (slug, name, category, phase, points, prerequisites, hint count) with `flag_hash` and `alt_flag_hash` strictly omitted.
- Four-dimension defensive `scoring_rubric`.

## Isolated Synthetic Fixtures

To generate a standalone synthetic practice fixture directory without touching live `config/flags.env` or creating `.hashes.json`:

```python
import sys
sys.path.insert(0, "app")
import exercise
summary = exercise.generate_isolated_fixtures("./tmp-practice-fixtures", seed=2026)
```

## Instructor After-Action Summary (`/admin/after-action`)

Admin-only summary (`?format=json` or `?format=md` downloadable Markdown report) measuring:

- **Evidence handling:** submission precision (`correct / total`), suspicious/locked-challenge attempts, and rubric rating (`exemplary`, `proficient`, `developing`).
- **Squadron teamwork:** member count, distinct active contributors across Phase 1 and Phase 2, hint stewardship, and judge-briefing readiness.
- Admin practice/test mode solves (`is_test = 1`) are strictly excluded.

## Reset and Replay Checklist

- [ ] Export final results (`/admin/export?format=json` and `?format=csv`) and instructor after-action report (`/admin/after-action?format=md`).
- [ ] Download a hot SQLite backup (`/admin/backup`) and verify safe offline archival.
- [ ] Confirm `HANDSHAKE.SYS` judge cards are collected and rotated if reusing an event.
- [ ] In `/admin`, enter `RESET` to clear solves, hint unlocks, submissions, and score adjustments (optionally checking wipe users/squadrons between distinct cohorts).
- [ ] Verify `reset_count` incremented and `last_reset_at` updated in `/admin` and `/admin/manifest`.
- [ ] Update `session_label` for the next cohort, verify downloadable artifact SHA-256 digests match the manifest, and re-open `registration_open` only when ready.
