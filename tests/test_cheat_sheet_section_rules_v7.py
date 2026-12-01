"""Cheat-sheet section rules v7 (todo 862, user 2026-11-29 "Yes, build v7"): "Consistency" and "Hot streaks" stop
counting as picks and stay on the page as trend displays.

Evidence: .syndicate/findings_2026-11-27_cheat_sheet_optimization.md section 12 (the forward verdict pre-registered in
lanes.md `cca4f9ef4`). Every rule is pinned against v6 on the same rows (off != on): the record, the scorecard and the
review count only `cheat_sheet_record.FEATURED` keys, and the trend keys are not among them.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from syndicate.features.shared import cheat_sheet_record as csr
from syndicate.features.shared import cheat_sheets as cs

REPO = Path(__file__).resolve().parents[1]


def _row(player, side="over", line=20.5, *, projected=None, verdict="neutral", ev=0.0, price=-110, market="player_points",
         form10=(10, 5), form5=None, event_id="e1", p_market=0.5, **extra):
    h5 = form5 if form5 is not None else min(5, form10[1])
    f5 = {"games": 5, "hits": h5, "rate": h5 / 5}
    f10 = {"games": form10[0], "hits": form10[1], "rate": form10[1] / form10[0]}
    return {"player": player, "market": market, "side": side, "line": line, "projected": projected, "books_quoting": 5,
            "event_id": event_id, "commence_time": "2026-12-01T01:00:00Z",
            "check": {"verdict": verdict, "ev_market": ev, "price": price, "p_market": p_market, "book": "fanduel",
                      "form5": f5, "form10": f10}} | extra


def _slate():
    """A streak row that is also a consistency row, a consistency-only row, a value row and a matchup row."""
    strong = {"games": 4, "hits": 4, "same_line": True}
    return [_row("Streak", verdict="streak_priced_in", form10=(10, 9), market="player_assists", line=5.5),
            _row("Steady", form10=(10, 8), form5=3, market="player_rebounds", line=8.5),
            _row("Value", projected=24.0, verdict="value", ev=4.0),
            _row("Rival", vs_opponent=strong, market="player_threes", line=2.5, event_id="e2")]


def test_v7_still_stands_in_the_current_version():
    assert cs.SECTION_RULES >= 7 and cs.RETIRED_IN_V7 == ("consistency", "hot_streaks")
    assert {k: cs.TREND_SECTIONS[k] for k in cs.RETIRED_IN_V7} == {"consistency": "consistency_trend",
                                                                  "hot_streaks": "hot_streaks_trend"}   # v9 adds Matchups
    assert cs.RETIRED_SECTIONS["consistency"] == cs.RETIRED_SECTIONS["hot_streaks"] == "2026-11-30"
    assert cs.RETIRED_IN_V6 == ("sim_edge",) and cs.RETIRED_IN_V5 == ("pvp_skaters", "pvp_receivers")   # they stand
    featured = {k for k, _label in csr.FEATURED}
    assert not featured & set(cs.TREND_SECTIONS.values())       # no reader of the record can count a trend row
    assert all(len(k) <= 24 and k.replace("_", "").isalpha() for k in cs.TREND_SECTIONS.values())   # a postable key


def test_v7_moves_the_form_rows_to_the_trend_keys_and_changes_nothing_else():
    rows = _slate()
    v6, v7 = cs.sections(rows, rules=6), cs.sections(rows, rules=7)
    names = lambda s, key: [rows[i]["player"] for i in s[key]]
    assert names(v6, "consistency") == ["Streak", "Steady"] and names(v6, "hot_streaks") == ["Streak"]
    assert v7["consistency"] == [] and v7["hot_streaks"] == []                        # off != on
    assert v7["consistency_trend"] == v6["consistency"] and v7["hot_streaks_trend"] == v6["hot_streaks"]
    assert v6["consistency_trend"] == [] and v6["hot_streaks_trend"] == []             # a v6 sheet shows no trend block
    moved = {"consistency", "hot_streaks", "consistency_trend", "hot_streaks_trend"}
    for key in set(v6) - moved:
        assert v7[key] == v6[key], key                                                # every other section unchanged
    assert names(v7, "value") == ["Value"] and names(v7, "matchup_spots") == ["Rival"]
    assert cs.primary_lines(rows, rules=7) == cs.primary_lines(rows, rules=6)


def _script(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("rules,want", [(6, {"Streak", "Steady"}), (7, set())])
def test_the_record_counts_the_form_rows_only_on_a_day_that_featured_them(rules, want):
    sc = _script("cheat_sheet_scorecard")
    rows = _slate()
    sheet = {"sport": "nba", "date": "2026-12-01", "rows": rows, "games": [], "section_rules": rules}
    rec = {"props": {cs.prop_result_key(r): {"y": 1.0} for r in rows}, "lines": {}, "picks": {}, "counts": {}}
    bets = sc.day_bets(sheet, rec, None)
    day = csr.day_record(sheet, rec, None)
    assert sc.check_day(bets, day) == []                                    # the scorecard is the record's own tally
    keys = {cs.pick_result_key(r): r["player"] for r in rows}
    assert {keys[b["key"]] for b in bets if b["section"] in ("consistency", "hot_streaks")} == want
    every = {keys[b["key"]] for b in bets if b["section"] == csr.ALL}
    assert every == {"Value", "Rival"} | want                               # All featured picks drops the trend rows
    assert not set(day["sections"]) & set(cs.TREND_SECTIONS.values())
    review = _script("review_cheat_sheets")
    assert {b["section"] for b in review.featured_bets(sheet, rec)} & {"consistency", "hot_streaks"} == (
        {"consistency", "hot_streaks"} if want else set())


def test_a_v7_page_carries_the_trend_rows_their_records_and_the_day():
    rows = _slate()
    since = {"n": 868, "w": 454, "l": 414, "units": -57.1, "roi_pct": -6.6, "from": "2026-10-15", "through": "2026-11-29"}
    doc = cs.page_payload([{"sport": "nba", "date": "2026-12-01", "rows": rows, "games": [], "section_rules": 7,
                            "section_records": {"consistency": since, "hot_streaks": since}}])["nba"]
    assert doc["section_rules"] == 7 and doc["sections"]["consistency"] == [] and doc["sections"]["hot_streaks"] == []
    assert [rows[i]["player"] for i in doc["sections"]["consistency_trend"]] == ["Streak", "Steady"]
    assert [rows[i]["player"] for i in doc["sections"]["hot_streaks_trend"]] == ["Streak"]
    assert doc["retired_on"]["consistency"] == doc["retired_on"]["hot_streaks"] == "Nov 30"
    assert "868" in doc["section_records_text"]["consistency"]                # the header still says its record
    games = doc["game_sections"]["e1"]
    assert games["consistency"] == [] and len(games["consistency_trend"]) == 2


def test_the_record_keeps_both_sections_under_their_own_names():
    rec = csr.season_record([], generated_at="2026-11-30T12:00:00+00:00")
    label = {s["key"]: s["label"] for s in rec["sections"]}
    assert label["consistency"] == "Consistency (retired 11/30)" and rec["applies"]["consistency"] == []
    assert label["hot_streaks"] == "Hot streaks (retired 11/30)" and rec["applies"]["hot_streaks"] == []


def test_the_page_shows_trend_displays_under_v7_and_bet_sections_before():
    page = (REPO / "syndicate" / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    assert 'if (key === "hot_streaks" && rulesOf(d) >= 7) {' in page and 'key = "hot_streaks_trend";' in page
    assert 'title = "Hot streaks: a trend, not a pick";' in page and "blurb += RECORD(recordKey);" in page
    assert ('if (rulesOf(d) >= 7 && (secs.consistency_trend || []).length) html += sectionShell("consistency_trend", '
            '"Consistency: recent hit rates, a trend, not a pick"') in page
    assert 'withAfter("consistency_trend", ids => consistencyTable(d, ids))' in page
    assert "Shown for the trend, not as a pick: from ${esc((d.retired_on || {})[key] || \"Nov 30\")}" in page
    # a v1-v6 sheet still draws the bet section (its rules leave `consistency` filled)
    assert 'if ((secs.consistency || []).length) html += sectionShell("consistency", "Consistency: recent hit rates",' in page
