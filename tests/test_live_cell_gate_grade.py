"""live_cell_gate shared-grade reader (lane live-paper-first-gate): SYNDICATE_CELL_GRADE_READERS decision_engine=."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from syndicate.features.shared import cell_grades
from syndicate.features.shared import live_cell_gate as g
from tests.test_live_cell_gate import NOW, _twin

CELL = "kalshi|nba|spread|pregame"
READERS = cell_grades.READERS_ENV


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for key in (g.MODE_ENV, g.START_ENV, g.VETO_ENV, READERS):
        monkeypatch.delenv(key, raising=False)
    g.reset_cache()
    cell_grades._LATEST_CACHE.clear()
    yield
    g.reset_cache()
    cell_grades._LATEST_CACHE.clear()


def _tripped():
    at = NOW - timedelta(days=20)
    return {"cells": {CELL: {"status": "tripped", "tripped_at": g._iso(at), "trip": {"reason": "loss"},
                             "armed_since": None}}}, _twin(200, 50, at)


def _doc(rows, generated=NOW):
    return {"generated_at": g._iso(generated), "expires_at": g._iso(generated + timedelta(hours=72)),
            "rows": [{"cell_key": k, "rule": "model", "status": s, "status_basis": "t", "flags": [],
                      "metrics": {}, "sample": {}, "source": {}} for k, s in rows]}


def _grades(rows, mode="on"):
    return {"doc": _doc(rows), "unknown": None, "mode": mode}


def test_off_the_twin_alone_re_arms():
    state, twin = _tripped()
    assert g.evaluate(twin, state, NOW, grades=None)[0]["cells"][CELL]["status"] == "armed"


def test_family_mapping_takes_the_most_cautious_market():
    doc = _doc([("nba|spreads|full|pregame", "PARITY"), ("nba|alternate_spreads|full|pregame", "PROVEN_LOSES"),
                ("nba|spreads|full|live", "PROVEN_LOSES"), ("nba|spreads|h1|pregame", "PROVEN_LOSES"),
                ("nba|totals|full|pregame", "PROVEN_LOSES"), ("nfl|spreads|full|pregame", "PROVEN_LOSES")])
    grade = g.grade_of_cell(CELL, doc)
    assert grade["status"] == "PROVEN_LOSES" and grade["cell_key"] == "nba|alternate_spreads|full|pregame"
    assert grade["grade_cells"] == 2
    assert g.grade_of_cell("kalshi|nba|spread|in_game", doc)["cell_key"] == "nba|spreads|full|live"
    assert g.grade_of_cell("kalshi|nba|prop|pregame", doc) is None
    sheet = _doc([("soccer|sheet|full|pregame", "PROVEN_LOSES"), ("soccer|*|full|pregame", "PROVEN_LOSES")])
    assert g.grade_of_cell("polymarket|soccer|other|pregame", sheet) is None


@pytest.mark.parametrize("status", ["PARITY", "UNPROVEN", "INSUFFICIENT", "PROVEN_BEATS"])
def test_on_a_present_grade_short_of_losing_lets_the_twin_re_arm(status):
    state, twin = _tripped()
    new, _ = g.evaluate(twin, state, NOW, grades=_grades([("nba|spreads|full|pregame", status)]))
    assert new["cells"][CELL]["status"] == "armed"


def test_on_a_losing_grade_blocks_the_re_arm():
    state, twin = _tripped()
    new, events = g.evaluate(twin, state, NOW, grades=_grades([("nba|spreads|full|pregame", "PROVEN_LOSES")]))
    entry = new["cells"][CELL]
    assert entry["status"] == "tripped" and entry["grade_blocked"]["reason"] == "cell_grade_loses"
    assert [e["event"] for e in events] == ["CELL_REARM_GRADE_BLOCKED"]


def test_on_no_grade_is_no_evidence_and_blocks():
    state, twin = _tripped()
    for grades in (_grades([("nfl|spreads|full|pregame", "PARITY")]),
                   {"doc": None, "unknown": "no current cell grade", "mode": "on"}):
        entry = g.evaluate(twin, state, NOW, grades=grades)[0]["cells"][CELL]
        assert entry["status"] == "tripped"
        assert entry["grade_blocked"]["reason"].startswith(("cell_grade_missing", "grade_unknown"))


def test_shadow_records_and_changes_nothing():
    state, twin = _tripped()
    new, events = g.evaluate(twin, state, NOW,
                             grades=_grades([("nba|spreads|full|pregame", "PROVEN_LOSES")], mode="shadow"))
    entry = new["cells"][CELL]
    assert entry["status"] == "armed" and entry["grade_shadow"]["would_block"] == "cell_grade_loses"
    assert [e["event"] for e in events] == ["CELL_REARM_GRADE_SHADOW", "CELL_REARM"]


def test_the_grade_never_trips_an_armed_cell():
    state = {"cells": {CELL: {"status": "armed", "armed_since": None}}}
    grades = _grades([("nba|spreads|full|pregame", "PROVEN_LOSES")])
    assert g.evaluate([], state, NOW, grades=grades)[0]["cells"][CELL]["status"] == "armed"


def test_refresh_reads_the_grade_only_for_the_decision_engine_reader(tmp_path, monkeypatch):
    state, twin = _tripped()
    path = tmp_path / "cell_grades_latest.json"
    path.write_text(json.dumps(_doc([("nba|spreads|full|pregame", "PROVEN_LOSES")])), encoding="utf-8")
    real = cell_grades.load_latest
    monkeypatch.setattr(cell_grades, "load_latest", lambda now=None, path=path: real(now=now, path=path))
    kw = dict(force=True, now=NOW, orders_fn=lambda: twin, read_state_fn=lambda: (state, True),
              write_state_fn=lambda s: None)
    assert g.refresh(**kw)["cells"][CELL]["status"] == "armed"
    monkeypatch.setenv(READERS, "bet_slip=on")
    assert g.refresh(**kw)["cells"][CELL]["status"] == "armed"
    monkeypatch.setenv(READERS, "bet_slip=on,decision_engine=shadow")
    assert g.refresh(**kw)["cells"][CELL]["status"] == "armed"
    monkeypatch.setenv(READERS, "decision_engine=on")
    assert g.refresh(**kw)["cells"][CELL]["status"] == "tripped"
    path.write_text(json.dumps(_doc([("nba|spreads|full|pregame", "PROVEN_LOSES")],
                                    generated=NOW - timedelta(hours=73))), encoding="utf-8")
    cell_grades._LATEST_CACHE.clear()
    entry = g.refresh(**kw)["cells"][CELL]
    assert entry["status"] == "tripped"
