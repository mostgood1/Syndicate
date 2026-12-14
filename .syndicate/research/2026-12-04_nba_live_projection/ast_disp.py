"""READ-ONLY: is the NBA sim's assist ladder too WIDE? (basketball owner 2026-12-08, the residual overs bias)
Final pre-tip smart_sim ladders, 11-21..12-07, players who played (ESPN box). Per sim-mean band: sim mean (shipped
minutes re-share k applied), actual mean, sim var, the mean squared error around the sim mean, sim P(0) vs real zero
share, and a randomized PIT. Repeated for pts/reb/threes as controls."""
import json, sys, os, random, collections, statistics as st
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
from pathlib import Path
import unanch_grade_lib as U
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared import smart_sim_tip_freeze as F
from syndicate.features.shared.prop_projections import _norm_name
from syndicate.features.shared.nba_sim_minutes_reshare import k_for as shipped_k
from bench_k_box import box_minutes

P = Path("/home/amyn/syndicate-prod/data/nba_source/data/processed")
STATC = {"ast": "AST", "pts": "PTS", "reb": "REB", "threes": "3PM"}
random.seed(11)
rows = []
d = date(2026, int(sys.argv[1]) if len(sys.argv) > 1 else 11, int(sys.argv[2]) if len(sys.argv) > 2 else 21)
end = date(2026, 12, 7)
while d <= end:
    ds = d.isoformat(); d += timedelta(days=1)
    tips = F.schedule_tips(P, ds); bm = box_minutes(ds); box = U.boxes(ds)
    for f in sorted(P.glob(f"smart_sim_{ds}_*.json")):
        try:
            g = json.loads(f.read_text())
        except Exception:
            continue
        h, a = str(g.get("home") or "").upper(), str(g.get("away") or "").upper()
        tip = tips.get((h, a))
        if tip is not None and f.stat().st_mtime >= tip.timestamp():
            continue
        for side in ("home", "away"):
            for p in (g.get("players") or {}).get(side, []) or []:
                n = _norm_name(p.get("player_name") or ""); sm = p.get("min_mean")
                if sm is None or bm.get(n, 0) <= 0 or n not in box:
                    continue
                k = shipped_k(float(sm))
                for stat, col in STATC.items():
                    blk = (p.get("prop_ladders") or {}).get(stat) or {}
                    hst = npr.ladder_hist(blk.get("ladder")) if blk.get("ladder") else None
                    if not hst or col not in box[n]:
                        continue
                    tot = float(sum(hst.values()))
                    pm = {float(v): c / tot for v, c in hst.items()}
                    y = float(box[n][col])
                    mu1 = sum(v * q for v, q in pm.items())
                    var1 = sum(v * v * q for v, q in pm.items()) - mu1 * mu1
                    below = sum(q for v, q in pm.items() if v < y); at = sum(q for v, q in pm.items() if v == y)
                    rows.append({"g": ds + h, "n": n, "stat": stat, "y": y, "mu": mu1 * k, "var": var1 * k * k,
                                 "mu1": mu1, "var1": var1, "p0": pm.get(0.0, 0.0), "k": k, "smin": float(sm), "amin": bm[n],
                                 "pit": below + random.random() * at, "pm": {str(v): q for v, q in pm.items()}})
    print(ds, len(rows), flush=True)
json.dump(rows, open("/home/amyn/tmp_kot/ast_disp_rows.json", "w"))
for stat in STATC:
    sub = [r for r in rows if r["stat"] == stat]
    print(f"== {stat} n {len(sub)}")
    edges = {"ast": [0, 1, 2, 3, 4, 6, 8, 99], "threes": [0, 0.5, 1, 1.5, 2, 3, 99], "reb": [0, 2, 4, 6, 8, 11, 99], "pts": [0, 5, 10, 15, 20, 25, 99]}[stat]
    for lo, hi in zip(edges, edges[1:]):
        b = [r for r in sub if lo <= r["mu"] < hi]
        if len(b) < 30:
            continue
        mse = st.mean((r["y"] - r["mu"]) ** 2 for r in b)
        print(f"  mu [{lo},{hi}) n {len(b):5d} sim mu {st.mean(r['mu'] for r in b):6.2f} act {st.mean(r['y'] for r in b):6.2f} "
              f"sim var {st.mean(r['var'] for r in b):6.2f} mse {mse:6.2f} (ratio {mse / st.mean(r['var'] for r in b):.2f}) "
              f"P0 sim {st.mean(r['p0'] for r in b):.3f} real {st.mean(1.0 if r['y'] == 0 else 0.0 for r in b):.3f}")
    pits = [r["pit"] for r in sub]
    dec = collections.Counter(min(9, int(p * 10)) for p in pits)
    print("  PIT deciles", [round(dec[i] / len(pits), 3) for i in range(10)])
