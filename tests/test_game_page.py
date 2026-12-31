from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import game_page_fixtures as F  # noqa: E402
from syndicate.features.shared import game_page as gp  # noqa: E402


def test_switch_off_by_default():
    assert gp.enabled({}) is False
    assert gp.enabled({"SYNDICATE_GAME_PAGE": "on"}) is True


def test_lines_fanatics_first_and_other_book_named(tmp_path):
    F.write_board(tmp_path, "nba", [F.nba_game()])
    page = gp.build("nba", "401000001", tmp_path, now=F.NOW)
    spread = next(r for r in page["lines"] if r["market"] == "spread")
    assert spread["fanatics"]["text"].startswith("Spurs -9") and spread["other"]["book"].lower().startswith("bovada")
    assert spread["fanatics"]["age"] == "38m"


def test_no_fanatics_is_said_and_never_blended(tmp_path):
    g = F.nba_game()
    for rows in g["markets"].values():
        rows[:] = [r for r in rows if r["book"] != "fanatics"]
    F.write_board(tmp_path, "nba", [g])
    spread = next(r for r in gp.build("nba", "401000001", tmp_path, now=F.NOW)["lines"] if r["market"] == "spread")
    assert spread["fanatics"] is None and "No Fanatics" in spread["why_not"] and spread["other"]["book"]


def test_our_line_is_the_projection_or_withheld(tmp_path):
    F.write_board(tmp_path, "nba", [F.nba_game()])
    without = gp.build("nba", "401000001", tmp_path, now=F.NOW)
    assert without["ours"]["available"] is False and "spread" not in without["ours"]
    with_p = gp.build("nba", "401000001", tmp_path, now=F.NOW, projections=F.PROJ["nba"])
    assert with_p["ours"]["spread"]["text"] == "Spurs -9.4" and with_p["ours"]["ml"]["text"] == "Spurs 76%" and with_p["ours"]["total"]["value"] == 210.6
    assert all(c["stage"] == "No pick" for c in with_p["read"])


def test_missing_game_is_unavailable(tmp_path):
    F.write_board(tmp_path, "nba", [F.nba_game()])
    assert gp.build("nba", "nope", tmp_path)["available"] is False
    assert gp.build("mlb", "1", tmp_path)["available"] is False


def test_momentum_run_and_label():
    m = gp.momentum(F.live_plays(), "Spurs", "Hornets")
    assert m["run"] == {"team": "Spurs", "points": 11} and "not a prediction" in m["label"] and len(m["recent"]) == 5
    assert gp.momentum([], "a", "b")["available"] is False


def test_next_drive_pre_and_live_nba():
    assert gp.next_drive("nba", {"status": "pre"})["available"] is False
    g = {"status": "live", "away": "Spurs", "home": "Hornets", "away_pts": 84, "home_pts": 71, "period": 3, "clock": "5:12", "detail": "Q3 5:12"}
    nd = gp.next_drive("nba", g, {"total": 206.5})
    assert nd["available"] and "prediction" in nd["label"] and any("155" in f for f in nd["facts"])


def test_next_drive_football_uses_possession():
    g = {"status": "live", "away": "Florida", "home": "Nebraska", "away_pts": 7, "home_pts": 3, "period": 1, "clock": "4:56",
         "situation": {"possession_team": "Nebraska", "down_distance": "1st & 10 at the 50"}}
    nd = gp.next_drive("ncaaf", g, {"total": 51.5})
    assert nd["head"].startswith("Nebraska ball") and "Nebraska 10" in nd["facts"][0]


def test_parse_broadcasts_dedupes():
    assert gp.parse_broadcasts({"broadcasts": [{"names": ["NBA TV"]}], "geoBroadcasts": [{"media": {"shortName": "nba tv"}}, {"media": {"shortName": "DAZN SAS"}}]}) == ["NBA TV", "DAZN SAS"]


def test_route_404_when_off_and_renders_when_on(tmp_path, monkeypatch):
    from flask import Flask
    from syndicate.blueprints import game_page as bp

    root = Path(__file__).resolve().parents[1] / "syndicate"
    app = Flask("t", template_folder=str(root / "templates"), static_folder=str(root / "static"))
    app.register_blueprint(bp.game_page_bp)
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    F.write_board(tmp_path, "nba", [F.nba_game()])
    monkeypatch.setattr(bp, "_projections", lambda s, g: {})
    monkeypatch.delenv("SYNDICATE_GAME_PAGE", raising=False)
    assert app.test_client().get("/game/nba/401000001").status_code == 404
    monkeypatch.setenv("SYNDICATE_GAME_PAGE", "on")
    r = app.test_client().get("/game/nba/401000001")
    assert r.status_code == 200 and b"Fanatics" in r.data


def test_slate_board_writer_carries_tv_situation_and_plays():
    import importlib.util

    spec = importlib.util.spec_from_file_location("wsb", Path(__file__).resolve().parents[1] / "scripts" / "write_slate_board.py")
    wsb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wsb)
    event = {"id": "9", "date": "2026-12-31T22:00:00Z", "status": {"period": 1, "displayClock": "4:56", "type": {"state": "in", "shortDetail": "Q1 4:56"}},
             "competitions": [{"broadcasts": [{"names": ["ESPN"]}], "situation": {"possession": "158", "downDistanceText": "1st & 10 at the 50", "isRedZone": False},
                               "competitors": [{"homeAway": "home", "score": "3", "team": {"id": "158", "displayName": "Nebraska Cornhuskers"}},
                                               {"homeAway": "away", "score": "7", "team": {"id": "57", "displayName": "Florida Gators"}}]}]}
    calls = []

    def fetch(url):
        calls.append(url)
        if "summary" in url:
            return {"plays": [{"text": "TD", "scoringPlay": True, "awayScore": 7, "homeScore": 0, "period": {"number": 1}, "clock": {"displayValue": "9:00"}, "type": {"text": "Touchdown"}}]}
        return {"events": [event]}

    games = wsb.espn_games(["football/college-football"], ["20261231"], fetch)
    assert games[0]["tv"] == ["ESPN"] and games[0]["situation"]["possession_team"] == "Nebraska Cornhuskers"
    assert wsb.add_plays(games, fetch) == 1 and games[0]["plays"][0]["scoring"] is True
    assert any("summary?event=9" in u for u in calls)
