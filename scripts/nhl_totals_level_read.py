"""Read-only: NHL full-game TOTALS, served pregame model (population recorder, first sighting) vs fair vs outcome;
walk-forward test of a level shift. Betting change: no."""
import json, glob, os, math, random, collections
R = os.path.expanduser("~/syndicate-prod/data")
P = R + "/reports/intelligence/opportunity_population"
first = {}
for f in sorted(glob.glob(P + "/2026-1*__nhl__part*.jsonl")):
    for line in open(f):
        try: r = json.loads(line)
        except Exception: continue
        if r.get("gs") != "pregame" or r.get("kind") != "game" or r.get("mp") is None or r.get("fp") is None: continue
        parts = r["k"].split("|")
        if parts[1] != "totals" or parts[3] != "full" or parts[4] != "over": continue
        key = (parts[0], parts[5])
        if key in first and first[key]["t"] <= r["t"]: continue
        first[key] = {"t": r["t"], "ct": r["ct"], "ht": r["ht"], "at": r["at"], "line": float(parts[5]), "mp": r["mp"], "fp": r["fp"]}
act = {}
for p in glob.glob(R + "/nhl_source/data/ingestion_cache/landing_202*.json"):
    try: d = json.load(open(p))
    except Exception: continue
    if d.get("gameState") not in ("OFF", "FINAL") or d.get("gameType") != 2: continue
    h, a = d["homeTeam"], d["awayTeam"]
    nm = lambda t: ((t.get("placeName") or {}).get("default", "") + " " + (t.get("commonName") or {}).get("default", "")).strip()
    act[(d["gameDate"], nm(h))] = (h.get("score") or 0) + (a.get("score") or 0)
import datetime as dt
rows = []
miss = 0
for (ev, ln), r in first.items():
    ct = dt.datetime.fromisoformat(r["ct"].replace("Z", "+00:00")) - dt.timedelta(hours=6)
    tot = None
    for dd in (ct.date(), ct.date() - dt.timedelta(days=1)):
        for (gd, hn), v in act.items():
            if gd == dd.isoformat() and (hn == r["ht"] or hn.split()[-1] == r["ht"].split()[-1]): tot = v; break
        if tot is not None: break
    if tot is None or tot == r["line"]: miss += tot is None; continue
    rows.append({**r, "ev": ev, "d": ct.date().isoformat(), "y": 1 if tot > r["line"] else 0, "tot": tot})
print("rows", len(rows), "unmatched", miss, "dates", min(x["d"] for x in rows), max(x["d"] for x in rows))
def pov(line, m):
    k = math.floor(line); return 1 - sum(math.exp(-m) * m**i / math.factorial(i) for i in range(k + 1))
def inv(line, p):
    lo, hi = 1.0, 14.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if pov(line, mid) < p: lo = mid
        else: hi = mid
    return mid
for x in rows: x["m"] = inv(x["line"], min(max(x["mp"], 0.01), 0.99))
SPLIT = "2026-11-21"
def show(nm, v):
    print(f"  {nm}: n {len(v)} games {len({x['ev'] for x in v})} mean mp {sum(x['mp'] for x in v)/len(v):.3f} fp {sum(x['fp'] for x in v)/len(v):.3f} hit {sum(x['y'] for x in v)/len(v):.3f} lines {collections.Counter(x['line'] for x in v).most_common(3)}")
fit = [x for x in rows if x["d"] < SPLIT]; ho = [x for x in rows if x["d"] >= SPLIT]
show("fit", fit); show("held-out", ho)
def brier(v, key): return sum((x[key] - x["y"]) ** 2 for x in v) / len(v)
def ll(v, d):
    s = 0
    for x in v:
        p = min(max(pov(x["line"], x["m"] + d), 1e-6), 1 - 1e-6); s -= x["y"] * math.log(p) + (1 - x["y"]) * math.log(1 - p)
    return s
D = min((ll(fit, d / 100), d / 100) for d in range(-60, 61, 2))[1]
print("  fitted level shift (goals) on fit window:", D)
for x in rows: x["ms"] = pov(x["line"], x["m"] + D)
def boot(v, a, b):
    by = collections.defaultdict(list)
    for x in v: by[x["ev"]].append(x)
    gs = list(by); rng = random.Random(7)
    f = lambda S: sum((x[a] - x["y"]) ** 2 - (x[b] - x["y"]) ** 2 for x in S) / len(S)
    vals = sorted(f([x for g in rng.choices(gs, k=len(gs)) for x in by[g]]) for _ in range(2000))
    return f(v), vals[50], vals[1949]
for nm, v in (("fit", fit), ("held-out", ho)):
    print(f"  {nm} served-mkt %+.5f [%+.5f,%+.5f]" % boot(v, "mp", "fp"), f" shifted-mkt %+.5f [%+.5f,%+.5f]" % boot(v, "ms", "fp"), f" shifted-served %+.5f [%+.5f,%+.5f]" % boot(v, "ms", "mp"))
