"""The shared cell grade's readers (lane product-optimization-program; Amyn 2026-12-08 "yes to both",
docs/ai_context/unify_greens_design.md Part 2). Off (absent) changes nothing; shadow carries the grade beside today's
answer; on reads it. Reachability first: each surface, off vs on."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import bet_slip
from syndicate.features.shared import cell_grades as cg

NOW = datetime(2026, 12, 8, 20, 0, tzinfo=timezone.utc)
STRICT = {"rail_rules": {
    "G1_ncaab_totals_first": {"cell_key": "ncaab|totals|full|live", "pass": True, "brier_diff": -0.045,
                              "ci95": [-0.052, -0.038], "lodo": -0.04, "games": 429, "dates": 19, "rows": 900,
                              "as_of": "2026-12-08T19:00:00+00:00"},
    "Y_wncaab_totals": {"cell_key": "wncaab|totals|full|live", "pass": False, "brier_diff": -0.019,
                        "ci95": [-0.041, 0.003], "lodo": 0.001, "games": 140, "dates": 18, "rows": 400,
                        "as_of": "2026-12-08T19:00:00+00:00"}}}


def _doc(rows, generated=NOW):
    return cg.build(rows, {}, now=generated, strict=STRICT)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(cg.READERS_ENV, raising=False)


def test_reader_mode():
    env = {cg.READERS_ENV: "bet_slip=shadow, rail=on,cheat_sheets=typo"}
    assert cg.reader_mode("bet_slip", env) == "shadow" and cg.reader_mode("rail", env) == "on"
    assert cg.reader_mode("cheat_sheets", env) == "shadow" and cg.reader_mode("decision_engine", env) == "off"
    assert cg.reader_mode("rail", {}) == "off"


def test_rail_rule_rows_are_strict_and_graded():
    rows = {r["rule"]: r for r in cg.rows_from_rail_rules(STRICT)}
    g1, wn = rows["rail:G1_ncaab_totals_first"], rows["rail:Y_wncaab_totals"]
    assert g1["status"] == cg.PROVEN_BEATS and "strict_ok" in g1["flags"]
    assert wn["status"] == cg.PARITY
    doc = _doc(cg.rows_from_rail_rules(STRICT))
    # apply_strict leaves rail rows alone (they ARE the strict read)
    assert {r["rule"]: r["status"] for r in doc["rows"]}["rail:G1_ncaab_totals_first"] == cg.PROVEN_BEATS


def test_grade_for_most_cautious_and_versions():
    a = cg._row(cell_key="nba|sheet|full|pregame", rule="sheet:value@v3", venue="b", window="w", bets=200, games=60,
                dates=None, metrics={"clv_pct": cg.metric(2, [1, 3])}, source="sheets", artifact="x", as_of="t",
                family_pass=True)
    b = dict(a, rule="sheet:value@v9", status=cg.PARITY)
    c = dict(a, rule="model", status=cg.PROVEN_LOSES)
    doc = {"rows": [a, b, c], "generated_at": "t"}
    assert cg.grade_for("nba|sheet|full|pregame", doc=doc)["status"] == cg.PROVEN_LOSES
    assert cg.grade_for("nba|sheet|full|pregame", "sheet:value@", doc=doc)["rule"] == "sheet:value@v9"
    assert cg.grade_for("nba|sheet|full|pregame", "sheet:value@v3", doc=doc)["status"] == cg.PROVEN_BEATS
    assert cg.grade_for("nhl|x|full|pregame", doc=doc) is None


def test_load_latest_expires(tmp_path):
    path = tmp_path / "cell_grades_latest.json"
    path.write_text(json.dumps(_doc([], generated=NOW)), encoding="utf-8")
    assert cg.load_latest(now=NOW + timedelta(hours=1), path=path) is not None
    assert cg.load_latest(now=NOW + timedelta(hours=73), path=path) is None
    assert cg.load_latest(path=tmp_path / "missing.json") is None


def test_bet_slip_grade_level_is_a_ceiling():
    assert bet_slip.grade_level("bet", cg.PROVEN_BEATS) == "bet"
    assert bet_slip.grade_level("bet", cg.PARITY) == "lean" and bet_slip.grade_level("bet", None) == "lean"
    assert bet_slip.grade_level("lean", cg.PROVEN_LOSES) == "shadow"
    assert bet_slip.grade_level("lean", cg.PARITY) == "lean"  # never raised
    assert bet_slip.grade_level("paper", cg.PROVEN_LOSES) == "paper"


def test_bet_slip_off_shadow_on(monkeypatch):
    doc = _doc(cg.rows_from_rail_rules(STRICT))
    monkeypatch.setattr(cg, "load_latest", lambda *a, **k: doc)
    rule = next(r for r in bet_slip.RULES if r.id == "L_ncaab_totals_first")
    counts: dict = {}
    assert bet_slip._grade_fields(rule, "bet", counts) == ({}, rule.record)
    monkeypatch.setenv(cg.READERS_ENV, "bet_slip=shadow")
    fields, text = bet_slip._grade_fields(rule, "bet", counts)
    assert fields["grade_status"] == cg.PROVEN_BEATS and "grade_level" not in fields and text == rule.record
    nhl = next(r for r in bet_slip.RULES if r.id == "P_nhl_assists")
    fields, _ = bet_slip._grade_fields(nhl, "bet", counts)
    assert fields["grade_status"] is None and fields["grade_level"] == "lean"
    assert counts["grade_would_lower_level"] == 1


def test_rail_cells_shared_columns(monkeypatch):
    from syndicate.blueprints import model_scorecard as ms
    sc = {"windows": {"28d": {"cells": [{"sport": "ncaab", "market": "totals", "segment": "full", "phase": "live",
                                          "verdict": "beats_market"}], "price_cells": []}}}
    assert "shared_mode" not in ms.rail_cells(sc)
    doc = _doc(cg.rows_from_rail_rules(STRICT))
    monkeypatch.setattr(cg, "load_latest", lambda *a, **k: doc)
    monkeypatch.setenv(cg.READERS_ENV, "rail=on")
    out = ms.rail_cells(sc)
    assert out["shared_mode"] == "on"
    assert out["cells"]["ncaab|totals|full"]["shared"]["status"] == cg.PROVEN_BEATS
    assert out["shared_rules"]["Y_wncaab_totals"]["status"] == cg.PARITY


def test_cheat_sheet_record_grades(monkeypatch):
    from syndicate.blueprints import cheat_sheets as bp
    assert bp._shared_sheet_grades() == {}
    row = cg._row(cell_key="nba|sheet|full|pregame", rule="sheet:value@v9", venue="best_price", window="w", bets=50,
                  games=19, dates=None, metrics={"clv_pct": cg.metric(2, [1, 3])}, source="sheets", artifact="x",
                  as_of="2026-12-08")
    old = dict(row, rule="sheet:value@v1", status=cg.PROVEN_BEATS)
    monkeypatch.setattr(cg, "load_latest", lambda *a, **k: {"rows": [old, row]})
    monkeypatch.setenv(cg.READERS_ENV, "cheat_sheets=on")
    got = bp._shared_sheet_grades()
    assert got["shared_mode"] == "on" and got["shared_grades"]["nba|value"]["status"] == cg.INSUFFICIENT


def _static(key, status, games):
    return {"cell_key": key, "rule": "registry", "status": status, "status_basis": "registry", "flags": ["static"],
            "sample": {"games": games}, "metrics": {}, "source": {"system": "registry", "as_of": None}}


def _dated(key, status, rule="scorecard"):
    return {"cell_key": key, "rule": rule, "status": status, "status_basis": "x", "flags": [],
            "sample": {"games": 200}, "metrics": {}, "source": {"system": rule, "as_of": "2026-12-08"}}


def test_static_row_under_floor_never_vetoes():
    from syndicate.features.shared import cell_grades as cg
    doc = {"rows": [_static("nfl|spreads|full|pregame", cg.PROVEN_LOSES, 15),
                    _dated("nfl|spreads|full|pregame", cg.UNPROVEN)]}
    g = cg.grade_for("nfl|spreads|full|pregame", doc=doc)
    assert g["status"] == cg.UNPROVEN


def test_decided_dated_row_supersedes_static_but_thin_one_does_not():
    from syndicate.features.shared import cell_grades as cg
    k = "nfl|receptions|full|pregame"
    big = _static(k, cg.PROVEN_LOSES, 2542)
    assert cg.grade_for(k, doc={"rows": [big, _dated(k, cg.UNPROVEN)]})["status"] == cg.PROVEN_LOSES
    assert cg.grade_for(k, doc={"rows": [big, _dated(k, cg.INSUFFICIENT)]})["status"] == cg.PROVEN_LOSES
    assert cg.grade_for(k, doc={"rows": [big, _dated(k, cg.PARITY)]})["status"] == cg.PARITY
    beats = _dated(k, cg.PROVEN_BEATS)
    beats["metrics"] = {"clv_pct": {"value": 1.2, "ci95": [0.4, 2.0]}}
    assert cg.grade_for(k, doc={"rows": [big, beats]})["status"] == cg.PROVEN_BEATS
    # among dated rows the most cautious still wins
    assert cg.grade_for(k, doc={"rows": [big, beats, _dated(k, cg.PROVEN_LOSES, "slip")]}
                        )["status"] == cg.PROVEN_LOSES


def test_lifting_static_to_beats_needs_price_evidence():
    from syndicate.features.shared import cell_grades as cg
    k = "soccer|player_shots|full|pregame"
    big = _static(k, cg.PROVEN_LOSES, 143)
    brier_win = _dated(k, cg.PROVEN_BEATS)
    brier_win["metrics"] = {"brier_skill": {"value": 0.005, "ci95": [0.003, 0.007]}}
    assert cg.grade_for(k, doc={"rows": [big, brier_win]})["status"] == cg.PARITY
    roi_win = _dated(k, cg.PROVEN_BEATS, "slip")
    roi_win["metrics"] = {"roi_pct": {"value": 4.0, "ci95": [1.0, 7.0]}}
    assert cg.grade_for(k, doc={"rows": [big, roi_win]})["status"] == cg.PROVEN_BEATS
    # with no static row in the cell nothing is capped
    assert cg.grade_for(k, doc={"rows": [brier_win]})["status"] == cg.PROVEN_BEATS


def _sc(cell, pbf=()):
    return {"generated_at": "2026-12-09T13:43:00Z",
            "windows": {"28d": {"cells": [cell], "price_cells": [], "price_by_fair_method": list(pbf)}}}


def _cell(sport, market, **kw):
    base = {"sport": sport, "market": market, "segment": "full", "phase": "pregame", "brier_diff": -0.005,
            "ci95": [-0.007, -0.003], "games": 200, "dates": 17, "lodo_stable": True, "verdict": "beats_market",
            "market_brier": 0.11, "model_brier": 0.105}
    base.update(kw)
    return base


def test_scorecard_model_side_roi_loss_is_a_conflict():
    from syndicate.features.shared import cell_grades as cg
    row = cg.rows_from_scorecard(_sc(_cell("nhl", "player_points", roi_model_side=-0.22,
                                               roi_ci95=[-0.38, -0.04], roi_games=118)), None, "x")[0]
    assert row["status"] == cg.UNPROVEN and "conflict" in row["flags"]
    ok = cg.rows_from_scorecard(_sc(_cell("nhl", "player_points", roi_model_side=0.2,
                                              roi_ci95=[0.01, 0.49], roi_games=31)), None, "x")[0]
    assert ok["status"] == cg.PROVEN_BEATS


def test_one_sided_baseline_cannot_make_proven_beats():
    from syndicate.features.shared import cell_grades as cg
    row = cg.rows_from_scorecard(_sc(_cell("soccer", "player_goal_scorer_anytime")), None, "x")[0]
    assert row["status"] == cg.UNPROVEN and "one_sided_baseline" in row["flags"]
    pbf = [{"sport": "nhl", "market": "goals", "segment": "full", "phase": "pregame",
            "fair_method": "book_margin_model", "priced_rows": 900},
           {"sport": "nhl", "market": "goals", "segment": "full", "phase": "pregame",
            "fair_method": "consensus", "priced_rows": 100}]
    row = cg.rows_from_scorecard(_sc(_cell("nhl", "goals"), pbf), None, "x")[0]
    assert "one_sided_baseline" in row["flags"] and row["status"] != cg.PROVEN_BEATS
    two = cg.rows_from_scorecard(_sc(_cell("nba", "player_points")), None, "x")[0]
    assert two["status"] == cg.PROVEN_BEATS and "one_sided_baseline" not in two["flags"]


def test_grade_for_matches_across_market_spellings():
    from syndicate.features.shared import cell_grades as cg

    assert cg.canonical_cell_key("NFL|Passing Yards|full|pregame") == "nfl|passing_yards|full|pregame"
    assert cg.canonical_cell_key("nhl|player_goals|full|live") == "nhl|goals|full|live"
    assert cg.canonical_cell_key("nba|player_points|full|live") == "nba|player_points|full|live"  # NBA keeps it
    doc = {"generated_at": "2026-12-10T12:45:01Z", "rows": [
        {"cell_key": "nfl|passing yards|full|pregame", "rule": "model", "status": "PARITY", "status_basis": "roi CI spans 0",
         "metrics": {}, "sample": {"games": 60}, "flags": [], "source": {"system": "scorecard", "as_of": "2026-12-10"}},
        {"cell_key": "nfl|passing_yards|full|pregame", "rule": "registry", "status": "PROVEN_LOSES",
         "status_basis": "registry", "metrics": {}, "sample": {"games": 200}, "flags": [],
         "source": {"system": "registry", "as_of": "2026-12-10"}}]}
    g = cg.grade_for("nfl|passing yards|full|pregame", doc=doc)
    assert g["rows"] == 2


def test_reason_line_skips_a_metric_with_no_value():
    from syndicate.features.shared import cell_grades as cg

    row = {"status": "INSUFFICIENT", "metrics": {"clv_pct": {"value": None, "ci95": None},
                                                "roi_pct": {"value": 2.5, "ci95": [-1, 6]}}, "sample": {"games": 12}}
    assert "ROI +2.5" in cg.reason_line(row)


def test_slip_rows_read_the_record_shape_bet_slip_writes():
    from syndicate.features.shared import cell_grades as cg

    rec = {"generated_at": "2026-12-10T14:22:46Z", "rules": {"P_nhl_assists": {
        "shown": 147, "graded": 99, "games": 13, "roi_pct": 8.68, "roi_lo95": -14.48, "roi_hi95": 31.85,
        "clv_pct": 1.09, "clv_n": 147}}}
    row = cg.rows_from_slip(rec, "record.json")[0]
    assert row["cell_key"] == "nhl|assists|full|pregame" and row["rule"] == "slip:P_nhl_assists"
    assert row["metrics"]["roi_pct"]["value"] == 8.68 and row["metrics"]["roi_pct"]["ci95"] == [-14.48, 31.85]
    assert row["metrics"]["clv_pct"]["value"] == 1.09


def test_insufficient_row_does_not_outvote_a_decided_one():
    from syndicate.features.shared import cell_grades as cg

    def r(key, status, games):
        return {"cell_key": key, "rule": "model", "status": status, "status_basis": "", "metrics": {},
                "sample": {"games": games}, "flags": [], "source": {"system": "scorecard", "as_of": "2026-12-10"}}
    doc = {"rows": [r("nhl|points|full|pregame", "PARITY", 200), r("nhl|player_points|full|pregame", "INSUFFICIENT", 9)]}
    assert cg.grade_for("nhl|points|full|pregame", doc=doc)["status"] == "PARITY"
    doc = {"rows": [r("nhl|points|full|pregame", "INSUFFICIENT", 9)]}
    assert cg.grade_for("nhl|points|full|pregame", doc=doc)["status"] == "INSUFFICIENT"
