"""NBA player-prop LADDER rows: one over/under row at every venue rung for each player the sim prices
(lane nba-live-projection, 2026-12-06). ABSENT = OFF.

WHY. Amyn's top coverage priority is props. The board carries the line the books quote, usually one per player and
stat, while Kalshi and Polymarket list LADDERS on a fixed grid (12-06 fleet venue files, NBA):
  points and PRA every 5 (4.5, 9.5, ... 49.5); rebounds and assists every 2 (1.5, 3.5, ...); threes, steals and
  blocks every 1 (0.5, 1.5, ...).
The venue joins key a rung on (event, market, player, line, side) against a BOARD row, so every rung off the books'
line is dropped as `no_matching_board_row` (execution's census 12-06: points 924, PRA 562, rebounds 218).

SOURCE. The SmartSim already holds each player's exact per-stat distribution (`cards_sim_detail_<d>.json`,
players[side][i].prop_ladders[stat].ladder, ~500 draws, combos pra/pr/pa/ra summed per draw), and the prop join reads
it (`nba_projections.load_nba_prop_projections`). This module reads the same index.

THE RULE (the football rung contract, `football_model_rungs`, which execution replayed 12-06):
- THE MARKET SETS THE LEVEL, THE SIM SETS THE SHAPE. For each (event, player, stat) the main row is the one the most
  books quote. The player's sim histogram is SHIFTED (`football_model_rungs.anchored_game_ladder`, integer outcomes
  smoothed over +-0.5) until P(over the main line) equals the book's no-vig fair there (0.5 when one-sided); every
  rung is read off the shifted histogram. The NBA prop model was measured to carry no information beyond the de-vigged
  book (`nba_prop_calibration`, user decision 2026-10-05), so the level must be the market's.
- NO EDGE. The edge is withheld by name on every rung row (`football_model_rungs.RUNG_EDGE_REASON`): the rows are for
  matching, display and price shopping. Nothing here may be coloured green before a graded replay.
- A rung the books already quote is never duplicated; rungs outside 2%..98% are skipped; a started game gets none.
- A player with no book row gets no rungs: there is no level to anchor to. This module cannot see such players, so
  the venue census owns that count.

SWITCH: `SYNDICATE_NBA_PROP_RUNG_ROWS` (absent / anything but on|1|true|yes = OFF). Appended AFTER every NBA join, so
no join sees a rung row. Rows are not betting inputs while the edge is withheld; loading it still goes through a window.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Mapping

from syndicate.features.shared import football_model_rungs as fmr
from syndicate.features.shared.probability_refusal import refuse_published_certainty

ENV = "SYNDICATE_NBA_PROP_RUNG_ROWS"
BASIS = "nba_sim_player_ladder"

# market label -> (sim stat key, step, first rung). The venue grids, measured on the 12-06 Kalshi and Polymarket files.
# BLOCKS are left out: execution's replay 12-06 (Kalshi 444 -> 1,134 matches, Polymarket 456 -> 1,553, median gap 0.027,
# p90 0.07, 0 flips) found blocks the one miss (median 0.07, p90 0.12, 21 rows): a 0/1/2 histogram shifted to one main
# line is too coarse. PR / PA / RA are left out: neither venue lists them, and on the 12-06 slate they were ~2,400 of 6,272 dry-run rows.
RUNG_GRID: dict[str, tuple[str, float, float]] = {
    "player_points": ("pts", 5.0, 4.5),
    "player_points_rebounds_assists": ("pra", 5.0, 4.5),
    "player_rebounds": ("reb", 2.0, 1.5),
    "player_assists": ("ast", 2.0, 1.5),
    "player_threes": ("threes", 1.0, 0.5),
    "player_steals": ("stl", 1.0, 0.5),
}


# EXTENSION (2026-12-08, execution's census: ~53 Kalshi NBA prop rungs still `no_matching_board_row` with the rows on).
# The misses were (a) a player the sim prices but no book quotes for that stat (Zuby Ejiofor's every rung, Mitchell
# Robinson's assists), (b) tail rungs outside 2%..98% (4+ threes, 6+ assists for a centre), (c) blocks. Each has its own
# switch, absent = off, so the anchored rows above are byte-identical with both off.
#   SYNDICATE_NBA_PROP_RUNG_EXTEND: (a) unanchored rows read off the sim's OWN ladder for every sim player-stat in a
#     game the board carries with no book row (basis UNANCHORED_BASIS: there is no market level, so the sim's level is
#     the only one; the edge is withheld as for every rung), and (b) the band widened to EXTEND_BAND for all rung rows.
#   SYNDICATE_NBA_PROP_RUNG_BLOCKS: blocks join the grid (anchored when a book quotes the player's blocks, else
#     unanchored under EXTEND). The 12-06 replay found anchored blocks the one weak family (median gap 0.07), so this is
#     separate and wants its own replay.
EXTEND_ENV = "SYNDICATE_NBA_PROP_RUNG_EXTEND"
BLOCKS_ENV = "SYNDICATE_NBA_PROP_RUNG_BLOCKS"
EXTEND_BAND = (0.005, 0.995)
BLOCKS_GRID: dict[str, tuple[str, float, float]] = {"player_blocks": ("blk", 1.0, 0.5)}
UNANCHORED_BASIS = "nba_sim_player_ladder_unanchored"
# LEVEL SHIFT (2026-12-08, execution's band split, one slate): unanchored rows sat BELOW both venues beyond what anchored
# rows in the same probability band show (under 10%: +0.074/+0.115 vs +0.021/+0.017; 10-30%: +0.049/+0.047 vs ~0), so
# the sim's level for these players reads low, not just the venues' long-shot pricing. With
# SYNDICATE_NBA_PROP_RUNG_LEVEL_SHIFT on (and EXTEND on), an unanchored player-stat borrows the level the books set on
# that SAME player's anchored stats: ratio = mean over his anchored stats of (sim mean + anchor shift) / sim mean, and
# the unanchored ladder is shifted by (ratio - 1) x its own sim mean. A player with no anchored stat takes his game's
# median ratio. Ratios are clipped to LEVEL_RATIO_CLIP; stats with a sim mean under LEVEL_MIN_MEAN do not vote. Rows stay
# marked (basis LEVEL_SHIFTED_BASIS) until outcomes grade them.
LEVEL_ENV = "SYNDICATE_NBA_PROP_RUNG_LEVEL_SHIFT"
LEVEL_SHIFTED_BASIS = "nba_sim_player_ladder_unanchored_level_shifted"
LEVEL_RATIO_CLIP = (0.5, 2.0)
LEVEL_MIN_MEAN = 1.0
UNANCHORED_EDGE_REASON = (
    "rung priced from the sim's own player ladder: no sportsbook quotes this player's stat, so there is no market "
    "level to anchor to; no edge is published"
)


def _on(name: str, env: Mapping[str, str] | None) -> bool:
    raw = str((env if env is not None else os.environ).get(name) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def enabled(env: Mapping[str, str] | None = None) -> bool:
    return _on(ENV, env)


def extend_enabled(env: Mapping[str, str] | None = None) -> bool:
    return _on(EXTEND_ENV, env)


def blocks_enabled(env: Mapping[str, str] | None = None) -> bool:
    return _on(BLOCKS_ENV, env)


def level_shift_enabled(env: Mapping[str, str] | None = None) -> bool:
    return _on(LEVEL_ENV, env)


def hist_mean(hist: Mapping[int, int]) -> float | None:
    total = sum(hist.values())
    return None if total <= 0 else sum(v * c for v, c in hist.items()) / total


def grid_for(env: Mapping[str, str] | None = None) -> dict[str, tuple[str, float, float]]:
    return {**RUNG_GRID, **BLOCKS_GRID} if blocks_enabled(env) else dict(RUNG_GRID)


def ladder_hist(ladder: Any) -> dict[int, int]:
    """{total: exact count} from the sim's exact ladder rows."""
    out: dict[int, int] = {}
    for row in ladder or []:
        if not isinstance(row, Mapping):
            continue
        try:
            total, count = int(row.get("total")), int(row.get("exactCount") or 0)
        except (TypeError, ValueError):
            continue
        if count > 0:
            out[total] = out.get(total, 0) + count
    return out


