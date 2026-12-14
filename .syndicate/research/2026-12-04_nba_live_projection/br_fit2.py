import json, math, random, collections
rows = [r for r in json.load(open("/home/amyn/tmp_kot/blend_rows2.json")) if 0.1 <= r["pb"] <= 0.9]
cur = json.load(open("/home/amyn/syndicate-prod/data/nba_source/data/processed/nba_prop_book_blend.json"))["w"]
lg = lambda p: math.log(min(1 - 1e-4, max(1e-4, p)) / (1 - min(1 - 1e-4, max(1e-4, p))))
sv = lambda r, w: 1 / (1 + math.exp(-(lg(r["pb"]) + w * (lg(r["pm"]) - lg(r["pb"])))))
ll = lambda p, y: -(y * math.log(max(p, 1e-6)) + (1 - y) * math.log(max(1 - p, 1e-6)))
W = [i / 20 for i in range(21)]
random.seed(7)
print("rows kept", len(rows))
for stat in sorted({r["stat"] for r in rows}):
    tr = [r for r in rows if r["stat"] == stat and r["d"] <= "2026-11-20"]
    te = [r for r in rows if r["stat"] == stat and r["d"] > "2026-11-20"]
    sc = {w: sum(ll(sv(r, w), r["y"]) for r in tr) / len(tr) for w in W}; wb = min(sc, key=sc.get)
    t = lambda w: sum(ll(sv(r, w), r["y"]) for r in te) / len(te)
    gs = collections.defaultdict(list)
    for r in te: gs[r["g"]].append(ll(sv(r, wb), r["y"]) - ll(sv(r, 0.0), r["y"]))
    ks = list(gs); bs = sorted(sum(x for k in s for x in gs[k]) / sum(len(gs[k]) for k in s) for s in (random.choices(ks, k=len(ks)) for _ in range(500)))
    print(f"{stat:7s} n {len(tr):6d}/{len(te):6d} w*={wb:.2f} | test book {t(0):.4f} w* {t(wb):.4f} cur(w={cur.get(stat)}) {t(float(cur.get(stat,0))):.4f} | w*-book {t(wb)-t(0):+.5f} CI95 [{bs[12]:+.5f},{bs[487]:+.5f}] g {len(ks)}")
