"""NBA late-game read by lead and minute from ESPN play-by-play (prereg_2026-12-26_nba_late_totals_blowout_under.md + amendment 1).
Floor: points from the spot to the end vs the clock alone, how often the lead falls to <=10 with >60 s left, points per minute shrank/held, close games by both teams in the penalty.
Price: the UNDER (lead bins, pooled 15+) and the close-game OVER (both in the penalty vs not) at the first DraftKings pair captured after the spot's wall clock."""
from __future__ import annotations

import argparse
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


def nick(name):
    return name.split()[-1].lower()


def is_team_foul(t):
    return "Foul" in t and "Offensive" not in t and "Technical" not in t


def spots(games, qidx):
    out = []
    for g in games:
        pl = g["plays"]
        p4 = [(i, p) for i, p in enumerate(pl) if p[0] == 4 and p[1] is not None and p[2] is not None]
        if not p4:
            continue
        final = pl[-1][2] + pl[-1][3]
        ot = any(p[0] >= 5 for p in pl)
        hid = g["home"]["id"]
        for T in TIMES:
            k = next((j for j, (i, p) in enumerate(p4) if p[1] <= T), None)
            if k is None or k == 0:
                continue
            i, p = p4[k]
            prev = p4[k - 1][1]
            h, a, secs = prev[2], prev[3], max(prev[1], T)
            lead = abs(h - a)
            so_far = h + a
            elapsed = 2880.0 - secs
            wall = ts(prev[7])
            fouls = {g["home"]["id"]: 0, g["away"]["id"]: 0}
            for (_, q) in p4[:k]:
                if is_team_foul(q[4]) and q[5] in fouls:
                    fouls[q[5]] += 1
            both = min(fouls.values()) >= 4
            later = [q for (_, q) in p4[k:] if q[1] > 60]
            shrink = any(abs(q[2] - q[3]) <= 10 for q in later)
            price = None
            if wall:
                key = (nick(g["home"]["name"]), nick(g["away"]["name"]))
                best = None
                for day in (g["date"], (datetime.fromisoformat(g["date"]) + timedelta(days=1)).strftime("%Y-%m-%d")):
                    qs = qidx.get((key, day))
                    if qs:
                        best = qs
                        break
                if best:
                    qs = sorted(x for x in best if x[0] >= wall)
                    if qs:
                        t0 = qs[0][0]
                        pair = {x[1]: x for x in qs if x[0] == t0}
                        if "over" in pair and "under" in pair and pair["over"][2] == pair["under"][2]:
                            price = (pair["over"][2], pair["over"][3], pair["under"][3], (t0 - wall).total_seconds())
            out.append({"day": g["date"], "T": T, "lead": lead, "to_go": final - so_far, "clock_only": so_far / elapsed * secs, "secs": secs, "ot": ot, "shrink": shrink,
                        "both": both, "total": final, "price": price})
    return out


def load_quotes(d):
    idx = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(d, "bq_*.jsonl.gz"))):
        for line in gzip.open(fp, "rt"):
            r = json.loads(line)
            if r["market"] == "totals" and r["segment"] == "full" and r["bookmaker"] == "draftkings" and r["line"] is not None and r["price"] is not None:
                cd = (ts(r["commence_time"]) - timedelta(hours=6)).strftime("%Y-%m-%d")  # US date of tip
                idx[((nick(r["home_team"]), nick(r["away_team"])), cd)].append((ts(r["captured_at"]), r["selection"], float(r["line"]), float(r["price"])))
    return idx


def boot(v, n=2000, seed=20270112):
    rnd = random.Random(seed)
    ms = sorted(S.fmean(rnd.choices(v, k=len(v))) for _ in range(n))
    return ms[int(.025 * n)], ms[int(.975 * n)]


def units(s, side):
    line, po, pu, _ = s["price"]
    if s["total"] == line:
        return None
    won = s["total"] < line if side == "under" else s["total"] > line
    return (dec(pu if side == "under" else po) - 1) if won else -1.0


def bn(lo, hi):
    return f"{lo}+" if hi == 999 else f"{lo}-{hi}"


