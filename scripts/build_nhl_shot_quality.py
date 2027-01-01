"""Shot quality per NHL player and game, and what was known about each player BEFORE each game.

OFF BY DEFAULT; an offline table, nothing in the app reads it. Input: ``nhl_shot_attempts_<season>.csv.gz`` from
``collect_nhl_shot_attempts.py`` (public play-by-play). Steps:

1. Fit ONE expected-goals model (logistic regression) on the TRAINING season only (``--train-season``, default the earlier file), on unblocked
   attempts that are not into an empty net: distance, angle, distance x angle, shot type, rebound (a prior attempt by the same team within 3 s),
   skater advantage, overtime. It is then applied, unchanged, to every season, so no game's result feeds its own xG.
2. Score every attempt: ``xg`` for unblocked attempts (empty-net attempts get 0.0 and are counted separately); blocked attempts get no xg.
3. One row per player-game (``shot_quality_player_game.csv.gz``): the game's actual shot quality (columns ``actual_*``, known only AFTER the game) and the
   same measures averaged over the player's previous games (``*_l5_before``, ``*_l10_before``, ``*_season_before``, using games on slate days
   BEFORE this one, same season). Only the ``_before`` columns may be used as inputs. Units are in the names.
4. One row per team-game (``shot_quality_team_game.csv.gz``): what the team took and allowed, as-known-before (l10 and season), LABELLED TEAM-LEVEL.

The slate day is the game's UTC start minus 12 hours (the same day rule as the fact tables), so an evening game that starts after midnight UTC
keeps its true day. A player is in the table only if he took at least one attempt in the game (a skater with zero attempts has no row here; join on
the player log to fill zeros). ``--holdout-from`` (default 2026-12-14): the model is not fit on those slates either way, and the rows go to
``*_holdout.csv.gz`` files that this script never summarises.

    ~/venv/bin/python scripts/build_nhl_shot_quality.py --attempts-dir ~/nhl_history/shots_out --out-dir OUT
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

SHOT_TYPES = ["wrist", "snap", "slap", "backhand", "tip-in", "deflected", "wrap-around", "bat", "poke", "cradle", "between-legs"]
HD_XG = 0.15  # "high danger" = the model's chance of a goal is at least 15%


def features(d: pd.DataFrame) -> pd.DataFrame:
    x = pd.DataFrame(index=d.index)
    dist = d["distance_ft"].astype(float)
    ang = d["angle_deg"].astype(float)
    x["distance_ft"] = dist
    x["angle_deg"] = ang
    x["dist_x_angle"] = dist * ang / 90.0
    x["rebound"] = (d["seconds_since_prev_attempt_same_team"].astype(float) <= 3).astype(float)
    x["skater_adv"] = (d["skaters_for"].astype(float) - d["skaters_against"].astype(float)).clip(-2, 2)
    x["overtime"] = (d["period"].astype(float) >= 4).astype(float)
    for s in SHOT_TYPES:
        x[f"type_{s}"] = (d["shot_type"].fillna("").str.lower() == s).astype(float)
    return x


def fit_xg(attempts: pd.DataFrame):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    m = attempts[(attempts["event"] != "blocked-shot") & (attempts["empty_net"].fillna(0) == 0) & attempts["distance_ft"].notna() & attempts["angle_deg"].notna()]
    x = features(m).fillna(0.0)
    y = (m["event"] == "goal").astype(int)
    sc = StandardScaler().fit(x)
    lr = LogisticRegression(C=1.0, max_iter=500).fit(sc.transform(x), y)
    return sc, lr, len(m), float(y.mean())


def score(attempts: pd.DataFrame, sc, lr) -> pd.DataFrame:
    a = attempts.copy()
    a["xg"] = np.nan
    ok = (a["event"] != "blocked-shot") & a["distance_ft"].notna() & a["angle_deg"].notna()
    eng = a["empty_net"].fillna(0) == 1
    idx = a.index[ok & ~eng]
    if len(idx):
        a.loc[idx, "xg"] = lr.predict_proba(sc.transform(features(a.loc[idx]).fillna(0.0)))[:, 1]
    a.loc[ok & eng, "xg"] = 0.0
    return a


def slate_day(start_utc: pd.Series) -> pd.Series:
    return (pd.to_datetime(start_utc, utc=True, errors="coerce") - pd.Timedelta(hours=12)).dt.strftime("%Y-%m-%d")


def player_game(a: pd.DataFrame) -> pd.DataFrame:
    a = a.copy()
    a["unblocked"] = (a["event"] != "blocked-shot").astype(int)
    a["on_goal"] = a["event"].isin(["goal", "shot-on-goal"]).astype(int)
    a["goal"] = (a["event"] == "goal").astype(int)
    a["hd"] = (a["xg"] >= HD_XG).astype(int)
    a["eng"] = (a["empty_net"].fillna(0) == 1).astype(int)
    a["pp"] = ((a["skaters_for"] > a["skaters_against"]) & (a["empty_net"].fillna(0) == 0)).astype(int)
    a["dist_unb"] = a["distance_ft"].where(a["unblocked"] == 1)
    g = a.groupby(["game_id", "slate", "season", "shooter_id", "shooter_team"], sort=False).agg(
        actual_attempts_n=("event", "size"), actual_unblocked_attempts_n=("unblocked", "sum"), actual_shots_on_goal_n=("on_goal", "sum"),
        actual_goals_n=("goal", "sum"), actual_xg=("xg", "sum"), actual_high_danger_attempts_n=("hd", "sum"),
        actual_power_play_attempts_n=("pp", "sum"), actual_empty_net_attempts_n=("eng", "sum"), actual_mean_distance_ft=("dist_unb", "mean")).reset_index()
    g["actual_xg_per_unblocked_attempt"] = g["actual_xg"] / g["actual_unblocked_attempts_n"].replace(0, np.nan)
    return g.rename(columns={"shooter_id": "player_id", "shooter_team": "team"})


BEFORE = ["actual_attempts_n", "actual_unblocked_attempts_n", "actual_shots_on_goal_n", "actual_xg", "actual_high_danger_attempts_n",
          "actual_power_play_attempts_n", "actual_mean_distance_ft", "actual_xg_per_unblocked_attempt"]


def add_before(g: pd.DataFrame, key: list, windows=(5, 10)) -> pd.DataFrame:
    """as-known-before columns: means over the key's earlier slate days in the same season (strictly earlier; the same slate day never counts)."""
    g = g.sort_values(key + ["slate", "game_id"]).reset_index(drop=True)
    out = []
    for _, h in g.groupby(key + ["season"], sort=False):
        h = h.sort_values(["slate", "game_id"]).copy()
        for c in BEFORE:
            nm = c.replace("actual_", "")
            s = h[c].astype(float)
            prior = s.shift(1)
            for w in windows:
                h[f"{nm}_l{w}_before"] = prior.rolling(w, min_periods=1).mean()
            h[f"{nm}_season_before"] = prior.expanding(min_periods=1).mean()
        h["games_before_n"] = np.arange(len(h))
        # a game on the same slate day as an earlier row of the same key (never happens in the NHL) must not see it
        same = h["slate"].eq(h["slate"].shift(1))
        if same.any():
            for c in [c for c in h.columns if c.endswith("_before")]:
                h.loc[same, c] = np.nan
        out.append(h)
    return pd.concat(out, ignore_index=True)


