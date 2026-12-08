"""Value rows (NBA+NHL): hit minus fair by shown-EV band and by books quoting -- winner's-curse check (read-only)."""
import json, glob, sys, collections, math
sys.path.insert(0, '/home/amyn/Syndicate')
from syndicate.features.shared import cheat_sheets as cs
root = sys.argv[1]
by = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])   # n, hits, sum p, sum p(1-p)
for sport in ("nba", "nhl"):
    for f in sorted(glob.glob(f"{root}/cheatsheets/{sport}/2026-*.json")):
        if f.count('.') != 1: continue
        try: rec = json.load(open(f[:-5] + ".reconciled.json"))
        except Exception: continue
        d = json.load(open(f)); rows = d["rows"]; props = rec.get("props") or {}
        for i in cs.sections(rows, rules=cs.sheet_rules(d)).get("value") or []:
            r = rows[i]; c = r.get("check") or {}
            g = props.get(cs.prop_result_key(r)) or {}
            y, p, ev = g.get("y"), c.get("p_market"), c.get("ev_market")
            if y not in (0, 1, 0.0, 1.0) or not isinstance(p, (int, float)) or not isinstance(ev, (int, float)): continue
            nb = len(r.get("book_prices") or {})
            prices = [cs.implied_from_price(v) for v in (r.get("book_prices") or {}).values() if cs.implied_from_price(v)]
            spread = 100 * (max(prices) - min(prices)) if len(prices) > 1 else 0
            keys = [f"{sport} ALL", f"{sport} ev {'2-3' if ev < 3 else '3-5' if ev < 5 else '5-10'}",
                    f"{sport} books {'<=4' if nb <= 4 else '5-6' if nb <= 6 else '7+'}",
                    f"{sport} price spread {'<4pp' if spread < 4 else '4-8pp' if spread < 8 else '8pp+'}"]
            for k in keys:
                a = by[k]; a[0] += 1; a[1] += y; a[2] += p; a[3] += p * (1 - p)
for k in sorted(by):
    n, h, sp, var = by[k]
    print(f"{k:28s} n={n:4d} hit {100*h/n:5.1f}% fair {100*sp/n:5.1f}% gap {100*(h-sp)/n:+5.1f} pts z {(h-sp)/math.sqrt(var):+.2f}")
