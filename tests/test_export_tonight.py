import importlib.util
from pathlib import Path

import pandas as pd

_p = Path(__file__).resolve().parents[1] / "scripts" / "export_tonight.py"
_s = importlib.util.spec_from_file_location("export_tonight", _p)
m = importlib.util.module_from_spec(_s)
_s.loader.exec_module(m)


def test_pkey_meets_initial_and_full_name():
    assert m.pkey("Brent Burns") == m.pkey("B. Burns")
    assert m.pkey("Gary Payton Jr.") == m.pkey("G. Payton")


def test_team_codes_match_history_tables():
    assert m.TEAMS["nba"][m.bl.nk("San Antonio Spurs")] == "SAS"
    assert m.TEAMS["nhl"][m.bl.nk("Montréal Canadiens")] == "MTL"
    assert m.TEAMS["nhl"][m.bl.nk("St. Louis Blues")] == "STL"
    assert m.abbr("WSH") == "WAS"


def test_recent_means_uses_last_games_of_current_season_only():
    rows = []
    for i in range(12):
        rows.append({"player_key": "1", "player": "A", "team_ab": "ATL", "season": "2026-27", "game_date": f"2026-12-{i + 1:02d}", "game_id": str(i), "minutes": float(i)})
    rows.append({"player_key": "1", "player": "A", "team_ab": "ATL", "season": "2025-26", "game_date": "2026-04-01", "game_id": "old", "minutes": 99.0})
    out = m.recent_means(pd.DataFrame(rows), ["minutes"], "team_ab", {"ATL"}, "2026-12-31")
    r = out.iloc[0]
    assert r["minutes_l5"] == 9.0 and r["minutes_season"] == 5.5 and r["games_season"] == 12


def test_recent_means_drops_players_idle_for_45_days():
    rows = [{"player_key": "1", "player": "A", "team_ab": "ATL", "season": "s", "game_date": "2026-10-01", "game_id": "1", "minutes": 20.0}]
    assert m.recent_means(pd.DataFrame(rows), ["minutes"], "team_ab", {"ATL"}, "2026-12-31").empty
