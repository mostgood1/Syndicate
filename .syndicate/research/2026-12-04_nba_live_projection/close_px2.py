"""READ-ONLY, streamed: last-10%-of-regulation NBA lines, projection side vs the BEST executable book price at that moment.
Flat 1-unit bets where |projection - fair| >= 3 pp; price = best across books of each book's latest quote in [rec-90s, rec+5s]."""
import json, gzip, math, sys, collections, datetime as dt, random
sys.path.insert(0, "/home/amyn/Syndicate")
from syndicate.features.nba import live_projection as lp
O = "/mnt/c/tmp/oversight_nba_live/"
Q = "/home/amyn/syndicate-prod/data/nba_source/tracking/book_quotes/"
T = lambda s: dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
main, rows = {}, []
for line in open(O + "states.jsonl"):
    s = json.loads(line)
    if s["prog"] < 0.75 or s["m"] == "h2h": continue
    k = (s["ev"], int(s["prog"] * 48))
    if s["m"] in ("spreads", "totals"): main[k + (s["m"],)] = (s["line"], s["pf"])
    if s["prog"] >= 0.90: rows.append(s)
bets = []
for s in rows:
    fam = "spreads" if s["m"].startswith("spreads") else "totals"
    mn = main.get((s["ev"], int(s["prog"] * 48), fam))
    if mn is None or s["line"] is None: continue
    f = "margin" if fam == "spreads" else "total"
    pr = lp.project(f, main_line=mn[0], main_fair=mn[1], sim_mean=s["mm"] if f == "margin" else s["tm"], prog=s["prog"])
    if pr is None: continue
    p = lp.prob_over(s["line"], pr)
    if abs(p - s["pf"]) < 0.03: continue
    over = p > s["pf"]
    v = (s["fh"] - s["fa"]) if f == "margin" else (s["fh"] + s["fa"])
    if v == s["line"]: continue
    win = (v > s["line"]) == over
    if fam == "totals":
        sel, bl = ("over" if over else "under"), s["line"]
    else:
        sel, bl = ("home", -s["line"]) if over else ("away", s["line"])
    bets.append({"date": s["date"], "ev": s["ev"], "fam": fam, "m": s["m"], "sel": sel, "bl": bl, "t": T(s["rec"]),
                 "p": p if over else 1 - p, "asof": T(s["asof"]) if s.get("asof") else None, "fair": s["pf"] if over else 1 - s["pf"], "win": win})
need = collections.defaultdict(list)
for b in bets: need[(b["date"], b["ev"], b["fam"], b["sel"], b["bl"])].append(b)
evs_by_date = collections.defaultdict(set)
for b in bets: evs_by_date[b["date"]].add(b["ev"])
best = {}
for d in sorted(evs_by_date):
    path = Q + f"{d}.jsonl.gz"
    try:
        fh = gzip.open(path, "rt")
    except FileNotFoundError:
        print("no quotes", d); continue
    evs = evs_by_date[d]
    for line in fh:
        if '"kind":"game"' not in line or '"segment":"full"' not in line: continue
        q = json.loads(line)
        if q.get("event_id") not in evs: continue
        mk = str(q.get("market") or "")
        fam = "spreads" if "spread" in mk else "totals" if "total" in mk else None
        if fam is None or q.get("line") is None or q.get("price") is None: continue
        key = (d, q["event_id"], fam, q.get("selection"), float(q["line"]))
        if key not in need: continue
        tq = T(q.get("book_updated_at") or q["captured_at"]); tc = T(q["captured_at"])
        for b in need[key]:
            if b["asof"] is not None and max(b["t"] - 30, b["asof"]) <= tq <= b["t"] + 5 and tc <= b["t"] + 5:
                slot = best.setdefault(id(b), {})
                prev = slot.get(q["bookmaker"])
                if prev is None or tq >= prev[0]: slot[q["bookmaker"]] = (tq, int(q["price"]))
    fh.close()
    print(d, "done", flush=True)
def dec(a): return 1 + (a / 100 if a > 0 else 100 / -a)
res = collections.defaultdict(list)
for b in bets:
    slot = best.get(id(b))
    if not slot: res[(b["m"], "no_price")].append(None); continue
    px = max(dec(a) for _, a in slot.values())
    pnl = (px - 1) if b["win"] else -1.0
    split = "test" if b["date"] > "2026-11-26" else "train"
    for k in ((b["m"], split), ("ALL", split), ("ALL", "both")):
        res[k].append((b["ev"], pnl, b["p"] * px - 1, b["fair"] * px - 1, px))
for k in sorted(res):
    v = res[k]
    if v and v[0] is None: print(k, "bets without a price:", len(v)); continue
    n = len(v); g = collections.defaultdict(list)
    for e, pnl, *_ in v: g[e].append(pnl)
    ks = list(g); rnd = random.Random(3); bs = []
    for _ in range(1000):
        smp = [x for _ in ks for x in g[ks[rnd.randrange(len(ks))]]]; bs.append(sum(smp) / len(smp))
    bs.sort()
    print(f"{str(k):30} bets={n:5} games={len(ks):3} ROI={sum(x[1] for x in v)/n:+.3f} [{bs[25]:+.3f},{bs[975]:+.3f}] "
          f"claimedEV={sum(x[2] for x in v)/n:+.3f} fairEV={sum(x[3] for x in v)/n:+.3f} avg_dec={sum(x[4] for x in v)/n:.2f}")
