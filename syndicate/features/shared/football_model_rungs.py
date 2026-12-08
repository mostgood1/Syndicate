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


# ---------------------------------------------------------------- NFL player props
#
# The prop model is PARAMETRIC (`nfl/props._nfl_prop_model_probability`: season-rate mean + spread, Normal/log-normal
# blend for yardage, Poisson for counts), so it prices any line. The week's projection artifact
# (`nfl_prop_projections_<season>_wk<week>.json`) carries one row per quoted (player, stat, line) with the mean, sd and
# sample size it used; every row of one (player, stat) shares them, so one row is enough to price the whole ladder.
# Every emitted rung is checked against the artifact's own probability at the artifact's own line (`check`), so a mean
# that was adjusted somewhere this module cannot see shows up as a mismatch instead of a silently different price.

# Projection stat -> the odds feed's market key (the board's prop rows and `fetch_alt_ladders` use these).
PROP_MARKET_KEYS = {
    "passing_yards": "player_pass_yds", "passing_tds": "player_pass_tds", "passing_attempts": "player_pass_attempts",
    "interceptions": "player_pass_interceptions", "rushing_yards": "player_rush_yds",
    "rushing_attempts": "player_rush_attempts", "receiving_yards": "player_reception_yds",
    "receptions": "player_receptions", "anytime_td": "player_anytime_td",
}
# Yardage ladders step by 5 (x4.5 / x9.5: every 10-yard venue rung and the books' 5-yard alts); counts by 1.
_PROP_STEP = {"passing_yards": 5.0, "rushing_yards": 5.0, "receiving_yards": 5.0}


def _prop_lines(stat: str, mean: float, sd: float | None) -> list[float]:
    step = _PROP_STEP.get(stat, 1.0)
    width = 4.0 * (sd if sd and sd > 0 else max(1.0, mean ** 0.5))
    top = mean + width
    out, x = [], step - 0.5
    while x <= top:
        out.append(round(x, 1))
        x += step
    return out


