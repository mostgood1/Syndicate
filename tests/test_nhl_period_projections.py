"""NHL P1-P3 board rows (lane `nhl-period-lines`): shown from the period distributions, never priced.

- no `period_pmfs` in the artifact -> the join is byte-identical to before (rows skipped and counted);
- with them -> every P1-P3 h2h / spreads / totals row gets `display_prob_over` in its own frame, while
  `model_prob_over` and `edge_vs_market_pct` stay None with the refusal named (display only);
- a flipped orientation restates the period margin.
"""
from __future__ import annotations

import copy

import pytest

from syndicate.features.nhl import game_projections as gp
from syndicate.features.nhl.sim_engine.hockeysim.game_market_sim import SimConfig, simulate_from_period_lambdas

HP = [1.05, 1.1, 1.15]
AP = [0.9, 0.95, 1.0]


def _period_pmfs():
    cfg = SimConfig(n_sims=20000, random_state=7, tie_weight=0.3, full_game_settlement=True,
                    ot_home_win_prob=0.52, emit_pmfs=True, emit_period_pmfs=True, empty_net_p=0.2)
    return simulate_from_period_lambdas(HP, AP, total_line=6.0, cfg=cfg)["period_pmfs"]


def _entry(with_periods: bool) -> gp.NhlGameProjectionEntry:
    return gp.NhlGameProjectionEntry(
        home="Boston Bruins", away="Chicago Blackhawks", p_home_ml=0.58, model_total=6.1, model_spread=0.3,
        p_home_pl_minus_1_5=0.3, p_over=0.52, totals_line_used=6.0, anchor_state="anchored",
        period_pmfs=_period_pmfs() if with_periods else None,
    )


def _grid(home="Boston Bruins", away="Chicago Blackhawks"):
    def row(market, segment, line, prices):
        return {"kind": "game", "market": market, "segment": segment, "line": line, "home_team": home,
                "away_team": away, "commence_time": "2099-12-02T00:00:00Z", **prices}
    two = {"sides": ["home", "away"], "consensus": {"home": -110, "away": -110}}
    ou = {"sides": ["over", "under"], "consensus": {"over": -110, "under": -110}}
    return [
        row("h2h", "full", None, two),
        row("h2h", "p1", None, two),
        row("totals", "p2", 1.5, ou),
        row("spreads", "p3", -0.5, two),
        row("h2h_3_way", "p1", None, {}),
    ]


def _attach(entry, grid):
    index = gp.NhlGameProjectionIndex(date="2026-12-02")
    index.by_pair[(gp._norm_team(entry.home), gp._norm_team(entry.away))] = entry
    return gp.attach_nhl_game_projections(grid, index)


def test_without_period_pmfs_the_join_is_unchanged(monkeypatch):
    monkeypatch.delenv(gp.ENV_ANY_LINE, raising=False)
    grid = _grid()
    summary = _attach(_entry(False), grid)
    assert "period_display" not in summary
    assert summary["rows_non_full_segment"] == 3
    assert all("projection" not in r for r in grid if r["segment"] != "full")


def test_period_rows_are_shown_and_never_priced(monkeypatch):
    monkeypatch.delenv(gp.ENV_ANY_LINE, raising=False)
    entry = _entry(True)
    grid_off = _grid()
    summary_off = _attach(_entry(False), grid_off)
    grid = _grid()
    summary = _attach(entry, grid)
    # reachability: off != on, and the full-game row is untouched by the period work
    assert grid[0] == grid_off[0]
    assert summary["period_display"] == {"rows_considered": 3, "rows_shown": 3, "priced": 0}
    assert {k: v for k, v in summary.items() if k != "period_display"} == summary_off
    by_seg = {(r["market"], r["segment"]): r.get("projection") for r in grid}
    for key in (("h2h", "p1"), ("totals", "p2"), ("spreads", "p3")):
        proj = by_seg[key]
        assert proj["display_only"] is True and proj["model_prob_over"] is None
        assert proj["edge_vs_market_pct"] is None
        assert proj["edge_unavailable_reason"].startswith(gp.REASON_PERIOD_DISPLAY_ONLY)
        assert proj["model_skill"]["state"] == "unmeasured"
        assert proj["market_fair_prob_over"] == pytest.approx(0.5, abs=1e-4)
        assert 0.0 < proj["display_prob_over"] < 1.0
    p = entry.period_pmfs
    win = sum(v for k, v in p["p1"]["margin"].items() if k > 0)
    lose = sum(v for k, v in p["p1"]["margin"].items() if k < 0)
    assert by_seg[("h2h", "p1")]["display_prob_over"] == round(win / (win + lose), 4)
    assert by_seg[("totals", "p2")]["display_prob_over"] == round(gp._tail_above(p["p2"]["total"], 1.5), 4)
    assert by_seg[("spreads", "p3")]["display_prob_over"] == round(gp._tail_above(p["p3"]["margin"], -0.5), 4)
    assert by_seg[("h2h_3_way", "p1")] is None  # not a two-sided market: counted elsewhere, untouched


def test_flipped_orientation_restates_the_period_margin(monkeypatch):
    monkeypatch.delenv(gp.ENV_ANY_LINE, raising=False)
    entry = _entry(True)
    grid = _grid(home="Chicago Blackhawks", away="Boston Bruins")
    _attach(entry, grid)
    proj = {(r["market"], r["segment"]): r.get("projection") for r in grid}[("spreads", "p3")]
    expected = sum(v for k, v in entry.period_pmfs["p3"]["margin"].items() if -k > -0.5)
    assert proj["display_prob_over"] == pytest.approx(round(expected, 4), abs=1e-4)
    assert proj["orientation_flipped"] is True


def test_period_pmfs_parse_round_trip_and_refuse_malformed():
    from syndicate.features.nhl.sim_engine.hockeysim.artifacts import _period_pmfs_json

    pmfs = _period_pmfs()
    parsed = gp._parse_period_pmfs(_period_pmfs_json(pmfs))
    assert parsed is not None and sorted(parsed) == ["p1", "p2", "p3"]
    assert parsed["p2"]["total"] == pytest.approx({k: round(v, 9) for k, v in pmfs["p2"]["total"].items()})
    assert gp._parse_period_pmfs("") is None
    broken = copy.deepcopy(pmfs)
    del broken["p3"]
    assert gp._parse_period_pmfs(_period_pmfs_json(broken)) is None
