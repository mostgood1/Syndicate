from __future__ import annotations

import math
from datetime import datetime, timezone

import pytest

from syndicate.features.nfl import pass_completions as PC
from syndicate.features.shared import football_model_rungs as M

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _play(pid, *, week=1, complete=True, sack=False, two=False):
    return {"passer_player_id": pid, "pass_attempt": "1", "complete_pass": "1" if complete else "0",
            "sack": "1" if sack else "0", "two_point_attempt": "1" if two else "0", "week": week}


def test_counts_use_official_attempts_and_respect_the_week():
    plays = [_play("q"), _play("q", complete=False), _play("q", sack=True), _play("q", two=True),
             _play("q", week=5), _play("x")]
    assert PC.completion_counts(plays, "q", before_week=5) == (1, 2)
    assert PC.completion_counts(plays, "q") == (2, 3)
    assert PC.league_completion_rate(plays, before_week=5) == pytest.approx(2 / 3)


def test_regression_and_distribution():
    assert PC.regressed_rate(0, 0, 0.64) == pytest.approx(0.64)
    assert PC.regressed_rate(70, 100, 0.64, prior=100) == pytest.approx(0.67)
    mean, sd = PC.completion_distribution(35.0, 6.0, 0.65)
    assert mean == pytest.approx(22.75)
    assert sd == pytest.approx(math.sqrt(35 * 0.65 * 0.35 + (0.65 * 6) ** 2))
    assert PC.name_key("C.J.  Stroud") == "c j stroud"


def _att_row(consensus=None):
    return {"sport": "nfl", "kind": "prop", "event_id": "e1", "segment": "full", "market": "Passing Attempts",
            "player_name": "Dak Prescott", "line": 34.5, "home_team": "Seattle Seahawks",
            "away_team": "Dallas Cowboys", "commence_time": "2026-12-08T01:15:00Z", "sides": ["over", "under"],
            "books_quoting": 7, "consensus": consensus or {"over": -110, "under": -110}}


TABLE = {"players": {"dak prescott": {"cp": 0.65}}}
BASE = {"projected_value": 30.0, "projected_sd": 6.0, "sample_games": 12}


def test_completion_rungs_anchor_attempts_to_the_main_fair():
    from syndicate.features.nfl.props import _nfl_prop_model_probability as f
    grid = [_att_row()]
    cov = M.add_nfl_pass_completion_rung_rows(grid, lambda s, p: BASE if s == "passing_attempts" else None, TABLE, now=NOW)
    rungs = {r["line"]: r for r in grid if r.get("synthetic") == M.BOARD_SOURCE}
    assert rungs and cov["rows_added"]["passing_completions"] == len(rungs)
    a = next(iter(rungs.values()))["rung_anchor"]
    assert f(stat="passing_attempts", mean=a["anchored_attempts"], stdev=6.0, n=12, line=34.5) == pytest.approx(0.5, abs=1e-3)
    assert a["anchored_mean"] == pytest.approx(0.65 * a["anchored_attempts"], abs=1e-2)
    assert all(r["market"] == "Passing Completions" and r["projection"]["edge_vs_market_pct"] is None for r in rungs.values())
    probs = [rungs[k]["projection"]["model_prob_over"] for k in sorted(rungs)]
    assert probs == sorted(probs, reverse=True)
    # The ladder straddles the mean.
    assert min(rungs) < a["anchored_mean"] < max(rungs)


def test_completion_rung_refusals():
    late = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)
    inputs = lambda s, p: BASE
    assert M.add_nfl_pass_completion_rung_rows([_att_row()], inputs, None, now=NOW)["refused"] == {"no_completion_table": 1}
    assert M.add_nfl_pass_completion_rung_rows([_att_row()], inputs, TABLE, now=late)["refused"] == {"started": 1}
    assert M.add_nfl_pass_completion_rung_rows([_att_row()], inputs, {"players": {}}, now=NOW)["refused"] == {"no_completion_rate": 1}
    assert M.add_nfl_pass_completion_rung_rows([_att_row()], lambda s, p: None, TABLE, now=NOW)["refused"] == {"no_model_inputs": 1}


def test_REACHABILITY_completion_rungs_need_both_switches(monkeypatch):
    from syndicate.features.shared import board_enrichment as BE
    from syndicate.features.shared import nfl_segment_projections as NSP
    from syndicate.features.shared import nfl_prop_projections as NPP

    class Idx:
        entries = {"x": 1}
        season, week = 2026, 13

        def inputs_for(self, s, p):
            return BASE

    monkeypatch.setattr(NSP, "load_nfl_segment_blocks", lambda *a, **k: {})
    monkeypatch.setattr(NPP, "load_nfl_prop_projections", lambda *a, **k: Idx())
    monkeypatch.setattr(PC, "load_table", lambda *a, **k: TABLE)
    monkeypatch.setattr(M, "_started", lambda row, now: False)

    def run(env):
        for key in (M.RUNG_ROWS_ENV, M.PASS_COMPLETION_ENV):
            monkeypatch.delenv(key, raising=False)
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        grid = [_att_row()]
        BE._attach_projections_by_sport(grid, sport="nfl", selected_date="2026-12-07")
        return [r for r in grid if r.get("market") == "Passing Completions"]

    assert run({}) == []
    assert run({M.RUNG_ROWS_ENV: "on"}) == []
    assert run({M.PASS_COMPLETION_ENV: "on"}) == []
    assert run({M.RUNG_ROWS_ENV: "on", M.PASS_COMPLETION_ENV: "on"})
