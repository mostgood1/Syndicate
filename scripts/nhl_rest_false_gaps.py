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
    recs = []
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
        rec = dict(game=g.id, raw=raw[k], close=float(np.mean(nv)), b2b=int(g.h_b2b or g.a_b2b), win_home=float(g.hs > g["as"]))
        for side in ("home", "away"):
            f = bk.get("fanatics", {}).get(side)
            rec[f"dec_fan_{side}"] = BC.dec(f) if f is not None else np.nan
            rec[f"dec_best_{side}"] = max((BC.dec(v[side]) for n, v in bk.items() if n in BETTABLE and side in v), default=np.nan)
        for var, terms in (("all7", BC.TERMS), ("two", ["h_b2b", "a_b2b"])):
            sh = sum(b[t] * g[t] for t in terms)
            rec[f"new_{var}"] = 1 / (1 + np.exp(-(BC.logit(raw[k]) + sh)))
        recs.append(rec)
    df = pd.DataFrame(recs)
    rng = np.random.default_rng(7)

    def bet(df_, side_col, col):
        win = np.where(df_[side_col] == "home", df_.win_home, 1 - df_.win_home)
        dec_ = np.where(df_[side_col] == "home", df_[f"{col}_home"], df_[f"{col}_away"])
        ok = ~np.isnan(dec_)
        r = (win * dec_ - 1)[ok]
        if len(r) < 10:
            return {"bets": int(len(r))}
        m = r[rng.integers(0, len(r), (2000, len(r)))].mean(1)
        return {"bets": int(len(r)), "roi_pct": round(float(r.mean() * 100), 1), "ci95": [round(float(np.percentile(m, 2.5) * 100), 1), round(float(np.percentile(m, 97.5) * 100), 1)], "win_rate": round(float(win[ok].mean()), 3)}
    out = {"games": int(len(df))}
    THR = 3.0
    df["side_old"] = np.where(df.raw > df.close, "home", "away")
    df["gap_old"] = np.where(df.side_old == "home", df.raw - df.close, df.close - df.raw) * 100
    for var in ("all7", "two"):
        new = df[f"new_{var}"]
        df["side_new"] = np.where(new > df.close, "home", "away")
        df["gap_new_any"] = np.where(df.side_new == "home", new - df.close, df.close - new) * 100
        df["gap_new_oldside"] = np.where(df.side_old == "home", new - df.close, df.close - new) * 100
        old = df.gap_old >= THR
        sets = {"old_gaps": df[old], "vanish": df[old & (df.gap_new_oldside < THR)], "stay": df[old & (df.gap_new_oldside >= THR) & (df.side_new == df.side_old)],
                "flip_side": df[old & (df.gap_new_oldside >= THR) & (df.side_new != df.side_old)],
                "new_gaps": df[~old & (df.gap_new_any >= THR)]}
        res = {}
        for nm, sub in sets.items():
            cell = {"games": int(len(sub)), "b2b_games": int(sub.b2b.sum())}
            for grp, ss in (("all", sub), ("b2b", sub[sub.b2b == 1]), ("no_b2b", sub[sub.b2b == 0])):
                sc = "side_new" if nm in ("new_gaps", "flip_side") else "side_old"
                cell[grp] = {"fanatics": bet(ss, sc, "dec_fan"), "best_book": bet(ss, sc, "dec_best")}
            res[nm] = cell
        out[var] = res
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
