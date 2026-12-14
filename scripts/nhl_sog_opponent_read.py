"""SOG props: does an opponent shots-allowed + venue factor add signal over the served sim and the market? Read-only."""
import collections, json, math, random, sys, unicodedata
from datetime import datetime, timedelta
sys.path.insert(0, r"C:\tmp\syndicate-sessions\nhl-period-lines")
from syndicate.features.nhl.prop_projections import poisson_p_over
SPLIT = "2026-11-21"
def fold(s): return unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower().replace(".", "").strip()
log = json.load(open(r"C:\tmp\nhl_sog\gamelog.json"))
by_key = collections.defaultdict(list)
for r in log:
    p = fold(r["nm"]).split(" ", 1)
    if len(p) == 2 and r["pos"] != "g": by_key[(p[0][:1], p[1])].append(r)
for v in by_key.values(): v.sort(key=lambda r: r["d"])
# team-game shots for / against, home flag
tg = collections.defaultdict(lambda: {"sf": 0})
for r in log:
    if r["pos"] == "g" or r.get("sog") is None: continue
    tg[(r["gid"], r["team"])]["sf"] += r["sog"]; tg[(r["gid"], r["team"])].update(d=r["d"], opp=r["opp"], team=r["team"])
team_games = collections.defaultdict(list)  # team -> [(d, sf, sa)]
for (gid, t), v in tg.items():
    sa = tg.get((gid, v["opp"]), {}).get("sf")
    if sa is not None: team_games[t].append((v["d"], v["sf"], sa))
def opp_factor(opp, day):
    g = [x for x in team_games.get(opp, []) if x[0] < day]
    allg = [x for t in team_games.values() for x in t if x[0] < day]
    if len(g) < 5 or not allg: return 1.0
    lg = sum(x[2] for x in allg) / len(allg)
    k = 10.0  # shrink toward league with 10 pseudo-games
    return ((sum(x[2] for x in g) + k * lg) / (len(g) + k)) / lg
def inv(line, p):
    lo, hi = 1e-4, 40.0
    if not (1e-9 < p < 1 - 1e-9): return None
    for _ in range(60):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if poisson_p_over(line, m) < p else (lo, m)
    return (lo + hi) / 2
obs = {}; miss = collections.Counter()
for l in open(r"C:\tmp\nhl_sog\graded.jsonl"):
    r = json.loads(l); ev, mkt, pl, seg, side, ln = r["k"].split("|")
    key = (ev, pl, ln)
    if key in obs: continue
    gday = (datetime.strptime(r["ct"], "%Y-%m-%dT%H:%M:%SZ") - timedelta(hours=5)).strftime("%Y-%m-%d")
    t = fold(pl).split(" ", 1)
    if len(t) < 2: miss["name"] += 1; continue
    games = by_key.get((t[0][:1], t[1]), [])
    tn = [g for g in games if g["d"] == gday]
    if len(tn) != 1: miss["no_unique"] += 1; continue
    pid, opp = tn[0]["pid"], tn[0]["opp"]
    prior = [g for g in games if g["pid"] == pid and g["d"] < gday and g.get("sog") is not None and g["toi"] > 0]
    if len(prior) < 5: miss["lt5"] += 1; continue
    ov = side == "over"
    pm = r["mp"] if ov else 1 - r["mp"]; f = r["fp"] if ov else 1 - r["fp"]; y = r["y"] if ov else 1 - r["y"]
    line = float(ln); lam = inv(line, pm); lamf = inv(line, f)
    if lam is None or lamf is None: continue
    l10 = prior[-10:]
    rate = sum(g["sog"] for g in l10) / sum(g["toi"] for g in l10)
    toi5 = sum(g["toi"] for g in prior[-5:]) / 5
    seas = sum(g["sog"] for g in prior) / len(prior)
    of = opp_factor(opp, gday)
    obs[key] = dict(d=r["d"], ev=ev, y=y, fair=f, line=line, served=pm, lam=lam, lamf=lamf, of=of, seas=seas,
                    trend=poisson_p_over(line, max(rate * toi5, 1e-3)),
                    trend_opp=poisson_p_over(line, max(rate * toi5 * of, 1e-3)),
                    season_opp=poisson_p_over(line, max(seas * of, 1e-3)),
                    served_opp=poisson_p_over(line, max(lam * of, 1e-3)),
                    mkt_opp=poisson_p_over(line, max(lamf * of ** 0.5, 1e-3)))
print("matched", len(obs), dict(miss))
def boot(v, fk, n=1000):
    by = collections.defaultdict(list)
    for x in v: by[x["ev"]].append(x)
    gs = list(by); rng = random.Random(7)
    f = lambda s: sum((x[fk]-x["y"])**2-(x["fair"]-x["y"])**2 for x in s)/len(s)
    vals = sorted(f([x for gm in rng.choices(gs, k=len(gs)) for x in by[gm]]) for _ in range(n))
    return f(v), vals[25], vals[974], len(gs)
