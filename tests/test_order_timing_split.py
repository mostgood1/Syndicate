"""Three-way timing split (pregame / live / mixed) and the default-off paper-twin switch (todo: paper started-game evidence)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from syndicate.features.shared import live_cell_gate as g
from syndicate.features.shared import order_timing as ot
from tests.test_live_cell_gate import NOW, _twin


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for key in [g.MODE_ENV, g.START_ENV, g.TWIN_LIVE_ONLY_ENV]:
        monkeypatch.delenv(key, raising=False)
    g.reset_cache()
    yield
    g.reset_cache()


def _o(view, *, started=True, **kw):
    o = {"sport": "ncaaf", "sim_view": view, "submitted_at": "2026-12-01T18:00:00Z",
         "commence_time": "2026-12-01 17:00:00+00:00" if started else "2026-12-01T19:00:00Z"}
    o.update(kw)
    return o


def test_classes():
    assert ot.timing_of(_o("agrees", started=False)) == (ot.PREGAME, "before_start")
    assert ot.timing_of(_o("live_agrees"))[0] == ot.LIVE
    assert ot.timing_of(_o("disagrees")) == (ot.MIXED, "started_pregame_view")
    cls, why = ot.timing_of(_o("unpriced", price_source="venue_feed"))
    assert cls == ot.MIXED and why == "started_no_view:venue_feed"
    assert ot.timing_class({"sim_view": "agrees"}) == ot.PREGAME  # no clock reads pregame, as before


def test_split_summary_grades_each_class_separately():
    rows = [
        dict(_o("agrees", started=False), status="filled", outcome="won", fill_stake_dollars=10, pnl_dollars=10),
        dict(_o("agrees"), status="filled", outcome="lost", fill_stake_dollars=10, pnl_dollars=-10),
        dict(_o("live_agrees"), status="filled", outcome="won", fill_stake_dollars=10, pnl_dollars=9),
    ]
    out = ot.split_summary(rows)["ncaaf"]
    assert out["pregame"]["roi_pct"] == 100.0 and out["mixed"]["roi_pct"] == -100.0 and out["live"]["pnl_dollars"] == 9


def _mixed_twin(n, games, start):
    out = []
    for t in _twin(n, games, start):
        t = dict(t, commence_time=(g.parse_ts(t["submitted_at"]) - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                 sim_view="agrees")
        out.append(t)
    return out


def test_switch_off_is_todays_gate_and_on_stops_a_mixed_twin_earning_a_cell(monkeypatch):
    monkeypatch.setenv(g.START_ENV, "tripped")
    start = NOW - timedelta(days=20)
    orders = _mixed_twin(200, 50, start)
    cell = g.cell_of_order(orders[0])
    assert cell.endswith("|in_game")
    off, _ = g.evaluate(orders, None, NOW)
    assert off["cells"][cell]["status"] == "armed"  # earned live on a pregame view after the start
    monkeypatch.setenv(g.TWIN_LIVE_ONLY_ENV, "on")
    on, _ = g.evaluate(orders, None, NOW)
    assert on["cells"].get(cell, {}).get("status") != "armed"
    # a genuinely live twin still earns it
    live = [dict(o, sim_view="live_agrees") for o in orders]
    earned, _ = g.evaluate(live, None, NOW)
    assert earned["cells"][cell]["status"] == "armed"
