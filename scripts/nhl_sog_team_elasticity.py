import csv, glob, os, json, collections, math
D = os.path.expanduser("~/syndicate-prod/data/nhl_source/data/processed")
log = json.load(open("/mnt/c/tmp/nhl_sog/gamelog.json"))
tg = collections.defaultdict(lambda: [0, None, None])
for r in log:
    if r["pos"] == "g" or r.get("sog") is None: continue
    x = tg[(r["gid"], r["team"])]; x[0] += r["sog"]; x[1] = r["d"]; x[2] = r["opp"]
games = collections.defaultdict(list)
for (gid, t), (sf, d, opp) in tg.items():
    sa = tg.get((gid, opp), [None])[0]
    games[t].append((d, sf, sa, opp))
def rates(t, day):
    g = [x for x in games.get(t, []) if x[1] is not None and x[2] is not None and x[0] < day]
    return (sum(x[1] for x in g) / len(g), sum(x[2] for x in g) / len(g), len(g)) if g else None
full = {}
for p in glob.glob(os.path.expanduser("~/syndicate-prod/data/nhl_source/data/ingestion_cache/landing_202602*.json"))[:400]:
    try: d = json.load(open(p))
    except Exception: continue
    for k in ("homeTeam", "awayTeam"):
        t = d.get(k) or {}
        nm = ((t.get("placeName") or {}).get("default", "") + " " + (t.get("commonName") or {}).get("default", "")).strip()
        if t.get("abbrev") and nm: full[nm] = t["abbrev"]
print("teams mapped", len(full))
rows = []
for p in sorted(glob.glob(D + "/props_recommendations_all_markets_2026-1[12]-*.csv")):
    day = os.path.basename(p)[-14:-4]
    if day > "2026-12-09": continue
    tot = collections.defaultdict(float); opp = {}
    for r in csv.DictReader(open(p)):
        if r.get("market") != "SOG": continue
        if r["team"] not in full or r["opp"] not in full: continue
        try: tot[full[r["team"]]] += float(r["proj_lambda"])
        except ValueError: continue
        opp[full[r["team"]]] = full[r["opp"]]
    for t, s in tot.items():
        a, b = rates(t, day), rates(opp[t], day)
        if not a or not b or a[2] < 5 or b[2] < 5: continue
        act = [x for x in games[t] if x[0] == day]
        rows.append((day, t, opp[t], s, a[0], b[1], act[0][1] if act else None))
print("team-games", len(rows), "dates", len({r[0] for r in rows}))
def ols(X, y):
    import numpy as np
    X = np.column_stack([np.ones(len(y))] + X); b = np.linalg.lstsq(X, y, rcond=None)[0]; return b
import numpy as np
r = [x for x in rows if x[6] is not None]
lp = np.log([x[3] for x in r]); lsf = np.log([x[4] for x in r]); lsa = np.log([x[5] for x in r]); la = np.log([max(x[6], 1) for x in r])
print("projected team SOG ~ own SF + opp SA elasticities:", np.round(ols([lsf, lsa], lp)[1:], 3))
print("ACTUAL team SOG ~ own SF + opp SA elasticities:   ", np.round(ols([lsf, lsa], la)[1:], 3))
print("mean projected team SOG %.2f  mean actual %.2f" % (np.mean([x[3] for x in r]), np.mean([x[6] for x in r])))
