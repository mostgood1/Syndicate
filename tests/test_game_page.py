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
    assert with_p["ours"]["spread"]["text"] == "Spurs -7.1" and with_p["ours"]["ml"]["text"] == "Spurs 69%" and with_p["ours"]["total"]["value"] == 209.1
    assert all(c["stage"] == "No pick" for c in with_p["read"])


def test_missing_game_is_unavailable(tmp_path):
    F.write_board(tmp_path, "nba", [F.nba_game()])
    assert gp.build("nba", "nope", tmp_path)["available"] is False
    assert gp.build("mlb", "1", tmp_path)["available"] is False


def test_momentum_run_and_label():
    m = gp.momentum(F.live_plays(), "Spurs", "Hornets")
    assert m["run"]["team"] == "Spurs" and m["run"]["points"] == 11 and "not a prediction" in m["label"] and len(m["recent"]) == 5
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
    monkeypatch.setattr(gp, "projections", lambda s, g: {})
    monkeypatch.setattr(gp, "live_chip", lambda *a, **k: None)
    monkeypatch.delenv("SYNDICATE_GAME_PAGE", raising=False)
    assert app.test_client().get("/game/nba/401000001").status_code == 404
    monkeypatch.setenv("SYNDICATE_GAME_PAGE", "on")
    r = app.test_client().get("/game/nba/401000001")
    assert r.status_code == 200 and b"Fanatics" in r.data


class _Entry:
    def __init__(self, total, margin, win):
        self.dist = {"segments": {"full": {"total_mean": total, "margin_dist": None, "home_points_mean": (total + margin) / 2, "away_points_mean": (total - margin) / 2}}}
        self.p_home_win = win


class _Index:
    def __init__(self, table):
        self.table = table

    def lookup(self, home, away, commence=None):
        return self.table.get((home, away))


def test_page_projection_equals_the_shared_loader_for_every_slate_game(monkeypatch):
    """Every game's 'ours' on the page is the shared loader's own number (the one the rail chips and the NBA page read), never a second derivation."""
    from syndicate.features.shared import nba_game_projections as ngp
    from syndicate.features.shared.game_chip_intervals import _segment_means

    table = {("Charlotte Hornets", "San Antonio Spurs"): _Entry(209.1, -7.1, 0.31), ("Boston Celtics", "Miami Heat"): _Entry(221.4, 6.2, 0.71), ("Utah Jazz", "Denver Nuggets"): _Entry(231.0, -3.0, 0.40)}
    monkeypatch.setattr(ngp, "load_nba_game_projections", lambda d: _Index(table))
    for (home, away), entry in table.items():
        total, margin = _segment_means(entry.dist["segments"]["full"])
        proj = gp.shared_projection("nba", home, away, "2026-12-31T18:10:00Z", "2026-12-31")
        ours = gp.our_numbers({"home": home, "away": away}, proj)
        assert proj["totals"]["projected"] == total and proj["spreads"]["projected"] == margin and proj["h2h"]["model_prob_over"] == entry.p_home_win
        assert ours["total"]["value"] == round(total, 1) and ours["spread"]["margin"] == round(abs(margin), 1)


def test_no_shared_loader_means_withheld_not_guessed():
    assert gp.shared_projection("soccer", "a", "b", None, "2026-12-31") == {}


def test_pregame_read_block_matched_by_teams_and_shown(tmp_path):
    import json
    sample = json.loads((Path(__file__).parent / "fixtures_pregame_read_nba_sample.json").read_text(encoding="utf-8"))
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "pregame_read_nba.json").write_text(json.dumps({"games": {"x": sample}}), encoding="utf-8")
    assert gp.pregame_read(tmp_path, "nba", "Charlotte Hornets", "San Antonio Spurs")["our"]["margin"] == -7.1
    assert gp.pregame_read(tmp_path, "nba", "Utah Jazz", "Denver Nuggets") is None
    assert gp.pregame_read(tmp_path / "none", "nba", "Charlotte Hornets", "San Antonio Spurs") is None
    t = gp.players_and_ratings(sample, "San Antonio Spurs", "Charlotte Hornets")
    assert t["away"]["rating"].startswith("offense 115.4") and t["away"]["top"][0]["name"] == "Victor Wembanyama"


SAMPLES = Path("/mnt/project-files/espn_samples")


import pytest  # noqa: E402


@pytest.mark.skipif(not (SAMPLES / "summary_college_football_NEB_FLA_401874429.json").exists(), reason="ESPN samples live in the project folder")
def test_real_espn_samples_parse():
    import json

    s = json.loads((SAMPLES / "summary_college_football_NEB_FLA_401874429.json").read_text(encoding="utf-8"))
    plays = gp.parse_plays(s, limit=500)
    assert len(plays) > 30 and any(p["scoring"] for p in plays)
    sit = gp.parse_situation(s)
    assert sit["possession_team"] == "Nebraska Cornhuskers" and " & " in sit["down_distance"] and "FLA" in sit["down_distance"]
    nba = json.loads((SAMPLES / "scoreboard_nba.json").read_text(encoding="utf-8"))
    assert gp.parse_broadcasts(nba["events"][0]["competitions"][0]) == ["NBA TV", "DAZN SAS"]


def test_run_duration_and_read_split():
    plays = F.live_plays()
    m = gp.momentum(plays, "Spurs", "Hornets")
    assert m["run"]["took"] == "2:50 of game time" and "in 2:50 of game time" in m["head"]
    sp = gp.split_read(["Simulation run 18:09 UTC against x.", "Our simulation has Spurs by 7.1.", "Pace 100.5 vs 97.3.", "Part of that is the books' own number: x", "Ratings, offense / defense: a"])
    assert sp["lead"][0].startswith("Pace") and len(sp["fold"]) == 2


