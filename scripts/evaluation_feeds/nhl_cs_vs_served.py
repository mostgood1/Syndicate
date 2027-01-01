"""NHL: cheat-sheet stamped projection vs the served prediction file, same games.
usage: nhl_cs_vs_served.py CS_JSON PREDDIR OUT_TXT   (PREDDIR/<date>.csv = first 38 columns of predictions_<date>.csv)"""
import sys, json, csv, glob, os, datetime as dt, statistics as S
CS, PD, OUT = sys.argv[1:4]
c = json.load(open(CS)); cs = {}
for d, v in c.items():
    for r in v.get("rows", []):
        e = cs.setdefault(r["ev"], dict(home=r["home"], away=r["away"], commence=r["commence"], mm=None, tm=None))
        if r["market"] == "totals": e["tm"] = r["proj"]
        elif r["market"] == "spreads": e["mm"] = r["proj"] if r["proj_side"] == r["home"] else -r["proj"]
pred = {}
for p in glob.glob(os.path.join(PD, "20*.csv")):
    for r in csv.DictReader(open(p)):
        if r.get("home"): pred[(r["date"], r["home"], r["away"])] = r
out = []; P = out.append; dm = []; dtt = []; dml = []; n = 0
for e in cs.values():
    t = dt.datetime.strptime(e["commence"], "%Y-%m-%dT%H:%M:%SZ")
    for dd in ((t - dt.timedelta(hours=6)).strftime("%Y-%m-%d"), t.strftime("%Y-%m-%d")):
        r = pred.get((dd, e["home"], e["away"]))
        if r: break
    if not r: continue
    n += 1
    try:
        if e["mm"] is not None: dm.append(e["mm"] - float(r["model_spread"]))
        if e["tm"] is not None: dtt.append(e["tm"] - float(r["model_total"]))
        if r.get("p_home_ml_raw"): dml.append(float(r["p_home_ml"]) - float(r["p_home_ml_raw"]))
    except ValueError: pass
P(f"cheat-sheet events {len(cs)}, matched to a served prediction row {n}")
for nm, v in (("margin (goals, home view) cheat sheet minus served model_spread", dm), ("total cheat sheet minus served model_total", dtt)):
    if v: P(f"  {nm}: {len(v)} games, mean {S.mean(v):+.3f}, mean abs {S.mean(abs(x) for x in v):.3f}, differ by 0.1+ in {sum(abs(x)>=0.1 for x in v)}, by 0.5+ in {sum(abs(x)>=0.5 for x in v)}")
if dml: P(f"  served win prob minus raw win prob (anchor effect): {len(dml)} rows, mean {S.mean(dml):+.4f}, mean abs {S.mean(abs(x) for x in dml):.4f}, max abs {max(abs(x) for x in dml):.3f}")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