def prop_rung_rows(
    projection_rows: Iterable[Mapping[str, Any]],
    events: Mapping[frozenset, Mapping[str, Any]],
    *,
    band: tuple[float, float] = P_BAND,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Over/under rows at every ladder rung for each (game, player, stat) in the projection artifact.

    `events` maps frozenset({home, away}) (canonical lower-case names) to the odds event. Returns (rows, tally); the
    tally's `check_mismatch` counts artifact rows whose own probability this pricer does not reproduce."""
    from syndicate.features.nfl.props import _nfl_prop_model_probability

    tally: dict[str, int] = {}

    def bump(key: str, n: int = 1) -> None:
        tally[key] = tally.get(key, 0) + n

    seen: dict[tuple[str, str, str], Mapping[str, Any]] = {}
    for r in projection_rows:
        parts = str(r.get("market") or "").split("::")
        stat = parts[0]
        if stat not in PROP_MARKET_KEYS or len(parts) < 2:
            bump("unknown_stat")
            continue
        try:
            mean = float(r.get("projected_value"))
            n = int(r.get("sample_games") or 0)
        except (TypeError, ValueError):
            bump("no_mean")
            continue
        sd = r.get("projected_sd")
        sd = float(sd) if sd is not None else None
        if len(parts) == 3:
            try:
                artifact_line = float(parts[2])
            except ValueError:
                artifact_line = None
            if artifact_line is not None and r.get("sim_projection") is not None:
                mine = _nfl_prop_model_probability(stat=stat, mean=mean, stdev=sd, n=n, line=artifact_line)
                bump("checked")
                if mine is None or abs(mine - float(r["sim_projection"])) > 1e-4:
                    bump("check_mismatch")
        seen.setdefault((str(r.get("game_id") or ""), parts[1], stat), {**r, "_mean": mean, "_sd": sd, "_n": n})

    rows: list[dict[str, Any]] = []
    for (game, player, stat), r in seen.items():
        teams = frozenset(t.strip().lower() for t in game.split("|"))
        event = events.get(teams)
        if event is None:
            bump("no_odds_event")
            continue
        base = {"sport": "nfl", "event_id": event.get("event_id"), "kind": "prop", "segment": "full",
                "home_team": event.get("home_team"), "away_team": event.get("away_team"),
                "commence_time": event.get("commence_time"), "player_name": r.get("entity"),
                "player_team": r.get("player_team"), "market": PROP_MARKET_KEYS[stat], "stat": stat,
                "price": None, "market_fair_prob": None, "source": SOURCE, "sample_games": r["_n"]}
        if stat == "anytime_td":
            p = _nfl_prop_model_probability(stat=stat, mean=r["_mean"], stdev=None, n=r["_n"], line=None)
            if p is not None and band[0] <= p <= band[1]:
                rows.append({**base, "side": "yes", "selection": "Yes", "line": None, "model_prob": round(p, 6)})
                bump("rows:anytime_td")
            continue
        for line in _prop_lines(stat, r["_mean"], r["_sd"]):
            p = _nfl_prop_model_probability(stat=stat, mean=r["_mean"], stdev=r["_sd"], n=r["_n"], line=line)
            if p is None or not (band[0] <= p <= band[1]):
                continue
            rows.append({**base, "side": "over", "selection": "Over", "line": line, "model_prob": round(p, 6)})
            rows.append({**base, "side": "under", "selection": "Under", "line": line, "model_prob": round(1 - p, 6)})
            bump(f"rows:{stat}", 2)
    return rows, tally


# ================================================================ BOARD RUNGS, ANCHORED (default off)
#
# Execution's replay of the raw rows above (12-06): the join orientation passed (game rungs 0 -> 1,446, props 2,772),
# but the RAW sim is not market-anchored -- 22-30% of matched NFL rungs sat more than 15 pp from the venue (median gap
# 0.07-0.08, p90 0.21-0.25) and Army-Navy totals ran ~25 points high (P(under 38.5) 0.02 vs the venue's 0.56). So the
# rows the BOARD carries are anchored, the college way (`college_game_projections.add_college_rung_rows`):
#
# - THE MARKET SETS THE LEVEL, THE SIM SETS THE SHAPE. For each (event, market, segment) the main line is the row the
#   most books quote. The sim's histogram is SHIFTED until its probability at the main line equals the market's no-vig
#   fair there (or 0.5 when the main row is one-sided), then every other rung is read off the shifted histogram. Props:
#   the player's mean is solved the same way against the main prop line, keeping the model's spread and sample size.
# - NO EDGE. A rung's probability is the market's own main-line view carried along the sim's shape, so the edge is
#   WITHHELD by name (`RUNG_EDGE_REASON`): the rows are for matching, display and price shopping. Execution's join
#   keeps NFL/NCAAF alt rows refused until its replay PASSes; this switch only puts the rows on the board.
#
# `SYNDICATE_FOOTBALL_RUNG_ROWS` (ABSENT = OFF). Appended AFTER every other football join, so no other join ever sees a
# rung row. Rows are never added for a game that has started.

RUNG_ROWS_ENV = "SYNDICATE_FOOTBALL_RUNG_ROWS"
BOARD_SOURCE = "football_rung_ladder"
RUNG_EDGE_REASON = (
    "rung priced by the main-line-anchored sim ladder (the market's main-line fair carried along the sim's shape): "
    "no independent model view, so no edge is published"
)
_GAME_RUNG_MARKETS = {"spreads": "spreads_alt", "totals": "totals_alt"}
# Points either side of the main line the ladder covers, by segment.
_SPAN = {"full": 16.0, "h1": 10.0, "h2": 10.0, "q1": 7.0, "q2": 7.0, "q3": 7.0, "q4": 7.0}
_IDENTITY = ("sport", "kind", "event_id", "segment", "player_name", "home_team", "away_team", "commence_time", "league")


def board_rungs_enabled(env: Mapping[str, str] | None = None) -> bool:
    import os

    raw = str((env if env is not None else os.environ).get(RUNG_ROWS_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def _smoothed_p_above(items: list[tuple[float, float]], total: float, threshold: float, shift: float) -> float:
    """P(X + shift > threshold) with each integer outcome spread uniformly over [v - 0.5, v + 0.5]: continuous and
    monotone in `shift`, so the anchor solve is a clean bisection and a half-point rung never sits on a tie."""
    acc = 0.0
    for value, count in items:
        lo = value + shift - 0.5
        frac = min(1.0, max(0.0, (lo + 1.0) - threshold))
        acc += count * frac
    return acc / total


def _bisect(fn, target: float, lo: float, hi: float, increasing: bool = True, iters: int = 60) -> float | None:
    f_lo, f_hi = fn(lo), fn(hi)
    if increasing and not (f_lo <= target <= f_hi):
        return None
    for _ in range(iters):
        mid = (lo + hi) / 2.0
        if (fn(mid) < target) == increasing:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def anchored_game_ladder(hist: Mapping[int, int], main_line: float, fair: float | None) -> tuple[float, Any] | None:
    """(shift, p_above(line)) for a game histogram anchored at `main_line`. `fair` = market P(X > main_line); None
    means one-sided, and the ladder is centred so P = 0.5 there."""
    items = [(float(v), float(c)) for v, c in hist.items() if c > 0]
    total = sum(c for _, c in items)
    if total <= 0:
        return None
    target = 0.5 if fair is None else min(0.99, max(0.01, float(fair)))
    shift = _bisect(lambda s: _smoothed_p_above(items, total, main_line, s), target, -80.0, 80.0)
    if shift is None:
        return None
    return shift, (lambda line: _smoothed_p_above(items, total, line, shift))


def _segment_hist(block: Mapping[str, Any], segment: str, market: str) -> dict[int, int]:
    segs = block.get("segments") if isinstance(block, Mapping) else None
    seg = segs.get(segment) if isinstance(segs, Mapping) else None
    if not isinstance(seg, Mapping):
        return {}
    return _hist(seg.get("margin_dist" if market == "spreads" else "total_points_dist"))


def _started(row: Mapping[str, Any], now: Any) -> bool:
    from datetime import datetime

    try:
        start = datetime.fromisoformat(str(row.get("commence_time")).replace(" ", "T").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return True  # unknown start: no pregame ladder rather than one that may be live
    return start <= now


def _rung_row(main: Mapping[str, Any], market: str, line: float, prob: float, anchor: Mapping[str, Any],
              side_label: str) -> dict[str, Any]:
    row = {k: main.get(k) for k in _IDENTITY if k in main}
    row.update(
        market=market, line=line, sides=list(main.get("sides") or []), consensus={}, books=[], books_quoting=0,
        cells={}, best={}, synthetic=BOARD_SOURCE, rung_anchor=dict(anchor),
        projection={
            "source": BOARD_SOURCE, "basis": f"{anchor.get('basis')}/anchored_to_main_line", "side": side_label,
            "model_prob_over": round(prob, 4), "market_fair_prob_over": None, "edge_vs_market_pct": None,
            "edge_unavailable_reason": RUNG_EDGE_REASON, "rung_anchor": dict(anchor),
        },
    )
    return row


def _main_rows(grid: list[Any], *, kind: str, markets: Iterable[str]) -> dict[tuple, dict[str, Any]]:
    wanted = set(markets)
    slots: dict[tuple, dict[str, Any]] = {}
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != kind or row.get("synthetic"):
            continue
        market = str(row.get("market") or "").strip()
        if market.lower() not in wanted and market not in wanted:
            continue
        try:
            line = float(row.get("line"))
        except (TypeError, ValueError):
            continue
        segment = str(row.get("segment") or "full").strip().lower() or "full"
        key = (row.get("event_id"), market, segment, str(row.get("player_name") or ""))
        slot = slots.setdefault(key, {"lines": set(), "main": None})
        slot["lines"].add(round(line, 1))
        books = int(row.get("books_quoting") or 0)
        if slot["main"] is None or books > int(slot["main"].get("books_quoting") or 0):
            slot["main"] = row
    return slots


def add_game_rung_rows(grid: list[Any], block_for, *, now: Any = None,
                       band: tuple[float, float] = P_BAND) -> dict[str, Any]:
    """Anchored spreads_alt / totals_alt rows for every football game segment with a main line. `block_for(row)` is
    the sport's own segment-block lookup (the same one its segment join uses)."""
    from datetime import datetime, timezone
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    added: dict[str, int] = {}
    refused: dict[str, int] = {}
    new_rows: list[dict[str, Any]] = []
    for (event_id, market, segment, _p), slot in _main_rows(grid, kind="game", markets=_GAME_RUNG_MARKETS).items():
        main = slot["main"]
        market = market.lower()
        if segment not in _SPAN:
            continue
        if _started(main, now):
            refused["started"] = refused.get("started", 0) + 1
            continue
        block = block_for(main)
        hist = _segment_hist(block, segment, market) if block else {}
        if not hist:
            refused["no_sim_histogram"] = refused.get("no_sim_histogram", 0) + 1
            continue
        center = float(main["line"])
        fair = _no_vig_over_probability(main)
        ladder = anchored_game_ladder(hist, center, fair)
        if ladder is None:
            refused["anchor_unsolvable"] = refused.get("anchor_unsolvable", 0) + 1
            continue
        shift, p_above = ladder
        anchor = {"center": center, "main_line": center, "market": market, "segment": segment,
                  "main_fair": None if fair is None else round(float(fair), 4), "shift": round(shift, 3),
                  "basis": "smartsim2_segment" if fair is not None else "smartsim2_segment_no_fair_centred"}
        span = _SPAN[segment]
        home = str(main.get("home_team") or "")
        for whole in range(int((center - span) // 1), int(center + span) + 2):
            rung = whole + 0.5
            if abs(rung - center) > span or round(rung, 1) in slot["lines"]:
                continue
            p = p_above(rung)
            if not (band[0] <= p <= band[1]):
                continue
            new_rows.append(_rung_row(main, _GAME_RUNG_MARKETS[market], rung, p, anchor,
                                      home if market == "spreads" else "over"))
            name = f"{_GAME_RUNG_MARKETS[market]}:{segment}"
            added[name] = added.get(name, 0) + 1
    grid.extend(new_rows)
    return {"rows_added": added, "refused": refused}


_PROP_STEP_BY_LABEL = {"passing yards": 5.0, "rushing yards": 5.0, "receiving yards": 5.0}


def add_nfl_prop_rung_rows(grid: list[Any], inputs_for, *, now: Any = None,
                           band: tuple[float, float] = P_BAND) -> dict[str, Any]:
    """Anchored over/under prop rows at every ladder rung around each NFL player's main prop line.
    `inputs_for(stat, player_key)` is `NflPropProjectionIndex.inputs_for`."""
    from datetime import datetime, timezone
    from syndicate.features.nfl.props import (
        _NFL_PROP_MARKET_TO_STAT, _nfl_prop_join_market_key, _nfl_prop_model_probability,
    )
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    by_label = {str(k).strip().casefold(): v for k, v in _NFL_PROP_MARKET_TO_STAT.items()}
    added: dict[str, int] = {}
    refused: dict[str, int] = {}
    new_rows: list[dict[str, Any]] = []
    labels = [k for k, v in _NFL_PROP_MARKET_TO_STAT.items() if v != "anytime_td"]
    for (_e, label, segment, player), slot in _main_rows(grid, kind="prop", markets=labels).items():
        main = slot["main"]
        stat = _NFL_PROP_MARKET_TO_STAT.get(label) or by_label.get(label.casefold())
        if stat is None or stat == "anytime_td" or segment != "full":
            continue
        if _started(main, now):
            refused["started"] = refused.get("started", 0) + 1
            continue
        parts = _nfl_prop_join_market_key(stat, player, None).split("::")
        base = inputs_for(parts[0], parts[1]) if len(parts) >= 2 else None
        try:
            sd = float(base["projected_sd"]) if base and base.get("projected_sd") is not None else None
            n = int(base.get("sample_games") or 0) if base else 0
        except (TypeError, ValueError):
            sd, n = None, 0
        if base is None or n < 2:
            refused["no_model_inputs"] = refused.get("no_model_inputs", 0) + 1
            continue
        center = float(main["line"])
        fair = _no_vig_over_probability(main)
        target = 0.5 if fair is None else min(0.99, max(0.01, float(fair)))

        def p_at(mean: float, line: float) -> float:
            v = _nfl_prop_model_probability(stat=stat, mean=mean, stdev=sd, n=n, line=line)
            return 0.0 if v is None else float(v)

        mean = _bisect(lambda m: p_at(m, center), target, 0.01, max(10.0, center * 4.0 + 20.0))
        if mean is None:
            refused["anchor_unsolvable"] = refused.get("anchor_unsolvable", 0) + 1
            continue
        anchor = {"center": center, "main_line": center, "market": label, "segment": "full",
                  "main_fair": None if fair is None else round(float(fair), 4), "anchored_mean": round(mean, 3),
                  "model_mean": base.get("projected_value"),
                  "basis": "nfl_prop_rate" if fair is not None else "nfl_prop_rate_no_fair_centred"}
        step = _PROP_STEP_BY_LABEL.get(label.casefold(), 1.0)
        width = 4.0 * (sd if sd and sd > 0 else max(1.0, mean ** 0.5))
        x = step - 0.5
        while x <= mean + width:
            rung = round(x, 1)
            x += step
            if rung in slot["lines"]:
                continue
            p = p_at(mean, rung)
            if not (band[0] <= p <= band[1]):
                continue
            new_rows.append(_rung_row(main, label, rung, p, anchor, "over"))
            added[stat] = added.get(stat, 0) + 1
    grid.extend(new_rows)
    return {"rows_added": added, "refused": refused}


# MULTI-TD RUNGS (lane football-model-rungs, coordinator relay 2026-12-06 "close these gaps, default-off").
# Polymarket lists `td-<player>-gte2` / `gte3` (2+ / 3+ TDs) beside the anytime `gte1`; the board carries only the
# line-less "Anytime TD" yes/no row, so 59 of the 12-06/12-07 pregame NFL prop misses were these. A row here is
# market "Anytime TD" AT A LINE (1.5 = 2+, 2.5 = 3+), which the Polymarket join's `prop_row_line` already reads as
# `gte<line+0.5>`. Priced by a Poisson count anchored to the main row's no-vig P(>=1): lambda = -ln(1 - fair).
# Edge withheld (`RUNG_EDGE_REASON`) like every other rung. Needs `SYNDICATE_FOOTBALL_RUNG_ROWS` AND this switch.
MULTI_TD_ENV = "SYNDICATE_FOOTBALL_MULTI_TD_RUNGS"
MULTI_TD_MARKET = "Anytime TD"
MULTI_TD_LINES = (1.5, 2.5)
# Most anytime-TD rows carry a Yes price only (354 of 424 pregame on 12-06). Their fair is the Yes implied probability
# divided by this margin. MEASURED 12-06/12-07 pregame: the two-sided rows' median overround is 1.065 / 1.062; one-sided
# rows are mostly long shots, which carry more hold, so 1.08 errs toward a LOWER P(>=2) (the safe direction for a Yes).
ONE_SIDED_TD_MARGIN = 1.08


def multi_td_rungs_enabled(env: Mapping[str, str] | None = None) -> bool:
    import os

    raw = str((env if env is not None else os.environ).get(MULTI_TD_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def poisson_at_least(lam: float, k: int) -> float:
    """P(X >= k) for X ~ Poisson(lam)."""
    import math

    if lam <= 0.0:
        return 0.0 if k > 0 else 1.0
    term, below = math.exp(-lam), 0.0
    for i in range(k):
        below += term
        term *= lam / (i + 1)
    return max(0.0, min(1.0, 1.0 - below))


def _one_sided_yes_fair(row: Mapping[str, Any]) -> float | None:
    """Fair P(yes) of a Yes-only row: consensus Yes implied / `ONE_SIDED_TD_MARGIN`; None when unreadable."""
    price = None
    for side, value in (row.get("consensus") or {}).items():
        if str(side).strip().lower() == "yes":
            price = value
    try:
        american = float(price)
    except (TypeError, ValueError):
        return None
    if -100.0 < american < 100.0:
        return None
    implied = 100.0 / (american + 100.0) if american > 0 else -american / (-american + 100.0)
    return implied / ONE_SIDED_TD_MARGIN


def add_nfl_multi_td_rung_rows(grid: list[Any], *, now: Any = None, band: tuple[float, float] = P_BAND,
                               lines: Iterable[float] = MULTI_TD_LINES) -> dict[str, Any]:
    """2+ / 3+ TD rows beside each pregame NFL "Anytime TD" row with a two-sided price."""
    import math
    from datetime import datetime, timezone
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    added = 0
    refused: dict[str, int] = {}
    best: dict[tuple, Mapping[str, Any]] = {}
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != "prop" or row.get("synthetic"):
            continue
        if str(row.get("market") or "").strip().casefold() != MULTI_TD_MARKET.casefold():
            continue
        if row.get("line") is not None or str(row.get("segment") or "full").strip().lower() not in {"", "full"}:
            continue
        key = (row.get("event_id"), str(row.get("player_name") or ""))
        if key not in best or int(row.get("books_quoting") or 0) > int(best[key].get("books_quoting") or 0):
            best[key] = row
    existing = {(r.get("event_id"), str(r.get("player_name") or ""), round(float(r["line"]), 1))
                for r in grid if isinstance(r, Mapping) and str(r.get("market") or "").strip().casefold()
                == MULTI_TD_MARKET.casefold() and isinstance(r.get("line"), (int, float))}
    new_rows: list[dict[str, Any]] = []
    for (event_id, player), main in best.items():
        if not player:
            continue
        if _started(main, now):
            refused["started"] = refused.get("started", 0) + 1
            continue
        fair = _no_vig_over_probability(main)
        basis = "nfl_td_poisson"
        if fair is None:
            fair = _one_sided_yes_fair(main)
            basis = "nfl_td_poisson_one_sided"
        if fair is None or not (0.0 < float(fair) < 1.0):
            refused["no_fair"] = refused.get("no_fair", 0) + 1
            continue
        lam = -math.log(1.0 - float(fair))
        anchor = {"center": 0.5, "main_line": 0.5, "market": MULTI_TD_MARKET, "segment": "full",
                  "main_fair": round(float(fair), 4), "anchored_mean": round(lam, 4), "model_mean": None,
                  "basis": basis}
        for line in lines:
            line = round(float(line), 1)
            if (event_id, player, line) in existing:
                continue
            p = poisson_at_least(lam, int(math.floor(line)) + 1)
            if not (band[0] <= p <= band[1]):
                refused["out_of_band"] = refused.get("out_of_band", 0) + 1
                continue
            new_rows.append(_rung_row(main, MULTI_TD_MARKET, line, p, anchor, "yes"))
            added += 1
    grid.extend(new_rows)
    return {"rows_added": {"multi_td": added}, "refused": refused}


# PASS-COMPLETION RUNGS (lane football-model-rungs, coordinator relay 2026-12-06 "build the NFL pass-completions prop
# model ... default-off, with anchored rungs like the others"). No feed book quotes completions, so there is no main row:
# each QB's Passing Attempts main row anchors the VOLUME (its fair carried into the attempts model, exactly as the
# attempts ladder does), and his regressed completion rate (`nfl.pass_completions`) turns attempts into completions.
# Rows are "Passing Completions" at half-point lines, edge withheld. Needs `SYNDICATE_FOOTBALL_RUNG_ROWS` AND this switch.
PASS_COMPLETION_ENV = "SYNDICATE_NFL_PASS_COMPLETION_RUNGS"
PASS_COMPLETION_MARKET = "Passing Completions"


def pass_completion_rungs_enabled(env: Mapping[str, str] | None = None) -> bool:
    import os

    raw = str((env if env is not None else os.environ).get(PASS_COMPLETION_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def add_nfl_pass_completion_rung_rows(grid: list[Any], inputs_for, table: Mapping[str, Any] | None, *, now: Any = None,
                                      band: tuple[float, float] = P_BAND) -> dict[str, Any]:
    """"Passing Completions" rows for every pregame QB with a Passing Attempts main row and a completion rate.
    `inputs_for(stat, player_key)` is `NflPropProjectionIndex.inputs_for`; `table` is `pass_completions.load_table()`."""
    from datetime import datetime, timezone
    from syndicate.features.nfl import pass_completions as PC
    from syndicate.features.nfl.props import _nfl_prop_join_market_key, _nfl_prop_model_probability
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    added = 0
    refused: dict[str, int] = {}

    def refuse(reason: str) -> None:
        refused[reason] = refused.get(reason, 0) + 1

    if not table or not isinstance(table.get("players"), Mapping):
        return {"rows_added": {"passing_completions": 0}, "refused": {"no_completion_table": 1}}
    players = table["players"]
    taken = {(r.get("event_id"), str(r.get("player_name") or "")) for r in grid if isinstance(r, Mapping)
             and str(r.get("market") or "").strip().casefold() == PASS_COMPLETION_MARKET.casefold()}
    new_rows: list[dict[str, Any]] = []
    for (event_id, _label, segment, player), slot in _main_rows(grid, kind="prop", markets=["Passing Attempts"]).items():
        main = slot["main"]
        if segment != "full" or (event_id, player) in taken:
            continue
        if _started(main, now):
            refuse("started")
            continue
        entry = players.get(PC.name_key(player))
        if not entry or entry.get("cp") is None:
            refuse("no_completion_rate")
            continue
        parts = _nfl_prop_join_market_key("passing_attempts", player, None).split("::")
        base = inputs_for(parts[0], parts[1]) if len(parts) >= 2 else None
        try:
            sd = float(base["projected_sd"]) if base and base.get("projected_sd") is not None else None
            n = int(base.get("sample_games") or 0) if base else 0
        except (TypeError, ValueError):
            sd, n = None, 0
        if base is None or n < 2 or not sd:
            refuse("no_model_inputs")
            continue
        center = float(main["line"])
        fair = _no_vig_over_probability(main)
        target = 0.5 if fair is None else min(0.99, max(0.01, float(fair)))

        def p_att(mean: float, line: float) -> float:
            v = _nfl_prop_model_probability(stat="passing_attempts", mean=mean, stdev=sd, n=n, line=line)
            return 0.0 if v is None else float(v)

        att_mean = _bisect(lambda m: p_att(m, center), target, 0.01, max(10.0, center * 4.0 + 20.0))
        if att_mean is None:
            refuse("anchor_unsolvable")
            continue
        cp = float(entry["cp"])
        mean, csd = PC.completion_distribution(att_mean, sd, cp)
        anchor = {"center": center, "main_line": center, "market": "Passing Attempts", "segment": "full",
                  "main_fair": None if fair is None else round(float(fair), 4), "anchored_mean": round(mean, 3),
                  "anchored_attempts": round(att_mean, 3), "completion_rate": cp, "completions_sd": round(csd, 3),
                  "model_mean": None,
                  "basis": "nfl_completions_from_anchored_attempts" if fair is not None
                  else "nfl_completions_from_attempts_no_fair_centred"}
        x = 0.5
        while x <= mean + 4.0 * csd:
            p = PC.p_over(mean, csd, x)
            if band[0] <= p <= band[1]:
                new_rows.append(_rung_row(main, PASS_COMPLETION_MARKET, round(x, 1), p, anchor, "over"))
                added += 1
            x += 1.0
    grid.extend(new_rows)
    return {"rows_added": {"passing_completions": added}, "refused": refused}
