"""Read-only: season per-period actual goals vs model period means (predictions_<date>.csv lambdas; rewritten post-game, so means only)."""
import json, glob, os, csv, statistics as st, collections
D = os.path.expanduser("~/syndicate-prod/data/nhl_source/data")
act = {}
for p in glob.glob(D + "/ingestion_cache/landing_202*.json"):
    try: d = json.load(open(p))
    except Exception: continue
    if d.get("gameState") not in ("OFF", "FINAL") or d.get("gameType") != 2: continue
    sc = (d.get("summary") or {}).get("scoring") or []
    if len(sc) < 3: continue
    per = [len(x.get("goals") or []) for x in sc[:3]]
    ot = sum(len(x.get("goals") or []) for x in sc[3:])
    so = 1 if any((x.get("periodDescriptor") or {}).get("periodType") == "SO" for x in sc) or (d.get("periodDescriptor") or {}).get("periodType") == "SO" else 0
    h, a = d["homeTeam"], d["awayTeam"]
    final = (h.get("score") or 0) + (a.get("score") or 0)
    act[(d.get("gameDate"), (h.get("commonName") or {}).get("default"))] = (per, final, d.get("gameDate"))
print("season games", len(act))
for lo, hi in (("2026-10-01", "2026-12-07"), ("2026-12-08", "2026-12-31")):
    v = [x for x in act.values() if lo <= x[2] <= hi]
    if not v: continue
    print(f"actual {lo}..{hi} n {len(v)} p1 {st.mean(x[0][0] for x in v):.3f} p2 {st.mean(x[0][1] for x in v):.3f} p3 {st.mean(x[0][2] for x in v):.3f} reg {st.mean(sum(x[0]) for x in v):.3f} final(incl OT/SO) {st.mean(x[1] for x in v):.3f}")
m = collections.defaultdict(list)
for p in sorted(glob.glob(D + "/processed/predictions_2026-1*.csv")):
    if "freeze" in p: continue
    if os.path.basename(p)[12:22] > "2026-12-07": continue
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        try:
            per = [float(r[f"period{i}_home_proj"]) + float(r[f"period{i}_away_proj"]) for i in (1, 2, 3)]
            m["all"].append((per, float(r["model_total"])))
        except Exception: pass
v = m["all"]
print(f"model n {len(v)} p1 {st.mean(x[0][0] for x in v):.3f} p2 {st.mean(x[0][1] for x in v):.3f} p3 {st.mean(x[0][2] for x in v):.3f} reg {st.mean(sum(x[0]) for x in v):.3f} model_total {st.mean(x[1] for x in v):.3f}")
