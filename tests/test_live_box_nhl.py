"""The NHL live box writer: one summary in, one small record out (goals in home_pts / away_pts, shots, power plays)."""
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("write_live_box_nhl", Path(__file__).resolve().parents[1] / "scripts" / "write_live_box_nhl.py")
W = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(W)


def _summary(state="in", completed=False, with_clock=True):
    st = {"type": {"state": state, "completed": completed}}
    if with_clock:
        st.update(period=2, displayClock="7:30")
    teams = [{"team": {"id": "23"}, "statistics": [{"name": "shotsTotal", "displayValue": "21"}, {"name": "powerPlayOpportunities", "displayValue": "2"}, {"name": "penaltyMinutes", "displayValue": "4"}]},
             {"team": {"id": "12"}, "statistics": [{"name": "shotsTotal", "displayValue": "14"}, {"name": "powerPlayOpportunities", "displayValue": "1"}, {"name": "penaltyMinutes", "displayValue": "2"}]}]
    return {"header": {"competitions": [{"status": st, "competitors": [
        {"homeAway": "home", "score": "1", "team": {"id": "12", "displayName": "New York Islanders"}},
        {"homeAway": "away", "score": "2", "team": {"id": "23", "displayName": "Washington Capitals"}}]}]}, "boxscore": {"teams": teams}}


def test_live_game_record():
    g = W.game_from_summary(_summary())
    assert (g["home"], g["away"], g["period"], g["clock_seconds"]) == ("New York Islanders", "Washington Capitals", 2, 450.0)
    assert (g["home_pts"], g["away_pts"], g["home_shots"], g["away_shots"]) == (1, 2, 14, 21)
    assert (g["home_pp_opps"], g["away_pp_opps"], g["home_pim"], g["away_pim"]) == (1, 2, 2, 4)
    assert g["state"] == "in" and g["final"] is False and g["players"] == []


def test_period_and_clock_fall_back_to_the_scoreboard_status():
    g = W.game_from_summary(_summary(with_clock=False), {"period": 3, "displayClock": "0:42"})
    assert g["period"] == 3 and g["clock_seconds"] == 42.0


def test_final_and_malformed():
    assert W.game_from_summary(_summary("post", True))["final"] is True
    assert W.game_from_summary({}) is None
