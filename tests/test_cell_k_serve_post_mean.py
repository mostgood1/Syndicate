"""SYNDICATE_CELL_K_SERVE (findings_2026-11-18_product_optimization_program.md §24): absent = today's upper bound,
byte-identical; "post_mean" serves the pooled posterior mean. Reachability first: off != on through fit_table."""
from datetime import datetime, timezone

import pytest

from syndicate.features.shared import cell_calibration as cc
from tests.test_cell_calibration import _synthetic_games

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc)
CELL = "ncaab|spreads|full|live"


def _table(monkeypatch, value):
    if value is None:
        monkeypatch.delenv(cc.SERVED_K_ENV, raising=False)
    else:
        monkeypatch.setenv(cc.SERVED_K_ENV, value)
    return cc.fit_table(_synthetic_games(CELL, 160, 0.1), now=NOW, today="2026-11-18", resamples=300)


def test_mode_parsing():
    assert cc.served_k_mode({}) == "upper"
    assert cc.served_k_mode({cc.SERVED_K_ENV: "post_mean"}) == "post_mean"
    assert cc.served_k_mode({cc.SERVED_K_ENV: " POST_MEAN "}) == "post_mean"
    assert cc.served_k_mode({cc.SERVED_K_ENV: "on"}) == "upper"  # only the named value switches


def test_served_k_post_mean_is_the_centre_clipped():
    entry = {"post_mean": 0.2, "post_sd": 0.05}
    assert cc.served_k(entry, "overconfident") == pytest.approx(0.298)
    assert cc.served_k(entry, "overconfident", "post_mean") == pytest.approx(0.2)
    assert cc.served_k({"post_mean": 0.02, "post_sd": 0.05}, "overconfident", "post_mean") == cc.K_FLOOR
    assert cc.served_k(entry, "not_proven", "post_mean") is None


def test_absent_and_upper_are_byte_identical(monkeypatch):
    a = _table(monkeypatch, None)
    b = _table(monkeypatch, "upper")
    assert a == b
    assert "k_serve" not in a["rule"]


def test_post_mean_reaches_the_table(monkeypatch):
    off = _table(monkeypatch, None)
    on = _table(monkeypatch, "post_mean")
    assert off["cells"][CELL]["k"] != on["cells"][CELL]["k"]  # off != on
    assert on["cells"][CELL]["k"] < off["cells"][CELL]["k"]
    assert on["cells"][CELL]["k"] == pytest.approx(max(cc.K_FLOOR, on["cells"][CELL]["post_mean"]), abs=1e-3)
    assert on["rule"]["k_serve"] == "post_mean"
    assert cc.validate_table(on, now=NOW)[1] == "ok"
