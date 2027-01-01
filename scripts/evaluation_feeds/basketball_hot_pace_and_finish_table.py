"""Exploratory, seen data. (1) In the registered college blowout unders, does a fast recent stretch matter?
(2) Points scored from each clock mark to the end, by lead band (college men's and women's) as JSON.

Usage: basketball_hot_pace_and_finish_table.py WORKDIR OUT_TXT OUT_JSON   (WORKDIR holds le/, ms/lead_samples.csv, ms/espn_finals.json)
"""
from __future__ import annotations
import csv, glob, json, random, statistics as st, sys, bisect
from collections import defaultdict

W, OUT_TXT, OUT_JSON = sys.argv[1], sys.argv[2], sys.argv[3]
HOLD_FROM = "2026-12-22"
PLEN = {"ncaab": 1200.0, "wncaab": 600.0}
NPER = {"ncaab": 2, "wncaab": 4}
BOUND = {"ncaab": 20.0, "wncaab": 10.0}      # minutes left at the start of the 2nd half / 4th quarter
RULE = {"ncaab": dict(xmin=3.0, xmax=6.0, rate=4.2, period=2), "wncaab": dict(xmin=2.0, xmax=6.0, rate=3.8, period=4)}
finals = json.load(open(f"{W}/ms/espn_finals.json"))


def hist(sport):
    h, meta = defaultdict(list), {}
    for f in sorted(glob.glob(f"{W}/le/{sport}/*.jsonl")):
        for l in open(f):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            s = r.get("state")
            if r.get("source") != "live_resim" or not s or r.get("carried"):
                continue
            if sport == "wncaab" and r["date"] >= HOLD_FROM:
                continue
            p, c = s.get("period"), s.get("clockSeconds")
            if p is None or c is None or p > NPER[sport] or s.get("homeScore") is None:
                continue
            x = (NPER[sport] - p) * PLEN[sport] / 60 + c / 60
            h[r["event_id"]].append((x, s["homeScore"] + s["awayScore"], abs(s["homeScore"] - s["awayScore"])))
            meta[r["event_id"]] = r["date"]
    for k in h:
        h[k].sort(key=lambda t: -t[0])
    return h, meta


def near(rows, xt, tol):
    best = min(rows, key=lambda t: abs(t[0] - xt))
    return best if abs(best[0] - xt) <= tol else None


def boot(rets, n=2000, seed=20270101):
    if len(rets) < 5:
        return None
    rnd = random.Random(seed); m = len(rets); xs = []
    for _ in range(n):
        xs.append(sum(rets[rnd.randrange(m)] for _ in range(m)) / m)
    xs.sort()
    return xs[int(.025 * n)], xs[int(.975 * n)]


def fmt(rets):
    if not rets:
        return "no games"
    n = len(rets); w = sum(1 for r in rets if r > 0); l = sum(1 for r in rets if r < 0)
    ci = boot(rets)
    hit = f"{100*w/max(w+l,1):.0f}% ({w}-{l})"
    return f"{n:3d} g  hit {hit:>12}  return {100*sum(rets)/n:+6.1f}%" + (f" [{100*ci[0]:+.1f}, {100*ci[1]:+.1f}]" if ci else "")


