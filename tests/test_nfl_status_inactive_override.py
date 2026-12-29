"""The announced inactive list beats the week's Questionable/Doubtful report; the status script can rebuild every 5 minutes near a kickoff."""
import importlib.util
from pathlib import Path

from syndicate.features.scenario import game_status as GS

SPEC = importlib.util.spec_from_file_location("bngs", Path(__file__).resolve().parents[1] / "scripts" / "build_nfl_game_status.py")
B = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(B)


def row(status, **k):
    return {"name": "Amon-Ra St. Brown", "pos": "WR", "status": status, "list": "report", "inactive": None, "injury": "Ribs", "confirmed": False, **k}


def test_questionable_becomes_active_once_the_inactive_list_is_out():
    r = B.apply_inactive_override(row("Questionable"), True)
    assert r["status"] == "Active" and r["report_status"] == "Questionable" and r["active_per_inactives"] is True
    assert B.apply_inactive_override(row("Questionable"), False)["status"] == "Questionable"       # not announced yet: unchanged
    assert B.apply_inactive_override(row("Out", inactive=True), True)["status"] == "Out"           # an inactive stays out
    assert B.apply_inactive_override(row("Doubtful"), True)["status"] == "Active"


def test_ask_words_him_as_playing_not_questionable():
    doc = {"games": {"NYG @ DET": {"teams": {"DET": {"injuries": [B.apply_inactive_override(row("Questionable"), True)], "inactives": ["x"]}}}}, "built": "2026-12-29T01:00Z", "abbr_map": {}}
    e = doc["games"]["NYG @ DET"]
    msg = GS.caution_for(e, doc, "DET", "Amon-Ra St. Brown")
    assert msg and "not on the team's announced inactive list" in msg and "so he is playing" in msg and "questionable)" not in msg.replace("listed questionable", "")


def test_the_watch_mode_exists_with_a_100_minute_window_and_5_minute_pause():
    assert B.NEAR_KICKOFF_S == 100 * 60 and B.WATCH_PAUSE_S == 300
