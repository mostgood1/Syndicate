"""NHL model-only rungs: an alt puck line / alt total row at every half-point line hockeysim can price.

Lane `nhl-period-lines` (NHL owner), 2026-12-06, coordinator relay: "Amyn wants every Polymarket and Kalshi NHL line
covered". SWITCH `SYNDICATE_NHL_RUNG_ROWS` (ABSENT = OFF; off adds no row and changes nothing).

WHY. The venue joins key a venue rung on (event, market, line, side, segment) against the BOARD, and the NHL board
carries only the lines books quote: the main puck line (+/-1.5) and the main total. Measured on the fleet 12-06
(`C:\\tmp\\nhl_venue\\cov.py`): Kalshi listed 82 KXNHLSPREAD rungs and matched 5; Polymarket listed 36 full-game
puck-line rungs (`asc-...-pos/neg-Npt5`) and 48 total rungs (`tsc-...-Npt5`) and matched 5 and 3. hockeysim already
writes each game's whole settled total-goals and home-margin distribution (`settled_total_pmf`,
`settled_margin_pmf`, todo #751), so it can price any line.

SHAPE: execution's football rung contract (`football_model_rungs`, replayed by execution 12-06): `spreads_alt` /
`totals_alt` game rows carrying the main row's identity, no book price, and a projection whose edge is WITHHELD by name.
LEVEL FROM THE MARKET, SHAPE FROM THE SIM: for each game the main row (most books quoting) anchors the ladder, by
shifting the sim's distribution until its probability at the main line equals the market's no-vig fair there
(`football_model_rungs.anchored_game_ladder`, the same solve). So these rows are for matching, display and price
shopping, never an independent model view; the any-line pricing switch (#751) is the separate, graded path to an edge.

TEAM TOTALS AND REGULATION (2026-12-07, `add_nhl_team_rows`, its own switch `SYNDICATE_NHL_TEAM_ROWS`, absent = off):
one club's goals (`team_totals`, `team` = the club) and the regulation three-way (`h2h_3_way`, segment full, settled
on periods 1-3 by `bet_status_nhl`). They read hockeysim's per-club settled goals PMF and regulation split
(`team_goal_pmfs`, written only under `SYNDICATE_NHL_TEAM_GOAL_PMFS`); without that column no row is added. Books quote
neither market on the NHL grid, so there is no main line to anchor to: the level is the calibrated sim's, which is
itself fitted to the game's market total and moneyline. Edge withheld by name, as for the rungs. Venue demand on 12-06:
Polymarket 72 team-total and 18 regulation markets, Kalshi 100 KXNHLTEAMTOTAL. The same switch adds a P1-P3 `h2h_3_way` row per
game from `period_pmfs` (12-08), unless a book's three-way is already on the grid for that segment.
"""
from __future__ import annotations

import os
from typing import Any, Mapping

