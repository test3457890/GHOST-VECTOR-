#!/usr/bin/env python3
"""
SQLite persistence layer for GHOST VECTOR standalone CTF platform.

Uses WAL mode and atomic transactions so concurrent contestant submissions,
hint unlocks, and leaderboard queries remain consistent without duplicate scoring.
"""

import hashlib
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS competition_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    invite_code TEXT NOT NULL UNIQUE,
    created_by INTEGER,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    email TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'contestant',
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    is_active INTEGER NOT NULL DEFAULT 1,
    score_adjustment INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS challenges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT NOT NULL,
    points INTEGER NOT NULL,
    flag_hash TEXT NOT NULL,
    alt_flag_hash TEXT NOT NULL DEFAULT '',
    requires_slug TEXT NOT NULL DEFAULT '',
    files_json TEXT NOT NULL DEFAULT '[]',
    connection_info TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 1,
    is_custom INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL DEFAULT 100
);

CREATE TABLE IF NOT EXISTS hints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    challenge_id INTEGER NOT NULL REFERENCES challenges(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 1,
    content TEXT NOT NULL,
    cost INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS solves (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    challenge_id INTEGER NOT NULL REFERENCES challenges(id) ON DELETE CASCADE,
    points_awarded INTEGER NOT NULL,
    is_test INTEGER NOT NULL DEFAULT 0,
    solved_at TEXT NOT NULL,
    UNIQUE(user_id, challenge_id)
);

CREATE TABLE IF NOT EXISTS hint_unlocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    team_id INTEGER REFERENCES teams(id) ON DELETE SET NULL,
    hint_id INTEGER NOT NULL REFERENCES hints(id) ON DELETE CASCADE,
    cost_paid INTEGER NOT NULL DEFAULT 0,
    unlocked_at TEXT NOT NULL,
    UNIQUE(user_id, hint_id)
);

CREATE TABLE IF NOT EXISTS submissions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    username TEXT NOT NULL DEFAULT 'anonymous',
    challenge_id INTEGER REFERENCES challenges(id) ON DELETE SET NULL,
    challenge_name TEXT NOT NULL DEFAULT '',
    provided_preview TEXT NOT NULL DEFAULT '',
    is_correct INTEGER NOT NULL DEFAULT 0,
    ip_addr TEXT NOT NULL DEFAULT '',
    is_suspicious INTEGER NOT NULL DEFAULT 0,
    suspicious_reason TEXT NOT NULL DEFAULT '',
    submitted_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
