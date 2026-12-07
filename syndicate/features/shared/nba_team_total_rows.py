"""NBA team-total board rows (lane portfolio-monitor, 2026-12-06). ABSENT = OFF.

WHY. Kalshi lists ~420 NBA team totals a day (KXNBATEAMTOTAL, KXNBA1HTEAMTOTAL) and no book we read quotes one, so
there was no board row for them to join to. This appends one `team_totals` row per club per half-point line, PREGAME
and FULL GAME only, priced by basketball's `nba.team_total_price.price_row` from the game's own main total and spread
(market-implied, sd 11.5; `SYNDICATE_NBA_TEAM_TOTAL_PRICE`). With the price switch off the rows still carry identity
(so the venue joins can pair them) and no model number.

SHAPE (agreed with basketball 12-06): `kind="game"`, `market="team_totals"`, `segment="full"`, `team` = the club's full
name exactly as `home_team`/`away_team` spell it, `line`, `sides=["over","under"]`, `projection.model_prob_over`.
NO EDGE: the number is the books' own total and spread split per team, so `edge_vs_market_pct` is None and the reason
is named.

FIRST HALF (Kalshi KXNBA1HTEAMTOTAL, 154 markets on 12-06; added 12-07): one `segment="h1"` row per club per
half-point line, priced by `team_total_price.price_h1_row` (h1 team sd 8.1, fitted on 223 games) from the game's own h1
main total and spread rows, or from the full-game lines by share when a game has no h1 mains. Price switch shared; the
rows need ALSO `SYNDICATE_NBA_TEAM_TOTAL_H1_ROWS` (absent = off).

SWITCH `SYNDICATE_NBA_TEAM_TOTAL_ROWS` (absent = off). Appended after every other NBA join, so no other join sees them.
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from typing import Any, Mapping

from syndicate.features.shared.probability_refusal import refuse_published_certainty

ROWS_ENV = "SYNDICATE_NBA_TEAM_TOTAL_ROWS"
# First-half rows have their OWN switch (absent = off), on top of ROWS_ENV: an ff that lands them after the full-game rows
# load must not ship them outside a betting-change window.
H1_ROWS_ENV = "SYNDICATE_NBA_TEAM_TOTAL_H1_ROWS"
SOURCE = "nba_team_total_rows"
SPAN_SD = 2.5
P_BAND = (0.02, 0.98)
EDGE_REASON = (
    "team total priced as the books' own game total and spread split per team (market-implied): "
    "no independent model view, so no edge is published"
)
_IDENTITY = ("sport", "kind", "event_id", "home_team", "away_team", "commence_time", "league")


def rows_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(ROWS_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def h1_rows_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(H1_ROWS_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def _started(row: Mapping[str, Any], now: datetime) -> bool:
    try:
        start = datetime.fromisoformat(str(row.get("commence_time")).replace(" ", "T").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    return start <= now


H1_SEGMENT = "h1"


def _segment_mains(grid: list[Any], segment: str) -> dict[tuple[Any, str], tuple[float, float]]:
    """(event_id, family) -> (main line, fair) from the grid's main `totals`/`spreads` rows AT ONE SEGMENT, read the
    way `live_projection.main_lines_from_grid` reads the full game's (first row with a usable fair wins)."""
    from syndicate.features.nba import live_projection as lp

    out: dict[tuple[Any, str], tuple[float, float]] = {}
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != "game":
            continue
        family = lp.MAIN_MARKETS.get(str(row.get("market") or "").strip().lower())
        if family is None or str(row.get("segment") or "").strip().lower() != segment:
            continue
        proj = row.get("projection") if isinstance(row.get("projection"), Mapping) else {}
        line, fair = lp._num(row.get("line")), lp._num(proj.get("market_fair_prob_over"))
        if line is None or fair is None or not (0.0 < fair < 1.0):
            continue
        out.setdefault((row.get("event_id"), family), (line, fair))
    return out


