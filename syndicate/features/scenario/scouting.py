"""What's different tonight: scouting notes built by code from facts the page already holds.

A note is a dated, specific claim with a number (e.g. "a new starting quarterback moves the total about -0.8 points"). It carries a
record that stays "not graded yet" until two grades are written by a grader, in this order (see .syndicate spec in the project files,
"scouting lens v1"): A) did the claim come true, against BOTH the season average and the last-10 average; B) was it already in the
price. No note recommends a bet. Display-only, default off: SYNDICATE_SCOUTING_NOTES=on.

v1 inputs, both already on every game view: the fitted pregame angle lines (angles.for_game) and the live "tonight so far" numbers.
Only angles the fit tagged "matters" or "small effect" and that apply tonight become notes; the rest are not repeated here.
"""
from __future__ import annotations

import os
from typing import Any

NOT_GRADED = "not graded yet"
NOTE_ANGLES = {  # angle key -> (note type id from the spec, headline)
    "qb_change": ("nfl_new_qb", "New starting quarterback"),
    "wind": ("nfl_wind", "Wind"),
    "division": ("nfl_division", "Division game"),
}
LIVE_PASS_SHARE_HIGH = 0.65   # fixed here, before any grading: describes the script, makes no prediction
LIVE_PASS_SHARE_LOW = 0.40
LIVE_MIN_PLAYS = 20


def enabled() -> bool:
    return str(os.environ.get("SYNDICATE_SCOUTING_NOTES", "off")).strip().lower() in {"on", "1", "true", "yes"}


def _note(nid: str, kind: str, when: str, headline: str, claim: dict | None, why: str) -> dict[str, Any]:
    return {"id": nid, "type": kind, "when": when, "headline": headline, "claim": claim, "why": why,
            "record": NOT_GRADED, "grade_a": None, "grade_b": None}


def pregame_notes(angles: dict | None) -> list[dict]:
    notes = []
    for grp in (angles or {}).get("groups", []):
        for ln in grp.get("lines", []):
            spec = NOTE_ANGLES.get(ln.get("angle"))
            if not spec or not ln.get("on") or ln.get("tag") not in ("matters", "small effect"):
                continue
            shift = ln.get("shift_points")
            claim = {"stat": "game total", "shift": shift, "unit": ln.get("unit") or "points"} if shift is not None else None
            why = " ".join(x for x in (ln.get("record"), f"Helped in {ln['seasons_helped']}." if ln.get("seasons_helped") else None) if x)
            notes.append(_note(spec[0], spec[0], "pregame", spec[1], claim, why or "Past games with the same setting."))
    return notes


def live_notes(tonight: dict | None, home: str, away: str) -> list[dict]:
    notes = []
    raw = (tonight or {}).get("raw") or {}
    for ab, t in (raw.get("teams") or {}).items():
        att, rush, sacks = t.get("pass_attempts"), t.get("rush_attempts"), t.get("sacks_taken") or 0
        if att is None or rush is None:
            continue
        plays = att + rush + sacks
        if plays < LIVE_MIN_PLAYS:
            continue
        share = (att + sacks) / plays
        if share >= LIVE_PASS_SHARE_HIGH or share <= LIVE_PASS_SHARE_LOW:
            side = "pass-heavy" if share >= LIVE_PASS_SHARE_HIGH else "run-heavy"
            notes.append(_note(f"nfl_script_{ab}", "nfl_script", "live", f"{ab} script is {side}",
                               {"stat": f"{ab} pass share so far", "value": round(share, 3), "unit": "share of plays"},
                               f"{plays:.0f} plays so far, {share * 100:.0f}% passes (including sacks)."))
    return notes


def build(view: dict) -> dict | None:
    """The 'What's different tonight' block for one game view, or None when the switch is off."""
    if not enabled():
        return None
    notes = pregame_notes(view.get("angles")) + live_notes(view.get("tonight"), view.get("home", ""), view.get("away", ""))
    return {"title": "What's different tonight", "notes": notes,
            "footer": "Each note is a claim with a number. None has a track record yet; a note earns one only after it is graded on games it did not see."}
