"""Todo #751 (lane nhl-any-line-pricing): every quoted NHL total and puck line can carry a model
probability, from the settled total-goals and home-margin distributions of the same hockeysim run.

What is pinned here:
- the sim's distributions are ADDITIVE: every other key and every RNG draw is unchanged;
- at the anchored total and at home -1.5 the distribution gives EXACTLY the published number,
  and P(margin > 0) is the moneyline;
- the predictions CSV carries both distributions and they parse back;
- `SYNDICATE_NHL_ANY_LINE_PRICING` absent = off is byte-identical to the pre-switch join
  (a row at another line stays refused), on prices every line (reachability: off != on),
  the published lines keep their published number, and a flipped orientation restates the margin.
"""
from __future__ import annotations

import copy
import csv
import json

import pytest

from syndicate.features.nhl import game_projections as gp
from syndicate.features.nhl.sim_engine.hockeysim.adapters import (
    NHL_GAME_MARKET_CALIBRATION,
    build_game_prediction,
)
from syndicate.features.nhl.sim_engine.hockeysim.artifacts import PREDICTIONS_COLUMNS, write_predictions_csv
from syndicate.features.nhl.sim_engine.hockeysim.contracts import (
    HockeyGameFeatures,
    HockeyMarketLines,
    HockeyTeamFeatures,
)
from syndicate.features.nhl.sim_engine.hockeysim.game_market_sim import SimConfig, simulate_from_period_lambdas

_HP = [1.05, 1.1, 1.15]
_AP = [0.9, 0.95, 1.0]


def _cfg(emit: bool) -> SimConfig:
    cal = NHL_GAME_MARKET_CALIBRATION
    return SimConfig(n_sims=20000, random_state=7, empty_net_p=cal["empty_net_p"],
                     tie_weight=float(cal["tie_weight"]), full_game_settlement=bool(cal["full_game_settlement"]),
                     ot_home_win_prob=float(cal["ot_home_win_prob"]), emit_pmfs=emit)


def test_distributions_are_additive_and_match_the_published_numbers():
    off = simulate_from_period_lambdas(_HP, _AP, total_line=6.0, cfg=_cfg(False))
    on = simulate_from_period_lambdas(_HP, _AP, total_line=6.0, cfg=_cfg(True))
    assert set(on) - set(off) == {"settled_total_pmf", "settled_margin_pmf"}
    for key, value in off.items():
        assert on[key] == value, key  # same draws, same numbers
    tp, mp = on["settled_total_pmf"], on["settled_margin_pmf"]
    assert sum(tp.values()) == pytest.approx(1.0, abs=1e-12)
    assert sum(mp.values()) == pytest.approx(1.0, abs=1e-12)
    assert 0 not in mp  # every settled game has a winner
    assert gp._tail_above(tp, 6.0) == pytest.approx(on["over"], abs=1e-12)
    assert tp[6] == pytest.approx(on["push"], abs=1e-12)
    assert gp._tail_above(mp, 1.5) == pytest.approx(on["home_puckline_-1.5"], abs=1e-12)
    assert gp._tail_above(mp, 0.0) == pytest.approx(on["home_ml"], abs=1e-12)


def test_legacy_path_emits_no_distribution():
    cfg = SimConfig(n_sims=2000, random_state=1, emit_pmfs=True)
    out = simulate_from_period_lambdas(_HP, _AP, total_line=6.0, cfg=cfg)
    assert "settled_total_pmf" not in out and "settled_margin_pmf" not in out


def _prediction():
    game = HockeyGameFeatures(
        game_pk="1", date="2026-12-02",
        home=HockeyTeamFeatures(name="Boston Bruins", period_goal_lambdas=tuple(_HP)),
        away=HockeyTeamFeatures(name="Chicago Blackhawks", period_goal_lambdas=tuple(_AP)),
        market=HockeyMarketLines(total_line=6.0, home_ml_odds=-150, away_ml_odds=130),
    )
    return build_game_prediction(game)


def test_predictions_csv_carries_both_distributions(tmp_path):
    pred = _prediction()
    assert pred.settled_total_pmf and pred.settled_margin_pmf
    path = tmp_path / "predictions_2026-12-02.csv"
    write_predictions_csv(path, [pred])
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == PREDICTIONS_COLUMNS
        row = next(reader)
    tp = gp._parse_pmf(row["settled_total_pmf"])
    mp = gp._parse_pmf(row["settled_margin_pmf"])
    assert tp is not None and mp is not None
    assert gp._tail_above(tp, 6.0) == pytest.approx(float(row["p_over"]), abs=1e-6)
    assert gp._tail_above(mp, 1.5) == pytest.approx(float(row["p_home_pl_-1.5"]), abs=1e-6)


def test_malformed_distribution_is_none():
    assert gp._parse_pmf("") is None
    assert gp._parse_pmf("not json") is None
    assert gp._parse_pmf(json.dumps({"5": 0.5})) is None  # not normalised
    assert gp._parse_pmf(json.dumps({"5": -0.5, "6": 1.5})) is None


# --------------------------------------------------------------------------- the board join

