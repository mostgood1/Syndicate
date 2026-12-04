"""READ-ONLY backtest: price every live NBA line from a projected mean = market mean + w(phase)*(sim mean - market mean),
with a fitted Normal width by time left. Fit on 11-17..11-26 (w, sd), score on 11-27..12-02 vs the fair and the served model."""
import json, math, collections, random
from statistics import NormalDist
N = NormalDist(); O = "/mnt/c/tmp/oversight_nba_live/"
S = [json.loads(l) for l in open(O + "states.jsonl")]
c = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(c(p)) + (1 - y) * math.log(1 - c(p)))
PH = lambda p: "early" if p < .35 else "mid" if p < .70 else "late" if p < .90 else "close"
def y_(s):
    h, a, m, L = s["fh"], s["fa"], s["m"], s["line"]
    if L is None: return None
    v = h + a if m.startswith("totals") else h - a
    return None if v == L else (1.0 if v > L else 0.0)
# main line per (event, bucket, family)
main = {}
for s in S:
    if s["m"] in ("spreads", "totals"):
        main[(s["ev"], int(s["prog"] * 48), s["m"])] = s
rows = []
for s in S:
    if s["m"] == "h2h": continue
    fam = "spreads" if s["m"].startswith("spreads") else "totals"
    mm = main.get((s["ev"], int(s["prog"] * 48), fam))
    y = y_(s)
    if mm is None or y is None: continue
    mu_sim = s.get("mm") if fam == "spreads" else s.get("tm")
    if mu_sim is None: continue
    rows.append((s, fam, mm, mu_sim, y))
TRAIN = lambda d: d <= "2026-11-26"
# width: sd of (final - market mean) by family x 12 progress bins, market mean = main line + sd*z(fair) (iterate once)
def fbin(p): return min(int(p * 12), 11)
def final_v(s, fam): return (s["fh"] - s["fa"]) if fam == "spreads" else (s["fh"] + s["fa"])
sd = {}
for fam in ("spreads", "totals"):
    for b in range(12):
        r = [m_ for m_ in main.values() if m_["m"] == fam and fbin(m_["prog"]) == b and TRAIN(m_["date"]) and m_["line"] is not None]
        if len(r) < 30: continue
        sd[(fam, b)] = math.sqrt(sum((final_v(x, fam) - x["line"]) ** 2 for x in r) / len(r))
def mkt_mean(mm, fam):
    s_ = sd.get((fam, fbin(mm["prog"])))
    return None if s_ is None else mm["line"] + s_ * N.inv_cdf(c(mm["pf"]))
def price(s, fam, mm, mu_sim, w, bias=0.0):
    s_ = sd.get((fam, fbin(s["prog"])))
    mk = mkt_mean(mm, fam)
    if s_ is None or mk is None: return None
    mu = mk + w * ((mu_sim - bias) - mk)
    return 1 - N.cdf((s["line"] - mu) / s_)
# fit w per family x phase on TRAIN, on all lines (main+alt), grid
W = [x / 20 for x in range(0, 21)]
best = {}
for fam in ("spreads", "totals"):
    for p in ("early", "mid", "late", "close"):
        r = [t for t in rows if t[1] == fam and PH(t[0]["prog"]) == p and TRAIN(t[0]["date"])]
        r = random.Random(3).sample(r, min(len(r), 20000))
        scores = []
        for w in W:
            tot = 0; n = 0
            for s, f_, mm, mu, y in r:
                q = price(s, f_, mm, mu, w)
                if q is None: continue
                tot += ll(q, y); n += 1
            scores.append((tot / max(n, 1), w))
        best[(fam, p)] = min(scores)[1]
print("fitted w (model weight on the mean) on train 11-17..11-26:", best)
print("sd by bin:", {k: round(v, 1) for k, v in sd.items()})
def boot(rr, n=300):
    g = collections.defaultdict(list)
    for t in rr: g[t[0]].append(t[1])
    ks = list(g); rnd = random.Random(5); v = []
    for _ in range(n):
        tot = cnt = 0
        for _ in ks:
            xs = g[ks[rnd.randrange(len(ks))]]; tot += sum(xs); cnt += len(xs)
        v.append(tot / cnt)
    v.sort(); return v[int(.025 * n)], v[int(.975 * n)]
print("\nTEST 11-27..12-02: mean LL difference vs FAIR (negative = beats the market), game bootstrap")
for mk in ("spreads", "spreads_alt", "totals", "totals_alt"):
    fam = "spreads" if mk.startswith("spreads") else "totals"
    for p in ("early", "mid", "late", "close"):
        r = [t for t in rows if t[0]["m"] == mk and PH(t[0]["prog"]) == p and not TRAIN(t[0]["date"])]
        new, srv, w0 = [], [], []
        for s, f_, mm, mu, y in r:
            q = price(s, f_, mm, mu, best[(fam, p)]); q0 = price(s, f_, mm, mu, 0.0)
            if q is None: continue
            new.append((s["ev"], ll(q, y) - ll(s["pf"], y))); srv.append((s["ev"], ll(s["pm"], y) - ll(s["pf"], y))); w0.append((s["ev"], ll(q0, y) - ll(s["pf"], y)))
        if len({e for e, _ in new}) < 15: continue
        m_ = lambda a: sum(x for _, x in a) / len(a)
        ci = boot(new)
        print(f"{mk:12} {p:6} n={len(new):6} served={m_(srv):+.4f} new(w={best[(fam,p)]:.2f})={m_(new):+.4f} [{ci[0]:+.4f},{ci[1]:+.4f}] market-mean-only(w=0)={m_(w0):+.4f}")
