"""NCAAF pregame total anchor to the market close -- DEFAULT OFF.

WHY. The 12-04 totals diagnosis (`.syndicate/findings_2026-12-04_ncaaf_totals_accuracy.md`,
~490 games 10-01..12-03) found the sim's game total disagrees with the market by a
lot (mean |d| 0.13 pregame) and carries no information (w* -0.05), and that it
compresses toward the league (lines >= 64: model P(over) 0.33 vs actual 0.61).
A calibration layer (#847) can only bring the PRICE back to the market; every
quarter, half and player prop is drawn from the SAME simulated game, so they all
inherit the wrong scoring environment. This moves the ENGINE's level instead.

WHAT. After `shrink_rating_level`, add one common shift `s` to BOTH teams'
offense ratings so the sim's mean game total moves a fraction `alpha` of the way
from where the engine puts it toward the market total. A common shift leaves the
offense DIFFERENCE between the teams (the margin input) exactly intact.

HOW `s` IS FOUND. The engine is non-linear in the level (measured 12-08, 60
seeds, neutral ratings: s -0.5/-0.25/0/+0.25/+0.5 -> total 30.1/40.3/49.8/63.2/75.0,
about 45 points per unit near 0, steeper above), so the shift is SOLVED, not
computed: a pilot at s=0 and a secant step, both on the same seeds (common random
numbers, so seed noise cancels in the slope). Clamped to +/- MAX_SHIFT.

AN ESTIMATOR CHANGE, not a mechanism (`model_engine_standard.md` 4.4): it changes
the rating level fed in, not what the engine does.

SWITCH. `SYNDICATE_NCAAF_TOTAL_CLOSE_ANCHOR` = alpha in [0, 1]. Absent, empty,
unparseable or 0 means OFF (byte-identical to no anchor). Loading it changes the
pregame prices, so it is a BETTING CHANGE: betting-change window + LOAD YES.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

ENV = "SYNDICATE_NCAAF_TOTAL_CLOSE_ANCHOR"
PILOT_SEEDS = 60
#: Points of game total per unit of common offense shift, measured 12-08 near s=0.
INITIAL_SLOPE = 45.0
#: +/- 0.6 is about +/- 27 points of total; a larger gap is a bad join, not a level.
MAX_SHIFT = 0.6
#: Below this many points of target move the pilot noise dominates; do nothing.
MIN_MOVE = 0.5


def anchor_alpha() -> float:
    """alpha in [0, 1]; 0.0 (off) for absent, empty or unparseable."""
    raw = str(os.environ.get(ENV) or "").strip()
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        return 0.0
    if value != value:  # NaN
        return 0.0
    return min(1.0, max(0.0, value))


@dataclass(frozen=True)
class AnchorResult:
    shift: float
    pilot_total: float | None
    target_total: float | None
    market_total: float | None
    reason: str

    def stamp(self) -> str:
        return f"close_anchor[{self.reason};shift={self.shift:+.3f}]"


def solve_offense_shift(
    mean_total_at: Callable[[float], float],
    market_total: float | None,
    alpha: float,
) -> AnchorResult:
    """The common offense shift that moves the sim's mean total alpha of the way to
    `market_total`. `mean_total_at(s)` runs the pilot seeds at shift `s` (the caller
    uses the SAME seeds every call)."""
    if alpha <= 0.0:
        return AnchorResult(0.0, None, None, market_total, "off")
    try:
        market = float(market_total) if market_total is not None else None
    except (TypeError, ValueError):
        market = None
    if market is None or not (market > 0.0):
        return AnchorResult(0.0, None, None, None, "no_market_total")
    m0 = float(mean_total_at(0.0))
    target = m0 + alpha * (market - m0)
    if abs(target - m0) < MIN_MOVE:
        return AnchorResult(0.0, m0, target, market, "within_noise")
    s1 = _clamp((target - m0) / INITIAL_SLOPE)
    m1 = float(mean_total_at(s1))
    slope = (m1 - m0) / s1 if s1 else 0.0
    if slope <= 5.0:
        # The engine did not respond in the expected direction (noise or a
        # saturated level): keep the first-guess step, never a wild secant.
        return AnchorResult(s1, m0, target, market, "first_step")
    shift = _clamp(s1 + (target - m1) / slope)
    reason = "clamped" if abs(shift) >= MAX_SHIFT else "solved"
    return AnchorResult(shift, m0, target, market, reason)


def apply_offense_shift(home_off: float, away_off: float, shift: float) -> tuple[float, float]:
    if shift == 0.0:
        return home_off, away_off
    return home_off + shift, away_off + shift


def _clamp(value: float) -> float:
    return max(-MAX_SHIFT, min(MAX_SHIFT, value))


# ---------------------------------------------------------------------------
# MARGIN anchor (same lane, widened 2026-12-08) -- DEFAULT OFF.
#
# WHY. On the 644 L25 games (2025 FBS-vs-FBS weeks 3-15, as-of ratings) the sim's
# mean margin carries no information beyond the close (w* 0.055 [-0.16, +0.28]):
# sim margin MAE 12.82 vs the close's 11.92, sim - close mean -1.25. Every half and
# quarter spread is drawn from the same simulated game, so they inherit the miss.
# Bowls make it worse: opt-outs and coaching changes are in the close and in no
# rating.
#
# WHAT. An ANTISYMMETRIC offense shift, home +d and away -d, so the sim's mean
# margin moves alpha of the way to the market margin. It runs AFTER the total
# anchor (so the margin pilot sees the level the engine will play); the engine is
# convex in the level, so +d/-d moves the total by a second-order amount only.
#
# SWITCH. `SYNDICATE_NCAAF_MARGIN_CLOSE_ANCHOR` = alpha in [0, 1]; absent, empty,
# unparseable or 0 = OFF, byte-identical. Loading it moves pregame spread, ML and
# segment prices: a BETTING CHANGE (window + LOAD YES).
# ---------------------------------------------------------------------------

MARGIN_ENV = "SYNDICATE_NCAAF_MARGIN_CLOSE_ANCHOR"
#: Points of mean margin per unit of d (home +d, away -d). Measured 12-08 from the
#: first nine L25 backtest solves: about 35 (25-45 on moves of 3+ points).
MARGIN_INITIAL_SLOPE = 35.0
#: The secant slope is BOUNDED to this range. On a small move the pilot noise (60
#: seeds, ~1 point on the mean) swamps m1 - m0 even with common seeds: measured
#: 12-08, a 1.4-point move read a slope of 102 and a 3.1-point move 17.
MARGIN_SLOPE_BOUNDS = (20.0, 70.0)
#: +/- 0.6 is about +/- 27 points of margin; a larger gap is a bad join.
MARGIN_MAX_SHIFT = 0.6


def margin_anchor_alpha() -> float:
    """alpha in [0, 1] for the margin anchor; 0.0 (off) for absent, empty or unparseable."""
    return _alpha_from(MARGIN_ENV)


def _alpha_from(env: str) -> float:
    raw = str(os.environ.get(env) or "").strip()
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        return 0.0
    if value != value:  # NaN
        return 0.0
    return min(1.0, max(0.0, value))


@dataclass(frozen=True)
class MarginAnchorResult:
    shift: float
    pilot_margin: float | None
    target_margin: float | None
    market_margin: float | None
    reason: str

    def stamp(self) -> str:
        return f"margin_anchor[{self.reason};shift={self.shift:+.3f}]"


def solve_margin_shift(
    mean_margin_at: Callable[[float], float],
    market_margin: float | None,
    alpha: float,
) -> MarginAnchorResult:
    """The antisymmetric shift d (home offense +d, away offense -d) that moves the
    sim's mean HOME margin alpha of the way to `market_margin` (home frame: the
    negated home spread). `mean_margin_at(d)` runs the pilot on the SAME seeds."""
    if alpha <= 0.0:
        return MarginAnchorResult(0.0, None, None, market_margin, "off")
    try:
        market = float(market_margin) if market_margin is not None else None
    except (TypeError, ValueError):
        market = None
    if market is None or market != market:
        return MarginAnchorResult(0.0, None, None, None, "no_market_margin")
    m0 = float(mean_margin_at(0.0))
    target = m0 + alpha * (market - m0)
    if abs(target - m0) < MIN_MOVE:
        return MarginAnchorResult(0.0, m0, target, market, "within_noise")
    d1 = _clamp_margin((target - m0) / MARGIN_INITIAL_SLOPE)
    m1 = float(mean_margin_at(d1))
    slope = (m1 - m0) / d1 if d1 else 0.0
    if slope <= 5.0:
        return MarginAnchorResult(d1, m0, target, market, "first_step")
    lo, hi = MARGIN_SLOPE_BOUNDS
    bounded = min(hi, max(lo, slope))
    shift = _clamp_margin(d1 + (target - m1) / bounded)
    reason = "clamped" if abs(shift) >= MARGIN_MAX_SHIFT else ("solved" if bounded == slope else "solved_bounded_slope")
    return MarginAnchorResult(shift, m0, target, market, reason)


def apply_margin_shift(home_off: float, away_off: float, shift: float) -> tuple[float, float]:
    if shift == 0.0:
        return home_off, away_off
    return home_off + shift, away_off - shift


def _clamp_margin(value: float) -> float:
    return max(-MARGIN_MAX_SHIFT, min(MARGIN_MAX_SHIFT, value))
