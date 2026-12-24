"""NFL pregame total anchor to the market -- DEFAULT OFF.

WHY. The 2026 graded read (`.syndicate/findings_2026-12-24_nfl_total_vs_close.md`, pre-registered in
`.syndicate/prereg_2026-12-22_nfl_total_vs_close.md`, 224 games wk1-15): the sim's pregame total is WORSE than the
close (MAE 11.63 vs 10.39, A-B +1.25 [+0.64, +1.82]) and carries no information beyond it (w* -0.20 [-0.54, +0.16];
the pass rule was w* upper bound < 0.5 and A-B lower bound > 0). Every half, quarter and player prop is drawn from the
same simulated game, so a price-layer fix cannot reach them; this moves the engine's level instead.

WHAT. The NCAAF mechanism, unchanged (`ncaaf/total_anchor.py`): one common offense shift for both teams, solved
on a 60-seed pilot so the sim's mean total moves `alpha` of the way to the market total. The margin input (the
offense difference) is untouched. An ESTIMATOR change, not a mechanism (`model_engine_standard.md` 4.4).

SWITCH. `SYNDICATE_NFL_TOTAL_MARKET_ANCHOR` = alpha in [0, 1]. Absent, empty, unparseable or 0 is OFF and the projection
is byte-identical to today's. The value tested is the study's: w* < 0 means alpha 1.0 (the market total outright).
Loading it changes pregame prices, so it is a BETTING CHANGE: window + Amyn's LOAD YES.

MARKET TOTAL. `schedule_{season}.csv` `total_line` for the game_id (the file the generator already reads for its game
list). It is whatever line is posted when the generator runs, earlier than the close the study graded against; the
forward grade of served anchored totals against the close is part of the load condition.
"""
from __future__ import annotations

import csv
import os
from pathlib import Path

from syndicate.features.ncaaf import total_anchor as _core

ENV = "SYNDICATE_NFL_TOTAL_MARKET_ANCHOR"
PILOT_SEEDS = _core.PILOT_SEEDS
solve_offense_shift = _core.solve_offense_shift
apply_offense_shift = _core.apply_offense_shift


def anchor_alpha(env: dict | None = None) -> float:
    """alpha in [0, 1]; 0.0 (off) for absent, empty, NaN or unparseable."""
    raw = str((env if env is not None else os.environ).get(ENV) or "").strip()
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        return 0.0
    if value != value:
        return 0.0
    return min(1.0, max(0.0, value))


def market_totals_by_game(schedule_csv: Path) -> dict[str, float]:
    """game_id -> posted total from `schedule_{season}.csv`; games without a usable total are absent."""
    out: dict[str, float] = {}
    if not schedule_csv.exists():
        return out
    with schedule_csv.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            gid = (row.get("game_id") or "").strip()
            try:
                total = float(row.get("total_line") or "")
            except ValueError:
                continue
            if gid and total > 0.0:
                out[gid] = total
    return out
