"""NBA team-total board rows (lane portfolio-monitor, 2026-12-06). ABSENT = OFF.

WHY. Kalshi lists ~420 NBA team totals a day (KXNBATEAMTOTAL, KXNBA1HTEAMTOTAL) and no book we read quotes one, so
there was no board row for them to join to. This appends one `team_totals` row per club per half-point line, PREGAME
and FULL GAME only, priced by basketball's `nba.team_total_price.price_row` from the game's own main total and spread
(market-implied, sd 11.5; `SYNDICATE_NBA_TEAM_TOTAL_PRICE`). With the price switch off the rows still carry identity
(so the venue joins can pair them) and no model number.

SHAPE (agreed with basketball 12-06): `kind="game"`, `market="team_totals"`, `segment="full"`, `team` = the club's full
name exactly as `home_team`/`away_team` spell it, `line`, `sides=["over","under"]`, `projection.model_prob_over`.
NO EDGE: the number is the books' own total and spread split per team, so `edge_vs_market_pct` is None and the reason
is named. First-half rows are not built: the price is a full-game split and has no h1 calibration yet.

SWITCH `SYNDICATE_NBA_TEAM_TOTAL_ROWS` (absent = off). Appended after every other NBA join, so no other join sees them.
"""
from __future__ import annotations

import math
import os
from datetime import datetime, timezone
from typing import Any, Mapping

from syndicate.features.shared.probability_refusal import refuse_published_certainty

ROWS_ENV = "SYNDICATE_NBA_TEAM_TOTAL_ROWS"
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


def _started(row: Mapping[str, Any], now: datetime) -> bool:
    try:
        start = datetime.fromisoformat(str(row.get("commence_time")).replace(" ", "T").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    return start <= now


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
    games: dict[Any, Mapping[str, Any]] = {}
    for row in grid:
        if isinstance(row, Mapping) and str(row.get("kind") or "") == "game" and row.get("event_id"):
            games.setdefault(row.get("event_id"), row)
    existing = {(r.get("event_id"), str(r.get("team") or "").lower(), r.get("line"))
                for r in grid if isinstance(r, Mapping) and str(r.get("market") or "") == "team_totals"}
    new_rows: list[dict[str, Any]] = []
    for event_id, game in games.items():
        if _started(game, now):
            bump("started")
            continue
        total, spread = mains.get((event_id, "total")), mains.get((event_id, "margin"))
        if total is None or spread is None:
            bump("no_main_lines")
            continue
        means = ttp.team_means(total_line=total[0], total_fair=total[1], spread_line=spread[0],
                               spread_fair=spread[1], prog=0.0)
        if means is None:
            bump("unpriceable")
            continue
        base = {k: game.get(k) for k in _IDENTITY if k in game}
        base.update(kind="game", market="team_totals", segment="full", sides=["over", "under"], consensus={},
                    books=[], books_quoting=0, cells={}, synthetic=SOURCE)
        for side in ("home", "away"):
            team = game.get(f"{side}_team")
            mean, sd = means[side], means["sd"]
            lo, hi = math.floor(mean - SPAN_SD * sd), math.ceil(mean + SPAN_SD * sd)
            for whole in range(lo, hi + 1):
                line = whole + 0.5
                if (event_id, str(team or "").lower(), line) in existing:
                    continue
                # One EMPTY slot per side: the venue fan-in writes Kalshi's price only into a side that exists, and a
                # slot with no age always loses to a venue quote.
                row = {**base, "team": team, "line": line, "best": {"over": {}, "under": {}}}
                priced = ttp.price_row(row, total_line=total[0], total_fair=total[1], spread_line=spread[0],
                                       spread_fair=spread[1], prog=0.0, env=env)
                if priced is not None and not (P_BAND[0] <= priced["model_prob_over"] <= P_BAND[1]):
                    continue
                if priced is None and abs(line - mean) > 2.0 * sd:
                    continue  # unpriced: keep the ladder to the venues' usual range
                row["projection"] = refuse_published_certainty({
                    "source": SOURCE, "basis": (priced or {}).get("basis", "unpriced"), "side": "over",
                    "model_prob_over": None if priced is None else round(priced["model_prob_over"], 4),
                    "team_mean": round(mean, 2), "team_sd": round(sd, 2), "market_fair_prob_over": None,
                    "edge_vs_market_pct": None, "edge_unavailable_reason": EDGE_REASON,
                })
                new_rows.append(row)
                bump("rows_priced" if priced is not None else "rows_unpriced")
    grid.extend(new_rows)
    return tally
