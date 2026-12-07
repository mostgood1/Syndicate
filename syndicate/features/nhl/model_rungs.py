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

Not built here (each needs a sim output hockeysim does not write yet): team totals (one club's goals; only the
two-club total and margin are written), regulation and period three-way results, and period rungs (period PMFs exist
only under `SYNDICATE_NHL_PERIOD_PMFS`, batch item Y).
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


def _counts(pmf: Mapping[int, float] | None) -> dict[int, int]:
    if not pmf:
        return {}
    return {int(k): int(round(float(v) * _SCALE)) for k, v in pmf.items() if float(v) > 0}


def add_nhl_rung_rows(grid: list[Any], index: Any, *, now: Any = None,
                      band: tuple[float, float] = P_BAND) -> dict[str, Any]:
    """Append anchored full-game `spreads_alt` / `totals_alt` rows for every pregame NHL game with a main line.

    `index` is `game_projections.NhlGameProjectionIndex`; its `lookup` restates the margin in the board's home frame.
    Spread rows follow the grid convention: `line` is the threshold on the board's HOME margin (the away point) and
    `model_prob_over` is the HOME side's probability.
    """
    from datetime import datetime, timezone

    from syndicate.features.shared.football_model_rungs import _main_rows, _started, anchored_game_ladder
    from syndicate.features.shared.prop_projections import _no_vig_over_probability

    now = now or datetime.now(timezone.utc)
    added: dict[str, int] = {}
    refused: dict[str, int] = {}

    def refuse(reason: str) -> None:
        refused[reason] = refused.get(reason, 0) + 1

    new_rows: list[dict[str, Any]] = []
    for (_event, market, segment, _p), slot in _main_rows(grid, kind="game", markets=_GAME_RUNG_MARKETS).items():
        main = slot["main"]
        market = market.lower()
        if segment != "full":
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
        hist = _counts(entry.margin_pmf if market == "spreads" else entry.total_pmf)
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
        for whole in range(int((center - SPAN) // 1), int(center + SPAN) + 2):
            rung = whole + 0.5
            if abs(rung - center) > SPAN or round(rung, 1) in slot["lines"]:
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
            name = _GAME_RUNG_MARKETS[market]
            added[name] = added.get(name, 0) + 1
    grid.extend(new_rows)
    return {"rows_added": added, "refused": refused}