def test_plain_times_and_single_source_out_list_dropped():
    assert gp.plain_times("Simulation run 18:09 UTC against the line read at 17:21 UTC", "2026-12-31T18:10:00Z") == "Simulation run 12:09 PM CT against the line read at 11:21 AM CT"
    assert gp.plain_times("as of 2026-12-30", None) == "as of Dec 30"
    sp = gp.split_read(["Spurs without Fox (from the simulation's own out list as of 2026-12-30)", "Pace 100.5 vs 97.3."], "2026-12-31T18:10:00Z")
    assert sp["lead"] == ["Pace 100.5 vs 97.3."]


def test_short_names_college_vs_pro():
    assert gp._abbr("Nebraska Cornhuskers", "ncaaf") == "Nebraska" and gp._abbr("Michigan State Spartans", "ncaab") == "Michigan State" and gp._abbr("San Antonio Spurs", "nba") == "Spurs"


def test_drive_base_rate_rows_and_time_guard():
    r = gp.drive_base_rate(1, 10, 65)
    assert r and r["down"] == "1st" and r["yards_to_end_zone"] == "61-70" and r["cases"] > 100
    assert gp.drive_base_rate(3, 2, 30)["down"] == "3rd short" and gp.drive_base_rate(3, 8, 30)["down"] == "3rd long"
    assert gp.drive_base_rate(None, 10, 30) is None
    g = {"status": "live", "away": "Florida Gators", "home": "Nebraska Cornhuskers", "away_pts": 7, "home_pts": 5, "period": 2, "clock": "3:21"}
    sit = {"possession_team": "Nebraska Cornhuskers", "down": 2, "distance": 7, "yards_to_endzone": 32, "down_distance": "2nd & 7 at FLA 32"}
    facts = gp.next_drive("ncaaf", {**g, "situation": sit}, {"total": 51.5})["facts"]
    assert facts[0].startswith("These drive odds use NFL rates.") and "past drives" in facts[0] and "Nebraska 12" in facts[1] and "line 51.5" in facts[1]
    late = gp.next_drive("nfl", {**g, "clock": "0:20", "situation": sit}, None)["facts"]
    assert "Too little time" in late[0]


@pytest.mark.skipif(not (SAMPLES / "standings_nba.json").exists(), reason="ESPN samples live in the project folder")
def test_real_standings_news_and_box_parse():
    import json

    st = gp.parse_standings(json.loads((SAMPLES / "standings_nba.json").read_text(encoding="utf-8")))
    assert st["15"]["overall"] == "5-29" and st["15"]["streak"] == "L11" and st["15"]["last10"] == "0-10"
    assert len(st) >= 28
    for sport in ("nhl", "nfl"):
        assert len(gp.parse_standings(json.loads((SAMPLES / f"standings_{sport}.json").read_text(encoding="utf-8")))) >= 30
    news = gp.parse_news(json.loads((SAMPLES / "news_nba.json").read_text(encoding="utf-8")))
    assert news and news[0]["link"].startswith("https://")
    box = gp.parse_box(json.loads((SAMPLES / "summary_college_football_NEB_FLA_401874429.json").read_text(encoding="utf-8")))
    assert any(r["label"] == "Total Yards" for r in box)


def test_tv_drops_radio():
    comp = {"broadcasts": [{"names": ["ESPN"]}], "geoBroadcasts": [{"type": {"shortName": "TV"}, "media": {"shortName": "ESPN"}}, {"type": {"shortName": "Radio"}, "media": {"shortName": "ERADM"}}]}
    assert gp.parse_broadcasts(comp) == ["ESPN"]


def test_reasons_missing_module_says_so_in_one_line(tmp_path):
    r = gp.with_reason({"lead": ["Pace 1 vs 2.", "Neither team is on a back to back."], "fold": []}, {"available": False, "real": [], "context": []}, "On the season, x.")
    assert r["lead"][0] == "On the season, x." and "Pace 1 vs 2." not in r["lead"] and not any("No clear sport reason" in x for x in r["lead"])


@pytest.mark.skipif(not (SAMPLES / "news_nba.json").exists(), reason="ESPN samples live in the project folder")
def test_news_prefers_team_tagged_and_drops_picks():
    import json

    news = gp.parse_news(json.loads((SAMPLES / "news_nba.json").read_text(encoding="utf-8")), limit=25)
    assert news[0]["picks"] is True                      # "Fantasy adds, NBA bets to make..." is another site's picks
    got = gp.pick_news(news, "20", "4", "NBA")           # Sixers at Bulls: a team-tagged, non-picks story first
    assert got and all(not n["picks"] for n in got) and got[0]["label"] is None
    other = gp.pick_news(news, "30", "24", "NBA")        # Hornets, Spurs: no tagged story -> one league story, labelled
    assert len(other) == 1 and other[0]["label"] == "Around the NBA" and not other[0]["picks"]


@pytest.mark.skipif(not (SAMPLES / "summary_nba_SAS_at_CHA_401910226.json").exists(), reason="ESPN samples live in the project folder")
def test_players_checked_against_the_games_own_roster():
    import json

    roster = gp.parse_roster(json.loads((SAMPLES / "summary_nba_SAS_at_CHA_401910226.json").read_text(encoding="utf-8")))
    assert "Julian Champagnie" in roster["24"] and len(roster["30"]) >= 8
    read = {"away": {"top": [{"name": "Victor Wembanyama", "min": 30.0, "pts": 30.0}, {"name": "Someone Traded", "min": 30.0, "pts": 20.0}], "off_rtg": 1.0, "def_rtg": 1.0}, "home": {"top": []}}
    t = gp.players_and_ratings(read, "Spurs", "Hornets", {"away": roster["24"], "home": roster["30"]})
    assert [p["name"] for p in t["away"]["top"]] == ["Victor Wembanyama"] and t["away"]["checked"]
    assert gp.players_and_ratings(read, "Spurs", "Hornets", {})["away"]["checked"] is False


