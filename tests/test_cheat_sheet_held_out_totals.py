"""Held-out pregame totals (`SYNDICATE_SHEETS_HOLD_OUT_PREGAME_TOTALS`, absent = off).

Lead from the college basketball owner (2026-12-08): NCAAB pregame totals paper picks at EV 3-6% lost 11% over 2,587
picks, and the #816 calibration serves the market there. A listed sport features no pregame total: no pick, no game-line
"value" (stamped `held_out`, which the reconcile, the sections and the cross-game tickets all skip).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from syndicate.features.shared import cheat_sheets as cs
from syndicate.features.shared import cross_game_parlays as xg

ENV = cs.HOLD_OUT_PREGAME_TOTALS_ENV


def _script():
    spec = importlib.util.spec_from_file_location(
        "build_cheat_sheets", Path(__file__).resolve().parents[1] / "scripts" / "build_cheat_sheets.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _card(pick_id, *, sport="ncaab", market="totals", side="over", line=145.5, score=1.0):
    return {"pick_id": pick_id, "kind": "game", "sport": sport, "event_id": "e1", "market": market, "side": side,
            "line": line, "segment": "full", "suggested": True, "market_state": "pregame", "game_date": "2026-12-08",
            "board_score": score, "board_lane": "opportunity", "player_name": None, "display_name": "Duke",
            "matchup": "Duke @ UNC", "home_team": "UNC", "away_team": "Duke", "odds": 105,
            "quote": {"bookmaker": "draftkings", "books_quoting": 6, "fair_probability": 0.5},
            "fair_price": 100, "ev_pct": 2.5, "model_probability": 0.5, "detail": "", "commence_time": "2026-12-09T00:00:00Z"}


CARDS = [_card("tot", score=3.0), _card("spr", market="spreads", side="away", line=3.5, score=2.0),
         _card("nhl_tot", sport="nhl", score=1.0)]


def test_off_by_default_picks_unchanged(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert [c["pick_id"] for c in cs.select_picks(CARDS, sport="ncaab", day="2026-12-08")] == ["tot", "spr"]
    assert not cs.held_out_market("ncaab", "totals")


def test_on_drops_listed_sport_totals_only(monkeypatch):
    monkeypatch.setenv(ENV, "NCAAB, ")
    assert [c["pick_id"] for c in cs.select_picks(CARDS, sport="ncaab", day="2026-12-08")] == ["spr"]
    assert [c["pick_id"] for c in cs.select_picks(CARDS, sport="nhl", day="2026-12-08")] == ["nhl_tot"]
    assert cs.held_out_market("ncaab", "totals_alt") and not cs.held_out_market("ncaab", "spreads")


def test_hold_out_line_stamps_value_only(monkeypatch):
    monkeypatch.setenv(ENV, "ncaab")
    value = {"verdict": "value", "reasons": ["best price beats the fair by +2.5%"]}
    held = cs.hold_out_line("ncaab", "totals", value)
    assert held["verdict"] == "held_out" and held["reasons"][0] == cs.HELD_OUT_REASON and value["verdict"] == "value"
    assert cs.hold_out_line("ncaab", "totals", {"verdict": "neutral"})["verdict"] == "neutral"
    assert cs.hold_out_line("ncaab", "spreads", value)["verdict"] == "value"
    assert cs.hold_out_line("ncaaf", "totals", value)["verdict"] == "value"


def _build(m):
    base = {"kind": "game", "game_state": "pregame", "segment": "full", "event_id": "g1", "home_team": "UNC",
            "away_team": "Duke", "commence_time": "2026-12-09T00:00:00Z"}
    rows = [dict(base, market="totals", side="over", line=145.5,
                 quote={"price": 105, "fair_probability": 0.5, "fair_method": "consensus", "bookmaker": "draftkings"}),
            dict(base, market="spreads", side="home", line=-3.5,
                 quote={"price": 105, "fair_probability": 0.5, "fair_method": "consensus", "bookmaker": "draftkings"})]
    return m.build_sport("ncaab", rows, selected_date="2026-12-08", cap=10, dvp={})


def test_build_off_differs_from_on_and_sections_and_tickets_skip_held_out(monkeypatch):
    m = _script()
    monkeypatch.setattr(m, "evidence_facts", lambda row, selected_date: {})
    monkeypatch.delenv(ENV, raising=False)
    off = _build(m)
    monkeypatch.setenv(ENV, "ncaab")
    on = _build(m)
    verdicts = lambda sheet: {(g["market"]): g["check"]["verdict"] for g in sheet["game_lines"]}
    assert verdicts(off) == {"totals": "value", "spreads": "value"}
    assert verdicts(on) == {"totals": "held_out", "spreads": "value"}
    featured = lambda sheet: [sheet["game_lines"][i]["market"] for i in cs.game_line_sections(sheet["game_lines"])["value"]]
    assert sorted(featured(off)) == ["spreads", "totals"] and featured(on) == ["spreads"]
    legs = lambda sheet: sorted(leg["market"] for leg in xg.value_legs(dict(sheet, sport="ncaab")) if leg["kind"] == "line")
    assert "totals" not in legs(on)
