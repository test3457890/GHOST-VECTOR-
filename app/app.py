#!/usr/bin/env python3
"""
GHOST VECTOR CTF: recovery terminal & Mission Control platform.

Preserves all original Recovery Terminal routes (/, /vector, /handshake,
/download/<name>, /api/uplink, /api/handshake, /api/transmit, /health)
and adds a full self-contained SQLite-backed CTF platform (/board,
/leaderboard, /briefing, /login, /register, /profile, /admin).
"""

import csv
import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time
from collections import defaultdict, deque
from functools import wraps

from flask import (Flask, abort, g, jsonify, redirect, render_template,
                   request, send_file, send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db
import exercise

DATA_DIR = os.environ.get("OUTPUT_DIR", "/app/data")
PHASE2_GATE = os.environ.get("PHASE2_GATE", "open").lower()  # open | gated
PRIZE_KEY_HASH = os.environ.get("PRIZE_KEY_HASH", "").strip().lower()
FLAG_FINAL = os.environ.get("FLAG_FINAL", "").strip()
RATE_LIMIT = int(os.environ.get("RATE_LIMIT", "12"))          # attempts
RATE_WINDOW = int(os.environ.get("RATE_WINDOW", "60"))        # seconds
MAX_INPUT = 200
MAX_JSON_BYTES = 2048

log = logging.getLogger("ghost-vector")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = Flask(__name__)

_key = os.environ.get("SECRET_KEY", "")
if not _key or _key.startswith("change-me") or len(_key) < 16:
    log.warning("SECRET_KEY is missing or weak. Using a random key for this run. "
                "Set a long random SECRET_KEY in config/flags.env.")
    _key = secrets.token_hex(32)
app.secret_key = _key
app.config.update(
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,  # 10 MB max (for admin DB restore); JSON APIs enforce 2 KB
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Strict",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "0") == "1",
    SESSION_COOKIE_NAME="gv_session",
)

if os.environ.get("TRUST_PROXY", "0") == "1":
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

PHASE1_FILES = {"ghost_telemetry.csv"}
PHASE2_FILES = {"vector_telemetry.csv", "starmap.png"}
ALLOWED_DOWNLOADS = PHASE1_FILES | PHASE2_FILES

CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
       "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


# ------------------------------------------------------------------ helpers

class RateLimiter:
    """Sliding-window limiter per (client, endpoint). Thread safe."""

    def __init__(self):
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key, limit=None):
        lim = RATE_LIMIT if limit is None else limit
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > RATE_WINDOW:
                q.popleft()
            if len(q) >= lim:
                return False
            q.append(now)
            return True


limiter = RateLimiter()
_hashes = None
_db_initialized = False
_db_lock = threading.Lock()


def load_hashes():
    global _hashes
    if _hashes is None:
        hash_path = os.path.join(DATA_DIR, ".hashes.json")
        if os.path.exists(hash_path):
            with open(hash_path) as f:
                _hashes = json.load(f)
        else:
            _hashes = {"phase1": ["", "", ""], "markers": ["", "", "", ""]}
    return _hashes


def ensure_db():
    global _db_initialized
    if _db_initialized:
        return
    with _db_lock:
        if not _db_initialized:
            hashes = load_hashes()
            db.init_db(DATA_DIR, os.environ, hashes, log=log)
            _db_initialized = True


def get_db():
    ensure_db()
    if "db" not in g:
        g.db = db.get_conn(DATA_DIR)
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def sha(s):
    return hashlib.sha256(s.strip().upper().encode()).hexdigest()


def strip_wrapper(s):
    s = s.strip()
    if s.lower().startswith("astrosec{") and s.endswith("}"):
        return s[9:-1]
    return s


def phase2_unlocked():
    return PHASE2_GATE == "open" or session.get("phase2")


def slow_down():
    time.sleep(0.4)


def json_body(max_bytes=MAX_JSON_BYTES):
    if (request.content_length or 0) > max_bytes:
        abort(413)
    if not request.is_json:
        abort(415)
    raw = request.get_data()
    if len(raw) > max_bytes:
        abort(413)
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        abort(400)
    return body


def text_field(body, name, max_len=MAX_INPUT):
    v = body.get(name, "")
    if not isinstance(v, str) or len(v) > max_len:
        abort(400)
    return v


def check_rate(endpoint, limit=None):
    if not limiter.allow((request.remote_addr, endpoint), limit=limit):
        log.warning("rate limit hit: %s on %s", request.remote_addr, endpoint)
        abort(429)


def get_csrf_token():
    tok = session.get("csrf_token")
    if not tok:
        tok = secrets.token_hex(24)
        session["csrf_token"] = tok
    return tok


def verify_csrf():
    expected = session.get("csrf_token", "")
    provided = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token") or ""
    if not expected or not hmac.compare_digest(expected, provided):
        abort(403)