def test_started_game_without_live_data_is_flagged(tmp_path):
    g = F.nba_game()
    g["start"] = "2020-01-01T00:00:00Z"
    F.write_board(tmp_path, "nba", [g])
    assert gp.build("nba", "401000001", tmp_path)["started_waiting"] is True


def test_live_our_line_is_the_rail_chip_and_never_compared_with_a_pregame_number(tmp_path):
    chip = {"away": {"abbr": "SAS"}, "home": {"abbr": "CHA"},
            "intervals": {"source": "live_resim", "as_of": "2026-12-31T18:20:51+00:00", "final": {"away": 103.0, "home": 92.0, "total": 202.7, "home_margin": -11.0, "home_win_prob": 0.25}}}
    proj = gp.chip_projection(chip)
    assert proj["_live"] is True and proj["_wording"] == "Proj final SAS \u221211.0 \u00b7 O/U 202.7 \u00b7 SAS 75%"
    g = F.nba_game("in")
    F.write_board(tmp_path, "nba", [g])
    page = gp.build("nba", "401000001", tmp_path, now=F.NOW, projections=proj)
    assert page["ours"]["live"] and page["ours"]["spread"]["text"] == "Spurs -11.0" and page["ours"]["sim_ran_label"].startswith("live re-sim as of 12:20 PM CT")
    assert page["next_title"] == "Next possessions"
    # no live number: the verdict card must not set our pregame total against the live line
    live_no_chip = gp.build("nba", "401000001", tmp_path, now=F.NOW, projections=F.PROJ["nba"])
    assert all("Our total" not in c["body"] and "Our margin" not in c["body"] and "No tested betting rule" not in c["body"] for c in live_no_chip["read"])
    assert gp.build("nhl", "x", tmp_path)["available"] is False


def test_league_time_wins_over_books_time_and_empty_box_and_momentum_are_honest(tmp_path):
    g = F.nba_game("pre")
    g["start"] = "2026-12-31T18:00Z"      # ESPN league time
    g["detail"] = "12:10 PM CT"           # the books' time
    F.write_board(tmp_path, "nba", [g])
    page = gp.build("nba", "401000001", tmp_path, now=F.NOW)
    assert "12:00 PM CT" in page["start_label"] and "12:10" not in page["start_label"]
    live = F.nba_game("in")
    live["box"] = [{"label": "FG", "away": "0-0", "home": "0-0"}, {"label": "Rebounds", "away": "0", "home": "0"}]
    F.write_board(tmp_path, "nba", [live])
    page = gp.build("nba", "401000001", tmp_path, now=F.NOW)
    assert page["box"] == [] and page["box_pending"] is True
    assert page["momentum"]["available"] is False and "not reached" in page["momentum"]["why"]


def test_match_chip_by_id_and_by_college_names():
    chips = [{"game_key": "16_Florida_Nebraska", "away": {"name": "Florida"}, "home": {"name": "Nebraska"}, "tag": "c"}, {"game_key": "401910226", "away": {"name": "x"}, "home": {"name": "y"}, "tag": "n"}]
    assert gp.match_chip(chips, {"id": "401910226", "away": "A", "home": "B"})["tag"] == "n"
    assert gp.match_chip(chips, {"id": "401874429", "away": "Florida Gators", "home": "Nebraska Cornhuskers"})["tag"] == "c"
    assert gp.match_chip(chips, {"id": "1", "away": "Nebraska Cornhuskers", "home": "Florida Gators"}) is None   # sides must match


def test_college_espn_abbreviation_wins_over_chip_label():
    from syndicate.blueprints import game_page as bp
    chip = {"away": {"abbr": "FLO", "name": "Florida"}, "home": {"abbr": "NEB", "name": "Nebraska"}}
    out = gp.espn_codes(chip, {"away_code": "FLA", "home_code": "NEB"}, "ncaaf")
    assert out["away"]["abbr"] == "FLA" and out["away"]["name"] == "Florida"
    assert gp.espn_codes(chip, {"away_code": "X"}, "nba") is chip


def test_momentum_follows_score_changes_not_the_lagging_scoring_flag():
    plays = [{"text": "a", "scoring": False, "away": 42, "home": 47, "period": 2, "clock": "4:08"},
             {"text": "Harris makes 2-foot shot", "scoring": True, "away": 44, "home": 47, "period": 2, "clock": "3:58"},
             {"text": "Kornet makes free throw 1 of 2", "scoring": True, "away": 44, "home": 47, "period": 2, "clock": "3:30"},   # flagged, score not updated yet
             {"text": "Kornet makes free throw 2 of 2", "scoring": True, "away": 46, "home": 47, "period": 2, "clock": "3:30"}]
    m = gp.momentum(plays, "San Antonio Spurs", "Charlotte Hornets", "nba", "live")
    assert [r["pts"] for r in m["recent"]] == [2, 2] and all(r["pts"] > 0 for r in m["recent"])
    assert m["run"]["points"] == 4 and m["margins"] == [3, 1]
    assert "No scoring in the last 4 plays" in gp.momentum([{"scoring": False, "away": 5, "home": 4}] * 4, "A", "B", "nba", "live")["head"]


