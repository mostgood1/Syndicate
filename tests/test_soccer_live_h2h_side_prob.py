"""The side-aware soccer live moneyline on the rail, and the "line already decided" label (lane layer2-rail-monitor,
2026-12-08; soccer Championship "unmodelled in play" report).

Display only and default-off: `SYNDICATE_LIVE_H2H_SIDE_PROB` absent leaves soccer h2h rows with no live number (0 of
12-32 served rows per railmon reading on 12-08), and `SYNDICATE_LIVE_LINE_DECIDED_LABEL` absent keeps the old reason.
Each switch is pinned off != on through the real join and the real board mapping, and nothing is priced either way.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import live_gameline_join as lgj
from syndicate.features.shared import soccer_live_gameline_source as src
from syndicate.features.shared.layer2_board import _live_projection_columns

HOME, AWAY = "Arsenal", "Coventry City"
GEN_AT = datetime(2026, 8, 21, 19, 20, 0, tzinfo=timezone.utc)
PRICING_FIELDS = ("edge_vs_market_pct", "edge_vs_line", "live_aware", "model_ev_pct", "live_model_prob_over")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in (lgj.H2H_SIDE_PROB_ENV, lgj.LINE_DECIDED_LABEL_ENV):
        monkeypatch.delenv(key, raising=False)


def _index(tmp_path):
    d = tmp_path / "soccer_source" / "championship" / "api" / "live_state"
    d.mkdir(parents=True, exist_ok=True)
    projection = {"simulations": 400, "home_win_probability": 0.62, "draw_probability": 0.23,
                  "away_win_probability": 0.15, "projected_final_home_goals": 1.9,
                  "projected_final_away_goals": 1.1, "projected_final_total": 3.0, "over_2_5_probability": 0.58}
    (d / "live_state_2026-08-21.json").write_text(json.dumps({
        "league": "championship", "date": "2026-08-21", "generated_at": GEN_AT.isoformat(), "count": 1,
        "games": {"1": {"home_team": HOME, "away_team": AWAY, "projection": projection,
                        "generated_at": GEN_AT.isoformat()}},
        "match_box": {}}), encoding="utf-8")
    return src.soccer_live_gameline_index("2026-08-21", data_root=tmp_path)


def _grid():
    def row(side, prob):
        return {"kind": "game", "sport": "soccer", "market": "h2h", "segment": "full", "line": None,
                "sides": ["home", "draw", "away"], "side": side, "away_team": AWAY, "home_team": HOME,
                "age_seconds": 20.0, "updated_at": (GEN_AT + timedelta(seconds=30)).isoformat(),
                "game": {"state": "live"},
                "projection": {"market_fair_prob_over": 0.55, "draw_probability": 0.25, "side": side,
                               "model_prob_over": prob}}
    return [row("home", 0.6), row("draw", 0.25), row("away", 0.15)]


def _attach(tmp_path):
    grid = _grid()
    lgj.attach_live_gamelines(grid, _index(tmp_path), sport="soccer", now=GEN_AT + timedelta(seconds=60))
    return grid


def test_off_soccer_h2h_rows_carry_no_live_number(tmp_path):
    grid = _attach(tmp_path)
    assert all(lgj.LIVE_DISPLAY_KEY not in row for row in grid)
    for row in grid:
        assert "live_model_probability" not in _live_projection_columns(row)


def test_on_each_side_reads_its_own_number_and_nothing_is_priced(tmp_path, monkeypatch):
    off = _attach(tmp_path)
    monkeypatch.setenv(lgj.H2H_SIDE_PROB_ENV, "on")
    on = _attach(tmp_path)
    block = on[0][lgj.LIVE_DISPLAY_KEY]
    assert block["basis"] == "moneyline_not_published"
    sides = block["side_probs"]
    # Agresti-Coull over 400 sims: (k + 2) / 404.
    assert sides["home"] == pytest.approx((0.62 * 400 + 2) / 404, abs=1e-4)
    assert sides["draw"] == pytest.approx((0.23 * 400 + 2) / 404, abs=1e-4)
    assert sides["away"] == pytest.approx((0.15 * 400 + 2) / 404, abs=1e-4)
    shown = {row["side"]: _live_projection_columns(row).get("live_model_probability") for row in on}
    assert shown == {side: sides[side] for side in ("home", "draw", "away")}
    # The only change on any row is the display key: the priced verdict is the same off and on.
    for row_off, row_on in zip(off, on):
        assert {k: v for k, v in row_on.items() if k != lgj.LIVE_DISPLAY_KEY} == row_off
        for field in PRICING_FIELDS:
            assert (row_on.get("projection") or {}).get(field) == (row_off.get("projection") or {}).get(field)


def test_on_does_not_reach_another_sport_or_a_total(tmp_path, monkeypatch):
    monkeypatch.setenv(lgj.H2H_SIDE_PROB_ENV, "on")
    hit = {"home_win_prob": 0.6, "side_probabilities": {"home": 0.6, "draw": 0.25, "away": 0.15}, "sims_run": 400}
    assert "side_probs" not in (lgj.live_display_block(hit, {"market": "h2h"}, sport="nhl", basis="x") or {})
    row = {"market": "totals", "line": 2.5}
    assert "side_probs" not in (lgj.live_display_block({**hit, "total_mean": 3.0}, row, sport="soccer",
                                                       basis="x") or {})


def test_side_probs_fall_back_to_the_margin_histogram_and_drop_a_certainty():
    hit = {"margin_dist": {"1": 300, "0": 100}, "sims_run": None}   # no away sim at all
    out = lgj._display_side_probs(hit)
    assert out["home"] == pytest.approx(302 / 404, abs=1e-4)
    assert out["draw"] == pytest.approx(102 / 404, abs=1e-4)
    assert out["away"] == pytest.approx(2 / 404, abs=1e-4)          # smoothed off zero, not dropped
    assert lgj._display_side_probs({"side_probabilities": {"home": 1.0}, "sims_run": None}) is None


def test_board_without_side_probs_keeps_the_three_way_refusal():
    row = _grid()[2]
    row["live_display"] = {"prob_over": 0.6}
    assert "live_model_probability" not in _live_projection_columns(row)


def test_line_decided_label_off_and_on(monkeypatch):
    kwargs = dict(dist={"1": 150, "2": 50}, line=0.5, side="over", market="totals", market_prob=None, sims=200,
                  sport="soccer")
    # 200 of 200 sims over 0.5 once a goal is in: the line is decided.
    assert lgj.price_distribution_market(**kwargs)["withheld_reason"] == lgj.REASON_NO_LIVE_DISTRIBUTION
    monkeypatch.setenv(lgj.LINE_DECIDED_LABEL_ENV, "on")
    assert lgj.price_distribution_market(**kwargs)["withheld_reason"] == lgj.REASON_LINE_DECIDED
    # An EMPTY histogram is still "no distribution" with the switch on.
    assert lgj.price_distribution_market(**{**kwargs, "dist": {}})["withheld_reason"] == \
        lgj.REASON_NO_LIVE_DISTRIBUTION
