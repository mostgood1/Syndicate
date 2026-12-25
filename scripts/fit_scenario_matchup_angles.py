"""Unit-matchup angles vs the closing total: pass offense vs pass defense, rush, pressure, red zone, per game, as-of kickoff.

For each team and game, rolling means of the last 8 games (only EARLIER games, shrunk toward the league mean) of: offense epa per pass /
per rush / red-zone epa / pressure rate allowed, and the same four as allowed by its defense. A game's matchup features add the two
offenses with the two defenses they face. Target: final total minus the closing total line. Ridge, leave-one-season-out,
drop-one per angle; the count of models tried is printed.

    ~/venv/bin/python scripts/fit_scenario_matchup_angles.py --table matchup_table.csv --schedule schedules_games.csv.gz --out matchup_angles.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.fit_scenario_angles import cv_mse, ridge  # noqa: E402,F401

W = 8
K = 4.0                                    # shrink: pseudo-games at the league mean
METRICS = ["pass_epa", "rush_epa", "rz_epa", "pressure"]
ANGLES = {"pass_matchup": "Passing: both offenses vs the defenses they face", "rush_matchup": "Rushing: both offenses vs the run defenses",
          "rz_matchup": "Red zone: both offenses vs red-zone defenses", "pressure_matchup": "Pass protection vs pass rush (pressure rate)",
          "pass_def_matchup": "Pass defenses alone (how well each stops the pass)", "pass_off_matchup": "Pass offenses alone"}
# the table's game ids are nflverse ids, the same as the schedule's


def roll(df: pd.DataFrame, side: str) -> pd.DataFrame:
    """Rolling league-centred mean per team before each game. side 'off' uses the team's own rows, 'def' the rows where it is the opponent."""
    key = "team" if side == "off" else "opp"
    d = df.sort_values(["season", "week", "game_id"]).copy()
    out = {}
    lg = d.groupby("season")[METRICS].transform("mean")
    for m in METRICS:
        d[m + "_c"] = d[m] - lg[m]                  # centred on that season's league mean
    res = []
    hist: dict = {}
    for r in d.itertuples(index=False):
        t = getattr(r, key)
        h = hist.setdefault(t, [])
        vals = {}
        for m in METRICS:
            xs = [x[m] for x in h[-W:] if x[m] == x[m]]
            vals[m] = sum(xs) / (len(xs) + K)
        res.append((r.game_id, t, vals))
        h.append({m: getattr(r, m + "_c") for m in METRICS})
    rows = [{"game_id": g, "team": t, **{f"{side}_{m}": v[m] for m in METRICS}} for g, t, v in res]
    return pd.DataFrame(rows)


def build(table: pd.DataFrame, sched: pd.DataFrame) -> pd.DataFrame:
    off, de = roll(table, "off"), roll(table, "def")
    s = sched[(sched.game_type == "REG") & sched.total_line.notna()].copy()
    s["resid"] = (s.home_score + s.away_score) - s.total_line
    rows = []
    for r in s.itertuples(index=False):
        feats = {}
        ok = True
        for m in METRICS:
            try:
                ho = off[(off.game_id == r.game_id) & (off.team == r.home_team)][f"off_{m}"].iloc[0]
                ao = off[(off.game_id == r.game_id) & (off.team == r.away_team)][f"off_{m}"].iloc[0]
                hd = de[(de.game_id == r.game_id) & (de.team == r.home_team)][f"def_{m}"].iloc[0]
                ad = de[(de.game_id == r.game_id) & (de.team == r.away_team)][f"def_{m}"].iloc[0]
            except IndexError:
                ok = False; break
            feats[m] = (ho, ao, hd, ad)
        if not ok:
            continue
        rows.append({"game_id": r.game_id, "season": r.season, "resid": r.resid, "pass_matchup": sum(feats["pass_epa"]), "rush_matchup": sum(feats["rush_epa"]),
                     "rz_matchup": sum(feats["rz_epa"]), "pressure_matchup": feats["pressure"][0] + feats["pressure"][1] - feats["pressure"][2] - feats["pressure"][3],
                     "pass_def_matchup": feats["pass_epa"][2] + feats["pass_epa"][3], "pass_off_matchup": feats["pass_epa"][0] + feats["pass_epa"][1]})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--table", required=True); ap.add_argument("--schedule", required=True); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    table = pd.read_csv(a.table)
    sched = pd.read_csv(a.schedule)
    sched = sched[sched.season.isin(table.season.unique())]
    d = build(table, sched)
    d = d[d.season >= 2017].reset_index(drop=True)
    cols = list(ANGLES)
    seasons = sorted(d.season.unique())
    base = float((d.resid ** 2).mean())
    tried = 0
    best = None
    for lam in [30.0, 100.0, 300.0, 1000.0, 3000.0]:
        m, per = cv_mse(d, cols, lam, seasons); tried += 1
        if best is None or m < best[0]:
            best = (m, lam, per)
    mse, lam, per_all = best
    out = {"games": int(len(d)), "seasons": [int(s) for s in seasons], "market_only_mse": round(base, 3), "with_matchups_mse": round(mse, 3), "penalty": lam, "angles": {}}
    for c in cols:
        m2, per2 = cv_mse(d, [x for x in cols if x != c], lam, seasons); tried += 1
        out["angles"][c] = {"label": ANGLES[c], "added_value_mse": round(m2 - mse, 4), "seasons_helped": sum(1 for s in seasons if per_all[s] < per2[s]), "seasons": len(seasons)}
    out["models_fitted"] = tried
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("games", "market_only_mse", "with_matchups_mse", "penalty", "models_fitted")}))
    for k, v in out["angles"].items():
        print(f'{k:20s} {v["added_value_mse"]:+.4f} {v["seasons_helped"]}/{v["seasons"]}')


if __name__ == "__main__":
    main()
