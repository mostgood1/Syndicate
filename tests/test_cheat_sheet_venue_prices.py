"""Exchange prices on the Value rows (`SYNDICATE_SHEETS_VENUE_PRICES`, absent = off; cross-area unify item 3, 2026-12-08).

The reader (execution's `venue_line_probs`) is stubbed with a fake keyed the same way, so these tests hold whether or not
that module has landed, and a deleted stamp cannot pass by standing down.
"""

from __future__ import annotations

import types

from syndicate.features.shared import cheat_sheets as cs

ENV = cs.VENUE_PRICES_ENV


def _fake_reader(prices):
    def read(day):
        return {"date": day, "kalshi": {}} if prices else {}

    def lookup(row, doc=None):
        assert doc is not None                          # read once per page, never per row
        return prices.get((row.get("player_name"), row.get("market"), row.get("side")), {})

    return types.SimpleNamespace(read_venue_line_probs=read, venue_line_probs_for=lookup)


PRICES = {("Jrue Holiday", "player_assists", "under"): {"kalshi": {"american": -105, "prob": 0.512, "contract": "K"}},
          (None, "spreads", "home"): {"polymarket": {"american": 110, "prob": 0.476}},
          ("Not Value", "player_points", "over"): {"kalshi": {"american": 120, "prob": 0.45}}}


def _doc():
    rows = [{"player": "Jrue Holiday", "market": "player_assists", "side": "under", "line": 5.5, "event_id": "e1"},
            {"player": "Not Value", "market": "player_points", "side": "over", "line": 10.5, "event_id": "e1"}]
    lines = [{"market": "spreads", "side": "home", "line": -3.5, "event_id": "e1"}]
    return {"rows": rows, "game_lines": lines, "sections": {"value": [0], "every_prop": [0, 1]},
            "game_sections": {"e1": {"value": [0]}}, "game_line_sections": {"value": [0]}}


def test_off_by_default_stamps_nothing(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.setattr(cs, "_venue_reader", lambda: _fake_reader(PRICES))
    doc = _doc()
    assert cs.stamp_venue_prices(doc, "2026-12-08") == 0
    assert not any("venue" in r for r in doc["rows"] + doc["game_lines"])


def test_on_stamps_value_rows_and_lines_only(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    monkeypatch.setattr(cs, "_venue_reader", lambda: _fake_reader(PRICES))
    doc = _doc()
    assert cs.stamp_venue_prices(doc, "2026-12-08") == 2
    assert doc["rows"][0]["venue"] == {"kalshi": {"american": -105, "prob": 0.512}}
    assert "venue" not in doc["rows"][1]                       # priced, but not a Value row
    assert doc["game_lines"][0]["venue"] == {"polymarket": {"american": 110, "prob": 0.476}}


def test_no_reader_or_no_artifact_is_a_no_op(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    monkeypatch.setattr(cs, "_venue_reader", lambda: None)
    assert cs.stamp_venue_prices(_doc(), "2026-12-08") == 0
    monkeypatch.setattr(cs, "_venue_reader", lambda: _fake_reader({}))
    assert cs.stamp_venue_prices(_doc(), "2026-12-08") == 0


def test_page_payload_carries_it_when_on(monkeypatch):
    sheet = {"sport": "nba", "date": "2026-12-08", "rows": [], "games": [], "game_lines": [
        {"market": "spreads", "side": "home", "line": -3.5, "event_id": "e1", "home_team": "A", "away_team": "B",
         "check": {"verdict": "value", "price": 100, "ev_market": 3.0}}]}
    monkeypatch.setattr(cs, "_venue_reader", lambda: _fake_reader(PRICES))
    monkeypatch.delenv(ENV, raising=False)
    off = cs.page_payload([sheet])["nba"]["game_lines"]
    monkeypatch.setenv(ENV, "1")
    on = cs.page_payload([sheet])["nba"]["game_lines"]
    assert "venue" not in off[0] and on[0]["venue"]["polymarket"]["american"] == 110
