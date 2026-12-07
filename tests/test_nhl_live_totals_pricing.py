"""NHL live totals pricing switch (`live_resim.SYNDICATE_NHL_LIVE_TOTALS_PRICING`): off publishes nothing; on publishes the
GRADED estimator (score + Poisson(remaining mean)) as `totalRunsDist`, which the shared join prices."""
from __future__ import annotations

import math

import pytest

from syndicate.features.nhl import live_resim as L
from syndicate.features.shared.prop_projections import _dist_prob_over


def _p_over_poisson(score, mean, line):
    lam = max(mean - score, 0.01)
    need = math.floor(line - score) + 1
    return 1.0 - sum(math.exp(-lam) * lam ** k / math.factorial(k) for k in range(need))


def test_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(L.LIVE_TOTALS_PRICING_ENV, raising=False)
    assert L.live_totals_pricing_enabled() is False
    monkeypatch.setenv(L.LIVE_TOTALS_PRICING_ENV, "on")
    assert L.live_totals_pricing_enabled() is True


@pytest.mark.parametrize("score,mean,line", [(5, 5.8, 5.5), (3, 6.1, 6.5), (0, 6.0, 5.5), (7, 7.2, 7.5)])
def test_dist_reproduces_the_graded_pricer(score, mean, line):
    dist = L.live_total_dist(score, mean, 200)
    assert sum(dist.values()) == pytest.approx(200, abs=1e-3)
    assert min(int(k) for k in dist) == score  # goals already scored cannot be taken back
    assert _dist_prob_over(dist, line) == pytest.approx(_p_over_poisson(score, mean, line), abs=1e-4)  # _dist_prob_over rounds to 4 dp


def test_unusable_mean_publishes_nothing():
    assert L.live_total_dist(3, None, 200) == {} and L.live_total_dist(3, 6.0, 0) == {}


def _lane(monkeypatch, on):
    if on:
        monkeypatch.setenv(L.LIVE_TOTALS_PRICING_ENV, "1")
    else:
        monkeypatch.delenv(L.LIVE_TOTALS_PRICING_ENV, raising=False)

    class S:
        home_score, away_score, period, clock_seconds, as_of = 2, 3, 3, 300, "2026-12-07T03:00:00Z"

    result = {"home_win_prob": 0.3, "sims_run": 200, "home_margin_mean": -0.8, "total_mean": 5.9, "margin_dist": {}}
    return L._live_lane(S(), result, live_state_as_of="2026-12-07T03:00:00Z")


def test_lane_off_is_unchanged_and_on_adds_the_dist(monkeypatch):
    off, on = _lane(monkeypatch, False), _lane(monkeypatch, True)
    assert "totalRunsDist" not in off["projection"] and "liveTotalsPricing" not in off
    assert on["projection"]["totalRunsDist"] and on["liveTotalsPricing"]["env"] == L.LIVE_TOTALS_PRICING_ENV
    rest = {k: v for k, v in on.items() if k != "liveTotalsPricing"}
    rest["projection"] = {k: v for k, v in on["projection"].items() if k != "totalRunsDist"}
    assert rest == off
    assert _dist_prob_over(on["projection"]["totalRunsDist"], 5.5) == pytest.approx(_p_over_poisson(5, 5.9, 5.5), abs=1e-4)  # _dist_prob_over rounds to 4 dp
