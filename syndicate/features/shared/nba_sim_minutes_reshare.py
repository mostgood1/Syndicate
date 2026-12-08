"""NBA bench-only minutes re-share on the published prop distribution (basketball owner, 2026-12-08). ABSENT = OFF.

THE DEFECT (read-only, `.syndicate/research/2026-12-04_nba_live_projection/sim_minutes.py`, `sim_bias.py`):
the NBA SmartSim under-projects role players, and it is minutes. 11-21..12-07, 210 team-games: players the sim puts
at 0-10 minutes actually play 13.2 (sim 6.0), 10-20 play 18.0 (sim 15.3); 34+ play 33.9 (sim 36.3). Player stat means
run low by ~7% (pts 12.83 vs 13.81, pra 20.52 vs 22.14, 1,859 lined player-games); stars are fine. The ladder's
P(over) sits ~5 pp under the hit rate at every book band. WNBA had the same defect
(`wnba_sim_minutes_redistribution.py`).

THE ESTIMATOR. Actual minutes given sim minutes, in 2-minute bands of `min_mean`, among players who played, tips
2026-10-21..11-20 (fit by `bench_k.py` in the research dir), made monotone: `MINUTES_MAP`. For a player with sim
minutes s, k = clip(f(s) / s, 1, K_MAX). BENCH-ONLY, as WNBA found: nobody is cut (k >= 1), because the minutes
regulars lose are low-usage ones and cutting them at full rate made their props worse. Each counting-stat mean and
`min_mean` scale by k; every prop ladder's draws scale by k with largest-remainder rounding (WNBA's `scale_values`),
so a low-count stat moves too. `<stat>_sd`, `_q`, quarters and team scores are untouched (an estimator on the
published prop distribution, not a re-simulation).

MEASURED (held-out 11-21..12-07, 26,892 pregame book lines, 105 games, ESPN boxes; `bench_k.txt`): log loss of the
sim ladder's P(over) 0.7031 unscaled -> 0.6842 scaled, CI95 of the change [-0.031, -0.010] by game cluster; mean
P(over) 0.451 -> 0.475 against a hit rate 0.502. Per stat: pts -0.020, pra -0.026, reb -0.014, threes -0.010 (all
CIs below 0), ast -0.016 [-0.043, +0.006], stl no change. The book is still better (0.6648): this makes the sim
less wrong, it does not make it an edge.

Runs AFTER the NBA prop calibration (the ladders it was measured on are the calibrated ones). NBA only; OFF unless
`SYNDICATE_NBA_SIM_MINUTES_RESHARE` is truthy. Any engine change here is a betting change (window + LOAD YES).
"""
from __future__ import annotations

import math
import os
from typing import Any, Callable, Dict, List, Mapping, Optional

from syndicate.features.shared.wnba_sim_minutes_redistribution import LADDER_PARTS, scale_values

FLAG = "SYNDICATE_NBA_SIM_MINUTES_RESHARE"
FIT_STAMP = "nba-minutes-reshare fit tips 2026-10-21..11-20, sim min_mean 2-min bands -> box minutes (played)"
BAND = 2.0
K_MAX = 2.0
# lower edge of the 2-min sim-minutes band -> mean actual minutes (monotone). Bands outside the map get k = 1.
MINUTES_MAP: Dict[int, float] = {0: 7.8, 2: 9.4, 4: 12.9, 6: 13.6, 8: 14.6, 10: 16.1, 12: 17.0, 14: 18.2, 16: 19.8,
                                 18: 20.5, 20: 22.7, 22: 25.4, 24: 26.0, 26: 27.9, 28: 28.6, 30: 31.1, 32: 31.9,
                                 34: 33.3, 36: 34.1}
STATS = ("pts", "reb", "ast", "threes", "stl", "blk", "tov", "pra", "pr", "pa", "ra")
MIN_SIM_MINUTES = 0.5


def flag_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(FLAG) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def k_for(sim_minutes: Any) -> float:
    """The bench-only minutes multiplier for a player the sim gives `sim_minutes`. 1.0 when out of the map."""
    try:
        s = float(sim_minutes)
    except (TypeError, ValueError):
        return 1.0
    if not math.isfinite(s) or s < MIN_SIM_MINUTES:
        return 1.0
    target = MINUTES_MAP.get(int(s // BAND) * int(BAND))
    if target is None:
        return 1.0
    return min(K_MAX, max(1.0, target / s))


def _values(payload: Mapping[str, Any]) -> List[int]:
    dist = payload.get("distribution") if isinstance(payload, Mapping) else None
    vals: List[int] = []
    if isinstance(dist, Mapping):
        for total, count in dist.items():
            try:
                vals.extend([int(float(total))] * int(count))
            except (TypeError, ValueError):
                return []
    return vals


def apply_nba_minutes_reshare(out: Any, *, league_code: str, build_ladder: Optional[Callable],
                              env: Optional[Mapping[str, str]] = None) -> Dict[str, Any]:
    """Scale bench players' minutes, means and ladders in a smart-sim result, in place. Stamps and returns a summary.
    Never raises."""
    summary: Dict[str, Any] = {"applied": False, "players": 0, "ladders": 0}
    try:
        if str(league_code or "").strip().lower() != "nba":
            summary["reason"] = "not nba"
            return summary
        if not flag_enabled(env):
            summary["reason"] = f"{FLAG} off"
            return summary
        if not isinstance(out, dict) or not isinstance(out.get("players"), dict) or not callable(build_ladder):
            summary["reason"] = "no players block or no ladder builder"
            return summary
        for side in ("home", "away"):
            for r in out["players"].get(side) or []:
                if not isinstance(r, dict):
                    continue
                k = k_for(r.get("min_mean"))
                if k <= 1.0:
                    continue
                r["min_mean"] = float(r["min_mean"]) * k
                for st in STATS:
                    try:
                        mu = float(r.get(f"{st}_mean"))
                    except (TypeError, ValueError):
                        continue
                    if math.isfinite(mu):
                        r[f"{st}_mean"] = mu * k
                ladders = r.get("prop_ladders") if isinstance(r.get("prop_ladders"), dict) else {}
                dists = r.get("prop_distributions") if isinstance(r.get("prop_distributions"), dict) else None
                for key in list(ladders):
                    if key not in LADDER_PARTS and key not in ("stl", "blk", "tov"):
                        continue
                    vals = _values(ladders[key])
                    if not vals:
                        continue
                    built = build_ladder(scale_values(vals, k))
                    if not built:
                        continue
                    ladders[key] = built
                    summary["ladders"] += 1
                    if dists is not None and key in dists:
                        dists[key] = {f: built.get(f) for f in ("simCount", "mean", "mode", "modeProb", "minTotal", "maxTotal")}
                r["minutes_reshare_k"] = round(k, 4)
                summary["players"] += 1
        summary["applied"] = summary["players"] > 0
        summary["reason"] = "ok" if summary["applied"] else "no bench player in the map"
        summary["fit"] = FIT_STAMP
        out["nba_sim_minutes_reshare"] = summary
        print(f"[nba_sim_minutes_reshare] NBA_SIM_MINUTES_RESHARE applied players={summary['players']} "
              f"ladders={summary['ladders']}", flush=True)
        return summary
    except Exception as exc:  # noqa: BLE001 -- the sim must survive this
        summary["reason"] = f"error: {type(exc).__name__}"
        print(f"[nba_sim_minutes_reshare] NBA_SIM_MINUTES_RESHARE skipped reason={summary['reason']}", flush=True)
        return summary
