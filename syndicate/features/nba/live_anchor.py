"""NBA live read-time anchor: rescale each player's simulated REMAINDER so the engine's full-game mean matches the pregame prediction.

Why (2026-12-23 findings, `.syndicate/findings_2026-12-23_nba_starters_and_live_projection.md`): the engine's own tip-off output is ~4.5 points below
the pregame props projection for 20+ point scorers (Giannis 13.7 vs 25.9), so the live re-sim inherits it. Rule: `.syndicate/prereg_2026-12-24_nba_live_pred_anchor.md`.

DEFAULT OFF (`SYNDICATE_NBA_LIVE_PRED_ANCHOR`). A BETTING CHANGE when on: it moves `liveProjection` / `liveModelProbOver`, which the board's
live_projection_join reads. Runs only in the resim worker (it simulates). The engine and team totals are untouched.
"""
from __future__ import annotations

import os
from typing import Any, Mapping, Optional

import numpy as np

ENV = "SYNDICATE_NBA_LIVE_PRED_ANCHOR"
SIMS = 40
R_LO, R_HI = 0.6, 1.6
MIN_MINUTES = 8.0
# stat key in the box -> (prediction column, floor on the engine mean below which r = 1)
STATS = {"pts": ("pred_pts", 1.0), "reb": ("pred_reb", 0.3), "ast": ("pred_ast", 0.3), "threes": ("pred_threes", 0.15)}
_CACHE: dict[Any, dict[str, dict[str, dict[str, float]]]] = {}


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    return str((env if env is not None else os.environ).get(ENV, "")).strip().lower() in {"1", "true", "yes", "on"}


def ratio(pred: Any, engine_mean: float, minutes: float, floor: float) -> float:
    """pred / engine mean, clipped; 1.0 whenever either side is unusable (missing prediction, near-zero mean, bench minutes)."""
    try:
        p = float(pred)
    except (TypeError, ValueError):
        return 1.0
    if not np.isfinite(p) or p < 0 or not np.isfinite(engine_mean) or engine_mean < floor or minutes < MIN_MINUTES:
        return 1.0
    return float(np.clip(p / engine_mean, R_LO, R_HI))


def compute_ratios(inputs: Mapping[str, Any], engine: Any, *, sims: int = SIMS, seed: int = 17):
    """{side: {player_name: {stat: r}}} from `sims` pregame (state=None) draws of the persisted inputs."""
    rng = np.random.default_rng(seed)
    acc: dict[tuple[str, str], dict[str, list]] = {}
    for _ in range(sims):
        hb, ab, _hq, _aq = engine.simulate_pbp_game_boxscore(rng=rng, **dict(inputs), state=None)
        for side, box in (("home", hb), ("away", ab)):
            for row in box.get("players") or []:
                slot = acc.setdefault((side, str(row.get("player_name") or "")), {"min": []})
                slot["min"].append(float(row.get("min") or 0.0))
                for k in STATS:
                    slot.setdefault(k, []).append(float(row.get(k) or 0.0))
    out: dict[str, dict[str, dict[str, float]]] = {"home": {}, "away": {}}
    for side, frame_key, tgt_key in (("home", "home_players", "target_home_points"), ("away", "away_players", "target_away_points")):
        df = inputs[frame_key]
        names = [str(n) for n in df["player_name"]]
        pts_pred = df["pred_pts"].to_numpy(float) if "pred_pts" in df.columns else np.zeros(len(df))
        s = float(np.nansum(pts_pred))
        scale = float(inputs.get(tgt_key) or 0.0) / s if s > 0 and inputs.get(tgt_key) else 1.0
        for i, n in enumerate(names):
            slot = acc.get((side, n))
            if not slot:
                continue
            minutes = float(np.mean(slot["min"]))
            rs = {}
            for k, (col, floor) in STATS.items():
                pred = df[col].iloc[i] if col in df.columns else None
                if k == "pts" and pred is not None:
                    pred = float(pred) * scale
                rs[k] = ratio(pred, float(np.mean(slot[k])), minutes, floor)
            out[side][n] = rs
    return out


def ratios_for(inputs: Mapping[str, Any], engine: Any):
    key = (round(float(inputs.get("target_home_points") or 0), 3), round(float(inputs.get("target_away_points") or 0), 3),
           tuple(str(n) for n in inputs["home_players"]["player_name"]))
    if key not in _CACHE:
        if len(_CACHE) > 64:
            _CACHE.clear()
        _CACHE[key] = compute_ratios(inputs, engine)
    return _CACHE[key]


def scale_remainders(rem: dict, ratios: Mapping[str, Mapping[str, Mapping[str, float]]]) -> int:
    """In place: multiply each player's per-draw remainder lists by r (rounded, never negative). Returns the number of lists changed."""
    changed = 0
    for side in ("home", "away"):
        for name, stats in (rem.get(side) or {}).items():
            rs = (ratios.get(side) or {}).get(name)
            if not rs:
                continue
            for k, r in rs.items():
                vals = stats.get(k)
                if vals is None or abs(r - 1.0) < 1e-9:
                    continue
                stats[k] = [max(0, int(round(v * r))) for v in vals]
                changed += 1
    return changed
