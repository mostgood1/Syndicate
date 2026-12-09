"""UEFA chip fallback: `SYNDICATE_SOCCER_UEFA_CHIP_PROJECTIONS` (default-off, display-only; lane uefa-display-sims)."""
from __future__ import annotations

import json

import pytest

from syndicate.features.shared import game_chip_intervals as gci

MATCH = {
    "event_id": "401915282", "kickoff": "2026-12-09T17:45Z",
    "home_team": "Slovan Bratislava", "away_team": "Shakhtar Donetsk",
    "expected_goals": {"home": 0.983, "away": 1.649, "total": 2.631},
    "win_probability": {"home": 0.2251, "draw": 0.2453, "away": 0.5297},
}


def _chip(**over):
    chip = {"sport": "soccer", "league": "ucl", "game_key": "401915282", "state": "pregame",
            "start_time_utc": "2026-12-09T17:45:00+00:00",
            "away": {"name": "Shakhtar Donetsk", "key": "shakhtar donetsk"},
            "home": {"name": "Slovan Bratislava", "key": "slovan bratislava"}}
    chip.update(over)
    return chip


@pytest.fixture
def source_root(tmp_path, monkeypatch):
    root = tmp_path / "soccer_source"
    path = root / "ucl" / "api" / "projections" / "uefa_projections_2026-12-09.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"generated_at": "2026-12-09T15:10:36Z", "matches": [MATCH]}), encoding="utf-8")
    from syndicate.features.soccer import sources
    monkeypatch.setattr(sources, "_source_roots", lambda: [root])
    monkeypatch.setattr(gci, "_soccer_pregame_matches", lambda league, day: None)  # no recommendations file
    gci_cache = getattr(gci, "_cache", None)
    if isinstance(gci_cache, dict):
        gci_cache.clear()
    monkeypatch.setenv("SYNDICATE_SOCCER_UEFA_PROJECTIONS", "on")
    return root


def _block(monkeypatch, chip_value, projections="on"):
    if chip_value is None:
        monkeypatch.delenv(gci.UEFA_CHIP_ENV, raising=False)
    else:
        monkeypatch.setenv(gci.UEFA_CHIP_ENV, chip_value)
    monkeypatch.setenv("SYNDICATE_SOCCER_UEFA_PROJECTIONS", projections)
    for key in list(getattr(gci, "_cache", {}) or {}):
        gci._cache.pop(key, None)
    return gci._soccer_pregame_block(_chip(), "2026-12-09")


def test_off_is_unchanged_and_on_differs(monkeypatch, source_root):
    off = _block(monkeypatch, None)
    on = _block(monkeypatch, "on")
    assert off is None                                    # off == before: a UEFA chip has no block
    assert on is not None and on != off                   # off != on: the switch reaches the chip


def test_on_is_labelled_display_only(monkeypatch, source_root):
    block = _block(monkeypatch, "on")
    assert block["source"] == gci.SOURCE_UEFA_DISPLAY == "uefa_display"
    assert block["display_only"] is True and block["priced"] is False and block["sims"] is None
    assert block["periods"] == []
    final = block["final"]
    assert final["total"] == pytest.approx(2.6) and final["home_margin"] == pytest.approx(-0.7)
    assert final["home_win_prob"] == 0.225 and final["draw_prob"] == 0.245 and final["away_win_prob"] == 0.53


@pytest.mark.parametrize("chip_value,projections", [("off", "on"), ("1", "off"), ("strict", "on")])
def test_needs_both_switches(monkeypatch, source_root, chip_value, projections):
    assert _block(monkeypatch, chip_value, projections) is None


def test_domestic_league_never_uses_it(monkeypatch, source_root):
    monkeypatch.setenv(gci.UEFA_CHIP_ENV, "on")
    assert gci._uefa_display_block(_chip(league="epl"), "2026-12-09", "epl") is None


def test_falls_back_to_the_team_pair(monkeypatch, source_root):
    monkeypatch.setenv(gci.UEFA_CHIP_ENV, "on")
    block = gci._uefa_display_block(_chip(game_key="other-id"), "2026-12-09", "ucl")
    assert block is not None and block["source"] == "uefa_display"
