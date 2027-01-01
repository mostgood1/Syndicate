"""Scouting notes: default off, reachability (off != on), only applying 'matters/small effect' angles, live script note thresholds."""
from __future__ import annotations

from syndicate.features.scenario import scouting as S

ANG = {"groups": [{"lines": [
    {"angle": "qb_change", "label": "New starting quarterback", "on": True, "tag": "matters", "shift_points": -0.8, "unit": "points", "record": "100 past games: 40 over, 58 under the closing total", "seasons_helped": "7 of 10 seasons"},
    {"angle": "wind", "on": False, "tag": "matters", "shift_points": 0.0},
    {"angle": "division", "on": True, "tag": "no effect beyond the line", "shift_points": 0.2},
    {"angle": "night", "on": True, "tag": "small effect", "shift_points": -0.3}]}]}
TN = {"raw": {"teams": {"KC": {"pass_attempts": 30, "rush_attempts": 8, "sacks_taken": 2},
                        "LV": {"pass_attempts": 15, "rush_attempts": 20, "sacks_taken": 1},
                        "XX": {"pass_attempts": 5, "rush_attempts": 2, "sacks_taken": 0}}}}


def test_default_off_returns_none(monkeypatch):
    monkeypatch.delenv("SYNDICATE_SCOUTING_NOTES", raising=False)
    assert S.build({"angles": ANG, "tonight": TN}) is None


def test_on_differs_from_off_and_filters(monkeypatch):
    monkeypatch.setenv("SYNDICATE_SCOUTING_NOTES", "on")
    b = S.build({"angles": ANG, "tonight": TN, "home": "a", "away": "b"})
    ids = [n["id"] for n in b["notes"]]
    assert ids == ["qb_change", "night", "nfl_script_KC"]   # wind not applying, division untagged; LV mixed, XX too few plays
    assert all(n["record"] == "not graded yet" and n["grade_a"] is None and n["grade_b"] is None for n in b["notes"])
    assert b["notes"][0]["claim"]["shift"] == -0.8 and b["notes"][0]["headline"] == "New starting quarterback"
    assert b["notes"][-1]["headline"] == "KC script so far: pass-heavy"


def test_no_data_gives_empty_notes(monkeypatch):
    monkeypatch.setenv("SYNDICATE_SCOUTING_NOTES", "on")
    assert S.build({})["notes"] == []


def test_switch_file_beats_env_and_needs_no_restart(monkeypatch, tmp_path):
    import json as _j
    from syndicate.features.shared import refresh_state_store as R
    monkeypatch.setattr(R, "data_root", lambda: str(tmp_path))
    monkeypatch.delenv("SYNDICATE_SCOUTING_NOTES", raising=False)
    assert S.enabled() is False
    f = tmp_path / S.SWITCH_FILE
    f.parent.mkdir(parents=True)
    f.write_text(_j.dumps({"on": True}))
    assert S.enabled() is True
    import os, time
    f.write_text(_j.dumps({"on": False}))
    os.utime(f, (time.time() + 5, time.time() + 5))
    monkeypatch.setenv("SYNDICATE_SCOUTING_NOTES", "on")
    assert S.enabled() is False      # file says off even though env says on
