"""Book reaction half-life (docs/ai_context/book_reaction_time_note.md, 'Half-life version'). Reads the edges thread's saved extracts in ~/hunt_1230 read-only.
usage: python -I scripts/book_reaction_halflife.py ncaab|nfl"""
import sys, os, json, re, bisect, collections, datetime as dt, difflib
import numpy as np

sport = sys.argv[1]
H = os.path.expanduser("~/hunt_1230"); SPLIT = "2026-12-15"; SEED = 20270102
CFG = {"ncaab": (2, 1200), "nfl": (4, 900)}
LEADB = {"ncaab": [0, 5, 10, 15, 20, 30, 99], "nfl": [0, 7, 14, 21, 99]}[sport]
FR = 0.56 if sport == "nfl" else 0.40
NP, PL = CFG[sport]; GAME = NP * PL
BOOKS = ["fanatics", "betmgm", "draftkings", "fanduel"]
HOR = (30, 60, 120, 300, 600)


def norm(s):
    s = (s or "").lower().replace("&", " and ").replace("-", " ").replace(".", " ").replace("'", "")
    s = re.sub(r"\bstate\b", "st", s); s = re.sub(r"\bsaint\b", "st", s); s = re.sub(r"\bmount\b", "mt", s); s = re.sub(r"\buniversity\b|\bthe\b", "", s)
    return re.sub(r"[^a-z0-9]", "", s)


fin = collections.defaultdict(list)
for f in json.load(open(f"{H}/finals_{sport}.json")):
    if f["done"] and f["hs"] not in (None, "") and f["as"] not in (None, ""):
        fin[(norm(f["h"]), norm(f["a"]))].append((dt.datetime.fromisoformat(f["start"].replace("Z", "+00:00")).timestamp(), int(float(f["hs"])) + int(float(f["as"]))))
ev = collections.defaultdict(list); meta = {}; seen = set()
for l in open(f"{H}/{sport}/" + ("ledger_pbp.tsv" if sport == "nfl" else "ledger.tsv")):
    d, t, e, h, a, gs, per, clk, shs, sas, hs, as_, lsa = l.rstrip("\n").split("\t")
    if not per or not clk or shs == "" or sas == "":
        continue
    t = float(t)
    if (e, t) in seen:
        continue
    seen.add((e, t)); ev[e].append((t, int(float(per)), float(clk), int(float(shs)), int(float(sas)), float(lsa) if lsa else 0.0)); meta[e] = (d, h, a)
final = {}
for e, rows in ev.items():
    rows.sort(); d, h, a = meta[e]; t0 = rows[0][0]
    c = fin.get((norm(h), norm(a)), [])
    if not c:
        for (fh_, fa_), lst in fin.items():
            if difflib.SequenceMatcher(None, fh_, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa_, norm(a)).ratio() >= .8:
                c = c + lst
    if not c:
        continue
    s, tot = min(c, key=lambda x: abs(x[0] - t0))
    if abs(s - t0) > 86400 or tot < max(r[3] + r[4] for r in rows):
        continue
    final[e] = tot


def state(r):
    t, per, clk, hs, as_, lsa = r
    if per > NP:
        return None
    left = (NP - per) * PL + clk
    cur = hs + as_; el = (GAME - left) / 60.0
    return dict(t=t, left=left / 60.0, frac=left / GAME, cur=cur, lead=abs(hs - as_), pace=cur / max(el, 1.0), age=t - lsa)


def lb(x): return max(i for i, b in enumerate(LEADB) if x >= b and i < len(LEADB) - 1)
def cell(s): return lb(s["lead"]) * 3 + (0 if s["frac"] <= .13 else 1 if s["frac"] <= .27 else 2)


NC = (len(LEADB) - 1) * 3
def X(s):
    v = np.zeros(NC + 1); v[cell(s)] = s["left"]; v[NC] = s["left"] * s["pace"]; return v


polls = []
for e, rows in ev.items():
    if e not in final:
        continue
    for r in rows:
        s = state(r)
        if not s or s["frac"] > FR or s["left"] < 1.5 or s["age"] > 75:
            continue
        polls.append((e, meta[e][0], s))
tr = [(e, d, s) for e, d, s in polls if d < SPLIT]
A = np.array([X(s) for e, d, s in tr]); y = np.array([final[e] - s["cur"] for e, d, s in tr])
ok = A.sum(0) != 0
beta = np.linalg.lstsq(A[:, ok], y, rcond=None)[0]; bf = np.zeros(NC + 1); bf[ok] = beta
sd = float(np.std(y - A @ bf))
Erem = lambda s: float(X(s) @ bf)
print(f"{sport}: games with finals {len(final)}, polls {len(polls)}, train polls {len(tr)}, sd {sd:.2f}", flush=True)