# does the market already price the opponent? regress log(lamf) residual on log(of)
def slope(v, a, b):
    xs = [math.log(o[a]) for o in v]; ys = [math.log(o[b]) for o in v]; mx = sum(xs)/len(xs); my = sum(ys)/len(ys)
    return sum((x-mx)*(y-my) for x, y in zip(xs, ys)) / sum((x-mx)**2 for x in xs)
for win, sel in (("FIT <11-21", lambda o: o["d"] < SPLIT), ("HELD-OUT >=11-21", lambda o: o["d"] >= SPLIT), ("NEWEST 12-04..12-09", lambda o: o["d"] >= "2026-12-04")):
    v = [o for o in obs.values() if sel(o)]
    print(f"== {win} n={len(v)}  elasticity of lam to opp factor: market {slope(v,'of','lamf'):+.2f}, served {slope(v,'of','lam'):+.2f}")
    # realised: does the opp factor predict the outcome beyond the market? bin by of
    for lo, hi in ((0, 0.95), (0.95, 1.05), (1.05, 9)):
        b = [o for o in v if lo <= o["of"] < hi]
        if b: print(f"   opp factor [{lo},{hi}) n={len(b)} hit-fair {sum(o['y']-o['fair'] for o in b)/len(b)*100:+.2f} pp  served-fair {sum(o['served']-o['fair'] for o in b)/len(b)*100:+.2f} pp")
    for fk in ("served", "served_opp", "trend", "trend_opp", "season_opp", "mkt_opp"):
        b = boot(v, fk); print(f"   {fk:11s} Brier - market {b[0]:+.5f} [{b[1]:+.5f},{b[2]:+.5f}] games {b[3]}")
print("== served/market ratio vs opp factor (all dates)")
v = list(obs.values())
print(" slope log(lam/lamf) on log(of):", round(slope([dict(of=o["of"], r=o["lam"]/o["lamf"]) for o in v], "of", "r"), 3))
for lo, hi in ((0, 0.9), (0.9, 0.97), (0.97, 1.03), (1.03, 1.1), (1.1, 9)):
    b = [o for o in v if lo <= o["of"] < hi]
    if b: print(f"   of [{lo},{hi}) n={len(b)} mean lam/lamf {sum(o['lam']/o['lamf'] for o in b)/len(b):.3f}  mean of {sum(o['of'] for o in b)/len(b):.3f}  realised over - fair {sum(o['y']-o['fair'] for o in b)/len(b)*100:+.2f} pp")
print("== FIT lam' = a * lam * of^e on dates < SPLIT (logloss grid), score held-out")
def ll(v, a, e):
    s = 0.0
    for o in v:
        p = min(max(poisson_p_over(o["line"], max(a * o["lam"] * o["of"] ** e, 1e-3)), 1e-6), 1 - 1e-6)
        s -= o["y"] * math.log(p) + (1 - o["y"]) * math.log(1 - p)
    return s / len(v)
fit = [o for o in obs.values() if o["d"] < SPLIT]; test = [o for o in obs.values() if o["d"] >= SPLIT]
best = min((ll(fit, a / 100, e / 10), a / 100, e / 10) for a in range(94, 121, 2) for e in range(0, 21, 2))
print(" fit:", best)
_ll_ae, A, Eo = best
for o in obs.values(): o["fx"] = poisson_p_over(o["line"], max(A * o["lam"] * o["of"] ** Eo, 1e-3)); o["lvl"] = poisson_p_over(o["line"], max(A * o["lam"], 1e-3))
for nm, sel in (("held-out", lambda o: o["d"] >= SPLIT), ("newest 12-04..", lambda o: o["d"] >= "2026-12-04")):
    v = [o for o in obs.values() if sel(o)]
    for fk in ("served", "lvl", "fx"):
        b = boot(v, fk); print(f"  {nm:14s} {fk:6s} Brier - market {b[0]:+.5f} [{b[1]:+.5f},{b[2]:+.5f}] games {b[3]}")

print("== a fixed 1.0: fit e alone, on served and on the season blend (0.6 sim + 0.4 season avg)")
for o in obs.values(): o["lamb"] = 0.6 * o["lam"] + 0.4 * o["seas"]
def ll2(v, base, e):
    s = 0.0
    for o in v:
        p = min(max(poisson_p_over(o["line"], max(o[base] * o["of"] ** e, 1e-3)), 1e-6), 1 - 1e-6)
        s -= o["y"] * math.log(p) + (1 - o["y"]) * math.log(1 - p)
    return s / len(v)
