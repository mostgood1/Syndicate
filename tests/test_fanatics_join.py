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
