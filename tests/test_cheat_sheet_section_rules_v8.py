"""Cheat-sheet section rules v8 (todo 862, user 2026-11-29 "Yes, build v8"): `primary_lines` picks the main line's
side by the EV rule again, not the sim's side.

Evidence: .syndicate/findings_2026-11-27_cheat_sheet_optimization.md section 13 (the side-rule forward test
pre-registered in lanes.md `79e6ac347`). Every rule is pinned against v7 on the same rows (off != on).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from syndicate.features.shared import cheat_sheet_record as csr
from syndicate.features.shared import cheat_sheets as cs

REPO = Path(__file__).resolve().parents[1]


def _row(player, side, *, ev, projected=None, verdict="neutral", line=20.5, market="player_points", event_id="e1",
         p_market=0.5, **extra):
    f = {"games": 10, "hits": 5, "rate": 0.5}
    return {"player": player, "market": market, "side": side, "line": line, "projected": projected, "books_quoting": 5,
            "event_id": event_id, "commence_time": "2026-12-01T01:00:00Z",
            "check": {"verdict": verdict, "ev_market": ev, "price": -110, "p_market": p_market, "book": "fanduel",
                      "form5": {"games": 5, "hits": 2, "rate": 0.4}, "form10": f}} | extra


STRONG = {"games": 4, "hits": 4, "same_line": True}


def _slate():
    """Disagreement groups (the sim backs the over, the under has the better EV), an agreeing group and a no-sim group."""
    return [
        # 0/1: a disagreement; the UNDER carries a strong vs-opponent record -> Matchups only under v8
        _row("UnderRecord", "over", ev=-3.0, projected=24.0), _row("UnderRecord", "under", ev=1.0, projected=24.0, vs_opponent=STRONG),
        # 2/3: a disagreement; the OVER carries the record -> Matchups only under v7
        _row("OverRecord", "over", ev=-2.0, projected=24.0, market="player_rebounds", vs_opponent=STRONG),
        _row("OverRecord", "under", ev=0.5, projected=24.0, market="player_rebounds"),
        # 4/5: a disagreement where the sim's side is a Value row -> Value only under v7 (v8's side is not sim-backed)
        _row("ValueSim", "over", ev=2.5, projected=24.0, verdict="value", market="player_assists"),
        _row("ValueSim", "under", ev=3.0, projected=24.0, verdict="value", market="player_assists"),
        # 6/7: the sim and the EV agree on the over
        _row("Agree", "over", ev=3.0, projected=24.0, verdict="value", market="player_threes", line=2.5),
        _row("Agree", "under", ev=-4.0, projected=24.0, market="player_threes", line=2.5),
        # 8/9: no sim number: the EV side under every rule
        _row("NoSim", "over", ev=-1.0, market="player_blocks", line=1.5), _row("NoSim", "under", ev=0.5, market="player_blocks", line=1.5),
    ]


def test_v8_still_stands_in_the_current_version():
    assert cs.SECTION_RULES >= 8 and cs.EV_SIDE_FROM == "2026-11-30"   # v9 keeps v8's side rule
    assert cs.RETIRED_IN_V7 == ("consistency", "hot_streaks") and cs.RETIRED_IN_V6 == ("sim_edge",)   # they stand


def test_v8_picks_the_ev_side_where_the_sim_disagrees_and_nothing_else_moves():
    rows = _slate()
    side = lambda rules: {rows[i]["player"]: rows[i]["side"] for i in cs.primary_lines(rows, rules=rules)}
    v7, v8, v1 = side(7), side(8), side(1)
    assert v7 == {"UnderRecord": "over", "OverRecord": "over", "ValueSim": "over", "Agree": "over", "NoSim": "under"}
    assert v8 == {"UnderRecord": "under", "OverRecord": "under", "ValueSim": "under", "Agree": "over", "NoSim": "under"}
    assert v8 == v1                                                    # the rules-1 side choice, exactly
    locked = [dict(r) for r in rows]
    locked[0]["primary_locked"] = True                                 # a lock still wins outright under v8
    assert {locked[i]["player"]: locked[i]["side"] for i in cs.primary_lines(locked, rules=8)}["UnderRecord"] == "over"


def test_v8_sections_follow_the_ev_side_and_value_still_needs_the_sim():
    rows = _slate()
    v7, v8 = cs.sections(rows, rules=7), cs.sections(rows, rules=8)
    names = lambda s, key: sorted(rows[i]["player"] for i in s[key])
    assert names(v7, "matchup_spots") == ["OverRecord"] and names(v8, "matchup_spots") == ["UnderRecord"]   # off != on
    assert names(v7, "value") == ["Agree", "ValueSim"] and names(v8, "value") == ["Agree"]
    assert v8["sim_edge"] == [] and v8["consistency"] == [] and v8["hot_streaks"] == []           # v6 / v7 stand
    assert all(isinstance(rows[i]["projected"], float) for i in range(8))                          # rows keep the number


def _script(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("rules,want", [(7, "over"), (8, "under")])
def test_the_days_lock_follows_the_sheets_own_rules(rules, want):
    m = _script("build_cheat_sheets")
    rows = _slate()
    day = "2026-12-01"
    lock = m.lock_primaries(rows, None, selected=day, today=day, at="2026-12-01T14:30:00Z", rules=rules)
    held = [v for k, v in lock.items() if "underrecord" in k.lower()]
    assert len(held) == 1 and held[0]["side"] == want
    # rules=None keeps the old call working: the current version's side
    rows2 = _slate()
    lock2 = m.lock_primaries(rows2, None, selected=day, today=day, at="2026-12-01T14:30:00Z")
    assert [v for k, v in lock2.items() if "underrecord" in k.lower()][0]["side"] == "under"


@pytest.mark.parametrize("rules,want", [(7, {"OverRecord", "ValueSim", "Agree"}), (8, {"UnderRecord", "Agree"})])
def test_the_record_counts_the_side_each_days_rules_chose(rules, want):
    sc = _script("cheat_sheet_scorecard")
    rows = _slate()
    sheet = {"sport": "nba", "date": "2026-12-01", "rows": rows, "games": [], "section_rules": rules}
    rec = {"props": {cs.prop_result_key(r): {"y": 1.0} for r in rows}, "lines": {}, "picks": {}, "counts": {}}
    bets = sc.day_bets(sheet, rec, None)
    assert sc.check_day(bets, csr.day_record(sheet, rec, None)) == []      # the scorecard is the record's own tally
    keys = {cs.pick_result_key(r): (r["player"], r["side"]) for r in rows}
    every = {keys[b["key"]] for b in bets if b["section"] == csr.ALL}
    assert {p for p, _s in every} == want
    if rules == 8:
        assert ("UnderRecord", "under") in every and ("OverRecord", "over") not in every


def test_the_page_says_the_side_rule_changed_on_a_v8_sheet():
    doc = cs.page_payload([{"sport": "nba", "date": "2026-12-01", "rows": _slate(), "games": [], "section_rules": 8}])["nba"]
    assert doc["ev_side_from"] == "Nov 30" and doc["section_rules"] == 8
    page = (REPO / "syndicate" / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    assert "if (rulesOf(d) >= 8) html += " in page
    assert "From ${esc(d.ev_side_from || \"Nov 30\")} each player's line shows the side whose best price beats its no-vig fair by more" in page
    assert "the sim's side lost to the better-priced side (-11.7% against +7.6%)" in page