def pcell(label, sel, side):
    u = [x for x in (units(r, side) for r in sel if r["price"]) if x is not None]
    if len(u) < 30:
        return f"{label}: {len(u):>3} games (under 30, not read)"
    l, h = boot(u)
    return f"{label}: {len(u):>3} games, {side} wins {sum(1 for x in u if x > 0)/len(u)*100:3.0f}%, ROI {S.fmean(u)*100:+5.1f}% [{l*100:+.0f},{h*100:+.0f}], gap {S.median(r['price'][3] for r in sel if r['price']):.0f}s" + ("" if len(u) >= 60 else " THIN")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp", required=True)
    ap.add_argument("--quotes-dir", required=True)
    a = ap.parse_args()
    games = [json.loads(l) for l in gzip.open(a.pbp, "rt")]
    rows = spots(games, load_quotes(a.quotes_dir))
    print(f"games with play-by-play {len(games)}  spots {len(rows)}  with a DraftKings pair after the spot {sum(1 for r in rows if r['price'])}\n")
    print("== Q1 FLOOR by lead and minute (period 4, all dates)")
    for T in TIMES:
        for lo, hi in BINS:
            sel = [r for r in rows if r["T"] == T and lo <= r["lead"] <= hi]
            if len(sel) < 5:
                print(f"{T//60}:00 left, lead {bn(lo, hi):<6} games {len(sel)}")
                continue
            d = [r["to_go"] - r["clock_only"] for r in sel]
            l, h = boot(d)
            sh = [r for r in sel if r["shrink"]]; ns = [r for r in sel if not r["shrink"]]
            ppm = lambda g: f"{S.fmean(r['to_go'] / (r['secs'] / 60) for r in g):.2f}" if g else "-"
            print(f"{T//60}:00 left, lead {bn(lo, hi):<6} games {len(sel):>4}  to-go {S.fmean(r['to_go'] for r in sel):6.1f}  clock-only {S.fmean(r['clock_only'] for r in sel):6.1f}  diff {S.fmean(d):+5.1f} [{l:+.1f},{h:+.1f}]"
                  f"  lead falls to <=10: {len(sh)/len(sel)*100:3.0f}% ({len(sh)})  pts/min shrank {ppm(sh)} / held {ppm(ns)}  OT {sum(r['ot'] for r in sel)}")
    print("\n== Q1 FLOOR, close games (lead <= 5) by BOTH teams with 4+ team fouls in period 4")
    for T in TIMES:
        for nm, f in (("both in penalty", lambda r: r["both"]), ("not both", lambda r: not r["both"])):
            sel = [r for r in rows if r["T"] == T and r["lead"] <= 5 and f(r)]
            if len(sel) >= 5:
                d = [r["to_go"] - r["clock_only"] for r in sel]; l, h = boot(d)
                print(f"{T//60}:00 left, close, {nm:<16} games {len(sel):>4}  diff {S.fmean(d):+5.1f} [{l:+.1f},{h:+.1f}]  OT {sum(r['ot'] for r in sel)}")
    print("\n== Q2 PRICE: UNDER by lead (DEV 10-20..11-30 | CONFIRM 12-01..12-25)")
    for T in TIMES:
        for nm, lo, hi in [(bn(*b), *b) for b in BINS] + [("15+ pooled", 15, 999)]:
            dev = [r for r in rows if r["T"] == T and lo <= r["lead"] <= hi and r["day"] <= "2026-11-30"]
            con = [r for r in rows if r["T"] == T and lo <= r["lead"] <= hi and r["day"] > "2026-11-30"]
            print(f"{T//60}:00 left, lead {nm:<10} | DEV " + pcell("", dev, "under") + " | CONFIRM " + pcell("", con, "under"))
    print("\n== Q2 PRICE: close-game (<=5) OVER by both teams in the penalty")
    for T in TIMES:
        for nm, f in (("CLOSE_BOTH", lambda r: r["both"]), ("CLOSE_NOT_BOTH", lambda r: not r["both"])):
            dev = [r for r in rows if r["T"] == T and r["lead"] <= 5 and f(r) and r["day"] <= "2026-11-30"]
            con = [r for r in rows if r["T"] == T and r["lead"] <= 5 and f(r) and r["day"] > "2026-11-30"]
            print(f"{T//60}:00 left {nm:<15} | DEV " + pcell("", dev, "over") + " | CONFIRM " + pcell("", con, "over"))


if __name__ == "__main__":
    main()
