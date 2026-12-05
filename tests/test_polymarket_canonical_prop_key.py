"""A label-market prop row (`ASSISTS`) must find the join's canonical match (`player_assists`), behind
SYNDICATE_POLYMARKET_CANONICAL_PROP_KEY. Measured 2026-12-05: all 13 NHL props in Suggested were label rows
and every one refused venue_not_quoting while the join had matched them."""
import pytest

from syndicate.features.shared import polymarket_board_join as j

MATCH = {
    "event_id": "ev-was-cgy",
    "market": "player_assists",
    "board_market": "assists",
    "sport": "nhl",
    "player_name": "Matt Coronato",
    "line": 0.5,
    "side": "over",
    "polymarket_american": 125.0,
    "polymarket_slug": "astatc-nhl-was-cgy-2026-12-05-ast-matcor-gte1",
}
ROW = {"event_id": "ev-was-cgy", "market": "ASSISTS", "sport": "nhl", "player_name": "Matt Coronato",
       "line": 0.5, "side": "over"}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv(j.CANONICAL_PROP_KEY_ENV, "0")


def test_off_label_row_misses_today():
    assert j.polymarket_price_resolver([MATCH])(ROW) is None


def test_absent_is_on(monkeypatch):
    monkeypatch.delenv(j.CANONICAL_PROP_KEY_ENV, raising=False)
    assert j.polymarket_price_resolver([MATCH])(ROW) == 125.0


def test_on_label_row_finds_canonical_match(monkeypatch):
    monkeypatch.setenv(j.CANONICAL_PROP_KEY_ENV, "1")
    assert j.polymarket_price_resolver([MATCH])(ROW) == 125.0


def test_off_differs_from_on(monkeypatch):
    off = j.polymarket_price_resolver([MATCH])(ROW)
    monkeypatch.setenv(j.CANONICAL_PROP_KEY_ENV, "1")
    assert off != j.polymarket_price_resolver([MATCH])(ROW)


@pytest.mark.parametrize("label,canon", [("POINTS", "player_points"), ("GOALS", "player_goals")])
def test_on_other_nhl_labels(monkeypatch, label, canon):
    monkeypatch.setenv(j.CANONICAL_PROP_KEY_ENV, "1")
    match = dict(MATCH, market=canon)
    assert j.polymarket_price_resolver([match])(dict(ROW, market=label)) == 125.0


def test_on_never_crosses_games_lines_or_markets(monkeypatch):
    monkeypatch.setenv(j.CANONICAL_PROP_KEY_ENV, "1")
    resolve = j.polymarket_price_resolver([MATCH])
    assert resolve(dict(ROW, event_id="ev-other")) is None
    assert resolve(dict(ROW, line=1.5)) is None
    assert resolve(dict(ROW, side="under")) is None
    assert resolve(dict(ROW, market="POINTS")) is None
    assert resolve(dict(ROW, player_name="Nazem Kadri")) is None


def test_on_game_line_key_unchanged(monkeypatch):
    line = {"event_id": "ev", "market": "h2h", "sport": "nhl", "side": "home"}
    monkeypatch.setenv(j.CANONICAL_PROP_KEY_ENV, "0")
    before = j._resolver_key(line)
    monkeypatch.setenv(j.CANONICAL_PROP_KEY_ENV, "1")
    assert j._resolver_key(line) == before
