"""NBA winning-margin bucket rows (lane nba-live-projection, 2026-12-08). ABSENT = OFF.

WHY. Polymarket lists winning-margin buckets per club (`astatc-nba-<game>-wm-<club>-<lo>-<hi>`: 1-5, 6-10, 11-15,
16-20, 21+, ten legs a game, overtime included). No book we read quotes one, so there was no board row for the venue
join to key on. This appends one row per club per bucket, PREGAME and FULL GAME only, in the shape execution asked for
12-08: `kind="game"`, `market="winning_margin"`, `segment="full"`, `team` (full club name as home_team/away_team spell
it), `margin_lo`, `margin_hi` (None for 21+), `line=None`, `sides=["yes","no"]`, `projection.model_prob`. Execution
keys them on (event, team, lo, hi).

THE PRICE: the books' own margin. The home margin D ~ Normal(mu, MARGIN_SD), mu from the game's main spread row
(ledger frame: home covers when home - away > line; fair = P(home covers)): mu = line + MARGIN_SD x Phi^-1(fair).
P(club wins by lo..hi) = P(lo - 0.5 < D_club < hi + 0.5), and the tie mass P(|D| < 0.5) (regulation ties go to
overtime, whose margins are small) is split evenly into each club's 1-5 bucket. Final margins include overtime, as the
venue's do.

MEASURED (read-only, 333 NBA games 10-21..12-06, closing consensus margin from the book-quote log, ESPN finals incl.
OT, `.syndicate/research/2026-12-04_nba_live_projection/`): final margin minus the market margin, bias -0.4, sd 13.7
(the live table's pregame margin sd is 11.8; too narrow for final margins). Bucket hit rates vs this model at sd 13.5,
666 club-games: 1-5 0.119 real / 0.137 model, 6-10 0.146 / 0.112, 11-15 0.095 / 0.090, 16-20 0.051 / 0.066,
21+ 0.090 / 0.094. Only 6-10 runs the same way on train (before 11-20) and test (+2.7 and +4.3 pp): late fouling
pushes close games out of 1-5. Not corrected here (one bucket, 110 test games); it is the first thing a graded replay
should read. Market-consistent, NOT a sim edge: the edge is withheld by name and nothing here may be green.

SWITCH `SYNDICATE_NBA_WINNING_MARGIN_ROWS` (absent = off). Appended after every other NBA join.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from statistics import NormalDist
from typing import Any, Mapping, Optional

from syndicate.features.shared.probability_refusal import refuse_published_certainty

ENV = "SYNDICATE_NBA_WINNING_MARGIN_ROWS"
SOURCE = "nba_winning_margin_rows"
BASIS = "market_implied_margin"
MARKET = "winning_margin"
MARGIN_SD = 13.5
BUCKETS: tuple[tuple[int, Optional[int]], ...] = ((1, 5), (6, 10), (11, 15), (16, 20), (21, None))
FIT_STAMP = "nba-winning-margin fit 2026-10-21..12-06 (333 games), final margin incl. OT"
EDGE_REASON = (
    "winning margin priced as the books' own spread (market-implied Normal margin): no independent model view, "
    "so no edge is published"
)
_IDENTITY = ("sport", "kind", "event_id", "home_team", "away_team", "commence_time", "league")
_N = NormalDist()


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def home_margin_mean(spread_line: Any, spread_fair: Any, sd: float = MARGIN_SD) -> Optional[float]:
    try:
        line, fair = float(spread_line), float(spread_fair)
    except (TypeError, ValueError):
        return None
    if not (0.0 < fair < 1.0):
        return None
    return line + sd * _N.inv_cdf(fair)


def bucket_prob(club_mean: float, lo: int, hi: Optional[int], sd: float = MARGIN_SD) -> float:
    """P(the club wins by lo..hi points), club_mean = the club's expected margin (home mean, or minus it for away)."""
    upper = 1.0 if hi is None else _N.cdf((hi + 0.5 - club_mean) / sd)
    p = upper - _N.cdf((lo - 0.5 - club_mean) / sd)
    if lo == 1:
        p += 0.5 * (_N.cdf((0.5 - club_mean) / sd) - _N.cdf((-0.5 - club_mean) / sd))
    return max(0.0, min(1.0, p))


def _started(row: Mapping[str, Any], now: datetime) -> bool:
    try:
        start = datetime.fromisoformat(str(row.get("commence_time")).replace(" ", "T").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True
    return start <= now


def add_winning_margin_rows(grid: list[Any], *, now: datetime | None = None) -> dict[str, Any]:
    """Append ten priced bucket rows for every pregame NBA game with a main spread. Returns a tally."""
    from syndicate.features.nba import live_projection as lp

    now = now or datetime.now(timezone.utc)
    tally: dict[str, int] = {}

    def bump(key: str, n: int = 1) -> None:
        tally[key] = tally.get(key, 0) + n

    mains = lp.main_lines_from_grid(grid, lambda r: r.get("event_id"))
    games: dict[Any, Mapping[str, Any]] = {}
    for row in grid:
        if isinstance(row, Mapping) and str(row.get("kind") or "") == "game" and row.get("event_id"):
            games.setdefault(row.get("event_id"), row)
    existing = {(r.get("event_id"), str(r.get("team") or "").lower(), r.get("margin_lo"), r.get("margin_hi"))
                for r in grid if isinstance(r, Mapping) and str(r.get("market") or "") == MARKET}
    new_rows: list[dict[str, Any]] = []
    for event_id, game in games.items():
        if _started(game, now):
            bump("started")
            continue
        spread = mains.get((event_id, "margin"))
        mu = None if spread is None else home_margin_mean(*spread)
        if mu is None:
            bump("no_main_spread")
            continue
        base = {k: game.get(k) for k in _IDENTITY if k in game}
        base.update(kind="game", market=MARKET, segment="full", line=None, sides=["yes", "no"], consensus={},
                    books=[], books_quoting=0, cells={}, best={"yes": {}, "no": {}}, synthetic=SOURCE)
        for side, club_mean in (("home", mu), ("away", -mu)):
            team = game.get(f"{side}_team")
            for lo, hi in BUCKETS:
                if (event_id, str(team or "").lower(), lo, hi) in existing:
                    continue
                row = {**base, "team": team, "margin_lo": lo, "margin_hi": hi}
                row["projection"] = refuse_published_certainty({
                    "source": SOURCE, "basis": BASIS, "side": "yes",
                    "model_prob": round(bucket_prob(club_mean, lo, hi), 4),
                    "club_margin_mean": round(club_mean, 2), "margin_sd": MARGIN_SD, "fit": FIT_STAMP,
                    "market_fair_prob": None, "edge_vs_market_pct": None, "edge_unavailable_reason": EDGE_REASON,
                })
                new_rows.append(row)
                bump("rows")
    grid.extend(new_rows)
    return tally
