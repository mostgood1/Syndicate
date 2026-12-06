"""NBA team-total board rows (lane portfolio-monitor, 2026-12-06): absent = off, pregame only, both clubs, no edge."""
from __future__ import annotations

from datetime import datetime, timezone

from syndicate.features.shared import nba_team_total_rows as T

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _grid(commence="2026-12-07T00:10:00Z"):
    base = {"sport": "nba", "kind": "game", "event_id": "e1", "segment": "full", "home_team": "Houston Rockets",
            "away_team": "Phoenix Suns", "commence_time": commence}
    return [
        {**base, "market": "totals", "line": 228.5, "sides": ["over", "under"],
         "projection": {"market_fair_prob_over": 0.5}},
        {**base, "market": "spreads", "line": 6.5, "sides": ["away", "home"],
         "projection": {"market_fair_prob_over": 0.5}},
    ]


def test_env_absent_is_off(monkeypatch):
    monkeypatch.delenv(T.ROWS_ENV, raising=False)
    assert T.rows_enabled() is False


def test_rows_for_both_clubs_priced_and_split_by_the_spread():
    grid = _grid()
    tally = T.add_team_total_rows(grid, now=NOW, env={"SYNDICATE_NBA_TEAM_TOTAL_PRICE": "on"})
    rows = [r for r in grid if r.get("market") == "team_totals"]
    assert tally["rows_priced"] == len(rows) > 20
    assert {r["team"] for r in rows} == {"Houston Rockets", "Phoenix Suns"}
    home = {r["line"]: r["projection"]["model_prob_over"] for r in rows if r["team"] == "Houston Rockets"}
    away = {r["line"]: r["projection"]["model_prob_over"] for r in rows if r["team"] == "Phoenix Suns"}
    # Home covers when home - away > 6.5 with fair 0.5: home is projected ~6.5 points above away.
    shared = sorted(set(home) & set(away))
    assert shared and all(home[x] > away[x] for x in shared)
    assert all(r["projection"]["edge_vs_market_pct"] is None and r["projection"]["edge_unavailable_reason"]
               for r in rows)
    assert all(r["sides"] == ["over", "under"] and r["segment"] == "full" for r in rows)


def test_price_off_rows_carry_identity_and_no_number():
    grid = _grid()
    T.add_team_total_rows(grid, now=NOW, env={})
    rows = [r for r in grid if r.get("market") == "team_totals"]
    assert rows and all(r["projection"]["model_prob_over"] is None for r in rows)


def test_started_game_gets_no_rows():
    grid = _grid(commence="2026-12-06T11:00:00Z")
    tally = T.add_team_total_rows(grid, now=NOW, env={"SYNDICATE_NBA_TEAM_TOTAL_PRICE": "on"})
    assert tally == {"started": 1} and not any(r.get("market") == "team_totals" for r in grid)


def test_coverage_join_rows_carry_the_club_only_when_on(monkeypatch):
    from pipeline import venue_odds_loop as vol
    from syndicate.features.shared import book_grid_artifact

    grid = _grid()
    T.add_team_total_rows(grid, now=NOW, env={"SYNDICATE_NBA_TEAM_TOTAL_PRICE": "on"})
    monkeypatch.setattr(book_grid_artifact, "read_book_grid_artifact",
                        lambda sport, day: {"rows": grid} if sport == "nba" else None)
    monkeypatch.setattr(vol, "_GRID_SPORTS", ("nba",))
    monkeypatch.delenv("SYNDICATE_KALSHI_TEAM_TOTALS", raising=False)
    off = [r for r in vol.all_game_line_rows("2026-12-06") if r["sport"] == "nba"]
    assert not any(r["market"] == "team_totals" for r in off)
    monkeypatch.setenv("SYNDICATE_KALSHI_TEAM_TOTALS", "on")
    on = [r for r in vol.all_game_line_rows("2026-12-06") if r["market"] == "team_totals"]
    n_rows = sum(1 for r in grid if r.get("market") == "team_totals")
    assert len(on) == 2 * n_rows and {r["team"] for r in on} == {"Houston Rockets", "Phoenix Suns"}
