"""Spot A (prereg amendment 3): men's NCAAB FIRST-HALF total at ~10:00 left in the half, against the REAL next DraftKings h1 total price (A1-A6).
Same inputs and rules as ncaab_late_totals_price_test.py; ledger files named ledger1_<date>.jsonl hold period-1 ticks. Settles on the period-1 score."""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import statistics as S
from collections import defaultdict

import ncaab_late_totals_price_test as t


def load(dirp):
    h1 = {}
    for fp in sorted(glob.glob(os.path.join(dirp, "sb_*.json"))):
        for g in json.load(open(fp)).get("games", []):
            hp, ap = g["home"].get("periods") or [], g["away"].get("periods") or []
            if g.get("live_state", {}).get("final") and hp and ap:
                h1[(g["home"]["name"], g["away"]["name"])] = hp[0] + ap[0]
    quotes = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(dirp, "bq_*.jsonl.gz"))):
        for line in gzip.open(fp, "rt"):
            r = json.loads(line)
            if r["market"] == "totals" and r["segment"] == "h1" and r["bookmaker"] == "draftkings" and r["line"] is not None and r["price"] is not None:
                quotes[r["event_id"]].append((t.ts(r["captured_at"]), r["selection"], float(r["line"]), float(r["price"])))
    ledger = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(dirp, "ledger1_*.jsonl"))):
        day = os.path.basename(fp)[8:18]
        for line in open(fp):
            r = json.loads(line)
            ledger[r["event_id"]].append((day, r))
    return h1, quotes, ledger


def spots(h1, quotes, ledger, T=600):
    out = []
    for ev, rows in ledger.items():
        rows.sort(key=lambda x: x[1]["recorded_at"])
        pick = None
        for day, r in rows:
            sa, rec = t.ts(r.get("live_state_as_of")), t.ts(r["recorded_at"])
            if r["state_clock_seconds"] > T or sa is None:
                continue
            if (rec - sa).total_seconds() > 120 or (r.get("quote_age_seconds") or 0) > 60:
                continue
            pick = (day, r, rec)
            break
        if not pick:
            continue
        day, r, rec = pick
        fin = h1.get((r["home_team"], r["away_team"]))
        qs = sorted(q for q in quotes.get(ev, []) if q[0] >= rec)
        if fin is None or not qs:
            continue
        t0 = qs[0][0]
        pair = {q[1]: q for q in qs if q[0] == t0}
        if "over" not in pair or "under" not in pair or pair["over"][2] != pair["under"][2]:
            continue
        line = pair["over"][2]
        elapsed = 1200.0 - r["state_clock_seconds"]
        so_far = r["state_home_score"] + r["state_away_score"]
        hot = so_far - line * elapsed / 1200.0
        out.append({"ev": ev, "day": day, "total": fin, "ot": False, "line": line, "po": pair["over"][3], "pu": pair["under"][3], "gap": (t0 - rec).total_seconds(),
                    "margin": abs(r["state_home_score"] - r["state_away_score"]), "hot": hot, "clock": r["state_clock_seconds"]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    a = ap.parse_args()
    h1, quotes, ledger = load(a.dir)
    sp = spots(h1, quotes, ledger)
    dev = [s for s in sp if s["day"] <= "2026-12-14"]
    con = [s for s in sp if s["day"] > "2026-12-14"]
    print(f"first-half finals {len(h1)}  events with DK h1 totals {len(quotes)}  priced spots: DEV {len(dev)}, CONFIRM {len(con)}; median clock {S.median(s['clock'] for s in sp):.0f}s")
    rules = [("A1 over, all", lambda s: True, "over"), ("A2 under, all", lambda s: True, "under"),
             ("A3 hot over (so far >= prorated line +4)", lambda s: s["hot"] >= 4, "over"), ("A4 hot under", lambda s: s["hot"] >= 4, "under"),
             ("A5 cold over (so far <= prorated line -4)", lambda s: s["hot"] <= -4, "over"), ("A6 cold under", lambda s: s["hot"] <= -4, "under")]
    for name, f, side in rules:
        print(t.cell(f"{name} | DEV", [s for s in dev if f(s)], side))
        print(t.cell(f"{name} | CONFIRM", [s for s in con if f(s)], side))
    print("-- mean (actual first-half total minus the DK h1 line), DEV / CONFIRM:", f"{S.fmean(s['total']-s['line'] for s in dev):+.2f} / {S.fmean(s['total']-s['line'] for s in con):+.2f}")


if __name__ == "__main__":
    main()