def _entry(flip: bool = False) -> gp.NhlGameProjectionEntry:
    pred = _prediction()
    home, away = ("Chicago Blackhawks", "Boston Bruins") if flip else ("Boston Bruins", "Chicago Blackhawks")
    return gp.NhlGameProjectionEntry(
        home="Boston Bruins", away="Chicago Blackhawks",
        p_home_ml=pred.p_home_ml, model_total=pred.model_total, model_spread=pred.model_spread,
        p_home_pl_minus_1_5=pred.p_home_pl_minus_1_5, p_over=pred.p_over, totals_line_used=6.0,
        anchor_state="anchored", total_pmf=dict(pred.settled_total_pmf),
        margin_pmf=dict(pred.settled_margin_pmf),
    ), home, away


def _grid(home: str, away: str) -> list[dict]:
    def row(market, line):
        return {"kind": "game", "market": market, "segment": "full", "line": line,
                "home_team": home, "away_team": away, "commence_time": "2099-12-02T00:00:00Z"}
    return [row("h2h", None), row("totals", 6.0), row("totals", 5.5), row("totals", 6.5),
            row("spreads", 1.5), row("spreads", -1.5), row("spreads", 2.5)]


def _attach(monkeypatch, value, flip=False):
    entry, home, away = _entry(flip)
    if value is None:
        monkeypatch.delenv(gp.ENV_ANY_LINE, raising=False)
    else:
        monkeypatch.setenv(gp.ENV_ANY_LINE, value)
    index = gp.NhlGameProjectionIndex(date="2026-12-02")
    index.by_pair[(gp._norm_team(entry.home), gp._norm_team(entry.away))] = entry
    grid = _grid(home, away)
    summary = gp.attach_nhl_game_projections(grid, index)
    return grid, summary, entry


def _probs(grid):
    return [(r["market"], r["line"], r["projection"].get("model_prob_over")) for r in grid]


def test_off_is_the_pre_switch_join(monkeypatch):
    grid_on_absent, summary_absent, _ = _attach(monkeypatch, None)
    grid_off, summary_off, _ = _attach(monkeypatch, "off")
    assert grid_on_absent == grid_off and summary_absent == summary_off
    assert "any_line_pricing" not in summary_absent
    probs = dict(((m, l), p) for m, l, p in _probs(grid_off))
    assert probs[("totals", 5.5)] is None and probs[("totals", 6.5)] is None
    assert probs[("spreads", -1.5)] is None and probs[("spreads", 2.5)] is None
    # Same join with the distributions stripped from the entry: nothing in an off build reads them.
    entry, home, away = _entry()
    bare = copy.copy(entry)
    bare.total_pmf = bare.margin_pmf = None
    index = gp.NhlGameProjectionIndex(date="2026-12-02")
    index.by_pair[(gp._norm_team(home), gp._norm_team(away))] = bare
    grid_bare = _grid(home, away)
    assert gp.attach_nhl_game_projections(grid_bare, index) == summary_off and grid_bare == grid_off


def test_on_prices_every_line_and_keeps_the_published_ones(monkeypatch):
    grid_off, _, _ = _attach(monkeypatch, None)
    grid_on, summary, entry = _attach(monkeypatch, "on")
    assert _probs(grid_on) != _probs(grid_off)  # reachability: off != on
    probs = dict(((m, l), p) for m, l, p in _probs(grid_on))
    assert all(p is not None for p in probs.values())
    assert probs[("totals", 6.0)] == round(entry.p_over, 4)
    assert probs[("spreads", 1.5)] == round(entry.p_home_pl_minus_1_5, 4)
    assert probs[("totals", 5.5)] == round(gp._tail_above(entry.total_pmf, 5.5), 4)
    # away -1.5 / home +1.5: home covers unless the away side wins by 2+.
    p_away_by_2 = sum(p for k, p in entry.margin_pmf.items() if k <= -2)
    assert probs[("spreads", -1.5)] == pytest.approx(round(1.0 - p_away_by_2, 4), abs=1e-4)
    # monotone in the line; an integer line's push mass is on neither side, so over 6 == over 6.5
    assert probs[("totals", 5.5)] > probs[("totals", 6.0)] >= probs[("totals", 6.5)]
    assert probs[("spreads", -1.5)] > probs[("spreads", 1.5)] > probs[("spreads", 2.5)]
    assert summary["any_line_pricing"] == {"enabled": True, "rows_priced_from_distribution": 4}
    assert summary["rows_with_probability"] == 7


def test_flipped_orientation_restates_the_margin(monkeypatch):
    grid, _, entry = _attach(monkeypatch, "on", flip=True)
    probs = dict(((m, l), p) for m, l, p in _probs(grid))
    # The board's home is hockeysim's away: board home covers +1.5 (line 1.5... away point) etc.
    # Board P(home_b margin > L) = P(hockeysim margin < -L).
    for line in (1.5, -1.5, 2.5):
        expected = sum(p for k, p in entry.margin_pmf.items() if k < -line)
        assert probs[("spreads", line)] == pytest.approx(round(expected, 4), abs=1e-4)
    assert probs[("h2h", None)] == round(1.0 - entry.p_home_ml, 4)
