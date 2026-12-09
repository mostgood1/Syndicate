"""One-sided fair correction (decision engine, default off): off != on through the real `apply_margin_model`."""
from __future__ import annotations

import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import book_margin_model as bmm
from syndicate.features.shared import probability_onesided_correction as osc

NOW = datetime(2026, 12, 9, 14, 0, tzinfo=timezone.utc)


def _feed(*, passes=True, verdict="fair_high", ratio=0.53, age_h=10.0, version=1):
    return {
        "version": version, "fair_method": "book_margin_model",
        "generated_at": (NOW - timedelta(hours=age_h)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "band_edges": [0.0, 0.02, 0.05, 0.10, 0.20, 0.30, 0.45, 0.60, 1.01],
        "markets": {"nhl|goals": {"all": {"verdict": "fair_high", "ratio": 0.53},
                                  "bands": {"0.02-0.05": {"verdict": verdict, "ratio": ratio, "rows": 900}}}},
        "holdout": {"cut": "2026-11-23", "markets": {"nhl|goals": {"passes": passes, "d_brier": -0.0004}}},
    }


@pytest.mark.parametrize("kwargs,reason", [
    ({}, "corrected"),
    ({"passes": False}, "holdout_not_passed"),
    ({"verdict": "even"}, "band_not_fair_high"),
    ({"ratio": 1.2}, "factor_out_of_range"),
    ({"ratio": 0.1}, "factor_out_of_range"),
    ({"age_h": 80}, "feed_stale"),
    ({"version": 2}, "feed_version"),
])
def test_factor_rules(kwargs, reason):
    factor, why = osc.factor_for(_feed(**kwargs), sport="NHL", market="goals", fair=0.03, now=NOW)
    assert why == reason
    assert (factor == 0.53) if reason == "corrected" else factor is None


def test_absent_feed_and_unknown_cells_do_not_correct():
    assert osc.factor_for(None, sport="nhl", market="goals", fair=0.03, now=NOW) == (None, "feed_absent")
    assert osc.factor_for(_feed(), sport="nhl", market="assists", fair=0.03, now=NOW)[1] == "market_not_held_out"
    assert osc.factor_for(_feed(), sport="nhl", market="goals", fair=0.25, now=NOW)[1] == "band_absent"


def test_mode_parsing():
    assert osc.mode({}) == "off"
    assert osc.mode({osc.SWITCH: "garbage"}) == "off"
    assert osc.mode({osc.SWITCH: " Shadow "}) == "shadow"
    assert osc.mode({osc.SWITCH: "on"}) == "on"


def _grid():
    # Two-sided markets so the profile measures this book's player-prop hold; then one one-sided row.
    rows = [{"sport": "nhl", "market": "player_points", "sides": ["over", "under"],
             "cells": {"bk": {"over": {"price": -115}, "under": {"price": -115}}}} for _ in range(9)]
    rows.append({"sport": "nhl", "market": "goals", "sides": ["over"],
                 "best": {"over": {"price": 2800, "bookmaker": "bk"}}})
    return rows


def _run(monkeypatch, tmp_path, mode, feed=None):
    if feed is not None:
        p = tmp_path / "evaluation" / "onesided_fair" / "onesided_fair_latest.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(feed), encoding="utf-8")
    monkeypatch.setattr(osc, "feed_path", lambda data_root=None: tmp_path.joinpath(*osc.FEED_RELATIVE))
    real_factor = osc.factor_for
    monkeypatch.setattr(osc, "factor_for", lambda doc, **kw: real_factor(doc, **{**kw, "now": NOW}))
    if mode is None:
        monkeypatch.delenv(osc.SWITCH, raising=False)
    else:
        monkeypatch.setenv(osc.SWITCH, mode)
    grid = _grid()
    cov = bmm.apply_margin_model(grid, bmm.build_margin_profile(grid))
    return grid, cov


def test_off_is_byte_identical_and_reads_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(osc, "load_feed", lambda path: pytest.fail("off must not read the feed"))
    grid_absent, cov_absent = _run(monkeypatch, tmp_path, None)
    grid_off, cov_off = _run(monkeypatch, tmp_path, "off")
    assert json.dumps(grid_absent, sort_keys=True) == json.dumps(grid_off, sort_keys=True)
    assert "onesided_correction" not in cov_off
    entry = grid_off[-1]["modelled_fair"]["over"]
    assert set(entry) == {"fair_probability", "fair_price", "assumed_hold_pct", "basis", "fair_method", "note"}


def test_shadow_records_beside_and_on_replaces(monkeypatch, tmp_path):
    grid_off, _ = _run(monkeypatch, tmp_path, "off", feed=_feed())
    raw = grid_off[-1]["modelled_fair"]["over"]["fair_probability"]
    assert 0.02 <= raw < 0.05

    grid_sh, cov_sh = _run(monkeypatch, tmp_path, "shadow")
    sh = grid_sh[-1]["modelled_fair"]["over"]
    assert sh["fair_probability"] == raw
    assert sh["fair_probability_corrected"] == round(raw * 0.53, 4)
    assert cov_sh["onesided_correction"] == {"mode": "shadow", "reasons": {"corrected": 1}}

    grid_on, cov_on = _run(monkeypatch, tmp_path, "on")
    on = grid_on[-1]["modelled_fair"]["over"]
    assert on["fair_probability"] == round(raw * 0.53, 4) != raw
    assert on["fair_probability_raw"] == raw
    assert on["fair_price"] == bmm.american_price(on["fair_probability"])
    assert on["correction"]["factor"] == 0.53
    # The modelled-fair edge downstream prices against the corrected fair.
    edge = bmm.modelled_fair_edge(grid_on[-1], model_prob=0.03, side="over")
    assert edge[bmm.EDGE_FIELD] == round((0.03 - on["fair_probability"]) * 100, 2)


def test_on_with_failing_holdout_leaves_fair(monkeypatch, tmp_path):
    grid_off, _ = _run(monkeypatch, tmp_path, "off", feed=_feed(passes=False))
    grid_on, cov = _run(monkeypatch, tmp_path, "on")
    assert grid_on[-1]["modelled_fair"] == grid_off[-1]["modelled_fair"]
    assert cov["onesided_correction"]["reasons"] == {"holdout_not_passed": 1}


def test_never_raises_a_fair(monkeypatch, tmp_path):
    feed = _feed(ratio=1.4)
    _, cov = _run(monkeypatch, tmp_path, "on", feed=feed)
    assert cov["onesided_correction"]["reasons"] == {"factor_out_of_range": 1}


def test_entry_untouched_copy_semantics():
    entry = {"fair_probability": 0.03, "fair_price": 3233}
    before = copy.deepcopy(entry)
    assert osc.correct_entry(entry, sport="nhl", market="goals", doc=None, current_mode="on",
                             american_price=bmm.american_price, now=NOW) == "feed_absent"
    assert entry == before
