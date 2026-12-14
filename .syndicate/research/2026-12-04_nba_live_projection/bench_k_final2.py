"""READ-ONLY: does the bench minutes re-share still help on the FINAL pre-tip sims (the ones the cards refresh would
serve)? Same as bench_k.py, but minutes and ladders from smart_sim_<D>_<H>_<A>.json (written before tip), train map
refit on those (tips 10-21..11-20), test 11-21..12-07. (basketball owner 2026-12-08)"""
import json, math, os, sys, collections, random, statistics as st, csv
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta, datetime, timezone
from pathlib import Path
import unanch_grade_lib as U
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared import smart_sim_tip_freeze as F
from syndicate.features.shared.prop_projections import _norm_name
from bench_k_box import box_minutes

P = Path("/home/amyn/syndicate-prod/data/nba_source/data/processed")
M2S = {m: s for m, (s, _a, _b) in npr.RUNG_GRID.items()}
STATC = {"pts": "PTS", "reb": "REB", "ast": "AST", "threes": "3PM", "stl": "STL", "pra": "PRA"}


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
            continue  # post-tip sim: not what the refresh would serve
        for side in ("home", "away"):
            for p in (d.get("players") or {}).get(side, []) or []:
                if p.get("player_name") and p.get("min_mean") is not None:
                    out[_norm_name(p["player_name"])] = (ds + h, p)
    return out


band = collections.defaultdict(list)
d = date(2026, 10, 21)
while d <= date(2026, 11, 20):
    ds = d.isoformat(); d += timedelta(days=1)
    fp = final_players(ds)
    if not fp:
        continue
    bm = box_minutes(ds)
    for n, (_g, p) in fp.items():
        if bm.get(n, 0) > 0:
            band[int(float(p["min_mean"]) // 2)].append(bm[n])
fmap = {b: st.mean(v) for b, v in band.items() if len(v) >= 30}
keys = sorted(fmap)
for i in range(1, len(keys)):
    fmap[keys[i]] = max(fmap[keys[i]], fmap[keys[i - 1]])
print("train map (final sims):", {2 * b: round(fmap[b], 1) for b in keys}, flush=True)
from syndicate.features.shared.nba_sim_minutes_reshare import k_for as shipped_k


def kfor(s):
    b = int(s // 2)
    if b not in fmap or s <= 0.5:
        return 1.0
    return min(2.0, max(1.0, fmap[b] / s))


def p_over(h, line, k):
    tot = sum(h.values())
    return sum(c for v, c in h.items() if v * k > line) / tot


rows = []
d = date(2026, 11, 21)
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
        blk = (fp[n][1].get("prop_ladders") or {}).get(stat) or {}
        h = npr.ladder_hist(blk.get("ladder")) if blk.get("ladder") else None
        if not h:
            continue
        line = float(r["line"]); v = box[n][STATC[stat]]
        if v == line:
            continue
        s = float(fp[n][1]["min_mean"]); po, pu = U.amer(c["over"]), U.amer(c["under"])
        rows.append({"g": fp[n][0], "stat": stat, "pb": po / (po + pu), "y": 1.0 if v > line else 0.0,
                     "p0": p_over(h, line, 1.0), "pk": p_over(h, line, kfor(s)), "ps": p_over(h, line, shipped_k(s)), "k": kfor(s)})
    print(ds, "rows", len(rows), flush=True)

json.dump(rows, open("/home/amyn/tmp_kot/bench_k_final_rows.json", "w"))
for name, sub in [("ALL", rows)] + [(s_, [r for r in rows if r["stat"] == s_]) for s_ in STATC]:
    if sub:
        print(f"CAL {name:6s} n {len(sub)} hit {st.mean(r['y'] for r in sub):.3f} p final {st.mean(r['p0'] for r in sub):.3f} p reshare {st.mean(r['ps'] for r in sub):.3f} book {st.mean(r['pb'] for r in sub):.3f}", flush=True)
cl = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(cl(p)) + (1 - y) * math.log(1 - cl(p)))
random.seed(7)
for name, sub in [("ALL", rows)] + [(s, [r for r in rows if r["stat"] == s]) for s in STATC]:
    if len(sub) < 200:
        continue
    out = []
    for arm in ("pk", "ps"):
        gs = collections.defaultdict(list)
        for r in sub:
            gs[r["g"]].append(ll(r[arm], r["y"]) - ll(r["p0"], r["y"]))
        ks = list(gs)
        bs = sorted(sum(x for kk in smp for x in gs[kk]) / sum(len(gs[kk]) for kk in smp) for smp in (random.choices(ks, k=len(ks)) for _ in range(500)))
        out.append(f"{arm}-p0 [{bs[12]:+.4f},{bs[487]:+.4f}]")
    print(f"{name:6s} n {len(sub):6d} LL final {st.mean(ll(r['p0'], r['y']) for r in sub):.4f} refit-k {st.mean(ll(r['pk'], r['y']) for r in sub):.4f} "
          f"shipped-k {st.mean(ll(r['ps'], r['y']) for r in sub):.4f} book {st.mean(ll(r['pb'], r['y']) for r in sub):.4f} | " + " ".join(out), flush=True)