for base in ("lam", "lamb"):
    e = min((ll2(fit, base, e / 10), e / 10) for e in range(0, 21))[1]
    for o in obs.values():
        o["b0"] = poisson_p_over(o["line"], max(o[base], 1e-3)); o["b1"] = poisson_p_over(o["line"], max(o[base] * o["of"] ** e, 1e-3))
    v = [o for o in obs.values() if o["d"] >= SPLIT]
    b0, b1 = boot(v, "b0"), boot(v, "b1")
    by = collections.defaultdict(list)
    for x in v: by[x["ev"]].append(x)
    gs = list(by); rng = random.Random(11)
    f = lambda S: sum((x["b1"]-x["y"])**2-(x["b0"]-x["y"])**2 for x in S)/len(S)
    vals = sorted(f([x for gm in rng.choices(gs, k=len(gs)) for x in by[gm]]) for _ in range(1000))
    print(f"  base {base}: e={e} held-out Brier-mkt {b0[0]:+.5f} -> {b1[0]:+.5f}; paired diff {f(v):+.5f} [{vals[25]:+.5f},{vals[974]:+.5f}]")
print("== SOG after blend + opp^0.5: level/dispersion by line")
from syndicate.features.nhl.prop_projections import nb_p_over
for o in obs.values(): o["base"] = o["lamb"] * o["of"] ** 0.5; o["pb"] = poisson_p_over(o["line"], max(o["base"], 1e-3))
for nm, sel in (("fit", lambda o: o["d"] < SPLIT), ("held-out", lambda o: o["d"] >= SPLIT)):
    v = [o for o in obs.values() if sel(o)]
    for ln in sorted({o["line"] for o in v}):
        b = [o for o in v if o["line"] == ln]
        if len(b) < 80: continue
        print(f"  {nm:8s} line {ln}: n {len(b)} model {sum(o['pb'] for o in b)/len(b):.3f} fair {sum(o['fair'] for o in b)/len(b):.3f} hit {sum(o['y'] for o in b)/len(b):.3f}")
def ll3(v, a, k):
    s = 0.0
    for o in v:
        lam = max(a * o["base"], 1e-3)
        p = nb_p_over(o["line"], lam, k) if k else poisson_p_over(o["line"], lam)
        p = min(max(p, 1e-6), 1 - 1e-6); s -= o["y"] * math.log(p) + (1 - o["y"]) * math.log(1 - p)
    return s / len(v)
best = min((ll3(fit, a / 100, k), a / 100, k) for a in range(94, 115, 2) for k in (None, 50, 20, 10, 6, 4))
print("  fit level/dispersion:", best)
_ll_ak, A, K = best
for o in obs.values():
    lam = max(A * o["base"], 1e-3); o["ld"] = nb_p_over(o["line"], lam, K) if K else poisson_p_over(o["line"], lam)
v = [o for o in obs.values() if o["d"] >= SPLIT]
b0, b1 = boot(v, "pb"), boot(v, "ld")
by = collections.defaultdict(list)
for x in v: by[x["ev"]].append(x)
gs = list(by); rng = random.Random(11)
f = lambda S: sum((x["ld"]-x["y"])**2-(x["pb"]-x["y"])**2 for x in S)/len(S)
vals = sorted(f([x for gm in rng.choices(gs, k=len(gs)) for x in by[gm]]) for _ in range(1000))
print(f"  held-out Brier-mkt {b0[0]:+.5f} -> {b1[0]:+.5f}; paired {f(v):+.5f} [{vals[25]:+.5f},{vals[974]:+.5f}]")
print("  wider k grid:", min((ll3(fit, a / 100, k), a / 100, k) for a in range(100, 131, 2) for k in (4, 3, 2, 1.5)))
for k in (6, 4, 3):
    for o in obs.values():
        lam = max(1.10 * o["base"], 1e-3); o["lk"] = nb_p_over(o["line"], lam, k)
    print(f"  a 1.10 k {k}: held-out Brier-mkt {boot(v, 'lk')[0]:+.5f}")
bl = min((ll3(fit, a / 100, None), a / 100) for a in range(94, 125, 2))
print("  level-only Poisson fit:", bl)
for o in obs.values(): o["lv"] = poisson_p_over(o["line"], max(bl[1] * o["base"], 1e-3))
f2 = lambda S: sum((x["lv"]-x["y"])**2-(x["pb"]-x["y"])**2 for x in S)/len(S)
vals = sorted(f2([x for gm in rng.choices(gs, k=len(gs)) for x in by[gm]]) for _ in range(1000))
print(f"  level-only held-out Brier-mkt {boot(v, 'lv')[0]:+.5f}; paired {f2(v):+.5f} [{vals[25]:+.5f},{vals[974]:+.5f}]")