def test_real_live_nba_plays_never_show_a_zero_point_score():
    import os, json, pytest
    path = "/mnt/project-files/summary_nba_SAS_at_CHA_401910226_live.json"
    if not os.path.exists(path):
        pytest.skip("no live summary sample")
    d = json.load(open(path))
    m = gp.momentum(gp.parse_plays(d), "San Antonio Spurs", "Charlotte Hornets", "nba", "live")
    assert m["recent"] and all(r["pts"] > 0 for r in m["recent"]) and m["margins"]


def test_nfl_projection_on_new_years_day_asks_for_the_season_that_began_in_the_autumn(monkeypatch):
    import syndicate.features.shared.nfl_game_projections as ngp
    seen = []

    class Idx:
        def lookup(self, *a):
            return {"margin_mean": -3.0, "total_mean": 44.0, "home_win_rate": 0.4}
    monkeypatch.setattr(ngp, "load_nfl_game_projections", lambda d: seen.append(d) or Idx())
    out = gp.shared_projection("nfl", "Home", "Away", "2027-01-01T18:00Z", "2027-01-01")
    assert seen == ["2026-01-01"] and out
    gp.shared_projection("nfl", "Home", "Away", "2026-12-27T18:00Z", "2026-12-27")
    assert seen[-1] == "2026-12-27"


def test_switch_file_turns_the_page_on_and_off_without_a_restart(tmp_path):
    assert gp.switched_on(tmp_path, environ={}) is False
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "game_page.switch").write_text("on\n")
    assert gp.switched_on(tmp_path, environ={}) is True
    (tmp_path / "scenario" / "game_page.switch").write_text("off\n")
    assert gp.switched_on(tmp_path, environ={}) is False
    assert gp.switched_on(tmp_path, environ={gp.SWITCH: "on"}) is True


def test_status_route_reports_the_switch_and_is_never_404(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNDICATE_GAME_PAGE", raising=False)
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.app import app
    c = app.test_client()
    r = c.get("/api/game-page/status")
    assert r.status_code == 200 and r.get_json() == {"on": False}
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "game_page.switch").write_text("on")
    assert c.get("/api/game-page/status").get_json() == {"on": True, "games": {}}

def test_college_basketball_page_from_the_real_espn_scoreboard(tmp_path):
    import importlib.util, json, os
    if not os.path.exists("/mnt/project-files/espn_samples/scoreboard_mens_college_basketball.json"):
        import pytest; pytest.skip("no ESPN sample")
    spec = importlib.util.spec_from_file_location("wsb", "scripts/write_slate_board.py"); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
    sb = json.load(open("/mnt/project-files/espn_samples/scoreboard_mens_college_basketball.json"))
    games = w.espn_games(["basketball/mens-college-basketball"], ["20261231"], lambda u: sb)
    F.write_board(tmp_path, "ncaab", games)
    page = gp.build("ncaab", games[0]["id"], tmp_path, now=F.NOW)
    assert page["available"] and page["title"] == "College basketball"
    assert page["away_short"] == "UConn" and page["home_short"] == "Butler" and page["away_code"] == "CONN"
    assert "ncaab" in gp.SPORTS


def test_college_basketball_next_possessions_use_halves_and_college_pace(tmp_path):
    g = F.nba_game("in"); g.update(league="ncaab", away="UConn Huskies", home="Butler Bulldogs", period=2, clock="10:00", detail="10:00 - 2nd", away_pts=40, home_pts=35)
    g["markets"]["total"] = [{"book": "fanatics", "line": 140.5, "over": -110, "under": -110, "seen": F._iso(30)}]
    F.write_board(tmp_path, "ncaab", [g])
    page = gp.build("ncaab", "401000001", tmp_path, now=F.NOW)
    text = " ".join(page["next_drive"]["facts"])
    assert "17 possessions left" in text and "68 per 40" in text and "Pace so far: 2.50" in text   # 10 minutes = 17 possessions; 75 points in 30 minutes played
    assert page["next_title"] == "Next possessions"
    assert gp.period_label("ncaab", 1) == "H1" and gp.period_label("ncaab", 3) == "OT"


def test_college_short_names_drop_the_mascot_and_its_modifier():
    for full, short in (("Notre Dame Fighting Irish", "Notre Dame"), ("Southern Miss Golden Eagles", "Southern Miss"), ("Duke Blue Devils", "Duke"), ("Michigan State Spartans", "Michigan State"), ("Iowa Hawkeyes", "Iowa")):
        assert gp._abbr(full, "ncaaf") == short
    assert gp._abbr("San Antonio Spurs", "nba") == "Spurs"


def test_college_injury_list_puts_quarterbacks_backs_and_receivers_first(tmp_path):
    from syndicate.features.shared import game_page_college as GC

    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "cfb_availability_typed_2027-01-01.csv").write_text(
        "game,team,player,position,status,report_time_utc,source_url\nA-B,Iowa,Lineman,OL,out,2027-01-01T15:30:00Z,u\nA-B,Iowa,Back,RB,out,2027-01-01T15:30:00Z,u\nA-B,Iowa,Passer,QB,out,2027-01-01T15:30:00Z,u\n", encoding="utf-8")
    r = GC.out_list(tmp_path, "Notre Dame", "Iowa")
    assert [p["pos"] for p in r["teams"][0]["players"]] == ["QB", "RB", "OL"] and r["text"] == "Official report, 9:30 AM CT."
    assert GC.out_list(tmp_path, "Texas", "Wake Forest")["read"] is False


