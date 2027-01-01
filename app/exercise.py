#!/usr/bin/env python3
"""
Reusable exercise manifest, isolated synthetic fixture generator, scoring rubric,
and instructor-only after-action summary helpers for GHOST VECTOR.

Protections:
- Never exposes flag hashes, .hashes.json, PRIZE_KEY_HASH, or FLAG_FINAL.
- Retains the judge-led HANDSHAKE.SYS final verification step intact.
- Excludes admin practice/test solves (is_test = 1) from after-action metrics.
- Prototype educational tooling only; not a hardened production service.
"""

import hashlib
import os
import random
import re
from collections import defaultdict

import db
import generator

EXERCISE_SCHEMA_VERSION = "1.0"

PROTOTYPE_NOTICE = (
    "Educational training prototype by Stuff Studios; not a hardened production "
    "service. Run offline or on an isolated event network with synthetic fixtures."
)

PUBLIC_ARTIFACT_PHASES = {
    "ghost_telemetry.csv": "phase1",
    "vector_telemetry.csv": "phase2",
    "starmap.png": "phase2",
}

SCORING_RUBRIC = [
    {
        "dimension": "Telemetry & Signal Evidence Handling",
        "description": "Integrity checks performed against artifact SHA-256 digests and accurate phase evidence extraction.",
        "levels": {
            "exemplary": "Verifies public artifact hashes and completes Phase 1 and Phase 2 challenges accurately.",
            "proficient": "Completes Phase 1 and progresses into Phase 2 using reproducible methods.",
            "developing": "Partial solves or unverified assumptions across telemetry files.",
        },
    },
    {
        "dimension": "Verification Discipline vs. Guessing",
        "description": "Ratio of correct submissions to total attempts without rapid-guess or locked-challenge flags.",
        "levels": {
            "exemplary": "Precision >= 0.75 with zero suspicious/locked-challenge attempts.",
            "proficient": "Precision >= 0.50 with at most minor retries.",
            "developing": "Precision < 0.50 or flagged rapid/locked attempts.",
        },
    },
    {
        "dimension": "Hint Stewardship",
        "description": "Measured reliance on paid hints before documenting independent analysis.",
        "levels": {
            "exemplary": "Total hint cost <= 50 pts.",
            "proficient": "Total hint cost <= 150 pts.",
            "developing": "Total hint cost > 150 pts.",
        },
    },
    {
        "dimension": "Squadron Teamwork & Judge Briefing Readiness",
        "description": "Distinct contributing members per squadron and readiness for the judge-led HANDSHAKE.SYS step.",
        "levels": {
            "exemplary": "Multiple contributors share solves across phases and prerequisites for HANDSHAKE.SYS are met.",
            "proficient": "Progresses into Phase 2 with documented collaboration.",
            "developing": "Single-phase progress or unstarted briefing prerequisites.",
        },
    },
]


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def collect_public_artifacts(data_dir):
    """Return SHA-256 and byte sizes for allow-listed downloadable artifacts only."""
    items = []
    for name in sorted(PUBLIC_ARTIFACT_PHASES):
        path = os.path.join(data_dir, name)
        if os.path.isfile(path):
            items.append({
                "name": name,
                "phase": PUBLIC_ARTIFACT_PHASES[name],
                "size_bytes": os.path.getsize(path),
                "sha256": _sha256_file(path),
            })
    return items


def generate_isolated_fixtures(target_dir, seed=1420):
    """Build an isolated synthetic practice fixture set without touching live config."""
    os.makedirs(target_dir, exist_ok=True)
    # Deterministic synthetic fixture PRNG for repeatable lab resets; not cryptographic.
    rng = random.Random(int(seed))  # nosec B311
    prev_out = generator.OUTPUT_DIR
    prev_vals = (
        generator.G1, generator.G2, generator.G3,
        generator.V1, generator.V2, generator.V3, generator.V4,
    )
    try:
        generator.OUTPUT_DIR = str(target_dir)
        generator.G1 = "SYNTH{LAB_G1_BATTERY_ZERO}"
        generator.G2 = "SYNTH{LAB_G2_GAP_DELTA}"
        generator.G3 = "SYNTH{LAB_G3_TEMP_LSB}"
        generator.V1 = "SYNTH_SYNC_ONE"
        generator.V2 = "SYNTH_VEC_TWO"
        generator.V3 = "SYNTH_MAP_THREE"
        generator.V4 = "SYNTH_PRIME_FOUR"
        generator.generate_ghost(rng)
        generator.generate_vector(rng)
        generator.generate_starmap(rng)
    finally:
        generator.OUTPUT_DIR = prev_out
        (
            generator.G1, generator.G2, generator.G3,
            generator.V1, generator.V2, generator.V3, generator.V4,
        ) = prev_vals
    return {
        "schema_version": EXERCISE_SCHEMA_VERSION,
        "synthetic_only": True,
        "seed": int(seed),
        "output_dir": str(target_dir),
        "artifacts": collect_public_artifacts(target_dir),
    }


