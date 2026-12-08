"""NBA/NHL Value section graded by the book it was priced at (read-only)."""
import json, glob, sys, collections
sys.path.insert(0, '/home/amyn/Syndicate')
from syndicate.features.shared import cheat_sheets as cs
root = sys.argv[1]
for sport in ("nba", "nhl"):
    agg = collections.defaultdict(lambda: [0, 0, 0.0, set(), 0.0, 0.0])
    for f in sorted(glob.glob(f"{root}/cheatsheets/{sport}/2026-*.json")):
        if f.count('.') != 1: continue
        rf = f[:-5] + ".reconciled.json"
        try: rec = json.load(open(rf))
        except Exception: continue
        d = json.load(open(f)); rows = d["rows"]; props = rec.get("props") or {}
        for i in cs.sections(rows, rules=cs.sheet_rules(d)).get("value") or []:
            r = rows[i]; c = r.get("check") or {}
            res = cs.result_for(c.get("price"), props.get(cs.prop_result_key(r)))
            if not isinstance(res, dict) or res.get("units") is None: continue
            b = c.get("book"); u = float(res["units"])
            for key in (b, "ALL"):
                a = agg[key]; a[0] += 1; a[1] += u > 0; a[2] += u; a[3].add(d["date"]); a[4] += float(c.get("p_market") or 0); a[5] += float(c.get("ev_market") or 0)
    print(sport)
    for b, (n, w, u, days, pm, ev) in sorted(agg.items(), key=lambda kv: -kv[1][0]):
        print(f"  {b:14s} n={n:4d} days={len(days):3d} won {100*w/n:5.1f}% ROI {100*u/n:+6.1f}%  fair {100*pm/n:5.1f}%  shown EV {ev/n:+.1f}%")
