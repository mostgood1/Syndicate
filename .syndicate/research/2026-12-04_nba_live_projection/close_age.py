"""READ-ONLY, streamed: close-phase (>=90% regulation) projection(w per table) vs fair, by quote age, test dates > 11-26."""
import json, math, sys, collections
sys.path.insert(0, "/home/amyn/Syndicate")
from syndicate.features.nba import live_projection as lp
O = "/mnt/c/tmp/oversight_nba_live/"
c = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(c(p)) + (1 - y) * math.log(1 - c(p)))
main, rows = {}, []
for line in open(O + "states.jsonl"):
    s = json.loads(line)
    if s["prog"] < 0.75 or s["m"] == "h2h": continue
    k = (s["ev"], int(s["prog"] * 48))
    if s["m"] in ("spreads", "totals"): main[k + (s["m"],)] = (s["line"], s["pf"])
    if s["prog"] >= 0.90: rows.append(s)
agg = collections.defaultdict(lambda: [0, 0.0, 0.0, set()])
for s in rows:
    fam = "spreads" if s["m"].startswith("spreads") else "totals"
    mn = main.get((s["ev"], int(s["prog"] * 48), fam))
    if mn is None or s["line"] is None: continue
    f = "margin" if fam == "spreads" else "total"
    pr = lp.project(f, main_line=mn[0], main_fair=mn[1], sim_mean=s["mm"] if f == "margin" else s["tm"], prog=s["prog"])
    if pr is None: continue
    v = (s["fh"] - s["fa"]) if f == "margin" else (s["fh"] + s["fa"])
    if v == s["line"]: continue
    y = 1.0 if v > s["line"] else 0.0
    p = lp.prob_over(s["line"], pr)
    age = s.get("age")
    ab = "na" if age is None else "<=30" if age <= 30 else "<=120" if age <= 120 else ">120"
    test = "test" if s["date"] > "2026-11-26" else "train"
    for key in ((s["m"], ab, test), (s["m"], "all", test)):
        a = agg[key]; a[0] += 1; a[1] += ll(p, y) - ll(s["pf"], y); a[2] += (abs(p - s["pf"]) >= 0.03); a[3].add(s["ev"])
for k in sorted(agg):
    n, d, big, g = agg[k]
    print(f"{k[0]:12} age {k[1]:6} {k[2]:5} n={n:6} games={len(g):3} LLproj-LLfair={d/n:+.4f} share|gap|>=3pp={big/n:.2f}")
