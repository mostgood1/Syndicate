"""Why NBA best-price EV fell from 12-03 (read-only). nice -n 19 python3 cs_ev_drop.py <data root>"""
import json, glob, sys, statistics, collections
sys.path.insert(0, '/home/amyn/Syndicate')
from syndicate.features.shared import cheat_sheets as cs
root = sys.argv[1]
for f in sorted(glob.glob(f"{root}/cheatsheets/nba/2026-1[12]-*.json")):
    day = f.rsplit('/', 1)[1][:10]
    if f.count('.') != 1 or day < "2026-11-25":
        continue
    d = json.load(open(f)); rows = d["rows"]
    idx = sorted(cs.primary_lines(rows, rules=cs.sheet_rules(d)))
    ev, best, fm, nb, ev_by_book, gap = [], collections.Counter(), collections.Counter(), [], collections.defaultdict(list), []
    for i in idx:
        r = rows[i]; c = r.get("check") or {}
        if c.get("verdict") == "one_sided_fair" or not isinstance(c.get("ev_market"), (int, float)):
            continue
        ev.append(c["ev_market"]); best[c.get("book")] += 1; fm[r.get("fair_method")] += 1; nb.append(len(r.get("book_prices") or {}))
        p = c.get("p_market")
        for b, pr in (r.get("book_prices") or {}).items():
            e = cs.ev_pct(p, pr)
            if e is not None: ev_by_book[b].append(e)
        # hold: implied of the two sides at the best book isn't here; use best price implied - fair
        imp = cs.implied_from_price(c.get("price"))
        if imp and p: gap.append(100 * (p - imp))
    n = len(ev)
    top = ", ".join(f"{b}:{100*k/n:.0f}%" for b, k in best.most_common(4))
    bb = ", ".join(f"{b}:{statistics.median(v):+.1f}" for b, v in sorted(ev_by_book.items(), key=lambda kv: -len(kv[1]))[:6])
    print(f"{day} n={n:3d} medEV={statistics.median(ev):+.2f} ev>=2:{sum(e>=2 for e in ev):3d} books={statistics.median(nb)} best[{top}] fair[{', '.join(f'{k}:{v}' for k,v in fm.most_common(2))}] perbook medEV[{bb}] gen={d.get('generated_at','')[11:16]}")
