"""READ-ONLY analysis of states.jsonl: where is the NBA live projection wrong?"""
import json, math, random, sys, collections
from statistics import NormalDist
N = NormalDist(); O = "/mnt/c/tmp/oversight_nba_live/"
S = [json.loads(l) for l in open(O + "states.jsonl")]
def ph(p): return "early<.35" if p < .35 else "mid<.70" if p < .70 else "late<.90" if p < .90 else "close"
def outcome(s):
    h, a, m, L = s["fh"], s["fa"], s["m"], s["line"]
    if m == "h2h": return None if h == a else (1.0 if h > a else 0.0)
    if L is None: return None
    v = h + a if m.startswith("totals") else h - a
    return None if v == L else (1.0 if v > L else 0.0)
for s in S: s["y"] = outcome(s); s["ph"] = ph(s["prog"])
S = [s for s in S if s["y"] is not None]
def clip(p): return min(max(p, 1e-4), 1 - 1e-4)
def ll(p, y): p = clip(p); return -(y * math.log(p) + (1 - y) * math.log(1 - p))
def boot(rows, stat, n=400, seed=7):
    g = collections.defaultdict(list)
    for r in rows: g[r["ev"]].append(r)
    keys = list(g); rnd = random.Random(seed); vals = []
    for _ in range(n):
        smp = [r for _ in keys for r in g[keys[rnd.randrange(len(keys))]]]
        vals.append(stat(smp))
    vals.sort(); return vals[int(.025 * n)], vals[int(.975 * n)]
def fit_blend(rows):
    # probit(p) = a*probit(pm_unscaled) + b*probit(pf); grid search for min log loss
    best = None
    for a in [x / 20 for x in range(0, 21)]:
        for b in [x / 20 for x in range(10, 31)]:
            L = sum(ll(N.cdf(a * N.inv_cdf(clip(r["pu"])) + b * N.inv_cdf(clip(r["pf"]))), r["y"]) for r in rows)
            if best is None or L < best[0]: best = (L, a, b)
    return best
for s in S: s["pu"] = s["raw"] if s.get("raw") is not None else s["pm"]
print("states", len(S), "games", len({s["ev"] for s in S}), "dates", len({s["date"] for s in S}))
print("\n== Brier/logloss: model (served) vs fair, and model edge sign hit, by market x phase ==")
fam = lambda s: s["m"]
cells = collections.defaultdict(list)
for s in S: cells[(fam(s), s["ph"])].append(s)
for k in sorted(cells):
    r = cells[k]
    if len({x["ev"] for x in r}) < 15: continue
    dll = lambda rr: sum(ll(x["pm"], x["y"]) - ll(x["pf"], x["y"]) for x in rr) / len(rr)
    ci = boot(r, dll)
    fb = fit_blend(r) if len(r) < 6000 else fit_blend(random.Random(1).sample(r, 6000))
    print(f"{k[0]:12} {k[1]:9} n={len(r):6} g={len({x['ev'] for x in r}):3} LLmodel-LLfair={dll(r):+.4f} [{ci[0]:+.4f},{ci[1]:+.4f}] "
          f"best probit blend a(model)={fb[1]:.2f} b(fair)={fb[2]:.2f}")
print("\n== projected NUMBERS: (final - line) on (model mean - line), main lines; RMSE model vs line ==")
for m, key in (("spreads", "mm"), ("totals", "tm")):
    for p in ("early<.35", "mid<.70", "late<.90", "close"):
        r = [s for s in S if s["m"] == m and s["ph"] == p and s.get(key) is not None]
        if len(r) < 50: continue
        if m == "spreads":
            # ledger frame: home covers when margin > line; line is the margin threshold
            x = [s[key] - s["line"] for s in r]; y = [(s["fh"] - s["fa"]) - s["line"] for s in r]
        else:
            x = [s[key] - s["line"] for s in r]; y = [(s["fh"] + s["fa"]) - s["line"] for s in r]
        mx, my = sum(x) / len(x), sum(y) / len(y)
        sxx = sum((a - mx) ** 2 for a in x); sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
        slope = sxy / sxx if sxx else float("nan")
        rm = math.sqrt(sum((b - a) ** 2 for a, b in zip(x, y)) / len(x)); rl = math.sqrt(sum(b * b for b in y) / len(y))
        def sl(rr):
            xx = [s[key] - s["line"] for s in rr]
            yy = [((s["fh"] - s["fa"]) if m == "spreads" else (s["fh"] + s["fa"])) - s["line"] for s in rr]
            a_, b_ = sum(xx) / len(xx), sum(yy) / len(yy); d = sum((u - a_) ** 2 for u in xx)
            return sum((u - a_) * (v - b_) for u, v in zip(xx, yy)) / d if d else 0
        ci = boot(r, sl)
        print(f"{m:8} {p:9} n={len(r):5} mean(model-line)={mx:+.2f} mean(final-line)={my:+.2f} slope={slope:.2f} [{ci[0]:.2f},{ci[1]:.2f}] "
              f"sd(model-line)={math.sqrt(sxx/len(x)):.2f} RMSE model={rm:.2f} line={rl:.2f}")
print("\n== stale state: scoreboard points not yet in the sim state (sb - state), and its effect ==")
for m in ("spreads", "totals"):
    r = [s for s in S if s["m"] == m and s.get("sbh") is not None and s.get("hs") is not None]
    lag = collections.Counter()
    for s in r:
        d = (s["sbh"] + s["sba"]) - (s["hs"] + s["as"]); lag["0" if d == 0 else "1-3" if d <= 3 else "4+" if d > 3 else "neg"] += 1
    print(m, "rows", len(r), "points behind:", dict(lag))
    for b in ("0", "1-3", "4+"):
        rr = [s for s in r if (lambda d: ("0" if d == 0 else "1-3" if d <= 3 else "4+" if d > 3 else "neg"))((s["sbh"] + s["sba"]) - (s["hs"] + s["as"])) == b]
        if len(rr) < 100: continue
        dl = sum(ll(x["pm"], x["y"]) - ll(x["pf"], x["y"]) for x in rr) / len(rr)
        print(f"   lag {b:4} n={len(rr):5} LLmodel-LLfair={dl:+.4f}")
print("\n== sims_run distribution ==", collections.Counter(s.get("sims") for s in S).most_common(6))
print("== prob_scale ==", collections.Counter((s["m"], s.get("k")) for s in S).most_common(12))
