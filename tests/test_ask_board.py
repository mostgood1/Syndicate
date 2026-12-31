"""The all-sports opening list as the app serves it: Fanatics first, other books labelled, no picks."""
import json

from syndicate.features.scenario import slate as SL

T0 = 1_800_000_000.0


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


def test_tab_counts_include_today_in_central_time_only(tmp_path):
    sc = tmp_path / "scenario"; sc.mkdir(exist_ok=True)
    mk = lambda i, start: {"id": i, "league": "nba", "start": start, "state": "pre", "final": False, "home": "H", "away": "A", "markets": {}, "books": []}
    games = [mk("1", "2026-12-31T18:00Z"), mk("2", "2027-01-01T01:00Z"), mk("3", "2027-01-01T20:00Z"), mk("4", "2027-01-02T20:00Z")]   # today noon CT, today 7 PM CT, tomorrow, the day after
    (sc / "slate_board_nba.json").write_text(json.dumps({"updated": "x", "games": games}))
    now = SL._ts("2026-12-31T17:00:00+00:00")      # 11 AM Central on 12-31
    t = SL.board_tabs(tmp_path, now)["nba"]
    assert t["games"] == 4 and t["today"] == 2
