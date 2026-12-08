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
    rows = [r for r in grid if r.get("market") == "team_totals" and r["segment"] == "full"]
    assert tally["rows_priced"] == len(rows) > 20
    assert {r["team"] for r in rows} == {"Houston Rockets", "Phoenix Suns"}
    home = {r["line"]: r["projection"]["model_prob_over"] for r in rows if r["team"] == "Houston Rockets"}
    away = {r["line"]: r["projection"]["model_prob_over"] for r in rows if r["team"] == "Phoenix Suns"}
    # Home covers when home - away > 6.5 with fair 0.5: home is projected ~6.5 points above away.
    shared = sorted(set(home) & set(away))
    assert shared and all(home[x] > away[x] for x in shared)
    assert all(r["projection"]["edge_vs_market_pct"] is None and r["projection"]["edge_unavailable_reason"]
               for r in rows)
    assert all(r["sides"] == ["over", "under"] for r in rows)


def test_price_off_rows_carry_identity_and_no_number():
    grid = _grid()
    T.add_team_total_rows(grid, now=NOW, env={})
    rows = [r for r in grid if r.get("market") == "team_totals"]
    assert rows and all(r["projection"]["model_prob_over"] is None for r in rows)


def test_started_game_gets_no_rows():
    grid = _grid(commence="2026-12-06T11:00:00Z")
    tally = T.add_team_total_rows(grid, now=NOW, env={"SYNDICATE_NBA_TEAM_TOTAL_PRICE": "on"})
    assert tally == {"started": 1} and not any(r.get("market") == "team_totals" for r in grid)


def _h1_mains(grid, total=114.5, spread=3.5):
    base = {k: grid[0][k] for k in ("sport", "kind", "event_id", "home_team", "away_team", "commence_time")}
    return grid + [
        {**base, "segment": "h1", "market": "totals", "line": total, "projection": {"market_fair_prob_over": 0.5}},
        {**base, "segment": "h1", "market": "spreads", "line": spread, "projection": {"market_fair_prob_over": 0.5}},
    ]


def test_first_half_rows_priced_from_the_games_own_h1_mains():
    grid = _h1_mains(_grid())
    tally = T.add_team_total_rows(grid, now=NOW, env={"SYNDICATE_NBA_TEAM_TOTAL_PRICE": "on", T.H1_ROWS_ENV: "on"})
    h1 = [r for r in grid if r.get("market") == "team_totals" and r["segment"] == "h1"]
    assert tally["rows_priced_h1"] == len(h1) > 10 and tally["h1_lines_source_h1_lines"] == 1
    assert {r["team"] for r in h1} == {"Houston Rockets", "Phoenix Suns"}
    home = {r["line"]: r["projection"] for r in h1 if r["team"] == "Houston Rockets"}
    away = {r["line"]: r["projection"] for r in h1 if r["team"] == "Phoenix Suns"}
    # h1 total 114.5 and home margin 3.5 at fair 0.5: home 59.0, away 55.5, sd 8.1.
    assert next(iter(home.values()))["team_mean"] == 59.0 and next(iter(away.values()))["team_mean"] == 55.5
    assert all(p["team_sd"] == 8.1 and p["lines_source"] == "h1_lines" for p in [*home.values(), *away.values()])
    assert abs(home[58.5]["model_prob_over"] - 0.5246) < 1e-3
    assert all(r["projection"]["edge_vs_market_pct"] is None for r in h1)
    # The full-game ladder still prices off the full-game mains, untouched by the h1 rows.
    assert all(r["line"] > 80 for r in grid if r.get("market") == "team_totals" and r["segment"] == "full")


def test_first_half_falls_back_to_the_full_game_share_without_h1_mains():
    grid = _grid()
    tally = T.add_team_total_rows(grid, now=NOW, env={"SYNDICATE_NBA_TEAM_TOTAL_PRICE": "on", T.H1_ROWS_ENV: "on"})
    h1 = [r for r in grid if r.get("market") == "team_totals" and r["segment"] == "h1"]
    assert h1 and tally["h1_lines_source_full_game_share"] == 1
    assert all(r["projection"]["lines_source"] == "full_game_share" for r in h1)
    assert all(35 < r["line"] < 85 for r in h1)


