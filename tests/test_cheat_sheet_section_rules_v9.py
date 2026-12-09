"""Cheat-sheet section rules v9 (todo 862, user 2026-11-30 "Proceed" to "Should I build v9 now, or wait for the NBA
re-check around 12-04?"): "Matchups" stops counting as picks and stays on the page as a trend display.

Evidence: .syndicate/findings_2026-11-27_cheat_sheet_optimization.md section 14 (the Matchups forward test
pre-registered in lanes.md `3c29fb225`). Every rule is pinned against v8 on the same rows (off != on): the record, the
scorecard and the review count only `cheat_sheet_record.FEATURED` keys, and the trend key is not among them.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from syndicate.features.shared import cheat_sheet_record as csr
from syndicate.features.shared import cheat_sheets as cs
from syndicate.features.shared import play_cards as pc

REPO = Path(__file__).resolve().parents[1]


def _row(player, side="over", line=20.5, *, projected=None, verdict="neutral", ev=0.0, price=-110, market="player_points",
         form10=(10, 5), form5=None, event_id="e1", p_market=0.5, **extra):
    h5 = form5 if form5 is not None else min(5, form10[1])
    f5 = {"games": 5, "hits": h5, "rate": h5 / 5}
    f10 = {"games": form10[0], "hits": form10[1], "rate": form10[1] / form10[0]}
    return {"player": player, "market": market, "side": side, "line": line, "projected": projected, "books_quoting": 5,
            "event_id": event_id, "commence_time": "2026-12-02T01:00:00Z",
            "check": {"verdict": verdict, "ev_market": ev, "price": price, "p_market": p_market, "book": "fanduel",
                      "form5": f5, "form10": f10}} | extra


def _slate():
    """Two matchup rows (the better record first), a matchup row with too few meetings, a value row and a consistency
    row."""
    return [_row("Rival", vs_opponent={"games": 4, "hits": 4, "same_line": True}, market="player_threes", line=2.5,
                 event_id="e2"),
            _row("Foe", vs_opponent={"games": 3, "hits": 2, "same_line": True}, market="player_rebounds", line=8.5),
            _row("Stranger", vs_opponent={"games": 2, "hits": 2, "same_line": True}, market="player_assists", line=5.5),
            _row("Value", projected=24.0, verdict="value", ev=4.0),
            _row("Steady", form10=(10, 8), form5=3, market="player_blocks", line=1.5)]


def _script(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_v9_is_the_current_version_and_keeps_every_earlier_retirement():
    assert cs.SECTION_RULES >= 9 and cs.RETIRED_IN_V9 == ("matchup_spots",)
    assert cs.TREND_SECTIONS["matchup_spots"] == "matchup_spots_trend" and cs.RETIRED_SECTIONS["matchup_spots"] == "2026-12-01"
    assert cs.RETIRED_IN_V7 == ("consistency", "hot_streaks") and cs.RETIRED_IN_V6 == ("sim_edge",)   # they stand
    assert cs.EV_SIDE_FROM == "2026-11-30"                                                         # v8's side rule stands
    featured = {k for k, _label in csr.FEATURED}
    assert "matchup_spots" in featured and not featured & set(cs.TREND_SECTIONS.values())   # no reader counts a trend row
    from syndicate.blueprints import cheat_sheets as bp
    assert bp._SECTION.match("matchup_spots_trend") and "matchup_spots_trend" not in bp._NOT_POSTED   # a postable key


def test_v9_moves_the_matchup_rows_to_the_trend_key_and_changes_nothing_else():
    rows = _slate()
    v8, v9 = cs.sections(rows, rules=8), cs.sections(rows, rules=9)
    names = lambda s, key: [rows[i]["player"] for i in s[key]]
    assert names(v8, "matchup_spots") == ["Rival", "Foe"]                             # 4/4 before 2/3; 2 meetings: too few
    assert v9["matchup_spots"] == [] and names(v9, "matchup_spots_trend") == ["Rival", "Foe"]     # off != on
    assert v8["matchup_spots_trend"] == []                                            # a v8 sheet shows no trend block
    for key in set(v8) - {"matchup_spots", "matchup_spots_trend"}:
        assert v9[key] == v8[key], key                                                # every other section unchanged
    assert names(v9, "value") == ["Value"] and names(v9, "consistency_trend") == ["Steady"]
    assert cs.primary_lines(rows, rules=9) == cs.primary_lines(rows, rules=8)         # v8's side choice stands


@pytest.mark.parametrize("rules,want", [(8, {"Rival", "Foe"}), (9, set())])
def test_the_record_counts_the_matchup_rows_only_on_a_day_that_featured_them(rules, want):
    sc = _script("cheat_sheet_scorecard")
    rows = _slate()
    sheet = {"sport": "nba", "date": "2026-12-01", "rows": rows, "games": [], "section_rules": rules}
    rec = {"props": {cs.prop_result_key(r): {"y": 1.0} for r in rows}, "lines": {}, "picks": {}, "counts": {}}
    bets = sc.day_bets(sheet, rec, None)
    day = csr.day_record(sheet, rec, None)
    assert sc.check_day(bets, day) == []                                    # the scorecard is the record's own tally
    keys = {cs.pick_result_key(r): r["player"] for r in rows}
    assert {keys[b["key"]] for b in bets if b["section"] == "matchup_spots"} == want
    assert {keys[b["key"]] for b in bets if b["section"] == csr.ALL} == {"Value"} | want    # All featured picks
    assert not set(day["sections"]) & set(cs.TREND_SECTIONS.values())
    review = _script("review_cheat_sheets")
    assert ({b["section"] for b in review.featured_bets(sheet, rec)} & {"matchup_spots"}) == ({"matchup_spots"} if want else set())


def test_a_posted_matchups_trend_graphic_counts_as_no_section_pick():
    rows = _slate()
    sheet = {"sport": "nba", "date": "2026-12-01", "rows": rows, "games": [], "section_rules": 9}
    posted = {"sport": "nba", "date": "2026-12-01",
              "posts": [{"section": "matchup_spots_trend", "posted_at": "2026-12-01T17:00:00Z",
                         "rows": [{"card_id": pc.card_id("nba", "2026-12-01", rows[0]), "price": -110, "book": "fanduel",
                                   "item": dict(rows[0])}]}]}
    entries = cs.posted_entries(posted, "rows")
    assert [e["section"] for e in entries] == ["matchup_spots_trend"]        # the page's key is the payload's key
    rec = {"props": {cs.prop_result_key(r): {"y": 1.0} for r in rows}, "lines": {}, "picks": {}, "counts": {}}
    day = csr.day_record(sheet, rec, posted)
    assert "matchup_spots" not in day["sections"] and not set(day["sections"]) & set(cs.TREND_SECTIONS.values())
    assert day[csr.ALL]["w"] == 1                                            # only Value is a featured pick


def test_a_v9_page_carries_the_trend_rows_its_record_and_the_day():
    rows = _slate()
    since = {"n": 1444, "w": 812, "l": 632, "units": 11.0, "roi_pct": 0.8, "from": "2026-10-15", "through": "2026-11-29"}
    doc = cs.page_payload([{"sport": "nba", "date": "2026-12-01", "rows": rows, "games": [], "section_rules": 9,
                            "section_records": {"matchup_spots": since}}])["nba"]
    assert doc["section_rules"] == 9 and doc["sections"]["matchup_spots"] == []
    assert [rows[i]["player"] for i in doc["sections"]["matchup_spots_trend"]] == ["Rival", "Foe"]
    assert doc["retired_on"]["matchup_spots"] == "Dec 1"
    assert "1,444" in doc["section_records_text"]["matchup_spots"] or "1444" in doc["section_records_text"]["matchup_spots"]
    assert doc["game_sections"]["e2"]["matchup_spots"] == [] and len(doc["game_sections"]["e2"]["matchup_spots_trend"]) == 1


def test_the_record_keeps_matchups_under_its_own_name():
    rec = csr.season_record([], generated_at="2026-12-01T12:00:00+00:00")
    label = {s["key"]: s["label"] for s in rec["sections"]}
    assert label["matchup_spots"] == "Matchups (retired 12/1)" and rec["applies"]["matchup_spots"] == []


def test_the_page_shows_a_trend_display_under_v9_and_the_bet_section_before():
    page = (REPO / "syndicate" / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    assert ('if (rulesOf(d) >= 9 && (secs.matchup_spots_trend || []).length) html += sectionShell("matchup_spots_trend", '
            '"Matchups: his record against this opponent, a trend, not a pick"') in page
    assert 'withAfter("matchup_spots_trend", ids => matchupTable(d, ids))' in page
    assert "TREND_V9(d) + ONE_SIDED_V5 + RECORD(\"matchup_spots\")" in page
    assert re.search(r'from \$\{esc\(\(d\.retired_on \|\| \{\}\)\.matchup_spots \|\| "Dec 1"\)\} these rows no longer count', page)
    assert "1.7 points under it over 413 bets" in page
    # a v1-v8 sheet still draws the bet section (its rules leave `matchup_spots` filled)
    assert 'if ((secs.matchup_spots || []).length) html += sectionShell("matchups",' in page
