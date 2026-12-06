"""Model-only rungs: an NFL / NCAAF game-line row for every half-point line the pregame sim can price
(lane `nfl-live-cells`, 2026-12-06). NOTHING READS THIS YET.

WHY. Amyn wants every Polymarket and Kalshi line priced. The venue joins key a venue rung on (event_id, canonical market,
line, side, segment) against the BOARD, and the board carries only the lines books quote, so a venue rung at any other
line is dropped as `no_matching_board_row` (17:37Z 12-06: 2,870 across sports; Kalshi lists hundreds of NFL spread,
total, quarter and half rungs a day). The pregame sim already holds the whole margin and total histogram for every
segment (`football_segment_distributions` sidecar), so it can price ANY line. This module turns that sidecar into rows.

SHAPE (execution, 12-06): full-game and segment rows as `spreads_alt` / `totals_alt` with event_id, sport, home/away and
the exact line; spread sides are `home` / `away` at THAT club's signed line. No book price: `price` is None and
`market_fair_prob` is None. Execution keeps NFL/NCAAF alt rows refused (`alt_line_league_not_measured`) until it has
replayed these rows against venue rungs: with no book quote there is no inversion guard, so the replay comes first.

PROBABILITIES. Margin is HOME-POSITIVE (`home - away`). On a half-point line there is no push:
  home at line h covers when margin + h > 0, so P(home) = P(margin > -h); the away row is the same bet's other side at
  line -h with 1 - P(home). Over L wins when total > L. Raw sim frequencies: no smoothing, no market anchor, no
  calibration. The pregame NFL sim is known to be compressed against the market (12-06 read: about a third of the
  market's moves), which is exactly what the replay must measure before any of these rows is bet.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

SEGMENTS = ("full", "h1", "h2", "q1", "q2", "q3", "q4")
P_BAND = (0.02, 0.98)
SOURCE = "model_rung"


def _hist(raw: Any) -> dict[int, int]:
    out: dict[int, int] = {}
    if not isinstance(raw, Mapping):
        return out
    for k, v in raw.items():
        try:
            key, count = int(float(k)), int(v)
        except (TypeError, ValueError):
            continue
        if count > 0:
            out[key] = out.get(key, 0) + count
    return out


def _p_greater(hist: Mapping[int, int], threshold: float) -> float | None:
    n = sum(hist.values())
    if n <= 0:
        return None
    return sum(c for k, c in hist.items() if k > threshold) / n


def _half_lines(hist: Mapping[int, int]) -> list[float]:
    if not hist:
        return []
    lo, hi = min(hist), max(hist)
    return [x + 0.5 for x in range(lo - 1, hi + 1)]


def spread_rows(hist: Mapping[int, int], *, band: tuple[float, float] = P_BAND) -> list[tuple[str, float, float]]:
    """(side, signed line for that side's club, P(that side covers)) for every half-point home line in the band."""
    out = []
    for m in _half_lines(hist):  # m is a margin threshold; home line h = -m
        p_home = _p_greater(hist, m)
        if p_home is None or not (band[0] <= p_home <= band[1]):
            continue
        h = -m
        out.append(("home", h, p_home))
        out.append(("away", -h, 1.0 - p_home))
    return out


def total_rows(hist: Mapping[int, int], *, band: tuple[float, float] = P_BAND) -> list[tuple[str, float, float]]:
    out = []
    for line in _half_lines(hist):
        p_over = _p_greater(hist, line)
        if p_over is None or not (band[0] <= p_over <= band[1]):
            continue
        out.append(("over", line, p_over))
        out.append(("under", line, 1.0 - p_over))
    return out


def rung_rows(
    sport: str,
    block: Mapping[str, Any],
    event: Mapping[str, Any],
    *,
    game_id: str = "",
    segments: Iterable[str] = SEGMENTS,
    band: tuple[float, float] = P_BAND,
) -> list[dict[str, Any]]:
    """Every model-only row for one game. `event` carries the board's event_id / home_team / away_team /
    commence_time (the odds feed's identity, not the sim's game_id)."""
    segs = block.get("segments") if isinstance(block, Mapping) else None
    if not isinstance(segs, Mapping):
        return []
    sims = block.get("sims")
    base = {
        "sport": sport,
        "event_id": event.get("event_id"),
        "kind": "game",
        "home_team": event.get("home_team"),
        "away_team": event.get("away_team"),
        "commence_time": event.get("commence_time"),
        "price": None,
        "market_fair_prob": None,
        "source": SOURCE,
        "game_id": game_id,
        "sims": sims,
    }
    rows: list[dict[str, Any]] = []
    for segment in segments:
        seg = segs.get(segment)
        if not isinstance(seg, Mapping):
            continue
        for side, line, p in spread_rows(_hist(seg.get("margin_dist")), band=band):
            team = event.get("home_team") if side == "home" else event.get("away_team")
            rows.append({**base, "market": "spreads_alt", "segment": segment, "side": side, "selection": team,
                         "line": line, "model_prob": round(p, 6)})
        for side, line, p in total_rows(_hist(seg.get("total_points_dist")), band=band):
            rows.append({**base, "market": "totals_alt", "segment": segment, "side": side,
                         "selection": side.capitalize(), "line": line, "model_prob": round(p, 6)})
    return rows