def rungs_for(market: str, hist: Mapping[int, int], shift: float,
              grid: Mapping[str, tuple[str, float, float]] = RUNG_GRID) -> list[float]:
    _stat, step, first = grid[market]
    top = max(hist) + shift + 1.0
    out, x = [], first
    while x <= top:
        out.append(round(x, 1))
        x += step
    return out


def add_nba_prop_rung_rows(grid: list[Any], index: Any, *, now: Any = None,
                           band: tuple[float, float] | None = None,
                           env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Append anchored rung rows to `grid` for every NBA (event, player, stat) main prop row the sim can price.
    `index` is `nba_projections.load_nba_prop_projections(...)`. Returns coverage counts."""
    from syndicate.features.shared.nba_projections import _match_player
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    added: dict[str, int] = {}
    refused: dict[str, int] = {}

    def bump(d: dict[str, int], key: str, n: int = 1) -> None:
        d[key] = d.get(key, 0) + n

    extend = extend_enabled(env)
    markets = grid_for(env)
    if band is None:
        band = EXTEND_BAND if extend else fmr.P_BAND
    new_rows: list[dict[str, Any]] = []
    ratios: dict[tuple[Any, str], list[float]] = {}   # (event_id, player key) -> anchored level / sim level, per stat
    for (_event, label, segment, _player), slot in fmr._main_rows(grid, kind="prop", markets=markets).items():
        market = label.strip().lower()
        main = slot["main"]
        if main is None or segment != "full":
            continue
        if fmr._started(main, now):
            bump(refused, "started")
            continue
        entry, why = _match_player(index, main)
        if entry is None:
            bump(refused, "no_sim_player")
            continue
        stat = markets[market][0]
        hist = ladder_hist(entry.ladders.get(stat))
        if not hist:
            bump(refused, f"no_sim_ladder:{stat}")
            continue
        center = float(main["line"])
        fair = _no_vig_over_probability(main)
        solved = fmr.anchored_game_ladder(hist, center, fair)
        if solved is None:
            bump(refused, "anchor_unsolvable")
            continue
        shift, p_above = solved
        sim_mean = hist_mean(hist)
        if fair is not None and sim_mean is not None and sim_mean >= LEVEL_MIN_MEAN:
            ratios.setdefault((main.get("event_id"), str(entry.player_id or entry.player_name)), []).append(
                (sim_mean + shift) / sim_mean)
        anchor = {"center": center, "main_line": center, "market": label, "segment": "full",
                  "main_fair": None if fair is None else round(float(fair), 4), "shift": round(shift, 3),
                  "model_mean": entry.means.get(stat), "sim_draws": entry.sim_draws,
                  "basis": BASIS if fair is not None else f"{BASIS}_no_fair_centred"}
        for rung in rungs_for(market, hist, shift, markets):
            if rung in slot["lines"]:
                continue
            p = p_above(rung)
            if not (band[0] <= p <= band[1]):
                continue
            new_rows.append(fmr._rung_row(main, label, rung, p, anchor, "over"))
            bump(added, stat)
    out: dict[str, Any] = {"rows_added": added, "rows_total": len(new_rows), "refused": refused}
    if extend:
        out["unanchored"] = _add_unanchored_rows(grid, index, new_rows, markets, now, band,
                                                 ratios if level_shift_enabled(env) else None)
        out["rows_total"] = len(new_rows)
    grid.extend(new_rows)
    return out


def _add_unanchored_rows(grid: list[Any], index: Any, new_rows: list[dict[str, Any]],
                         markets: Mapping[str, tuple[str, float, float]], now: Any,
                         band: tuple[float, float],
                         ratios: Mapping[tuple[Any, str], list[float]] | None = None) -> dict[str, Any]:
    """Rows for every sim player-stat with NO book row, in a pregame game the board carries. The game is found through
    its own book prop rows (each matched to a sim entry gives the sim's (date, home, away)); a game with no book prop
    row gets nothing. Appends to `new_rows`; returns counts."""
    from syndicate.features.shared.nba_projections import _match_player

    added: dict[str, int] = {}
    games: dict[Any, dict[str, Any]] = {}        # event_id -> {"tris", "template"}
    covered: set[tuple[Any, str, str]] = set()   # (event_id, market, player key) with a book row
    spelling: dict[tuple[Any, str], str] = {}    # (event_id, player key) -> the book's spelling of the name
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != "prop" or row.get("synthetic"):
            continue
        if str(row.get("segment") or "full").strip().lower() not in ("", "full") or fmr._started(row, now):
            continue
        entry, _why = _match_player(index, row)
        if entry is None:
            continue
        event = row.get("event_id")
        key = str(entry.player_id or entry.player_name)
        games.setdefault(event, {"tris": (entry.slate_date, entry.home_tri, entry.away_tri), "template": row})
        covered.add((event, str(row.get("market") or "").strip().lower(), key))
        spelling.setdefault((event, key), str(row.get("player_name") or entry.player_name))
    def clip(x: float) -> float:
        return min(LEVEL_RATIO_CLIP[1], max(LEVEL_RATIO_CLIP[0], x))

    level_source: dict[str, int] = {}
    for event, game in games.items():
        seen: set[str] = set()
        player_ratio: dict[str, float] = {}
        if ratios is not None:
            for (ev, pk), vals in ratios.items():
                if ev == event and vals:
                    player_ratio[pk] = clip(sum(vals) / len(vals))
        game_vals = sorted(player_ratio.values())
        game_ratio = None if not game_vals else (
            game_vals[len(game_vals) // 2] if len(game_vals) % 2 else
            (game_vals[len(game_vals) // 2 - 1] + game_vals[len(game_vals) // 2]) / 2.0)
        entries = [e for lst in (index.by_player or {}).values() for e in lst
                   if (e.slate_date, e.home_tri, e.away_tri) == game["tris"]]
        template = {k: game["template"].get(k) for k in fmr._IDENTITY if k in game["template"]}
        for entry in entries:
            key = str(entry.player_id or entry.player_name)
            if key in seen:
                continue
            seen.add(key)
            for market, (stat, _step, _first) in markets.items():
                if (event, market, key) in covered:
                    continue
                hist = ladder_hist(entry.ladders.get(stat))
                if not hist:
                    continue
                items = [(float(v), float(c)) for v, c in hist.items()]
                total = sum(c for _, c in items)
                basis, shift, ratio, source = UNANCHORED_BASIS, 0.0, None, None
                if ratios is not None:
                    ratio, source = (player_ratio[key], "player") if key in player_ratio else (game_ratio, "game")
                    if ratio is None:
                        source = "none"
                    else:
                        shift = (ratio - 1.0) * (hist_mean(hist) or 0.0)
                        basis = LEVEL_SHIFTED_BASIS
                    level_source[source] = level_source.get(source, 0) + 1
                anchor = {"center": None, "main_line": None, "market": market, "segment": "full", "main_fair": None,
                          "shift": round(shift, 3), "model_mean": entry.means.get(stat), "sim_draws": entry.sim_draws,
                          "basis": basis}
                if ratios is not None:
                    anchor.update(level_ratio=None if ratio is None else round(ratio, 4), level_source=source)
                for rung in rungs_for(market, hist, shift, markets):
                    p = fmr._smoothed_p_above(items, total, rung, shift)
                    if not (band[0] <= p <= band[1]):
                        continue
                    row = dict(template)
                    row.update(kind="prop", segment="full", market=market, line=rung,
                               player_name=spelling.get((event, key), entry.player_name), sides=["over", "under"],
                               consensus={}, books=[], books_quoting=0, cells={}, best={},
                               synthetic=fmr.BOARD_SOURCE, rung_anchor=dict(anchor))
                    row["projection"] = refuse_published_certainty({
                        "source": fmr.BOARD_SOURCE, "basis": basis, "side": "over",
                        "model_prob_over": round(p, 4), "market_fair_prob_over": None, "edge_vs_market_pct": None,
                        "edge_unavailable_reason": UNANCHORED_EDGE_REASON, "rung_anchor": dict(anchor)})
                    new_rows.append(row)
                    added[stat] = added.get(stat, 0) + 1
    out: dict[str, Any] = {"games": len(games), "rows_added": added}
    if ratios is not None:
        out["level_source"] = level_source
    return out
