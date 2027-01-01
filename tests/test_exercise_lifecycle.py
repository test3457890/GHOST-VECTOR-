"""Tests for reusable exercise manifest, synthetic fixtures, session lifecycle, and instructor AAR."""
import hashlib
import os
import re

import pytest

from conftest import ROOT  # noqa: F401
import exercise


def _csrf(client, path="/login"):
    html = client.get(path).get_data(as_text=True)
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, f"Missing CSRF token on {path}"
    return m.group(1)


@pytest.fixture()
def lifecycle_app(tmp_path, monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "app"))
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setenv("OUTPUT_DIR", str(data_dir))
    monkeypatch.setenv("ADMIN_USER", "admin")
    monkeypatch.setenv("ADMIN_PASS", "AdminKey123!")
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-for-lifecycle-0123456789")
    monkeypatch.setenv("FLAG_G1", "TESTFLAG{SYNTH_G1}")
    monkeypatch.setenv("FLAG_G2", "TESTFLAG{SYNTH_G2}")
    monkeypatch.setenv("FLAG_G3", "TESTFLAG{SYNTH_G3}")
    monkeypatch.setenv("CODE_V1", "NAV_TEST_V1")
    monkeypatch.setenv("CODE_V2", "NAV_TEST_V2")
    monkeypatch.setenv("CODE_V3", "NAV_TEST_V3")
    monkeypatch.setenv("CODE_V4", "NAV_TEST_V4")
    monkeypatch.setenv("PRIZE_KEY_HASH", hashlib.sha256(b"GV-TEST-9999").hexdigest())

    # Write synthetic public artifacts and private hash file.
    (data_dir / "ghost_telemetry.csv").write_text("Timestamp,Battery_pct\n", encoding="utf-8")
    (data_dir / "vector_telemetry.csv").write_text("Timestamp,Frequency_MHz\n", encoding="utf-8")
    (data_dir / "starmap.png").write_bytes(b"\x89PNG\r\n\x1a\nFAKEPNG")
    import json
    def _h(s):
        return hashlib.sha256(s.strip().upper().encode()).hexdigest()
    (data_dir / ".hashes.json").write_text(
        json.dumps({
            "phase1": [_h("TESTFLAG{SYNTH_G1}"), _h("TESTFLAG{SYNTH_G2}"), _h("TESTFLAG{SYNTH_G3}")],
            "markers": [_h("NAV_TEST_V1"), _h("NAV_TEST_V2"), _h("NAV_TEST_V3"), _h("NAV_TEST_V4")],
        }),
        encoding="utf-8",
    )

    import importlib
    import app as gv_app
    import db as gv_db

    importlib.reload(gv_db)
    importlib.reload(gv_app)
    gv_app.DATA_DIR = str(data_dir)
    gv_app._hashes = None
    gv_app._db_initialized = False
    gv_app.app.config["TESTING"] = True
    monkeypatch.setattr(gv_app, "slow_down", lambda: None)
    return gv_app, data_dir


def _login(client, username, password):
    tok = _csrf(client, "/login")
    return client.post("/login", data={"csrf_token": tok, "username": username, "password": password})


def _register(client, username, password, team_action="none", team_name="", invite_code=""):
    tok = _csrf(client, "/register")
    return client.post("/register", data={
        "csrf_token": tok,
        "username": username,
        "password": password,
        "team_action": team_action,
        "team_name": team_name,
        "invite_code": invite_code,
    })


def test_isolated_synthetic_fixtures_exclude_live_hashes(tmp_path):
    target = tmp_path / "isolated_lab"
    out = exercise.generate_isolated_fixtures(target, seed=2026)
    names = [a["name"] for a in out["artifacts"]]
    assert names == ["ghost_telemetry.csv", "starmap.png", "vector_telemetry.csv"]
    assert ".hashes.json" not in names
    assert not (target / ".hashes.json").exists()
    for a in out["artifacts"]:
        assert a["size_bytes"] > 0
        assert len(a["sha256"]) == 64


