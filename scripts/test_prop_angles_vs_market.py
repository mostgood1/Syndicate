"""Do a defense's record against the stat, or a key teammate being out, improve prop chances beyond the recorded 2025 lines?

RULE, written before the first run (2026-12-25):
  Rows: one per (player, stat, week) in the 2025 recorded lines (same selection as backtest_scenario_props_market.py: median line,
  de-vigged chance from books quoting that line, pushes dropped, >= 4 prior games and expectation > 0.5).
  Baseline: the market's chance. Extension: p = sigmoid(logit(market) + b * x), b fitted by logistic regression on all OTHER weeks
  (leave-one-week-out), x one of
    def_allowed: how much the opposing defense has allowed of this stat over its last 8 games, as-of that week, league-centred, in SDs;
    teammate_out: 1 if one of the team's top-2 producers of the relevant kind (QB1 and top-2 receivers for receiving props; top-2
                  receivers for passing props; top-2 backs for rushing props) is listed Out or Doubtful on that week's pregame injury report (the first version used 'no stats that week', which fired on 60% of rows and was dropped).
  An angle HELPS a stat if held-out log loss improves by >= 0.001 AND it improves in >= 60% of weeks. Everything else: no.
  Tried: 2 angles x 4 stats + 2 pooled = 10 fits. Counted in the output.
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import numpy as np
import pandas as pd

MARKETS = {"Passing Yards": ("pass_yds", "passing_yards"), "Rushing Yards": ("rush_yds", "rushing_yards"),
           "Receiving Yards": ("rec_yds", "receiving_yards"), "Receptions": ("rec", "receptions")}


def prob(price):
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)


def ll(p, y):
    p = np.clip(p, 0.02, 0.98)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def logit(p):
    p = np.clip(p, 0.02, 0.98)
    return np.log(p / (1 - p))


def fit_b(off, x, y, l2=1.0):
    b = 0.0
    for _ in range(50):
        p = sigmoid(off + b * x)
        g = ((p - y) * x).sum() + l2 * b
        h = (p * (1 - p) * x * x).sum() + l2
        b -= g / h
    return b


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--odds-dir", required=True); ap.add_argument("--stats-dir", required=True); ap.add_argument("--out")
    a = ap.parse_args()
    st = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f"{a.stats_dir}/stats_player_week_20*.csv.gz"))])
    st = st[st.season_type == "REG"].copy()
    st["order"] = st.season * 100 + st.week
    # team-week defense allowed
    allowed = {}
    for stat, col in MARKETS.values():
        g = st.groupby(["opponent_team", "season", "week"])[col].sum().reset_index().rename(columns={"opponent_team": "team", col: "allowed"})
        g["order"] = g.season * 100 + g.week
        allowed[stat] = g.sort_values("order")
    inj = pd.read_csv(f"{a.stats_dir}/../injuries/injuries_2025.csv.gz", low_memory=False)
    inj = inj[inj.report_status.isin(["Out", "Doubtful"])]
    out_by = {(t, w): set(g.full_name) for (t, w), g in inj.groupby(["team", "week"])}
    odds = pd.concat([pd.read_csv(f).assign(week=int(f.split("wk")[-1].split(".")[0])) for f in glob.glob(f"{a.odds_dir}/wk*.csv")])
    odds = odds[odds.market.isin(MARKETS) & odds.line.notna()]
    rows = []
    for (player, market, week), g in odds.groupby(["player", "market", "week"]):
        stat, col = MARKETS[market]
        pl = st[st.player_display_name == player]
        hist = pl[(pl.season < 2025) | ((pl.season == 2025) & (pl.week < week))]
        act = pl[(pl.season == 2025) & (pl.week == week)]
        if len(hist) < 4 or act.empty:
            continue
        if float(hist[col].tail(17).mean()) <= 0.5:
            continue
        line = float(g.line.median())
        gg = g[g.line == line].dropna(subset=["over_price", "under_price"])
        if gg.empty:
            continue
        pm = float(np.mean([prob(o) / (prob(o) + prob(u)) for o, u in zip(gg.over_price, gg.under_price)]))
        actual = float(act[col].iloc[0])
        if actual == line:
            continue
        team, opp = act.team.iloc[0], act.opponent_team.iloc[0]
        # defense allowed, as-of
        al = allowed[stat]
        ah = al[(al.team == opp) & (al.order < 2025 * 100 + week)].tail(8).allowed
        lg = al[(al.order < 2025 * 100 + week) & (al.order >= 2024 * 100 + 1)]
        if len(ah) < 4 or lg.empty:
            continue
        x_def = (ah.mean() - lg.allowed.mean()) / (lg.allowed.std() + 1e-9)
        # teammate out
        tm = st[(st.team == team) & (st.order < 2025 * 100 + week) & (st.order >= 2024 * 100 + 1)]
        this = set(st[(st.team == team) & (st.season == 2025) & (st.week == week)].player_display_name)
        def top(colname, n, pos=None):
            d = tm if pos is None else tm[tm.position.isin(pos)]
            return list(d.groupby("player_display_name")[colname].sum().sort_values(ascending=False).head(n).index)
        key = []
        if stat in ("rec", "rec_yds"):
            key = top("attempts", 1) + [p for p in top("receiving_yards", 3) if p != player][:2]
        elif stat == "pass_yds":
            key = [p for p in top("receiving_yards", 2)]
        else:
            key = [p for p in top("carries", 2) if p != player]
        listed = out_by.get((team, week), set())
        out_flag = 1.0 if any(p in listed for p in key) else 0.0     # key player on the pregame report as Out or Doubtful
        rows.append({"week": week, "stat": stat, "pm": pm, "y": 1.0 if actual > line else 0.0, "def_allowed": x_def, "teammate_out": out_flag})
    r = pd.DataFrame(rows)
    res = {"rows": int(len(r)), "fits_tried": 0, "angles": {}}
    weeks = sorted(r.week.unique())

    def heldout(d, feat):
        per = {}
        tot = 0.0
        for w in weeks:
            tr, te = d[d.week != w], d[d.week == w]
            if te.empty:
                continue
            b = fit_b(logit(tr.pm.to_numpy()), tr[feat].to_numpy(), tr.y.to_numpy())
            new = ll(sigmoid(logit(te.pm.to_numpy()) + b * te[feat].to_numpy()), te.y.to_numpy())
            old = ll(te.pm.to_numpy(), te.y.to_numpy())
            per[w] = float((old - new).sum()); tot += float((old - new).sum())
        n = len(d)
        helped = sum(1 for v in per.values() if v > 0)
        return tot / n, helped, len(per)

    for feat in ("def_allowed", "teammate_out"):
        for stat in list(r.stat.unique()) + ["ALL"]:
            d = r if stat == "ALL" else r[r.stat == stat]
            gain, helped, nw = heldout(d, feat); res["fits_tried"] += 1
            verdict = "helps" if gain >= 0.001 and helped >= 0.6 * nw else "no"
            res["angles"][f"{feat}/{stat}"] = {"n": int(len(d)), "logloss_gain": round(gain, 5), "weeks_helped": f"{helped}/{nw}", "verdict": verdict,
                                               "share_flagged": round(float(d[feat].gt(0).mean()), 3) if feat == "teammate_out" else None}
    print(json.dumps(res, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
