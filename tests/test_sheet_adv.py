"""row["adv"]: injuries, minutes, pace, defence vs position and player history (default off, display only)."""
import csv
import json
import subprocess
from pathlib import Path

from syndicate.features.shared import sheet_adv as sa

SLATE = "2026-12-31"


def _csv(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def _nba_root(tmp_path: Path, days=20, preseason=True) -> Path:
    proc = tmp_path / "nba_source" / "data" / "processed"
    head = ["date", "game_id", "gameId", "player_id", "player_name", "team_abbr", "pts", "reb", "ast", "threes", "stl", "blk",
            "tov", "pra", "pr", "pa", "ra", "min", "source"]
    for i in range(days):
        day = f"2026-12-{10 + i:02d}"
        rows = []
        for team, opp, star, pts in (("AAA", "BBB", "Ann Star", 10 + i), ("BBB", "AAA", "Bob Rival", 20)):
            gid = f"g{i}"
            rows.append([day, gid, gid, 1 if team == "AAA" else 2, star, team, pts, 4, 3, 1, 0, 0, 1, 0, 0, 0, 0, "30:00" if False else 30, "espn"])
            rows.append([day, gid, gid, 3 if team == "AAA" else 4, "Bench Guy" if team == "AAA" else "Bench Two", team, 2, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, "espn"])
        _csv(proc / f"recon_props_{day}.csv", head, rows)
    if preseason:
        _csv(proc / "recon_props_2026-10-05.csv", head, [["2026-10-05", "pre1", "pre1", 1, "Ann Star", "AAA", 99, 4, 3, 1, 0, 0, 1, 0, 0, 0, 0, 30, "espn"],
                                                         ["2026-10-05", "pre1", "pre1", 2, "Bob Rival", "BBB", 1, 4, 3, 1, 0, 0, 1, 0, 0, 0, 0, 30, "espn"]])
    # the slate day itself and a later day must never count
    _csv(proc / f"recon_props_{SLATE}.csv", head, [[SLATE, "gx", "gx", 1, "Ann Star", "AAA", 80, 4, 3, 1, 0, 0, 1, 0, 0, 0, 0, 30, "espn"]])
    _csv(proc / "rosters_2026-27.csv", ["PLAYER", "POSITION", "TEAM_ABBREVIATION", "TEAM_NAME"],
         [["Ann Star", "G", "AAA", "Alpha City Aces"], ["Bob Rival", "F-C", "BBB", "Beta Town Bees"],
          ["Bench Guy", "C", "AAA", "Alpha City Aces"], ["Bench Two", "C", "BBB", "Beta Town Bees"]])
    _csv(proc / "team_advanced_stats_2027_asof_20261230.csv", ["team", "games", "pace", "def_rtg", "off_rtg"],
         [["AAA", days, 101, 110, 115], ["BBB", days, 99, 118, 112]])
    _csv(tmp_path / "nba_source" / "data" / "raw" / "injuries.csv", ["team", "player", "status", "injury", "date", "source"],
         [["AAA", "Bench Guy", "OUT", "Out", "2026-12-20", ""],        # stale: older than yesterday
          ["AAA", "Bench Guy", "OUT", "Out", "2026-12-31", ""],        # latest row wins
          ["BBB", "Bob Rival", "OUT", "Out", "2026-12-25", ""]])       # stale
    return tmp_path


def _row(**kw):
    base = {"player": "Ann Star", "team": "Alpha City Aces", "opponent": "BBB", "market": "player_points", "line": 15.5,
            "side": "over", "pos": None, "injury": None}
    base.update(kw)
    return base


def test_off_by_default_on_by_env_or_by_a_data_file_read_each_time(tmp_path):
    assert sa.enabled({}, tmp_path) is False and sa.enabled({"SYNDICATE_SHEETS_ADV": "on"}, tmp_path) is True
    (tmp_path / "cheatsheets").mkdir()
    (tmp_path / "cheatsheets" / "adv_facts.json").write_text('{"on": true}')
    assert sa.enabled({}, tmp_path) is True
    (tmp_path / "cheatsheets" / "adv_facts.json").write_text('{"on": false}')
    assert sa.enabled({}, tmp_path) is False
    (tmp_path / "cheatsheets" / "adv_facts.json").write_text("not json")
    assert sa.enabled({}, tmp_path) is False


def test_history_uses_tonights_line_only_games_before_the_slate_and_no_preseason(tmp_path):
    rows = [_row()]
    sa.attach_nba(rows, SLATE, _nba_root(tmp_path))
    h = rows[0]["adv"]["history"]
    # newest first: Ann scored 10+i for i=19..0 -> 29, 28, ... ; L5 = 29..25, all over 15.5
    assert h["windows"]["L5"]["games"] == 5 and h["windows"]["L5"]["hits"] == 5
    assert h["windows"]["L5"]["average"] == 27.0
    assert h["windows"]["L20"]["games"] == 20 and h["windows"]["L20"]["hits"] == 14      # 16..29 beat 15.5
    assert h["through"] == "2026-12-29"                                               # the slate day (80) is not in
    assert h["saved_dates"]["first"] == "2026-12-10"                                     # preseason (99) is not in
    assert h["windows"]["L5"]["average_usage"] == 30


def test_a_game_the_player_did_not_play_is_left_out(tmp_path):
    root = _nba_root(tmp_path)
    path = root / "nba_source" / "data" / "processed" / "recon_props_2026-12-29.csv"
    text = path.read_text().replace(",30,espn", ",0,espn", 1)
    path.write_text(text)
    rows = [_row()]
    sa.attach_nba(rows, SLATE, root)
    assert rows[0]["adv"]["history"]["player_games_saved"] == 19


def test_vs_opponent_lists_meetings_and_marks_a_small_sample(tmp_path):
    rows = [_row()]
    sa.attach_nba(rows, SLATE, _nba_root(tmp_path, days=3))
    v = rows[0]["adv"]["history"]["vs_opp"]
    assert v["games"] == 3 and v["small_sample"] is True and v["meetings"][0]["date"] == "2026-12-12"
    assert v["meetings"][0]["same_role"] is True


def test_dvp_rank_withheld_under_15_games_and_shown_from_15(tmp_path):
    few = [_row()]
    sa.attach_nba(few, SLATE, _nba_root(tmp_path / "a", days=10))
    d = few[0]["adv"]["dvp"]
    assert d["games"] == 10 and d["rank"] is None and "needs 15" in d["rank_withheld"] and d["pos"] == "F" or d["pos"] == "G"
    many = [_row()]
    sa.attach_nba(many, SLATE, _nba_root(tmp_path / "b", days=20))
    d = many[0]["adv"]["dvp"]
    assert d["games"] == 20 and d["rank"] in (1, 2) and d["of"] == 2 and d["season"] == "2026-27"


def test_no_current_season_box_scores_means_no_dvp_never_last_seasons(tmp_path):
    root = tmp_path
    (root / "nba_source" / "source_artifacts" / "data" / "processed").mkdir(parents=True)
    (root / "nba_source" / "source_artifacts" / "data" / "processed" / "nba_defense_vs_position_2025-26_regular_asof_20260325.json").write_text("{}")
    rows = [_row()]
    sa.attach_nba(rows, SLATE, root)
    assert "dvp" not in rows[0]["adv"]
    assert any(m["what"] == "dvp" and "never used" in m["why"] for m in rows[0]["adv"]["missing"])


def test_injuries_latest_row_only_dated_today_or_yesterday_one_feed_is_unconfirmed(tmp_path):
    rows = [_row(), _row(player="Bob Rival", team="Beta Town Bees", opponent="AAA")]
    sa.attach_nba(rows, SLATE, _nba_root(tmp_path))
    ann, bob = rows[0]["adv"], rows[1]["adv"]
    assert not ann.get("teammates_out")                               # Bench Guy averages 2 minutes: not worth listing
    assert "injury_self" not in bob                                   # his OUT is from 12-25: stale, not used


def test_a_rotation_teammate_who_is_out_is_listed_unconfirmed(tmp_path):
    root = _nba_root(tmp_path)
    inj = root / "nba_source" / "data" / "raw" / "injuries.csv"
    inj.write_text(inj.read_text() + "BBB,Bob Rival,OUT,Out,2026-12-30,\n")
    rows = [_row()]
    sa.attach_nba(rows, SLATE, root)
    out = rows[0]["adv"]["teammates_out"] if rows[0]["adv"].get("teammates_out") else []
    assert out == []                                                  # Bob is the OTHER team
    rows = [_row(player="Bench Two", team="Beta Town Bees", opponent="AAA")]
    sa.attach_nba(rows, SLATE, root)
    mates = rows[0]["adv"].get("teammates_out")
    assert mates and mates[0]["player"] == "Bob Rival" and mates[0]["confirmed"] is False and mates[0]["sources"] == ["injuries.csv"]


def test_own_injury_is_confirmed_only_when_the_row_evidence_agrees(tmp_path):
    root = _nba_root(tmp_path)
    inj = root / "nba_source" / "data" / "raw" / "injuries.csv"
    inj.write_text(inj.read_text() + "AAA,Ann Star,QUESTIONABLE,Knee,2026-12-31,\n")
    alone, both = [_row()], [_row(injury="Questionable")]
    sa.attach_nba(alone, SLATE, root)
    sa.attach_nba(both, SLATE, root)
    assert alone[0]["adv"]["injury_self"]["confirmed"] is False
    assert both[0]["adv"]["injury_self"]["confirmed"] is True


def test_pace_and_rating_with_league_context_and_missing_is_listed_not_zero(tmp_path):
    rows = [_row(market="player_double_double")]
    sa.attach_nba(rows, SLATE, _nba_root(tmp_path))
    a = rows[0]["adv"]
    assert a["opp_pace"]["value"] == 99 and a["opp_pace"]["rank"] == 2 and a["opp_def_rtg"]["rank"] == 2
    assert {"what": "history", "why": "no saved history for this market (double-doubles are not tallied)"} in a["missing"]
    assert "history" not in a


def _box(day, gid, away, home, players):
    def side(team, plist):
        return {"forwards": [{"playerId": pid, "name": {"default": n}, "position": "L", "goals": g, "assists": 0, "points": g,
                              "sog": s, "toi": "15:00", "hits": 0, "blockedShots": 0} for pid, n, g, s in plist],
                "defense": [], "goalies": []}
    return {"id": gid, "gameType": 2, "gameDate": day, "gameState": "FINAL",
            "awayTeam": {"abbrev": away, "placeName": {"default": away + " City"}, "commonName": {"default": "Aways"}},
            "homeTeam": {"abbrev": home, "placeName": {"default": home + " Town"}, "commonName": {"default": "Homes"}},
            "playerByGameStats": {"awayTeam": side(away, players[0]), "homeTeam": side(home, players[1])}}


def test_nhl_history_from_the_box_cache_matches_initial_and_surname_only_names(tmp_path):
    cache = tmp_path / "nhl_source" / "data" / "ingestion_cache"
    cache.mkdir(parents=True)
    for i in range(6):
        day = f"2026-12-{20 + i:02d}"
        name = "A. Star" if i < 4 else "Star"                     # the cache sometimes drops the initial
        doc = _box(day, 2026020000 + i, "AAA", "BBB", ([(7, name, 1, 3 + i)], [(8, "B. Rival", 0, 2)]))
        (cache / f"boxscore_{doc['id']}.json").write_text(json.dumps(doc))
    rows = [{"player": "Alex Star", "team_name": "AAA City Aways", "team": "AAA City Aways", "opponent": "BBB", "market": "SOG",
             "line": 4.5, "side": "over"}]
    sa.attach_nhl(rows, SLATE, tmp_path)
    h = rows[0]["adv"]["history"]
    assert h["windows"]["L5"]["games"] == 5 and h["windows"]["L5"]["hits"] == 4      # sog 8,7,6,5,4 -> 4 over 4.5
    assert h["vs_opp"]["games"] == 6 and h["vs_opp"]["small_sample"] is False
    assert h["through"] == "2026-12-25"


def test_the_only_caller_is_the_sheet_builder():
    out = subprocess.run(["git", "grep", "-l", "sheet_adv", "--", "syndicate", "scripts"], capture_output=True, text=True,
                         cwd=Path(__file__).resolve().parents[1]).stdout.split()
    assert sorted(out) == ["scripts/build_cheat_sheets.py"]      # no request handler, no worker path


def test_a_teammate_under_15_minutes_a_game_is_not_listed(tmp_path):
    root = _nba_root(tmp_path)
    proc = root / "nba_source" / "data" / "processed"
    for path in proc.glob("recon_props_2026-12-*.csv"):
        text = path.read_text()
        path.write_text(text.replace("Bench Guy,AAA,2,1,1,0,0,0,0,0,0,0,0,0,espn", "Bench Guy,AAA,2,1,1,0,0,0,0,0,0,0,0,14,espn"))
    inj = root / "nba_source" / "data" / "raw" / "injuries.csv"
    rows = [_row(player="Ann Star")]
    sa.attach_nba(rows, SLATE, root)
    assert not rows[0]["adv"].get("teammates_out")           # 14 average: under the 15-minute floor
    for path in proc.glob("recon_props_2026-12-*.csv"):
        path.write_text(path.read_text().replace(",14,espn", ",16,espn"))
    rows = [_row(player="Ann Star")]
    sa.attach_nba(rows, SLATE, root)
    assert rows[0]["adv"]["teammates_out"][0]["player"] == "Bench Guy" and rows[0]["adv"]["teammates_out"][0]["avg_min_l10"] == 16.0


def test_a_team_with_todays_report_ignores_yesterdays_out_rows(tmp_path):
    root = _nba_root(tmp_path)
    proc = root / "nba_source" / "data" / "processed"
    for path in proc.glob("recon_props_2026-12-*.csv"):
        path.write_text(path.read_text().replace("Bench Two,BBB,2,1,1,0,0,0,0,0,0,0,0,0,espn", "Bench Two,BBB,2,1,1,0,0,0,0,0,0,0,0,25,espn"))
    inj = root / "nba_source" / "data" / "raw" / "injuries.csv"
    inj.write_text(inj.read_text() + "BBB,Bench Two,OUT,Out,2026-12-30,nba_official\nBBB,Someone Else,OUT,Out,2026-12-31,nba_official\n")
    rows = [_row(player="Bob Rival", team="Beta Town Bees", opponent="AAA")]
    sa.attach_nba(rows, SLATE, root)
    assert not rows[0]["adv"].get("teammates_out")      # BBB's report for today is out and does not list Bench Two