def test_first_half_price_off_rows_carry_identity_and_no_number():
    grid = _h1_mains(_grid())
    T.add_team_total_rows(grid, now=NOW, env={T.H1_ROWS_ENV: "on"})
    h1 = [r for r in grid if r.get("market") == "team_totals" and r["segment"] == "h1"]
    assert h1 and all(r["projection"]["model_prob_over"] is None for r in h1)


def test_first_half_rows_need_their_own_switch():
    grid = _h1_mains(_grid())
    tally = T.add_team_total_rows(grid, now=NOW, env={"SYNDICATE_NBA_TEAM_TOTAL_PRICE": "on"})
    assert not any(r.get("segment") == "h1" and r.get("market") == "team_totals" for r in grid)
    assert tally["rows_priced"] > 20 and not any(k.endswith("_h1") or k.startswith("h1_") for k in tally)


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


# --- display fan-in: Kalshi's team-total price lands on ITS club's row only --------------------------------------

def _kalshi_tt_payload():
    def m(suffix, title, yes, no):
        return {"ticker": f"KXNBATEAMTOTAL-26DEC06PHXHOU-{suffix}", "series": "KXNBATEAMTOTAL",
                "event_ticker": "KXNBATEAMTOTAL-26DEC06PHXHOU", "title": title,
                "yes_ask_dollars": yes, "no_ask_dollars": no}
    return {"fetched_at": "2026-12-06T19:00:00Z", "series": {"KXNBATEAMTOTAL": {"markets": [
        m("PHX111", "Phoenix over 110.5 points scored", 0.40, 0.62),
        m("HOU111", "Houston over 110.5 points scored", 0.66, 0.36),
    ]}}}


def _tt_grid():
    base = {"sport": "nba", "kind": "game", "event_id": "e1", "market": "team_totals", "segment": "full",
            "line": 110.5, "sides": ["over", "under"], "home_team": "Houston Rockets", "away_team": "Phoenix Suns",
            "commence_time": "2026-12-07T00:10:00Z", "best": {}}
    return [{**base, "team": "Phoenix Suns", "best": {"over": {}, "under": {}}},
            {**base, "team": "Houston Rockets", "best": {"over": {}, "under": {}}}]


def _fanin(monkeypatch):
    import time

    from syndicate.features.shared import kalshi_catalogue as cat
    from syndicate.features.shared import venue_quote_adapters as adapters
    from syndicate.features.shared.venue_quote_fanin import apply_venue_quotes_to_grid

    monkeypatch.setitem(cat.SERIES_SPORT, "KXNBATEAMTOTAL", "nba")
    monkeypatch.setattr(adapters, "_artifact", lambda parts: (_kalshi_tt_payload(), time.time()))
    grid = _tt_grid()
    games = [{"event_id": "e1", "home_team": "Houston Rockets", "away_team": "Phoenix Suns"}]
    quotes = adapters.kalshi_outcome("nba", "2026-12-06", games=games).quotes
    result = apply_venue_quotes_to_grid(grid, "nba", "2026-12-06",
                                        collected={"quotes": {q.key: q for q in quotes}, "by_source": {}})
    return grid, quotes, result


def test_fanin_off_publishes_and_paints_nothing(monkeypatch):
    monkeypatch.delenv("SYNDICATE_KALSHI_TEAM_TOTALS", raising=False)
    grid, quotes, _ = _fanin(monkeypatch)
    assert not [q for q in quotes if q.market == "team_totals"]
    assert all(not any(r["best"].values()) for r in grid)


def test_fanin_on_paints_each_clubs_own_price(monkeypatch):
    monkeypatch.setenv("SYNDICATE_KALSHI_TEAM_TOTALS", "on")
    grid, quotes, _ = _fanin(monkeypatch)
    tt = [q for q in quotes if q.market == "team_totals"]
    assert len(tt) == 4 and all("@" in q.key and q.game for q in tt)
    phx, hou = grid
    probs = {(r["team"], s): r["best"].get(s, {}).get("price_source") for r in grid for s in ("over", "under")}
    assert set(probs.values()) == {"kalshi"}, probs
    # Phoenix's over takes the PHX contract's YES (0.40 -> plus money); Houston's the HOU YES (0.66 -> minus money).
    assert phx["best"]["over"]["price"] > 0 > hou["best"]["over"]["price"]
