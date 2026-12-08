"""NBA second-half board rows (lane portfolio-monitor, 2026-12-08): absent = off, pregame only, full minus h1, no edge."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import nba_h2_rows as H

NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def _grid(commence="2026-12-09T00:10:00Z", h1=None):
    base = {"sport": "nba", "kind": "game", "event_id": "e1", "segment": "full", "home_team": "Houston Rockets",
            "away_team": "Phoenix Suns", "commence_time": commence}
    grid = [
        {**base, "market": "totals", "line": 228.5, "sides": ["over", "under"],
         "projection": {"market_fair_prob_over": 0.5}},
        {**base, "market": "spreads", "line": 6.5, "sides": ["away", "home"],
         "projection": {"market_fair_prob_over": 0.5}},
    ]
    if h1:
        grid += [{**base, "segment": "h1", "market": "totals", "line": h1[0],
                  "projection": {"market_fair_prob_over": 0.5}},
                 {**base, "segment": "h1", "market": "spreads", "line": h1[1],
                  "projection": {"market_fair_prob_over": 0.5}}]
    return grid


def _h2(grid, market):
    return {r["line"]: r for r in grid if r.get("segment") == "h2" and r.get("market") == market}


def test_env_absent_is_off(monkeypatch):
    monkeypatch.delenv(H.ENV, raising=False)
    assert H.enabled() is False
    assert H.enabled({H.ENV: "on"}) is True


def test_rows_are_full_minus_h1_and_carry_no_edge():
    grid = _grid(h1=(115.5, 4.5))
    tally = H.add_h2_rows(grid, now=NOW)
    totals, spreads = _h2(grid, "totals_alt"), _h2(grid, "spreads_alt")
    assert tally["rows_totals_alt"] == len(totals) > 10 and tally["rows_spreads_alt"] == len(spreads) > 10
    assert tally["h1_source_h1_lines"] == 1
    # Fairs of 0.5 put each implied mean on its line: second half total 228.5 - 115.5 = 113, margin 6.5 - 4.5 = 2.
    assert spreads[1.5]["projection"]["model_prob_over"] > 0.5 > spreads[2.5]["projection"]["model_prob_over"]
    assert totals[112.5]["projection"]["h2_implied_mean"] == pytest.approx(113.0)
    assert spreads[1.5]["projection"]["h2_implied_mean"] == pytest.approx(2.0)
    # The fitted widths: margin N(implied, 10.7); total the regulation/overtime mixture.
    assert spreads[1.5]["projection"]["model_prob_over"] == pytest.approx(1 - H._N.cdf(-0.5 / 10.7), abs=1e-4)
    expect = 0.952 * (1 - H._N.cdf((112.5 - 111.9) / 12.3)) + 0.048 * (1 - H._N.cdf((112.5 - 134.3) / 16.5))
    assert totals[112.5]["projection"]["model_prob_over"] == pytest.approx(expect, abs=1e-4)
    for row in list(totals.values()) + list(spreads.values()):
        proj = row["projection"]
        assert proj["edge_vs_market_pct"] is None and proj["edge_unavailable_reason"]
        assert 0.02 <= proj["model_prob_over"] <= 0.98 and row["kind"] == "game" and row["books_quoting"] == 0
    assert all(r["sides"] == ["home", "away"] for r in spreads.values())


def test_no_h1_lines_fall_back_to_the_full_game_share():
    grid = _grid()
    tally = H.add_h2_rows(grid, now=NOW)
    assert tally["h1_source_full_game_share"] == 1
    mean = next(iter(_h2(grid, "totals_alt").values()))["projection"]["h2_implied_mean"]
    assert mean == pytest.approx(228.5 * (1 - 0.503), abs=0.01)


def test_overtime_part_fattens_the_high_total_tail():
    # 30 points over the implied mean: the regulation part gives ~0.5%, the overtime part ~1.4% more.
    p = H.p_over_total(143.0, 113.0)
    regulation_only = 1 - H._N.cdf((143.0 - 111.9) / 12.3)
    assert 0.015 < p < 0.03 and p > 3 * regulation_only


def test_started_or_unpriced_games_get_no_rows():
    grid = _grid(commence="2026-12-08T11:00:00Z")
    assert H.add_h2_rows(grid, now=NOW) == {"started": 1} and not _h2(grid, "totals_alt")
    grid = _grid()[:1]
    assert H.add_h2_rows(grid, now=NOW) == {"no_main_lines": 1}


def test_an_existing_h2_row_is_not_duplicated():
    grid = _grid(h1=(115.5, 4.5))
    grid.append({**grid[0], "segment": "h2", "market": "totals_alt", "line": 112.5})
    H.add_h2_rows(grid, now=NOW)
    assert sum(1 for r in grid if r.get("segment") == "h2" and r.get("line") == 112.5
               and r.get("market") == "totals_alt") == 1


def test_enrichment_hook_is_present():  # reachability is measured by the census replay (off != on)
    import inspect

    from syndicate.features.shared import board_enrichment

    src = inspect.getsource(board_enrichment)
    assert "nba_h2_rows as _h2_rows" in src and "_h2_rows.enabled()" in src
