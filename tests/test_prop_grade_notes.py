"""Sport-page prop grade note: the scorecard's proven-group grade on NHL prop cards. Default off."""
from __future__ import annotations

from syndicate.features.shared import prop_grade_notes as pgn

EDGES = {"ok": True, "cells": {"nhl|goals|full": {"realised_roi": 0.71, "roi_ci95": [0.35, 1.6], "games": 182}},
         "pregame_cells": {"nhl|saves|full": {"realised_roi": 0.65013, "roi_ci95": [0.39729, 0.98749], "games": 17}}}


def _prime(monkeypatch, edges=EDGES):
    monkeypatch.setattr(pgn, "_edges", lambda: edges)


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE", raising=False)
    _prime(monkeypatch)
    assert pgn.prop_grade_note("nhl", "SAVES") == ""


def test_on_names_the_grade_and_only_its_phase(monkeypatch):
    monkeypatch.setenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE", "1")
    _prime(monkeypatch)
    note = pgn.prop_grade_note("nhl", "SAVES")
    assert note.startswith("PREGAME EDGE: pregame NHL saves props have returned +65%") and "17 games" in note
    assert pgn.prop_grade_note("nhl", "GOALS") == ""  # goals holds LIVE only: a pregame card never borrows it
    assert pgn.prop_grade_note("nhl", "GOALS", "live").startswith("PRICE EDGE: live NHL goals")
    assert pgn.prop_grade_note("nba", "SAVES") == ""


def test_no_scorecard_is_no_note(monkeypatch):
    monkeypatch.setenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE", "on")
    _prime(monkeypatch, None)
    assert pgn.prop_grade_note("nhl", "SAVES") == ""


def test_nhl_props_route_stamps_the_card(monkeypatch):
    import syndicate.blueprints.nhl as nhl

    monkeypatch.setenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE", "1")
    _prime(monkeypatch)

    class View:
        ok, written_at, picks = False, None, []

    monkeypatch.setattr(nhl.board_game_picks, "sport_view", lambda *a, **k: View())
    payload = {"date": "2026-12-08", "cards": [{"player": "A", "market": "SAVES"}, {"player": "B", "market": "GOALS"}]}
    nhl._attach_board_to_props(payload)
    assert "PREGAME EDGE" in payload["cards"][0]["price_edge_note"]
    assert "price_edge_note" not in payload["cards"][1]
    monkeypatch.delenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE")
    payload2 = {"date": "2026-12-08", "cards": [{"player": "A", "market": "SAVES"}]}
    nhl._attach_board_to_props(payload2)
    assert "price_edge_note" not in payload2["cards"][0]


def test_the_page_renders_the_note():
    from pathlib import Path

    src = Path("syndicate/templates/nhl/cards_source.html").read_text(encoding="utf-8")
    assert 'data-source="price-edge"' in src and "c.price_edge_note" in src
