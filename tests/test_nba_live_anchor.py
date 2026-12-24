import numpy as np
import pytest

from syndicate.features.nba import live_anchor as la


def test_ratio_guards():
    assert la.ratio(25.9, 13.7, 27, 1.0) == pytest.approx(1.6)  # clipped high (1.89)
    assert la.ratio(10, 20, 30, 1.0) == pytest.approx(0.6)  # clipped low (0.5)
    assert la.ratio(None, 13.7, 27, 1.0) == 1.0  # missing prediction
    assert la.ratio(float("nan"), 13.7, 27, 1.0) == 1.0
    assert la.ratio(8.0, 0.4, 30, 1.0) == 1.0  # near-zero engine mean cannot blow up the ratio
    assert la.ratio(20.0, 15.0, 3.0, 1.0) == 1.0  # bench minutes: engine mean is noise
    assert la.ratio(15.0, 15.0, 30, 1.0) == pytest.approx(1.0)


def test_scale_remainders_in_place_and_off_by_default(monkeypatch):
    monkeypatch.delenv(la.ENV, raising=False)
    assert not la.enabled()
    monkeypatch.setenv(la.ENV, "1")
    assert la.enabled()
    rem = {"home": {"A": {"pts": [10, 0, 4], "reb": [3, 3, 3]}}, "away": {"B": {"pts": [5]}}}
    n = la.scale_remainders(rem, {"home": {"A": {"pts": 1.5, "reb": 1.0}}})
    assert n == 1 and rem["home"]["A"]["pts"] == [15, 0, 6] and rem["home"]["A"]["reb"] == [3, 3, 3] and rem["away"]["B"]["pts"] == [5]
