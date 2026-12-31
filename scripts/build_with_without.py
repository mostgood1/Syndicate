#!/usr/bin/env python3
"""With-and-without table: how a player's role changes in games when a regular teammate sat (NBA, NHL). Offline, default off.

Built from the box scores we already hold (no network). For every team-game a REGULAR is a player whose most recent earlier
appearance was for this team, with at least ``--min-games`` earlier games and an average of ``--regular-min`` minutes
(NBA 20, NHL 14.5). A regular who is not in the game's box score is OUT. Two files are written to ``--out-dir``:

  out_regulars_<sport>.csv.gz   one row per team-game: game_id, game_date, team, out_regulars (names;ids)
  with_without_<sport>.csv.gz   one row per (player, teammate) pair: n_with, n_without and the player's mean minutes / usage /
                                points / rebounds / assists (NHL: minutes, shots) in each group, the difference, and
                                ``ready`` (n_without >= 3 and n_with >= 3). Built from games up to ``--as-of`` (default: all), so a replay can
                                rebuild it as it stood before any date.

A small n_without is a small sample, not a finding: only ``ready`` rows should feed a written reason, and the reason should say n.
Not a betting change; nothing in the app reads the output.

    ~/venv/bin/python scripts/build_with_without.py --sport nba --log player_logs.csv --out-dir OUT [--as-of 2026-12-30]
    ~/venv/bin/python scripts/build_with_without.py --sport nhl --log player_game_stats.csv --out-dir OUT
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_share_of_work as sow  # noqa: E402

THRESH = {"nba": 20.0, "nhl": 14.5}
METRICS = {"nba": ["minutes", "usage", "pts", "reb", "ast"], "nhl": ["minutes", "shots"]}


def load(sport: str, log: Path) -> pd.DataFrame:
    if sport == "nba":
        d = pd.read_csv(log).rename(columns={"GAME_ID": "game_id", "GAME_DATE": "game_date", "PLAYER_ID": "player_key",
                                             "PLAYER_NAME": "player", "TEAM_ABBREVIATION": "team", "SEASON": "season"})
        for c in ("MIN", "FGA", "FTA", "TOV", "PTS", "REB", "AST"):
            d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0)
        d["minutes"] = d["MIN"]
        d["poss_used"] = d["FGA"] + 0.44 * d["FTA"] + d["TOV"]
        d["usage"] = d["poss_used"] / d.groupby(["game_id", "team"])["poss_used"].transform("sum").where(lambda s: s > 0)
        d["pts"], d["reb"], d["ast"] = d["PTS"], d["REB"], d["AST"]
        d = d[d["minutes"] > 0]
    else:
        d = pd.read_csv(log)
        d = d[d["role"] == "skater"].copy()
        d["game_id"] = d["gamePk"].astype(str)
        d["game_date"] = d["date"].str[:10]
        d["season"] = d["game_id"].str[:4]
        d["player"] = d["player"].map(sow._name)
        d["player_key"] = d["player_id"]
        d["minutes"] = d["timeOnIce"].map(sow._toi)
        d["shots"] = pd.to_numeric(d["shots"], errors="coerce").fillna(0)
        d = d[d["minutes"] > 0]
    d["player_key"] = d["player_key"].astype(str)
    d["game_id"] = d["game_id"].astype(str)
    return d


def build(sport: str, d: pd.DataFrame, as_of: str | None, min_games: int = 5, regular_min: float | None = None):
    thr = regular_min if regular_min is not None else THRESH[sport]
    if as_of:
        d = d[d["game_date"] <= as_of]
    metrics = METRICS[sport]
    names = d.drop_duplicates("player_key", keep="last").set_index("player_key")["player"].to_dict()
    per_game, pair_rows = [], []
    for season, ds in d.groupby("season", sort=False):
        ds = ds.sort_values(["game_date", "game_id"])
        last_team: dict[str, str] = {}
        hist: dict[str, list[float]] = {}
        for (date, g), gdf in ds.groupby(["game_date", "game_id"], sort=True):
            recs = list(gdf[["team", "player_key", "player", "minutes", *[m for m in metrics if m != "minutes"]]].itertuples(index=False))
            by_team: dict[str, list] = {}
            for r in recs:
                by_team.setdefault(r.team, []).append(r)
            for team, rows in by_team.items():
                regs = [p for p, t in last_team.items() if t == team and len(hist[p]) >= min_games and sum(hist[p]) / len(hist[p]) >= thr]
                present = {r.player_key for r in rows}
                out = {p for p in regs if p not in present}
                per_game.append({"season": season, "game_id": g, "game_date": date, "team": team,
                                 "out_regulars": ";".join(f"{names.get(p, p)}|{p}" for p in sorted(out))})
                for r in rows:
                    vals = {m: getattr(r, m) for m in metrics}
                    for t in regs:
                        if t != r.player_key:
                            pair_rows.append({"season": season, "team": team, "player_key": r.player_key, "player": r.player,
                                              "teammate_key": t, "teammate": names.get(t, t), "teammate_out": t in out, **vals})
            for r in recs:
                last_team[r.player_key] = r.team
                hist.setdefault(r.player_key, []).append(float(r.minutes))
    games_df = pd.DataFrame(pair_rows)
    if games_df.empty:
        return pd.DataFrame(per_game), pd.DataFrame()
    g = games_df.groupby(["season", "team", "player_key", "player", "teammate_key", "teammate", "teammate_out"]).agg(
        n=("minutes", "size"), **{m: (m, "mean") for m in metrics}).reset_index()
    w = g[~g["teammate_out"]].drop(columns="teammate_out").rename(columns={"n": "n_with", **{m: f"{m}_with" for m in metrics}})
    wo = g[g["teammate_out"]].drop(columns="teammate_out").rename(columns={"n": "n_without", **{m: f"{m}_without" for m in metrics}})
    t = w.merge(wo, on=["season", "team", "player_key", "player", "teammate_key", "teammate"], how="inner")
    for m in metrics:
        t[f"{m}_diff"] = t[f"{m}_without"] - t[f"{m}_with"]
    t["ready"] = (t["n_without"] >= 3) & (t["n_with"] >= 3)
    t["as_of"] = as_of or d["game_date"].max()
    return pd.DataFrame(per_game), t.sort_values(["season", "team", "teammate_key", "player_key"]).reset_index(drop=True)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True, choices=["nba", "nhl"])
    ap.add_argument("--log", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--as-of", default=None)
    ap.add_argument("--min-games", type=int, default=5)
    ap.add_argument("--regular-min", type=float, default=None)
    a = ap.parse_args()
    per_game, table = build(a.sport, load(a.sport, a.log), a.as_of, a.min_games, a.regular_min)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    for name, df in ((f"out_regulars_{a.sport}", per_game), (f"with_without_{a.sport}", table)):
        target = a.out_dir / f"{name}.csv.gz"
        tmp = target.with_suffix(".tmp.gz")
        df.to_csv(tmp, index=False, compression="gzip")
        tmp.replace(target)
        print(f"[ok] {name} rows={len(df)} -> {target}")
    print(f"pairs ready (n_with and n_without >= 3): {int(table['ready'].sum()) if len(table) else 0}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
