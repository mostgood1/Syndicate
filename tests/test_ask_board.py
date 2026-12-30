"""The all-sports opening list: ESPN games matched to saved book quotes, Fanatics first, other books labelled, no picks."""
import importlib.util
import json
import time
from pathlib import Path

from syndicate.features.scenario import slate as SL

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


def _row(book, **kw):
    return {"book": book, "seen": "2026-12-30T15:00:00+00:00", **kw}


def _write(tmp_path, markets, books, board_only=False):
    sc = tmp_path / "scenario"; sc.mkdir(exist_ok=True)
    g = {"id": "7", "league": "nba", "start": "2026-12-31T00:00Z", "state": "pre", "detail": "7:00 PM", "final": False, "home": "H", "away": "A", "markets": markets, "books": books}
    (sc / "slate_board_nba.json").write_text(json.dumps({"updated": "x", "games": [g]}))


def test_fanatics_row_comes_first_and_another_book_is_labelled_not_fanatics(tmp_path):
    now = SL._ts("2026-12-30T15:30:00+00:00")
    _write(tmp_path, {"ml": [_row("fanduel", home=-150, away=130), _row("fanatics", home=-140, away=120)], "spread": [_row("draftkings", home_line=-3.5, home_price=-110, away_price=-110)], "total": []}, ["fanduel", "fanatics", "draftkings"])
    g = SL.board("nba", tmp_path, now)["games"][0]
    assert g["lines"]["ml"]["fanatics"]["home"] == -140 and g["lines"]["ml"]["other"] is None and g["lines"]["ml"]["others"] == 1
    assert g["lines"]["spread"]["fanatics"] is None and g["lines"]["spread"]["other"]["book"] == "draftkings"   # shown only as another book
    assert g["lines"]["total"]["fanatics"] is None and g["lines"]["total"]["other"] is None
    assert g["lines"]["ml"]["fanatics"]["seen_age_s"] == 1800 and not g["lines"]["ml"]["fanatics"]["stale"]


def test_a_game_with_no_lines_says_so_and_no_pick_text_is_made(tmp_path):
    _write(tmp_path, {"ml": [], "spread": [], "total": []}, [])
    r = SL.board("nba", tmp_path, T0)
    assert r["games"][0]["has_lines"] is False and "no pick" in r["no_rule"]
    assert "flag" not in r["games"][0] and "pick" not in r["games"][0]


def test_old_live_line_is_marked_stale_but_pregame_hourly_is_not(tmp_path):
    now = SL._ts("2026-12-30T16:30:00+00:00")
    mk = {"ml": [_row("fanatics", home=-140, away=120)], "spread": [], "total": []}
    _write(tmp_path, mk, ["fanatics"])
    assert SL.board("nba", tmp_path, now)["games"][0]["lines"]["ml"]["fanatics"]["stale"] is False
    d = json.loads((tmp_path / "scenario" / "slate_board_nba.json").read_text()); d["games"][0]["state"] = "in"
    (tmp_path / "scenario" / "slate_board_nba.json").write_text(json.dumps(d))
    assert SL.board("nba", tmp_path, now)["games"][0]["lines"]["ml"]["fanatics"]["stale"] is True


def test_missing_file_and_unknown_sport_are_empty_not_errors(tmp_path):
    assert SL.board("nba", tmp_path, T0)["available"] is False
    assert SL.board("curling", tmp_path, T0)["available"] is False
    assert SL.board_card("nba", tmp_path, "7", T0)["available"] is False
    assert SL.board_tabs(tmp_path, T0)["nba"]["have_file"] is False


def test_routes_are_off_until_the_ask_switch_is_on_and_then_serve_the_board(tmp_path, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_ASK_NCAAB", raising=False)
    _write(tmp_path, {"ml": [_row("fanatics", home=-140, away=120)], "spread": [], "total": []}, ["fanatics"])
    c = app.test_client()
    assert c.get("/api/ask/board?league=nba").get_json()["enabled"] is False
    (tmp_path / "scenario" / "ask_ncaab.json").write_text(json.dumps({"on": True}))
    r = c.get("/api/ask/board?league=nba").get_json()
    assert r["enabled"] and r["games"][0]["lines"]["ml"]["fanatics"]["home"] == -140
    assert c.get("/api/ask/board?league=curling").get_json()["enabled"] is False
    assert c.get("/api/ask/board_card?league=nba&id=7").get_json()["game"]["id"] == "7"
    assert c.get("/api/ask/board_tabs").get_json()["tabs"]["nba"]["games"] == 1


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
