# Test Report: GHOST VECTOR

**Date:** 2026-11-27
**Environment:** Windows 11 (Python 3.15.2, Docker Desktop 29.9.3)

## 1. Challenge Verification Summary

- **Total challenges:** 8 (G1, G2, G3, V1, V2, V3, V4, FINAL Bring It Home)
- **Challenges successfully solved end-to-end:** 8 / 8 (7 telemetry/steganography/math challenges solved from live container downloads + HANDSHAKE.SYS final stage verified)
- **Broken challenges discovered:** 0 (Note: `V1` and `V4` append random decoy values after the `NAV_...` code, so solvers stop at the end of the `NAV_WORD_WORD_N` marker format.)

## 2. Bugs & Security Issues Identified and Fixed

1. **Docker on Windows CRLF bug (`Dockerfile`, `.gitattributes`):** Cloning on Windows converted `entrypoint.sh` to CRLF, causing `exec /entrypoint.sh: no such file or directory` in the Linux container. Fixed by stripping `\r` in `Dockerfile` and enforcing LF in `.gitattributes`.
2. **SQLite concurrency bottleneck under load (`app/db.py`, `app/app.py`):** Computing `scrypt` password hashes inside `BEGIN IMMEDIATE` transactions caused 15s read timeouts at 10+ concurrent registrations. Fixed by computing `pbkdf2:sha256:150000` hashes before acquiring the write transaction and setting `PRAGMA busy_timeout=10000` + WAL mode.
3. **Standalone platform gap:** Added full SQLite-backed contestant registration/login, team squadrons, Mission Board (`/board`), prerequisite unlocking, hint deductions, Leaderboard (`/leaderboard`), and Admin Console (`/admin`) while preserving strict CSP (`script-src 'self'`), CSRF tokens, parameterized SQL, and all existing Recovery Terminal endpoints.

## 3. Automated Test Results

- **Pytest (`python -m pytest -v`):** 51 passed, 6 skipped (reference-solver tests skip when `STAFF_PACK_PASSWORD` is unset), 0 failed.
  - `tests/test_app.py`: 24 passed (terminal routes, gating, security headers, CSP, rate limits, caps, traversal)
  - `tests/test_build_ctfd.py`: 10 passed (CTFd pack builder, flags, prerequisites, hints, dynamic scoring)
  - `tests/test_generator.py`: 6 passed, 6 skipped (determinism, starmap pixels, no plaintext leaks)
  - `tests/test_platform.py`: 6 passed (registration/login/logout, full 8-challenge workflow, teams, admin separation & controls, CSRF/SQLi/XSS)
  - `tests/test_repo.py`: 5 passed (no em/en dashes, no tracked secrets/spoilers, encrypted staff pack)
- **Bandit (`bandit -r app tools`):** 0 issues across 2,003 lines scanned.

## 4. Docker & Live E2E Verification

- **Docker container (`docker compose up -d --build`):** Built and started cleanly on Windows.
- **Hardening verified:** `ReadonlyRootfs=true`, `CapDrop=[ALL]`, `uid=1000(ctf)`, `/health` returns `{"status":"ok"}`, `/download/.hashes.json` returns `404`, strict CSP & `X-Frame-Options: DENY` headers present.
- **Live E2E solve:** Downloaded `ghost_telemetry.csv`, `vector_telemetry.csv`, `starmap.png` from `http://127.0.0.1:8080`, solved all 7 data challenges, verified Phase 2 lock before G1, submitted flags via `/api/board/submit`, and verified final score `1550` (before FINAL).

## 5. Performance / Load Test Results (Localhost)

Simulated concurrent contestants (register, download `ghost_telemetry.csv`, submit G1 twice to test duplicate-score protection, load leaderboard) with `RATE_LIMIT=100000` and `slow_down` disabled:

| Concurrent Contestants | Success | Total Time | Avg Flow | Max Flow | Errors |
|---|---|---|---|---|---|
| 1 | 1 / 1 | 0.26s | 251 ms | 251 ms | 0 |
| 10 | 10 / 10 | 0.47s | 380 ms | 462 ms | 0 |
| 25 | 25 / 25 | 1.17s | 955 ms | 1127 ms | 0 |
| 50 | 50 / 50 | 2.53s | 2243 ms | 2527 ms | 0 |
| 100 | 100 / 100 | 5.47s | 2549 ms | 4821 ms | 0 |

*Note: Localhost benchmarks reflect local single-machine throughput and do not claim production WAN capacity.*
