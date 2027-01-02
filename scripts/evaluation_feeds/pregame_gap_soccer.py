"""Soccer pregame record from the frozen pre-kickoff builds (soccer_prekickoff_freeze_v1: last build made before kickoff while status was 'pre').
usage: pregame_gap_soccer.py PK_JSON FIN_JSON QUOTES_GLOB OUT_TXT MAP_JSON [LAST_DATE]   (MAP_JSON = odds_events soccer game_id/home/away lines per day; build files name ESPN ids, quotes use odds ids, matched by team name)
Totals graded by the shared grader (our total_mean vs the consensus line). Three-way result (home/draw/away): Brier of our win/draw/loss probabilities
against the no-vig price (when the build froze, and at the close), and flat 1-unit bets on the outcome we rate furthest above the price, at Fanatics first.
Games must be status FULL_TIME (90-minute result); cups with extra time are left out."""
import sys, json, gzip, glob, bisect, os, importlib.util, random, statistics as S, collections, datetime as dt
PK, FIN, QG, OUT, MAPJ = sys.argv[1:6]; LAST = sys.argv[6] if len(sys.argv) > 6 else "9999-99-99"
here = os.path.dirname(os.path.abspath(__file__)); sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); _a = sys.argv; sys.argv = [_a[0]]
G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G); sys.argv = _a; G.NEED = int(os.environ.get("GAP_NEED", 2))   # soccer totals are quoted by fewer books: 2 by default, say so
ep = lambda s: dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
fin = {}
for d in json.load(open(FIN)).values(): fin.update(d)
import re, unicodedata, difflib
def norm(n):
    n = unicodedata.normalize("NFKD", n or "").encode("ascii", "ignore").decode().lower()
    n = re.sub(r"\b(fc|cf|afc|sc|ac|as|ssc|us|1|club|de|calcio|the)\b", " ", n); return re.sub(r"[^a-z0-9 ]", " ", n).split()
def sim(a, b):
    na, nb = norm(a), norm(b)
    if not na or not nb: return 0
    r = difflib.SequenceMatcher(None, " ".join(sorted(na)), " ".join(sorted(nb))).ratio()
    return max(r, 1.0 if set(na) <= set(nb) or set(nb) <= set(na) else 0)
pairs = collections.defaultdict(set)
for day, lines in json.load(open(MAPJ)).items():
    for l in lines:
        if not l: continue
        try: d = json.loads("{" + l + "}")
        except ValueError: continue
        pairs[(d["home_team"], d["away_team"])].add(d["game_id"])
ent = {}; nomap = 0
for p, v in json.load(open(PK)).items():
    if not v: continue
    for m in v["ms"]:
        if not (m.get("frozen") and m.get("kick") and m.get("ph") is not None): continue
        best = max(pairs, key=lambda k: min(sim(m["h"], k[0]), sim(m["a"], k[1])), default=None)
        if best is None or min(sim(m["h"], best[0]), sim(m["a"], best[1])) < .8: nomap += 1; continue
        ent[(v["lg"], m["mid"])] = dict(m, lg=v["lg"], evs=sorted(pairs[best]))
print("frozen entries", len(ent), "no odds-event match", nomap, flush=True)
want = {x for e in ent.values() for x in e["evs"]}
EVQ = collections.defaultdict(lambda: collections.defaultdict(list))
for f in sorted(glob.glob(QG)):
    op = gzip.open if f.endswith(".gz") else open
    for l in op(f, "rt"):
        try: r = json.loads(l)
        except ValueError: continue
        if r.get("event_id") not in want or r.get("segment") != "full" or r.get("market") not in ("h2h", "totals") or r.get("bookmaker") not in G.US: continue
        b = r.get("book_updated_at"); t = min(ep(r["captured_at"]), ep(b)) if b else ep(r["captured_at"])
        EVQ[r["event_id"]][(r["bookmaker"], r["market"], r["selection"]) + ((r.get("line"),) if r["market"] == "totals" else ())].append((t, r.get("line"), float(r["price"])))
for ev in EVQ:
    for v in EVQ[ev].values(): v.sort()
