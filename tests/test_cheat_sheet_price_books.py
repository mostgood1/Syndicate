"""Price books (`SYNDICATE_SHEETS_PRICE_BOOKS`, absent = off): every sheet row is priced at the best book the user can bet.

Measured 2026-12-08: Bovada priced 404 of 800 NBA Value bets (ROI -3.8%); the user does not bet there. These tests run
synthetic rows, so a deleted narrowing cannot pass by standing down.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

from syndicate.features.shared import cheat_sheets as cs

ENV = cs.PRICE_BOOKS_ENV
US = frozenset({"draftkings", "betmgm"})


def _row(**quote):
    q = {"price": 120, "bookmaker": "bovada", "fair_probability": 0.5, "fair_method": "consensus",
         "book_prices": {"bovada": 120, "draftkings": 105, "betmgm": 110, "pinnacle": 115}}
    q.update(quote)
    return {"kind": "prop", "quote": q, "score_v2": {"fee_per_contract": 0.0, "score": 1.0}}


def test_off_returns_the_row_unchanged(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    row = _row()
    assert cs.restrict_books(row) is row


def test_on_prices_at_the_best_listed_book_and_keeps_the_fair(monkeypatch):
    monkeypatch.setenv(ENV, "DraftKings, betmgm")
    out = cs.restrict_books(_row())
    q = out["quote"]
    assert (q["price"], q["bookmaker"], q["book_prices"]) == (110, "betmgm", {"draftkings": 105, "betmgm": 110})
    assert q["fair_probability"] == 0.5
    assert "fee_per_contract" not in out["score_v2"] and out["score_v2"]["score"] == 1.0   # the new book's own fee


def test_no_listed_book_leaves_no_price():
    out = cs.restrict_books(_row(book_prices={"bovada": 120}), US)
    assert out["quote"]["price"] is None and out["quote"]["book_prices"] == {}
    check = cs.price_check(out, [])
    assert check.ev_market is None and check.verdict != "value"


def test_a_listed_best_book_keeps_the_board_fee():
    row = _row(price=110, bookmaker="betmgm", book_prices={"betmgm": 110, "bovada": 105})
    out = cs.restrict_books(row, US)
    assert out["quote"]["bookmaker"] == "betmgm" and out["score_v2"]["fee_per_contract"] == 0.0


def test_ev_moves_to_the_listed_price():
    off, on = cs.price_check(_row(), []), cs.price_check(cs.restrict_books(_row(), US), [])
    assert off.ev_market == cs.ev_pct(0.5, 120) and on.ev_market == cs.ev_pct(0.5, 110) and off.ev_market != on.ev_market


def _script():
    spec = importlib.util.spec_from_file_location(
        "build_cheat_sheets", Path(__file__).resolve().parents[1] / "scripts" / "build_cheat_sheets.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_build_sport_off_differs_from_on(monkeypatch):
    m = _script()
    monkeypatch.setattr(m, "evidence_facts", lambda row, selected_date: {})
    base = {"kind": "game", "game_state": "pregame", "segment": "full", "event_id": "g1", "home_team": "UNC",
            "away_team": "Duke", "commence_time": "2026-12-09T00:00:00Z", "market": "spreads", "side": "home", "line": -3.5}
    rows = [dict(base, quote={"price": 120, "bookmaker": "bovada", "fair_probability": 0.5, "fair_method": "consensus",
                              "book_prices": {"bovada": 120, "draftkings": 105}})]
    monkeypatch.delenv(ENV, raising=False)
    off = m.build_sport("ncaab", rows, selected_date="2026-12-08", cap=10, dvp={})
    monkeypatch.setenv(ENV, "draftkings")
    on = m.build_sport("ncaab", rows, selected_date="2026-12-08", cap=10, dvp={})
    assert (off["game_lines"][0]["check"]["book"], off["game_lines"][0]["check"]["price"]) == ("bovada", 120)
    assert (on["game_lines"][0]["check"]["book"], on["game_lines"][0]["check"]["price"]) == ("draftkings", 105)


def _card(pick_id, *, book="bovada", odds=120, prices=None, fair=0.5):
    return {"pick_id": pick_id, "kind": "game", "sport": "nba", "event_id": "e1", "market": "spreads", "side": "home",
            "line": -3.5, "segment": "full", "suggested": True, "market_state": "pregame", "game_date": "2026-12-08",
            "board_score": 1.0, "board_lane": "opportunity", "player_name": None, "display_name": "Celtics",
            "matchup": "Hawks @ Celtics", "home_team": "Celtics", "away_team": "Hawks", "odds": odds, "ev_pct": 10.0,
            "quote": {"bookmaker": book, "fair_probability": fair, "books_quoting": 3,
                      "book_prices": prices if prices is not None else {"bovada": 120, "draftkings": 110, "pinnacle": 115}},
            "commence_time": "2026-12-09T00:00:00Z"}


def test_picks_off_unchanged_on_repriced_or_dropped(monkeypatch):
    cards = [_card("keep"),                                                   # DK 110 vs fair 0.5: +5% -> kept at DK
             _card("thin", prices={"bovada": 120, "draftkings": -105}),      # DK -105: EV < 2% -> dropped
             _card("none", prices={"bovada": 120})]                           # no listed book -> dropped
    monkeypatch.delenv(ENV, raising=False)
    assert [c["pick_id"] for c in cs.select_picks(cards, sport="nba", day="2026-12-08")] == ["keep", "thin", "none"]
    monkeypatch.setenv(ENV, "draftkings,betmgm")
    on = cs.select_picks(cards, sport="nba", day="2026-12-08")
    assert [c["pick_id"] for c in on] == ["keep"]
    pick = cs.pick_record(on[0], promoted_at="2026-12-08T15:00:00+00:00")
    assert (pick["price"], pick["book"], pick["ev_pct"]) == (110, "draftkings", round(cs.ev_pct(0.5, 110), 2))


def test_a_pick_already_at_a_listed_book_is_untouched():
    card = _card("dk", book="draftkings", odds=110)
    assert cs.restrict_card_books(card, US) is card
