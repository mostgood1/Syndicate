"""NHL model-only prop rows the venues list and the books do not: skater prop rungs and club saves.

Lane `nhl-period-lines` (NHL owner), 2026-12-06, from execution's props census. SWITCH `SYNDICATE_NHL_PROP_RUNG_ROWS`
(ABSENT = OFF; off adds no row and changes nothing). Appended after the NHL prop join, so no join sees these rows.

WHY (fleet, 12-06, Kalshi KXNHLGOAL/PTS/AST for that day's games, 753 markets; `C:\\tmp\\nhl_venue\\gridjoin.py`):
the book grid's prop rows match 524 of them, and of the 229 left 221 are players hockeysim projects at a rung no
book quotes (points 2+ 83 and 3+ 36, assists 2+ 74, goals 2+/3+ 12, ...). Polymarket lists 55 club saves markets
(`astatc-nhl-...-saves-<club>-gte<N>`) that settle on the CLUB's saves, while the board prices one goalie.

SKATER RUNGS. For each (player, GOALS / POINTS / ASSISTS) hockeysim projects with a line slot, rows at every half point
from 0.5 up to the 2% tail that no book row already carries. When the player has a two-sided book row in the same
market, the Poisson mean is re-solved so P(over) at the book's line equals the market's no-vig fair there (the
market sets the level, the sim's Poisson family the shape: `football_model_rungs`' anchoring, for one parameter);
otherwise the sim's own mean is used. Edge WITHHELD on every row: these are for matching, display and price shopping.

CLUB SAVES. One row per club and half point, `market="team_total_saves"`, `team` = the club's full name, priced
NB(mean = the club's sim starter's projected saves, k = `SAVES_NB_K`, the production saves pricing). The venue counts
every goalie the club dresses; a pulled starter's relief saves are not in the starter's mean, so these rows read
slightly LOW in a blowout. Refused when the club has no sim starter or two of them. Joining them needs execution's
Polymarket join to admit `saves-<club>` against this shape (lead filed 12-06).
"""
from __future__ import annotations

import math
import os
from typing import Any, Mapping

PROP_RUNG_ROWS_ENV = "SYNDICATE_NHL_PROP_RUNG_ROWS"
BOARD_SOURCE = "nhl_prop_rung"
CLUB_SAVES_MARKET = "team_total_saves"
RUNG_EDGE_REASON = (
    "model-only NHL prop rung (hockeysim mean, re-solved to the book's main line when one exists): no independent "
    "model view, so no edge is published"
)
CLUB_SAVES_EDGE_REASON = (
    "club saves priced from the sim starter's projected saves (relief goalies not included): no edge is published"
)
SKATER_CODES = ("GOALS", "POINTS", "ASSISTS")
P_BAND = (0.02, 0.98)
_MAX_LINE = 6.5


# RELIEF-GOALIE TERM (2026-12-06, execution's PR 182 replay: club saves rows read BELOW Polymarket, 2 flips both low).
# The venue settles on the CLUB's saves, the board's anchor is the STARTER's. Measured on 532 regular-season club-games
# 2026-09-29..12-03 (fleet box scores, scratch `nhl_props_acc/gamelog.json`): a relief goalie appeared in 31 (5.8%),
# saving 9.77 on average then, so +0.57 saves per club-game. Relief also LOWERS the spread, because a pulled starter's
# low count is topped up: unconditional variance starter 45.8 vs club 37.2. Carried to the sim-mean frame, the
# starter's NB(k=16.367) variance 57.6 at mean 23.6 drops by the same 8.6 to ~49 for the club, i.e. k ~= 23.6 at mean
# 24.2. DERIVED, not fitted on graded club saves (no club-saves history yet). SWITCH `SYNDICATE_NHL_CLUB_SAVES_RELIEF`
# (ABSENT = OFF: club rows keep the starter-only price).
RELIEF_ENV = "SYNDICATE_NHL_CLUB_SAVES_RELIEF"

# RUNG LIMIT (2026-12-22, shape grade `scripts/nhl_prop_rung_shape_grade.py`, 11-01..12-21 outcomes: the anchored Poisson over-prices
# the deep rungs -- goals 3+ 2.7% vs 0.8% realised, assists 3.5+ and points 4.5+ 0% realised -- and assists fail pooled).
# SWITCH `SYNDICATE_NHL_PROP_RUNG_LIMIT` (ABSENT = OFF, byte-identical): skater rungs shrink to GOALS and POINTS, ANCHORED to a
# book main line (no sim-only ladders), and only the FIRST half point above that main line. Club saves rows are NOT affected.
RUNG_LIMIT_ENV = "SYNDICATE_NHL_PROP_RUNG_LIMIT"
LIMITED_CODES = frozenset({"GOALS", "POINTS"})


