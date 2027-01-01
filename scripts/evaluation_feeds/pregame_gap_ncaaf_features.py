"""Is our NCAAF number systematically off on weak-schedule teams or teams with blowout wins? And does our gap to the market carry any information?
Usage: pregame_gap_ncaaf_features.py WORKDIR FRAMES_JSON OUT_TXT   (frames from pregame_gap_ncaaf_adapter.py)
Features for home minus away, from finals strictly BEFORE the game date: average margin, share of games won by 21+, schedule strength (mean of opponents' average margin at that date, FBS games only)."""
import sys, json, gzip, datetime as dt, random, statistics, collections, math
W, FR, OUT = sys.argv[1:4]
G = json.load(gzip.open(f"{W}/games_2026.json.gz")) + json.load(gzip.open(f"{W}/games_post.json.gz"))
G = [g for g in G if g.get("homePoints") is not None and g.get("homeClassification") == "fbs" and g.get("awayClassification") == "fbs"]
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
for g in G: g["t"] = ep(g["startDate"])
G.sort(key=lambda g: g["t"])
def feats(team, T):
    prior = [g for g in G if g["t"] < T - 3600 * 6 and team in (g["homeTeam"], g["awayTeam"])]
    if len(prior) < 3: return None
    ms = []; opp = []
    for g in prior:
        m = g["homePoints"] - g["awayPoints"]; h = g["homeTeam"] == team; ms.append(m if h else -m); opp.append(g["awayTeam"] if h else g["homeTeam"])
    def avgm(t):
        r = [(g["homePoints"] - g["awayPoints"]) * (1 if g["homeTeam"] == t else -1) for g in G if g["t"] < T - 3600 * 6 and t in (g["homeTeam"], g["awayTeam"])]
        return statistics.mean(r) if r else 0.0
    return dict(avgm=statistics.mean(ms), blow=sum(1 for x in ms if x >= 21) / len(ms), sos=statistics.mean(avgm(o) for o in opp))
fr = json.load(open(FR))["frames"]
def cons(f, view="pub"):
    s = f["snap"].get(view) or {}
    ls = [v["spread"][0] for b, v in s.items() if v.get("spread")]; ts = [v["total"][0] for b, v in s.items() if v.get("total")]
    return (statistics.median(ls) if len(ls) >= 3 else None, statistics.median(ts) if len(ts) >= 3 else None)
rows = []
for f in fr:
    if f["group"] != "regular": continue
    l, t = cons(f); fh, fa = feats(f["home"], f["kick"]), feats(f["away"], f["kick"])
    if l is None or not fh or not fa: continue
    rows.append(dict(gap=f["model_margin"] + l, res_ours=f["margin"] - f["model_margin"], res_mkt=f["margin"] + l, tgap=(f["model_total"] - t) if t is not None else None, tres_ours=f["total"] - f["model_total"], tres_mkt=(f["total"] - t) if t is not None else None,
                     d_avgm=fh["avgm"] - fa["avgm"], d_blow=fh["blow"] - fa["blow"], d_sos=fh["sos"] - fa["sos"], s_sos=fh["sos"] + fa["sos"], s_avgm=fh["avgm"] + fa["avgm"], s_blow=fh["blow"] + fa["blow"]))
def slope(x, y):
    mx, my = statistics.mean(x), statistics.mean(y); sxx = sum((a - mx) ** 2 for a in x)
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx if sxx else 0.0
def corr(x, y):
    try: return statistics.correlation(x, y)
    except Exception: return float("nan")
def ci(x, y, n=2000):
    r = random.Random(20270101); m = len(x); xs = []
    for _ in range(n):
        ix = [r.randrange(m) for _ in range(m)]; xs.append(slope([x[i] for i in ix], [y[i] for i in ix]))
    xs.sort(); return xs[int(.05 * n)], xs[int(.95 * n)]
out = []; P = out.append
P(f"NCAAF 2026 regular season, {len(rows)} games with a published pre-kick projection, a consensus line (price when we published) and prior-game features.")
x = [r["gap"] for r in rows]
P("\n== Does our gap to the market tell us anything? slope of (actual - market) on (ours - market); 1.0 = we are right, 0 = the gap is noise ==")
for nm, xs, ys in (("margin", x, [r["res_mkt"] for r in rows]), ("total", [r["tgap"] for r in rows if r["tgap"] is not None], [r["tres_mkt"] for r in rows if r["tgap"] is not None])):
    lo, hi = ci(xs, ys); P(f"  {nm}: n {len(xs)}  slope {slope(xs, ys):+.2f} [90% {lo:+.2f}, {hi:+.2f}]  corr {corr(xs, ys):+.2f}")
P("\n== Residuals against features (slope per 1 unit of feature; 90% range). Counted tries: 2 residuals x 6 features x margin = 12, plus total 4. ==")
for nm, key in (("home minus away average margin so far", "d_avgm"), ("home minus away share of 21+ wins", "d_blow"), ("home minus away schedule strength", "d_sos")):
    for rn, rk in (("our miss (actual - ours)", "res_ours"), ("market miss (actual - line)", "res_mkt")):
        xs = [r[key] for r in rows]; ys = [r[rk] for r in rows]; lo, hi = ci(xs, ys); P(f"  {nm:40s} | {rn:26s} slope {slope(xs, ys):+.3f} [{lo:+.3f}, {hi:+.3f}] corr {corr(xs, ys):+.2f}")
rt = [r for r in rows if r["tgap"] is not None]
for nm, key in (("sum of both teams' average margin", "s_avgm"), ("sum of both teams' share of 21+ wins", "s_blow"), ("sum of both teams' schedule strength", "s_sos")):
    for rn, rk in (("our total miss", "tres_ours"), ("market total miss", "tres_mkt")):
        xs = [r[key] for r in rt]; ys = [r[rk] for r in rt]; lo, hi = ci(xs, ys); P(f"  {nm:40s} | {rn:26s} slope {slope(xs, ys):+.3f} [{lo:+.3f}, {hi:+.3f}] corr {corr(xs, ys):+.2f}")
P("\n== Where our numbers sit relative to the market by type of game ==")
for nm, f in (("home team weaker schedule (home SoS < away SoS by 3+)", lambda r: r["d_sos"] <= -3), ("home team stronger schedule by 3+", lambda r: r["d_sos"] >= 3), ("either team 40%+ of games won by 21+ (both sum >= .8)", lambda r: r["s_blow"] >= .8)):
    v = [r for r in rows if f(r)]
    if len(v) >= 10: P(f"  {nm}: {len(v)} games; our mean gap to the market {statistics.mean(r['gap'] for r in v):+.2f}; our miss {statistics.mean(abs(r['res_ours']) for r in v):.2f} vs market miss {statistics.mean(abs(r['res_mkt']) for r in v):.2f}")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
