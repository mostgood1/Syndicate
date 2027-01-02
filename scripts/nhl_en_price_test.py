"""Price tests 1 and 2 of .syndicate/findings_2027-01-02_nhl_empty_net_price_test.md (rules written first).
Live ledger state rows + live quote log + play-by-play results, 2026-11-09..2026-12-13. 12-14 on is never read."""
from __future__ import annotations

import argparse, bisect, glob, json, os, sys
from collections import defaultdict
from datetime import datetime, timedelta

import numpy as np

HERE = os.path.dirname(__file__)
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import nhl_ice_leads as L  # noqa: E402
from nhl_shot_quality_build import load_boxes  # noqa: E402

CUT = "2026-11-15"
LAST = "2026-12-13"
BOOKS = ("draftkings", "fanatics")


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def dec(p):
    return 1 + p / 100 if p > 0 else 1 + 100 / -p


def roi_block(rows):
    """rows: (win, dec_odds). Flat 1 unit."""
    if not rows:
        return {"bets": 0}
    r = np.array([(d - 1) if w else -1.0 for w, d in rows])
    b = L.boot(r)
    return {"bets": len(rows), "wins": int(sum(w for w, _ in rows)), "hit_rate": round(float(np.mean([w for w, _ in rows])), 3),
            "implied_at_price": round(float(np.mean([1 / d for _, d in rows])), 3), "roi": b[0], "roi_ci95": [b[1], b[2]]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp", required=True)
    ap.add_argument("--led", required=True)
    ap.add_argument("--quotes", required=True)
    ap.add_argument("--box", required=True)
    ap.add_argument("--delay", type=int, default=40)
    a = ap.parse_args()
    boxes = load_boxes(a.box, LAST)
    name2ab = {(d, h): v["home"] for (d, h), v in boxes.items()}
    games = {}
    for f in glob.glob(os.path.join(a.pbp, "*.json")):
        try:
            p = json.load(open(f))
        except ValueError:
            continue
        d = (p.get("gameDate") or "")[:10]
        if d > LAST or str(p.get("gameType")) != "2":
            continue
        g = L.parse(p)
        games[(d, g["home"])] = g
    # ledger rows per event
    ev_rows = defaultdict(list)
    meta = {}
    for f in sorted(glob.glob(os.path.join(a.led, "*.jsonl"))):
        for l in open(f):
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r["date"] > LAST:
                continue
            if "state_period" not in r:      # the 11-09..11-16 (v6) rows: score + progress fraction, no period clock
                pf, hs, as_ = r.get("progress_fraction"), r.get("home_score"), r.get("away_score")
                if pf is None or hs is None or as_ is None or r.get("market") != "h2h":
                    continue
                el = min(3600.0, float(pf) * 3600.0)
                per = 1 + int(el // 1200) if el < 3600 else 3
                r = {**r, "state_period": min(per, 3), "state_clock_seconds": int(1200 - (el - 1200 * (min(per, 3) - 1))),
                     "state_home_score": hs, "state_away_score": as_}
            ev_rows[r["event_id"]].append(r)
            meta[r["event_id"]] = (r["date"], r["home_team"])
    # picks
    picks = []   # (event, mark, row, leader_side, game)
    for ev, rows in ev_rows.items():
        d, hn = meta[ev]
        hab = name2ab.get((d, hn))
        g = games.get((d, hab))
        if g is None:
            continue
        rows.sort(key=lambda r: r["live_state_as_of"])
        for mark in (600, 300):
            for r in rows:
                if r["state_period"] == 3 and r["state_clock_seconds"] <= mark:
                    diff = r["state_home_score"] - r["state_away_score"]
                    if abs(diff) == 1:
                        picks.append((ev, f"lead1_{mark}", r, "home" if diff > 0 else "away", g))
                    break
        for per in (2, 3):
            for r in rows:
                if r["state_period"] == per and r["state_clock_seconds"] <= 150:
                    picks.append((ev, f"edge_p{per}", r, None, g))
                    break
    need = {p[0] for p in picks}
    # quotes for those events, live only
    q = defaultdict(list)
    for f in sorted(glob.glob(os.path.join(a.quotes, "*.jsonl"))):
        if os.path.basename(f)[:10] < "2026-11-08":
            continue
        for l in open(f):
            if '"event_id"' not in l:
                continue
            try:
                r = json.loads(l)
            except ValueError:
                continue
            if r["event_id"] in need and r["bookmaker"] in BOOKS and r["captured_at"] > r["commence_time"] and r["market"] in ("spreads", "totals"):
                q[r["event_id"]].append(r)
    for ev in q:
        q[ev].sort(key=lambda r: r["captured_at"])
    out = defaultdict(lambda: {"choose": [], "judge": []})
    delays = []
    for ev, mark, row, lead, g in picks:
        t0 = ts(row["live_state_as_of"]) + timedelta(seconds=a.delay)
        rows = [r for r in q.get(ev, []) if ts(r["captured_at"]) >= t0]
        if not rows:
            out[mark + "_noquote"]["judge" if g["date"] > CUT else "choose"].append(1)
            continue
        # first capture per book at/after t0
        first = {}
        for r in rows:
            first.setdefault((r["bookmaker"], r["market"], r["selection"], r["line"]), r)
        ws = "judge" if g["date"] > CUT else "choose"
        gt = g["hs"] + g["as"] + (1 if g["hs"] == g["as"] else 0)
        if mark.startswith("lead1"):
            # A: leader -1.5
            best = None
            for (bk, mk, sel, ln), r in first.items():
                if mk == "spreads" and sel == lead and ln == -1.5 and ts(r["captured_at"]) - t0 < timedelta(minutes=10):
                    if best is None or r["price"] > best["price"]:
                        best = r
            if best is not None:
                m = (g["hs"] - g["as"]) if lead == "home" else (g["as"] - g["hs"])
                out[mark + "_A_leader_-1.5"][ws].append((1 if m >= 2 else 0, dec(best["price"])))
                delays.append((ts(best["captured_at"]) - ts(row["live_state_as_of"])).total_seconds())
            else:
                out[mark + "_A_noline"][ws].append(1)
            # B: over at main total
            ov = [(abs(dec(r["price"]) - 1.91), r) for (bk, mk, sel, ln), r in first.items() if mk == "totals" and sel == "over" and ts(r["captured_at"]) - t0 < timedelta(minutes=10)]
            if ov:
                r = min(ov, key=lambda x: x[0])[1]
                if gt != r["line"]:
                    out[mark + "_B_over_main"][ws].append((1 if gt > r["line"] else 0, dec(r["price"])))
        else:
            ov = [(abs(dec(r["price"]) - 1.91), r) for (bk, mk, sel, ln), r in first.items() if mk == "totals" and sel == "over" and ts(r["captured_at"]) - t0 < timedelta(minutes=10)]
            if ov:
                r = min(ov, key=lambda x: x[0])[1]
                if gt != r["line"]:
                    out[mark + "_over_main"][ws].append((1 if gt > r["line"] else 0, dec(r["price"])))
                # goals left in the period vs the book's remaining expectation
    res = {}
    for k, v in sorted(out.items()):
        if k.endswith("noquote") or k.endswith("noline"):
            res[k] = {w: len(x) for w, x in v.items()}
        else:
            res[k] = {w: roi_block(x) for w, x in v.items()}
    res["quote_delay_seconds_mean_median"] = [round(float(np.mean(delays)), 1), round(float(np.median(delays)), 1)] if delays else None
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
