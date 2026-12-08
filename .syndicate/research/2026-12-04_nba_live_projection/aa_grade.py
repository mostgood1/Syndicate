"""AA forward grade (pre-registered 12-04): frozen live_projection tables, NO refit, games 2026-12-04..2026-12-07 ledger.
PASS iff every cell (market x phase) with >= 15 games has mean(proj LL - served LL) < 0 AND the game-bootstrap 95% CI
upper bound of mean(proj LL - fair LL) <= +0.01."""
import json, math, collections, random, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # the repo root of this checkout
from syndicate.features.nba import live_projection as lp
O = str(Path(__file__).resolve().parent) + "/"
S = [json.loads(l) for l in open(O + "states_aa.jsonl")]
END = sys.argv[1] if len(sys.argv) > 1 else "2026-12-07"
S = [s for s in S if "2026-12-04" <= (s.get("date") or "") <= END]
c = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(c(p)) + (1 - y) * math.log(1 - c(p)))
PH = lambda p: "early" if p < .35 else "mid" if p < .70 else "late" if p < .90 else "close"
def y_(s):
    h, a, m, L = s["fh"], s["fa"], s["m"], s["line"]
    if L is None: return None
    v = h + a if m.startswith("totals") else h - a
    return None if v == L else (1.0 if v > L else 0.0)
main = {}
for s in S:
    if s["m"] in ("spreads", "totals"):
        main[(s["ev"], int(s["prog"] * 48), s["m"])] = s
cells = collections.defaultdict(list)
for s in S:
    if s["m"] == "h2h": continue
    fam = "spreads" if s["m"].startswith("spreads") else "totals"
    mm = main.get((s["ev"], int(s["prog"] * 48), fam)); y = y_(s)
    mu = s.get("mm") if fam == "spreads" else s.get("tm")
    if mm is None or y is None or mu is None: continue
    proj = lp.project("margin" if fam == "spreads" else "total", main_line=mm["line"], main_fair=mm["pf"], sim_mean=mu, prog=s["prog"])
    if proj is None: continue
    q = lp.prob_over(s["line"], proj)
    cells[(s["m"], PH(s["prog"]))].append((s["ev"], ll(q, y), ll(s["pm"], y), ll(s["pf"], y), proj["w"]))
def boot(rr, n=1000):
    g = collections.defaultdict(list)
    for e, x in rr: g[e].append(x)
    ks = list(g); rnd = random.Random(7); v = []
    for _ in range(n):
        tot = cnt = 0
        for _ in ks:
            xs = g[ks[rnd.randrange(len(ks))]]; tot += sum(xs); cnt += len(xs)
        v.append(tot / cnt)
    v.sort(); return v[int(.025 * n)], v[int(.975 * n)]
print("dates", sorted({s["date"] for s in S}), "states", len(S), "games", len({s["ev"] for s in S}))
ok_all, graded = True, 0
for mk in ("spreads", "spreads_alt", "totals", "totals_alt"):
    for p in ("early", "mid", "late", "close"):
        r = cells.get((mk, p), [])
        games = len({t[0] for t in r})
        if games < 15:
            print(f"{mk:12} {p:6} games={games} (<15, not gated)"); continue
        graded += 1
        dsrv = sum(t[1] - t[2] for t in r) / len(r); dfair = sum(t[1] - t[3] for t in r) / len(r)
        lo, hi = boot([(t[0], t[1] - t[3]) for t in r])
        ok = dsrv < 0 and hi <= 0.01; ok_all &= ok
        print(f"{mk:12} {p:6} games={games:3} n={len(r):6} w={r[0][4]:.2f} proj-served={dsrv:+.4f} proj-fair={dfair:+.4f} CI[{lo:+.4f},{hi:+.4f}] {'ok' if ok else 'MISS'}")
print("cells graded", graded, "VERDICT", ("NOT READABLE (no cell reaches 15 games)" if not graded else "PASS" if ok_all else "FAIL"))
