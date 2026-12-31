"""Share-of-work builder: shares sum to 1 per team-game and prior_* never contain the row's own game."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_share_of_work", REPO / "scripts" / "build_share_of_work.py")
sow = importlib.util.module_from_spec(spec)
sys.modules["build_share_of_work"] = sow
spec.loader.exec_module(sow)


def _nba(tmp_path):
    rows = []
    for g, (d, a_fga, b_fga) in enumerate([("2026-10-20", 10, 10), ("2026-10-22", 20, 10), ("2026-10-24", 30, 10)], 1):
        for pid, name, fga in ((1, "A", a_fga), (2, "B", b_fga)):
            rows.append({"SEASON": "2026-27", "GAME_ID": g, "GAME_DATE": d, "PLAYER_ID": pid, "PLAYER_NAME": name,
                         "TEAM_ABBREVIATION": "AAA", "MATCHUP": "AAA vs. BBB", "MIN": 120, "FGA": fga, "FTA": 0, "TOV": 0, "PTS": fga})
    p = tmp_path / "log.csv"
    pd.DataFrame(rows).to_csv(p, index=False)
    return p


def test_nba_shares_sum_to_one_and_prior_excludes_own_game(tmp_path):
    df = sow.build_nba(_nba(tmp_path))
    assert df.groupby("game_id")["fga_share"].sum().round(6).tolist() == [1.0, 1.0, 1.0]
    a = df[df["player"] == "A"].sort_values("game_date").reset_index(drop=True)
    assert pd.isna(a.loc[0, "prior_season_fga_share"])           # nothing known before game 1
    assert a.loc[1, "prior_season_fga_share"] == a.loc[0, "fga_share"]  # game 2 knows only game 1 (0.5)
    assert abs(a.loc[2, "prior_season_fga_share"] - (0.5 + 2 / 3) / 2) < 1e-9  # game 3 knows games 1-2, not its own 0.75


def test_nfl_snap_join_by_normalized_name(tmp_path):
    stats = pd.DataFrame([{"season": 2026, "week": 1, "season_type": "REG", "game_id": "g1", "team": "PIT", "opponent_team": "ATL",
                           "player_id": "p1", "player_display_name": "A.J. Brown Jr.", "position": "WR", "carries": 0, "targets": 5,
                           "receiving_air_yards": 40, "attempts": 0}])
    snaps = pd.DataFrame([{"season": 2026, "week": 1, "game_type": "REG", "player": "AJ Brown", "team": "PIT", "offense_pct": 0.9}])
    sp, np_ = tmp_path / "s.csv", tmp_path / "n.csv"
    stats.to_csv(sp, index=False)
    snaps.to_csv(np_, index=False)
    df = sow.build_nfl(sp, np_)
    assert df.loc[0, "snap_pct"] == 0.9 and df.loc[0, "target_share_calc"] == 1.0
