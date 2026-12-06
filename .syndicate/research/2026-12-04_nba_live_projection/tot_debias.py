"""READ-ONLY: if the sim's REMAINING points are scaled by r (pace bias fix), does the sim total carry information
beyond the market (optimal w > 0)? Main + alt totals, fit 11-17..11-26 for r and w per phase, score 11-27..12-02."""
import json, math, collections, sys
sys.path.insert(0, "/home/amyn/Syndicate")
from syndicate.features.nba import live_projection as lp
from statistics import NormalDist
N = NormalDist(); O = "/mnt/c/tmp/oversight_nba_live/"
c = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(c(p)) + (1 - y) * math.log(1 - c(p)))
main, rows = {}, []
for line in open(O + "states.jsonl"):
    s = json.loads(line)
    if not s["m"].startswith("totals") or s.get("tm") is None or s.get("hs") is None: continue
    k = (s["ev"], int(s["prog"] * 48))
    if s["m"] == "totals": main[k] = (s["line"], s["pf"])
    rows.append((k, s["prog"], s["line"], s["tm"] - s["hs"] - s["as"], s["hs"] + s["as"], s["fh"] + s["fa"], s["date"], s["ev"], s["pf"]))
PH = lambda p: 0 if p < .35 else 1 if p < .70 else 2 if p < .90 else 3
data = [(main[k], p, L, rem, sc, fin, d, ev, pf) for k, p, L, rem, sc, fin, d, ev, pf in rows if k in main and fin != L]
print("rows", len(data))
def score(sub, r, w):
    t = 0
    for (ml, mf), p, L, rem, sc, fin, d, ev, pf in sub:
        sd = lp.sd_for("total", p); mm = ml + sd * N.inv_cdf(c(mf)); mu = mm + w * (sc + r * rem - mm)
        t += ll(1 - N.cdf((L - mu) / sd), 1.0 if fin > L else 0.0) - ll(pf, 1.0 if fin > L else 0.0)
    return t / len(sub)
for ph in range(4):
    tr = [x for x in data if PH(x[1]) == ph and x[6] <= "2026-11-26"][::3]
    te = [x for x in data if PH(x[1]) == ph and x[6] > "2026-11-26"]
    best = min((score(tr, r, w), r, w) for r in (0.75, 0.80, 0.85, 0.90, 0.95, 1.0) for w in (0, .1, .2, .3, .4))
    print(f"phase {ph}: train best r={best[1]} w={best[2]} LL-fair={best[0]:+.4f} | test at best {score(te, best[1], best[2]):+.4f} "
          f"vs current table (r=1, w={lp.W_TABLE['total'][ph]}) {score(te, 1.0, lp.W_TABLE['total'][ph]):+.4f}  n_test={len(te)}")
