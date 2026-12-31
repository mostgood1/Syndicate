"""Rest/travel builder: days of rest, back-to-backs, travel, season reset, weather source order."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_rest_travel", REPO / "scripts" / "build_rest_travel.py")
brt = importlib.util.module_from_spec(spec)
sys.modules["build_rest_travel"] = brt
spec.loader.exec_module(brt)


def _games():
    return pd.DataFrame([
        {"game_id": "1", "game_date": "2026-11-01", "home": "LAL", "away": "DEN", "season": "2026-27"},
        {"game_id": "2", "game_date": "2026-11-02", "home": "DEN", "away": "LAL", "season": "2026-27"},   # LAL back-to-back, flies to Denver
        {"game_id": "3", "game_date": "2026-11-05", "home": "LAL", "away": "BOS", "season": "2026-27"},
        {"game_id": "4", "game_date": "2027-10-20", "home": "LAL", "away": "DEN", "season": "2027-28"},   # new season: no rest figure
    ])


def test_rest_back_to_back_travel_and_season_reset():
    t = brt.team_rows(_games(), brt.NBA)
    lal = t[t["team"] == "LAL"].sort_values("game_date").reset_index(drop=True)
    assert pd.isna(lal.loc[0, "rest_days"]) and pd.isna(lal.loc[0, "travel_km"])
    assert lal.loc[1, "rest_days"] == 0 and bool(lal.loc[1, "back_to_back"])
    assert 1300 < lal.loc[1, "travel_km"] < 1400 and lal.loc[1, "tz_shift_h"] == 1   # Los Angeles to Denver, one zone east
    assert lal.loc[1, "away_streak"] == 1 and lal.loc[2, "home_stand"] == 1
    assert lal.loc[2, "rest_days"] == 2
    assert pd.isna(lal.loc[3, "rest_days"])  # next season starts clean
    den = t[(t["team"] == "DEN") & (t["game_id"] == "2")].iloc[0]
    assert den["opp_rest_days"] == 0 and den["rest_adv"] == 0


def test_games_in_4_counts_the_game_itself():
    t = brt.team_rows(_games(), brt.NBA)
    row = t[(t["team"] == "LAL") & (t["game_id"] == "2")].iloc[0]
    assert row["games_in_4"] == 2


def test_nfl_weather_prefers_observed_then_forecast_and_blanks_domes(tmp_path):
    games = pd.DataFrame([
        {"game_id": "g1", "game_date": "2026-12-27", "home": "CIN", "away": "BAL", "season": "2026", "week": 16, "roof": "outdoors", "temp_obs": 30.0, "wind_obs": 5.0, "stadium": "x"},
        {"game_id": "g2", "game_date": "2026-12-27", "home": "BUF", "away": "MIA", "season": "2026", "week": 16, "roof": "outdoors", "temp_obs": float("nan"), "wind_obs": float("nan"), "stadium": "y"},
        {"game_id": "g3", "game_date": "2026-12-27", "home": "DAL", "away": "NYG", "season": "2026", "week": 16, "roof": "closed", "temp_obs": float("nan"), "wind_obs": float("nan"), "stadium": "z"},
    ])
    f = tmp_path / "nfl_weather_forecast_a.csv"
    pd.DataFrame([{"game_id": "g2", "forecast_issued_at": "2026-12-26T00:00", "temp_f": 20, "wind_mph": 18},
                  {"game_id": "g2", "forecast_issued_at": "2026-12-27T06:00", "temp_f": 24, "wind_mph": 12},
                  {"game_id": "g3", "forecast_issued_at": "2026-12-27T06:00", "temp_f": 70, "wind_mph": 1}]).to_csv(f, index=False)
    t = brt.add_nfl_weather(brt.team_rows(games, brt.NFL), games, str(f))
    by = t.drop_duplicates("game_id").set_index("game_id")
    assert (by.loc["g1", "weather_source"], by.loc["g1", "temp_f"]) == ("observed", 30.0)
    assert (by.loc["g2", "weather_source"], by.loc["g2", "temp_f"]) == ("forecast", 24)  # latest issue wins
    assert by.loc["g3", "weather_source"] == "indoor" and pd.isna(by.loc["g3", "temp_f"])
