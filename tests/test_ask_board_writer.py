"""The all-sports board writer: ESPN games matched to saved book quotes by teams and start time. Reads scripts/, so it is not part of a load bundle."""
import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location("wsb", Path(__file__).resolve().parents[1] / "scripts" / "write_slate_board.py")
W = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(W)

T0 = 1_800_000_000.0


def test_team_names_match_across_spellings_and_do_not_cross_teams():
    assert W.same_team("Brighton & Hove Albion", "Brighton and Hove Albion")
    assert W.same_team("Atlético Madrid", "Atletico Madrid")
    assert not W.same_team("Detroit Pistons", "Detroit Red Wings")
    assert not W.same_team("Manchester City", "Manchester United")


def _state(eid, book, ml_home=-150, ml_away=130):
    return {(eid, book, "h2h", "home", None): (ml_home, T0), (eid, book, "h2h", "away", None): (ml_away, T0)}


def test_build_board_matches_by_names_and_start_and_lists_unmatched():
    games = [{"id": "1", "league": "nba", "start": "2027-01-15T00:00Z", "state": "pre", "home": "Detroit Pistons", "away": "New Orleans Pelicans"},
             {"id": "2", "league": "nba", "start": "2027-01-15T00:00Z", "state": "pre", "home": "Utah Jazz", "away": "Miami Heat"}]
    ts = W._ts("2027-01-15T00:00Z")
    names = {"e1": ["Detroit Pistons", "New Orleans Pelicans", ts], "e9": ["Boston Celtics", "Chicago Bulls", ts]}
    state = {}
    state.update(_state("e1", "fanatics")); state.update(_state("e9", "fanduel"))
    rows, unmatched = W.build_board(games, names, state, ts)
    by = {r["id"]: r for r in rows}
    assert by["1"]["odds_event"] == "e1" and "fanatics" in by["1"]["books"]
    assert by["2"]["odds_event"] is None and by["2"]["books"] == []        # a game with no lines is kept and says so
    assert [u["odds_event"] for u in unmatched] == ["e9"]                   # an odds event we could not place is shown, not dropped


def test_soccer_three_way_moneyline_with_a_null_line_is_read(tmp_path):
    p = tmp_path / "s.state.json"
    row = '"soccer|game|abc123|fanatics|full|h2h|%s||":[null,%d,"2026-12-30T16:09:16+00:00"]'
    p.write_text("{" + ",".join(row % (s, v) for s, v in (("home", 200), ("away", 150), ("draw", 240))) + "}")
    out = W.books_for(W.read_state(p), "abc123")["ml"]
    assert out and out[0]["book"] == "fanatics" and out[0]["draw"] == 240 and out[0]["home"] == 200


def test_two_events_for_one_game_use_the_fresher_and_a_stale_leftover_is_not_listed_as_unplaced():
    ts = W._ts("2027-01-15T00:00Z")
    games = [{"id": "1", "league": "ncaaf", "start": "2027-01-15T00:00Z", "state": "pre", "home": "Auburn Tigers", "away": "Louisville Cardinals"}]
    names = {"old": ["Auburn Tigers", "Louisville Cardinals", ts], "new": ["Auburn Tigers", "Louisville Cardinals", ts], "stale": ["Utah Utes", "Texas Tech Red Raiders", ts]}
    state = {}
    state.update({k: (v[0], ts - 86400) for k, v in _state("old", "fanatics", -100, 90).items()})
    state.update(_state("new", "fanatics", -110, 95))
    state.update({k: (v[0], ts - 20 * 86400) for k, v in _state("stale", "fanatics").items()})
    rows, unmatched = W.build_board(games, names, state, ts)
    assert rows[0]["odds_event"] == "new" and rows[0]["markets"]["ml"][0]["home"] == -110
    assert unmatched == []


def test_la_and_los_angeles_are_one_team_through_the_shared_alias_map():
    # 2026-12-31: ESPN's "LA Clippers" never matched the odds feed's "Los Angeles Clippers", so the Clippers game had no lines on the board
    assert W.same_team("LA Clippers", "Los Angeles Clippers", "nba")
    assert not W.same_team("LA Clippers", "Los Angeles Lakers", "nba")
    assert not W.same_team("Detroit Pistons", "Detroit Red Wings", "nba")
    assert not W.same_team("LA Clippers", "Los Angeles Clippers")      # no league given: the old name rules alone


def test_build_board_places_the_clippers_game():
    games = [{"id": "1", "home": "Cleveland Cavaliers", "away": "LA Clippers", "start": "2026-12-31T20:00Z"}]
    names = {"ev1": ("Cleveland Cavaliers", "Los Angeles Clippers", T0)}
    _, unmatched = W.build_board([dict(g, start=T0) for g in games], names, {}, T0, "nba")
    assert unmatched == []