def snap(ev, T):
    out = {}
    for bk in G.US:
        d = {}
        def get(mk, sel):
            L = EVQ[ev].get((bk, mk, sel))
            if not L: return None
            i = bisect.bisect_right([x[0] for x in L], T) - 1
            return L[i] if i >= 0 else None
        best = None   # main line = the line whose latest over and under prices are closest to even
        for (b_, mk_, sel_, *ln) in list(EVQ[ev]):
            if b_ != bk or mk_ != "totals" or sel_ != "over": continue
            L = ln[0]; o, u = EVQ[ev].get((bk, "totals", "over", L)), EVQ[ev].get((bk, "totals", "under", L))
            if not o or not u: continue
            io, iu = bisect.bisect_right([x[0] for x in o], T) - 1, bisect.bisect_right([x[0] for x in u], T) - 1
            if io < 0 or iu < 0 or T - o[io][0] > 24 * 3600 or T - u[iu][0] > 24 * 3600: continue
            sk = abs(G.dec(o[io][2]) - G.dec(u[iu][2]))
            if best is None or sk < best[0]: best = (sk, L, o[io][2], u[iu][2])
        if best: d["total"] = (best[1], best[2], best[3])
        h, dr, a = get("h2h", "home"), get("h2h", "draw"), get("h2h", "away")
        if h and dr and a: d["x3"] = (h[2], dr[2], a[2])
        if d: out[bk] = d
    return out
frames = []; rows = []; skip = collections.Counter()
for (lg, mid), e in ent.items():
    f = fin.get(mid)
    if not f: skip["no final"] += 1; continue
    if f["st"] != "STATUS_FULL_TIME" or f["hs"] in (None, "") : skip["not a 90-minute final"] += 1; continue
    kick = ep(e["kick"]); gen = ep(e["frozen"]); date = e["kick"][:10]
    if date > LAST: skip["after the held-back date"] += 1; continue
    if date < os.environ.get("FIRST_DATE", "0000-00-00"): skip["before the first date"] += 1; continue
    if gen >= kick: skip["frozen at or after kickoff"] += 1; continue
    cand = [x for x in e["evs"] if any(t[0] > kick - 4 * 86400 and t[0] < kick + 3600 for v in EVQ[x].values() for t in v)]
    if not cand: skip["no quotes"] += 1; continue
    e["ev"] = cand[0]
    hs, as_ = int(f["hs"]), int(f["as_"]); pub, close = snap(e["ev"], gen), snap(e["ev"], kick - 60)
    frames.append(dict(sport="soccer", season=2026, game=mid, date=date, week=int(date[5:7]) * 100 + int(date[8:10]), group=lg, gen_at=gen, kick=kick, model_margin=None, model_total=e["tm"], model_pwin_home=None, margin=hs - as_, total=hs + as_, snap={"pub": pub, "close": close}, home=e["h"], away=e["a"]))
    rows.append(dict(lg=lg, date=date, p=(e["ph"], e["pd"], e["pa"]), res=0 if hs > as_ else (1 if hs == as_ else 2), pub=pub, close=close, lead=(kick - gen) / 3600))
out = []; P = out.append
P(f"Soccer pregame record from frozen pre-kickoff builds. {len(ent)} frozen entries; graded {len(frames)} games {min(f['date'] for f in frames)}..{max(f['date'] for f in frames)} ({len(set(r['lg'] for r in rows))} leagues). Skipped: {dict(skip)}")
P(f"Hours between the frozen number and kickoff: min {min(r['lead'] for r in rows):.2f}, median {S.median(r['lead'] for r in rows):.2f}, max {max(r['lead'] for r in rows):.2f}")
frames, late, flags = G.guard(frames, "pub"); P(f"Guard: dropped {late}, flags {flags}")
random.seed(1)
def ci(v, f=S.mean):
    m = sorted(f([random.choice(v) for _ in v]) for _ in range(1000)); return m[50], m[950]
def novig(px):
    ip = [1 / G.dec(p) for p in px]; s = sum(ip); return [x / s for x in ip]
def cons3(snp):
    v = [novig(b["x3"]) for k, b in snp.items() if k in G.US and b.get("x3")]
    return [S.mean(x[i] for x in v) for i in range(3)] if len(v) >= 2 else None
P("\n== Three-way result: Brier (lower is better), ours vs the no-vig price ==")
br = lambda p, r: sum((p[i] - (1 if i == r else 0)) ** 2 for i in range(3))
for view in ("pub", "close"):
    v = [(r, cons3(r[view])) for r in rows]; v = [(r, c) for r, c in v if c]
    d = [br(r["p"], r["res"]) - br(c, r["res"]) for r, c in v]
    P(f"  {view}: {len(v)} games  ours {S.mean(br(r['p'], r['res']) for r, c in v):.4f}  price {S.mean(br(c, r['res']) for r, c in v):.4f}  ours minus price {S.mean(d):+.4f} [{ci(d)[0]:+.4f},{ci(d)[1]:+.4f}]")
    if view == "pub":
        P("  average probabilities (home/draw/away): ours " + "/".join(f"{S.mean(r['p'][i] for r, c in v):.3f}" for i in range(3)) + "  price " + "/".join(f"{S.mean(c[i] for r, c in v):.3f}" for i in range(3)) + "  actual " + "/".join(f"{S.mean(1 if r['res']==i else 0 for r, c in v):.3f}" for i in range(3)))
