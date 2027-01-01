"""NHL game-line package: three SEPARATE switches, all OFF (lane `nhl-live-period-state`, 2027-01-01).

Betting change: yes, when turned on. Nothing here is read unless its env key is on, so with all three absent the
served number is byte-identical to before (tests/test_nhl_package_switches.py proves off == baseline).

  SYNDICATE_NHL_REST_B2B_TERMS          two back-to-back terms: a club that played yesterday loses ground.
  SYNDICATE_NHL_TIE_RATE_MULTISEASON    regulation-tie re-weight fitted to five seasons (22.3% of games reach extra time)
                                        instead of 2025-26 alone (24.65%).
  SYNDICATE_NHL_OT_WINNER_STRENGTH      the overtime / shootout winner depends on team strength, not a coin flip.

Where the numbers come from: .syndicate/findings_2027-01-01_nhl_rebuild_1_rest_travel.md and ..._rebuild_2_overtime.md.
NEVER RAISES: a missing input leaves the game unchanged.
"""
from __future__ import annotations

import csv
import math
import os
from dataclasses import replace
from datetime import date as _date, timedelta
from pathlib import Path
from typing import Iterable, List, Optional, Set

REST_ENV = "SYNDICATE_NHL_REST_B2B_TERMS"
TIE_ENV = "SYNDICATE_NHL_TIE_RATE_MULTISEASON"
OT_ENV = "SYNDICATE_NHL_OT_WINNER_STRENGTH"
STRETCH_ENV = "SYNDICATE_NHL_STRENGTH_STRETCH"
# Fifth switch: the game-line projection shrinks each club's attack/defense 25% toward the league mean
# (`ProjectionProfile.regression`); our raw number is too flat against results and the close. ON = regression 0.0.
# FIT 2026-10-07..11-15 (269 games, log loss lowest at the grid edge 0.0), TEST 2026-11-16..12-13 (190): raw Brier
# -0.0033 [-0.0061,-0.0001] vs 0.25; totals not worse. .syndicate/findings_2027-01-01_nhl_flatness_fix_plan.md
STRETCH_REGRESSION = 0.0

# Goal-margin coefficients from 5,720 games 2021-22..2025-26 (home margin, beside team strength):
# home club on a back-to-back -0.322 [-0.607,-0.062]; away club on a back-to-back +0.326 [+0.106,+0.546].
H_B2B_MARGIN = -0.322
A_B2B_MARGIN = +0.326
MIN_LAMBDA = 0.3

# Regulation-tie weight that gives a model tie rate of 22.3% (five-season rate; measured 22.8% at 0.518); 0.7539 gives 25.5% on 2026-27 slates.
TIE_WEIGHT_MULTISEASON = 0.47

# Extra-time winner, logit of home win: real 3-on-3 overtime intercept +0.162, slope +0.479 per goal of strength
# (853 games); shootouts (about a third of extra time) are a coin flip. The served margin is the strength proxy.
OT_INTERCEPT, OT_SLOPE, OT_SHARE, HOME_EDGE, MARGIN_PER_STR = 0.162, 0.479, 2.0 / 3.0, 0.2, 1.014


def _on(key: str) -> bool:
    return str(os.environ.get(key) or "").strip().lower() in {"1", "on", "true", "yes"}


def stretch_enabled() -> bool:
    return _on(STRETCH_ENV)


def game_line_profile():
    """The projection profile for GAME LINES only (`_apply_scoreadj_xg`); props never call this."""
    from syndicate.features.nhl.sim_engine.hockeysim.projection import NHL_PROJECTION_PROFILE

    return replace(NHL_PROJECTION_PROFILE, regression=STRETCH_REGRESSION) if stretch_enabled() else NHL_PROJECTION_PROFILE


def rest_enabled() -> bool:
    return _on(REST_ENV)


def tie_enabled() -> bool:
    return _on(TIE_ENV)


def ot_enabled() -> bool:
    return _on(OT_ENV)


def teams_played_yesterday(processed: Path, date: str) -> Optional[Set[str]]:
    """Clubs in the previous date's predictions file; None when that file is missing (then no one is adjusted)."""
    try:
        prev = (_date.fromisoformat(date) - timedelta(days=1)).isoformat()
        path = Path(processed) / f"predictions_{prev}.csv"
        if not path.exists():
            return None
        with open(path, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        return {str(r.get(k) or "").strip() for r in rows for k in ("home", "away") if r.get(k)}
    except Exception:  # noqa: BLE001
        return None


def _shift(game, d_home: float, d_away: float):
    hp, ap = list(game.home.period_goal_lambdas), list(game.away.period_goal_lambdas)
    ht, at = sum(hp), sum(ap)
    if ht <= 0 or at <= 0:
        return game
    nh, na = max(MIN_LAMBDA, ht + d_home), max(MIN_LAMBDA, at + d_away)
    return replace(
        game,
        home=replace(game.home, period_goal_lambdas=tuple(x * nh / ht for x in hp)),
        away=replace(game.away, period_goal_lambdas=tuple(x * na / at for x in ap)),
    )


def apply_rest_terms(games: Iterable, date: str, processed: Path) -> List:
    """Shift the home-minus-away expected margin by the back-to-back terms, total goals preserved."""
    games = list(games)
    if not rest_enabled():
        return games
    played = teams_played_yesterday(processed, date)
    print(f"[nhl_package] rest_b2b yesterday_clubs={'missing' if played is None else len(played)}", flush=True)
    if not played:
        return games
    out = []
    for g in games:
        m = (H_B2B_MARGIN if str(g.home.name) in played else 0.0) + (A_B2B_MARGIN if str(g.away.name) in played else 0.0)
        out.append(_shift(g, m / 2.0, -m / 2.0) if m else g)
    return out


def tie_weight_multiseason(base: float) -> float:
    return TIE_WEIGHT_MULTISEASON if tie_enabled() else base


def ot_home_win_prob(base: float, home_goals: float, away_goals: float) -> float:
    """Home win chance in extra time from the served goal margin; the shootout share stays 0.5."""
    if not ot_enabled():
        return base
    strength = (float(home_goals) - float(away_goals) - HOME_EDGE) / MARGIN_PER_STR
    p3 = 1.0 / (1.0 + math.exp(-(OT_INTERCEPT + OT_SLOPE * strength)))
    return OT_SHARE * p3 + (1.0 - OT_SHARE) * 0.5
