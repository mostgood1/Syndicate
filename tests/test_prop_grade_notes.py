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


# --- 2026-12-08: the same note on every sport's board prop picks, and on the NFL rate cards ------------------------

def test_board_prop_pick_cards_carry_the_note_on_any_sport(monkeypatch):
    import tests.test_board_picks_weekly_pages as wp
    from syndicate.features.shared import board_game_picks as bgp

    edges = {"ok": True, "cells": {}, "pregame_cells": {
        "nba|player_points|full": {"realised_roi": 0.2, "roi_ci95": [0.05, 0.4], "games": 40},
        "nfl|receptions|full": {"realised_roi": 0.3, "roi_ci95": [0.1, 0.5], "games": 30}}}
    _prime(monkeypatch, edges)
    monkeypatch.setattr(bgp, "_central_today", lambda: wp.DAY)
    bgp.clear_cache()
    rows = [wp._row(sport="nba", market="player_points", player_name="A"), wp._row(player_name="B"),
            wp._row(sport="nba", market="player_rebounds", player_name="C")]
    reader = wp._reader(wp._board(rows))
    monkeypatch.setenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE", "1")
    nba = bgp.board_pick_cards(bgp.upcoming_view("nba", reader=reader))
    by = {c["title"].split(" ")[0]: c for c in nba}
    assert "pregame NBA player_points props have returned +20%" in by["A"]["price_edge_note"]
    assert by["A"]["price_edge_note"] in by["A"]["list_items"]
    assert "price_edge_note" not in by["C"]
    nfl = bgp.board_pick_cards(bgp.upcoming_view("nfl", reader=reader))
    assert "pregame NFL receptions" in nfl[0]["price_edge_note"]
    monkeypatch.delenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE")
    bgp.clear_cache()
    assert all("price_edge_note" not in c for c in bgp.board_pick_cards(bgp.upcoming_view("nba", reader=reader)))
    bgp.clear_cache()


def test_nfl_rate_cards_carry_the_note(monkeypatch):
    import tests.test_board_picks_weekly_pages as wp
    from syndicate.features.nfl import props
    from syndicate.features.shared import board_game_picks as bgp

    _prime(monkeypatch, {"ok": True, "cells": {}, "pregame_cells": {
        "nfl|receptions|full": {"realised_roi": 0.3, "roi_ci95": [0.1, 0.5], "games": 30}}})
    monkeypatch.setattr(bgp, "_central_today", lambda: wp.DAY)
    bgp.clear_cache()
    ctx = {"rank_cards": [
        {"line_key": {"away": "Baltimore Ravens", "home": "Houston Texans", "player": "David Montgomery",
                      "market": "Receptions", "side": "over", "line": 1.5}, "list_items": ["x"]},
        {"line_key": {"away": "Baltimore Ravens", "home": "Houston Texans", "player": "Z",
                      "market": "Rushing Yards", "side": "over", "line": 40.5}, "list_items": ["y"]}]}
    monkeypatch.setenv("SYNDICATE_SPORT_PAGE_PRICE_EDGE", "1")
    out = props.attach_board_verdicts(ctx, bgp.upcoming_view("nfl", reader=wp._reader(wp._board([wp._row()]))))
    rate = out["card_sections"][1]["cards"]
    assert "pregame NFL receptions" in rate[0]["price_edge_note"]
    assert rate[0]["list_items"][0].startswith("Board pick") and rate[0]["list_items"][-1] == rate[0]["price_edge_note"]
    assert "price_edge_note" not in rate[1]
    bgp.clear_cache()
