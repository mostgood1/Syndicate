"""NHL idea 1, STEP 0: does the live price lag the chances so far? Plan: .syndicate/findings_2027-01-01_nhl_live_chances_goalie_news_plan.md

xG: a fixed distance/angle/rebound/power-play logistic fit on 2025-26 unblocked attempts (prior season, so no 2026-27 game is in it). State and score at the snapshot come from the live ledger,
chances from the league's attempt file up to that game clock, price from the fleet quote log. Snapshots: first ledger state with >= 20:00 (and >= 40:00) played, within 2 minutes.
Entry = the first quote of each book captured at least DELAY seconds after the snapshot (a realistic bet delay). STANDING = the next quote after that is unchanged (line and both prices), i.e. the
price was not merely a quote that had not refreshed. Outcome: FINAL score with overtime and the shootout goal (books' convention).
Step 0 (primary, frozen): slope b of (outcome - no-vig probability) on xG per 20 played minutes (z-scored on the fit window), controlling for goals minus xG so far, game-clustered bootstrap.
    python scripts/nhl_live_chances_step0.py --att att.csv.gz --att-prev shots2025.csv.gz --led LEDDIR --quotes QDIR --box BOXDIR --end 2026-11-30
"""
from __future__ import annotations

import argparse, glob, json, os, sys, datetime as dt
from collections import defaultdict

import numpy as np
import pandas as pd
from scipy.optimize import minimize

sys.path.insert(0, os.path.dirname(__file__))
from nhl_shot_quality_build import load_boxes  # noqa: E402

DELAY, STALE = 60, 180
BOOKS = ("fanatics", "draftkings")


