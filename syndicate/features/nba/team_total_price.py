"""NBA team-total price (lane nba-live-projection, 2026-12-06): P(one team's points > L), pregame and live.

WHY. Amyn 2026-12-06: every Polymarket and Kalshi NBA line must be on the board. Kalshi lists team totals
(KXNBATEAMTOTAL, 266 markets on 12-06; KXNBA1HTEAMTOTAL, 154), which no board row carries, and the books we read do
not quote them. Execution's draft PR #178 adds the row (`market="team_totals"`, `team=<full name>`, `line`,
`sides=["over","under"]`); this module supplies its number.

THE RULE: the same market-anchored projection as `live_projection` (the AA fix), split per team. The game's projected
total T and home margin M come from `live_projection.project` on the game's own main total and spread rows (market
mean + w(phase) x the sim's disagreement; pregame is progress 0, where w is 0.05 for the margin and 0 for the total).
Then
    home mean = (T + M) / 2,  away mean = (T - M) / 2
    team sd   = TEAM_SD_SCALE x sqrt((sd_total(t)^2 + sd_margin(t)^2) / 4)
    P(over L) = 1 - Phi((L - mean) / team sd)
The sd identity holds for two team residuals of equal variance whatever their correlation; TEAM_SD_SCALE (1.05) maps it
onto the measured pregame team sd.

MEASURED (read-only, `.syndicate/research/2026-12-04_nba_live_projection/tt_close.py`, `tt_fit2.py`): 326 NBA games
10-21..12-05, closing consensus total and home margin from the book-quote log (the margin anchor's reader), ESPN finals.
Team points minus the implied team total: bias -0.4 / -0.1 (home / away) on 223 train games before 11-20, pooled sd
11.50, corr(home, away) +0.20. The table formula gives 10.9 at the tip, hence the 1.05 scale. On 103 test games from
11-20 the real over rate ran 4-9 pp under the model at every rung, which is the league-wide UNDER run of late November
(home bias -1.8, away -1.3), the same lean the AA totals read found. So this is a MARKET-CONSISTENT price, not a sim edge;
a Kalshi gap against it says Kalshi disagrees with the books' own total and spread. It is labelled that way
(`basis="market_implied"`), and nothing here may be coloured green before a graded replay.

SWITCH: `SYNDICATE_NBA_TEAM_TOTAL_PRICE` absent / anything but `on` = off; `price_row` then returns None and the row
carries no model number. A betting change at load.
"""
from __future__ import annotations

import math
import os
from statistics import NormalDist
from typing import Any, Mapping, Optional

from syndicate.features.nba import live_projection as lp

ENV = "SYNDICATE_NBA_TEAM_TOTAL_PRICE"
TEAM_SD_SCALE = 1.05
BASIS = "market_implied"
FIT_STAMP = "nba-team-total fit 2026-10-21..11-19 (223 games), test 11-20..12-05 (103)"
_N = NormalDist()


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return str((env if env is not None else os.environ).get(ENV, "") or "").strip().lower() == "on"


def team_sd(prog: float) -> float:
    return TEAM_SD_SCALE * math.sqrt((lp.sd_for("total", prog) ** 2 + lp.sd_for("margin", prog) ** 2) / 4.0)


def team_means(*, total_line: Any, total_fair: Any, spread_line: Any, spread_fair: Any,
               sim_total: Any = None, sim_margin: Any = None, prog: Any = 0.0) -> Optional[dict[str, float]]:
    """Projected home and away points. `spread_line`/`spread_fair` are in the ledger frame: home covers when
    home - away > line, and the fair is P(home covers). A missing sim mean falls back to the market's own."""
    t = 0.0 if prog is None else float(prog)
    tot = lp.project("total", main_line=total_line, main_fair=total_fair, sim_mean=0.0, prog=t)
    mar = lp.project("margin", main_line=spread_line, main_fair=spread_fair, sim_mean=0.0, prog=t)
    if tot is None or mar is None:
        return None
    sim_t = lp._num(sim_total)
    sim_m = lp._num(sim_margin)
    T = tot["market_mean"] + (tot["w"] * (sim_t - tot["market_mean"]) if sim_t is not None else 0.0)
    M = mar["market_mean"] + (mar["w"] * (sim_m - mar["market_mean"]) if sim_m is not None else 0.0)
    return {"home": (T + M) / 2.0, "away": (T - M) / 2.0, "total": T, "margin": M, "sd": team_sd(t), "progress": t}


def prob_over(line: Any, mean: float, sd: float) -> Optional[float]:
    value = lp._num(line)
    if value is None or sd <= 0:
        return None
    return 1.0 - _N.cdf((value - mean) / sd)


