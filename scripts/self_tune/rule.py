"""The REGISTERED held-out rule. Fixed in code: a run never takes thresholds from a declaration or the command line,
so a promotion cannot be argued into existence after the data is seen. Changing anything here changes RULE_HASH,
and every decision records the hash it was judged under.

holdout_v1
  * Split by DATE: the newest HOLDOUT_DATES distinct dates with data are held out; everything older is the fit set.
    Games never straddle the split (a game lives on one date).
  * Fit the candidate on the fit set only.
  * Score current vs candidate on the held-out games: gain per game = loss(current) - loss(candidate), summed over
    the game's rows; the statistic is total gain / total rows (Brier units per row, positive = candidate better).
  * Game-clustered bootstrap (RESAMPLES, fixed SEED) gives a 95% interval.
  * PROMOTE only if held-out games >= MIN_GAMES, held-out dates >= MIN_DATES, fit games >= MIN_FIT_GAMES,
    the candidate moved at least the tunable's min_step, and the interval's LOWER bound is above 0.
  * Probe (auto-revert): after a promotion, the forward games dated after it are scored applied-vs-previous the same
    way. REVERT_COOLDOWN_DAYS after a revert the tunable may not promote again. REVERT when the interval's UPPER bound is below 0 (the promotion is proven worse); KEEP when the lower bound
    is above 0 or PROBE_MAX_DATES forward dates have passed without proof either way.
"""
from __future__ import annotations

import hashlib
import json
import random
from typing import Callable, Iterable, Sequence

RULE_ID = "holdout_v1"
HOLDOUT_DATES = 7
MIN_GAMES = 40
MIN_DATES = 5
MIN_FIT_GAMES = 60
RESAMPLES = 2000
SEED = 20261214
PROBE_MIN_GAMES = 40
PROBE_MAX_DATES = 21
REVERT_COOLDOWN_DAYS = 21  # a reverted tunable may not promote again for this long (no flip-flopping on one window)

RULE = {"id": RULE_ID, "holdout_dates": HOLDOUT_DATES, "min_games": MIN_GAMES, "min_dates": MIN_DATES,
        "min_fit_games": MIN_FIT_GAMES, "resamples": RESAMPLES, "seed": SEED, "probe_min_games": PROBE_MIN_GAMES,
        "probe_max_dates": PROBE_MAX_DATES, "revert_cooldown_days": REVERT_COOLDOWN_DAYS, "promote": "lo95 > 0", "revert": "hi95 < 0"}
RULE_HASH = hashlib.sha256(json.dumps(RULE, sort_keys=True).encode()).hexdigest()[:12]


def split_dates(dates: Iterable[str]) -> tuple[list[str], list[str]]:
    """(fit dates, held-out dates): the newest HOLDOUT_DATES distinct dates are held out."""
    ordered = sorted(set(dates))
    return ordered[:-HOLDOUT_DATES], ordered[-HOLDOUT_DATES:]


def interval(gains: Sequence[tuple[float, int]], *, resamples: int = RESAMPLES, seed: int = SEED) -> dict:
    """gains = per-game (gain summed over rows, rows). Returns the point, a game-clustered 95% CI, and n."""
    n = len(gains)
    rows = sum(r for _g, r in gains)
    point = (sum(g for g, _r in gains) / rows) if rows else None
    if n < 2 or not rows:
        return {"gain": point, "lo95": None, "hi95": None, "games": n, "rows": rows}
    rng = random.Random(seed)
    stats = []
    for _ in range(resamples):
        pick = [gains[rng.randrange(n)] for _ in range(n)]
        rr = sum(r for _g, r in pick)
        if rr:
            stats.append(sum(g for g, _r in pick) / rr)
    stats.sort()
    lo = stats[int(0.025 * (len(stats) - 1))]
    hi = stats[int(0.975 * (len(stats) - 1))]
    return {"gain": point, "lo95": lo, "hi95": hi, "games": n, "rows": rows}


def promote_verdict(score: dict, *, held_dates: int, fit_games: int, moved: bool) -> tuple[str, str]:
    if fit_games < MIN_FIT_GAMES:
        return "INSUFFICIENT", f"fit games {fit_games} < {MIN_FIT_GAMES}"
    if score["games"] < MIN_GAMES or held_dates < MIN_DATES:
        return "INSUFFICIENT", f"held-out {score['games']} games / {held_dates} dates < {MIN_GAMES} / {MIN_DATES}"
    if not moved:
        return "HOLD", "candidate within min_step of current"
    if score["lo95"] is not None and score["lo95"] > 0:
        return "PROMOTE", "held-out gain lower bound above 0"
    return "HOLD", "held-out gain not beyond noise"


def probe_verdict(score: dict, *, forward_dates: int) -> tuple[str, str]:
    if score["games"] >= PROBE_MIN_GAMES and score["hi95"] is not None and score["hi95"] < 0:
        return "REVERT", "forward games prove the promotion worse (hi95 < 0)"
    if score["games"] >= PROBE_MIN_GAMES and score["lo95"] is not None and score["lo95"] > 0:
        return "KEEP", "forward games confirm the gain (lo95 > 0)"
    if forward_dates >= PROBE_MAX_DATES:
        return "KEEP", f"{forward_dates} forward dates without proof either way"
    return "PENDING", f"{score['games']} forward games over {forward_dates} dates"


LossFn = Callable[[object, float], float]
