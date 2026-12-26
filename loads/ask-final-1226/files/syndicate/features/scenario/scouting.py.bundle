"""What's different tonight: scouting notes built by code from facts the page already holds.

A note is a dated, specific claim with a number (e.g. "a new starting quarterback moves the total about -0.8 points"). It carries a
record that stays "not graded yet" until two grades are written by a grader, in this order (see .syndicate spec in the project files,
"scouting lens v1"): A) did the claim come true, against BOTH the season average and the last-10 average; B) was it already in the
price. No note recommends a bet. Display-only, default off: SYNDICATE_SCOUTING_NOTES=on.

v1 inputs, both already on every game view: the fitted pregame angle lines (angles.for_game) and the live "tonight so far" numbers.
Every applying line tagged "matters" or "small effect" by the shared factor_lines contract becomes a note, with the line's own label and numbers (the full list stays under Angles). The only live note is "script so far", which describes the game and predicts nothing; no more live notes until each is graded.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

NOT_GRADED = "not graded yet"
NOTE_TAGS = ("matters", "small effect")   # the shared factor_lines tags that earn a place in the block
LIVE_PASS_SHARE_HIGH = 0.65   # fixed here, before any grading: describes the script, makes no prediction
LIVE_PASS_SHARE_LOW = 0.40
LIVE_MIN_PLAYS = 20
SWITCH_FILE = "scenario/scouting_notes.json"   # {"on": true} under the data root; read on every build, no restart needed
_SWITCH_CACHE: dict = {}


def _switch_file_on() -> bool | None:
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        path = Path(data_root()) / SWITCH_FILE
        mt = path.stat().st_mtime
    except Exception:  # noqa: BLE001
        return None
    if _SWITCH_CACHE.get("p") != (str(path), mt):
        try:
            _SWITCH_CACHE["v"] = bool(json.loads(path.read_text()).get("on"))
        except (OSError, ValueError, AttributeError):
            _SWITCH_CACHE["v"] = None
        _SWITCH_CACHE["p"] = (str(path), mt)
    return _SWITCH_CACHE.get("v")


def enabled() -> bool:
    """Data-root file wins when present (change it without a restart); otherwise SYNDICATE_SCOUTING_NOTES=on. Default off."""
    f = _switch_file_on()
    if f is not None:
        return f
    return str(os.environ.get("SYNDICATE_SCOUTING_NOTES", "off")).strip().lower() in {"on", "1", "true", "yes"}


def _note(nid: str, kind: str, when: str, headline: str, claim: dict | None, why: str) -> dict[str, Any]:
    return {"id": nid, "type": kind, "when": when, "headline": headline, "claim": claim, "why": why,
            "record": NOT_GRADED, "grade_a": None, "grade_b": None}


def pregame_notes(angles: dict | None) -> list[dict]:
    """Every applying line the shared factor_lines contract tags matters / small effect, same dicts and numbers as the Angles section."""
    notes = []
    for grp in (angles or {}).get("groups", []):
        for ln in grp.get("lines", []):
            if not ln.get("on") or ln.get("tag") not in NOTE_TAGS:
                continue
            shift = ln.get("shift_points")
            claim = {"stat": "game total", "shift": shift, "unit": ln.get("unit") or "points"} if shift is not None else None
            why = " ".join(x for x in (ln.get("record"), f"Helped in {ln['seasons_helped']}." if ln.get("seasons_helped") else None) if x)
            notes.append(_note(str(ln.get("angle")), str(ln.get("angle")), "pregame", str(ln.get("label") or ln.get("angle")), claim,
                               why or "Past games with the same setting."))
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
            notes.append(_note(f"nfl_script_{ab}", "nfl_script", "live", f"{ab} script so far: {side}",
                               {"stat": f"{ab} pass share so far", "value": round(share, 3), "unit": "share of plays"},
                               f"{plays:.0f} plays so far, {share * 100:.0f}% passes (including sacks)."))
    return notes


NBA_FILE = "scenario/scouting_nba.json"      # written by scripts/build_scenario_scouting_nba.py (today's games only, well under 1 MB)
_NBA_CACHE: dict = {}


def nba_notes(view: dict) -> list[dict]:
    """The prepared notes for this NBA game, or [] when there is no file for today (a stale file is never shown)."""
    try:
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from syndicate.features.shared.refresh_state_store import data_root
        path = Path(data_root()) / NBA_FILE
        mt = path.stat().st_mtime
        if _NBA_CACHE.get("p") != (str(path), mt):
            _NBA_CACHE["d"] = json.loads(path.read_text(encoding="utf-8")); _NBA_CACHE["p"] = (str(path), mt)
        data = _NBA_CACHE["d"]
        if data.get("date") != datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d"):
            return []
        return list((data.get("games") or {}).get(str(view.get("event_id")), {}).get("notes") or [])[:5]
    except Exception:  # noqa: BLE001
        return []


def build(view: dict) -> dict | None:
    """The 'What's different tonight' block for one game view, or None when the switch is off."""
    if not enabled():
        return None
    if view.get("sport") == "nba":
        notes = nba_notes(view)
    else:
        notes = pregame_notes(view.get("angles")) + live_notes(view.get("tonight"), view.get("home", ""), view.get("away", ""))
    return {"title": "What's different tonight", "notes": notes,
            "footer": "Each note is a claim with a number. None has a track record yet; a note earns one only after it is graded on games it did not see."}