def ts(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def dec(p):
    return 1 + p / 100 if p > 0 else 1 + 100 / -p


def xg_features(a):
    a = a[(a.event != "blocked-shot") & (a.empty_net == 0) & a.distance_ft.notna()].copy()
    rb = (a.seconds_since_prev_attempt_same_team.fillna(99) <= 3).astype(float)
    pp = (a.skaters_for > a.skaters_against).astype(float)
    X = np.column_stack([np.ones(len(a)), a.distance_ft / 30, (a.distance_ft / 30) ** 2, a.angle_deg / 45, rb, pp])
    return a, X


def fit_xg(a):
    a, X = xg_features(a)
    y = (a.event == "goal").astype(float).values

    def f(b):
        e = X @ b
        return (np.logaddexp(0, e) - y * e).sum() + 0.5 * 1.0 * (b[1:] @ b[1:]), X.T @ (1 / (1 + np.exp(-e)) - y) + np.r_[0, b[1:]]
    return minimize(f, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B").x


def boot_slope(df, xcols, ycol, n=2000, seed=7):
    games = df["game_id"].values
    ug = np.unique(games)
    rng = np.random.default_rng(seed)
    X = np.column_stack([np.ones(len(df))] + [df[c].values for c in xcols])
    y = df[ycol].values
    idx_by = {g: np.where(games == g)[0] for g in ug}

    def coef(ix):
        return np.linalg.lstsq(X[ix], y[ix], rcond=None)[0][1]
    b0 = coef(np.arange(len(df)))
    bs = []
    for _ in range(n):
        pick = rng.choice(ug, len(ug))
        bs.append(coef(np.concatenate([idx_by[g] for g in pick])))
    return float(b0), [float(np.percentile(bs, 2.5)), float(np.percentile(bs, 97.5))], len(ug), len(df)


def main():
    ap = argparse.ArgumentParser()
    for k in ("att", "att_prev", "led", "quotes", "box"):
        ap.add_argument("--" + k.replace("_", "-"), required=True)
    ap.add_argument("--start", default="2026-11-09")
    ap.add_argument("--end", default="2026-11-30")
    ap.add_argument("--out")
    a = ap.parse_args()
    beta = fit_xg(pd.read_csv(a.att_prev))
    att = pd.read_csv(a.att)
    assert att.game_start_utc.max() <= "2026-12-14T06:00:00Z"
    att, X = xg_features(att)
    att["xg"] = 1 / (1 + np.exp(-(X @ beta)))
    byg = {g: d.sort_values("seconds_elapsed") for g, d in att.groupby("game_id")}
    boxes = load_boxes(a.box, "2026-12-13")
    # quotes per event: {(market): [(t, book, selection, line, price)]}
    q = defaultdict(lambda: defaultdict(list))
    for p in sorted(glob.glob(os.path.join(a.quotes, "*.jsonl"))):
        for l in open(p):
            if not l.strip():
                continue
            r = json.loads(l)
            if r["bookmaker"] in BOOKS and r["market"] in ("totals", "spreads"):
                q[r["event_id"]][r["market"]].append((ts(r["captured_at"]), r["bookmaker"], r["selection"], r["line"], r["price"]))
    for ev in q.values():
        for v in ev.values():
            v.sort(key=lambda x: x[0])
    led = defaultdict(list)
    for p in sorted(glob.glob(os.path.join(a.led, "*.jsonl"))):
        d = os.path.basename(p).split(".")[0]
        if not (a.start <= d <= a.end):
            continue
        for l in open(p):
            if l.strip():
                r = json.loads(l)
                led[r["event_id"]].append(r)
    rows, refused = [], defaultdict(int)
    for ev, rs in led.items():
        rs.sort(key=lambda r: r["live_state_as_of"])
        r0 = rs[0]
        box = boxes.get((r0["date"], r0["home_team"]))
        if box is None or box["hs"] is None:
            refused["no_box"] += 1
            continue
        gid = box["id"]
        if gid not in byg:
            refused["no_attempts"] += 1
            continue
        g = byg[gid]
        hp = g[g.home_away == "home"]; ap_ = g[g.home_away == "away"]
        for mark in (1200, 2400):
            snap = next((r for r in rs if r["state_period"] in (2, 3) and (r["state_period"] - 1) * 1200 + (1200 - r["state_clock_seconds"]) >= mark + 30
                         and (r["state_period"] - 1) * 1200 + (1200 - r["state_clock_seconds"]) <= mark + 300), None)
            if snap is None:
                refused[f"no_snapshot_{mark}"] += 1
                continue
            el = (snap["state_period"] - 1) * 1200 + (1200 - snap["state_clock_seconds"])
            hx = hp[hp.seconds_elapsed <= el].xg.sum(); ax = ap_[ap_.seconds_elapsed <= el].xg.sum()
            hs, as_ = snap["state_home_score"], snap["state_away_score"]
            t0 = ts(snap["live_state_as_of"])
            for market in ("totals", "spreads"):
                qs = q.get(ev, {}).get(market, [])
                for book in BOOKS:
                    bq = [x for x in qs if x[1] == book]
                    post = [x for x in bq if (x[0] - t0).total_seconds() >= DELAY]
                    if not post:
                        continue
                    te = post[0][0]
                    if (te - t0).total_seconds() > DELAY + STALE:
                        refused["entry_too_late"] += 1
                        continue
                    # the poll's rows: all rows captured within 5 s of the first post-delay row
                    poll = [x for x in bq if 0 <= (x[0] - te).total_seconds() <= 5]
                    nxt = [x for x in bq if (x[0] - te).total_seconds() > 60][:40]
                    tn = nxt[0][0] if nxt else None
                    nxt_poll = [x for x in nxt if tn is not None and (x[0] - tn).total_seconds() <= 5]
                    def pick(rowsq, market):
                        if market == "totals":
                            best = None
                            for ln in {x[3] for x in rowsq}:
                                o = next((x[4] for x in rowsq if x[3] == ln and x[2] == "over"), None)
                                u = next((x[4] for x in rowsq if x[3] == ln and x[2] == "under"), None)
                                if o is not None and u is not None:
                                    dd = abs(dec(o) - dec(u))
                                    if best is None or dd < best[0]:
                                        best = (dd, ln, o, u)
                            return best[1:] if best else None
                        best = None
                        for ln in {x[3] for x in rowsq if x[2] == "home"}:
                            h = next((x[4] for x in rowsq if x[3] == ln and x[2] == "home"), None)
                            u = next((x[4] for x in rowsq if x[3] == -ln and x[2] == "away"), None)
                            if h is not None and u is not None:
                                dd = abs(dec(h) - dec(u))
                                if best is None or dd < best[0]:
                                    best = (dd, ln, h, u)
                        return best[1:] if best else None
                    e, n2 = pick(poll, market), (pick(nxt_poll, market) if nxt_poll else None)
                    if e is None:
                        continue
                    ln, p1, p2 = e
                    pv = (1 / dec(p1)) / (1 / dec(p1) + 1 / dec(p2))
                    pn = None
                    if n2 is not None and n2[0] == ln:
                        pn = (1 / dec(n2[1])) / (1 / dec(n2[1]) + 1 / dec(n2[2]))
                    fh, fa = box["hs"], box["as"]
                    if market == "totals":
                        if fh + fa == ln:
                            continue
                        y = float(fh + fa > ln)
                    else:
                        m = fh - fa + ln
                        if m == 0:
                            continue
                        y = float(m > 0)
                    rows.append(dict(game_id=gid, event=ev, mark=mark, market=market, book=book, line=ln, p=pv, y=y, r=y - pv, p_next=pn, r_next=(y - pn) if pn is not None else np.nan, standing=int(pn is not None and abs(pn - pv) < 0.01),
                                     xg_h=hx, xg_a=ax, goals_h=hs, goals_a=as_, el=el, delay_s=(te - t0).total_seconds()))
    df = pd.DataFrame(rows)
    print("refused", dict(refused), "rows", len(df), "games", df.game_id.nunique() if len(df) else 0, flush=True)
    if not len(df):
        return 1
    df["xg_rate"] = (df.xg_h + df.xg_a) / df.el * 1200
    df["xg_diff_rate"] = (df.xg_h - df.xg_a) / df.el * 1200
    df["finish"] = (df.goals_h + df.goals_a) - (df.xg_h + df.xg_a)
    df["goal_diff_minus_xg_diff"] = (df.goals_h - df.goals_a) - (df.xg_h - df.xg_a)
    if a.out:
        df.to_csv(a.out, index=False)
    res = {}
    for market in ("totals", "spreads"):
        for label, sub in (("all", df), ("standing", df[df.standing == 1])):
            d = sub[sub.market == market].copy()
            if len(d) < 50:
                res[f"{market}/{label}"] = "INSUFFICIENT"
                continue
            if market == "totals":
                for c in ("xg_rate",):
                    d[c + "_z"] = (d[c] - df[df.market == "totals"][c].mean()) / df[df.market == "totals"][c].std()
                xs = ["xg_rate_z", "finish"]
            else:
                d["xg_diff_rate_z"] = d["xg_diff_rate"] / df[df.market == "spreads"]["xg_diff_rate"].std()
                xs = ["xg_diff_rate_z", "goal_diff_minus_xg_diff"]
            b, ci, ng, nr = boot_slope(d, xs, "r")
            dn = d[d.r_next.notna()]
            bn = boot_slope(dn, xs, "r_next") if len(dn) >= 50 else None
            res[f"{market}/{label}"] = {"slope_per_sd": round(b, 5), "ci95": [round(ci[0], 5), round(ci[1], 5)], "games": ng, "rows": nr, "mean_r": round(float(d.r.mean()), 4), "mean_delay_s": round(float(d.delay_s.mean()), 1), "standing_share": round(float(d.standing.mean()), 3),
                                     "at_next_poll_price": None if bn is None else {"slope_per_sd": round(bn[0], 5), "ci95": [round(bn[1][0], 5), round(bn[1][1], 5)], "games": bn[2], "rows": bn[3]}}
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
