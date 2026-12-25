"""Pregame test of the similar-spot player model against RECORDED prop lines (oddsapi snapshots, 2025).

For each (player, stat, week): median line over books, the de-vigged market chance of the over, the actual
result (nflverse weekly player stats), and the model's chance from the similar-spot distribution at kickoff
(history before 2025 only, expectation = mean of the player's previous games). Reports log loss for the
market, the model and a 50/50 blend, and the ROI of betting the model's side when it beats the book price
by 5+ points. This is the test that decides whether props may lean; the in-game distribution is tested
separately (backtest_scenario_props.py).
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario.props import STATS, load, similar_spot  # noqa: E402
from syndicate.features.scenario.similar import Index  # noqa: E402

MARKETS = {"Passing Yards": ("pass_yds", "passing_yards"), "Rushing Yards": ("rush_yds", "rushing_yards"),
           "Receiving Yards": ("rec_yds", "receiving_yards"), "Receptions": ("rec", "receptions")}


def prob(price):
    return 100 / (price + 100) if price > 0 else -price / (-price + 100)


def ll(p, y):
    p = min(max(p, 0.02), 0.98)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def payout(price, win):
    return (price / 100 if price > 0 else 100 / -price) if win else -1.0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--player-index", required=True)
    ap.add_argument("--totals-index", required=True)
    ap.add_argument("--odds-dir", required=True)
    ap.add_argument("--stats-dir", required=True, help="history pack stats_player dir")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    tot = Index.from_json(json.loads(Path(a.totals_index).read_text()))
    idx = load(a.player_index, tot)
    train = idx.subset(idx.season < 2025)
    st = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(f"{a.stats_dir}/stats_player_week_20*.csv.gz"))])
    st = st[st["season_type"] == "REG"].sort_values(["season", "week"])
    odds = pd.concat([pd.read_csv(f).assign(week=int(f.split("wk")[-1].split(".")[0])) for f in glob.glob(f"{a.odds_dir}/wk*.csv")])
    odds = odds[odds["market"].isin(MARKETS) & odds["line"].notna()]
    rows = []
    for (player, market, week), g in odds.groupby(["player", "market", "week"]):
        stat, col = MARKETS[market]
        hist = st[(st["player_display_name"] == player) & ((st["season"] < 2025) | ((st["season"] == 2025) & (st["week"] < week)))]
        act = st[(st["player_display_name"] == player) & (st["season"] == 2025) & (st["week"] == week)]
        if len(hist) < 4 or act.empty:
            continue
        e = float(hist[col].tail(17).mean())
        if e <= 0.5:
            continue
        line = float(g["line"].median())
        gg = g[g["line"] == line].dropna(subset=["over_price", "under_price"])
        if gg.empty:
            continue
        pm = float(np.mean([prob(o) / (prob(o) + prob(u)) for o, u in zip(gg["over_price"], gg["under_price"])]))
        d = similar_spot(train, stat=stat, t=0, so_far=0.0, margin=0.0, expect=e)
        if d is None:
            continue
        pmod = d.p_over(line)
        actual = float(act[col].iloc[0])
        if actual == line:
            continue
        best_o, best_u = float(gg["over_price"].max()), float(gg["under_price"].max())
        rows.append({"p_mkt": pm, "p_mod": pmod, "y": 1.0 if actual > line else 0.0, "o": best_o, "u": best_u, "stat": stat})
    r = pd.DataFrame(rows)
    out = {"n": int(len(r))}
    for k, p in (("market", r.p_mkt), ("model", r.p_mod), ("blend", 0.5 * r.p_mkt + 0.5 * r.p_mod)):
        out[f"log_loss_{k}"] = round(float(np.mean([ll(pp, y) for pp, y in zip(p, r.y)])), 4)
    for thr in (0.03, 0.05, 0.08):
        bets = []
        for _, x in r.iterrows():
            eo, eu = x.p_mod - prob(x.o), (1 - x.p_mod) - prob(x.u)
            if eo >= thr and eo >= eu:
                bets.append(payout(x.o, x.y == 1))
            elif eu >= thr:
                bets.append(payout(x.u, x.y == 0))
        out[f"roi_edge_ge_{thr}"] = {"bets": len(bets), "roi": round(float(np.mean(bets)), 4) if bets else None}
    out["by_stat"] = {s: {"n": int((r.stat == s).sum()), "market": round(float(np.mean([ll(p, y) for p, y in zip(r[r.stat == s].p_mkt, r[r.stat == s].y)])), 4),
                          "model": round(float(np.mean([ll(p, y) for p, y in zip(r[r.stat == s].p_mod, r[r.stat == s].y)])), 4)} for s in r.stat.unique()}
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
