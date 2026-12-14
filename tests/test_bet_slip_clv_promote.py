"""SYNDICATE_BET_SLIP_CLV_PROMOTE: a shadow rule earns `lean` on CLV at its book (default off)."""
from __future__ import annotations

import pytest

from syndicate.features.shared import bet_slip as bs

RULE = next(r for r in bs.RULES if r.id == "S_sheet_value_nba")


def _picks(n, games):
    return [{"pick_id": f"s{i}", "rule_id": RULE.id, "level": "shadow", "sport": "nba", "event_id": f"e{i % games}",
             "price": -110} for i in range(n)]


def _tracks(n, clv_of):
    return {f"s{i}": {"clv_pct": clv_of(i)} for i in range(n)}


# Losing-ish ROI that is NOT beyond noise (no ROI promote, no drop), with a clearly positive CLV.
FLAT = {f"s{i}": {"result": "won" if i % 2 else "lost"} for i in range(40)}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv(bs.CLV_PROMOTE_FLAG, raising=False)


def test_off_is_byte_identical_and_never_promotes():
    picks, tracks = _picks(40, 35), _tracks(40, lambda i: 2.0 + (i % 3) * 0.5)
    rec = bs.summarize(picks, FLAT, tracks)
    assert "clv_lo95" not in rec["rules"][RULE.id] and "clv_games" not in rec["rules"][RULE.id]
    assert bs.effective_level(RULE, rec) == "shadow"


def test_on_differs_from_off_and_promotes_to_lean(monkeypatch):
    picks, tracks = _picks(40, 35), _tracks(40, lambda i: 2.0 + (i % 3) * 0.5)
    off = bs.effective_level(RULE, bs.summarize(picks, FLAT, tracks))
    monkeypatch.setenv(bs.CLV_PROMOTE_FLAG, "on")
    rec = bs.summarize(picks, FLAT, tracks)
    r = rec["rules"][RULE.id]
    assert r["clv_games"] == 35 and r["clv_lo95"] > 0
    on = bs.effective_level(RULE, rec)
    assert (off, on) == ("shadow", "lean")


def test_on_needs_enough_games(monkeypatch):
    monkeypatch.setenv(bs.CLV_PROMOTE_FLAG, "on")
    picks, tracks = _picks(40, 20), _tracks(40, lambda i: 2.0)
    assert bs.effective_level(RULE, bs.summarize(picks, FLAT, tracks)) == "shadow"


def test_on_noisy_clv_stays_shadow(monkeypatch):
    monkeypatch.setenv(bs.CLV_PROMOTE_FLAG, "on")
    picks, tracks = _picks(40, 35), _tracks(40, lambda i: 8.0 if i % 2 else -7.5)
    rec = bs.summarize(picks, FLAT, tracks)
    assert rec["rules"][RULE.id]["clv_lo95"] < 0
    assert bs.effective_level(RULE, rec) == "shadow"


def test_on_roi_drop_still_wins(monkeypatch):
    monkeypatch.setenv(bs.CLV_PROMOTE_FLAG, "on")
    picks, tracks = _picks(120, 40), _tracks(120, lambda i: 3.0)
    losing = {f"s{i}": {"result": "won" if i % 10 < 3 else "lost"} for i in range(120)}
    assert bs.effective_level(RULE, bs.summarize(picks, losing, tracks)) == "dropped"


def test_on_never_lifts_a_shown_rule_or_paper(monkeypatch):
    monkeypatch.setenv(bs.CLV_PROMOTE_FLAG, "on")
    rec = {"rules": {}}
    for r in bs.RULES:
        if r.level == bs.SHADOW:
            continue
        rec["rules"][r.id] = {"games": 35, "graded": 40, "clv_n": 40, "clv_games": 35, "clv_lo95": 1.0}
        assert bs.effective_level(r, rec) == r.level


def test_clustered_ci_is_wider_than_naive_when_games_cluster():
    by_game = {f"g{i}": [3.0] * 5 if i % 2 else [-1.0] * 5 for i in range(10)}
    lo, hi = bs._clustered_mean_ci(by_game)
    assert lo < 1.0 < hi and (hi - lo) > 2.0