def team_game(a: pd.DataFrame) -> pd.DataFrame:
    """what each team took (for) and allowed (against) per game; as-known-before means, TEAM-LEVEL."""
    a = a[a["event"] != "blocked-shot"].copy()
    a["hd"] = (a["xg"] >= HD_XG).astype(int)
    a["on_goal"] = a["event"].isin(["goal", "shot-on-goal"]).astype(int)
    games = a.groupby("game_id").agg(slate=("slate", "first"), season=("season", "first"), teams=("shooter_team", lambda s: sorted(set(s))))
    f = a.groupby(["game_id", "shooter_team"]).agg(xg_for=("xg", "sum"), unblocked_for=("event", "size"), on_goal_for=("on_goal", "sum"), hd_for=("hd", "sum")).reset_index()
    rows = []
    for gid, gdf in f.groupby("game_id"):
        if len(gdf) != 2:
            continue
        for i in (0, 1):
            me, op = gdf.iloc[i], gdf.iloc[1 - i]
            rows.append({"game_id": gid, "slate": games.loc[gid, "slate"], "season": games.loc[gid, "season"], "team": me["shooter_team"], "opponent": op["shooter_team"],
                         "actual_xg_for": me["xg_for"], "actual_xg_against": op["xg_for"], "actual_unblocked_attempts_for_n": me["unblocked_for"],
                         "actual_unblocked_attempts_against_n": op["unblocked_for"], "actual_high_danger_for_n": me["hd_for"], "actual_high_danger_against_n": op["hd_for"]})
    t = pd.DataFrame(rows).sort_values(["team", "slate", "game_id"]).reset_index(drop=True)
    out = []
    for _, h in t.groupby(["team", "season"], sort=False):
        h = h.copy()
        for c in [c for c in t.columns if c.startswith("actual_")]:
            nm = c.replace("actual_", "team_level_")
            prior = h[c].astype(float).shift(1)
            h[f"{nm}_l10_before"] = prior.rolling(10, min_periods=1).mean()
            h[f"{nm}_season_before"] = prior.expanding(min_periods=1).mean()
        out.append(h)
    return pd.concat(out, ignore_index=True)


def load(folder: Path) -> pd.DataFrame:
    frames = []
    for p in sorted(folder.glob("nhl_shot_attempts_*.csv.gz")):
        d = pd.read_csv(p, low_memory=False)
        d["season"] = p.name.split("_")[-1].split(".")[0]
        frames.append(d)
    a = pd.concat(frames, ignore_index=True)
    a["slate"] = slate_day(a["game_start_utc"])
    return a


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--attempts-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--train-season", default=None, help="season label (file suffix) to fit on; default the earliest file")
    ap.add_argument("--holdout-from", default="2026-12-14")
    a = ap.parse_args()
    d = load(a.attempts_dir)
    train = a.train_season or sorted(d["season"].unique())[0]
    sc, lr, n, rate = fit_xg(d[d["season"] == train])
    print(f"[fit] season {train}: {n} attempts, goal rate {rate:.4f}", flush=True)
    d = score(d, sc, lr)
    pg = add_before(player_game(d), ["player_id"])
    tg = team_game(d)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in (("shot_quality_player_game", pg), ("shot_quality_team_game", tg)):
        hold = df["slate"] >= a.holdout_from
        df[~hold].to_csv(a.out_dir / f"{name}.csv.gz", index=False, compression="gzip")
        df[hold].to_csv(a.out_dir / f"{name}_holdout.csv.gz", index=False, compression="gzip")
        print(f"[ok] {name}: train={int((~hold).sum())} holdout={int(hold.sum())}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