out = []
# ---------------- part 1
samples = list(csv.DictReader(open(f"{W}/ms/lead_samples.csv")))
trig = {}
for sport in ("ncaab", "wncaab"):
    h, meta = hist(sport)
    rows = [r for r in samples if r["sport"] == sport and r["mid_ret"] not in ("", None) and r["mid_line"] not in ("", None)]
    bygame = defaultdict(list)
    for r in rows:
        bygame[r["game"]].append(r)
    R = RULE[sport]; res = []
    for g, rs in bygame.items():
        rs.sort(key=lambda r: -float(r["x"]))
        for r in rs:
            x, lead, pts, line = float(r["x"]), float(r["lead"]), float(r["pts"]), float(r["mid_line"])
            if not (R["xmin"] <= x <= R["xmax"]) or int(r["period"]) != R["period"] or lead < 20:
                continue
            need = (line - pts) / x
            if need < R["rate"] or float(r["mid_age"]) > 120:
                continue
            hg = h.get(g)
            if not hg:
                break
            a = near(hg, x + 4, 1.0)
            b = near(hg, BOUND[sport], 1.0)
            if not a or not b or (b[0] - x) < 2.0:
                break
            recent = (pts - a[1]) / (a[0] - x)
            period_pace = (pts - b[1]) / (b[0] - x)
            res.append(dict(game=g, date=r["date"], lead=lead, x=x, need=need, recent=recent, period=period_pace,
                            r4=recent / need, rp=period_pace / need, ret=float(r["mid_ret"]), a_gap=a[0] - x))
            break
    trig[sport] = res
    out.append(f"\n===== {sport} blowout under triggers (first reading per game: 2nd half (men's) or 4th quarter (women's), {R['xmin']:g}-{R['xmax']:g} min left, lead 20+, line needs >= {R['rate']} pts/min above score, middle-book quote <=120 s old, return at the 45 s price) =====")
    out.append("Under price cut (-125 or better) and 'no book older than 60 s' NOT applied: this is the middle-book version of the registered rule, seen data 2026-11-09..12-21(women)/12-30(men).")
    out.append(f"triggers with usable history: {len(res)}; all: {fmt([t['ret'] for t in res])}")
    for lo, hi, nm in ((20, 30, "lead 20-29"), (30, 999, "lead 30+"), (20, 999, "lead 20+ pooled")):
        sub = [t for t in res if lo <= t["lead"] < hi]
        out.append(f"\n-- {nm}: {len(sub)} games; recent pace (last 4 min) / pace the line needs: median {st.median([t['r4'] for t in sub]):.2f}" if sub else f"\n-- {nm}: none")
        for key, lab in (("r4", "last 4 min pace / needed"), ("rp", f"{'2nd half' if sport=='ncaab' else '4th quarter'} pace / needed")):
            if len(sub) < 6:
                continue
            srt = sorted(sub, key=lambda t: t[key]); n = len(srt); cuts = [n // 3, 2 * n // 3]
            parts = [srt[:cuts[0]], srt[cuts[0]:cuts[1]], srt[cuts[1]:]]
            out.append(f"  by {lab} (thirds, cold -> hot):")
            for nm2, p in zip(("cold", "middle", "hot"), parts):
                out.append(f"    {nm2:6s} {key} {min(t[key] for t in p):.2f}-{max(t[key] for t in p):.2f}  {fmt([t['ret'] for t in p])}")
            # correlation of ret with the measure
            xs = [t[key] for t in sub]; ys = [t["ret"] for t in sub]
            mx, my = st.mean(xs), st.mean(ys)
            sxx = sum((a - mx) ** 2 for a in xs); sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
            out.append(f"    slope of return on {key}: {sxy/sxx:+.2f} return per +1.0 of the ratio")
json.dump({k: v for k, v in trig.items()}, open(OUT_JSON.replace(".json", "_triggers.json"), "w"))

# ---------------- part 2: finish table
MARKS = [10, 8, 6, 5, 4, 3, 2, 1]
BANDS = [(0, 5, "0-4"), (5, 10, "5-9"), (10, 15, "10-14"), (15, 20, "15-19"), (20, 25, "20-24"), (25, 30, "25-29"), (30, 999, "30+")]


def q(v, p):
    v = sorted(v); i = p * (len(v) - 1); lo = int(i); hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


table = {"schema": "finish_table_v1", "note": "Points scored from the clock mark to the end of REGULATION, combined, by lead band at the mark. Exploratory seen data: college games 2026-11-09..2026-12-30 (women's before 2026-12-22). One reading per game per mark (nearest reading within 30 s of the mark). Mean and middle 80% (10th-90th percentile). Overtime points excluded (regulation final from ESPN period scores); games that went to overtime are included with their regulation score.",
         "units": "points, both teams combined", "marks_minutes_left": MARKS, "sports": {}}
for sport in ("ncaab", "wncaab"):
    h, meta = hist(sport)
    cells = defaultdict(list)
    for g, rows in h.items():
        f = finals.get(f"{sport}|{g}")
        if not f or not f.get("completed"):
            continue
        try:
            reg = sum(f["home"]["ls"][:NPER[sport]]) + sum(f["away"]["ls"][:NPER[sport]])
        except Exception:
            continue
        if len(f["home"]["ls"]) < NPER[sport]:
            continue
        for m in MARKS:
            t = near(rows, float(m), 0.5)
            if not t:
                continue
            rem = reg - t[1]
            if rem < 0:
                continue
            for lo, hi, nm in BANDS:
                if lo <= t[2] < hi:
                    cells[(m, nm)].append((rem, t[0]))
    sp = {}
    out.append(f"\n===== {sport}: points from the mark to the end of regulation, by lead band (mean [10th, 90th]; n games; per-minute) =====")
    for m in MARKS:
        sp[str(m)] = {}
        line = f"{m:2d} min left: "
        for lo, hi, nm in BANDS:
            v = [a for a, _ in cells.get((m, nm), [])]
            if len(v) < 8:
                sp[str(m)][nm] = {"n": len(v), "note": "too few"} if v else None
                line += f"{nm}: n={len(v)} thin | "
                continue
            mean = st.mean(v)
            sp[str(m)][nm] = {"n": len(v), "mean": round(mean, 1), "p10": round(q(v, .1), 1), "p90": round(q(v, .9), 1), "mean_per_min": round(mean / m, 2)}
            line += f"{nm}: {mean:.1f} [{q(v,.1):.0f},{q(v,.9):.0f}] n={len(v)} | "
        out.append(line)
    table["sports"][sport] = {"plen_minutes_per_period": PLEN[sport] / 60, "by_mark": sp}
json.dump(table, open(OUT_JSON, "w"), indent=1)
open(OUT_TXT, "w").write("\n".join(out) + "\n")
print("\n".join(out))
