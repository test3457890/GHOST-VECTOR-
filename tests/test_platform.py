"""Automated tests for the GHOST VECTOR standalone CTF platform, admin, and security."""
import io
import re
import sqlite3

from conftest import COORD, TEST_ENV, make_client


def _csrf(client, path="/register"):
    html = client.get(path).data.decode()
    m = re.search(r'data-csrf="([^"]+)"', html)
    assert m, f"Missing CSRF token on {path}"
    return m.group(1)


def _register(client, username="pilot1", password="Password123!", team_action="none", team_name="", invite_code=""):
    tok = _csrf(client, "/register")
    return client.post(
        "/register",
        data={
            "csrf_token": tok,
            "username": username,
            "password": password,
            "team_action": team_action,
            "team_name": team_name,
            "invite_code": invite_code,
        },
        follow_redirects=True,
    )


def _login_admin(client):
    tok = _csrf(client, "/login")
    return client.post(
        "/login",
        data={"csrf_token": tok, "username": "admin", "password": "AdminPassword123!"},
        follow_redirects=True,
    )


def test_registration_login_logout_and_validation(monkeypatch, data_dir):
    c = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    # Bad username / short password rejected
    tok = _csrf(c, "/register")
    assert c.post("/register", data={"csrf_token": tok, "username": "ab", "password": "Password123!"}).status_code == 400
    assert c.post("/register", data={"csrf_token": tok, "username": "pilot1", "password": "short"}).status_code == 400

    # Valid registration
    r = _register(c, "pilot1")
    assert r.status_code == 200 and b"MISSION CONTROL BOARD" in r.data

    # Duplicate registration rejected
    c2 = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    assert _register(c2, "pilot1").status_code == 409

    # Logout and bad login
    tok = _csrf(c, "/board")
    c.post("/logout", data={"csrf_token": tok})
    assert c.get("/board").status_code == 302
    tok = _csrf(c, "/login")
    assert c.post("/login", data={"csrf_token": tok, "username": "pilot1", "password": "wrong"}).status_code == 401
    assert c.post("/login", data={"csrf_token": tok, "username": "pilot1", "password": "Password123!"}, follow_redirects=True).status_code == 200


def test_full_contestant_workflow_hints_and_unlocking(monkeypatch, data_dir):
    c = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    _register(c, "cadet_a")
    tok = _csrf(c, "/board")
    hdrs = {"X-CSRF-Token": tok}

    # Phase 2 challenge 4 is locked before G1
    assert c.post("/api/board/submit", json={"challenge_id": 4, "flag": TEST_ENV["CODE_V1"]}, headers=hdrs).status_code == 403

    # Wrong flag rejected
    bad = c.post("/api/board/submit", json={"challenge_id": 1, "flag": "AstroSec{wrong}"}, headers=hdrs).get_json()
    assert bad["ok"] is False

    # Solve G1 -> unlocks Phase 2
    ok1 = c.post("/api/board/submit", json={"challenge_id": 1, "flag": TEST_ENV["FLAG_G1"].upper()}, headers=hdrs).get_json()
    assert ok1["ok"] is True and ok1["score"] == 100

    # Duplicate solve does not double-score
    dup = c.post("/api/board/submit", json={"challenge_id": 1, "flag": TEST_ENV["FLAG_G1"]}, headers=hdrs).get_json()
    assert dup["ok"] is True and dup.get("already_solved") is True

    # Hints on G2 (id=4 is free, id=5 costs 20)
    h_free = c.post("/api/board/hint", json={"hint_id": 4}, headers=hdrs).get_json()
    assert h_free["ok"] is True and h_free["score"] == 100
    h_paid = c.post("/api/board/hint", json={"hint_id": 5}, headers=hdrs).get_json()
    assert h_paid["ok"] is True and h_paid["score"] == 80

    # Solve G2, G3, V1..V4 (testing wrapped V2 and lowercase V3)
    for cid, flg in [
        (2, TEST_ENV["FLAG_G2"]),
        (3, TEST_ENV["FLAG_G3"]),
        (4, TEST_ENV["CODE_V1"]),
        (5, f"AstroSec{{{TEST_ENV['CODE_V2']}}}"),
        (6, TEST_ENV["CODE_V3"].lower()),
        (7, TEST_ENV["CODE_V4"]),
    ]:
        res = c.post("/api/board/submit", json={"challenge_id": cid, "flag": flg}, headers=hdrs).get_json()
        assert res["ok"] is True, (cid, res)

    # FINAL now unlocked
    fin = c.post("/api/board/submit", json={"challenge_id": 8, "flag": TEST_ENV["FLAG_FINAL"]}, headers=hdrs).get_json()
    assert fin["ok"] is True and fin["score"] == 2030  # 2050 - 20 hint cost

    board_html = c.get("/board").data.decode()
    assert "MISSION COMPLETE" in board_html
    lb_html = c.get("/leaderboard").data.decode()
    assert "cadet_a" in lb_html and "2030" in lb_html