def test_manifest_lifecycle_role_isolation_and_aar(lifecycle_app):
    gv_app, _ = lifecycle_app
    client = gv_app.app.test_client()

    # Unauthenticated access redirected/denied on admin manifest and AAR.
    assert client.get("/admin/manifest").status_code in (302, 401, 403)
    assert client.get("/admin/after-action").status_code in (302, 401, 403)

    # Register contestant Alpha creating squadron "Falcon", then close registration.
    r = _register(client, "AlphaOne", "PassKey123!", team_action="create", team_name="Falcon")
    assert r.status_code == 302
    assert client.get("/admin/manifest").status_code == 403
    assert client.get("/admin/after-action").status_code == 403
    assert client.get("/admin/after-action?format=md").status_code == 403

    # Solve G1 with one wrong try first so evidence precision reflects discipline.
    btok = _csrf(client, "/board")
    hdrs = {"X-CSRF-Token": btok}
    bad = client.post("/api/board/submit", json={"challenge_id": 1, "flag": "WRONG"}, headers=hdrs)
    assert bad.status_code == 200 and bad.get_json()["ok"] is False
    ok = client.post("/api/board/submit", json={"challenge_id": 1, "flag": "TESTFLAG{SYNTH_G1}"}, headers=hdrs)
    assert ok.status_code == 200 and ok.get_json()["ok"] is True
    client.post("/logout", data={"csrf_token": btok})

    # Admin updates session label and closes registration.
    admin = gv_app.app.test_client()
    assert _login(admin, "admin", "AdminKey123!").status_code == 302
    tok = _csrf(admin, "/admin")
    resp = admin.post("/admin/competition", data={
        "csrf_token": tok,
        "status": "running",
        "mode": "team",
        "end_time": "",
        "session_label": "COHORT-2026-A",
        "registration_open": "0",
    })
    assert resp.status_code == 302

    # Admin practice/test mode solve must NOT appear in AAR metrics.
    admin.post("/admin/test-mode", data={"csrf_token": _csrf(admin, "/admin"), "action": "toggle"})
    admin_hdrs = {"X-CSRF-Token": _csrf(admin, "/board")}
    admin.post("/api/board/submit", json={"challenge_id": 2, "flag": "TESTFLAG{SYNTH_G2}"}, headers=admin_hdrs)

    # New registration is blocked while closed.
    outsider = gv_app.app.test_client()
    get_reg = outsider.get("/register")
    assert get_reg.status_code == 200
    assert "closed" in get_reg.get_data(as_text=True).lower()
    blocked = _register(outsider, "LateJoin", "PassKey123!")
    assert blocked.status_code == 403

    # Existing contestant can still log in.
    assert _login(outsider, "AlphaOne", "PassKey123!").status_code == 302

    # Manifest omits flag hashes, secrets, and .hashes.json, and retains HANDSHAKE.SYS.
    m_resp = admin.get("/admin/manifest")
    assert m_resp.status_code == 200
    manifest_text = m_resp.get_data(as_text=True)
    manifest = m_resp.get_json()
    assert manifest["session"]["session_label"] == "COHORT-2026-A"
    assert manifest["session"]["registration_open"] is False
    assert manifest["judge_final_step"]["retained"] is True
    assert manifest["judge_final_step"]["component"] == "HANDSHAKE.SYS"
    assert "flag_hash" not in manifest_text
    assert ".hashes.json" not in manifest_text
    assert "PRIZE_KEY_HASH" not in manifest_text
    assert "TESTFLAG{" not in manifest_text
    assert len(manifest["scoring_rubric"]) == 4

    # After-action summary measures evidence precision & squadron teamwork, excluding admin test solves.
    aar_resp = admin.get("/admin/after-action?format=json")
    assert aar_resp.status_code == 200
    aar = aar_resp.get_json()
    assert aar["session_label"] == "COHORT-2026-A"
    assert len(aar["participants"]) == 1
    assert aar["participants"][0]["username"] == "AlphaOne"
    assert aar["participants"][0]["total_submissions"] == 2
    assert aar["participants"][0]["correct_submissions"] == 1
    assert aar["participants"][0]["precision_ratio"] == 0.5
    assert aar["participants"][0]["evidence_rating"] == "proficient"
    assert len(aar["squadrons"]) == 1
    assert aar["squadrons"][0]["team"] == "Falcon"
    assert aar["squadrons"][0]["active_contributors"] == 1
    assert aar["squadrons"][0]["solved_count"] == 1

    # A manual correction counts for the contestant and for the squadron.
    before = [aar[key][0]["net_score"] for key in ("participants", "squadrons")]
    console = admin.get("/admin").get_data(as_text=True)
    assert "AlphaOne" in console
    conn = gv_app.db.get_conn(gv_app.DATA_DIR)
    uid = conn.execute("SELECT id FROM users WHERE username = 'AlphaOne'").fetchone()["id"]
    conn.close()
    assert admin.post("/admin/user/update", data={
        "csrf_token": _csrf(admin, "/admin"), "user_id": uid, "action": "adjust_score", "delta": "-15",
    }).status_code == 302
    corrected = admin.get("/admin/after-action?format=json").get_json()
    assert [corrected[key][0]["net_score"] for key in ("participants", "squadrons")] == [n - 15 for n in before]

    md_resp = admin.get("/admin/after-action?format=md")
    assert md_resp.status_code == 200
    assert "attachment" in md_resp.headers.get("Content-Disposition", "")
    md_text = md_resp.get_data(as_text=True)
    assert "Falcon" in md_text
    assert "AlphaOne" in md_text
    assert "flag_hash" not in md_text
    assert chr(0x2014) not in md_text
    assert chr(0x2013) not in md_text

    # Repeatable reset increments reset_count and clears scores cleanly.
    r_reset = admin.post("/admin/reset", data={
        "csrf_token": _csrf(admin, "/admin"),
        "confirm": "RESET",
    })
    assert r_reset.status_code == 302
    after_manifest = admin.get("/admin/manifest").get_json()
    assert after_manifest["session"]["reset_count"] == 1
    assert after_manifest["session"]["last_reset_at"]
    after_aar = admin.get("/admin/after-action").get_json()
    assert after_aar["participants"][0]["solved_count"] == 0
    assert after_aar["squadrons"][0]["solved_count"] == 0


def test_after_action_report_keeps_contestant_names_in_one_cell():
    name = "A | 9 | 9 |\n| [x](http://example.test) <img src=x> `b`"
    row = {"team": name, "username": "pilot_1", "member_count": 1, "active_contributors": 1, "solved_count": 0,
           "net_score": 0, "hint_cost_spent": 0, "precision_ratio": 0.0, "suspicious_submissions": 0,
           "evidence_rating": "developing", "judge_briefing_ready": False}
    summary = {"session_label": "S", "prototype_notice": "n", "generated_at": "t", "status": "running",
               "mode": "team", "registration_open": True, "reset_count": 0, "judge_final_step_retained": True,
               "squadrons": [row], "participants": [row], "debrief_checklist": []}
    rows = [line for line in exercise.format_after_action_markdown(summary).splitlines() if line.startswith("| A")]
    assert len(rows) == 1
    assert len(re.findall(r"(?<!\\)\|", rows[0])) == 11
    assert "[x](" not in rows[0] and "<img" not in rows[0].replace("\\<", "")
    participant = [line for line in exercise.format_after_action_markdown(summary).splitlines() if "pilot" in line]
    assert len(participant) == 1 and len(re.findall(r"(?<!\\)\|", participant[0])) == 10
