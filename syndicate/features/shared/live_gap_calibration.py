"""Live probability shrink per sport x market x GAP SIZE (lane layer2-rail-monitor, area live-rail, 2026-12-02).

THE FINDING (`.syndicate/findings_2026-12-02_live_rail_gap_k.md`). On 105,400 graded live first sightings
(11-17..12-01) the model's over-confidence GROWS with its gap from the line in basketball spreads and alt lines: the
largest disagreements are the least trustworthy, i.e. selection. #847's per-cell k (`cell_calibration`) keys on
`sport|market|segment|phase` and has no gap dimension, so one k per cell cannot shrink a 12 pp gap harder than a 4 pp
one. NCAAF goes the other way (big gaps are right, k ~ 1), so there is no global gap rule either.

THE TRANSFORM is #847's (`cell_calibration.calibrate`): logit p' = logit fair + k (logit p - logit fair), with k
looked up by (sport, market family, gap bucket), the gap being |p - fair| in points on this line BEFORE the shrink.
The table is FROZEN in code (`FROZEN_TABLE`): the served k = clip(k CI upper, 0.10, 1.0) of the 2026-12-02 fit,
pre-registered with its re-test (findings s2) before any test date was graded. A cell absent from it keeps p.

SWITCH: `SYNDICATE_LIVE_GAP_CALIBRATION` (on / 1 / true / yes). ABSENT = OFF: `live_probability` returns None and the
caller serves exactly what it served before. A BETTING change when on: it loads only in a betting-change window, and
only after the s2 re-test PASSES and the user says LOAD YES.

Order with #847 (d): the caller tries #847 first; this applies only where #847 did not act on the row, so the two
never stack on one line. Web-safe: pure Python, no I/O, never raises.
"""
from __future__ import annotations

import math
import os
from typing import Any, Mapping

VERSION = "live_gap_k/2026-12-02"
SWITCH = "SYNDICATE_LIVE_GAP_CALIBRATION"
#: The join stamps this module's result under #847's own marker (`cell_calibration.LIVE_PROB_MARKER`), so the
#: optimizer overlay's edge_shrink skip and the rail's (a) treat the line as already calibrated (no double shrink).
MARKER = "live_cell_calibration"
_ON_VALUES = frozenset({"on", "1", "true", "yes"})
_EPS = 1e-6

#: ledger / join market key -> the fit's market family (PR #137's `_FAMILY`).
FAMILY = {"h2h": "ml", "spreads": "spread", "spreads_alt": "spread_alt", "alternate_spreads": "spread_alt",
          "totals": "total", "total": "total", "totals_alt": "total_alt", "alternate_totals": "total_alt"}
_FULL_SEGMENTS = frozenset({"", "full", "game", "full_game"})

#: (lower bound inclusive, label) -- the fit's buckets, in points of |p - fair|.
BUCKETS = ((12.0, "12pp+"), (8.0, "8-12pp"), (5.0, "5-8pp"), (3.0, "3-5pp"), (0.0, "0-3pp"))

#: Frozen 2026-12-02 (findings s2, C:/tmp/railown_k/frozen_gap_k_1202.json sha256 81bddeef...). Do not refit in place:
#: a new table is a new version and a new pre-registration.
FROZEN_TABLE: dict[str, float] = {
    "nba|spread|5-8pp": 0.933, "nba|spread|8-12pp": 0.47, "nba|spread|12pp+": 0.903,
    "nba|spread_alt|5-8pp": 0.526, "nba|spread_alt|8-12pp": 0.1, "nba|spread_alt|12pp+": 0.1,
    "nba|total_alt|3-5pp": 0.374, "nba|total_alt|5-8pp": 0.405, "nba|total_alt|8-12pp": 0.233,
    "nba|total_alt|12pp+": 0.221,
    "ncaab|ml|8-12pp": 0.992,
    "ncaab|spread|3-5pp": 0.662, "ncaab|spread|5-8pp": 0.383, "ncaab|spread|8-12pp": 0.432,
    "ncaab|spread|12pp+": 0.425,
    "ncaab|total|5-8pp": 0.871, "ncaab|total|8-12pp": 0.846, "ncaab|total|12pp+": 0.992,
    "ncaaf|spread|3-5pp": 0.831, "ncaaf|spread|5-8pp": 0.524, "ncaaf|spread|8-12pp": 0.76,
    "wncaab|spread|5-8pp": 0.681, "wncaab|spread|8-12pp": 0.439, "wncaab|spread|12pp+": 0.534,
    "wncaab|total|12pp+": 0.929,
}


