"""Pick lead time (`SYNDICATE_SHEETS_PICK_MAX_LEAD_HOURS`, absent = off).

Measured 2026-12-10: NHL picks promoted 12-24 h before puck drop saw the fair move -2.27 pts against them by the close
(EV at the close -1.29% [-2.12, -0.39], 214 bets / 95 games); promoted 6-12 h before, +1.57% [+0.46, +2.44]. A listed
sport promotes no pick more than its hours before the game; a later build promotes it if the board still suggests it.
"""

from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.shared import cheat_sheets as cs

ENV = cs.PICK_MAX_LEAD_ENV
EVENING = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)     # 9 PM CST the night before
MORNING = datetime(2026, 12, 8, 16, 0, tzinfo=timezone.utc)    # 10 AM CST game day


def _script():
    spec = importlib.util.spec_from_file_location(
        "build_cheat_sheets", Path(__file__).resolve().parents[1] / "scripts" / "build_cheat_sheets.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(pick_id, *, sport="nhl", start="2026-12-09T00:00:00Z"):
    return {"pick_id": pick_id, "kind": "game", "sport": sport, "event_id": "e1", "market": "h2h", "side": "home",
            "line": None, "segment": "full", "suggested": True, "market_state": "pregame", "game_date": "2026-12-08",
            "board_score": 1.0, "board_lane": "opportunity", "player_name": None, "display_name": "Bruins",
            "matchup": "Leafs @ Bruins", "home_team": "Bruins", "away_team": "Leafs", "odds": 105,
            "quote": {"bookmaker": "draftkings", "books_quoting": 6, "fair_probability": 0.5},
            "fair_price": 100, "ev_pct": 2.5, "model_probability": 0.5, "detail": "", "commence_time": start}


def _ids(m, cards, sport, now):
    return [p["pick_id"] for p in m.build_picks(cards, {"rows": []}, sport=sport, day="2026-12-08", now=now)]


def test_off_by_default_evening_picks_promote(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert _ids(_script(), [_card("a")], "nhl", EVENING) == ["a"]


def test_on_holds_the_evening_pick_and_promotes_it_in_the_morning(monkeypatch):
    m = _script()
    monkeypatch.delenv(ENV, raising=False)
    off = _ids(m, [_card("a")], "nhl", EVENING)
    monkeypatch.setenv(ENV, "nhl=12")
    on = _ids(m, [_card("a")], "nhl", EVENING)
    assert off != on and on == []                    # reachability: the switch changes the build
    assert _ids(m, [_card("a")], "nhl", MORNING) == ["a"]   # 8 h before: promoted


def test_unlisted_sport_and_unreadable_values_are_unlimited(monkeypatch):
    m = _script()
    monkeypatch.setenv(ENV, "nhl=12")
    assert _ids(m, [_card("b", sport="nba")], "nba", EVENING) == ["b"]
    monkeypatch.setenv(ENV, "nhl=soon")
    assert cs.pick_max_lead_hours("nhl") is None
    assert _ids(m, [_card("a")], "nhl", EVENING) == ["a"]


def test_parse_and_missing_start(monkeypatch):
    monkeypatch.setenv(ENV, " NHL = 12 , soccer=6")
    assert cs.pick_max_lead_hours("nhl") == 12.0 and cs.pick_max_lead_hours("soccer") == 6.0
    assert cs.pick_max_lead_hours("nba") is None
    assert not cs.pick_too_early({"commence_time": None}, sport="nhl", now=EVENING)
    assert not cs.pick_too_early(_card("a"), sport="nhl", now=None)
