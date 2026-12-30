import importlib.util
import json
from pathlib import Path

import pandas as pd

SPEC = importlib.util.spec_from_file_location("bpgl", Path(__file__).resolve().parent.parent / "scripts" / "build_player_game_logs.py")
B = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(B)


def test_central_day_for_evening_games():
    assert B.central_day("2026-12-30T00:00:00Z") == "2026-12-29"      # 7 PM Eastern puck drop
    assert B.central_day("2026-12-30T03:00:00Z") == "2026-12-29"      # 10 PM Eastern
    assert B.central_day("2026-12-30T16:00:00Z") == "2026-12-30"      # the noon-Eastern placeholder the old backfill used
    assert B.central_day("2026-07-01T00:30:00Z") == "2026-06-30"      # daylight time too
    assert B.central_day("not a date") is None


def test_norm_matches_reason_script_rules():
    assert B.norm("Nikola Jokić Jr.") == "nikola jokic"
    assert B.norm("Michael Porter Jr") == "michael porter"
    assert B.norm("A.J. Brown") == "a j brown"
    assert B.norm("{'default': 'B. Gallagher'}") != B.norm(B._nhl_name("{'default': 'B. Gallagher'}"))
    assert B._nhl_name("{'default': 'B. Gallagher', 'cs': 'x'}") == "B. Gallagher"
    assert B.mmss("05:39") == 5.65 and B.mmss("00:00") == 0.0 and B.mmss(None) is None


def _root(tmp_path):
    nhl = tmp_path / "nhl_source/source_artifacts/data/raw"
    nhl.mkdir(parents=True)
    pd.DataFrame([
        {"gamePk": 1, "date": "2026-12-30T00:00:00Z", "team": "A", "player_id": 11, "player": "{'default': 'X. One'}", "primary_position": "C", "role": "skater", "shots": 3, "goals": 1, "assists": 0, "blocked": 0, "timeOnIce": "18:30", "saves": None, "shotsAgainst": None},
        {"gamePk": 1, "date": "2026-12-30T00:00:00Z", "team": "B", "player_id": 22, "player": "{'default': 'Y. Two'}", "primary_position": "G", "role": "goalie", "shots": None, "goals": None, "assists": None, "blocked": None, "timeOnIce": "60:00", "saves": 30, "shotsAgainst": 31},
        {"gamePk": 0, "date": "2026-05-01T23:00:00Z", "team": "A", "player_id": 11, "player": "{'default': 'X. One'}", "primary_position": "C", "role": "skater", "shots": 1, "goals": 0, "assists": 0, "blocked": 0, "timeOnIce": "10:00", "saves": None, "shotsAgainst": None},
    ]).to_csv(nhl / "player_game_stats.csv", index=False)
    nba = tmp_path / "nba_source/data/processed"
    nba.mkdir(parents=True)
    pd.DataFrame([{"game_id": 9, "date": "2026-12-29", "TEAM_ABBREVIATION": "LAL", "opponent": "HOU", "home_away": "home", "PLAYER_ID": 5, "PLAYER_NAME": "Walker Kessler Jr.", "starter": 1,
                   "MIN": 33.0, "PTS": 13.0, "REB": 14.0, "AST": 3.0, "FG3M": 0.0, "STL": 0.0, "BLK": 3.0, "TOV": 3.0}]).to_csv(nba / "player_game_log_2026.csv", index=False)
    return tmp_path


def test_off_by_default_writes_nothing(tmp_path):
    root = _root(tmp_path)
    res = B.run(root, ["nba", "nhl"])
    assert res["written"] is False and not (root / "player_logs").exists()


def test_switch_file_turns_it_on_and_nhl_uses_central_day(tmp_path):
    root = _root(tmp_path)
    (root / "player_logs").mkdir()
    (root / "player_logs" / "switch.json").write_text(json.dumps({"on": True}))
    res = B.run(root, ["nba", "nhl"])
    assert res["written"] is True and res["sports"]["nhl"]["rows"] == 2          # the May row is before the season start
    nhl = pd.read_csv(root / "player_logs" / "nhl_player_games.csv", dtype=str)
    assert set(nhl["game_date"]) == {"2026-12-29"}                                # 7 PM Eastern game -> the 29th in Central
    assert nhl.set_index("player_id").loc["11", "opponent"] == "B" and nhl.set_index("player_id").loc["11", "toi_minutes"] == "18.5"
    nba = pd.read_csv(root / "player_logs" / "nba_player_games.csv")
    assert nba.loc[0, "player_key"] == "walker kessler" and nba.loc[0, "minutes"] == 33.0
    assert list(nba.columns[:11]) == B.COMMON


def test_nfl_join_keeps_snap_only_players_and_dates_from_schedule():
    stats = pd.DataFrame([{"player_id": "g1", "player_display_name": "A.J. Brown", "position": "WR", "season_type": "REG", "week": 1, "team": "NE", "opponent_team": "SEA", "targets": 4, "receptions": 3,
                           "carries": 0, "receiving_yards": 26, "rushing_yards": 0, "attempts": 0, "passing_yards": 0}])
    snaps = pd.DataFrame([{"player": "A.J. Brown", "position": "WR", "game_type": "REG", "week": 1, "team": "NE", "offense_snaps": 31, "offense_pct": 0.44},
                          {"player": "Abraham Lucas", "position": "OT", "game_type": "REG", "week": 1, "team": "SEA", "offense_snaps": 50, "offense_pct": 1.0},
                          {"player": "Bench Guy", "position": "TE", "game_type": "REG", "week": 1, "team": "SEA", "offense_snaps": 0, "offense_pct": 0.0}])
    sched = pd.DataFrame([{"game_id": "2026_01_NE_SEA", "week": 1, "gameday": "2026-09-09", "home_team": "SEA", "away_team": "NE"}])
    out, info = B.join_nfl(stats, snaps, sched, "2026-12-30T00:00:00Z", "2026-12-29T00:00:00Z")
    assert info["both"] == 1 and info["snaps_only"] == 2 and len(out) == 2        # zero-snap row dropped
    aj = out[out["player_key"] == "a j brown"].iloc[0]
    assert (aj["game_date"], aj["opponent"], aj["home_away"], aj["targets"], aj["offense_pct"]) == ("2026-09-09", "SEA", "away", 4, 0.44)
    assert out["source_asof"].iloc[0] == "2026-12-29T00:00:00Z"
    lucas = out[out["player_key"] == "abraham lucas"].iloc[0]
    assert pd.isna(lucas["targets"]) and lucas["home_away"] == "home"
