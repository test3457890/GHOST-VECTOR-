# Known Issues & Remaining Limitations

1. **Staff Pack Decryption:** The encrypted `staff/ghost-vector-staff.7z` archive requires the organizer's `STAFF_PACK_PASSWORD`. The 6 reference-solver unit tests in `tests/test_generator.py` skip automatically when `STAFF_PACK_PASSWORD` is not provided.
2. **Local Rate Limiting Scope:** Rate limiting uses `request.remote_addr` in an in-memory sliding window. Behind a reverse proxy, set `TRUST_PROXY=1`. In multi-worker `gunicorn` deployments, keep `--workers 1 --threads 8` (the default in `entrypoint.sh`) so rate limits and SQLite writes stay coordinated in one process.
3. **Final Stage Judge Verification:** `FINAL Bring It Home` is designed for human judge verification with a physical alignment slate. In local Windows practice mode (`tools/run_local.py`), `PRIZE_KEY_HASH` defaults to `GV-PRACTICE-0001` so a solo user can complete the entire flow end-to-end.
4. **HTTPS:** Local launchers bind to `127.0.0.1:8080` over HTTP. For any multi-machine event network, deploy behind a TLS reverse proxy (Caddy or nginx) and set `COOKIE_SECURE=1` and `TRUST_PROXY=1`.
5. **CTFd Live Import:** Full CTFd server import (`ctfcli`) was not executed locally in this review (only `build_ctfd.py` pack generation and all 10 CTFd pack unit tests were executed locally; live CTFd E2E runs in GitHub Actions CI).
