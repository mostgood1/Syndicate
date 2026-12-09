"""live_cell_gate price-EV veto (lane live-paper-first-gate): live-overstated cells do not re-arm on paper alone."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest

from syndicate.features.shared import live_cell_gate as g
from tests.test_live_cell_gate import NOW, _twin

CELL = "kalshi|nba|spread|pregame"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for key in (g.MODE_ENV, g.START_ENV, g.VETO_ENV):
        monkeypatch.delenv(key, raising=False)
    g.reset_cache()
    yield
    g.reset_cache()


def _tripped():
    at = NOW - timedelta(days=20)
    return {"cells": {CELL: {"status": "tripped", "tripped_at": g._iso(at), "trip": {"reason": "loss"},
                             "armed_since": None}}}, _twin(200, 50, at)


def _file(tmp_path, cells, generated=NOW):
    p = tmp_path / "price_ev_calibration_latest.json"
    p.write_text(json.dumps({"version": 2, "generated_at": g._iso(generated),
                             "family_cells": {k: (None if v == "absent" else {"orders": 50, "overstated": v})
                                              for k, v in cells.items()}}), encoding="utf-8")
    return p


def test_off_the_twin_alone_re_arms():
    state, twin = _tripped()
    assert g.evaluate(twin, state, NOW)[0]["cells"][CELL]["status"] == "armed"


def test_an_overstated_cell_does_not_re_arm(tmp_path):
    state, twin = _tripped()
    veto = g.read_veto(now=NOW, path=_file(tmp_path, {CELL: True}))
    new, events = g.evaluate(twin, state, NOW, veto=veto)
    entry = new["cells"][CELL]
    assert entry["status"] == "tripped" and entry["vetoed"]["reason"] == "price_ev_overstated"
    assert [e["event"] for e in events] == ["CELL_REARM_VETOED"]


@pytest.mark.parametrize("flag", [False, None, "absent"])
def test_no_evidence_or_a_pass_does_not_veto(tmp_path, flag):
    state, twin = _tripped()
    cells = {} if flag == "absent" else {CELL: flag}
    veto = g.read_veto(now=NOW, path=_file(tmp_path, cells))
    assert g.evaluate(twin, state, NOW, veto=veto)[0]["cells"][CELL]["status"] == "armed"


def test_a_stale_or_missing_file_fails_closed(tmp_path):
    state, twin = _tripped()
    stale = g.read_veto(now=NOW, path=_file(tmp_path, {}, generated=NOW - timedelta(hours=49)))
    missing = g.read_veto(now=NOW, path=tmp_path / "nope.json")
    for veto in (stale, missing):
        assert veto["unknown"]
        assert g.evaluate(twin, state, NOW, veto=veto)[0]["cells"][CELL]["status"] == "tripped"


def test_the_veto_never_trips_an_armed_cell(tmp_path):
    veto = g.read_veto(now=NOW, path=_file(tmp_path, {CELL: True}))
    state = {"cells": {CELL: {"status": "armed", "armed_since": None}}}
    assert g.evaluate([], state, NOW, veto=veto)[0]["cells"][CELL]["status"] == "armed"


def test_refresh_reads_the_file_only_when_switched_on(tmp_path, monkeypatch):
    state, twin = _tripped()
    path = _file(tmp_path, {CELL: True})
    real = g.read_veto
    monkeypatch.setattr(g, "read_veto", lambda now=None: real(now=now, path=path))
    kw = dict(force=True, now=NOW, orders_fn=lambda: twin, read_state_fn=lambda: (state, True),
              write_state_fn=lambda s: None)
    assert g.refresh(**kw)["cells"][CELL]["status"] == "armed"
    monkeypatch.setenv(g.VETO_ENV, "on")
    assert g.refresh(**kw)["cells"][CELL]["status"] == "tripped"