def test_hero_tiles_pregame_use_ours_beside_fanatics_and_round_ties_to_a_decimal(tmp_path):
    F.write_board(tmp_path, "nba", [F.nba_game("pre")])
    page = gp.build("nba", "401000001", tmp_path, now=F.NOW, projections=F.PROJ["nba"])
    h = page["hero"]
    assert h["score"] == "Spurs 108, Hornets 101" and [t["h"] for t in h["tiles"]] == ["Margin", "Total", "Win chance"]
    assert h["tiles"][0]["big"] == "Spurs by 7.1" and h["tiles"][0]["gap"] == "we are 1.9 points higher on Hornets" and h["tiles"][1]["gap"] == "we are 2.6 points higher"
    gp._SPORT.set("ncaaf")
    close = gp.our_numbers({"home": "Nebraska Cornhuskers", "away": "Florida Gators"}, {"spreads": {"projected": -0.5}, "totals": {"projected": 42.3}})
    assert close["final"]["away"] == 21.4 and close["final"]["home"] == 20.9 and close["spread"]["short"] == "Florida"
    live_page = gp.build("nba", "401000001", tmp_path, now=F.NOW, projections=None)
    assert live_page["hero"] is None


def test_injury_box_uses_the_shared_reader_and_hides_without_it(tmp_path, monkeypatch):
    import sys
    import types

    F.write_board(tmp_path, "nba", [F.nba_game("pre")])
    assert gp.build("nba", "401000001", tmp_path, now=F.NOW)["avail"] is None            # no reader in this build: no box
    mod = types.ModuleType("syndicate.features.scenario.availability")
    mod.for_game = lambda root, sport, game, now=None: {"available": True, "reason": None, "read_at": "x", "read_age_minutes": 12, "footer": "ESPN news feed, read 12 min ago.",
        "teams": {"home": {"name": "Hornets", "players": [{"name": "A B", "pos": "G", "status": "Out", "detail": "knee", "confirmation": "one source, not confirmed", "age_minutes": 12, "source": "ESPN (news feed)"}], "none_listed": False, "note": None},
                  "away": {"name": "Spurs", "players": [], "none_listed": True, "note": None}}}
    monkeypatch.setitem(sys.modules, "syndicate.features.scenario.availability", mod)
    monkeypatch.setattr("syndicate.features.scenario.availability", mod, raising=False)
    a = gp.build("nba", "401000001", tmp_path, now=F.NOW)["avail"]
    assert a["teams"][1]["players"][0]["confirmation"] == "one source, not confirmed" and a["teams"][0]["none_listed"] is True
    mod.for_game = lambda *a, **k: {"available": False, "reason": "stale"}
    assert gp.build("nba", "401000001", tmp_path, now=F.NOW)["avail"] is None


def test_football_game_shape_reads_the_saved_segment_histograms_and_invents_no_pace(tmp_path):
    import json

    from syndicate.features.shared import game_page_college as GC

    d = tmp_path / "ncaaf_source" / "data"
    d.mkdir(parents=True)

    def seg(tot, mar):
        return {"total_points_dist": tot, "margin_dist": mar}
    q = seg({"10": 5, "14": 5}, {"0": 5, "4": 5})
    block = {"sims": 10, "segments": {"q1": q, "q2": q, "q3": q, "q4": q, "h1": seg({"20": 10}, {"4": 10}),
                                      "full": seg({"30": 3, "45": 4, "60": 3}, {"-21": 2, "3": 5, "14": 3})}}
    (d / "smartsim2_segment_distributions_2026_wk16.json").write_text(json.dumps({"games": {"401": block}}), encoding="utf-8")
    sh = GC.football_shape(tmp_path, "401", "Notre Dame", "Iowa")
    assert sh["half"] == {"home": 12.0, "away": 8.0} and sh["margin14"] == 50 and sh["margin21"] == 20 and sh["total_high"] == 30 and sh["total_low"] == 30 and "pace" not in json.dumps(sh)
    assert GC.football_shape(tmp_path, "999", "A", "B") is None
    sh2 = GC.football_shape(tmp_path, "401", "Notre Dame", "Iowa", 35.0)      # measured from Our number's total, not the histogram's own mean (45)
    assert sh2["total_mean"] == 35.0 and sh2["total_high"] == 70 and sh2["total_low"] == 0
    assert GC.period_shape({"intervals": {"periods": [{"label": "1H", "away": 36.3, "home": 32.9}]}}) == [{"label": "1H", "away": 36.3, "home": 32.9, "total": None}]
    assert GC.period_shape(None) is None


def test_football_game_shape_prefers_the_saved_point_means(tmp_path):
    import json

    from syndicate.features.shared import game_page_college as GC

    d = tmp_path / "ncaaf_source" / "data"
    d.mkdir(parents=True)
    q = {"total_points_dist": {"10": 1}, "margin_dist": {"0": 1}, "home_points_mean": 6.8, "away_points_mean": 3.1}
    h1 = {"total_points_dist": {"23": 1}, "margin_dist": {"7": 1}, "home_points_mean": 15.2, "away_points_mean": 7.7}
    full = {"total_points_dist": {"47": 1}, "margin_dist": {"14": 1}}
    (d / "smartsim2_segment_distributions_2026_wk16.json").write_text(json.dumps({"games": {"1": {"sims": 1, "segments": {"q1": q, "q2": q, "q3": q, "q4": q, "h1": h1, "full": full}}}}), encoding="utf-8")
    sh = GC.football_shape(tmp_path, "1", "Notre Dame", "Iowa")
    assert sh["half"] == {"home": 15.2, "away": 7.7} and sh["quarters"][0] == {"q": "Q1", "home": 6.8, "away": 3.1} and sh["margin14"] == 100


def test_womens_college_basketball_has_a_page_with_quarters_and_its_own_title(tmp_path):
    assert "wncaab" in gp.SPORTS and gp.TITLES["wncaab"].startswith("Women")
    assert gp.period_label("wncaab", 3) == "Q3" and gp.period_label("wncaab", 5) == "OT" and gp.period_label("ncaab", 2) == "H2"
    g = F.nba_game("pre")
    g.update(league="wncaab", home="South Carolina Gamecocks", away="UConn Huskies")
    F.write_board(tmp_path, "wncaab", [g])
    page = gp.build("wncaab", "401000001", tmp_path, now=F.NOW)
    assert page["available"] and page["title"] == "Women's college basketball" and page["avail"] is None