"""


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha_norm(s):
    return hashlib.sha256(s.strip().upper().encode()).hexdigest()


def db_path(data_dir):
    return os.path.join(data_dir, "ghost_vector.db")


def get_conn(data_dir):
    conn = sqlite3.connect(db_path(data_dir), timeout=15.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=10000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def builtin_challenges(env, hashes):
    """Return the 8 canonical GHOST VECTOR challenges with hashed flags."""
    p1_hashes = hashes.get("phase1", ["", "", ""])
    m_hashes = hashes.get("markers", ["", "", "", ""])
    final_raw = env.get("FLAG_FINAL", "").strip()
    final_hash = sha_norm(final_raw) if final_raw else ""

    def wrap_hash(env_key):
        val = env.get(env_key, "").strip()
        if not val:
            return ""
        return sha_norm(f"AstroSec{{{val}}}")

    story_p1 = (
        "Experimental relay satellite GHOST-01 was declared lost eleven years ago. "
        "It just woke up and is broadcasting a corrupted housekeeping stream on a "
        "dead downlink. Download ghost_telemetry.csv and find what is hiding inside it."
    )
    story_p2 = (
        "The ghost signal was a handshake. GHOST-01 has opened a second channel on "
        "the hydrogen line and is sending fragments of its navigation solution. "
        "Recover the marker code (format: NAV_WORD_WORD_N). Submit as-is or wrapped as AstroSec{NAV_...}."
    )

    return [
        {
            "slug": "01-g1-power-loss",
            "name": "G1 Power Loss",
            "category": "Phase 1: Ghost Signal",
            "description": story_p1 + "\n\n[G1] Something is wrong with the power readings.",
            "points": 100,
            "flag_hash": p1_hashes[0],
            "alt_flag_hash": "",
            "requires_slug": "",
            "files": ["ghost_telemetry.csv"],
            "connection_info": "",
            "sort_order": 1,
            "hints": [
                ("A satellite with a working downlink should never report a completely empty battery.", 0),
                ("Filter for rows where Battery_pct is exactly 0. Look at the other values on those rows.", 10),
                ("On those rows Signal_Strength_dBm is a positive whole number. Look it up in an ASCII table.", 25),
            ],
        },
        {
            "slug": "02-g2-clock-drift",
            "name": "G2 Clock Drift",
            "category": "Phase 1: Ghost Signal",
            "description": story_p1 + "\n\n[G2] The clock is not keeping time.",
            "points": 200,
            "flag_hash": p1_hashes[1],
            "alt_flag_hash": "",
            "requires_slug": "",
            "files": ["ghost_telemetry.csv"],
            "connection_info": "",
            "sort_order": 2,
            "hints": [
                ("The satellite samples on a regular schedule. Work out what that schedule is.", 0),
                ("Calculate the time between each row and the next. Most gaps are identical.", 20),
                ("Each unusual gap, measured in seconds, is a character code.", 50),
            ],
        },
        {
            "slug": "03-g3-thermal-whisper",
            "name": "G3 Thermal Whisper",
            "category": "Phase 1: Ghost Signal",
            "description": story_p1 + "\n\n[G3] The thermal sensor is whispering, one bit at a time.",
            "points": 300,
            "flag_hash": p1_hashes[2],
            "alt_flag_hash": "",
            "requires_slug": "",
            "files": ["ghost_telemetry.csv"],
            "connection_info": "",
            "sort_order": 3,
            "hints": [
                ("The temperature is recorded with more precision than any real sensor needs.", 0),
                ("Multiply by 1000 to get whole millidegrees. Is each value odd or even?", 30),
                ("Start at the first row. Take the lowest bit of each value, group into 8 bits, decode as ASCII.", 75),
            ],
        },
        {
            "slug": "04-v1-sync",
            "name": "V1 SYNC",
            "category": "Phase 2: Silent Vector",
            "description": story_p2 + "\n\n[V1 SYNC] The satellite keeps returning to one exact frequency.",
            "points": 150,
            "flag_hash": m_hashes[0],
            "alt_flag_hash": wrap_hash("CODE_V1"),
            "requires_slug": "01-g1-power-loss",
            "files": ["vector_telemetry.csv"],
            "connection_info": "",
            "sort_order": 4,
            "hints": [
                ("One frequency appears far more often than chance allows. Radio astronomers know it well.", 0),
                ("Filter for Frequency_MHz == 1420.400.", 15),
                ("Read Pulse_Duration on those rows, in order, as ASCII.", 38),
            ],
        },
        {
            "slug": "05-v2-vector",
            "name": "V2 VECTOR",
            "category": "Phase 2: Silent Vector",
            "description": story_p2 + "\n\n[V2 VECTOR] Listen to the rhythm between those returns.",
            "points": 250,
            "flag_hash": m_hashes[1],
            "alt_flag_hash": wrap_hash("CODE_V2"),
            "requires_slug": "01-g1-power-loss",
            "files": ["vector_telemetry.csv"],
            "connection_info": "",
            "sort_order": 5,
            "hints": [
                ("Ignore what the marker rows say. Look at when they happen.", 0),
                ("Calculate the gaps between consecutive 1420.400 rows. Only a few distinct values appear.", 25),
                ("Two values are short and long signals. The others are pauses. Think telegraph.", 62),
            ],
        },
        {
            "slug": "06-v3-coord",
            "name": "V3 COORD",
            "category": "Phase 2: Silent Vector",
            "description": story_p2 + "\n\n[V3 COORD] The star map is darker than it looks.",
            "points": 200,
            "flag_hash": m_hashes[2],
            "alt_flag_hash": wrap_hash("CODE_V3"),
            "requires_slug": "01-g1-power-loss",
            "files": ["starmap.png"],
            "connection_info": "",
            "sort_order": 6,
            "hints": [
                ("The sky in the star map is not all the same black.", 0),
                ("Inspect exact pixel values, or push brightness and levels to the maximum.", 20),
                ("Pixels that are exactly (1,1,1) form text.", 50),
            ],
        },
        {
            "slug": "07-v4-prime",
            "name": "V4 PRIME",
            "category": "Phase 2: Silent Vector",
            "description": story_p2 + "\n\n[V4 PRIME] Only the indivisible pulses matter. Count them modulo 127.",
            "points": 350,
            "flag_hash": m_hashes[3],
            "alt_flag_hash": wrap_hash("CODE_V4"),
            "requires_slug": "01-g1-power-loss",
            "files": ["vector_telemetry.csv"],
            "connection_info": "",
            "sort_order": 7,
            "hints": [
                ("Exclude the marker rows. Some of the remaining pulse durations can only be divided by 1 and themselves.", 0),
                ("Keep only the prime Pulse_Duration values, in file order.", 35),
                ("Take each prime mod 127 and read the result as ASCII.", 88),
            ],
        },
        {
            "slug": "08-final-bring-it-home",
            "name": "FINAL Bring It Home",
            "category": "Final: Handshake",
            "description": (
                "All four navigation markers are recovered. Now bring GHOST-01 home.\n\n"
                "1. Open HANDSHAKE.SYS on the recovery terminal and lock in all four markers.\n"
                "2. Verify your method with a judge (or use your alignment slate in practice mode).\n"
                "3. Transmit the master coordinate on HANDSHAKE.SYS.\n"
                "4. Submit the revealed FINAL flag below."
            ),
            "points": 500,
            "flag_hash": final_hash,
            "alt_flag_hash": "",
            "requires_slug": "04-v1-sync,05-v2-vector,06-v3-coord,07-v4-prime",
            "files": [],
            "connection_info": "/handshake",
            "sort_order": 8,
            "hints": [],
        },
    ]


def ensure_lifecycle_defaults(conn, env=None):
    """Ensure session lifecycle keys exist in competition_state (idempotent for restored DBs)."""
    env = env or {}
    defaults = {
        "status": env.get("COMPETITION_STATUS", "running"),
        "title": "GHOST VECTOR",
        "mode": env.get("COMPETITION_MODE", "individual"),
        "end_time": env.get("COMPETITION_END_TIME", ""),
        "session_label": env.get("SESSION_LABEL", "SESSION-01"),
        "registration_open": "0" if env.get("REGISTRATION_OPEN", "1") == "0" else "1",
        "reset_count": "0",
        "last_reset_at": "",
    }
    for k, v in defaults.items():
        conn.execute(
            "INSERT OR IGNORE INTO competition_state (key, value) VALUES (?, ?)",
            (k, v),
        )


def init_db(data_dir, env, hashes, log=None):
    """Initialize SQLite schema, default competition state, admin user, and 8 challenges."""
    os.makedirs(data_dir, exist_ok=True)
    conn = get_conn(data_dir)
    try:
        conn.executescript(SCHEMA)
        conn.execute("BEGIN IMMEDIATE")

        ensure_lifecycle_defaults(conn, env)

        admin_user = env.get("ADMIN_USER", "admin").strip() or "admin"
        admin_pass = env.get("ADMIN_PASS", "").strip()
        row = conn.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1").fetchone()
        if not row:
            if not admin_pass:
                admin_pass = secrets.token_urlsafe(12)
                if log:
                    log.warning("Generated initial admin password for '%s': %s", admin_user, admin_pass)
            conn.execute(
                """INSERT INTO users (username, email, password_hash, role, is_active, created_at)
                   VALUES (?, ?, ?, 'admin', 1, ?)""",
                (admin_user, "admin@astrosec.local", generate_password_hash(admin_pass), now_iso()),
            )

        for c in builtin_challenges(env, hashes):
            existing = conn.execute("SELECT id FROM challenges WHERE slug = ?", (c["slug"],)).fetchone()
            if existing:
                # Sync hashes if flags changed in config, without clobbering admin text/points edits.
                conn.execute(
                    "UPDATE challenges SET flag_hash = ?, alt_flag_hash = ? WHERE id = ?",
                    (c["flag_hash"], c["alt_flag_hash"], existing["id"]),
                )
            else:
                cur = conn.execute(
                    """INSERT INTO challenges
                       (slug, name, category, description, points, flag_hash, alt_flag_hash,
                        requires_slug, files_json, connection_info, enabled, is_custom, sort_order)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?)""",
                    (
                        c["slug"], c["name"], c["category"], c["description"], c["points"],
                        c["flag_hash"], c["alt_flag_hash"], c["requires_slug"],
                        json.dumps(c["files"]), c["connection_info"], c["sort_order"],
                    ),
                )
                cid = cur.lastrowid
                for idx, (h_text, h_cost) in enumerate(c["hints"], 1):
                    conn.execute(
                        "INSERT INTO hints (challenge_id, sort_order, content, cost) VALUES (?, ?, ?, ?)",
                        (cid, idx, h_text, h_cost),
                    )
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
