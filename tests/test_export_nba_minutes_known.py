import importlib.util
from pathlib import Path

import pandas as pd

_p = Path(__file__).resolve().parents[1] / "scripts" / "export_nba_minutes_known.py"
_s = importlib.util.spec_from_file_location("export_nba_minutes_known", _p)
m = importlib.util.module_from_spec(_s)
_s.loader.exec_module(m)


def _log():
    rows = []
    for i in range(8):
        rows.append({"PLAYER_ID": 1, "PLAYER_NAME": "A", "TEAM_ABBREVIATION": "ATL", "GAME_ID": f"g{i}", "GAME_DATE": f"2026-12-{i + 1:02d}", "SEASON": "2026-27", "MIN": 10 + i})
    rows.append({"PLAYER_ID": 2, "PLAYER_NAME": "Old", "TEAM_ABBREVIATION": "BOS", "GAME_ID": "x", "GAME_DATE": "2026-10-01", "SEASON": "2026-27", "MIN": 30})
    return pd.DataFrame(rows)


def test_only_games_before_the_date_count():
    t = m.build(_log(), "2026-12-06")  # games on 12-01..12-05 only
    r = t[t.player_id == "1"].iloc[0]
    assert r["games"] == 5 and r["minutes_l5"] == 12.0 and r["minutes_season"] == 12.0


def test_idle_players_are_left_out():
    assert "2" not in set(m.build(_log(), "2026-12-31").player_id)
