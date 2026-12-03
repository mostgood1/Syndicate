"""Past-date serve re-reads `plays` only where the stamp can still change (todo #871, 2026-12-03).

Measured: `attach_plays` was the cold cost of an artifact-backed past-date GET (2-5.5 s CPU; 22.3 MB of JSON for
11-23), growing with the date's age. A settled stamp already reads what a re-read gives."""

from __future__ import annotations

import copy

from syndicate.blueprints.intelligence import _past_date_chips_needing_plays
from syndicate.features.shared import game_chip_plays as gp

SETTLED = {"sport": "nba", "state": "final", "start_time_utc": "2026-11-24T01:00:00Z",
           "away": {"key": "gsw", "score": "104", "name": "Golden State Warriors"},
           "home": {"key": "hou", "score": "111", "name": "Houston Rockets"},
           "plays": {"total": 3, "lines": 2, "props": 1, "other": 0,
                     "line_results": {"win": 1, "loss": 1, "push": 0, "pending": 0},
                     "prop_results": {"win": 1, "loss": 0, "push": 0, "pending": 0}}}


def _with(**plays):
    chip = copy.deepcopy(SETTLED)
    chip["plays"].update(plays)
    return chip


def test_settled_chips_are_not_reread():
    assert _past_date_chips_needing_plays([copy.deepcopy(SETTLED)]) == []


def test_what_can_still_change_is_reread():
    pending = _with(prop_results={"win": 0, "loss": 0, "push": 0, "pending": 1})
    no_stamp = copy.deepcopy(SETTLED); no_stamp.pop("plays")
    no_lines = copy.deepcopy(SETTLED); no_lines["plays"].pop("line_results")
    live = copy.deepcopy(SETTLED); live["state"] = "live"
    chips = [pending, no_stamp, no_lines, live]
    assert _past_date_chips_needing_plays(chips) == chips


def test_a_game_without_props_needs_no_prop_results():
    chip = _with(props=0)
    chip["plays"].pop("prop_results")
    assert _past_date_chips_needing_plays([chip]) == []


def test_kill_switch_rereads_everything(monkeypatch):
    monkeypatch.setenv("SYNDICATE_GAME_CHIP_PAST_DATE_PLAYS_ALL", "1")
    chips = [copy.deepcopy(SETTLED)]
    assert _past_date_chips_needing_plays(chips) == chips


def test_parity_a_settled_stamp_is_what_a_reread_gives(tmp_path, monkeypatch):
    """The skip is only sound if the re-read would reproduce the stamp: build the record, re-read, compare."""
    monkeypatch.setattr(gp, "_reports_root", lambda: tmp_path)
    (tmp_path / "intelligence" / "layer2_game_plays").mkdir(parents=True)
    (tmp_path / "intelligence" / "layer2_pick_results").mkdir(parents=True)
    import json
    plays = {"g1": {"kind": "game", "market": "totals", "segment": "full", "side": "over", "line": 210.5},
             "g2": {"kind": "game", "market": "h2h", "segment": "full", "side": "away", "line": None},
             "p1": {"kind": "prop", "market": "player_points", "segment": "full", "side": "over", "line": 20.5}}
    (tmp_path / "intelligence" / "layer2_game_plays" / "2026-11-23.json").write_text(
        json.dumps({"games": {"nba|gsw|hou": plays}}))
    (tmp_path / "intelligence" / "layer2_pick_results" / "2026-11-23.json").write_text(json.dumps({"p1": "win"}))
    chip = copy.deepcopy(SETTLED)
    chip.pop("plays")
    gp.attach_plays([chip], "2026-11-23")
    assert chip["plays"] == SETTLED["plays"]
    assert _past_date_chips_needing_plays([chip]) == []
