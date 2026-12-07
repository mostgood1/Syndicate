"""NCAAB live totals green cell vs the EV-overstatement finding (read-only, 2026-12-07)."""
import json, sys, os, glob, random, datetime as dt
sys.path.insert(0, r"C:\Users\tempadmin\Coding\Syndicate\.claude\worktrees\brave-swanson-6e6c6a\scripts")
from layer2_rail_flag_grade import grade
R = r"C:\SyndicateProd\railmon"
first = {}
for line in open(os.path.join(R, "readings", "flags.jsonl"), encoding="utf-8"):
    f = json.loads(line)
    k = (f.get("chip"), f["market"], f["segment"], f["side"])
    if k not in first or f["read_at"] < first[k]["read_at"]:
        first[k] = f
chips = {}
for d in sorted(glob.glob(os.path.join(R, "final_2026-1*"))):
    day = d[-10:]
    for c in json.load(open(os.path.join(d, "chips.json"), encoding="utf-8")).get("chips") or []:
        chips[(day, str(c.get("game_key")))] = c
rows = []
for f in first.values():
    if f.get("sport") != "ncaab" or f["market"] != "totals":
        continue
    ra = f["read_at"]
    day = (dt.datetime.fromisoformat(ra[:19]) - dt.timedelta(hours=6)).date().isoformat()
    c = chips.get((day, str(f.get("chip"))))
    if not c or c.get("state") != "final":
        continue
    g, why = grade(f, c)
    if g not in ("win", "loss"):
        continue
    try:
        m, fa = float(f["model"]), float(f["fair"])
    except Exception:
        continue
    rows.append(dict(day=day, seg=f["segment"], gap=abs(m - fa), m=m, fair=fa, y=1 if g == "win" else 0, chip=f.get("chip")))
def boot(rs, n=2000):
    gs = {}
    for r in rs: gs.setdefault(r["chip"], []).append(r)
    ks = list(gs); rng = random.Random(7); st = []
    if len(ks) < 2: return None
    for _ in range(n):
        fl = [r for _ in ks for r in gs[rng.choice(ks)]]
        st.append(sum(r["y"] - r["fair"] for r in fl) / len(fl))
    st.sort(); return [round(st[100], 3), round(st[1899], 3)]
def show(name, rs):
    if not rs: print(name, "n=0"); return
    n = len(rs); h = sum(r["y"] for r in rs) / n
    mm = sum(r["m"] for r in rs) / n; ff = sum(r["fair"] for r in rs) / n
    # flat -110 (1.909 dec) realised ROI per unit; claimed EV at the de-vigged fair price
    roi = sum((0.909 if r["y"] else -1.0) for r in rs) / n
    claim = sum(r["m"] / r["fair"] - 1 for r in rs) / n
    real_vs_fair = sum((1 / r["fair"] - 1 if r["y"] else -1.0) for r in rs) / n
    print(f"{name}: n={n} games={len({r['chip'] for r in rs})} days={len({r['day'] for r in rs})} hit={h:.3f} model={mm:.3f} fair={ff:.3f} "
          f"hit-fair CI90={boot(rs)} claimedEV@fair={claim:+.1%} realised@fair={real_vs_fair:+.1%} flat-110 ROI={roi:+.1%}")
for seg in ("full", "segment"):
    sr = [r for r in rows if r["seg"] == seg]
    show(f"{seg} ALL", sr)
    show(f"{seg} gap>=10", [r for r in sr if r["gap"] >= 0.10 - 1e-9])
    show(f"{seg} gap<10", [r for r in sr if r["gap"] < 0.10 - 1e-9])
    show(f"{seg} gap>=20", [r for r in sr if r["gap"] >= 0.20])
    show(f"{seg} gap>=10 since 12-01", [r for r in sr if r["gap"] >= 0.0999 and r["day"] >= "2026-12-01"])
