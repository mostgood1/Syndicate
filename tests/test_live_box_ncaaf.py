"""The college football live box writer: one summary in, one small record out (points, quarter, clock, yards, turnovers, possession)."""
import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("write_live_box_ncaaf", Path(__file__).resolve().parents[1] / "scripts" / "write_live_box_ncaaf.py")
W = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(W)


def _summary(state="in", completed=False, with_clock=True):
    st = {"type": {"state": state, "completed": completed}}
    if with_clock:
        st.update(period=3, displayClock="8:15")
    mk = lambda tid, yards, to, top: {"team": {"id": tid}, "statistics": [{"name": "totalYards", "displayValue": yards}, {"name": "turnovers", "displayValue": to},
                                                                           {"name": "firstDowns", "displayValue": "12"}, {"name": "possessionTime", "displayValue": top}]}
    return {"header": {"competitions": [{"status": st, "competitors": [
        {"homeAway": "home", "score": "17", "team": {"id": "254", "displayName": "Utah Utes"}},
        {"homeAway": "away", "score": "14", "team": {"id": "2390", "displayName": "Miami Hurricanes"}}]}]},
        "boxscore": {"teams": [mk("2390", "250", "1", "14:10"), mk("254", "301", "0", "15:50")]}}


def test_live_record_and_situation():
    sb = {"neutralSite": True, "status": {"period": 3, "displayClock": "8:15"}, "situation": {"possession": "254", "yardLine": 35, "down": 2, "distance": 7, "possessionText": "UTAH 35"}}
    g = W.game_from_summary(_summary(), sb)
    assert (g["home"], g["away"], g["period"], g["clock_seconds"], g["neutral"]) == ("Utah Utes", "Miami Hurricanes", 3, 495.0, True)
    assert (g["home_pts"], g["away_pts"], g["home_yards"], g["away_yards"], g["home_turnovers"], g["away_turnovers"]) == (17, 14, 301, 250, 0, 1)
    assert g["home_top"] == "15:50" and g["situation"]["poss"] == "home" and g["situation"]["down"] == 2 and g["state"] == "in"


def test_clock_falls_back_to_scoreboard_and_bad_input_is_none():
    g = W.game_from_summary(_summary(with_clock=False), {"status": {"period": 4, "displayClock": "0:42"}})
    assert g["period"] == 4 and g["clock_seconds"] == 42.0 and g["situation"] is None and g["neutral"] is False
    assert W.game_from_summary({}) is None
