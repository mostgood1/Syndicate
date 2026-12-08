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