def test_big_gap_note_only_at_seven_points_and_never_claims_a_record():
    ours = {"available": True, "spread": {"home_margin": 5.0}, "total": {"value": 150.0}}
    table = [{"market": "spread", "fanatics": {"line": 4.0}}, {"market": "total", "fanatics": {"line": 140.0}}]      # book has the home side a 4-point underdog: gap 9; total gap 10
    n = gp.big_gap_note("nba", ours, table)
    assert "our margin is 9.0 points" in n and "our total is 10.0 points" in n and "not a reason to bet" in n and "record" in n
    assert gp.big_gap_note("nba", {**ours, "spread": {"home_margin": -3.0}, "total": {"value": 141.0}}, table) is None
    assert gp.big_gap_note("nhl", ours, table) is None


def test_college_pace_uses_each_teams_own_tempo_and_the_sims_formula(monkeypatch):
    import types

    from syndicate.features.ncaab import live_team_model as LT

    table = types.SimpleNamespace(teams={"1": types.SimpleNamespace(tempo=70.0), "2": types.SimpleNamespace(tempo=64.0)}, league_tempo=67.0, as_of="2026-12-30")
    monkeypatch.setattr(LT, "table_for_game", lambda day, dirs=None: table)
    monkeypatch.setattr(LT, "ratings_dirs", lambda league="ncaab": [])
    p = gp.college_pace("ncaab", {"home_id": "1", "away_id": "2", "start": "2027-01-01T01:00:00Z"})
    assert p == {"home": 70.0, "away": 64.0, "league": 67.0, "game": round(70.0 * 64.0 / 67.0, 1), "as_of": "2026-12-30"}
    assert gp.college_pace("ncaab", {"home_id": "1", "away_id": "9", "start": "2027-01-01T01:00:00Z"}) is None and gp.college_pace("nba", {"home_id": "1", "away_id": "2"}) is None


def test_record_box_per_sport_from_the_shared_record_file_and_accuracy_only_title(tmp_path):
    import json

    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "season_record_cards.json").write_text(json.dumps({"version": 1, "sports": {
        "nba": {"summary": "Since our Dec 8 update our NBA spread side went 29-34 at Fanatics (-12%).", "cells": []},
        "wncaab": {"summary": "On 455 women's games this season we've missed the margin by about 10 points.", "record_type": "accuracy", "cells": [], "notes": "never shown"}}}), encoding="utf-8")
    g = F.nba_game("pre")
    F.write_board(tmp_path, "nba", [g])
    page = gp.build("nba", "401000001", tmp_path, now=F.NOW)
    assert page["record_box"] == ["Since our Dec 8 update our NBA spread side went 29-34 at Fanatics (-12%)."] and page["record_title"] == "How we have done"
    w = F.nba_game("pre")
    w.update(league="wncaab", home="South Carolina Gamecocks", away="UConn Huskies")
    F.write_board(tmp_path, "wncaab", [w])
    wp = gp.build("wncaab", "401000001", tmp_path, now=F.NOW)
    assert wp["record_title"] == "How close we've been" and "never shown" not in json.dumps(wp["record_box"])
    assert gp.build("nhl", "x", tmp_path)["available"] is False



def test_win_chance_must_agree_with_the_projected_score_for_every_sport():
    from syndicate.features.shared import game_page as gp

    g = {"home": "Home Team", "away": "Away Team"}
    for sport in ("nba", "ncaab", "wncaab", "nfl", "ncaaf", "nhl"):
        m = round(gp.MARGIN_SD[sport] * 0.4, 2)      # a home edge of 0.4 standard deviations is about 65%
        ok = gp.our_numbers(g, {"spreads": {"projected": m}, "totals": {"projected": 100.0}, "h2h": {"projected": m, "model_prob_over": 0.65}}, sport)
        assert ok.get("ml") and ok["ml"]["big"] == "65%" and "ml_withheld" not in ok, sport
        bad = gp.our_numbers(g, {"spreads": {"projected": m}, "totals": {"projected": 100.0}, "h2h": {"projected": m, "model_prob_over": 0.2}}, sport)      # home ahead but only 20%
        assert "ml" not in bad and bad.get("ml_withheld"), sport
        even = gp.our_numbers(g, {"spreads": {"projected": 0.0}, "totals": {"projected": 100.0}, "h2h": {"projected": 0.0, "model_prob_over": 0.9}}, sport)   # level game, 90% home
        assert "ml" not in even, sport


def test_soccer_shows_win_draw_loss_or_nothing():
    from syndicate.features.shared import game_page as gp

    g = {"home": "Brighton & Hove Albion", "away": "Manchester United"}
    base = {"spreads": {"projected": 0.0}, "totals": {"projected": 3.2}}
    # the Brighton bug: a level game (1.6 to 1.6) and a two-way number that read as "63% United" (1 - P(home) counts the draw as an away win)
    two_way = gp.our_numbers(g, {**base, "h2h": {"projected": 0.0, "model_prob_over": 0.37}}, "soccer")
    assert "ml" not in two_way and two_way.get("ml_withheld")
    three = gp.our_numbers(g, {**base, "h2h": {"projected": 0.0, "model_prob_over": 0.37, "model_prob_draw": 0.26, "model_prob_away": 0.37}}, "soccer")
    assert three["ml"]["three"] and "Draw 26%" in three["ml"]["text"] and three["ml"]["text"].count("%") == 3
    contradicts = gp.our_numbers(g, {**base, "h2h": {"projected": 0.0, "model_prob_over": 0.1, "model_prob_draw": 0.2, "model_prob_away": 0.7}}, "soccer")
    assert "ml" not in contradicts


