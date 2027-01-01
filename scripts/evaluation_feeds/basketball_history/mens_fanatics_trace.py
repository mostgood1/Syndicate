"""Trace the Fanatics quotes around the trigger for random poll-based Fanatics games that my reading-grid rebuild drops (reason F).
Usage: mens_fanatics_trace.py WORKDIR N SEED SKIP OUT  (SKIP = games already traced, so a second batch is new)"""
import sys, json, random, os, datetime as dt
W, N, SEED, SKIP, OUT = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
reasons = json.load(open(f"{W}/reconcile_reasons.json"))
rows = {r["espn"]: r for r in json.load(open(f"{W}/fb_rows_lag0.json"))}
F = sorted(g for g, v in reasons.items() if v[0] == "F")
random.Random(SEED).shuffle(F)
pick = F[SKIP:SKIP + N]
evs = {rows[g]["ev"]: g for g in pick}
Q = {e: [] for e in evs}
for l in open(f"{W}/q.tsv"):
    t, ev, bk, sel, line, px, bua = l.rstrip("\n").split("\t")
    if bk == "fanatics" and ev in Q and sel.lower() in ("over", "under"):
        Q[ev].append((float(t), sel.lower(), float(line), float(px), float(bua) if bua else None))
H = {e: [] for e in evs}
for l in open(f"{W}/hb.tsv"):
    t, el, bk = l.rstrip("\n").split("\t"); t = float(t)
    for e in el.split(","):
        if e in H: H[e].append((t, "fanatics" in bk.split(",")))
tm = lambda x: dt.datetime.utcfromtimestamp(x).strftime("%H:%M:%S")
out = []; res = []
for ev, g in evs.items():
    r = rows[g]; P = r["P"]
    q = sorted(x for x in Q[ev] if P - 400 <= x[0] <= P + 200)
    h = sorted(x for x in H[ev] if P - 120 <= x[0] <= P + 150)
    out.append(f"\n== game {g} {r['day']} P={tm(P)}Z left {r['left']:.0f}s lead {r['lead']:.0f} trigger line {r['line0']} under {r['px0']:+.0f}; +45 line {r['line1']} px {r['px1']}; same {r['same']}; won at trigger {r['win0']}; final {r['final']}")
    out.append("  Fanatics log records (captured / book_updated / sel line price) -- age at P by book time shown as P-bua:")
    for x in q: out.append(f"    cap {tm(x[0])} ({x[0]-P:+.0f}s)  bua {tm(x[4]) if x[4] else '-'} ({(x[4]-P) if x[4] else 0:+.0f}s)  {x[1]:5s} {x[2]} {x[3]:+.0f}")
    out.append("  recorder polls (offset, Fanatics listed?): " + " ".join(f"{x[0]-P:+.0f}{'Y' if x[1] else 'N'}" for x in h))
    # classify (a single missing poll is normal flicker: it happens before the trigger too, so "pulled" needs no listing at all after P)
    nxt = [x for x in h if P < x[0] <= P + 90]
    ua = [x for x in q if x[1] == "under" and x[0] <= P]
    last = ua[-1] if ua else None
    age = (P - last[4]) if last and last[4] else None
    later = [x for x in q if x[1] == "under" and P < x[0] <= P + 90]
    if last is None or age is None or not nxt: c = "can't tell"; why = "no quote record at P or no poll in the next 90 s"
    elif not any(x[1] for x in nxt): c = "pulled"; why = f"Fanatics listed in 0 of {len(nxt)} polls in the next 90 s"
    elif age > 60: c = "stale"; why = f"book update {age:.0f}s old"
    elif any(x[2] != last[2] for x in later): c = "on board, moved within 90 s"; why = f"update {age:.0f}s before P; line changed to {later[0][2]} after {later[0][0]-P:.0f}s; missing from {sum(1 for x in nxt if not x[1])}/{len(nxt)} following polls"
    else: c = "on board, held"; why = f"update {age:.0f}s before P; no line change in 90 s; missing from {sum(1 for x in nxt if not x[1])}/{len(nxt)} following polls"
    out.append(f"  -> {c}: {why}")
    res.append(dict(game=g, cls=c, why=why, age=age, px1=r['px1'], win1=r['win1'], win0=r["win0"], ex=r["ex"], same=r["same"]))
def rr(x): return None if not x["ex"] or x["win1"] is None else ((1 + x["px1"] / 100 if x["px1"] > 0 else 1 + 100 / -x["px1"]) - 1 if x["win1"] else -1)
out.append("\nReturn at the executable entry by class: " + str({c: (sum(1 for x in res if x["cls"] == c and rr(x) is not None), round(sum(rr(x) for x in res if x["cls"] == c and rr(x) is not None) / max(1, sum(1 for x in res if x["cls"] == c and rr(x) is not None)), 2)) for c in set(x["cls"] for x in res)}))
out.append("\nCounts: " + str({c: sum(1 for x in res if x["cls"] == c) for c in set(x["cls"] for x in res)}))
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))
json.dump(res, open(OUT + ".json", "w"))
