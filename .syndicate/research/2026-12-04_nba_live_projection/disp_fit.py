"""READ-ONLY: refit the NBA prop ladder WIDTH (nba_prop_calibration sd_scale, 1.25 since the 2025-26 fit) on this
season. Served ladders are already dilated by k_old; we re-dilate them by s = k_new / k_old with the production
scale_values (mean kept, floor at 0, integer rebalance), then apply the shipped minutes re-share k, and grade P(over)
on pregame book lines (ESPN boxes). Fit s per stat on tips 10-21..11-20, test 11-21..12-07, CI by game bootstrap.
(basketball owner 2026-12-08, the residual assists overs bias)"""
import json, math, os, sys, collections, random, statistics as st
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
from pathlib import Path
import unanch_grade_lib as U
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared import smart_sim_tip_freeze as F
from syndicate.features.shared.prop_projections import _norm_name
from syndicate.features.shared.nba_sim_minutes_reshare import k_for as shipped_k
from syndicate.features.shared.nba_prop_calibration import scale_values

P = Path("/home/amyn/syndicate-prod/data/nba_source/data/processed")
M2S = {m: s for m, (s, _a, _b) in npr.RUNG_GRID.items()}
STATC = {"pts": "PTS", "reb": "REB", "ast": "AST", "threes": "3PM", "pra": "PRA"}
GRID = [round(0.60 + 0.05 * i, 2) for i in range(11)]  # 0.60 .. 1.10


def final_players(ds):
    tips = F.schedule_tips(P, ds); out = {}
    for f in sorted(P.glob(f"smart_sim_{ds}_*.json")):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        h, a = str(d.get("home") or "").upper(), str(d.get("away") or "").upper()
        tip = tips.get((h, a))
        if tip is not None and f.stat().st_mtime >= tip.timestamp():
            continue
        for side in ("home", "away"):
            for p in (d.get("players") or {}).get(side, []) or []:
                if p.get("player_name") and p.get("min_mean") is not None:
                    out[_norm_name(p["player_name"])] = (ds + h, p)
    return out


def vals_of(blk):
    out = []
    for v, c in (blk.get("distribution") or {}).items():
        out.extend([int(float(v))] * int(c))
    return out


rows = []
d = date(2026, 10, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    fp = final_players(ds)
    if not fp:
        continue
    box = U.boxes(ds)
    for r in U.book_rows(ds):
        stat = M2S.get(r["market"]); n = _norm_name(r["player_name"]); c = r["consensus"]
        if stat not in STATC or n not in fp or n not in box or "over" not in c or "under" not in c:
            continue
        p = fp[n][1]
        vals = vals_of((p.get("prop_ladders") or {}).get(stat) or {})
        if len(vals) < 50 or STATC[stat] not in box[n]:
            continue
        line = float(r["line"]); v = box[n][STATC[stat]]
        if v == line:
            continue
        k = shipped_k(float(p["min_mean"]))
        po, pu = U.amer(c["over"]), U.amer(c["under"])
        ps = {}
        for s in GRID:
            vv = scale_values(vals, s) if s != 1.0 else vals
            ps[s] = sum(1 for x in vv if x * k > line) / len(vv)
        rows.append({"g": fp[n][0], "ds": ds, "stat": stat, "line": line, "y": 1.0 if v > line else 0.0,
                     "pb": po / (po + pu), "ps": ps})
    print(ds, len(rows), flush=True)

cl = lambda p: min(max(p, 0.005), 0.995)   # 100-draw ladders: never a hard 0/1
ll = lambda p, y: -(y * math.log(cl(p)) + (1 - y) * math.log(1 - cl(p)))
train = [r for r in rows if r["ds"] <= "2026-11-20"]; test = [r for r in rows if r["ds"] >= "2026-11-21"]
print("rows train", len(train), "test", len(test))
random.seed(5)
for stat in STATC:
    tr = [r for r in train if r["stat"] == stat]; te = [r for r in test if r["stat"] == stat]
    if len(tr) < 200 or len(te) < 200:
        continue
    trll = {s: st.mean(ll(r["ps"][s], r["y"]) for r in tr) for s in GRID}
    sb = min(GRID, key=lambda s: trll[s])
    gs = collections.defaultdict(list)
    for r in te:
        gs[r["g"]].append(ll(r["ps"][sb], r["y"]) - ll(r["ps"][1.0], r["y"]))
    ks = list(gs)
    bs = sorted(sum(x for kk in smp for x in gs[kk]) / sum(len(gs[kk]) for kk in smp) for smp in (random.choices(ks, k=len(ks)) for _ in range(500)))
    print(f"{stat:6s} train n {len(tr)} LL by s " + " ".join(f"{s}:{trll[s]:.4f}" for s in GRID))
    print(f"       best s {sb} (k_new = {1.25 * sb:.3f} if k_old 1.25) | test n {len(te)} LL s=1 {st.mean(ll(r['ps'][1.0], r['y']) for r in te):.4f} "
          f"s={sb} {st.mean(ll(r['ps'][sb], r['y']) for r in te):.4f} book {st.mean(ll(r['pb'], r['y']) for r in te):.4f} diff CI95 [{bs[12]:+.4f},{bs[487]:+.4f}]")
    print(f"       test mean P(over) s=1 {st.mean(r['ps'][1.0] for r in te):.3f} s={sb} {st.mean(r['ps'][sb] for r in te):.3f} hit {st.mean(r['y'] for r in te):.3f} book {st.mean(r['pb'] for r in te):.3f}")
    tell = {s: st.mean(ll(r["ps"][s], r["y"]) for r in te) for s in GRID}
    print("       test LL by s " + " ".join(f"{s}:{tell[s]:.4f}" for s in GRID), flush=True)
json.dump(rows, open("/home/amyn/tmp_kot/disp_fit_rows.json", "w"))
