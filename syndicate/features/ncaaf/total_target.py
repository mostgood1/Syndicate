"""NCAAF pregame total TARGET from our own data -- DEFAULT OFF.

WHY. Measured 2026-01-01 (lane ncaaf-number-rebuild, `.syndicate/findings_2027-01-01_ncaaf_number_rebuild.md`):
on 550 FBS games a PLAIN average of earlier points scored and allowed has a correlation of 0.337 with the real
total and a miss 1.00 points smaller than the served sim total ([-1.57, -0.45]); the sim's is 0.231. The sim
also ran 2.4 points low once the calibration profile stopped loading. So the sim loses information a simple
number has. This module lets the sim's AVERAGE land on a target built from earlier games, and keeps the sim for
shape (margin, scoring by quarter, props).

NO BETTING LINE IS IN THE TARGET. Mode `own` uses only final scores of earlier games. The close anchor
(`total_anchor.py`) is the separate, line-based switch and takes precedence: when it is on, this is skipped.

SWITCH. `SYNDICATE_NCAAF_TOTAL_TARGET`:
    off (absent, empty, anything else)  today's output, byte for byte
    flat   a constant rating shift worth about `SYNDICATE_NCAAF_TOTAL_FLAT_SHIFT` points of total (default 0 =
           no move); no pilot sims, so no pilot noise. Capped at +/- 8 points
    own    move it toward the plain-average target for that game; `SYNDICATE_NCAAF_TOTAL_TARGET_ALPHA`
           in [0, 1] (default 1.0) is how far.
Both use the existing common-offense-shift solver (`total_anchor.solve_offense_shift`), so margin moves only by
the second-order amount the engine's convexity gives (measured in the PR). Loading it changes the pregame
prices, so it is a BETTING CHANGE: betting-change window + LOAD YES.
"""
from __future__ import annotations

import os
from typing import Any, Callable, Iterable

MODE_ENV = "SYNDICATE_NCAAF_TOTAL_TARGET"
FLAT_ENV = "SYNDICATE_NCAAF_TOTAL_FLAT_SHIFT"
ALPHA_ENV = "SYNDICATE_NCAAF_TOTAL_TARGET_ALPHA"
MODES = ("off", "flat", "own")

#: Shrinkage (in games) toward the league mean, and the weight of last season's games. Chosen on 2024-25
#: walk-forward (total miss 12.74 vs league-mean 13.23); not re-tuned on 2026.
K_SHRINK = 4.0
PRIOR_SEASON_WEIGHT = 0.5
MIN_GAMES = 1
#: Pilot seeds for `own`. The real run's seeds 1..300 include these, so the landing is tighter than 60 would give.
PILOT_SEEDS = 120
#: Points of game total per unit of common offense shift. MEASURED 2027-01-02 (6 games, 600 seeds, paired): 45 (the close
#: anchor's start) delivered only 60% of an asked shift; 28 delivers +3.0/+6.3/+8.3 for +3/+6/+9.
SLOPE = 28.0
MAX_FLAT_POINTS = 8.0


def flat_rating_shift(points: float) -> float:
    """Constant common offense shift that moves an average game's total by about `points`."""
    return max(-MAX_FLAT_POINTS, min(MAX_FLAT_POINTS, float(points))) / SLOPE


def target_mode() -> str:
    raw = str(os.environ.get(MODE_ENV) or "").strip().lower()
    return raw if raw in ("flat", "own") else "off"


def _float_env(name: str, default: float) -> float:
    raw = str(os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        v = float(raw)
    except ValueError:
        return default
    return default if v != v else v


def flat_shift_points() -> float:
    return _float_env(FLAT_ENV, 0.0)


def target_alpha() -> float:
    return min(1.0, max(0.0, _float_env(ALPHA_ENV, 1.0)))


def build_team_table(
    games: Iterable[dict[str, Any]], *, season: int, asof_iso: str, norm: Callable[[str], str],
    k: float = K_SHRINK, prior_weight: float = PRIOR_SEASON_WEIGHT,
) -> dict[str, Any]:
    """Per-team shrunk mean points scored and allowed, from FBS-vs-FBS games that STARTED before `asof_iso`
    this season (regular and postseason alike, by date, so no week numbering can leak) plus the whole previous
    season at `prior_weight`. `games` are CFBD game dicts."""
    played = []
    for g in games:
        if not g.get("completed") or g.get("homePoints") is None or g.get("awayPoints") is None:
            continue
        if g.get("homeClassification") != "fbs" or g.get("awayClassification") != "fbs":
            continue
        gs = int(g.get("season") or 0)
        if gs == season and str(g.get("startDate") or "9999") >= asof_iso:
            continue
        if gs == season - 1 or gs == season:
            played.append((g, prior_weight if gs == season - 1 else 1.0))
    if not played:
        return {"league_total": None, "teams": {}}
    tw = sum(w for _, w in played)
    league_total = sum(w * (g["homePoints"] + g["awayPoints"]) for g, w in played) / tw
    acc: dict[str, list[float]] = {}
    for g, w in played:
        for team, sc, al in ((g["homeTeam"], g["homePoints"], g["awayPoints"]), (g["awayTeam"], g["awayPoints"], g["homePoints"])):
            a = acc.setdefault(norm(team), [0.0, 0.0, 0.0])
            a[0] += w * sc
            a[1] += w * al
            a[2] += w
    half = league_total / 2.0
    teams = {t: [(s + k * half) / (n + k), (a_ + k * half) / (n + k), round(n, 3)] for t, (s, a_, n) in acc.items()}
    return {"league_total": league_total, "teams": teams}


def own_target(table: dict[str, Any] | None, home: str, away: str, norm: Callable[[str], str]) -> float | None:
    """Expected total = (home scored + away allowed)/2 + (away scored + home allowed)/2, or None."""
    if not table or not table.get("teams"):
        return None
    h, a = table["teams"].get(norm(home)), table["teams"].get(norm(away))
    if not h or not a or h[2] < MIN_GAMES or a[2] < MIN_GAMES:
        return None
    return (h[0] + a[1]) / 2.0 + (a[0] + h[1]) / 2.0


HOLD_ENV = "SYNDICATE_NCAAF_TOTAL_TARGET_HOLD_MARGIN"


def hold_margin_enabled(environ=None) -> bool:
    """Inside a non-off mode, keep each game's mean margin at what the unshifted sim gives (default ON; `=off`
    restores the raw shifted margin). Irrelevant while the mode is off."""
    import os
    src = os.environ if environ is None else environ
    return str(src.get(HOLD_ENV) or "on").strip().lower() not in {"0", "false", "no", "off"}
