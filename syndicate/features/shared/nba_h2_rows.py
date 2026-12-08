"""NBA SECOND-HALF spread and total board rows (lane portfolio-monitor, 2026-12-08). ABSENT = OFF.

WHY. Kalshi lists ~76 NBA second-half markets a day (KXNBA2HSPREAD, KXNBA2HTOTAL; 12-08: 38 + 38) and the board had no
`h2` row for any of them (full, h1 and q1-q4 only; no book we read quotes a pregame second half), so every one refused
`segment_has_no_matching_series`. Kalshi's second half INCLUDES OVERTIME (its rules: "2nd half markets are inclusive of
overtime"), which is exactly full game minus first half on the books' own lines.

PRICE (market-implied, no edge). Implied mean = the full game's market mean minus the first half's
(`team_total_price.h1_team_means`: the h1 main lines when a game has them, else the full game's by share). Widths are
FITTED by the basketball owner (2026-12-08, 333 games, overtime included):
    margin: Normal(implied, sd 10.7), no bias
    total:  0.952 x N(implied - 1.1, 12.3) + 0.048 x N(implied + 21.3, 16.5)   (the second part is overtime)
The total mixture lands within 2.3 pp of the real over rate at every rung. The number is the books' own split, so
`edge_vs_market_pct` is None with the reason named, as for team totals.

SHAPE. `kind="game"`, `segment="h2"`, `market` `totals_alt` / `spreads_alt`, one row per half-point line, sides
over/under and home/away. A spread `line` is in the grid's frame (the AWAY club's handicap: home covers when
home - away > line) and `projection.model_prob_over` is P(over) / P(home covers).

SWITCH `SYNDICATE_NBA_H2_ROWS` (absent = off). Appended after every other NBA join, so no other join sees them.
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from statistics import NormalDist
from typing import Any, Mapping

from syndicate.features.shared.probability_refusal import refuse_published_certainty

ENV = "SYNDICATE_NBA_H2_ROWS"
SOURCE = "nba_h2_rows"
SEGMENT = "h2"
MARGIN_SD = 10.7
# (weight, mean shift from the implied mean, sd): regulation, then overtime.
TOTAL_MIXTURE = ((0.952, -1.1, 12.3), (0.048, 21.3, 16.5))
FIT_STAMP = "nba-h2 fit 2026-12-08 basketball-owner (333 games, OT included)"
SPAN_SD = 2.5
P_BAND = (0.02, 0.98)
EDGE_REASON = (
    "second half priced as the books' own full game minus first half (market-implied): no independent model view, "
    "so no edge is published"
)
_IDENTITY = ("sport", "kind", "event_id", "home_team", "away_team", "commence_time", "league")
_N = NormalDist()


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def _started(row: Mapping[str, Any], now: datetime) -> bool:
    try:
        start = datetime.fromisoformat(str(row.get("commence_time")).replace(" ", "T").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    return start <= now


def h2_means(*, total_line: Any, total_fair: Any, spread_line: Any, spread_fair: Any, h1_total_line: Any = None,
             h1_total_fair: Any = None, h1_spread_line: Any = None, h1_spread_fair: Any = None) -> dict[str, Any] | None:
    """Second-half total and margin means and widths, or None when the full game's lines are missing."""
    from syndicate.features.nba import live_projection as lp
    from syndicate.features.nba import team_total_price as ttp

    T = ttp._market_mean(total_line, total_fair, lp.sd_for("total", 0.0))
    M = ttp._market_mean(spread_line, spread_fair, lp.sd_for("margin", 0.0))
    if T is None or M is None:
        return None
    h1 = ttp.h1_team_means(h1_total_line=h1_total_line, h1_total_fair=h1_total_fair, h1_spread_line=h1_spread_line,
                           h1_spread_fair=h1_spread_fair, total_line=total_line, total_fair=total_fair,
                           spread_line=spread_line, spread_fair=spread_fair)
    if h1 is None:
        return None
    return {"total": T - h1["total"], "margin": M - h1["margin"], "h1_source": h1["source"]}


def p_over_total(line: float, implied: float) -> float:
    return sum(w * (1.0 - _N.cdf((line - (implied + shift)) / sd)) for w, shift, sd in TOTAL_MIXTURE)


def p_home_covers(line: float, implied: float) -> float:
    return 1.0 - _N.cdf((line - implied) / MARGIN_SD)


def add_h2_rows(grid: list[Any], *, now: datetime | None = None, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Append priced second-half spread and total ladders for every pregame NBA game with full-game mains. Tally."""
    from syndicate.features.nba import live_projection as lp
    from syndicate.features.shared.nba_team_total_rows import _segment_mains

    now = now or datetime.now(timezone.utc)
    tally: dict[str, int] = {}

    def bump(key: str, n: int = 1) -> None:
        tally[key] = tally.get(key, 0) + n

    mains = lp.main_lines_from_grid(grid, lambda r: r.get("event_id"))
    h1_mains = _segment_mains(grid, "h1")
    games: dict[Any, Mapping[str, Any]] = {}
    for row in grid:
        if isinstance(row, Mapping) and str(row.get("kind") or "") == "game" and row.get("event_id"):
            games.setdefault(row.get("event_id"), row)
    existing = {(r.get("event_id"), str(r.get("market") or ""), r.get("line"))
                for r in grid if isinstance(r, Mapping) and str(r.get("segment") or "").lower() == SEGMENT}
    new_rows: list[dict[str, Any]] = []
    for event_id, game in games.items():
        if _started(game, now):
            bump("started")
            continue
        total, spread = mains.get((event_id, "total")), mains.get((event_id, "margin"))
        if total is None or spread is None:
            bump("no_main_lines")
            continue
        h1t, h1s = h1_mains.get((event_id, "total")), h1_mains.get((event_id, "margin"))
        means = h2_means(total_line=total[0], total_fair=total[1], spread_line=spread[0], spread_fair=spread[1],
                         h1_total_line=h1t[0] if h1t else None, h1_total_fair=h1t[1] if h1t else None,
                         h1_spread_line=h1s[0] if h1s else None, h1_spread_fair=h1s[1] if h1s else None)
        if means is None:
            bump("unpriceable")
            continue
        bump(f"h1_source_{means['h1_source']}")
        base = {k: game.get(k) for k in _IDENTITY if k in game}
        base.update(kind="game", segment=SEGMENT, consensus={}, books=[], books_quoting=0, cells={}, synthetic=SOURCE)
        for market, mean, sd, sides, price in (
                ("totals_alt", means["total"], TOTAL_MIXTURE[0][2], ["over", "under"], p_over_total),
                ("spreads_alt", means["margin"], MARGIN_SD, ["home", "away"], p_home_covers)):
            for whole in range(math.floor(mean - SPAN_SD * sd), math.ceil(mean + SPAN_SD * sd) + 1):
                line = whole + 0.5
                if (event_id, market, line) in existing:
                    continue
                p = price(line, mean)
                if not (P_BAND[0] <= p <= P_BAND[1]):
                    continue
                projection = {
                    "source": SOURCE, "basis": "market_implied", "side": sides[0], "model_prob_over": round(p, 4),
                    "h2_implied_mean": round(mean, 2), "h1_lines_source": means["h1_source"], "fit": FIT_STAMP,
                    "market_fair_prob_over": None, "edge_vs_market_pct": None, "edge_unavailable_reason": EDGE_REASON,
                }
                new_rows.append({**base, "market": market, "line": line, "sides": list(sides),
                                 "best": {s: {} for s in sides}, "projection": refuse_published_certainty(projection)})
                bump(f"rows_{market}")
    grid.extend(new_rows)
    return tally
