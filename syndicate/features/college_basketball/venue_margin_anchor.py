"""Venue-ladder margin anchor for college live re-sims (lane college-venue-margin-anchor, 2026-12-08).

WHY. A college live re-sim needs a margin anchor: the books' pre-tip close, else (switch on) the in-play back-out.
Books price only about a quarter of D-I women's games before the tip, but Kalshi lists a "<team> wins by over X
points" ladder for most of them days ahead. Measured on the fleet over 12-01..12-07 (WNCAAB): 241 of 313 simmed games
had no book close and refused `no_margin_anchor`; this ladder anchors 150 of those 241. On the 61 games with BOTH,
the ladder's 50% strike against the book close had median abs error 0.71, mean -0.27, 93% within 3 points, max 4.4
(NCAAB, 104 games: 0.34). `.syndicate/findings_2026-12-08_college_venue_anchor.md`.

RULE. Each strike's LAST quote strictly before the tip is read as a two-sided YES mid (bid and ask both known, at most
`MAX_QUOTE_WIDTH` apart); a wider or one-sided quote does not vote. A team's margin is the linear interpolation of the
strike where P(wins by over X) crosses 0.5, which needs two adjacent voting strikes straddling it. Either team's
ladder gives the home margin (an away ladder is negated); both are averaged. A quote at or after the tip NEVER votes,
and with no known tip there is no anchor. Limits: like the in-play anchor it agrees with the CLOSE, not outcomes.

SWITCH. OFF unless the league is listed in SYNDICATE_COLLEGE_LIVE_VENUE_ANCHOR_LEAGUES (comma or "+" separated). On,
it anchors games that then price live board rows: a BETTING change, loaded only in a betting-change window. The
consumer is `ncaab/live_resim.margin_anchor_for` (order: book close, this ladder, the in-play back-out).
"""
from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

ENV = "SYNDICATE_COLLEGE_LIVE_VENUE_ANCHOR_LEAGUES"
SOURCE = "kalshi_ladder_pretip"
VENUE = "kalshi"
MAX_QUOTE_WIDTH = 0.15

# team join key -> [(strike, quote points in capture order)] for one league-date's "wins by over" ladders.
Ladders = Mapping[str, Sequence[tuple[float, Sequence[Mapping[str, Any]]]]]


def enabled(league: str, env: Optional[Mapping[str, str]] = None) -> bool:
    """True only when `league` is listed in the switch. Absent, empty or any other value is OFF."""
    raw = str((env if env is not None else os.environ).get(ENV, "") or "")
    listed = {part.strip().lower() for part in raw.replace("+", ",").split(",") if part.strip()}
    return str(league or "").strip().lower() in listed


def _utc(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _num(value: Any) -> Optional[float]:
    try:
        return None if value is None else float(value)
    except (TypeError, ValueError):
        return None


def spread_ladders(markets: Mapping[str, Any], join_key: Callable[[Any], str]) -> dict[str, list[tuple[float, list]]]:
    """The venue daily-odds file's full-game spread ladders ("<team> wins by over X"), by team join key."""
    out: dict[str, list[tuple[float, list]]] = defaultdict(list)
    for row in (markets or {}).values():
        if (not isinstance(row, Mapping) or row.get("market") != "spreads" or not row.get("player")
                or str(row.get("side") or "over").lower() != "over"):
            continue
        strike = _num(row.get("line"))
        if strike is None:
            continue
        out[join_key(row.get("player"))].append((strike, list(row.get("points") or [])))
    return dict(out)


def quote_mid(point: Mapping[str, Any]) -> Optional[float]:
    """A quote's two-sided YES mid, or None when either side is unknown or the quote is wider than the cap.
    `yes` is the YES ask and `yes_bid` the YES bid; the NO side stands in for a missing one (ask = 1 - no_bid)."""
    bid, ask = _num(point.get("yes_bid")), _num(point.get("yes"))
    no_bid, no_ask = _num(point.get("no_bid")), _num(point.get("no"))
    if ask is None and no_bid is not None:
        ask = 1.0 - no_bid
    if bid is None and no_ask is not None:
        bid = 1.0 - no_ask
    if bid is None or ask is None or ask < bid or ask - bid > MAX_QUOTE_WIDTH:
        return None
    return (bid + ask) / 2.0


def ladder_margin(ladder: Sequence[tuple[float, Sequence[Mapping[str, Any]]]], tip: datetime) -> Optional[float]:
    """The team's margin where its pre-tip ladder crosses 0.5, or None."""
    voted: list[tuple[float, float]] = []
    for strike, points in ladder:
        last = None
        for point in points:
            at = _utc(point.get("ts")) if isinstance(point, Mapping) else None
            if at is not None and at < tip and (last is None or at >= last[0]):
                last = (at, point)
        mid = quote_mid(last[1]) if last is not None else None
        if mid is not None:
            voted.append((float(strike), mid))
    voted.sort()
    for (s1, p1), (s2, p2) in zip(voted, voted[1:]):
        if p1 >= 0.5 >= p2 and p1 > p2:
            return s1 + (p1 - 0.5) / (p1 - p2) * (s2 - s1)
    return None


def home_margin(ladders: Ladders, home_key: str, away_key: str, tip: Optional[datetime]) -> Optional[float]:
    """The pre-tip home margin the ladders imply (both teams' reads averaged), or None."""
    if tip is None:
        return None
    reads = []
    home = ladder_margin(ladders.get(home_key) or (), tip)
    if home is not None:
        reads.append(home)
    away = ladder_margin(ladders.get(away_key) or (), tip)
    if away is not None:
        reads.append(-away)
    return sum(reads) / len(reads) if reads else None


def ladders_for(league: str, date_str: str, join_key: Callable[[Any], str]) -> dict[str, list[tuple[float, list]]]:
    """Kalshi's spread ladders for a league-date from `venue_odds/kalshi__<league>__<date>.json`; {} when absent."""
    from syndicate.features.shared.venue_daily_odds import daily_odds_path

    try:
        payload = json.loads(Path(daily_odds_path(VENUE, league, str(date_str))).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return spread_ladders((payload or {}).get("markets") or {}, join_key)
