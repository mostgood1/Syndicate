"""Venue probability per joined board line (lane portfolio-monitor, 2026-12-08). `SYNDICATE_VENUE_LINE_PROBS`,
absent = off: nothing written, the reader returns {}."""

from __future__ import annotations

import pytest

from syndicate.features.shared import venue_line_probs as vlp

ENV = "SYNDICATE_VENUE_LINE_PROBS"
DATE = "2026-12-08"


@pytest.fixture(autouse=True)
def _iso(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_REFRESH_STATE_BACKEND", raising=False)
    monkeypatch.delenv(ENV, raising=False)


KALSHI = {"matches": [
    {"ticker": "KXNBASPREAD-26DEC08BOSATL-BOS5", "series": "KXNBASPREAD", "market": "spreads", "line": -5.5,
     "board_side": "away", "kalshi_side": "yes", "kalshi_american": 110.0, "kalshi_probability": 0.47,
     "board_event_id": "e1", "player_name": None},
    {"ticker": "KXNBA1HTOTAL-26DEC08BOSATL-112", "series": "KXNBA1HTOTAL", "market": "totals", "line": 111.5,
     "board_side": "over", "kalshi_side": "yes", "kalshi_american": -120.0, "kalshi_probability": 0.54,
     "board_event_id": "e1", "player_name": None},
]}
POLY = {"matches": [
    {"event_id": "e1", "market": "player_points", "board_market": "player_points", "side": "under", "line": 29.5,
     "player_name": "Jayson Tatum", "polymarket_american": -186.0, "polymarket_probability": 0.65,
     "polymarket_slug": "astatc-nba-bos-atl-2026-12-08-pts-jaytat-gte30"},
    {"event_id": "e1", "market": "spreads", "board_market": "spreads_alt", "side": "away", "line": -5.5,
     "polymarket_american": 105.0, "polymarket_probability": 0.488, "polymarket_slug": "asc-nba-bos-atl-5pt5"},
]}


def test_off_records_nothing_and_reads_nothing():
    assert vlp.record_venue_line_probs("kalshi", KALSHI, DATE) is None
    assert vlp.venue_line_probs_for({"event_id": "e1", "market": "spreads", "line": -5.5, "side": "away"}, DATE) == {}


def test_on_both_venues_land_on_the_same_line(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv("SYNDICATE_KALSHI_NBA_SEGMENT_LINES", "on")
    assert vlp.record_venue_line_probs("kalshi", KALSHI, DATE) == 2
    assert vlp.record_venue_line_probs("polymarket", POLY, DATE) == 2
    row = {"event_id": "e1", "market": "spreads_alt", "segment": "full", "line": -5.5, "side": "away"}
    hit = vlp.venue_line_probs_for(row, DATE)
    assert hit["kalshi"]["prob"] == 0.47 and hit["kalshi"]["contract"].endswith("BOS5")
    assert hit["polymarket"]["prob"] == 0.488 and hit["polymarket"]["at"]


def test_on_segment_player_and_side_keep_lines_apart(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.setenv("SYNDICATE_KALSHI_NBA_SEGMENT_LINES", "on")
    vlp.record_venue_line_probs("kalshi", KALSHI, DATE)
    vlp.record_venue_line_probs("polymarket", POLY, DATE)
    h1 = {"event_id": "e1", "market": "totals", "segment": "h1", "line": 111.5, "side": "over"}
    assert set(vlp.venue_line_probs_for(h1, DATE)) == {"kalshi"}
    assert vlp.venue_line_probs_for({**h1, "segment": "full"}, DATE) == {}
    prop = {"event_id": "e1", "market": "player_points", "line": 29.5, "side": "Under", "player_name": "jayson  tatum"}
    assert vlp.venue_line_probs_for(prop, DATE)["polymarket"]["american"] == -186.0
    assert vlp.venue_line_probs_for({**prop, "side": "over"}, DATE) == {}


def test_on_a_new_join_replaces_only_its_own_venue(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    vlp.record_venue_line_probs("kalshi", KALSHI, DATE)
    vlp.record_venue_line_probs("polymarket", POLY, DATE)
    vlp.record_venue_line_probs("kalshi", {"matches": []}, DATE)
    doc = vlp.read_venue_line_probs(DATE)
    assert doc["kalshi"] == {} and len(doc["polymarket"]) == 2


def test_the_commit_calls_both_recorders():
    """Reachability: a recorder nobody calls is a feature that is off."""
    import inspect

    import pipeline.portfolio_commit as pc

    src = inspect.getsource(pc)
    assert 'record_venue_line_probs("polymarket", joined, selected_date)' in src
    assert 'record_venue_line_probs("kalshi", joined, selected_date)' in src


def test_on_an_unplaceable_segment_series_is_left_out_not_called_full(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    monkeypatch.delenv("SYNDICATE_KALSHI_NBA_SEGMENT_LINES", raising=False)
    vlp.record_venue_line_probs("kalshi", KALSHI, DATE)
    full = {"event_id": "e1", "market": "totals", "segment": "full", "line": 111.5, "side": "over"}
    assert vlp.venue_line_probs_for(full, DATE) == {}


def test_player_market_spellings_and_nan_moneyline_line_share_a_key():
    from syndicate.features.shared import venue_line_probs as v

    board = v.line_key(event_id="E", market="ASSISTS", segment="full", line=0.5, side="under", player="Logan Mailloux")
    joined = v.line_key(event_id="E", market="player_assists", segment="full", line=0.5, side="under",
                        player="logan  mailloux")
    assert board == joined
    assert v.line_key(event_id="E", market="Receiving Yards", segment="", line=50.5, side="over", player="A") == \
        v.line_key(event_id="E", market="receiving yards", segment="", line=50.5, side="over", player="A")
    assert v.line_key(event_id="E", market="h2h", segment="full", line=float("nan"), side="home") == \
        v.line_key(event_id="E", market="h2h", segment="full", line=None, side="home")
    # A team market keeps its `player_`-less name; a non-player market is never stripped.
    assert "|player_x|" in v.line_key(event_id="E", market="player_x", segment="full", line=1, side="over")