def _phase_for_slug(slug):
    s = (slug or "").lower()
    if s.startswith("g"):
        return "phase1"
    if s.startswith("v"):
        return "phase2"
    if "final" in s or "handshake" in s:
        return "final_judge_step"
    return "custom"


def build_exercise_manifest(data_dir, state, challenges, hint_counts=None):
    """Build a reusable, spoiler-free exercise manifest dictionary."""
    hint_counts = hint_counts or {}
    challenge_items = []
    for c in challenges:
        challenge_items.append({
            "slug": c["slug"],
            "name": c["name"],
            "category": c["category"],
            "phase": _phase_for_slug(c["slug"]),
            "points": int(c["points"]),
            "sort_order": int(c["sort_order"]),
            "requires_slug": c["requires_slug"] or "",
            "enabled": bool(c["enabled"]),
            "hint_count": int(hint_counts.get(c["id"], 0)),
        })

    return {
        "schema_version": EXERCISE_SCHEMA_VERSION,
        "generated_at": db.now_iso(),
        "prototype_notice": PROTOTYPE_NOTICE,
        "session": {
            "session_label": state.get("session_label", "SESSION-01"),
            "status": state.get("status", "running"),
            "mode": state.get("mode", "individual"),
            "registration_open": state.get("registration_open", "1") != "0",
            "end_time": state.get("end_time", ""),
            "reset_count": int(state.get("reset_count", "0") or 0),
            "last_reset_at": state.get("last_reset_at", ""),
        },
        "judge_final_step": {
            "retained": True,
            "component": "HANDSHAKE.SYS",
            "verification": "Instructor/judge verifies team walkthrough before issuing master coordinate.",
        },
        "artifacts": collect_public_artifacts(data_dir),
        "challenges": challenge_items,
        "scoring_rubric": SCORING_RUBRIC,
    }


def _rate_evidence_handling(precision, suspicious_count, solved_count):
    if solved_count == 0:
        return "developing"
    if precision >= 0.75 and suspicious_count == 0:
        return "exemplary"
    if precision >= 0.50:
        return "proficient"
    return "developing"


