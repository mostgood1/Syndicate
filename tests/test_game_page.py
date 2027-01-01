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
    assert facts[0].startswith("NFL rates; we have no college drive data yet.") and "past drives" in facts[0] and "Nebraska 12" in facts[1] and "line 51.5" in facts[1]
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
    assert r["lead"][0].startswith("No clear sport reason") and r["lead"][1] == "On the season, x." and "Pace 1 vs 2." not in r["lead"]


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
    assert "Our total" not in live_no_chip["read"][0]["body"] and "Our margin" not in live_no_chip["read"][0]["body"]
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
    out = bp._espn_codes(chip, {"away_code": "FLA", "home_code": "NEB"}, "ncaaf")
    assert out["away"]["abbr"] == "FLA" and out["away"]["name"] == "Florida"
    assert bp._espn_codes(chip, {"away_code": "X"}, "nba") is chip


def test_board_is_written_before_extras_and_extras_never_break_it(tmp_path):
    import importlib.util, json, time
    spec = importlib.util.spec_from_file_location("wsb2", "scripts/write_slate_board.py"); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
    sb = {"events": []}
    calls = {"n": 0}

    def fetch(url, timeout=None):
        calls["n"] += 1
        if "standings" in url or "news" in url or "summary" in url:
            raise OSError("espn down")
        return sb
    done = w.one_pass(tmp_path, ["nba"], now=time.time(), fetch=fetch)
    assert "nba" in done and (tmp_path / "scenario" / "slate_board_nba.json").exists()
    # a parser blowing up inside an extra is skipped, the board file stays
    rows = [{"id": "1", "state": "in", "espn_path": "basketball/nba", "home_id": "1", "away_id": "2"}]
    assert w.enrich(rows, lambda url, timeout=None: (_ for _ in ()).throw(ValueError("bad json"))) is False
    # budget spent: no further calls
    n0 = calls["n"]
    assert w.enrich(rows, fetch, budget_s=0) is False and calls["n"] == n0


def test_every_feed_timing_out_keeps_all_boards_on_time_and_cools_down(tmp_path):
    import importlib.util, json, time
    spec = importlib.util.spec_from_file_location("wsb3", "scripts/write_slate_board.py"); w = importlib.util.module_from_spec(spec); spec.loader.exec_module(w)
    import types
    w.time = types.SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic, time=time.time)   # the existing 0.6 s spacing between scoreboard calls is not under test
    w.EXTRA_BUDGET_S = 1.0
    ev = {"events": [{"id": "9", "date": "2027-01-01T00:00Z", "status": {"type": {"state": "in", "shortDetail": "Q1"}, "period": 1, "displayClock": "5:00"},
                      "competitions": [{"competitors": [{"homeAway": "home", "team": {"id": "1", "displayName": "H", "abbreviation": "H"}, "score": "1"},
                                                         {"homeAway": "away", "team": {"id": "2", "displayName": "A", "abbreviation": "A"}, "score": "2"}]}]}]}
    seen = {"extras": 0}

    def fetch(url, timeout=None):
        if "scoreboard" in url:
            return ev
        seen["extras"] += 1
        time.sleep(0.3)
        raise TimeoutError("espn slow")
    sports = ["nba", "nhl", "ncaaf", "nfl"]
    t0 = time.monotonic()
    done = w.one_pass(tmp_path, sports, now=time.time(), fetch=fetch)
    took = time.monotonic() - t0
    assert set(done) == set(sports) and all((tmp_path / "scenario" / f"slate_board_{s}.json").exists() for s in sports)
    assert took < 2.5, took                      # one shared 1 s budget (plus the call in flight), not 1 s per sport
    for _ in range(6):
        w.one_pass(tmp_path, sports, now=time.time(), fetch=fetch)
    n = seen["extras"]
    w.one_pass(tmp_path, sports, now=time.time(), fetch=fetch)
    assert seen["extras"] == n                   # after repeated failures ESPN is left alone for a while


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
