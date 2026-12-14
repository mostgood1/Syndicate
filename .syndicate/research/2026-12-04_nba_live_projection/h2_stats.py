import json, glob, math, statistics as st
from statistics import NormalDist
N = NormalDist()
# periods played per (home displayName, away displayName, utc date) from the cached scoreboards
per = {}
for f in glob.glob("espn/espn/*.json"):
    d = json.load(open(f))
    for ev in d.get("events", []):
        c = ev["competitions"][0]
        t = {x["homeAway"]: x["team"]["displayName"] for x in c["competitors"]}
        p = (c.get("status") or ev.get("status") or {}).get("period")
        per[(t.get("home"), t.get("away"))] = per.get((t.get("home"), t.get("away")), []) + [p]
rows = [json.loads(l) for l in open("h2_fit.jsonl")]
print("sample", {k: rows[0][k] for k in ("date", "home", "away")}, "scoreboard keys", len(per))
H1T, H1M = 0.503, 0.556
out = []
for r in rows:
    a_t = (r["fh"] + r["fa"]) - (r["h1h"] + r["h1a"])
    a_m = (r["fh"] - r["fa"]) - (r["h1h"] - r["h1a"])
    src = "h1" if r.get("T1") is not None and r.get("M1") is not None else "share"
    i_t = r["T"] - r["T1"] if src == "h1" else r["T"] * (1 - H1T)
    i_m = r["M"] - r["M1"] if src == "h1" else r["M"] * (1 - H1M)
    ps = per.get((r["home"], r["away"]))
    ot = None if not ps else (max(p or 0 for p in ps) > 4)
    out.append(dict(d=r["date"], rt=a_t - i_t, rm=a_m - i_m, it=i_t, im=i_m, at=a_t, am=a_m, src=src, ot=ot))
print("ot known", sum(o["ot"] is not None for o in out), "ot games", sum(bool(o["ot"]) for o in out))
def summ(lab, xs):
    if len(xs) < 3: print(lab, "n", len(xs)); return
    for k in ("rt", "rm"):
        v = [x[k] for x in xs]
        print(f"{lab:28s} {k} n {len(v):3d} bias {st.mean(v):+6.2f} sd {st.stdev(v):5.2f} "
              f"kurt {sum((y-st.mean(v))**4 for y in v)/len(v)/st.pvariance(v)**2:4.2f}")
tr = [o for o in out if o["d"] < "2026-11-20"]; te = [o for o in out if o["d"] >= "2026-11-20"]
for lab, xs in (("all", out), ("train", tr), ("test", te), ("all no-OT", [o for o in out if o["ot"] is False]),
                ("all OT", [o for o in out if o["ot"]]), ("src h1 lines", [o for o in out if o["src"] == "h1"]),
                ("src share", [o for o in out if o["src"] == "share"])):
    summ(lab, xs)
# implied-h2 share of the full-game line
print("h2 total share med", round(st.median(o["it"] / r["T"] for o, r in zip(out, rows)), 3),
      "actual h2 share of final total", round(st.median(o["at"] / (r["fh"] + r["fa"]) for o, r in zip(out, rows)), 3))
# calibration: real over rate vs Normal(0, sd) at offsets, using the TRAIN sd, on train and test
for k, lab in (("rt", "total"), ("rm", "margin")):
    sd = st.stdev([o[k] for o in tr]); mu = st.mean([o[k] for o in tr])
    print(f"-- {lab}: train sd {sd:.2f}; over rate real vs Normal(0, sd) [and Normal(bias, sd)]")
    for off in (-10.5, -7.5, -3.5, -0.5, 0.5, 3.5, 7.5, 10.5):
        for nm, xs in (("train", tr), ("test", te)):
            real = sum(o[k] > off for o in xs) / len(xs)
            print(f"   offset {off:+5.1f} {nm:5s} real {real:.3f} N0 {1-N.cdf(off/sd):.3f} Nb {1-N.cdf((off-mu)/sd):.3f} gap {100*(real-(1-N.cdf(off/sd))):+5.1f}pp")
print("-- total mixture: 0.952 N(-1.07,12.3) + 0.048 N(+21.3,16.5) vs Normal(0,13.25), all 333")
def mix(off): return 0.952*(1-N.cdf((off+1.07)/12.3)) + 0.048*(1-N.cdf((off-21.3)/16.5))
for off in (-14.5, -10.5, -7.5, -3.5, 0.5, 3.5, 7.5, 10.5, 14.5, 20.5):
    real = sum(o["rt"] > off for o in out)/len(out)
    print(f"   {off:+5.1f} real {real:.3f} mix {mix(off):.3f} ({100*(real-mix(off)):+4.1f}) normal {1-N.cdf(off/13.25):.3f} ({100*(real-(1-N.cdf(off/13.25))):+4.1f})")