def test_team_participation_and_no_double_score(monkeypatch, data_dir):
    c1 = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    r = _register(c1, "leader1", team_action="create", team_name="Apollo")
    assert r.status_code == 200
    prof = c1.get("/profile").data.decode()
    m = re.search(r"<code>([A-F0-9]{8})</code>", prof)
    assert m
    invite = m.group(1)

    c2 = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    _register(c2, "wingman1", team_action="join", invite_code=invite)

    tok1 = _csrf(c1, "/board")
    res1 = c1.post("/api/board/submit", json={"challenge_id": 1, "flag": TEST_ENV["FLAG_G1"]}, headers={"X-CSRF-Token": tok1}).get_json()
    assert res1["ok"] is True

    tok2 = _csrf(c2, "/board")
    res2 = c2.post("/api/board/submit", json={"challenge_id": 1, "flag": TEST_ENV["FLAG_G1"]}, headers={"X-CSRF-Token": tok2}).get_json()
    assert res2["ok"] is True and res2.get("already_solved") is True


def test_admin_separation_and_controls(monkeypatch, data_dir):
    # Contestant cannot access admin endpoints
    user_c = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    _register(user_c, "student1")
    for path in ["/admin", "/admin/export", "/admin/backup"]:
        assert user_c.get(path).status_code == 403

    # Admin login
    adm = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    assert _login_admin(adm).status_code == 200
    assert b"RESTRICTED OPERATIONS CONSOLE" in adm.get("/admin").data

    tok = _csrf(adm, "/admin")
    # Create custom challenge
    adm.post("/admin/challenge/save", data={
        "csrf_token": tok, "name": "Bonus Telemetry", "category": "Bonus",
        "points": "75", "flag": "AstroSec{bonus_75}", "description": "Find bonus", "enabled": "1",
    })
    assert b"Bonus Telemetry" in user_c.get("/board").data

    # Pause competition -> contestant blocked from submitting
    adm.post("/admin/competition", data={"csrf_token": tok, "status": "paused", "mode": "individual"})
    utok = _csrf(user_c, "/board")
    paused_res = user_c.post("/api/board/submit", json={"challenge_id": 1, "flag": TEST_ENV["FLAG_G1"]}, headers={"X-CSRF-Token": utok})
    assert paused_res.status_code == 403
    adm.post("/admin/competition", data={"csrf_token": tok, "status": "running", "mode": "individual"})

    # Admin test mode does not affect leaderboard
    adm.post("/admin/test-mode", data={"csrf_token": tok, "action": "toggle"})
    atok = _csrf(adm, "/board")
    assert adm.post("/api/board/submit", json={"challenge_id": 1, "flag": TEST_ENV["FLAG_G1"]}, headers={"X-CSRF-Token": atok}).get_json()["ok"] is True
    assert b"<td>admin</td>" not in adm.get("/leaderboard").data

    # Export JSON & CSV & Backup
    assert adm.get("/admin/export?format=json").status_code == 200
    assert adm.get("/admin/export?format=csv").status_code == 200
    bkp = adm.get("/admin/backup")
    assert bkp.status_code == 200 and bkp.data.startswith(b"SQLite format 3\x00")

    # Reset competition
    adm.post("/admin/reset", data={"csrf_token": tok, "confirm": "RESET", "wipe_users": "1"})
    assert b"student1" not in adm.get("/leaderboard").data


def test_security_csrf_sqli_xss(monkeypatch, data_dir):
    c = make_client(monkeypatch, data_dir, ADMIN_USER="admin", ADMIN_PASS="AdminPassword123!")
    # CSRF required on register/login
    assert c.post("/register", data={"username": "nocsrf", "password": "Password123!"}).status_code == 403

    # SQLi attempt in login
    tok = _csrf(c, "/login")
    assert c.post("/login", data={"csrf_token": tok, "username": "' OR 1=1 --", "password": "x"}).status_code == 401

    # XSS payload in team name is escaped in HTML
    _register(c, "xsstest", team_action="create", team_name="<script>alert(1)</script>")
    lb = c.get("/leaderboard").data.decode()
    assert "<script>alert(1)</script>" not in lb
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in lb
