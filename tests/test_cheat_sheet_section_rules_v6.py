"""Cheat-sheet section rules v6 (todo #862, user 2026-11-29 "Yes, build v6"): "Sim vs the line" stops featuring.

Evidence: .syndicate/findings_2026-11-27_cheat_sheet_optimization.md section 11 (the forward verdict pre-registered in
lanes.md `98c8d946f`). Every rule is pinned against v5 on the same rows (off != on); the build's stamp is driven
through `main` by test_cheat_sheet_section_rules_v5 (it stamps `cs.SECTION_RULES`).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from syndicate.features.shared import cheat_sheet_record as csr
from syndicate.features.shared import cheat_sheets as cs

REPO = Path(__file__).resolve().parents[1]


def _row(player, side="over", line=20.5, *, projected=None, verdict="neutral", ev=0.0, price=-110, market="player_points",
         books=5, form10=(10, 5), event_id="e1", p_market=0.5, **extra):
    f5 = {"games": 5, "hits": min(5, form10[1]), "rate": min(5, form10[1]) / 5}
    f10 = {"games": form10[0], "hits": form10[1], "rate": form10[1] / form10[0]}
    return {"player": player, "market": market, "side": side, "line": line, "projected": projected, "books_quoting": books,
            "event_id": event_id, "commence_time": "2026-11-30T01:00:00Z",
            "check": {"verdict": verdict, "ev_market": ev, "price": price, "p_market": p_market, "book": "fanduel",
                      "form5": f5, "form10": f10}} | extra


def _slate():
    """A sim-backed row in Sim vs the line AND Value, a sim-only row, a consistency row and a matchup row."""
    strong = {"games": 4, "hits": 4, "same_line": True}
    return [_row("Both", projected=24.0, verdict="value", ev=4.0),                       # sim +17%, a value row
            _row("SimOnly", projected=23.0, market="player_rebounds", line=8.5),          # sim +171%, nothing else
            _row("Steady", form10=(10, 9), market="player_assists", line=5.5, projected=5.0),  # sim against it
            _row("Rival", vs_opponent=strong, market="player_threes", line=2.5, event_id="e2")]


def test_v6_still_stands_in_the_current_version():
    assert cs.SECTION_RULES >= 6 and cs.RETIRED_IN_V6 == ("sim_edge",)     # v7 keeps v6's retirement
    assert cs.RETIRED_SECTIONS["sim_edge"] == "2026-11-30"
    assert cs.RETIRED_IN_V5 == ("pvp_skaters", "pvp_receivers")             # v5's retirements stand


def test_v6_retires_sim_vs_the_line_and_changes_nothing_else():
    rows = _slate()
    v5, v6 = cs.sections(rows, rules=5), cs.sections(rows, rules=6)
    names = lambda s, key: {rows[i]["player"] for i in s[key]}
    assert names(v5, "sim_edge") == {"Both", "SimOnly"} and v6["sim_edge"] == []       # off != on
    for key in set(v5) - {"sim_edge"}:
        assert v6[key] == v5[key], key                                                # every other section unchanged
    assert names(v6, "value") == {"Both"}                                             # Value keeps "needs the sim" (v2)
    assert names(v6, "consistency") == {"Steady"} and names(v6, "matchup_spots") == {"Rival"}
    assert cs.primary_lines(rows, rules=6) == cs.primary_lines(rows, rules=5)
    assert all(isinstance(r["projected"], float) for r in rows if r["player"] != "Rival")   # the rows keep the number


def test_a_v5_day_keeps_its_section_and_a_v6_day_carries_its_record_for_the_note():
    rows = _slate()
    since = {"n": 365, "w": 179, "l": 186, "units": -31.3, "roi_pct": -8.6, "from": "2026-11-13", "through": "2026-11-28"}
    payload = lambda rules: cs.page_payload([{"sport": "nba", "date": "2026-11-30", "rows": rows, "games": [],
                                              "section_rules": rules, "sim_edge_record": since}])["nba"]
    v5, v6 = payload(5), payload(6)
    assert [rows[i]["player"] for i in v5["sections"]["sim_edge"]] == ["SimOnly", "Both"]   # biggest gap first
    assert v6["sections"]["sim_edge"] == [] and v6["section_rules"] == 6
    # the retirement note prints the section's own record: before launch and since
    assert "1,251 bets, ROI +8.0%" in v6["sim_edge_measured"]
    assert "Since launch, official sheets Nov 13 - Nov 28: 365 bets (179-186), ROI -8.6%" in v6["sim_edge_measured"]


def _script(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("rules,want", [(5, {"Both", "SimOnly"}), (6, set())])
def test_the_record_counts_sim_vs_the_line_only_on_a_day_that_featured_it(rules, want):
    sc = _script("cheat_sheet_scorecard")
    rows = _slate()
    sheet = {"sport": "nba", "date": "2026-11-30", "rows": rows, "games": [], "section_rules": rules}
    rec = {"props": {cs.prop_result_key(r): {"y": 1.0} for r in rows}, "lines": {}, "picks": {}, "counts": {}}
    bets = sc.day_bets(sheet, rec, None)
    day = csr.day_record(sheet, rec, None)
    assert sc.check_day(bets, day) == []                                    # the scorecard is the record's own tally
    keys = {cs.pick_result_key(r): r["player"] for r in rows}
    assert {keys[b["key"]] for b in bets if b["section"] == "sim_edge"} == want
    # the bet both sections featured stays on the record once, through Value
    assert sum(1 for b in bets if b["section"] == csr.ALL and keys[b["key"]] == "Both") == 1


def test_the_record_keeps_the_section_under_its_own_name():
    rec = csr.season_record([], generated_at="2026-11-30T12:00:00+00:00")
    label = {s["key"]: s["label"] for s in rec["sections"]}
    assert label["sim_edge"] == "Sim vs the line (retired 11/30)" and rec["applies"]["sim_edge"] == []


def test_the_page_shows_the_note_under_v6_and_the_sims_number_on_every_prop():
    page = (REPO / "syndicate" / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    assert 'if (rulesOf(d) >= 2 && rulesOf(d) < 6) html += sectionShell("sim_edge", "Sim vs the line"' in page
    assert "if (rulesOf(d) >= 6) html += " in page and "Sim vs the line is no longer a featured section (from Nov 30)" in page
    assert "${esc(d.sim_edge_measured || \"\")} The sim's projection still shows on every prop" in page
    assert '["model", "Model"], ["sim", "Sim projects"]' in page and '<td class="n">${simCell(r)}</td>' in page
    assert 'case "sim": { const e = simEdgeOf(r);' in page