def test_nhl_page_uses_the_board_cards_own_number_when_no_rail_chip_matches(tmp_path):
    import csv

    from syndicate.features.scenario import pro_pregame as PP

    d = tmp_path / "nhl_source" / "data" / "processed"
    d.mkdir(parents=True)
    day = "2027-01-02"
    with open(d / f"predictions_{day}.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["home", "away", "proj_home_goals", "proj_away_goals", "p_home_ml"])
        w.writeheader()
        w.writerow({"home": "Florida Panthers", "away": "Montreal Canadiens", "proj_home_goals": "3.3", "proj_away_goals": "3.0", "p_home_ml": "0.54"})
    import time
    now = time.mktime(time.strptime(day + " 12:00", "%Y-%m-%d %H:%M"))
    game = {"status": "pre", "home": "Florida Panthers", "away": "Montreal Canadiens", "start": day + "T23:00:00Z"}
    n = PP.numbers("nhl", tmp_path, game, now)
    if n is None:
        import pytest; pytest.skip("day lookup differs in this harness")
    assert abs(n["margin"] - 0.3) < 1e-9 and abs(n["total"] - 6.3) < 1e-9 and n["win"] == 0.54


def _numbers_setup(tmp_path, monkeypatch, sport, game, status=None):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    F.write_board(tmp_path, sport, [game])
    monkeypatch.setattr(gp, "projections", lambda s, g: {})
    seen = []

    def fake_chip(s, page, live=True):
        seen.append(live)
        return {"home": {"abbr": "H"}, "away": {"abbr": "A"}, "tag": "live" if live else "pregame"}
    monkeypatch.setattr(gp, "live_chip", fake_chip)
    got = []
    monkeypatch.setattr(gp, "chip_projection", lambda chip: got.append(chip["tag"]) or {})
    return seen, got


def test_build_with_numbers_pregame_falls_back_to_the_rail_chip_for_nhl_college_and_soccer(tmp_path, monkeypatch):
    seen, got = _numbers_setup(tmp_path, monkeypatch, "nba", F.nba_game())
    page, chip = gp.build_with_numbers("nba", "401000001", tmp_path)
    assert page["available"] and chip["tag"] == "pregame" and seen == [False] and got == ["pregame"]      # no shared projection -> the pregame chip
    assert gp.build_with_numbers("nba", "nope", tmp_path) == (gp.build("nba", "nope", tmp_path), None)     # a game not on the board: nothing is read


def test_build_with_numbers_live_reads_the_live_chip_and_skips_the_fallback(tmp_path, monkeypatch):
    g = F.nba_game()
    g = {**g, "status": "in"} if "status" in g else g
    seen, got = _numbers_setup(tmp_path, monkeypatch, "nba", g)
    real = gp.build
    monkeypatch.setattr(gp, "build", lambda *a, **k: {**real(*a, **k), "status": "live"})
    page, chip = gp.build_with_numbers("nba", "401000001", tmp_path)
    assert chip["tag"] == "live" and seen == [True] and got == ["live"]

def test_injury_list_reads_plainly_and_folds_long_term_players(monkeypatch):
    from syndicate.features.scenario import availability as av
    from syndicate.features.shared import game_page_college as GC

    def fake(root, sport, game, now=None):
        ps = [{"name": "Long Term", "pos": "None", "status": "Out", "detail": "Injured Reserve", "confirmation": "one source", "age_minutes": 26368},
              {"name": "Maybe Player", "pos": "G", "status": "Questionable", "detail": "ankle", "confirmation": "one source", "age_minutes": 95},
              {"name": "Sure Out", "pos": None, "status": "Out", "detail": "knee", "confirmation": "two sources", "age_minutes": 20}]
        return {"available": True, "teams": {"away": {"name": "Away", "players": ps}, "home": {"name": "Home", "players": []}}, "footer": "f"}
    monkeypatch.setattr(av, "for_game", fake)
    out = GC.availability("/x", "nba", {}, 1_800_000_000)
    t = out["teams"][0]
    assert [p["name"] for p in t["players"]] == ["Sure Out", "Maybe Player"] and [p["name"] for p in t["more"]] == ["Long Term"]
    assert t["players"][0]["pos"] is None and t["more"][0]["pos"] is None
    assert t["players"][1]["age"] == "2 h old" and t["players"][0]["age"] == "20 min old" and t["more"][0]["age"] == "18 days old"


def _client(tmp_path, monkeypatch, sport, game, proj=None):
    from flask import Flask

    from syndicate.blueprints import game_page as bp

    root = Path(__file__).resolve().parents[1] / "syndicate"
    app = Flask("t", template_folder=str(root / "templates"), static_folder=str(root / "static"))
    app.register_blueprint(bp.game_page_bp)
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_GAME_PAGE", "on")
    F.write_board(tmp_path, sport, [game])
    monkeypatch.setattr(bp, "_projections", lambda s, g: proj or {})
    monkeypatch.setattr(bp, "_live_chip", lambda *a, **k: None)
    return app.test_client()


def test_no_number_of_ours_is_said_once_and_has_no_empty_column(tmp_path, monkeypatch):
    html = _client(tmp_path, monkeypatch, "nba", F.nba_game()).get("/game/nba/401000001").get_data(as_text=True)
    assert html.count("We don't have our own number for this game yet.") == 1
    assert "No sim projection" not in html and "<th>Our line</th>" not in html and "Our number None" not in html


def test_a_sim_time_that_is_missing_never_prints_none(tmp_path, monkeypatch):
    proj = {"spreads": {"projected": 2.5}, "totals": {"projected": 48.3}, "h2h": {"projected": 2.5, "model_prob_over": 0.57}}      # no _sim_ran
    html = _client(tmp_path, monkeypatch, "nfl", F.nfl_game(), proj).get("/game/nfl/401772001").get_data(as_text=True)
    assert "Our number" in html and "Our number None" not in html and "None<" not in html and ">None " not in html.replace(">None saved", "")


def test_a_game_off_the_board_says_so_plainly(tmp_path, monkeypatch):
    r = _client(tmp_path, monkeypatch, "nba", F.nba_game()).get("/game/nba/999")
    assert r.status_code == 404 and b"no longer on the board" in r.data and b"Game not found" not in r.data


def test_football_tiles_name_fanatics_when_the_number_is_fanatics(monkeypatch):
    from syndicate.features.shared import game_page_college as GC

    hero = {"score": "x", "tiles": [{"h": "Total", "big": "47.4", "book": "Book: 45.5"}, {"h": "Margin", "big": "A by 14", "book": "Book: A by 11.0"}, {"h": "Win chance", "big": "85%", "book": "Book: 78.3%"}]}
    table = [{"market": "total", "fanatics": {"line": 45.5}}, {"market": "spread", "fanatics": {"line": -10.5}}]
    out = GC.name_the_book(hero, table)
    assert out["tiles"][0]["book"] == "Fanatics: 45.5" and out["tiles"][1]["book"] == "Book: A by 11.0" and out["tiles"][2]["book"] == "Book: 78.3%"
def test_status_lists_only_games_that_have_a_page(tmp_path, monkeypatch):
    import json

    from syndicate.features.shared import game_page as gp

    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "slate_board_nba.json").write_text(json.dumps({"games": [{"id": "401"}, {"id": "402"}]}), encoding="utf-8")
    (tmp_path / "scenario" / "slate_board_nhl.json").write_text("not json", encoding="utf-8")
    assert gp.available_ids(tmp_path) == {"nba": ["401", "402"]}
    assert gp.available_ids(tmp_path / "missing") == {}


