"""Measure `SYNDICATE_NCAAF_TOTAL_TARGET` on saved games: landing, and what it does to margin and win chance.

    SYNDICATE_CALIBRATION_PROFILE_DIR=<dir> PYTHONPATH=. python scripts/ncaaf_total_target_measure.py \
        --games G.json --blend B.json --truth DIR --out out.json [--flat 2.3]
Each game runs three ways with the same ratings and seeds: off, flat, own."""
from __future__ import annotations

import argparse, gzip, json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=Path, required=True)
    ap.add_argument("--blend", type=Path, required=True)
    ap.add_argument("--truth", type=Path, required=True, help="dir with games_<Y>.json.gz")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--flat", type=float, default=2.3)
    ap.add_argument("--seeds", type=int, default=300)
    ap.add_argument("--seed-offset", type=int, default=0, help="EVEN number added to every sim seed (noise check)")
    ap.add_argument("--modes", default="off,flat,own")
    a = ap.parse_args()
    import dataclasses
    import scripts.generate_smartsim2_ncaaf_projections as gen
    if a.seed_offset:
        _sim = gen.simulate_game
        gen.simulate_game = lambda inp, **kw: _sim(dataclasses.replace(inp, seed=inp.seed + a.seed_offset), **kw)
    from syndicate.features.ncaaf import total_target as tt

    blend = json.loads(a.blend.read_text())["weeks"]
    allg = []
    for y in (2025, 2026):
        allg += json.loads(gzip.open(a.truth / f"games_{y}.json.gz").read())
    games = json.loads(a.games.read_text())
    by_id = {g["id"]: g for g in allg}
    out = {}
    for g in games:
        w = str(g["week"])
        sp = {k: (float(v[0]), float(v[1])) for k, v in blend[w]["teams"].items()}
        means = gen.sp_league_means(sp)
        asof = by_id[g["gid"]]["startDate"][:10] + "T00:00:00"
        table = tt.build_team_table(allg, season=2026, asof_iso=asof, norm=gen.norm)
        goal = tt.own_target(table, g["home"], g["away"], gen.norm)
        row = {"goal": goal}
        for mode in a.modes.split(","):
            os.environ.pop(tt.MODE_ENV, None)
            if mode != "off":
                os.environ[tt.MODE_ENV] = mode
                os.environ[tt.FLAT_ENV] = str(a.flat)
            p = gen.build_projection(season=2026, week=int(w), home_team=g["home"], away_team=g["away"],
                                     game_id=str(g["gid"]), ppa_index={}, rating_source="m", seeds=a.seeds,
                                     sp_index=sp, sp_means=means, neutral_site=bool(g["neutral"]),
                                     total_target_table=table)
            row[mode] = dict(total=p.total_mean, margin=p.margin_mean, hwp=p.home_win_rate)
        out[str(g["gid"])] = row
        print(g["gid"], {k: (round(v["total"], 1), round(v["margin"], 1)) for k, v in row.items() if k != "goal"}, row["goal"], flush=True)
    a.out.write_text(json.dumps(out))


if __name__ == "__main__":
    main()