P("\n== Bets: outcome we rate furthest above the price, Fanatics price when frozen, flat 1 unit ==")
def bets(book):
    b = []
    for r in rows:
        px = (r["pub"].get(book) or {}).get("x3"); c = cons3(r["pub"])
        if not px or not c: continue
        nv = novig(px); gaps = [r["p"][i] - nv[i] for i in range(3)]; i = max(range(3), key=lambda k: gaps[k])
        if gaps[i] <= 0: continue
        b.append(dict(i=i, gap=gaps[i], ret=(G.dec(px[i]) - 1) if r["res"] == i else -1.0, won=r["res"] == i, lg=r["lg"], be=1 / G.dec(px[i]), ours=r["p"][i], mkt=nv[i], date=r["date"]))
    return b
def row(lab, v):
    if len(v) < 10: P(f"  {lab:26s}{len(v):4d} bets, too few"); return
    r = [x["ret"] for x in v]; lo, hi = ci(r)
    P(f"  {lab:26s}{len(v):4d} bets won {sum(x['won'] for x in v):3d} ({100*S.mean(x['won'] for x in v):.0f}%) break-even {100*S.mean(x['be'] for x in v):.0f}% ours {100*S.mean(x['ours'] for x in v):.0f}% price {100*S.mean(x['mkt'] for x in v):.0f}% return {100*S.mean(r):+.1f}% [{100*lo:+.1f},{100*hi:+.1f}]")
n = 0
for book in ("fanatics", "draftkings"):
    B = bets(book); P(f"{book}:"); row("all", B); n += 1
    for lab, sel in (("home", lambda x: x["i"] == 0), ("draw", lambda x: x["i"] == 1), ("away", lambda x: x["i"] == 2), ("gap under 3 points", lambda x: x["gap"] < .03), ("gap 3-6", lambda x: .03 <= x["gap"] < .06), ("gap 6-10", lambda x: .06 <= x["gap"] < .10), ("gap 10+", lambda x: x["gap"] >= .10)):
        row(lab, [x for x in B if sel(x)]); n += 1
B = bets("fanatics")
for lg in sorted({x["lg"] for x in B}): row("league " + lg, [x for x in B if x["lg"] == lg]); n += 1
P("\n== Totals (shared grader; our total_mean vs consensus line) ==")
res = G.grade(frames, 1231, views=("pub", "close")) if frames else None
if res:
    for k, v in res["accuracy"].items():
        d = v["total"]
        if d: P(f"  accuracy {k}: games {d['games']} ours {d['ours']:.2f} line {d['market']:.2f} diff {d['diff']:+.2f} [{d['lo']:+.2f},{d['hi']:+.2f}]")
    for r in res["rows"]:
        if r["market"] == "total" and r["side"] in ("both",) and r["band"] == "all" and r["games"] >= 20 and r.get("book") in (None, "fanatics", "draftkings", "consensus"):
            P(f"  {r.get('view','')} {r.get('book','')} total {r['period']} {r['games']}g {r['wins']}w {100*r['ret']:+.1f}%")
xs, ys = [], []
for f in frames:
    c = G.consensus(f["snap"].get("pub") or {}, "total")
    if c is not None: xs.append(f["model_total"] - c); ys.append(f["total"] - c)
if len(xs) >= 30:
    sl = lambda ix: (lambda X, Y: sum((a - S.mean(X)) * (b - S.mean(Y)) for a, b in zip(X, Y)) / sum((a - S.mean(X)) ** 2 for a in X))([xs[i] for i in ix], [ys[i] for i in ix])
    idx = list(range(len(xs))); ss = sorted(sl([random.choice(idx) for _ in idx]) for _ in range(1000))
    P(f"  total info slope n {len(xs)} {sl(idx):+.2f} [{ss[50]:+.2f},{ss[950]:+.2f}]; signed ours minus final {S.mean(x + c for x, c in zip(xs, [0]*len(xs))) if False else ''}")
P(f"\nBet splits looked at: {n}. A cell whose range crosses zero is not a finding; a bet that loses more than the vig is not an edge.")
open(OUT, "w").write("\n".join(out) + "\n"); json.dump(frames, open(OUT.replace(".txt", ".frames.json"), "w")); print("\n".join(out))