def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    conn = get_db()
    user = conn.execute(
        """SELECT u.*, t.name AS team_name, t.invite_code AS team_invite
           FROM users u LEFT JOIN teams t ON u.team_id = t.id
           WHERE u.id = ? AND u.is_active = 1""",
        (uid,),
    ).fetchone()
    if not user:
        session.clear()
        return None
    return user


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not current_user():
            if request.path.startswith("/api/"):
                abort(403)
            return redirect(url_for("login", next=request.path))
        return fn(*args, **kwargs)
    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        u = current_user()
        if not u or u["role"] != "admin":
            abort(403)
        return fn(*args, **kwargs)
    return wrapper


def get_comp_state(conn):
    rows = conn.execute("SELECT key, value FROM competition_state").fetchall()
    return {r["key"]: r["value"] for r in rows}


def user_solved_slugs(conn, user):
    is_test = 1 if (user["role"] == "admin" and session.get("admin_test_mode")) else 0
    if user["team_id"] and not is_test:
        rows = conn.execute(
            """SELECT DISTINCT c.slug FROM solves s
               JOIN challenges c ON s.challenge_id = c.id
               WHERE (s.user_id = ? OR s.team_id = ?) AND s.is_test = 0""",
            (user["id"], user["team_id"]),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT DISTINCT c.slug FROM solves s
               JOIN challenges c ON s.challenge_id = c.id
               WHERE s.user_id = ? AND s.is_test = ?""",
            (user["id"], is_test),
        ).fetchall()
    return {r["slug"] for r in rows}


def is_challenge_unlocked(chal, solved_slugs):
    req = [r.strip() for r in (chal["requires_slug"] or "").split(",") if r.strip()]
    return all(r in solved_slugs for r in req)


def compute_user_score(conn, user):
    is_test = 1 if (user["role"] == "admin" and session.get("admin_test_mode")) else 0
    if user["team_id"] and not is_test:
        earned = conn.execute(
            """SELECT COALESCE(SUM(pts), 0) FROM (
                 SELECT MAX(s.points_awarded) AS pts FROM solves s
                 WHERE (s.user_id = ? OR s.team_id = ?) AND s.is_test = 0
                 GROUP BY s.challenge_id
               )""",
            (user["id"], user["team_id"]),
        ).fetchone()[0]
        spent = conn.execute(
            """SELECT COALESCE(SUM(cost), 0) FROM (
                 SELECT MAX(h.cost_paid) AS cost FROM hint_unlocks h
                 WHERE (h.user_id = ? OR h.team_id = ?)
                 GROUP BY h.hint_id
               )""",
            (user["id"], user["team_id"]),
        ).fetchone()[0]
    else:
        earned = conn.execute(
            "SELECT COALESCE(SUM(points_awarded), 0) FROM solves WHERE user_id = ? AND is_test = ?",
            (user["id"], is_test),
        ).fetchone()[0]
        spent = conn.execute(
            "SELECT COALESCE(SUM(cost_paid), 0) FROM hint_unlocks WHERE user_id = ?",
            (user["id"],),
        ).fetchone()[0]
    return int(earned) - int(spent) + int(user["score_adjustment"] or 0)


def log_audit(conn, actor, action, target="", details=""):
    conn.execute(
        "INSERT INTO audit_logs (actor, action, target, details, created_at) VALUES (?, ?, ?, ?, ?)",
        (actor, action, target, details, db.now_iso()),
    )


def detect_suspicious(conn, user, challenge_id, is_correct, ip_addr):
    reasons = []
    recent_wrong = conn.execute(
        """SELECT COUNT(*) FROM submissions
           WHERE user_id = ? AND is_correct = 0
           AND submitted_at >= datetime('now', '-2 minutes')""",
        (user["id"],),
    ).fetchone()[0]
    if recent_wrong >= 8:
        reasons.append("rapid_wrong_attempts")
    if is_correct:
        other_users = conn.execute(
            """SELECT COUNT(DISTINCT user_id) FROM submissions
               WHERE ip_addr = ? AND user_id != ? AND is_correct = 1""",
            (ip_addr, user["id"]),
        ).fetchone()[0]
        if other_users >= 3:
            reasons.append("shared_ip_multi_account_solve")
    return 1 if reasons else 0, ",".join(reasons)


# ------------------------------------------------------------------ security hooks

@app.context_processor
def inject_globals():
    u = None
    try:
        u = current_user()
    except Exception:
        u = None
    return {
        "nav_user": u,
        "csrf_token": get_csrf_token(),
        "test_mode": bool(u and u["role"] == "admin" and session.get("admin_test_mode")),
    }


@app.after_request
def security_headers(resp):
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


ERRORS = {400: "BAD REQUEST", 403: "ACCESS DENIED", 404: "NOT FOUND",
          405: "METHOD NOT ALLOWED", 413: "REQUEST TOO LARGE",
          415: "JSON REQUIRED", 429: "TOO MANY ATTEMPTS. WAIT A MINUTE.",
          500: "INTERNAL ERROR"}


@app.errorhandler(400)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(405)
@app.errorhandler(413)
@app.errorhandler(415)
@app.errorhandler(429)
@app.errorhandler(500)
def handle_error(e):
    code = getattr(e, "code", 500) or 500
    return jsonify(ok=False, message=ERRORS.get(code, "ERROR")), code


# ------------------------------------------------------------------ original terminal pages

@app.route("/")
def index():
    return render_template("index.html", unlocked=phase2_unlocked(), gate=PHASE2_GATE)


@app.route("/download/<name>")
def download(name):
    if name in PHASE1_FILES:
        return send_from_directory(DATA_DIR, name, as_attachment=True)
    if name in PHASE2_FILES:
        if not phase2_unlocked() and not current_user():
            abort(403)
        return send_from_directory(DATA_DIR, name, as_attachment=True)
    abort(404)


@app.route("/vector")
def vector():
    if not phase2_unlocked():
        return redirect(url_for("index"))
    return render_template("vector.html")


@app.route("/handshake")
def handshake():
    if not phase2_unlocked():
        return redirect(url_for("index"))
    return render_template("handshake.html",
                           markers_ok=session.get("markers_ok", False),
                           configured=bool(PRIZE_KEY_HASH))


# ------------------------------------------------------------------ original terminal APIs

@app.post("/api/uplink")
def uplink():
    check_rate("uplink")
    flag = text_field(json_body(), "flag")
    slow_down()
    if any(hmac.compare_digest(sha(flag), x) for x in load_hashes()["phase1"]):
        session["phase2"] = True
        return jsonify(ok=True, message="UPLINK ESTABLISHED. Vector channel open.",
                       next=url_for("vector"))
    return jsonify(ok=False, message="CARRIER LOST. Signature not recognized.")


@app.post("/api/handshake")
def api_handshake():
    if not phase2_unlocked():
        abort(403)
    check_rate("handshake")
    codes = json_body().get("codes", [])
    if (not isinstance(codes, list) or len(codes) != 4
            or not all(isinstance(c, str) and len(c) <= MAX_INPUT for c in codes)):
        return jsonify(ok=False, message="FOUR MARKER CODES REQUIRED.")
    slow_down()
    h = load_hashes()["markers"]
    results = [hmac.compare_digest(sha(strip_wrapper(c)), h[i]) for i, c in enumerate(codes)]
    if all(results):
        session["markers_ok"] = True
        log.info("markers locked by %s", request.remote_addr)
        return jsonify(ok=True, results=results, message=(
            "ALL FOUR MARKERS LOCKED. Final alignment requires an ALIGNMENT "
            "SLATE. Report to a judge with your markers and be ready to "
            "explain how you recovered each one."))
    return jsonify(ok=False, results=results,
                   message="ALIGNMENT FAILED. One or more markers rejected.")


@app.post("/api/transmit")
def transmit():
    if not session.get("markers_ok"):
        abort(403)
    check_rate("transmit")
    coord = text_field(json_body(), "coordinate")
    if not PRIZE_KEY_HASH:
        return jsonify(ok=False, message="TRANSMITTER OFFLINE. Staff have not "
                       "configured the master coordinate.")
    slow_down()
    if hmac.compare_digest(sha(coord), PRIZE_KEY_HASH):
        log.info("master coordinate accepted from %s", request.remote_addr)
        msg = "MASTER COORDINATE ACCEPTED. GHOST-01 IS COMING HOME."
        if FLAG_FINAL:
            msg += " Submit this flag to the scoreboard: " + FLAG_FINAL
        else:
            msg += " Show this screen to the judge to complete verification."
        return jsonify(ok=True, message=msg, flag=FLAG_FINAL or None)
    return jsonify(ok=False, message="COORDINATE REJECTED. Check your slate.")


@app.route("/health")
def health():
    return jsonify(status="ok")


# ------------------------------------------------------------------ auth & contestant routes

@app.route("/briefing")
def briefing():
    return render_template("briefing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    conn = get_db()
    state = get_comp_state(conn)
    reg_closed = state.get("registration_open", "1") == "0"
    if request.method == "GET":
        return render_template("register.html", registration_closed=reg_closed)
    check_rate("register", limit=max(10, RATE_LIMIT))
    verify_csrf()
    if reg_closed:
        return render_template(
            "register.html",
            registration_closed=True,
            error="Registration is closed for the current exercise session.",
        ), 403
    username = (request.form.get("username") or "").strip()
    email = (request.form.get("email") or "").strip()[:120]
    password = request.form.get("password") or ""
    team_action = request.form.get("team_action") or "none"
    team_name = (request.form.get("team_name") or "").strip()[:40]
    invite_code = (request.form.get("invite_code") or "").strip().upper()[:20]

    if not re.fullmatch(r"[A-Za-z0-9_-]{3,32}", username):
        return render_template("register.html", error="Username must be 3-32 characters (letters, numbers, _ or -)."), 400
    if len(password) < 8 or len(password) > 128:
        return render_template("register.html", error="Password must be 8-128 characters."), 400

    pw_hash = generate_password_hash(password, method="pbkdf2:sha256:150000")
    try:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            conn.execute("ROLLBACK")
            return render_template("register.html", error="Callsign already registered."), 409

        team_id = None
        if team_action == "create" and team_name:
            if conn.execute("SELECT id FROM teams WHERE name = ?", (team_name,)).fetchone():
                conn.execute("ROLLBACK")
                return render_template("register.html", error="Team name already exists."), 409
            code = secrets.token_hex(4).upper()
            cur_t = conn.execute(
                "INSERT INTO teams (name, invite_code, is_active, created_at) VALUES (?, ?, 1, ?)",
                (team_name, code, db.now_iso()),
            )
            team_id = cur_t.lastrowid
        elif team_action == "join" and invite_code:
            t_row = conn.execute(
                "SELECT id FROM teams WHERE invite_code = ? AND is_active = 1", (invite_code,)
            ).fetchone()
            if not t_row:
                conn.execute("ROLLBACK")
                return render_template("register.html", error="Invalid team invite code."), 400
            team_id = t_row["id"]

        cur_u = conn.execute(
            """INSERT INTO users (username, email, password_hash, role, team_id, is_active, created_at)
               VALUES (?, ?, ?, 'contestant', ?, 1, ?)""",
            (username, email, pw_hash, team_id, db.now_iso()),
        )
        uid = cur_u.lastrowid
        if team_id and team_action == "create":
            conn.execute("UPDATE teams SET created_by = ? WHERE id = ?", (uid, team_id))
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        return render_template("register.html", error="Registration conflict. Try another callsign."), 409

    session.clear()
    session["user_id"] = uid
    session["role"] = "contestant"
    session["csrf_token"] = secrets.token_hex(24)
    return redirect(url_for("board"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")
    check_rate("login", limit=max(15, RATE_LIMIT))
    verify_csrf()
    username = (request.form.get("username") or "").strip()
    password = request.form.get("password") or ""
    conn = get_db()
    u = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    slow_down()
    if not u or not u["is_active"] or not check_password_hash(u["password_hash"], password):
        return render_template("login.html", error="Invalid callsign or access key."), 401

    session.clear()
    session["user_id"] = u["id"]
    session["role"] = u["role"]
    session["csrf_token"] = secrets.token_hex(24)
    return redirect(url_for("admin_dashboard") if u["role"] == "admin" else url_for("board"))


@app.post("/logout")
def logout():
    verify_csrf()
    session.clear()
    return redirect(url_for("index"))


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    conn = get_db()
    u = current_user()
    msg = None
    err = None
    if request.method == "POST":
        verify_csrf()
        action = request.form.get("action")
        if action == "create_team":
            tname = (request.form.get("team_name") or "").strip()[:40]
            if len(tname) < 2:
                err = "Team name must be at least 2 characters."
            else:
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    code = secrets.token_hex(4).upper()
                    cur = conn.execute(
                        "INSERT INTO teams (name, invite_code, created_by, is_active, created_at) VALUES (?, ?, ?, 1, ?)",
                        (tname, code, u["id"], db.now_iso()),
                    )
                    conn.execute("UPDATE users SET team_id = ? WHERE id = ?", (cur.lastrowid, u["id"]))
                    conn.execute("COMMIT")
                    msg = f"Squadron '{tname}' created. Invite code: {code}"
                except sqlite3.IntegrityError:
                    conn.execute("ROLLBACK")
                    err = "Squadron name already taken."
        elif action == "join_team":
            code = (request.form.get("invite_code") or "").strip().upper()
            t = conn.execute("SELECT id, name FROM teams WHERE invite_code = ? AND is_active = 1", (code,)).fetchone()
            if not t:
                err = "Invite code not found."
            else:
                conn.execute("UPDATE users SET team_id = ? WHERE id = ?", (t["id"], u["id"]))
                msg = f"Joined squadron '{t['name']}'."
        elif action == "leave_team":
            conn.execute("UPDATE users SET team_id = NULL WHERE id = ?", (u["id"],))
            msg = "Left squadron. Participating individually."
        u = current_user()
    score = compute_user_score(conn, u)
    return render_template("profile.html", user=u, score=score, message=msg, error=err)


# ------------------------------------------------------------------ mission board & leaderboard

@app.route("/board")
@login_required
def board():
    conn = get_db()
    u = current_user()
    state = get_comp_state(conn)
    solved = user_solved_slugs(conn, u)
    score = compute_user_score(conn, u)

    all_chals = conn.execute(
        "SELECT * FROM challenges WHERE enabled = 1 ORDER BY sort_order ASC, id ASC"
    ).fetchall()

    unlocked_hints_rows = conn.execute(
        "SELECT hint_id FROM hint_unlocks WHERE user_id = ?", (u["id"],)
    ).fetchall()
    unlocked_hint_ids = {r["hint_id"] for r in unlocked_hints_rows}

    challenges_view = []
    for c in all_chals:
        unlocked = is_challenge_unlocked(c, solved)
        is_solved = c["slug"] in solved
        hints_rows = conn.execute(
            "SELECT id, sort_order, content, cost FROM hints WHERE challenge_id = ? ORDER BY sort_order ASC",
            (c["id"],),
        ).fetchall()
        hints_view = []
        for h in hints_rows:
            h_unlocked = h["id"] in unlocked_hint_ids
            hints_view.append({
                "id": h["id"],
                "sort_order": h["sort_order"],
                "cost": h["cost"],
                "unlocked": h_unlocked,
                "content": h["content"] if h_unlocked else "",
            })
        challenges_view.append({
            "id": c["id"],
            "slug": c["slug"],
            "name": c["name"],
            "category": c["category"],
            "description": c["description"] if unlocked else "LOCKED: Complete prerequisite missions to decrypt this transmission.",
            "points": c["points"],
            "files": json.loads(c["files_json"] or "[]") if unlocked else [],
            "connection_info": c["connection_info"] if unlocked else "",
            "requires_slug": c["requires_slug"],
            "unlocked": unlocked,
            "solved": is_solved,
            "hints": hints_view,
        })

    total_enabled = len(all_chals)
    solved_count = sum(1 for c in challenges_view if c["solved"])
    all_complete = total_enabled > 0 and solved_count == total_enabled

    return render_template(
        "board.html",
        user=u,
        state=state,
        score=score,
        challenges=challenges_view,
        solved_count=solved_count,
        total_enabled=total_enabled,
        all_complete=all_complete,
    )


@app.post("/api/board/submit")
@login_required
def api_board_submit():
    check_rate("board_submit")
    verify_csrf()
    body = json_body()
    chal_id = body.get("challenge_id")
    flag = text_field(body, "flag").strip()
    if not isinstance(chal_id, int) or not flag:
        return jsonify(ok=False, message="INVALID SUBMISSION."), 400

    conn = get_db()
    u = current_user()
    state = get_comp_state(conn)
    is_test = 1 if (u["role"] == "admin" and session.get("admin_test_mode")) else 0

    if state.get("status") != "running" and u["role"] != "admin":
        return jsonify(ok=False, message=f"MISSION CONTROL IS {state.get('status', 'PAUSED').upper()}."), 403

    c = conn.execute("SELECT * FROM challenges WHERE id = ? AND enabled = 1", (chal_id,)).fetchone()
    if not c:
        return jsonify(ok=False, message="CHALLENGE NOT AVAILABLE."), 404

    solved = user_solved_slugs(conn, u)
    if not is_challenge_unlocked(c, solved):
        conn.execute(
            """INSERT INTO submissions (user_id, username, challenge_id, challenge_name,
               provided_preview, is_correct, ip_addr, is_suspicious, suspicious_reason, submitted_at)
               VALUES (?, ?, ?, ?, ?, 0, ?, 1, 'locked_challenge_attempt', ?)""",
            (u["id"], u["username"], c["id"], c["name"], flag[:20], request.remote_addr, db.now_iso()),
        )
        return jsonify(ok=False, message="CHALLENGE LOCKED. Complete prerequisites first."), 403

    if c["slug"] in solved:
        return jsonify(ok=True, already_solved=True, message="ALREADY RECOVERED.")

    slow_down()
    cand_hash = sha(flag)
    correct = bool(c["flag_hash"] and hmac.compare_digest(cand_hash, c["flag_hash"]))
    if not correct and c["alt_flag_hash"]:
        correct = hmac.compare_digest(cand_hash, c["alt_flag_hash"])

    susp, reason = detect_suspicious(conn, u, c["id"], correct, request.remote_addr or "")
    preview = ("***" + flag[-4:]) if (correct and len(flag) > 4) else flag[:24]

    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """INSERT INTO submissions (user_id, username, challenge_id, challenge_name,
               provided_preview, is_correct, ip_addr, is_suspicious, suspicious_reason, submitted_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (u["id"], u["username"], c["id"], c["name"], preview, 1 if correct else 0,
             request.remote_addr or "", susp, reason, db.now_iso()),
        )
        if correct:
            if u["team_id"] and not is_test:
                dup = conn.execute(
                    "SELECT id FROM solves WHERE team_id = ? AND challenge_id = ? AND is_test = 0",
                    (u["team_id"], c["id"]),
                ).fetchone()
                if dup:
                    conn.execute("COMMIT")
                    return jsonify(ok=True, already_solved=True, message="ALREADY RECOVERED BY SQUADRON.")
            conn.execute(
                """INSERT INTO solves (user_id, team_id, challenge_id, points_awarded, is_test, solved_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (u["id"], u["team_id"], c["id"], c["points"], is_test, db.now_iso()),
            )
            if c["slug"] == "01-g1-power-loss":
                session["phase2"] = True
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        return jsonify(ok=True, already_solved=True, message="ALREADY RECOVERED.")

    if correct:
        new_score = compute_user_score(conn, u)
        return jsonify(ok=True, message=f"SIGNAL VERIFIED (+{c['points']} PTS).", score=new_score)
    return jsonify(ok=False, message="SIGNATURE REJECTED. Verify your telemetry analysis.")


@app.post("/api/board/hint")
@login_required
def api_board_hint():
    check_rate("board_hint", limit=20)
    verify_csrf()
    body = json_body()
    hint_id = body.get("hint_id")
    if not isinstance(hint_id, int):
        return jsonify(ok=False, message="INVALID HINT."), 400

    conn = get_db()
    u = current_user()
    h = conn.execute(
        """SELECT h.*, c.slug, c.requires_slug, c.enabled FROM hints h
           JOIN challenges c ON h.challenge_id = c.id WHERE h.id = ?""",
        (hint_id,),
    ).fetchone()
    if not h or not h["enabled"]:
        return jsonify(ok=False, message="HINT NOT FOUND."), 404

    solved = user_solved_slugs(conn, u)
    if not is_challenge_unlocked(h, solved):
        return jsonify(ok=False, message="CHALLENGE LOCKED."), 403

    try:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT id FROM hint_unlocks WHERE user_id = ? AND hint_id = ?",
            (u["id"], h["id"]),
        ).fetchone()
        if not existing:
            conn.execute(
                "INSERT INTO hint_unlocks (user_id, team_id, hint_id, cost_paid, unlocked_at) VALUES (?, ?, ?, ?, ?)",
                (u["id"], u["team_id"], h["id"], h["cost"], db.now_iso()),
            )
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")

    return jsonify(ok=True, content=h["content"], cost=h["cost"], score=compute_user_score(conn, u))


@app.route("/leaderboard")
def leaderboard():
    conn = get_db()
    state = get_comp_state(conn)
    users = conn.execute(
        """SELECT u.id, u.username, u.team_id, t.name AS team_name, u.score_adjustment
           FROM users u LEFT JOIN teams t ON u.team_id = t.id
           WHERE u.role = 'contestant' AND u.is_active = 1"""
    ).fetchall()

    board_rows = []
    for u in users:
        earned = conn.execute(
            "SELECT COALESCE(SUM(points_awarded), 0), COUNT(*), MAX(solved_at) FROM solves WHERE user_id = ? AND is_test = 0",
            (u["id"],),
        ).fetchone()
        spent = conn.execute(
            "SELECT COALESCE(SUM(cost_paid), 0) FROM hint_unlocks WHERE user_id = ?",
            (u["id"],),
        ).fetchone()[0]
        score = int(earned[0]) - int(spent) + int(u["score_adjustment"] or 0)
        board_rows.append({
            "username": u["username"],
            "team_name": u["team_name"] or "-",
            "score": score,
            "solves": int(earned[1]),
            "last_solve": earned[2] or "9999-99-99T99:99:99Z",
        })

    board_rows.sort(key=lambda r: (-r["score"], -r["solves"], r["last_solve"], r["username"].lower()))
    return render_template("leaderboard.html", rows=board_rows, state=state)


# ------------------------------------------------------------------ admin routes

@app.route("/admin")
@admin_required
def admin_dashboard():
    conn = get_db()
    state = get_comp_state(conn)
    chals = conn.execute("SELECT * FROM challenges ORDER BY sort_order ASC, id ASC").fetchall()
    hints_by_chal = defaultdict(list)
    for h in conn.execute("SELECT * FROM hints ORDER BY sort_order ASC, id ASC").fetchall():
        hints_by_chal[h["challenge_id"]].append(h)

    users = conn.execute(
        """SELECT u.*, t.name AS team_name FROM users u
           LEFT JOIN teams t ON u.team_id = t.id ORDER BY u.id ASC"""
    ).fetchall()
    teams = conn.execute("SELECT * FROM teams ORDER BY id ASC").fetchall()
    subs = conn.execute("SELECT * FROM submissions ORDER BY id DESC LIMIT 50").fetchall()
    suspicious = conn.execute(
        "SELECT * FROM submissions WHERE is_suspicious = 1 ORDER BY id DESC LIMIT 30"
    ).fetchall()
    audits = conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 30").fetchall()

    return render_template(
        "admin.html",
        state=state,
        chals=chals,
        hints_by_chal=hints_by_chal,
        users=users,
        teams=teams,
        subs=subs,
        suspicious=suspicious,
        audits=audits,
        test_mode=bool(session.get("admin_test_mode")),
    )


@app.post("/admin/competition")
@admin_required
def admin_competition():
    verify_csrf()
    conn = get_db()
    u = current_user()
    status = request.form.get("status", "running")
    mode = request.form.get("mode", "individual")
    end_time = (request.form.get("end_time") or "").strip()[:40]
    current_state = get_comp_state(conn)
    raw_label = request.form.get("session_label")
    if raw_label is None:
        session_label = current_state.get("session_label", "SESSION-01")
    else:
        cleaned_label = re.sub(r"[^A-Za-z0-9 _.-]", "", raw_label.strip())[:48]
        session_label = cleaned_label or "SESSION-01"
    raw_reg = request.form.get("registration_open")
    if raw_reg is None:
        registration_open = current_state.get("registration_open", "1")
    elif raw_reg in ("0", "1"):
        registration_open = raw_reg
    else:
        abort(400)
    if status not in ("running", "paused", "ended", "not_started"):
        abort(400)
    if mode not in ("individual", "team"):
        abort(400)
    conn.execute("INSERT OR REPLACE INTO competition_state (key, value) VALUES ('status', ?)", (status,))
    conn.execute("INSERT OR REPLACE INTO competition_state (key, value) VALUES ('mode', ?)", (mode,))
    conn.execute("INSERT OR REPLACE INTO competition_state (key, value) VALUES ('end_time', ?)", (end_time,))
    conn.execute("INSERT OR REPLACE INTO competition_state (key, value) VALUES ('session_label', ?)", (session_label,))
    conn.execute("INSERT OR REPLACE INTO competition_state (key, value) VALUES ('registration_open', ?)", (registration_open,))
    log_audit(
        conn,
        u["username"],
        "update_competition",
        details=f"status={status}, mode={mode}, session={session_label}, reg_open={registration_open}",
    )
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/test-mode")
@admin_required
def admin_test_mode():
    verify_csrf()
    action = request.form.get("action", "toggle")
    conn = get_db()
    u = current_user()
    if action == "reset":
        conn.execute("DELETE FROM solves WHERE user_id = ? AND is_test = 1", (u["id"],))
        conn.execute("DELETE FROM hint_unlocks WHERE user_id = ?", (u["id"],))
        log_audit(conn, u["username"], "reset_admin_test_solves")
    else:
        session["admin_test_mode"] = not bool(session.get("admin_test_mode"))
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/challenge/save")
@admin_required
def admin_challenge_save():
    verify_csrf()
    conn = get_db()
    u = current_user()
    cid = request.form.get("id")
    name = (request.form.get("name") or "").strip()[:80]
    category = (request.form.get("category") or "Custom").strip()[:60]
    description = (request.form.get("description") or "").strip()[:2000]
    points = max(0, min(10000, int(request.form.get("points") or 100)))
    enabled = 1 if request.form.get("enabled") == "1" else 0
    flag_plain = (request.form.get("flag") or "").strip()
    requires_slug = (request.form.get("requires_slug") or "").strip()[:200]

    if not name or not description:
        abort(400)

    if cid:
        if flag_plain:
            conn.execute(
                """UPDATE challenges SET name=?, category=?, description=?, points=?,
                   enabled=?, requires_slug=?, flag_hash=? WHERE id=?""",
                (name, category, description, points, enabled, requires_slug, sha(flag_plain), int(cid)),
            )
        else:
            conn.execute(
                """UPDATE challenges SET name=?, category=?, description=?, points=?,
                   enabled=?, requires_slug=? WHERE id=?""",
                (name, category, description, points, enabled, requires_slug, int(cid)),
            )
        log_audit(conn, u["username"], "edit_challenge", target=name)
    else:
        if not flag_plain:
            abort(400)
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") + "-" + secrets.token_hex(2)
        conn.execute(
            """INSERT INTO challenges (slug, name, category, description, points, flag_hash,
               requires_slug, files_json, enabled, is_custom, sort_order)
               VALUES (?, ?, ?, ?, ?, ?, ?, '[]', ?, 1, 50)""",
            (slug, name, category, description, points, sha(flag_plain), requires_slug, enabled),
        )
        log_audit(conn, u["username"], "create_challenge", target=name)
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/hint/add")
@admin_required
def admin_hint_add():
    verify_csrf()
    conn = get_db()
    u = current_user()
    cid = int(request.form.get("challenge_id") or 0)
    content = (request.form.get("content") or "").strip()[:500]
    cost = max(0, min(5000, int(request.form.get("cost") or 0)))
    if not cid or not content:
        abort(400)
    nxt = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM hints WHERE challenge_id = ?", (cid,)).fetchone()[0]
    conn.execute("INSERT INTO hints (challenge_id, sort_order, content, cost) VALUES (?, ?, ?, ?)",
                 (cid, nxt, content, cost))
    log_audit(conn, u["username"], "add_hint", target=f"challenge:{cid}")
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/hint/delete")
@admin_required
def admin_hint_delete():
    verify_csrf()
    conn = get_db()
    u = current_user()
    hid = int(request.form.get("hint_id") or 0)
    conn.execute("DELETE FROM hints WHERE id = ?", (hid,))
    log_audit(conn, u["username"], "delete_hint", target=f"hint:{hid}")
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/user/update")
@admin_required
def admin_user_update():
    verify_csrf()
    conn = get_db()
    actor = current_user()
    uid = int(request.form.get("user_id") or 0)
    action = request.form.get("action")
    target = conn.execute("SELECT username, role FROM users WHERE id = ?", (uid,)).fetchone()
    if not target:
        abort(404)
    if action == "toggle_active" and target["role"] != "admin":
        conn.execute("UPDATE users SET is_active = 1 - is_active WHERE id = ?", (uid,))
        log_audit(conn, actor["username"], "toggle_user", target=target["username"])
    elif action == "delete" and target["role"] != "admin":
        conn.execute("DELETE FROM users WHERE id = ?", (uid,))
        log_audit(conn, actor["username"], "delete_user", target=target["username"])
    elif action == "adjust_score":
        delta = max(-10000, min(10000, int(request.form.get("delta") or 0)))
        reason = (request.form.get("reason") or "manual adjustment").strip()[:120]
        conn.execute("UPDATE users SET score_adjustment = score_adjustment + ? WHERE id = ?", (delta, uid))
        log_audit(conn, actor["username"], "adjust_score", target=target["username"], details=f"{delta:+d}: {reason}")
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/reset")
@admin_required
def admin_reset():
    verify_csrf()
    if request.form.get("confirm") != "RESET":
        abort(400)
    conn = get_db()
    actor = current_user()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("DELETE FROM solves")
    conn.execute("DELETE FROM hint_unlocks")
    conn.execute("DELETE FROM submissions")
    conn.execute("UPDATE users SET score_adjustment = 0")
    if request.form.get("wipe_users") == "1":
        conn.execute("DELETE FROM users WHERE role != 'admin'")
        conn.execute("DELETE FROM teams")
    row = conn.execute("SELECT value FROM competition_state WHERE key = 'reset_count'").fetchone()
    new_count = int(row["value"]) + 1 if row and str(row["value"]).isdigit() else 1
    stamp = db.now_iso()
    conn.execute("INSERT OR REPLACE INTO competition_state (key, value) VALUES ('reset_count', ?)", (str(new_count),))
    conn.execute("INSERT OR REPLACE INTO competition_state (key, value) VALUES ('last_reset_at', ?)", (stamp,))
    sess_row = conn.execute("SELECT value FROM competition_state WHERE key = 'session_label'").fetchone()
    session_label = sess_row["value"] if sess_row else "SESSION-01"
    log_audit(
        conn,
        actor["username"],
        "reset_competition",
        details=f"wipe_users={request.form.get('wipe_users', '0')}, session={session_label}, reset_count={new_count}",
    )
    conn.execute("COMMIT")
    return redirect(url_for("admin_dashboard"))


@app.get("/admin/manifest")
@admin_required
def admin_manifest():
    conn = get_db()
    state = get_comp_state(conn)
    chals = conn.execute("SELECT * FROM challenges ORDER BY sort_order ASC, id ASC").fetchall()
    hint_counts = {
        r["challenge_id"]: r["cnt"]
        for r in conn.execute("SELECT challenge_id, COUNT(*) AS cnt FROM hints GROUP BY challenge_id").fetchall()
    }
    manifest = exercise.build_exercise_manifest(DATA_DIR, state, chals, hint_counts=hint_counts)
    if request.args.get("download") == "1":
        return send_file(
            io.BytesIO((json.dumps(manifest, indent=2) + "\n").encode("utf-8")),
            mimetype="application/json",
            as_attachment=True,
            download_name="exercise-manifest.json",
        )
    return jsonify(manifest)


@app.get("/admin/after-action")
@admin_required
def admin_after_action():
    fmt = request.args.get("format", "json").lower()
    conn = get_db()
    state = get_comp_state(conn)
    summary = exercise.build_after_action_summary(conn, state)
    if fmt == "md":
        safe_label = re.sub(r"[^A-Za-z0-9_-]", "-", summary["session_label"]).strip("-") or "session"
        return send_file(
            io.BytesIO(exercise.format_after_action_markdown(summary).encode("utf-8")),
            mimetype="text/markdown; charset=utf-8",
            as_attachment=True,
            download_name=f"after-action-{safe_label}.md",
        )
    return jsonify(summary)


@app.get("/admin/export")
@admin_required
def admin_export():
    fmt = request.args.get("format", "json").lower()
    conn = get_db()
    rows = conn.execute(
        """SELECT u.username, COALESCE(t.name, '') AS team, c.name AS challenge,
                  s.points_awarded, s.solved_at
           FROM solves s
           JOIN users u ON s.user_id = u.id
           JOIN challenges c ON s.challenge_id = c.id
           LEFT JOIN teams t ON u.team_id = t.id
           WHERE s.is_test = 0
           ORDER BY s.solved_at ASC"""
    ).fetchall()
    data = [dict(r) for r in rows]
    if fmt == "csv":
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=["username", "team", "challenge", "points_awarded", "solved_at"])
        w.writeheader()
        w.writerows(data)
        return send_file(
            io.BytesIO(buf.getvalue().encode("utf-8")),
            mimetype="text/csv",
            as_attachment=True,
            download_name="ghost_vector_results.csv",
        )
    return jsonify(exported_at=db.now_iso(), solves=data)


@app.get("/admin/backup")
@admin_required
def admin_backup():
    conn = get_db()
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.close()
    try:
        dst = sqlite3.connect(tmp.name)
        conn.backup(dst)
        dst.close()
        payload = open(tmp.name, "rb").read()
    finally:
        if os.path.exists(tmp.name):
            os.remove(tmp.name)
    return send_file(
        io.BytesIO(payload),
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name="ghost_vector_backup.db",
    )


@app.post("/admin/restore")
@admin_required
def admin_restore():
    verify_csrf()
    f = request.files.get("backup")
    if not f:
        abort(400)
    raw = f.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024 or not raw.startswith(b"SQLite format 3\x00"):
        abort(400)
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
    tmp.write(raw)
    tmp.close()
    try:
        src = sqlite3.connect(tmp.name)
        tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        if not {"users", "challenges", "solves"}.issubset(tables):
            src.close()
            abort(400)
        conn = get_db()
        src.backup(conn)
        src.close()
        db.ensure_lifecycle_defaults(conn)
        log_audit(conn, current_user()["username"], "restore_backup")
    finally:
        if os.path.exists(tmp.name):
            os.remove(tmp.name)
    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    ensure_db()
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "8080")))
