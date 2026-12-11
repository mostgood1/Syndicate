"""WNCAAB live total quarter offset (`SYNDICATE_WNCAAB_LIVE_TOTAL_QUARTER_OFFSET`): default-off, Q2/Q3 lift."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from syndicate.features.ncaab import live_resim as lr

ENV = lr.WNCAAB_TOTAL_QUARTER_OFFSET_ENV
HQ, AQ = (20, 20, 15, 15), (18, 22, 15, 15)  # total 140, margin 0 -> regulation tie; no OT in the fake


def _fake(n):
    def simulate(_rng, _gs):
        return {}, {}, list(HQ), list(AQ)
    return simulate


def _run(monkeypatch, value, period, league="wncaab"):
    if value is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, value)
    return lr.resim_live_game({}, SimpleNamespace(period=period), sims=lr.MIN_SIMS, simulate=_fake(lr.MIN_SIMS),
                              base_seed=7, league=league)


@pytest.mark.parametrize("value", [None, "", "garbage", "2:x", "9:1.0", "2:50"])
def test_absent_or_invalid_is_today(monkeypatch, value):
    assert lr.wncaab_total_quarter_offsets({ENV: value} if value is not None else {}) == {}
    out = _run(monkeypatch, value, 2)
    assert out["total_dist"] == {"140": lr.MIN_SIMS}


def test_parse():
    assert lr.wncaab_total_quarter_offsets({ENV: "2:1.9, 3:2.2"}) == {2: 1.9, 3: 2.2}


def test_reachability_off_differs_from_on(monkeypatch):
    off = _run(monkeypatch, None, 2)
    on = _run(monkeypatch, "2:1.9,3:2.2", 2)
    assert off["total_mean"] != on["total_mean"]


@pytest.mark.parametrize("period,lift", [(2, 1.9), (3, 2.2)])
def test_listed_quarter_lifts_total_mean_only(monkeypatch, period, lift):
    base = _run(monkeypatch, None, period)
    out = _run(monkeypatch, "2:1.9,3:2.2", period)
    assert abs(out["total_mean"] - (140 + lift)) < 0.15
    assert set(out["total_dist"]) <= {str(140 + int(lift)), str(141 + int(lift))}
    assert out["margin_dist"] == base["margin_dist"]
    assert out["home_win_prob"] == base["home_win_prob"]
    assert out["segments"] == base["segments"]


@pytest.mark.parametrize("period", [1, 4, 0])
def test_unlisted_quarter_is_untouched(monkeypatch, period):
    assert _run(monkeypatch, "2:1.9,3:2.2", period)["total_dist"] == {"140": lr.MIN_SIMS}


def test_men_never_move(monkeypatch):
    monkeypatch.setenv(ENV, "2:1.9,3:2.2")
    out = lr.resim_live_game({}, SimpleNamespace(period=2), sims=lr.MIN_SIMS,
                             simulate=lambda _r, _g: ({}, {}, [40, 30], [38, 32]), league="ncaab")
    assert out["total_dist"] == {"140": lr.MIN_SIMS}


def test_deterministic_for_a_seed(monkeypatch):
    assert _run(monkeypatch, "2:1.9", 2)["total_dist"] == _run(monkeypatch, "2:1.9", 2)["total_dist"]
