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
