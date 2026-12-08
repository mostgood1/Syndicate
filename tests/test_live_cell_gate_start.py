"""live_cell_gate START=tripped (lane live-paper-first-gate): a cell earns live money on its paper twin first."""
from __future__ import annotations

from datetime import timedelta

import pytest

from syndicate.features.shared import live_cell_gate as g
from tests.test_live_cell_gate import NOW, _live, _twin

CELL = "kalshi|nba|spread|pregame"
KNOB_ENVS = [env for env, *_ in g._KNOBS.values()]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    for key in [g.MODE_ENV, g.START_ENV, *KNOB_ENVS]:
        monkeypatch.delenv(key, raising=False)
    g.reset_cache()
    yield
    g.reset_cache()


def _paper_first(monkeypatch):
    monkeypatch.setenv(g.START_ENV, "tripped")


# --------------------------------------------------------------------- reachability: off != on

def test_off_is_the_old_gate(monkeypatch):
    live = [_live(i, won=(i % 2 == 0)) for i in range(10)]
    state, events = g.evaluate(live, None, NOW)
    assert state["cells"][CELL]["status"] == "armed" and "start" not in state and not events
    assert g.allows("kalshi|nhl|h2h|pregame", {"cells": state["cells"], "unknown": None}) == (True, None)


def test_on_converts_an_armed_cell_without_a_paper_record(monkeypatch):
    _paper_first(monkeypatch)
    live = [_live(i, won=(i % 2 == 0)) for i in range(10)]
    state, events = g.evaluate(live, None, NOW)
    entry = state["cells"][CELL]
    assert entry["status"] == "tripped" and entry["start"] == g.START_TAG
    assert entry["tripped_at"] == g._iso(NOW - timedelta(days=g.START_LOOKBACK_DAYS))
    assert state["start"] == "tripped" and state["knobs"]["REARM_MIN_BETS"] == g.REARM_MIN_BETS
    assert "CELL_PAPER_FIRST" in [e["event"] for e in events]
    assert g.allows(CELL, {"cells": state["cells"], "unknown": None, "start": "tripped"}) == (False, g.REFUSAL)


def test_on_a_never_seen_cell_is_unearned(monkeypatch):
    gate = {"cells": {}, "unknown": None, "start": "tripped"}
    assert g.allows("kalshi|nhl|h2h|pregame", gate) == (False, g.REFUSAL_UNEARNED)
    assert g.filter_rows([{"sport": "nhl", "market": "h2h"}], venue="kalshi", gate=gate) == ([], {g.REFUSAL_UNEARNED: 1})


def test_a_strong_paper_record_inside_the_lookback_earns_live_at_once(monkeypatch):
    _paper_first(monkeypatch)
    start = NOW - timedelta(days=20)
    state, events = g.evaluate(_twin(200, 50, start), None, NOW)
    entry = state["cells"][CELL]
    assert entry["status"] == "armed" and entry["rearmed"]["n"] == 200
    assert [e["event"] for e in events] == ["CELL_PAPER_FIRST", "CELL_REARM"]
    # and the next evaluation does not convert it back
    again, ev2 = g.evaluate(_twin(200, 50, start), state, NOW + timedelta(hours=1))
    assert again["cells"][CELL]["status"] == "armed" and not ev2


def test_a_losing_paper_record_stays_paper(monkeypatch):
    _paper_first(monkeypatch)
    state, _ = g.evaluate(_twin(200, 50, NOW - timedelta(days=20), win_every=1), None, NOW)
    assert state["cells"][CELL]["status"] == "tripped" and state["cells"][CELL]["earned"] is False


def test_a_cell_tripped_on_its_own_live_record_keeps_its_trip(monkeypatch):
    _paper_first(monkeypatch)
    at = NOW - timedelta(days=2)
    prior = {"cells": {CELL: {"status": "tripped", "tripped_at": g._iso(at), "trip": {"reason": "loss"},
                              "armed_since": None}}}
    state, events = g.evaluate([], prior, NOW)
    assert state["cells"][CELL]["tripped_at"] == g._iso(at) and "start" not in state["cells"][CELL]
    assert not [e for e in events if e["event"] == "CELL_PAPER_FIRST"]


def test_switching_off_reverts_the_conversion_but_not_a_real_trip(monkeypatch):
    _paper_first(monkeypatch)
    real = "kalshi|nhl|h2h|pregame"
    prior = {"cells": {CELL: {"status": "armed", "armed_since": "2026-10-20T00:00:00Z"},
                       real: {"status": "tripped", "tripped_at": g._iso(NOW - timedelta(days=1)),
                              "trip": {"reason": "loss"}, "armed_since": None}}}
    converted, _ = g.evaluate([], prior, NOW)
    assert converted["cells"][CELL]["status"] == "tripped"
    monkeypatch.delenv(g.START_ENV)
    back, events = g.evaluate([], converted, NOW + timedelta(hours=1))
    assert {k: back["cells"][CELL][k] for k in ("status", "armed_since")} == {
        "status": "armed", "armed_since": "2026-10-20T00:00:00Z"}
    assert "start" not in back["cells"][CELL] and "start" not in back
    assert back["cells"][real]["status"] == "tripped"
    assert [e["event"] for e in events] == ["CELL_PAPER_FIRST_OFF"]


def test_the_read_only_gate_carries_the_start_mode():
    state = {"evaluated_at": g._iso(NOW), "cells": {}, "start": "tripped"}
    gate = g._read_only_gate(now=NOW, read_state_fn=lambda: (state, True))
    assert gate["start"] == "tripped" and g.allows(CELL, gate) == (False, g.REFUSAL_UNEARNED)


# --------------------------------------------------------------------- env-readable constants

def test_knobs_default_to_the_constants():
    assert g.knobs() == {name: default for name, (_, default, _, _) in g._KNOBS.items()}


@pytest.mark.parametrize("raw,expect", [("20", 20.0), ("abc", g.TRIP_MIN_BETS), ("2", g.TRIP_MIN_BETS),
                                        ("nan", g.TRIP_MIN_BETS), ("5000", g.TRIP_MIN_BETS)])
def test_a_knob_reads_its_env_and_refuses_out_of_bounds_values(monkeypatch, raw, expect):
    monkeypatch.setenv("SYNDICATE_LIVE_CELL_TRIP_MIN_BETS", raw)
    assert g.knob("TRIP_MIN_BETS") == expect


def test_a_knob_changes_the_verdict(monkeypatch):
    """off != on for the knob path: 8 x $5 losses (-$40) trip only once the loss knob is $25."""
    bets = [_live(i, won=False) for i in range(8)]
    assert g.evaluate(bets, None, NOW)[0]["cells"][CELL]["status"] == "armed"
    monkeypatch.setenv("SYNDICATE_LIVE_CELL_TRIP_LOSS_DOLLARS", "25")
    assert g.evaluate(bets, None, NOW)[0]["cells"][CELL]["status"] == "tripped"


def test_rearm_knobs_change_the_paper_verdict(monkeypatch):
    _paper_first(monkeypatch)
    small = _twin(60, 20, NOW - timedelta(days=20))
    assert g.evaluate(small, None, NOW)[0]["cells"][CELL]["status"] == "tripped"
    monkeypatch.setenv("SYNDICATE_LIVE_CELL_REARM_MIN_BETS", "50")
    monkeypatch.setenv("SYNDICATE_LIVE_CELL_REARM_MIN_GAMES", "15")
    assert g.evaluate(small, None, NOW)[0]["cells"][CELL]["status"] == "armed"