Q = collections.defaultdict(list)
for l in open(f"{H}/{sport}/quotes.tsv"):
    c, bu, e, bk, sel, line, price, d = l.rstrip("\n").split("\t")
    if bk not in BOOKS or sel != "over" or e not in final or line in ("", "nan"):
        continue
    Q[(e, bk)].append((float(bu) if bu else float(c), float(line)))
idx = {}
for k, v in Q.items():
    v.sort(); idx[k] = ([t for t, _ in v], [x for _, x in v])
del Q


def line_at(e, b, t):
    k = (e, b)
    if k not in idx:
        return None
    i = bisect.bisect_right(idx[k][0], t) - 1
    return idx[k][1][i] if i >= 0 and t - idx[k][0][i] <= 1800 else None


# per game, per poll time: gap per book
rows_out = []   # (event, date, trigger_time, {book: {h: closure}})
G = 0.75 * sd
for e, d, s in polls:
    t = s["t"]
    g0 = {}
    for b in BOOKS:
        L = line_at(e, b, t - 1)
        if L is not None:
            g0[b] = (L - s["cur"]) - Erem(s)
    if len(g0) < 4:
        continue
    for b in BOOKS:
        pass
    rows_out.append((e, d, t, s, g0))
# future states keyed by event time for closure
tick = {e: sorted((s["t"], s) for _, _, s in [(0, 0, s) for (ee, dd, s) in polls if ee == e]) for e in {r[0] for r in rows_out}}
res = collections.defaultdict(lambda: collections.defaultdict(list))   # (book) -> h -> list of (event, date, closure, rel)
for e, d, t, s, g0 in rows_out:
    tt = [x[0] for x in tick[e]]
    for b in BOOKS:
        if abs(g0[b]) < G:
            continue
        for h in HOR:
            j = bisect.bisect_left(tt, t + h)
            if j >= len(tt) or tt[j] - (t + h) > 40:
                continue
            s2 = tick[e][j][1]
            cl = {}
            for bb in BOOKS:
                L2 = line_at(e, bb, s2["t"] - 1)
                if L2 is None or bb not in g0:
                    break
                g2 = (L2 - s2["cur"]) - Erem(s2)
                cl[bb] = 1.0 - (g2 * np.sign(g0[b])) / abs(g0[b]) if bb == b else None
            else:
                others = []
                for bb in BOOKS:
                    if bb == b:
                        continue
                    L2 = line_at(e, bb, s2["t"] - 1)
                    g2 = (L2 - s2["cur"]) - Erem(s2)
                    others.append(1.0 - (g2 * np.sign(g0[b])) / abs(g0[b]))
                res[b][h].append((e, d, cl[b], cl[b] - float(np.median(others))))
rng = np.random.default_rng(SEED)
dates = sorted({d for b in BOOKS for h in HOR for (_, d, _, _) in res[b][h]}); mid = dates[len(dates) // 2] if dates else ""
print(f"triggers are polls where |gap| >= {G:.1f} (0.75 sd); horizons {HOR}; horizons under ~80-126 s are not resolved by the recorder")
for b in BOOKS:
    for h in HOR:
        v = res[b][h]
        if len(v) < 30:
            print(f"{sport} {b:10s} +{h:3d}s: n {len(v)} (too few)"); continue
        ev_ids = sorted({x[0] for x in v}); by = collections.defaultdict(list)
        for x in v:
            by[x[0]].append(x)
        cl = np.array([x[2] for x in v]); rel = np.array([x[3] for x in v])
        bs = []
        for _ in range(1000):
            pick = rng.choice(len(ev_ids), len(ev_ids))
            bs.append(np.median(np.concatenate([[x[3] for x in by[ev_ids[i]]] for i in pick])))
        lo, hi = np.percentile(bs, [5, 95])
        h1 = np.median([x[3] for x in v if x[1] < mid]) if any(x[1] < mid for x in v) else float("nan")
        h2 = np.median([x[3] for x in v if x[1] >= mid]) if any(x[1] >= mid for x in v) else float("nan")
        print(f"{sport} {b:10s} +{h:3d}s: n {len(v):5d} games {len(ev_ids):3d}  median closure {np.median(cl):+.2f}  relative to others {np.median(rel):+.2f} [{lo:+.2f}, {hi:+.2f}]  halves {h1:+.2f}/{h2:+.2f}")