def build_after_action_summary(conn, state):
    """Build instructor-only after-action summary measuring evidence handling and teamwork."""
    chals = conn.execute(
        "SELECT id, slug, name, category, points FROM challenges WHERE enabled = 1"
    ).fetchall()
    chal_by_id = {c["id"]: dict(c) for c in chals}
    phase1_ids = {c["id"] for c in chals if _phase_for_slug(c["slug"]) == "phase1"}
    phase2_ids = {c["id"] for c in chals if _phase_for_slug(c["slug"]) == "phase2"}

    users = conn.execute(
        """SELECT u.id, u.username, u.team_id, t.name AS team_name, u.score_adjustment
           FROM users u LEFT JOIN teams t ON u.team_id = t.id
           WHERE u.role != 'admin' ORDER BY u.id ASC"""
    ).fetchall()
    teams = conn.execute("SELECT id, name FROM teams ORDER BY id ASC").fetchall()

    # Non-test solves only: admin practice mode solves (is_test = 1) never pollute AAR metrics.
    solves = conn.execute(
        "SELECT user_id, team_id, challenge_id, points_awarded, solved_at FROM solves WHERE is_test = 0"
    ).fetchall()
    hints = conn.execute(
        "SELECT user_id, team_id, hint_id, cost_paid FROM hint_unlocks"
    ).fetchall()
    admin_ids = {
        r["id"] for r in conn.execute("SELECT id FROM users WHERE role = 'admin'").fetchall()
    }
    subs = conn.execute(
        "SELECT user_id, challenge_id, is_correct, is_suspicious FROM submissions"
    ).fetchall()

    subs_by_user = defaultdict(list)
    for s in subs:
        if s["user_id"] in admin_ids:
            continue
        subs_by_user[s["user_id"]].append(s)

    hints_by_user = defaultdict(int)
    hints_by_team = defaultdict(int)
    for h in hints:
        if h["user_id"] in admin_ids:
            continue
        hints_by_user[h["user_id"]] += int(h["cost_paid"] or 0)
        if h["team_id"] is not None:
            hints_by_team[h["team_id"]] += int(h["cost_paid"] or 0)

    solves_by_user = defaultdict(list)
    solves_by_team = defaultdict(list)
    for s in solves:
        solves_by_user[s["user_id"]].append(s)
        if s["team_id"] is not None:
            solves_by_team[s["team_id"]].append(s)

    participants_out = []
    for u in users:
        u_solves = solves_by_user[u["id"]]
        solved_cids = {s["challenge_id"] for s in u_solves}
        u_subs = subs_by_user[u["id"]]
        total_subs = len(u_subs)
        correct_subs = sum(1 for s in u_subs if s["is_correct"])
        suspicious_subs = sum(1 for s in u_subs if s["is_suspicious"])
        precision = round(correct_subs / total_subs, 3) if total_subs else 0.0
        earned = sum(int(s["points_awarded"]) for s in u_solves)
        spent = hints_by_user[u["id"]]
        p1_done = bool(phase1_ids) and phase1_ids.issubset(solved_cids)
        p2_done = bool(phase2_ids) and phase2_ids.issubset(solved_cids)
        participants_out.append({
            "username": u["username"],
            "team": u["team_name"] or "",
            "solved_count": len(solved_cids),
            "points_earned": earned,
            "hint_cost_spent": spent,
            "net_score": earned - spent + int(u["score_adjustment"] or 0),
            "phase1_complete": p1_done,
            "phase2_unlocked": bool(phase1_ids & solved_cids),
            "judge_briefing_ready": p1_done and p2_done,
            "total_submissions": total_subs,
            "correct_submissions": correct_subs,
            "suspicious_submissions": suspicious_subs,
            "precision_ratio": precision,
            "evidence_rating": _rate_evidence_handling(precision, suspicious_subs, len(solved_cids)),
        })

    adjustment_by_user = {u["id"]: int(u["score_adjustment"] or 0) for u in users}
    team_members = defaultdict(list)
    for u in users:
        if u["team_id"] is not None:
            team_members[u["team_id"]].append(u["id"])

    squadrons_out = []
    for t in teams:
        t_solves = solves_by_team[t["id"]]
        seen_cids = {}
        contributors = set()
        p1_contribs = set()
        p2_contribs = set()
        for s in t_solves:
            cid = s["challenge_id"]
            if cid not in seen_cids:
                seen_cids[cid] = int(s["points_awarded"])
            contributors.add(s["user_id"])
            if cid in phase1_ids:
                p1_contribs.add(s["user_id"])
            if cid in phase2_ids:
                p2_contribs.add(s["user_id"])
        member_ids = team_members[t["id"]]
        t_subs = [s for mid in member_ids for s in subs_by_user[mid]]
        total_subs = len(t_subs)
        correct_subs = sum(1 for s in t_subs if s["is_correct"])
        suspicious_subs = sum(1 for s in t_subs if s["is_suspicious"])
        precision = round(correct_subs / total_subs, 3) if total_subs else 0.0
        earned = sum(seen_cids.values())
        spent = hints_by_team[t["id"]]
        p1_done = bool(phase1_ids) and phase1_ids.issubset(seen_cids.keys())
        p2_done = bool(phase2_ids) and phase2_ids.issubset(seen_cids.keys())
        squadrons_out.append({
            "team": t["name"],
            "member_count": len(member_ids),
            "active_contributors": len(contributors),
            "phase1_contributors": len(p1_contribs),
            "phase2_contributors": len(p2_contribs),
            "solved_count": len(seen_cids),
            "points_earned": earned,
            "hint_cost_spent": spent,
            "net_score": earned - spent + sum(adjustment_by_user[mid] for mid in member_ids),
            "phase1_complete": p1_done,
            "phase2_unlocked": bool(phase1_ids & set(seen_cids.keys())),
            "judge_briefing_ready": p1_done and p2_done,
            "total_submissions": total_subs,
            "correct_submissions": correct_subs,
            "suspicious_submissions": suspicious_subs,
            "precision_ratio": precision,
            "evidence_rating": _rate_evidence_handling(precision, suspicious_subs, len(seen_cids)),
        })

    return {
        "schema_version": EXERCISE_SCHEMA_VERSION,
        "generated_at": db.now_iso(),
        "prototype_notice": PROTOTYPE_NOTICE,
        "session_label": state.get("session_label", "SESSION-01"),
        "status": state.get("status", "running"),
        "mode": state.get("mode", "individual"),
        "registration_open": state.get("registration_open", "1") != "0",
        "reset_count": int(state.get("reset_count", "0") or 0),
        "judge_final_step_retained": True,
        "total_enabled_challenges": len(chal_by_id),
        "scoring_rubric": SCORING_RUBRIC,
        "participants": participants_out,
        "squadrons": squadrons_out,
        "debrief_checklist": [
            "Confirm downloadable artifact SHA-256 digests matched the exercise manifest.",
            "Review any flagged rapid-guess or locked-challenge attempts with the team.",
            "Verify HANDSHAKE.SYS final step walkthrough was completed in front of a judge.",
            "Confirm reset checklist completed before starting the next cohort.",
        ],
    }


