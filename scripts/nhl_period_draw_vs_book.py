"""Read-only: model vs de-vigged book period 3-way DRAW (NHL P1-P3) from predictions_<date>.csv period_pmfs (pre-anchor lambdas: reads only, never grades) and tracking/book_quotes. Run on the fleet: python scripts/nhl_period_draw_vs_book.py 2026-12-08 2026-12-09. Betting change: no."""
import json, os, csv, gzip, collections, statistics as st, sys
D = os.path.expanduser("~/syndicate-prod/data/nhl_source")
imp = lambda a: 100/(a+100) if a > 0 else -a/(-a+100)
res = collections.defaultdict(list)
for date in sys.argv[1:]:
    pred = {}
    for r in csv.DictReader(open(f"{D}/data/processed/predictions_{date}.csv", encoding="utf-8-sig")):
        pp = json.loads(r.get("period_pmfs") or "{}")
        if pp: pred[(r["home"], r["away"])] = pp
    fn = f"{D}/tracking/book_quotes/{date}.jsonl"
    fh = gzip.open(fn + ".gz", "rt") if not os.path.exists(fn) else open(fn)
    last = {}
    for line in fh:
        r = json.loads(line)
        if r.get("market") != "h2h_3_way" or r.get("segment") not in ("p1","p2","p3"): continue
        k = (r["home_team"], r["away_team"], r["segment"], r["bookmaker"], str(r["selection"]).lower())
        if k not in last or r["captured_at"] > last[k]["captured_at"]: last[k] = r
    books = collections.defaultdict(dict)
    for (h,a,seg,bk,sel), r in last.items(): books[(h,a,seg,bk)][sel] = imp(float(r["price"]))
    sels = collections.Counter(s for d in books.values() for s in d)
    for (h,a,seg,bk), d in books.items():
        dr = [v for s,v in d.items() if s in ("draw","tie")]
        if len(d) != 3 or not dr: continue
        pb = dr[0]/sum(d.values())
        pp = (pred.get((h,a)) or {}).get(seg)
        if not pp: continue
        pm = sum(float(v) for k,v in pp["margin"].items() if abs(float(k)) < 0.5)
        res[seg].append((date,h,a,bk,pm,pb))
print("selections seen", dict(sels))
for seg in ("p1","p2","p3"):
    x = res[seg]
    if not x: print(seg,"none"); continue
    g = {(d,h,a) for d,h,a,*_ in x}
    print(seg, "book rows", len(x), "games", len(g), "model draw %.3f" % st.mean(r[4] for r in x), "book draw %.3f" % st.mean(r[5] for r in x), "model-book %+.3f" % st.mean(r[4]-r[5] for r in x))