RUNG_ROWS_ENV = "SYNDICATE_NHL_RUNG_ROWS"
BOARD_SOURCE = "nhl_rung_ladder"
RUNG_EDGE_REASON = (
    "rung priced by hockeysim's settled distribution anchored to the main line (the market's main-line fair carried "
    "along the sim's shape): no independent model view, so no edge is published"
)
_GAME_RUNG_MARKETS = {"spreads": "spreads_alt", "totals": "totals_alt"}
# Goals either side of the main line. The probability band trims the far rungs anyway.
SPAN = 6.0
P_BAND = (0.02, 0.98)
_SCALE = 1_000_000  # the football helpers read integer counts; a PMF becomes counts per million


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(RUNG_ROWS_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


# PERIOD RUNGS (12-08, execution's census: Kalshi 75 unmatched NHL period alt rungs, Polymarket ~104 P1-P3 totals and
# spreads). The same anchored ladder on each period's main book row, shaped by that period's own PMF (`period_pmfs`,
# SYNDICATE_NHL_PERIOD_PMFS). Its own switch, ABSENT = OFF; the full-game rungs are unchanged by it.
PERIOD_RUNG_ROWS_ENV = "SYNDICATE_NHL_PERIOD_RUNG_ROWS"
PERIOD_SEGMENTS = ("p1", "p2", "p3")
PERIOD_SPAN = 3.0


def period_rungs_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(PERIOD_RUNG_ROWS_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def _rung_segments(env: Mapping[str, str] | None = None) -> set[str]:
    segs = {"full"} if enabled(env) else set()
    if period_rungs_enabled(env):
        segs.update(PERIOD_SEGMENTS)
    return segs


def _counts(pmf: Mapping[int, float] | None) -> dict[int, int]:
    if not pmf:
        return {}
    return {int(k): int(round(float(v) * _SCALE)) for k, v in pmf.items() if float(v) > 0}


def add_nhl_rung_rows(grid: list[Any], index: Any, *, now: Any = None,
                      band: tuple[float, float] = P_BAND, segments: Any = None) -> dict[str, Any]:
    """Append anchored full-game `spreads_alt` / `totals_alt` rows for every pregame NHL game with a main line.

    `index` is `game_projections.NhlGameProjectionIndex`; its `lookup` restates the margin in the board's home frame.
    Spread rows follow the grid convention: `line` is the threshold on the board's HOME margin (the away point) and
    `model_prob_over` is the HOME side's probability.
    """
    from datetime import datetime, timezone

    from syndicate.features.shared.football_model_rungs import _main_rows, _started, anchored_game_ladder
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    segments = {"full"} if segments is None else set(segments)
    added: dict[str, int] = {}
    refused: dict[str, int] = {}

    def refuse(reason: str) -> None:
        refused[reason] = refused.get(reason, 0) + 1

    new_rows: list[dict[str, Any]] = []
    for (_event, market, segment, _p), slot in _main_rows(grid, kind="game", markets=_GAME_RUNG_MARKETS).items():
        main = slot["main"]
        market = market.lower()
        if segment not in segments:
            continue
        if _started(main, now):
            refuse("started")
            continue
        entry = index.lookup(main.get("home_team"), main.get("away_team"))
        if entry is None:
            refuse("no_sim_game")
            continue
        if str(entry.anchor_state or "") != "anchored":
            refuse("sim_not_anchored")
            continue
        if segment == "full":
            hist = _counts(entry.margin_pmf if market == "spreads" else entry.total_pmf)
        else:
            parts = (getattr(entry, "period_pmfs", None) or {}).get(segment) or {}
            hist = _counts(parts.get("margin" if market == "spreads" else "total"))
        span = SPAN if segment == "full" else PERIOD_SPAN
        if not hist:
            refuse("no_sim_distribution")
            continue
        center = float(main["line"])
        fair = _no_vig_over_probability(main)
        ladder = anchored_game_ladder(hist, center, fair)
        if ladder is None:
            refuse("anchor_unsolvable")
            continue
        shift, p_above = ladder
        anchor = {"center": center, "main_line": center, "market": market, "segment": segment,
                  "main_fair": None if fair is None else round(float(fair), 4), "shift": round(shift, 3),
                  "basis": "hockeysim_settled_pmf" if fair is not None else "hockeysim_settled_pmf_no_fair_centred"}
        side_label = str(main.get("home_team") or "") if market == "spreads" else "over"
        for whole in range(int((center - span) // 1), int(center + span) + 2):
            rung = whole + 0.5
            if abs(rung - center) > span or round(rung, 1) in slot["lines"]:
                continue
            p = p_above(rung)
            if not (band[0] <= p <= band[1]):
                continue
            row = {k: main.get(k) for k in ("sport", "kind", "event_id", "segment", "home_team", "away_team",
                                            "commence_time", "league") if k in main}
            row.update(
                market=_GAME_RUNG_MARKETS[market], line=rung, sides=list(main.get("sides") or []), consensus={},
                books=[], books_quoting=0, cells={}, best={}, synthetic=BOARD_SOURCE, rung_anchor=dict(anchor),
                projection={
                    "source": BOARD_SOURCE, "basis": f"{anchor['basis']}/anchored_to_main_line", "side": side_label,
                    "model_prob_over": round(p, 4), "market_fair_prob_over": None, "edge_vs_market_pct": None,
                    "edge_unavailable_reason": RUNG_EDGE_REASON, "rung_anchor": dict(anchor),
                },
            )
            new_rows.append(row)
            name = _GAME_RUNG_MARKETS[market] + ("" if segment == "full" else "_" + segment)
            added[name] = added.get(name, 0) + 1
    grid.extend(new_rows)
    return {"rows_added": added, "refused": refused}


TEAM_ROWS_ENV = "SYNDICATE_NHL_TEAM_ROWS"
TEAM_BOARD_SOURCE = "nhl_team_goal_pmf"
TEAM_EDGE_REASON = (
    "priced by hockeysim's per-club settled goals distribution (the calibrated sim, fitted to the game's market total "
    "and moneyline); no book quotes this market, so no edge is published until the rows are graded"
)
TEAM_LINES = tuple(k + 0.5 for k in range(0, 7))


def team_rows_enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((env if env is not None else os.environ).get(TEAM_ROWS_ENV) or "").strip().lower()
    return raw in {"on", "1", "true", "yes"}


def add_nhl_team_rows(grid: list[Any], index: Any, *, now: Any = None,
                      band: tuple[float, float] = P_BAND) -> dict[str, Any]:
    """Append `team_totals` rows (each club, 0.5..6.5) and one regulation `h2h_3_way` row per pregame NHL game.

    Lines the grid already carries for that club (or a 3-way row already on the event) are left to the book's row.
    The index entry is already in the board's frame (`lookup` swaps the clubs when hockeysim's home is the board's away).
    """
    from datetime import datetime, timezone

    from syndicate.features.shared.football_model_rungs import _started

    now = now or datetime.now(timezone.utc)
    added: dict[str, int] = {}
    refused: dict[str, int] = {}

    def refuse(reason: str) -> None:
        refused[reason] = refused.get(reason, 0) + 1

    events: dict[Any, dict[str, Any]] = {}
    have_tt: set[tuple[Any, str, float]] = set()
    have_3way: set[tuple[Any, str]] = set()
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != "game":
            continue
        event = row.get("event_id")
        market = str(row.get("market") or "").strip().lower()
        segment = str(row.get("segment") or "full").strip().lower() or "full"
        if market == "h2h_3_way":
            have_3way.add((event, segment))  # a BOOK's three-way (any segment) is kept; no model row beside it
        if segment != "full":
            continue
        if market in {"team_totals", "team_total"}:
            try:
                have_tt.add((event, str(row.get("team") or "").strip().lower(), round(float(row.get("line")), 1)))
            except (TypeError, ValueError):
                pass
        if event is not None and not row.get("synthetic") and event not in events:
            events[event] = row

    new_rows: list[dict[str, Any]] = []
    for event, main in events.items():
        if _started(main, now):
            refuse("started")
            continue
        entry = index.lookup(main.get("home_team"), main.get("away_team"))
        if entry is None:
            refuse("no_sim_game")
            continue
        if str(entry.anchor_state or "") != "anchored":
            refuse("sim_not_anchored")
            continue
        base = {k: main.get(k) for k in ("sport", "kind", "event_id", "home_team", "away_team", "commence_time",
                                         "league") if k in main}
        base["segment"] = "full"
        # PERIOD THREE-WAY (12-08, execution's census: Kalshi KXNHL1P/2P/3P 90 + Polymarket p1-p3 club/draw 90 a day).
        # From the period's own home-margin PMF (`period_pmfs`, SYNDICATE_NHL_PERIOD_PMFS); a level period is the draw.
        for seg, parts in sorted((getattr(entry, "period_pmfs", None) or {}).items()):
            if (event, seg) in have_3way:
                refuse("three_way_on_grid")
                continue
            margin = parts.get("margin") or {}
            three = {"home": sum(q for k, q in margin.items() if k > 0), "draw": float(margin.get(0, 0.0)),
                     "away": sum(q for k, q in margin.items() if k < 0)}
            row = dict(base)
            row.update(
                segment=seg, market="h2h_3_way", line=None, sides=["away", "home", "draw"], consensus={}, books=[],
                books_quoting=0, cells={}, best={}, synthetic=TEAM_BOARD_SOURCE,
                projection={
                    "source": TEAM_BOARD_SOURCE, "basis": "hockeysim_period_margin_pmf", "settles_on": seg,
                    "model_prob": {k: round(v, 4) for k, v in three.items()},
                    "model_prob_over": None, "market_fair_prob_over": None, "edge_vs_market_pct": None,
                    "edge_unavailable_reason": TEAM_EDGE_REASON,
                },
            )
            new_rows.append(row)
            added["h2h_3_way_period"] = added.get("h2h_3_way_period", 0) + 1
        tg = getattr(entry, "team_goal_pmfs", None)
        if not tg:
            refuse("no_team_goal_pmfs")
            continue
        for side in ("home", "away"):
            club = str(main.get(f"{side}_team") or "")
            pmf = tg[side]
            mean = sum(k * p for k, p in pmf.items())
            for line in TEAM_LINES:
                if (event, club.strip().lower(), line) in have_tt:
                    continue
                p = sum(q for k, q in pmf.items() if k > line)
                if not (band[0] <= p <= band[1]):
                    continue
                row = dict(base)
                row.update(
                    market="team_totals", team=club, player_name=None, line=line, sides=["over", "under"],
                    consensus={}, books=[], books_quoting=0, cells={}, best={}, synthetic=TEAM_BOARD_SOURCE,
                    projection={
                        "source": TEAM_BOARD_SOURCE, "basis": "hockeysim_team_goal_pmf", "side": "over",
                        "team": club, "projected": round(mean, 3), "model_prob_over": round(p, 4),
                        "market_fair_prob_over": None, "edge_vs_market_pct": None,
                        "edge_unavailable_reason": TEAM_EDGE_REASON,
                    },
                )
                new_rows.append(row)
                added["team_totals"] = added.get("team_totals", 0) + 1
        if (event, "full") in have_3way:
            refuse("three_way_on_grid")
            continue
        reg = tg["reg"]
        row = dict(base)
        row.update(
            market="h2h_3_way", line=None, sides=["away", "home", "draw"], consensus={}, books=[], books_quoting=0,
            cells={}, best={}, synthetic=TEAM_BOARD_SOURCE,
            projection={
                "source": TEAM_BOARD_SOURCE, "basis": "hockeysim_regulation_split", "settles_on": "regulation",
                "model_prob": {"home": round(reg["home"], 4), "draw": round(reg["tie"], 4),
                               "away": round(reg["away"], 4)},
                "model_prob_over": None, "market_fair_prob_over": None, "edge_vs_market_pct": None,
                "edge_unavailable_reason": TEAM_EDGE_REASON,
            },
        )
        new_rows.append(row)
        added["h2h_3_way"] = added.get("h2h_3_way", 0) + 1
    grid.extend(new_rows)
    return {"rows_added": added, "refused": refused}