def _cell(text):
    """Keep a name that a contestant chose inside its table cell, as plain text."""
    flat = " ".join(str(text).split())
    return re.sub(r"([\\`*_{}\[\]<>|!#])", r"\\\1", flat)


def format_after_action_markdown(summary):
    """Render an instructor-only Markdown after-action report (ASCII punctuation only)."""
    lines = [
        f"# GHOST VECTOR After-Action Summary ({summary['session_label']})",
        "",
        f"> **Boundary:** {summary['prototype_notice']}",
        "",
        f"- Generated (UTC): `{summary['generated_at']}`",
        f"- Status: `{summary['status']}` | Mode: `{summary['mode']}` | Registration open: `{summary['registration_open']}`",
        f"- Reset count: `{summary['reset_count']}` | Judge final step retained: `{summary['judge_final_step_retained']}`",
        "",
        "## Squadron Teamwork and Evidence Handling",
        "",
    ]
    if not summary["squadrons"]:
        lines.append("No squadrons recorded for this session.")
        lines.append("")
    else:
        lines.extend([
            "| Squadron | Members | Contributors | Solved | Net Score | Hints | Precision | Suspicious | Rating | Judge Ready |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ])
        for sq in summary["squadrons"]:
            lines.append(
                f"| {_cell(sq['team'])} | {sq['member_count']} | {sq['active_contributors']} | "
                f"{sq['solved_count']} | {sq['net_score']} | {sq['hint_cost_spent']} | "
                f"{sq['precision_ratio']:.2f} | {sq['suspicious_submissions']} | "
                f"`{sq['evidence_rating']}` | `{sq['judge_briefing_ready']}` |"
            )
        lines.append("")

    lines.extend(["## Participant Evidence Handling", ""])
    if not summary["participants"]:
        lines.append("No non-admin participants recorded for this session.")
        lines.append("")
    else:
        lines.extend([
            "| Callsign | Squadron | Solved | Net Score | Hints | Precision | Suspicious | Rating | Judge Ready |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ])
        for p in summary["participants"]:
            lines.append(
                f"| {_cell(p['username'])} | {_cell(p['team']) or '-'} | {p['solved_count']} | "
                f"{p['net_score']} | {p['hint_cost_spent']} | {p['precision_ratio']:.2f} | "
                f"{p['suspicious_submissions']} | `{p['evidence_rating']}` | `{p['judge_briefing_ready']}` |"
            )
        lines.append("")

    lines.extend(["## Instructor Debrief Checklist", ""])
    for item in summary["debrief_checklist"]:
        lines.append(f"- [ ] {item}")
    lines.append("")
    lines.append("No flag hashes, answer keys, or credentials are included in this summary.")
    lines.append("")
    return "\n".join(lines)
