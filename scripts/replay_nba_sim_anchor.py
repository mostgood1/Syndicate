"""Per-date replay of the NBA pregame sim: arm A (today's engine inputs) vs arm C (shot weights anchored per player to pred_pts).

Anchor (fixed before scoring, no tuned parameters): iterate 4x, 30 sims each: f_i *= clip((target_i/sim_i)^0.8, .5, 2) for players
with sim minutes >= 8, applied to `_prior_fga_pm` and `_prior_threes_att_pm`; target_i = pred_pts_i * team_target / sum(pred_pts).
Usage: replay_nba_sim_anchor.py <engine_inputs_root> <out.pkl> [date ...]   (low priority; ~12 s per game)
"""
from __future__ import annotations
import pickle, sys
from pathlib import Path
import numpy as np

ITERS, N_CAL, GAIN, N_EVAL = 4, 30, 0.8, 100
import os
NORM = os.environ.get('ANCHOR_NORM','1')=='1'
V2 = os.environ.get('ANCHOR_V2','0')=='1'  # v2 = team total held fixed (pre-registered 2026-12-24)


def _means(eng, inputs, n, seed):
    rng = np.random.default_rng(seed); acc = {}; tot = []
    for _ in range(n):
        hb, ab, hq, aq = eng.simulate_pbp_game_boxscore(rng=rng, **dict(inputs), state=None)
        tot.append((sum(hq), sum(aq)))
        for side, b in (("h", hb), ("a", ab)):
            for r in b["players"]:
                acc.setdefault((side, r["player_name"]), []).append((r["pts"], r["min"]))
    return {k: (float(np.mean([x[0] for x in v])), float(np.mean([x[1] for x in v]))) for k, v in acc.items()}, np.mean(tot, axis=0)


def anchor(eng, inputs):
    inp = dict(inputs)
    for key in ("home_players", "away_players"):
        inp[key] = inp[key].copy()
    orig = (float(inputs["target_home_points"]), float(inputs["target_away_points"]))
    for _ in range(ITERS):
        m, _t = _means(eng, inp, N_CAL, 11)
        if V2:  # hold the team total: rescale the engine target by original / simulated team points
            inp["target_home_points"] = float(inp["target_home_points"]) * orig[0] / max(float(_t[0]), 1.0)
            inp["target_away_points"] = float(inp["target_away_points"]) * orig[1] / max(float(_t[1]), 1.0)
        for side, key, tk in (("h", "home_players", "target_home_points"), ("a", "away_players", "target_away_points")):
            df = inp[key]; pred = df["pred_pts"].to_numpy(float)
            tgt = pred * float(inp[tk]) / max(pred.sum(), 1e-9)
            f = np.ones(len(df))
            for i, n in enumerate(df["player_name"]):
                sp, mn = m.get((side, n), (0.0, 0.0))
                if mn >= 8 and sp > 0.5:
                    f[i] = np.clip((tgt[i] / sp) ** GAIN, 0.5, 2.0)
            if NORM:  # keep the minutes-weighted mean multiplier at 1 so team shot volume is not inflated or cut
                w = df["_sim_min"].to_numpy(float); f = f / max(float((f * w).sum() / max(w.sum(), 1e-9)), 1e-9)
            for col in ("_prior_fga_pm", "_prior_threes_att_pm"):
                df[col] = df[col].to_numpy(float) * f
    return inp


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    from syndicate.features.nba import live_resim as lr
    from syndicate.features.shared.basketball_props_smart_sim import _engine_for_league_local
    dates = sys.argv[3:] or sorted(p.name for p in root.iterdir() if p.is_dir())
    res = pickle.load(out.open("rb")) if out.exists() else {}
    for d in dates:
        for pk in sorted((root / d).glob("*.pkl")):
            key = (d, pk.stem)
            if key in res:
                continue
            doc = pickle.load(pk.open("rb")); inputs = lr.decode_inputs(doc["kwargs"])
            eng = _engine_for_league_local("nba", lr.league_params_overrides_of(inputs))
            a, ta = _means(eng, inputs, N_EVAL, 5)
            c_in = anchor(eng, inputs)
            c, tc = _means(eng, c_in, N_EVAL, 5)
            pred = {}
            for side, k in (("h", "home_players"), ("a", "away_players")):
                for n, p in zip(inputs[k]["player_name"], inputs[k]["pred_pts"]):
                    pred[(side, n)] = float(p)
            res[key] = dict(A=a, C=c, totA=ta, totC=tc, pred=pred, tgt=(inputs["target_home_points"], inputs["target_away_points"]))
            pickle.dump(res, out.open("wb")); print(key, flush=True)


if __name__ == "__main__":
    main()
