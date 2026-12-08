"""all_game_line_rows: each spreads side carries its OWN line (lane portfolio-monitor, 2026-12-08).
`SYNDICATE_ALL_GAME_LINES_SIDE_SPREAD_LINE`, absent = off = the grid's anchor line on both sides."""

from __future__ import annotations

import pytest

from pipeline import venue_odds_loop as vol

ENV = "SYNDICATE_ALL_GAME_LINES_SIDE_SPREAD_LINE"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)


def _row(market="spreads", line=3.5, cells=None):
    return {"market": market, "line": line, "cells": cells or {}}


def test_off_both_sides_keep_the_grid_line():
    assert vol._side_line(_row(), "home") == 3.5
    assert vol._side_line(_row(), "away") == 3.5


def test_on_home_takes_the_negated_anchor_when_cells_cannot_answer(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    assert vol._side_line(_row(), "home") == -3.5
    assert vol._side_line(_row(), "away") == 3.5


def test_on_the_cells_win_when_the_books_agree(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    cells = {"dk": {"home": {"line": -3.5}, "away": {"line": 3.5}}, "fd": {"home": {"line": -3.5}}}
    assert vol._side_line(_row(cells=cells), "home") == -3.5
    assert vol._side_line(_row(cells=cells), "away") == 3.5


def test_on_totals_and_h2h_are_untouched(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    assert vol._side_line(_row(market="totals", line=220.5), "over") == 220.5
    assert vol._side_line(_row(market="h2h", line=None), "home") is None


def test_on_rows_built_from_the_grid_carry_the_side_line(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    grid = {"rows": [{"event_id": "e1", "market": "spreads", "line": 4.5, "sides": ["away", "home"], "segment": "full",
                      "home_team": "H", "away_team": "A"}]}
    monkeypatch.setattr("syndicate.features.shared.book_grid_artifact.read_book_grid_artifact",
                        lambda sport, day: grid if sport == "nba" else {})
    monkeypatch.setattr(vol, "_GRID_SPORTS", ("nba",), raising=False)
    rows = {r["side"]: r["line"] for r in vol.all_game_line_rows("2026-12-08") if r["sport"] == "nba"}
    assert rows == {"away": 4.5, "home": -4.5}