#: SOCCER LIVE MONEYLINE (rail owner, 2026-12-08, soccer-owner lead 12-07: live h2h at |gap| >= 10 pp loses to the
#: market). Its OWN switch, absent = off, independent of SWITCH: soccer trades live money, so loading it is a BETTING
#: change (window + LOAD YES), and its forward grade is separate from the basketball table's. Fit on the soccer
#: live_gameline ledger, h2h full game priceable, home-win binary, first row per game per gap bucket, finals from the
#: live_state match_box (research C:/SyndicateProd/research/soccer_gap_k/fit.py). Served k = clip(fit-window
#: bootstrap CI upper, 0.10, 1.0); only cells whose CI upper is below 1. HELD OUT (fit <= 12-01, scored on 12-02..12-07,
#: ~90 games a cell): 8-12pp Brier raw 0.2102 / market 0.2109 / served 0.2077; 12pp+ raw 0.2374 / market 0.2275 /
#: served 0.2227 (each within ~1-1.3 SE alone). Frozen from the fit through 12-07 (749 / 687 games). Pre-registered
#: forward grade 12-08..12-21, read on/after 12-22 (findings_2026-12-08_soccer_live_gap_k.md). Do not refit in place.
SOCCER_SWITCH = "SYNDICATE_LIVE_GAP_CALIBRATION_SOCCER"
SOCCER_VERSION = "live_gap_k_soccer/2026-12-08"
SOCCER_TABLE: dict[str, float] = {"soccer|ml|8-12pp": 0.464, "soccer|ml|12pp+": 0.346}


def soccer_enabled(env: Mapping[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(SOCCER_SWITCH, "") or "").strip().lower() in _ON_VALUES


def enabled(env: Mapping[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(SWITCH, "") or "").strip().lower() in _ON_VALUES


def gap_bucket(gap_pp: float) -> str:
    for lo, label in BUCKETS:
        if gap_pp >= lo:
            return label
    return "0-3pp"


def _logit(p: float) -> float:
    p = min(1.0 - _EPS, max(_EPS, float(p)))
    return math.log(p / (1.0 - p))


def _sigmoid(z: float) -> float:
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def cell_of(sport: Any, market: Any, segment: Any, model_prob: float, market_prob: float) -> str | None:
    """`sport|family|gap`, or None for a market or segment the fit never covered."""
    family = FAMILY.get(str(market or "").strip().lower())
    if family is None or str(segment or "").strip().lower() not in _FULL_SEGMENTS:
        return None
    gap = abs(float(model_prob) - float(market_prob)) * 100.0
    return f"{str(sport or '').strip().lower()}|{family}|{gap_bucket(gap)}"


def live_probability(sport: Any, market: Any, segment: Any, model_prob: Any, market_prob: Any, *,
                     env: Mapping[str, str] | None = None,
                     table: Mapping[str, float] | None = None) -> tuple[float, dict[str, Any]] | None:
    """(p', stamp) when the switch is on and this line's gap cell is in the table, else None. Never raises."""
    try:
        soccer = str(sport or "").strip().lower() == "soccer"
        if not (soccer_enabled(env) if soccer else enabled(env)):
            return None
        p, q = float(model_prob), float(market_prob)
        if not (0.0 < p < 1.0 and 0.0 < q < 1.0):
            return None
        cell = cell_of(sport, market, segment, p, q)
        if cell is None:
            return None
        k = ((SOCCER_TABLE if soccer else FROZEN_TABLE) if table is None else table).get(cell)
        if k is None:
            return None
        lq = _logit(q)
        p_new = _sigmoid(lq + float(k) * (_logit(p) - lq))
        return p_new, {"cell": cell, "k": float(k), "k_sd": 0.0, "p_raw": round(p, 6),
                       "version": SOCCER_VERSION if soccer else VERSION}
    except Exception:
        return None