def rung_limit_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(RUNG_LIMIT_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}
RELIEF_SAVES_MEAN = 0.57
CLUB_SAVES_NB_K = 23.6


def relief_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(RELIEF_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(PROP_RUNG_ROWS_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def solve_poisson_mean(line: float, p_over: float) -> float | None:
    """The Poisson mean whose P(X > line) is `p_over`. Monotone in the mean, so bisection."""
    from syndicate.features.nhl.prop_projections import poisson_p_over

    if not (0.0 < p_over < 1.0):
        return None
    lo, hi = 1e-6, 30.0
    if not (poisson_p_over(line, lo) <= p_over <= poisson_p_over(line, hi)):
        return None
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if poisson_p_over(line, mid) < p_over:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def solve_nb_mean(line: float, p_over: float, k: float) -> float | None:
    """The NB(size k) mean whose P(X > line) is `p_over`. Monotone in the mean, so bisection."""
    from syndicate.features.nhl.prop_projections import nb_p_over

    if not (0.0 < p_over < 1.0):
        return None
    lo, hi = 0.1, 80.0
    if not (nb_p_over(line, lo, k) <= p_over <= nb_p_over(line, hi, k)):
        return None
    for _ in range(80):
        mid = (lo + hi) / 2.0
        if nb_p_over(line, mid, k) < p_over:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _events(grid: list[Any]) -> dict[str, Mapping[str, Any]]:
    """norm(club) -> one board row of that club's game (identity only), pregame rows first-seen."""
    from syndicate.features.nhl.prop_projections import _norm

    out: dict[str, Mapping[str, Any]] = {}
    for row in grid:
        if not isinstance(row, Mapping) or row.get("synthetic") or not row.get("event_id"):
            continue
        for club in (row.get("home_team"), row.get("away_team")):
            if club:
                out.setdefault(_norm(club), row)
    return out


def _identity(event: Mapping[str, Any]) -> dict[str, Any]:
    return {"sport": "nhl", "kind": "prop", "event_id": event.get("event_id"), "segment": "full",
            "home_team": event.get("home_team"), "away_team": event.get("away_team"),
            "commence_time": event.get("commence_time"), "league": event.get("league")}


def add_nhl_prop_rung_rows(grid: list[Any], index: Any, *, now: Any = None,
                           band: tuple[float, float] = P_BAND) -> dict[str, Any]:
    """Append skater prop rungs and club saves rows. `index` is `prop_projections.NhlPropProjectionIndex`."""
    from datetime import datetime, timezone

    from syndicate.features.nhl.prop_projections import _norm, line_refusal, market_code, nb_p_over, \
        poisson_p_over, SAVES_NB_K
    from syndicate.features.shared.football_model_rungs import _started
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    added: dict[str, int] = {}
    refused: dict[str, int] = {}

    def bump(d: dict[str, int], key: str, n: int = 1) -> None:
        d[key] = d.get(key, 0) + n

    events = _events(grid)
    # What the books already quote: (player, code) -> {line: row}
    book: dict[tuple[str, str], dict[float, Mapping[str, Any]]] = {}
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != "prop" or row.get("synthetic"):
            continue
        code = market_code(row.get("market"))
        try:
            line = round(float(row.get("line")), 1)
        except (TypeError, ValueError):
            continue
        if code:
            book.setdefault((_norm(row.get("player_name")), code), {})[line] = row

    new_rows: list[dict[str, Any]] = []
    starters: dict[str, list[tuple[str, float]]] = {}
    for (player, code), (team, _opp, lam) in index.by_key.items():
        ctx = index.context.get((player, code)) or {}
        if code == "SAVES":
            if str(ctx.get("sim_starter") or "") == "1" and lam > 0:
                starters.setdefault(team, []).append((player, lam))
            continue
        if code not in SKATER_CODES:
            continue
        reason = line_refusal(ctx, code)
        if reason is not None:
            bump(refused, "line_refusal")
            continue
        event = events.get(team)
        if event is None:
            bump(refused, "no_board_game")
            continue
        if _started(event, now):
            bump(refused, "started")
            continue
        quoted = book.get((player, code), {})
        mean, basis = lam, "sim_mean_poisson"
        main = max(quoted.values(), key=lambda r: int(r.get("books_quoting") or 0)) if quoted else None
        if main is not None:
            fair = _no_vig_over_probability(main)
            solved = solve_poisson_mean(float(main["line"]), fair) if fair is not None else None
            if solved is not None:
                mean, basis = solved, "sim_poisson_family_anchored_to_book_line"
        name = next((r.get("player_name") for r in quoted.values()), None) or player.title()
        line = 0.5
        limit_lo = limit_hi = None
        if rung_limit_enabled():
            if code not in LIMITED_CODES:
                bump(refused, "rung_limit_market")
                continue
            if basis != "sim_poisson_family_anchored_to_book_line":
                bump(refused, "rung_limit_no_book_anchor")
                continue
            limit_lo, limit_hi = float(main["line"]), float(main["line"]) + 1.0
        while line <= _MAX_LINE:
            if limit_lo is not None and not (limit_lo < line <= limit_hi):
                line += 1.0
                continue
            if line not in quoted:
                p = poisson_p_over(line, mean)
                if band[0] <= p <= band[1]:
                    new_rows.append({
                        **_identity(event), "market": code, "player_name": name, "player_team": team, "line": line,
                        "sides": ["over", "under"], "consensus": {}, "books": [], "books_quoting": 0, "cells": {},
                        "best": {}, "synthetic": BOARD_SOURCE,
                        "projection": {"source": BOARD_SOURCE, "basis": basis, "projected": round(mean, 3),
                                       "sim_mean": round(lam, 3), "side": "over", "model_prob_over": round(p, 4),
                                       "market_fair_prob_over": None, "edge_vs_market_pct": None,
                                       "edge_unavailable_reason": RUNG_EDGE_REASON},
                    })
                    bump(added, code)
            line += 1.0

    for team, goalies in starters.items():
        event = events.get(team)
        if event is None:
            bump(refused, "club_saves_no_board_game")
            continue
        if len(goalies) != 1:
            bump(refused, "club_saves_starter_ambiguous")
            continue
        if _started(event, now):
            bump(refused, "started")
            continue
        goalie, lam = goalies[0]
        basis, sim_lam = "sim_starter_saves_negbin", lam
        quoted = book.get((goalie, "SAVES"), {})
        main = max(quoted.values(), key=lambda r: int(r.get("books_quoting") or 0)) if quoted else None
        fair = _no_vig_over_probability(main) if main is not None else None
        solved = solve_nb_mean(float(main["line"]), fair, SAVES_NB_K) if fair is not None else None
        if solved is not None:
            lam, basis = solved, "starter_saves_negbin_anchored_to_book_line"
        k_club, relief = SAVES_NB_K, None
        if relief_enabled():
            relief = RELIEF_SAVES_MEAN
            lam, k_club, basis = lam + relief, CLUB_SAVES_NB_K, basis + "+relief_term"
        club = next((c for c in (event.get("home_team"), event.get("away_team")) if _norm(c) == team), team)
        for whole in range(max(0, int(lam - 4 * math.sqrt(lam + lam * lam / k_club))),
                           int(lam + 4 * math.sqrt(lam + lam * lam / k_club)) + 1):
            line = whole + 0.5
            p = nb_p_over(line, lam, k_club)
            if not (band[0] <= p <= band[1]):
                continue
            new_rows.append({
                **_identity(event), "market": CLUB_SAVES_MARKET, "team": club, "player_name": None, "line": line,
                "sides": ["over", "under"], "consensus": {}, "books": [], "books_quoting": 0, "cells": {}, "best": {},
                "synthetic": BOARD_SOURCE,
                "projection": {"source": BOARD_SOURCE, "basis": basis, "projected": round(lam, 3),
                               "sim_mean": round(sim_lam, 3), "starter": goalie, "relief_saves_mean": relief,
                               "nb_k": k_club, "side": "over", "model_prob_over": round(p, 4),
                               "market_fair_prob_over": None, "edge_vs_market_pct": None,
                               "edge_unavailable_reason": CLUB_SAVES_EDGE_REASON},
            })
            bump(added, CLUB_SAVES_MARKET)
    grid.extend(new_rows)
    return {"rows_added": added, "refused": refused}