def add_team_total_rows(grid: list[Any], *, now: datetime | None = None,
                        env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Append priced team-total rows for every pregame NBA game with a main total and spread. Returns a tally."""
    from syndicate.features.nba import live_projection as lp
    from syndicate.features.nba import team_total_price as ttp

    now = now or datetime.now(timezone.utc)
    tally: dict[str, int] = {}

    def bump(key: str, n: int = 1) -> None:
        tally[key] = tally.get(key, 0) + n

    mains = lp.main_lines_from_grid(grid, lambda r: r.get("event_id"))
    h1_mains = _segment_mains(grid, H1_SEGMENT)
    games: dict[Any, Mapping[str, Any]] = {}
    for row in grid:
        if isinstance(row, Mapping) and str(row.get("kind") or "") == "game" and row.get("event_id"):
            games.setdefault(row.get("event_id"), row)
    existing = {(r.get("event_id"), str(r.get("segment") or "full").lower(), str(r.get("team") or "").lower(),
                 r.get("line"))
                for r in grid if isinstance(r, Mapping) and str(r.get("market") or "") == "team_totals"}
    new_rows: list[dict[str, Any]] = []

    def ladder(base: Mapping[str, Any], segment: str, means: Mapping[str, Any], price: Any) -> None:
        event_id = base.get("event_id")
        for side in ("home", "away"):
            team = base.get(f"{side}_team")
            mean, sd = means[side], means["sd"]
            lo, hi = math.floor(mean - SPAN_SD * sd), math.ceil(mean + SPAN_SD * sd)
            for whole in range(lo, hi + 1):
                line = whole + 0.5
                if (event_id, segment, str(team or "").lower(), line) in existing:
                    continue
                # One EMPTY slot per side: the venue fan-in writes Kalshi's price only into a side that exists, and a
                # slot with no age always loses to a venue quote.
                row = {**base, "segment": segment, "team": team, "line": line, "best": {"over": {}, "under": {}}}
                priced = price(row)
                if priced is not None and not (P_BAND[0] <= priced["model_prob_over"] <= P_BAND[1]):
                    continue
                if priced is None and abs(line - mean) > 2.0 * sd:
                    continue  # unpriced: keep the ladder to the venues' usual range
                projection = {
                    "source": SOURCE, "basis": (priced or {}).get("basis", "unpriced"), "side": "over",
                    "model_prob_over": None if priced is None else round(priced["model_prob_over"], 4),
                    "team_mean": round(mean, 2), "team_sd": round(sd, 2), "market_fair_prob_over": None,
                    "edge_vs_market_pct": None, "edge_unavailable_reason": EDGE_REASON,
                }
                if segment == H1_SEGMENT:
                    projection["lines_source"] = means.get("source")
                row["projection"] = refuse_published_certainty(projection)
                new_rows.append(row)
                suffix = "" if segment == "full" else f"_{segment}"
                bump(("rows_priced" if priced is not None else "rows_unpriced") + suffix)

    for event_id, game in games.items():
        if _started(game, now):
            bump("started")
            continue
        total, spread = mains.get((event_id, "total")), mains.get((event_id, "margin"))
        base = {k: game.get(k) for k in _IDENTITY if k in game}
        base.update(kind="game", market="team_totals", segment="full", sides=["over", "under"], consensus={},
                    books=[], books_quoting=0, cells={}, synthetic=SOURCE)
        full = {} if total is None or spread is None else dict(
            total_line=total[0], total_fair=total[1], spread_line=spread[0], spread_fair=spread[1])
        if not full:
            bump("no_main_lines")
        else:
            means = ttp.team_means(**full, prog=0.0)
            if means is None:
                bump("unpriceable")
            else:
                ladder(base, "full", means,
                       lambda row, full=full: ttp.price_row(row, **full, prog=0.0, env=env))
        # FIRST HALF: the game's own h1 mains, else the full-game lines by share (inside h1_team_means). Own switch.
        if not h1_rows_enabled(env):
            continue
        h1_total, h1_spread = h1_mains.get((event_id, "total")), h1_mains.get((event_id, "margin"))
        h1 = dict(full)
        if h1_total is not None and h1_spread is not None:
            h1.update(h1_total_line=h1_total[0], h1_total_fair=h1_total[1],
                      h1_spread_line=h1_spread[0], h1_spread_fair=h1_spread[1])
        h1_means = ttp.h1_team_means(**h1) if h1 else None
        if h1_means is None:
            bump("no_main_lines_h1")
            continue
        bump(f"h1_lines_source_{h1_means['source']}")
        ladder(base, H1_SEGMENT, h1_means, lambda row, h1=h1: ttp.price_h1_row(row, env=env, **h1))
    grid.extend(new_rows)
    return tally