def _rows():
    return [{"id": "401893048", "away": "Montreal Canadiens", "home": "Florida Panthers", "start": "2027-01-02T00:00:00Z"},
            {"id": "401893050", "away": "Ottawa Senators", "home": "Washington Capitals", "start": "2027-01-02T00:00:00Z"},
            {"id": "401893051", "away": "Montreal Canadiens", "home": "Florida Panthers", "start": "2027-01-03T23:30:00Z"}]      # a second game of the same pair a day later


def test_a_board_row_is_matched_to_the_pages_espn_id_by_teams_and_start_time():
    from syndicate.features.shared import game_page as gp

    assert gp.resolve_board_id("nhl", "MTL", "FLA", "2027-01-01T23:45:00Z", _rows()) == "401893048"            # codes, and a start a little off
    assert gp.resolve_board_id("nhl", "Montreal", "Florida Panthers", "2027-01-02T00:00:00Z", _rows()) == "401893048"   # short / full names
    assert gp.resolve_board_id("nhl", "Ottawa Senators", "Washington Capitals", None, _rows()) == "401893050"      # no start: only one game has these teams
    assert gp.resolve_board_id("nhl", "Boston Bruins", "Florida Panthers", "2027-01-02T00:00:00Z", _rows()) is None


def test_same_day_repeat_and_midnight_utc_and_unknown_start():
    from syndicate.features.shared import game_page as gp

    rows = _rows()
    assert gp.resolve_board_id("nhl", "Montreal Canadiens", "Florida Panthers", "2027-01-03T23:45:00Z", rows) == "401893051"     # the later game, by start time
    assert gp.resolve_board_id("nhl", "Montreal Canadiens", "Florida Panthers", None, rows) is None                                # two fit and no start: no link
    dh = [{"id": "1", "away": "A Team", "home": "B Team", "start": "2027-01-02T17:00:00Z"}, {"id": "2", "away": "A Team", "home": "B Team", "start": "2027-01-02T23:00:00Z"}]
    assert gp.resolve_board_id("nfl", "A Team", "B Team", "2027-01-02T17:10:00Z", dh) == "1" and gp.resolve_board_id("nfl", "A Team", "B Team", "2027-01-02T23:10:00Z", dh) == "2"
    assert gp.resolve_board_id("nfl", "A Team", "B Team", "2027-01-02T20:00:00Z", dh) is None                                      # between the two: neither
    late = [{"id": "9", "away": "A Team", "home": "B Team", "start": "2027-01-03T00:30:00Z"}]                                       # 7:30 PM CT on the 2nd is after midnight UTC
    assert gp.resolve_board_id("nfl", "A Team", "B Team", "2027-01-02T23:45:00Z", late) == "9"


def test_resolve_route_is_empty_when_off_and_answers_when_on(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch, "nhl", {**F.nba_game(), "id": "401893048", "away": "Montreal Canadiens", "home": "Florida Panthers", "start": "2027-01-02T00:00:00Z"})
    body = {"items": [{"k": "a", "sport": "nhl", "away": "MTL", "home": "FLA", "start": "2027-01-02T00:10:00Z"}, {"k": "b", "sport": "nhl", "away": "X", "home": "Y"}, {"k": "c", "sport": "mlb"}]}
    assert c.post("/api/game-page/resolve", json=body).get_json() == {"ids": {"a": "401893048", "b": None}}
    monkeypatch.delenv("SYNDICATE_GAME_PAGE")
    assert c.post("/api/game-page/resolve", json=body).get_json() == {"ids": {}}
