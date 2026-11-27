#!/usr/bin/env python3
"""
Local native launcher for GHOST VECTOR (Windows / macOS / Linux without Docker).

Loads config/flags.env (creating it from config/flags.example.env on first run
with a random SECRET_KEY, practice PRIZE_KEY_HASH, and initial ADMIN_PASS),
generates challenge data into data/ if missing, and starts a multi-threaded
local server on 127.0.0.1:8080.
"""

import hashlib
import os
import secrets
import signal
import subprocess  # nosec B404
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CFG = ROOT / "config" / "flags.env"
EXAMPLE = ROOT / "config" / "flags.example.env"
DATA_DIR = ROOT / "data"
PID_FILE = DATA_DIR / "server.pid"


def ensure_config():
    if not CFG.exists():
        CFG.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"[setup] Created {CFG} from example.")

    lines = CFG.read_text(encoding="utf-8").splitlines()
    env = {}
    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            env[k.strip()] = v.strip()

    changed = False
    if not env.get("SECRET_KEY") or env["SECRET_KEY"].startswith("change-me"):
        env["SECRET_KEY"] = secrets.token_hex(32)
        changed = True
    if not env.get("PRIZE_KEY_HASH"):
        practice_coord = "GV-PRACTICE-0001"
        env["PRIZE_KEY_HASH"] = hashlib.sha256(practice_coord.encode()).hexdigest()
        print(f"[setup] Practice mode master coordinate set to: {practice_coord}")
        changed = True
    if not env.get("ADMIN_PASS"):
        env["ADMIN_USER"] = env.get("ADMIN_USER") or "admin"
        env["ADMIN_PASS"] = secrets.token_urlsafe(10)
        print(f"[setup] Initial Admin Account -> Username: {env['ADMIN_USER']} | Password: {env['ADMIN_PASS']}")
        changed = True

    if changed:
        out = []
        seen = set()
        for line in lines:
            s = line.strip()
            if s and not s.startswith("#") and "=" in s:
                k = s.split("=", 1)[0].strip()
                if k in env:
                    out.append(f"{k}={env[k]}")
                    seen.add(k)
                    continue
            out.append(line)
        for k in ("ADMIN_USER", "ADMIN_PASS"):
            if k in env and k not in seen:
                out.append(f"{k}={env[k]}")
        CFG.write_text("\n".join(out) + "\n", encoding="utf-8")

    return env


def main():
    env = ensure_config()
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    for k, v in env.items():
        os.environ[k] = v
    os.environ["OUTPUT_DIR"] = str(DATA_DIR)

    if not (DATA_DIR / ".hashes.json").exists() or env.get("REGENERATE") == "1":
        subprocess.run([sys.executable, str(ROOT / "app" / "generator.py")], check=True)  # nosec B603

    PID_FILE.write_text(str(os.getpid()), encoding="utf-8")

    def cleanup(_sig=None, _frame=None):
        if PID_FILE.exists():
            PID_FILE.unlink(missing_ok=True)
        sys.exit(0)

    signal.signal(signal.SIGINT, cleanup)
    signal.signal(signal.SIGTERM, cleanup)

    sys.path.insert(0, str(ROOT / "app"))
    import app as gv_app
    gv_app.ensure_db()
    port = int(os.environ.get("PORT", "8080"))
    print(f"[GHOST VECTOR] Listening on http://127.0.0.1:{port}/board")
    print("[GHOST VECTOR] Press Ctrl+C or run Stop-GHOST-VECTOR.bat to stop.")
    try:
        gv_app.app.run(host="127.0.0.1", port=port, threaded=True, use_reloader=False)
    finally:
        if PID_FILE.exists():
            PID_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
