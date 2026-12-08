"""Live re-sim age on Bet slip picks (lane board-memory-owner, unify item #4). Default-off."""

from __future__ import annotations

from datetime import timedelta

from syndicate.features.shared import bet_slip as bs
from tests.test_bet_slip import DAY, NOW, ON, live_total, run  # noqa: F401  (the `root` fixture is autouse there)
from tests.test_bet_slip import root  # noqa: F401

FLAG = "SYNDICATE_BET_SLIP_MODEL_SLA_SECONDS"


def _row(as_of):
    row = live_total()
    row["live_gameline"]["as_of"] = as_of
    return row


def test_off_stamps_but_shows_and_refuses_nothing(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)
    run([_row("2026-12-08T01:00:00Z")])
    (p,) = bs.read_slip([DAY], now=NOW + timedelta(seconds=30), env=ON)["picks"]
    assert p["model_as_of"] == "2026-12-08T01:00:00Z"  # the worker always stamps
    assert "model_age_seconds" not in p  # web off: no age shown, a 1 h old re-sim not refused


def test_the_switch_on_web_alone_is_enough(monkeypatch):
    monkeypatch.delenv(FLAG, raising=False)  # worker WITHOUT the key
    run([_row("2026-12-08T01:00:00Z")])
    out = bs.read_slip([DAY], now=NOW + timedelta(seconds=30), env={**ON, FLAG: "300"})  # web WITH it
    assert out["picks"] == [] and out["not_a_pick"]["model_past_sla"] == 1


def test_on_shows_the_resim_age_and_refuses_past_the_limit(monkeypatch):
    monkeypatch.setenv(FLAG, "300")
    run([_row("2026-12-08T01:59:00Z")])
    env = {**ON, FLAG: "300"}
    (p,) = bs.read_slip([DAY], now=NOW + timedelta(seconds=30), env=env)["picks"]
    assert p["model_as_of"] == "2026-12-08T01:59:00Z" and p["model_age_seconds"] == 90.0
    out = bs.read_slip([DAY], now=NOW + timedelta(seconds=30), env={**ON, FLAG: "60"})
    assert out["picks"] == [] and out["not_a_pick"]["model_past_sla"] == 1


def test_an_unstamped_resim_is_refused_when_on(monkeypatch):
    monkeypatch.setenv(FLAG, "300")
    run([_row(None)])
    out = bs.read_slip([DAY], now=NOW + timedelta(seconds=30), env={**ON, FLAG: "300"})
    assert out["picks"] == [] and out["not_a_pick"]["model_past_sla"] == 1


def test_reachability_off_vs_on(monkeypatch):
    monkeypatch.setenv(FLAG, "300")
    run([_row("2026-12-08T01:00:00Z")])
    later = NOW + timedelta(seconds=30)
    assert len(bs.read_slip([DAY], now=later, env=ON)["picks"]) == 1  # read side off: shown
    out = bs.read_slip([DAY], now=later, env={**ON, FLAG: "300"})  # on: a 1 h old re-sim is refused
    assert out["picks"] == [] and out["not_a_pick"]["model_past_sla"] == 1


def test_bad_values_are_off():
    for raw in ("", "0", "-5", "x", "nan", "inf"):
        assert bs.model_sla_seconds({FLAG: raw}) is None
    assert bs.model_sla_seconds({FLAG: "120"}) == 120.0
