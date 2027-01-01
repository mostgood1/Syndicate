"""Our 'false gaps' with the closing line, by back-to-back involvement (plan addendum, coordinator 2027-01-01 17:55Z). CHECK 2026-10-07..2026-12-13 only.
Side = the side our RAW number likes more than the close (gap = raw - close for that side, points of win probability); bet it at the LAST pre-puck-drop price of Fanatics and of the best bettable book
(not exchanges, not MyBookie). ML includes overtime and shootout. 'Vanishes' = the same side's gap after the frozen rest terms falls below the threshold (or flips).
    python scripts/nhl_rest_false_gaps.py --games G1 G2 --coef coefA5.json --pred PRED --quotes Q --box BOX"""
from __future__ import annotations

import argparse, glob, json, os, sys
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
from nhl_rest_travel_features import build  # noqa: E402
from nhl_shot_quality_build import load_boxes  # noqa: E402
import nhl_rest_travel_stage_bc as BC  # noqa: E402

ET = ZoneInfo("America/New_York")
BETTABLE = {"fanatics", "draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers", "bovada", "espnbet", "hardrockbet"}


def main():
    ap = argparse.ArgumentParser()
    for k in ("games", "coef", "pred", "quotes", "box"):
        ap.add_argument("--" + k, required=True, nargs="+" if k == "games" else None)
    a = ap.parse_args()
    sched = pd.DataFrame(build(*a.games))
    sched = sched[(sched.usable == 1) & (sched.day >= "2026-10-07") & (sched.day <= "2026-12-13")].copy()
    sched["rest_diff"] = sched.a_rest - sched.h_rest
    sched["miles_diff_k"] = (sched.a_miles - sched.h_miles) / 1000.0
    sched["tz_diff"] = sched.a_tz.abs() - sched.h_tz.abs()
    boxes = load_boxes(a.box, "2026-12-13")
    name2ab = {(d, h): v["home"] for (d, h), v in boxes.items()}
    raw = {}
    for p in glob.glob(os.path.join(a.pred, "*.csv")):
        try:
            d = pd.read_csv(p)
        except Exception:
            continue
        if len(d) == 0 or "p_home_ml_raw" not in d:
            continue
        for _, r in d.iterrows():
            ab = name2ab.get((str(r["date"]), r["home"]))
            if ab and pd.notna(r["p_home_ml_raw"]):
                raw[(str(r["date"]), ab)] = float(r["p_home_ml_raw"])
    last = {}
    for p in sorted(glob.glob(os.path.join(a.quotes, "*.jsonl"))):
        for l in open(p):
            if not l.strip():
                continue
            r = json.loads(l)
            if r["market"] != "h2h" or r["selection"] not in ("home", "away"):
                continue
            t, ct = datetime.fromisoformat(r["captured_at"].replace("Z", "+00:00")), datetime.fromisoformat(r["commence_time"].replace("Z", "+00:00"))
            if t > ct:
                continue
            ab = name2ab.get((str(ct.astimezone(ET).date()), r["home_team"]))
            if not ab:
                continue
            k = (str(ct.astimezone(ET).date()), ab, r["bookmaker"], r["selection"])
            if k not in last or t > last[k][0]:
                last[k] = (t, r["price"])
    games = {}
    for (day, ab, bk, sel), (t, pr) in last.items():
        games.setdefault((day, ab), {}).setdefault(bk, {})[sel] = pr
    b = dict(zip(["intercept"] + BC.COLS, json.load(open(a.coef))["frozen_b"]))
    rows = []
    for _, g in sched.iterrows():
        k = (g.day, g.home)
        bk = games.get(k)
        if k not in raw or not bk:
            continue
        nv = []
        for name in ("fanatics", "draftkings"):
            o = bk.get(name, {})
            if "home" in o and "away" in o:
                ph, pa = 1 / BC.dec(o["home"]), 1 / BC.dec(o["away"])
                nv.append(ph / (ph + pa))
        if not nv:
            continue
        close = float(np.mean(nv))
        shift = sum(b[t] * g[t] for t in BC.TERMS)
        new = 1 / (1 + np.exp(-(BC.logit(raw[k]) + shift)))
        side = "home" if raw[k] > close else "away"
        sign = 1 if side == "home" else -1
        win = float(g.hs > g["as"]) if side == "home" else float(g.hs < g["as"])
        fan = bk.get("fanatics", {}).get(side)
        best = max((BC.dec(v[side]) for n, v in bk.items() if n in BETTABLE and side in v), default=None)
        rows.append(dict(game=g.id, day=g.day, side=side, gap=sign * (raw[k] - close) * 100, gap_new=sign * (new - close) * 100, b2b=int(g.h_b2b or g.a_b2b),
                         b2b_on_our_side=int((g.h_b2b if side == "home" else g.a_b2b) == 1), b2b_on_other=int((g.a_b2b if side == "home" else g.h_b2b) == 1),
                         win=win, dec_fan=BC.dec(fan) if fan is not None else np.nan, dec_best=best))
    df = pd.DataFrame(rows)
    out = {"games": int(len(df))}
    rng = np.random.default_rng(7)

    def roi(sub, col):
        s = sub[sub[col].notna()]
        if len(s) < 15:
            return {"bets": int(len(s))}
        r = (s.win * s[col] - 1).values
        m = r[rng.integers(0, len(r), (2000, len(r)))].mean(1)
        return {"bets": int(len(s)), "roi_pct": round(float(r.mean() * 100), 1), "ci95": [round(float(np.percentile(m, 2.5) * 100), 1), round(float(np.percentile(m, 97.5) * 100), 1)]}
    for thr in (2.0, 3.0, 5.0):
        gap = df[df.gap >= thr]
        cell = {"gaps": int(len(gap)), "gaps_with_b2b_either": int(gap.b2b.sum()), "vanish_after_rest_terms": int((gap.gap_new < thr).sum()),
                "vanish_among_b2b": int(((gap.gap_new < thr) & (gap.b2b == 1)).sum()), "vanish_among_no_b2b": int(((gap.gap_new < thr) & (gap.b2b == 0)).sum())}
        for nm, sub in (("all", gap), ("b2b_either", gap[gap.b2b == 1]), ("b2b_on_our_side", gap[gap.b2b_on_our_side == 1]), ("b2b_on_other_side", gap[gap.b2b_on_other == 1]), ("no_b2b", gap[gap.b2b == 0]),
                        ("vanish_with_rest", gap[gap.gap_new < thr]), ("stay_with_rest", gap[gap.gap_new >= thr])):
            cell[nm] = {"fanatics": roi(sub, "dec_fan"), "best_book": roi(sub, "dec_best"), "win_rate": round(float(sub.win.mean()), 3) if len(sub) else None}
        out[f"gap>={thr}pp"] = cell
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
