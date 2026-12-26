"""Price check for two NFL ideas at real DraftKings / Fanatics prices (full-game and first-half totals), 2026, 149 games.

  python scripts/nfl_drive_bets_grade.py --quotes DIR --pbp PBP_2026.csv.gz [--out PATH]

A. OVER AFTER A TOUCHDOWN. One bet per touchdown drive, book and segment. Quote #0 = the book's first posted change strictly after the drive's last play, quote #1 = the next
   one. Both posted within 300 s of the last play, and seen at least 60 s before the segment ended. Over at that quote's line and over price. Push void.
B. UNDER DURING A DRIVE (before it ends). One bet per drive (not the last drive of a half), book and segment, UNDER at the line and under price the book showed when the drive
   STARTED (its latest quote, updated within 180 s, seen within 120 s of its update; first-half bets only on first-half drives). Groups: 'stalled' = the previous drive ended with no
   points and gained 15 yards or less (any team); 'empty' = previous drive ended with no points (any); 'other' = everything else. Graded two ways:
     bet itself:  win rate and return at the start price vs the final;
     one drive later: the book's line at the START OF THE NEXT DRIVE minus the line we bought (negative = the line moved in the under's favour), and the return of WAITING:
     buying the under at the next drive's start instead (same book).
Flat 1 unit, quoted American price, no vig removal. Ranges: bootstrap by game, 2,000 draws.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from nfl_drive_line_move import load_pbp, load_quotes  # noqa: E402

BOOKS = ("draftkings", "fanatics")


def dec(p):
    return 1 + (100.0 / -p if p < 0 else p / 100.0)


def ci(x, groups, n=2000):
    x = np.asarray(x, float); groups = np.asarray(groups)
    u = np.unique(groups); by = {k: x[groups == k] for k in u}; rng = np.random.default_rng(0)
    m = [np.concatenate([by[k] for k in rng.choice(u, len(u))]).mean() for _ in range(n)]
    return float(x.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def quotes_of(bk, book):
    s = bk.a.get(book)
    if not s:
        return []
    return [(s["tt"][i], s["seen"][i], s["line"][i], s["over"][i], s["under"][i]) for i in range(len(s["tt"]))]


def quote_in_effect(q, t, max_age=180.0):
    best = None
    for u, seen, L, o, un in q:
        if u > t:
            break
        best = (u, seen, L, o, un)
    if best is None or t - best[0] > max_age or best[1] - best[0] > 120.0 or best[3] is None or best[4] is None:
        return None
    return best


def after(q, t, nth):
    c = [x for x in q if x[0] > t and x[3] is not None and x[4] is not None]
    return c[nth] if len(c) > nth else None


def summarize(name, X, extra=""):
    X = X[X.res != "push"]
    if len(X) < 10:
        print(f"{name}: only {len(X)} bets"); return None
    w = ci((X.res == "win").astype(float).values, X.gid.values); r = ci(X.pnl.values, X.gid.values)
    be = float(np.mean([1 / dec(p) for p in X.price]))
    print(f"{name:42s} bets {len(X):5d} games {X.gid.nunique():3d}  win {w[0]:.3f} [{w[1]:.3f},{w[2]:.3f}]  break-even {be:.3f}  return {r[0]:+.4f} [{r[1]:+.4f},{r[2]:+.4f}] {extra}")
    return {"bets": int(len(X)), "games": int(X.gid.nunique()), "win": [round(v, 3) for v in w], "breakeven": round(be, 3), "return": [round(v, 4) for v in r]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--quotes", required=True); ap.add_argument("--pbp", required=True); ap.add_argument("--out"); a = ap.parse_args()
    games = load_pbp(a.pbp); quotes = load_quotes(a.quotes, games)
    out = {"A_over_after_td": {}, "B_under_before": {}}
    rowsA, rowsB = [], []
    for (gid, seg), bk in quotes.items():
        g = games[gid]
        final = g["final"] if seg == "full" else g["h1final"]
        if final is None:
            continue
        seg_end = float(g["t"][-1]) if seg == "full" else float(g["t"][np.where(g["gsr"] > 1800)[0][-1]])
        drs = sorted(g["drives"], key=lambda d: d["ts"])
        for book in BOOKS:
            q = quotes_of(bk, book)
            if not q:
                continue
            for i, d in enumerate(drs):
                if seg == "h1" and d["half"] != 1:
                    continue
                # ---- A: over after a touchdown
                if d["cls"] == 2:
                    for nth in (0, 1):
                        x = after(q, d["t"], nth)
                        if x and x[0] - d["t"] <= 300 and x[1] <= seg_end - 60:
                            win = final > x[2]
                            res = "push" if final == x[2] else ("win" if win else "loss")
                            rowsA.append({"gid": gid, "seg": seg, "book": book, "nth": nth, "line": x[2], "price": x[3], "res": res, "pnl": 0.0 if res == "push" else (dec(x[3]) - 1 if win else -1.0), "lag": x[0] - d["t"]})
                # ---- B: under at the drive start
                if i == 0 or i + 1 >= len(drs):
                    continue
                nxt = drs[i + 1]
                if seg == "h1" and nxt["half"] != 1:
                    continue
                s0 = quote_in_effect(q, d["ts"] - 5)
                s1 = quote_in_effect(q, nxt["ts"] - 5)
                if not s0 or not s1 or s0[4] is None or s1[4] is None:
                    continue
                prev = drs[i - 1]
                grp = "stalled" if (prev["cls"] == 0 and prev["yds"] <= 15) else "other"
                grp2 = "empty" if prev["cls"] == 0 else "scored"
                def res_of(L, p):
                    if final == L:
                        return "push", 0.0
                    return ("win", dec(p) - 1) if final < L else ("loss", -1.0)
                r0, p0 = res_of(s0[2], s0[4]); r1, p1 = res_of(s1[2], s1[4])
                rowsB.append({"gid": gid, "seg": seg, "book": book, "grp": grp, "grp2": grp2, "line0": s0[2], "price": s0[4], "res": r0, "pnl": p0, "line1": s1[2], "price1": s1[4], "res1": r1, "pnl1": p1,
                              "move": s1[2] - s0[2], "dcls": d["cls"], "final": final})
    A = pd.DataFrame(rowsA); B = pd.DataFrame(rowsB)
    print("######## A. OVER after a touchdown")
    for seg in ("full", "h1"):
        for book in BOOKS:
            for nth in (0, 1):
                X = A[(A.seg == seg) & (A.book == book) & (A.nth == nth)] if len(A) else A
                r = summarize(f"{seg} {book} quote#{nth}", X, f"median lag {X.lag.median():.0f}s" if len(X) else "")
                if r:
                    out["A_over_after_td"][f"{seg}|{book}|{nth}"] = r
    print("\n######## B. UNDER at the drive's start price (before the drive ends)")
    for seg in ("full", "h1"):
        for book in BOOKS:
            S = B[(B.seg == seg) & (B.book == book)] if len(B) else B
            for grp, X in (("stalled previous drive", S[S.grp == "stalled"]), ("other drives", S[S.grp == "other"]), ("previous drive empty (any)", S[S.grp2 == "empty"]), ("previous drive scored", S[S.grp2 == "scored"])):
                r = summarize(f"{seg} {book} {grp}", X)
                if r:
                    out["B_under_before"][f"{seg}|{book}|{grp}"] = r
                if len(X) >= 10:
                    mv = ci(X.move.values, X.gid.values)
                    # waiting: buy the under at the next drive's start instead
                    Y = X.assign(res=X.res1, pnl=X.pnl1, price=X.price1)
                    Y = Y[Y.res != "push"]
                    wt = ci(Y.pnl.values, Y.gid.values) if len(Y) >= 10 else (float("nan"),) * 3
                    print(f"{'':42s} line one drive later minus line bought: {mv[0]:+.2f} [{mv[1]:+.2f},{mv[2]:+.2f}] (negative = moved the under's way);  WAIT and buy the under then: return {wt[0]:+.4f} [{wt[1]:+.4f},{wt[2]:+.4f}]")
                    if r:
                        r["line_move_one_drive_later"] = [round(v, 2) for v in mv]; r["wait_return"] = [round(v, 4) for v in wt]
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
