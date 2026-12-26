"""Grade the frozen NBA quarter-total pace rule (scripts/nba_pace_rule_frozen.md) at real DraftKings / Fanatics prices.

  python scripts/nba_pace_rule_grade.py [--cache DIR] [--since YYYY-MM-DD] [--out PATH]

Uses the cache written by scripts/nba_line_form_study.py (games.pkl: per-game book quotes + ESPN timeline; samples.pkl: the 150-second samples with the consensus
line and pace_excess). For each game and quarter the FIRST sample with |pace_excess| >= 6 gives one bet; the price is the chosen book's SECOND quote strictly after the
sample time (posted within 300 s, >= 90 s of the quarter left when seen). 1 unit flat, quoted American price, push void. In-sample on the data the rule came from
(--since 2026-12-26 gives the forward test); range = bootstrap by game, 2,000 draws.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

HOT, COLD = 6.0, -6.0
NTH = 1  # 0 = the first quote after the sample, 1 = the second (the frozen rule)
BOOKS = ("draftkings", "fanatics")


def dec(p: float) -> float:
    return 1 + (100.0 / -p if p < 0 else p / 100.0)


def pick_quote(quotes, seg: str, book: str, t: float, q_end_t: float):
    """The book's second quote strictly after t, posted within 300 s of t, seen with >= 90 s of the quarter left."""
    qs = sorted({(u, line, seen, o, un) for s, b, u, line, seen, o, un in quotes if s == seg and b == book and u > t})
    # collapse line/price legs that share an update time into one quote (over and under rows)
    byu: dict = {}
    for u, line, seen, o, un in qs:
        d = byu.setdefault((u, line), {"seen": seen, "o": None, "u": None})
        d["o"] = o if o is not None else d["o"]; d["u"] = un if un is not None else d["u"]
    keys = sorted(byu)
    if len(keys) <= NTH:
        return None
    u, line = keys[NTH]
    d = byu[(u, line)]
    if u - t > 300 or d["seen"] > q_end_t - 90:
        return None
    return {"u": u, "line": line, "over": d["o"], "under": d["u"], "seen": d["seen"]}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--cache", default=str(Path.home() / "ledgers/nba_espn")); ap.add_argument("--since"); ap.add_argument("--out"); ap.add_argument("--nth", type=int, default=1); a = ap.parse_args()
    global NTH
    NTH = a.nth
    cache = Path(a.cache)
    games = pd.read_pickle(str(cache / "games.pkl")); S = pd.read_pickle(str(cache / "samples.pkl"))
    S = S[S.seg.str.startswith("q") & (S.left_s >= 240)].copy()
    S["sig"] = np.where(S.pace_excess >= HOT, 1, np.where(S.pace_excess <= COLD, -1, 0))
    S = S[S.sig != 0].sort_values("t")
    first = S.groupby(["gid", "seg"], as_index=False).first()
    rows = []
    for _, r in first.iterrows():
        g = games[r.gid]
        if a.since and g["commence"][:10] < a.since:
            continue
        tl = g["tl"]; qn = int(r.seg[1])
        qpl = [p for p in tl if p["per"] == qn]
        if not qpl:
            continue
        q_end_t = qpl[-1]["t"]
        base = tl[[p["per"] for p in tl].index(qn) - 1] if qn > 1 else {"h": 0, "a": 0}
        q_final = (qpl[-1]["h"] + qpl[-1]["a"]) - (base["h"] + base["a"])
        for book in BOOKS:
            q = pick_quote(g["q"], r.seg, book, r.t, q_end_t)
            if q is None:
                continue
            price = q["over"] if r.sig > 0 else q["under"]
            if price is None:
                continue
            if q_final == q["line"]:
                pnl = 0.0; res = "push"
            else:
                win = (q_final > q["line"]) if r.sig > 0 else (q_final < q["line"])
                pnl = dec(price) - 1 if win else -1.0; res = "win" if win else "loss"
            rows.append({"gid": r.gid, "seg": r.seg, "book": book, "side": "over" if r.sig > 0 else "under", "line": q["line"], "price": price, "consensus": r.L,
                         "pace_excess": r.pace_excess, "final": q_final, "pnl": pnl, "res": res, "resid_vs_consensus": q_final - r.L, "lag_s": q["u"] - r.t})
    B = pd.DataFrame(rows)
    out = {}
    for name, X in (("draftkings", B[B.book == "draftkings"]), ("fanatics", B[B.book == "fanatics"]),
                    ("rule (DraftKings, else Fanatics)", B.sort_values("book").drop_duplicates(["gid", "seg"], keep="first") if len(B) else B)):
        X = X[X.res != "push"] if len(X) else X
        if len(X) < 10:
            print(f"{name}: only {len(X)} bets"); continue
        w = (X.res == "win").mean(); roi = X.pnl.mean()
        gids = X.gid.unique(); by = {g: X[X.gid == g].pnl.values for g in gids}; rng = np.random.default_rng(0)
        boots = [np.concatenate([by[g] for g in rng.choice(gids, len(gids))]).mean() for _ in range(2000)]
        wins_by = {g: (X[X.gid == g].res == "win").values for g in gids}
        wboots = [np.concatenate([wins_by[g] for g in rng.choice(gids, len(gids))]).mean() for _ in range(2000)]
        bysid = X.groupby("side").agg(n=("pnl", "size"), win=("res", lambda s: (s == "win").mean()), roi=("pnl", "mean")).round(3).to_dict("index")
        out[name] = {"bets": int(len(X)), "games": int(len(gids)), "win_rate": round(float(w), 3), "win_ci": [round(float(np.percentile(wboots, 2.5)), 3), round(float(np.percentile(wboots, 97.5)), 3)],
                     "roi": round(float(roi), 4), "roi_ci": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
                     "mean_price_dec": round(float(np.mean([dec(p) for p in X.price])), 3), "breakeven": round(float(np.mean([1 / dec(p) for p in X.price])), 3), "by_side": bysid,
                     "median_lag_s": round(float(X.lag_s.median()), 0), "mean_resid_vs_consensus": round(float(X.resid_vs_consensus.mean()), 2)}
        print(f"\n{name}: {len(X)} bets in {len(gids)} games ({'forward since ' + a.since if a.since else 'IN-SAMPLE'})")
        print(f"  win rate {w:.3f} [{out[name]['win_ci'][0]:.3f}, {out[name]['win_ci'][1]:.3f}]  break-even {out[name]['breakeven']:.3f}  return {roi:+.4f} per unit [{out[name]['roi_ci'][0]:+.4f}, {out[name]['roi_ci'][1]:+.4f}]  median lag {out[name]['median_lag_s']:.0f}s")
        print(f"  by side {bysid}")
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main()
