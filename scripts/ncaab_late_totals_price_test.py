"""Q2 for the men's 5:00-left spots (prereg_2026-12-26_ncaab_totals_timing.md, B1-B4): did over / under win against the REAL next DraftKings full-game
total after the vig? Inputs (read-only copies of the live box files): ledger rows (state clock/score at each tick), book_quotes (DraftKings own line + American prices
with capture time), scoreboard files (finals incl. OT). One spot per game: the first ledger row with clock <= T in period 2, state age <= 120 s and quote age <= 60 s.
The price is the FIRST DraftKings over/under pair captured after that row; its gap in seconds is reported. DEV = 12-08..12-14, CONFIRM = 12-15..12-21. Bonus is not here
(the ledger holds no fouls). Bootstrap by game, 2,000 draws, seed 20270112."""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import random
import statistics as S
from collections import defaultdict
from datetime import datetime


def ts(s):
    return datetime.fromisoformat(s.replace(" ", "T").replace("Z", "+00:00")) if s else None


def dec(american):
    return 1 + (american / 100 if american > 0 else 100 / -american)


def load(dirp):
    finals = {}
    for fp in sorted(glob.glob(os.path.join(dirp, "sb_*.json"))):
        for g in json.load(open(fp)).get("games", []):
            if g.get("live_state", {}).get("final"):
                finals[(g["home"]["name"], g["away"]["name"])] = (g["home"]["score"] + g["away"]["score"], len(g["home"].get("periods") or []) > 2)
    quotes = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(dirp, "bq_*.jsonl.gz"))):
        for line in gzip.open(fp, "rt"):
            r = json.loads(line)
            if r["market"] == "totals" and r["segment"] == "full" and r["bookmaker"] == "draftkings" and r["line"] is not None and r["price"] is not None:
                quotes[r["event_id"]].append((ts(r["captured_at"]), r["selection"], float(r["line"]), float(r["price"])))
    ledger = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(dirp, "ledger_*.jsonl"))):
        day = os.path.basename(fp)[7:17]
        for line in open(fp):
            r = json.loads(line)
            ledger[r["event_id"]].append((day, r))
    return finals, quotes, ledger


def spots(finals, quotes, ledger, T):
    out = []
    for ev, rows in ledger.items():
        rows.sort(key=lambda t: t[1]["recorded_at"])
        pick = None
        for day, r in rows:
            sa = ts(r.get("live_state_as_of")); rec = ts(r["recorded_at"])
            if r.get("state_clock_seconds") is None or r["state_clock_seconds"] > T or sa is None:
                continue
            if (rec - sa).total_seconds() > 120 or (r.get("quote_age_seconds") or 0) > 60:
                continue
            pick = (day, r, rec)
            break
        if not pick:
            continue
        day, r, rec = pick
        fin = finals.get((r["home_team"], r["away_team"]))
        if not fin:
            continue
        qs = sorted(q for q in quotes.get(ev, []) if q[0] >= rec)
        if not qs:
            continue
        t0 = qs[0][0]
        pair = {q[1]: q for q in qs if q[0] == t0}
        if "over" not in pair or "under" not in pair or pair["over"][2] != pair["under"][2]:
            continue
        margin = abs(r["state_home_score"] - r["state_away_score"])
        out.append({"ev": ev, "day": day, "margin": margin, "clock": r["state_clock_seconds"], "total": fin[0], "ot": fin[1], "line": pair["over"][2],
                    "po": pair["over"][3], "pu": pair["under"][3], "gap": (t0 - rec).total_seconds()})
    return out


def units(s, side):
    if s["total"] == s["line"]:
        return None
    won = (s["total"] > s["line"]) if side == "over" else (s["total"] < s["line"])
    return (dec(s["po"] if side == "over" else s["pu"]) - 1) if won else -1.0


def boot(vals, n=2000, seed=20270112):
    rnd = random.Random(seed)
    ms = sorted(S.fmean(rnd.choices(vals, k=len(vals))) for _ in range(n))
    return ms[int(.025 * n)], ms[int(.975 * n)]


def cell(name, rows, side):
    u = [x for x in (units(s, side) for s in rows) if x is not None]
    if len(u) < 2:
        return f"{name:<44} n={len(u)}"
    lo, hi = boot(u)
    hit = sum(1 for x in u if x > 0) / len(u)
    return f"{name:<44} games {len(u):>4}  {side} wins {hit*100:5.1f}%  ROI {S.fmean(u)*100:+6.1f}% [{lo*100:+.1f}, {hi*100:+.1f}]  median gap {S.median(s['gap'] for s in rows):4.0f}s"


RULES = [("B2 close (<=5) over", lambda m: m <= 5, "over"), ("B3 margin 6-14 over (exploratory)", lambda m: 6 <= m <= 14, "over"),
         ("B4 margin 20+ under (exploratory)", lambda m: m >= 20, "under"), ("all games over", lambda m: True, "over"), ("all games under", lambda m: True, "under")]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    a = ap.parse_args()
    finals, quotes, ledger = load(a.dir)
    print(f"finals {len(finals)}  events with DraftKings full totals {len(quotes)}  ledger events {len(ledger)}")
    for T in (420, 360, 300, 240):
        sp = spots(finals, quotes, ledger, T)
        dev = [s for s in sp if s["day"] <= "2026-12-14"]; con = [s for s in sp if s["day"] > "2026-12-14"]
        print(f"\n===== spot: first tick with <= {T/60:.0f}:00 left (games with a priced spot: DEV {len(dev)}, CONFIRM {len(con)}, OT {sum(s['ot'] for s in sp)})")
        for name, f, side in RULES:
            print(cell(f"{name} | DEV", [s for s in dev if f(s["margin"])], side))
            print(cell(f"{name} | CONFIRM", [s for s in con if f(s["margin"])], side))
    sp = spots(finals, quotes, ledger, 300)
    print("\n===== B4 at bigger margins, 5:00 spot (exploratory), all dates")
    for m in (15, 18, 20, 25):
        print(cell(f"margin >= {m} under", [s for s in sp if s["margin"] >= m], "under"))


if __name__ == "__main__":
    main()