def price_row(row: Mapping[str, Any], *, total_line: Any, total_fair: Any, spread_line: Any, spread_fair: Any,
              sim_total: Any = None, sim_margin: Any = None, prog: Any = 0.0,
              env: Optional[Mapping[str, str]] = None) -> Optional[dict[str, Any]]:
    """The model block for one `team_totals` row (`team` names home_team or away_team), or None when off / unpriceable.
    Live rows pass the game's live main lines, the sim's live means and progress; pregame rows pass progress 0."""
    if not enabled(env) or str(row.get("market") or "").strip().lower() not in {"team_totals", "team_total"}:
        return None
    team = str(row.get("team") or "").strip().lower()
    if team and team == str(row.get("home_team") or "").strip().lower():
        side = "home"
    elif team and team == str(row.get("away_team") or "").strip().lower():
        side = "away"
    else:
        return None
    means = team_means(total_line=total_line, total_fair=total_fair, spread_line=spread_line,
                       spread_fair=spread_fair, sim_total=sim_total, sim_margin=sim_margin, prog=prog)
    if means is None:
        return None
    p = prob_over(row.get("line"), means[side], means["sd"])
    if p is None:
        return None
    return {"model_prob_over": p, "team_mean": round(means[side], 2), "team_sd": round(means["sd"], 2),
            "team_side": side, "basis": BASIS, "fit": FIT_STAMP}


# ------------------------------------------------------------------ FIRST HALF (Kalshi KXNBA1HTEAMTOTAL), pregame only
#
# MEASURED (read-only, `h1_fit.py`, 333 NBA games 10-21..12-06, closing h1 and full-game lines from the book-quote log,
# ESPN first-half scores). First-half team points minus the implied h1 team total (h1 total +- h1 margin, / 2):
#   train (before 11-20, 223 games): bias -0.40, sd 8.09, corr(home, away) 0.00
#   test  (11-20 on, 110 games):     bias -1.36, sd 8.10, corr +0.09   (the late-November under run, as in the full game)
# The h1 width is stable across the split, so H1_TEAM_SD is 8.1 and there is no bias term. With corr ~0, the h1 total
# and h1 margin each have sd ~ 8.1 x sqrt(2) ~ 11.5, which turns an h1 main line's fair into its market mean.
# A game with no h1 lines falls back to the full game's lines: the books' h1 total is 0.503 of the full total and the
# h1 margin 0.556 of the full margin (medians over the same games). Live first-half pricing is NOT fitted: pregame only.
# Calibration, real over rate / model, at the implied mean +-0.5, 3.5, 7.5: train 446 team-halves within 2.5 pp at every
# rung, from h1 lines and from the full-game fallback alike; test 220 runs 1-10 pp UNDER (the same league-wide run).
# Market-consistent, not a sim edge: no green before a graded replay.
H1_TEAM_SD = 8.1
H1_LINE_SD = 11.5
H1_TOTAL_SHARE = 0.503
H1_MARGIN_SHARE = 0.556
H1_FIT_STAMP = "nba-h1-team-total fit 2026-10-21..11-19 (223 games), test 11-20..12-06 (110)"


def _market_mean(line: Any, fair: Any, sd: float) -> Optional[float]:
    value, p = lp._num(line), lp._num(fair)
    if value is None:
        return None
    p = 0.5 if p is None else p
    if not (0.0 < p < 1.0):
        return None
    return value + sd * _N.inv_cdf(p)


def h1_team_means(*, h1_total_line: Any = None, h1_total_fair: Any = None, h1_spread_line: Any = None,
                  h1_spread_fair: Any = None, total_line: Any = None, total_fair: Any = None,
                  spread_line: Any = None, spread_fair: Any = None) -> Optional[dict[str, Any]]:
    """Projected first-half home and away points, from the h1 lines when both exist, else from the full game's.
    Spread lines are in the ledger frame (home covers when home - away > line). A missing fair counts as 0.5."""
    T1 = _market_mean(h1_total_line, h1_total_fair, H1_LINE_SD)
    M1 = _market_mean(h1_spread_line, h1_spread_fair, H1_LINE_SD)
    source = "h1_lines"
    if T1 is None or M1 is None:
        T = _market_mean(total_line, total_fair, lp.sd_for("total", 0.0))
        M = _market_mean(spread_line, spread_fair, lp.sd_for("margin", 0.0))
        if T is None or M is None:
            return None
        T1, M1, source = H1_TOTAL_SHARE * T, H1_MARGIN_SHARE * M, "full_game_share"
    return {"home": (T1 + M1) / 2.0, "away": (T1 - M1) / 2.0, "total": T1, "margin": M1, "sd": H1_TEAM_SD,
            "source": source}


def price_h1_row(row: Mapping[str, Any], *, env: Optional[Mapping[str, str]] = None, **lines: Any) -> Optional[dict[str, Any]]:
    """The model block for one FIRST-HALF `team_totals` row, pregame. `lines` are `h1_team_means`' keywords. None when off,
    when the team is neither side, or when no lines price it. Same switch as the full game."""
    if not enabled(env) or str(row.get("market") or "").strip().lower() not in {"team_totals", "team_total"}:
        return None
    team = str(row.get("team") or "").strip().lower()
    if team and team == str(row.get("home_team") or "").strip().lower():
        side = "home"
    elif team and team == str(row.get("away_team") or "").strip().lower():
        side = "away"
    else:
        return None
    means = h1_team_means(**lines)
    if means is None:
        return None
    p = prob_over(row.get("line"), means[side], means["sd"])
    if p is None:
        return None
    return {"model_prob_over": p, "team_mean": round(means[side], 2), "team_sd": means["sd"], "team_side": side,
            "segment": "h1", "lines_source": means["source"], "basis": BASIS, "fit": H1_FIT_STAMP}
