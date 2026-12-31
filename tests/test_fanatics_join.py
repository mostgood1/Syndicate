"""Fanatics' CURRENT line reaches the board: the newest line wins when a book has several, and the odds feed's team names join ESPN's through the platform's one alias map
(2026-12-31: Los Angeles Clippers / LA Clippers, N Colorado, SE Missouri St, Long Beach St 49ers). The writers are scripts, so these skip when `scripts/` is not in the tree."""
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if not (SCRIPTS / "write_slate_board.py").exists():
    pytest.skip("scripts/ is not in this tree", allow_module_level=True)
sys.path.insert(0, str(SCRIPTS))
import write_live_total_lines_ncaab as WL  # noqa: E402
import write_slate_board as WB  # noqa: E402


def test_newest_fanatics_total_wins_over_older_lines():
    t_old, t_mid, t_new = 1_800_000_000.0, 1_800_020_000.0, 1_800_040_000.0
    e = "387a"
    state = {(e, "fanatics", "totals", "over", "208.5"): (-110.0, t_old), (e, "fanatics", "totals", "under", "208.5"): (-110.0, t_old),
             (e, "fanatics", "totals", "over", "207.5"): (-105.0, t_mid), (e, "fanatics", "totals", "under", "207.5"): (-115.0, t_mid),
             (e, "fanatics", "totals", "over", "206.5"): (-110.0, t_new), (e, "fanatics", "totals", "under", "206.5"): (-110.0, t_new)}
    row = [r for r in WB.books_for(state, e)["total"] if r["book"] == "fanatics"]
    assert len(row) == 1 and row[0]["line"] == 206.5


@pytest.mark.parametrize("sport,a,b", [("nba", "LA Clippers", "Los Angeles Clippers"), ("nba", "Los Angeles Clippers", "LA Clippers")])
def test_board_writer_joins_odds_names_to_espn_through_the_alias_map(sport, a, b):
    assert WB.same_team(a, b, sport)


def test_board_writer_does_not_fuzzy_join_two_different_clubs():
    assert not WB.same_team("Texas A&M Aggies", "Texas A&M-Corpus Christi Islanders", "ncaab")


@pytest.mark.parametrize("odds,espn", [("Appalachian St Mountaineers", "App State Mountaineers"), ("Florida Int'l Golden Panthers", "Florida International Panthers"),
                                       ("CSU Northridge Matadors", "Cal State Northridge Matadors"), ("N Colorado Bears", "Northern Colorado Bears"),
                                       ("Long Beach St 49ers", "Long Beach State Beach"), ("SE Missouri St Redhawks", "Southeast Missouri State Redhawks"),
                                       ("UC San Diego Tritons", "UC San Diego Tritons")])
def test_college_lines_writer_joins_todays_men_names(odds, espn, monkeypatch):
    monkeypatch.setattr(WL, "FOLDER", "ncaab_source")
    assert WL.canon_key(odds) == WL.canon_key(espn)


def _state(rows):
    return {f"ncaab|game|{e}|{b}|{seg}|{m}|{side}||{ln}": [ln, pr, seen] for e, b, seg, m, side, ln, pr, seen in rows}


def test_pregame_rows_come_from_the_state_files_newest_seen_line_with_seen(monkeypatch):
    monkeypatch.setattr(WL, "FOLDER", "ncaab_source")
    now = 1_800_000_000.0
    iso = lambda t: __import__("datetime").datetime.fromtimestamp(t, __import__("datetime").timezone.utc).isoformat()  # noqa: E731
    old, new = iso(now - 40000), iso(now - 30)
    st = _state([("e1", "fanatics", "full", "totals", "over", 136.5, -110, new), ("e1", "fanatics", "full", "totals", "under", 136.5, -110, new),
                 ("e1", "fanatics", "full", "totals", "over", 135.5, -110, old), ("e1", "fanatics", "full", "totals", "under", 135.5, -110, old),
                 ("e1", "draftkings", "full", "spreads", "home", -8.5, -110, new), ("e1", "draftkings", "full", "spreads", "away", 8.5, -110, new),
                 ("e1", "kalshi", "full", "spreads", "home", -8.5, -110, new), ("e1", "kalshi", "full", "spreads", "away", 8.5, -110, new)])
    index = {"e1": ("Appalachian St Mountaineers", "Troy Trojans", now + 1800)}
    names = {(WL.canon_key("App State Mountaineers"), WL.canon_key("Troy Trojans")): "401"}
    pre = WL.state_pre([st], index, names, now, WL.canon_key)
    b = pre["401"]["books"][0]
    assert (b["book"], b["line"]) == ("fanatics", 136.5) and b["seen"] and b.get("at_is_seen")
    sp = WL.state_spreads([st], index, names, now, WL.canon_key)["401"]["g"]
    assert [r["book"] for r in sp["books"]] == ["draftkings"] and sp["books"][0]["home_line"] == -8.5 and sp["books"][0]["pre"] and sp["checked"]
    # a game already started is not a pregame row
    assert WL.state_pre([st], {"e1": ("Appalachian St Mountaineers", "Troy Trojans", now - 60)}, names, now, WL.canon_key) == {}


def test_tail_move_time_is_kept_when_the_line_is_the_same():
    st_pre = {"1": {"tip": "t", "books": [{"book": "fanatics", "line": 136.5, "over": -110, "under": -110, "seen": "S", "at": "S", "at_is_seen": True}]}}
    tail = {"1": {"tip": "t", "books": [{"book": "fanatics", "line": 136.5, "over": -110, "under": -110, "at": "A"}]}, "2": {"tip": "t", "books": [{"book": "x", "line": 1, "at": "A"}]}}
    out = WL.merge_pre(tail, st_pre)
    assert out["1"]["books"][0]["at"] == "A" and "at_is_seen" not in out["1"]["books"][0] and out["1"]["books"][0]["seen"] == "S" and "2" in out
