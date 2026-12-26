"""NBA late-game blowout under (prereg_2026-12-26_nba_late_totals_blowout_under.md): Q1 floor from ledger ticks, Q2 the under at the real next DraftKings full-game total price.
Inputs: led_<date>.jsonl (period-4 full-total ledger rows), bq_<date>.jsonl.gz (book_quotes), games.csv (finals incl OT). DEV 10-20..11-30, CONFIRM 12-01..12-25."""
from __future__ import annotations

import argparse
import csv
import glob
import gzip
import json
import os
import random
import statistics as S
from collections import defaultdict
from datetime import datetime, timedelta

BINS = ((10, 14), (15, 19), (20, 24), (25, 999))
TIMES = (540, 420, 300, 180)


def ts(s):
    return datetime.fromisoformat(s.replace(" ", "T").replace("Z", "+00:00")) if s else None


def dec(a):
    return 1 + (a / 100 if a > 0 else 100 / -a)


def load(d):
    fin = {}
    for r in csv.DictReader(open(os.path.join(d, "games.csv"))):
        if r["total_points"] and r["date"] >= "2026-10-20":
            fin[(r["date"], r["home_team"], r["visitor_team"])] = (float(r["total_points"]), any(float(r.get("home_ot%d" % i) or 0) + float(r.get("visitor_ot%d" % i) or 0) > 0 for i in range(1, 11)))
    led = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(d, "led_*.jsonl"))):
        day = os.path.basename(fp)[4:14]
        for line in open(fp):
            r = json.loads(line)
            led[(day, r["event_id"])].append(r)
    q = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(d, "bq_*.jsonl.gz"))):
        for line in gzip.open(fp, "rt"):
            r = json.loads(line)
            if r["market"] == "totals" and r["segment"] == "full" and r["bookmaker"] == "draftkings" and r["line"] is not None and r["price"] is not None:
                q[r["event_id"]].append((ts(r["captured_at"]), r["selection"], float(r["line"]), float(r["price"])))
    return fin, led, q


def build(fin, led, q):
    out = []
    for (day, ev), rows in led.items():
        rows.sort(key=lambda r: r["recorded_at"])
        r0 = rows[0]
        f = fin.get((day, r0["home_team"], r0["away_team"])) or fin.get(((datetime.fromisoformat(day) - timedelta(days=1)).strftime("%Y-%m-%d"), r0["home_team"], r0["away_team"]))
        if not f:
            continue
        for T in TIMES:
            pick = None
            for r in rows:
                sa, rec = ts(r.get("live_state_as_of")), ts(r["recorded_at"])
                if r["state_clock_seconds"] <= T and sa and (rec - sa).total_seconds() <= 120:
                    pick = (r, rec)
                    break
            if not pick:
                continue
            r, rec = pick
            lead = abs(r["state_home_score"] - r["state_away_score"])
            so_far = r["state_home_score"] + r["state_away_score"]
            secs = float(r["state_clock_seconds"])
            elapsed = 2880.0 - secs
            later = [x for x in rows if x["recorded_at"] > r["recorded_at"] and x["state_clock_seconds"] > 60]
            shrink = any(abs(x["state_home_score"] - x["state_away_score"]) <= 10 for x in later)
            qs = sorted(x for x in q.get(ev, []) if x[0] >= rec)
            price = None
            if qs:
                t0 = qs[0][0]
                pair = {x[1]: x for x in qs if x[0] == t0}
                if "over" in pair and "under" in pair and pair["over"][2] == pair["under"][2]:
                    price = (pair["over"][2], pair["under"][3], (t0 - rec).total_seconds())
            out.append({"day": day, "T": T, "lead": lead, "to_go": f[0] - so_far, "clock_only": so_far / elapsed * secs, "secs": secs, "ot": f[1], "shrink": shrink,
                        "total": f[0], "price": price})
    return out


def boot(v, n=2000, seed=20270112):
    rnd = random.Random(seed)
    ms = sorted(S.fmean(rnd.choices(v, k=len(v))) for _ in range(n))
    return ms[int(.025 * n)], ms[int(.975 * n)]


def binname(lo, hi):
    return f"{lo}+" if hi == 999 else f"{lo}-{hi}"


def under_units(s):
    line, pu, _ = s["price"]
    if s["total"] == line:
        return None
    return (dec(pu) - 1) if s["total"] < line else -1.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    a = ap.parse_args()
    fin, led, q = load(a.dir)
    rows = build(fin, led, q)
    print(f"games with ledger ticks {len(led)}, finals {len(fin)}, spots built {len(rows)}\n")
    print("== Q1 FLOOR: points from the spot to the end vs the clock alone (all dates), and how often the lead shrinks to <=10 with >60 s left (tick-sampled)")
    for T in TIMES:
        for lo, hi in BINS:
            sel = [r for r in rows if r["T"] == T and lo <= r["lead"] <= hi]
            if len(sel) < 5:
                print(f"{T//60}:00 left, lead {binname(lo, hi):<6} games {len(sel)}")
                continue
            d = [r["to_go"] - r["clock_only"] for r in sel]
            l, h = boot(d)
            sh = [r for r in sel if r["shrink"]]; ns = [r for r in sel if not r["shrink"]]
            ppm = lambda g: f"{S.fmean(r['to_go'] / (r['secs'] / 60) for r in g):.2f}" if g else "-"
            print(f"{T//60}:00 left, lead {binname(lo, hi):<6} games {len(sel):>4}  to-go {S.fmean(r['to_go'] for r in sel):6.1f}  clock-only {S.fmean(r['clock_only'] for r in sel):6.1f}  diff {S.fmean(d):+5.1f} [{l:+.1f}, {h:+.1f}]"
                  f"  lead shrinks to <=10: {len(sh)/len(sel)*100:4.0f}% ({len(sh)})  pts/min shrank {ppm(sh)} / held {ppm(ns)}  OT {sum(r['ot'] for r in sel)}")
    print("\n== Q2 PRICE: the UNDER at the real next DraftKings price after the vig (DEV 10-20..11-30 | CONFIRM 12-01..12-25)")
    for T in TIMES:
        for name, lo, hi in [(binname(*b), *b) for b in BINS] + [("15+ pooled", 15, 999)]:
            line = f"{T//60}:00 left, lead {name:<10}"
            for lab, sel in (("DEV", [r for r in rows if r["T"] == T and lo <= r["lead"] <= hi and r["day"] <= "2026-11-30" and r["price"]]),
                             ("CONFIRM", [r for r in rows if r["T"] == T and lo <= r["lead"] <= hi and r["day"] > "2026-11-30" and r["price"]])):
                u = [x for x in (under_units(r) for r in sel) if x is not None]
                if len(u) < 30:
                    line += f" | {lab}: {len(u):>3} games (under 30, not read)"
                    continue
                l, h = boot(u)
                tag = "" if len(u) >= 60 else " THIN"
                line += f" | {lab}: {len(u):>3} games, under wins {sum(1 for x in u if x > 0)/len(u)*100:3.0f}%, ROI {S.fmean(u)*100:+5.1f}% [{l*100:+.0f},{h*100:+.0f}], gap {S.median(r['price'][2] for r in sel):.0f}s{tag}"
            print(line)


if __name__ == "__main__":
    main()
