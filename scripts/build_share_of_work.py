#!/usr/bin/env python3
"""Share of work per player-game, with what was KNOWN BEFORE each game (NBA, NHL, NFL). Offline, default off.

A written reason for a play needs "his role": how much of the team's minutes, shots, carries or targets a player takes, and
how that moved lately. This builds one tidy file per sport from files we already hold, no network:

  nba  <- player_logs.csv (NBA stats export: MIN FGA FTA TOV PTS ...)       -> minutes share, usage, FGA share, PTS share
  nhl  <- player_game_stats.csv (+ optional nhl_pp_toi_<season>.csv.gz)     -> TOI, shot share, PP time share
  nfl  <- stats_player_week_<season>.csv.gz + snap_counts_<season>.csv.gz   -> snap %, carry share, target share, air-yard share

Columns per row: the game's own values (``knowable_when = after_game``: use for LATER games only) and, for each metric, the
mean of the player's previous 5 games ``prior5_<m>``, previous 10 ``prior10_<m>`` (NFL: 3 and 6) and the season to date
BEFORE this game ``prior_season_<m>`` with ``prior_games`` (``knowable_when = pregame``). Nothing in a prior_* column
includes the row's own game.

Off by default: it writes only to ``--out-dir`` and nothing in the app reads the output. Not a betting change.

    ~/venv/bin/python scripts/build_share_of_work.py --sport nba --nba-log player_logs.csv --out-dir OUT
    ~/venv/bin/python scripts/build_share_of_work.py --sport nhl --nhl-stats player_game_stats.csv --nhl-pp nhl_pp_toi_2026.csv.gz --out-dir OUT
    ~/venv/bin/python scripts/build_share_of_work.py --sport nfl --nfl-stats stats_player_week_2026.csv.gz --nfl-snaps snap_counts_2026.csv.gz --out-dir OUT
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd

WINDOWS = {"nba": (5, 10), "nhl": (5, 10), "nfl": (3, 6)}


def add_prior(df: pd.DataFrame, metrics: list[str], windows: tuple[int, int], keys=("season", "player_key")) -> pd.DataFrame:
    """Prior-N and season-to-date means that exclude the row's own game (shift(1) before rolling)."""
    df = df.sort_values(["player_key", "game_date", "game_id"]).reset_index(drop=True)
    g = df.groupby(list(keys), sort=False)
    df["prior_games"] = g.cumcount()
    for m in metrics:
        prev = g[m].shift(1)
        grp = prev.groupby([df[k] for k in keys], sort=False)
        for w in windows:
            df[f"prior{w}_{m}"] = grp.rolling(w, min_periods=1).mean().reset_index(level=list(range(len(keys))), drop=True)
        df[f"prior_season_{m}"] = grp.expanding(min_periods=1).mean().reset_index(level=list(range(len(keys))), drop=True)
    return df


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", "", s)
    return re.sub(r"[^a-z]", "", s)


def build_nba(log: Path) -> pd.DataFrame:
    d = pd.read_csv(log)
    d = d.rename(columns={"GAME_ID": "game_id", "GAME_DATE": "game_date", "PLAYER_ID": "player_id", "PLAYER_NAME": "player",
                          "TEAM_ABBREVIATION": "team", "SEASON": "season"})
    d["opponent"] = d["MATCHUP"].str.extract(r"(?:@|vs\.?)\s*(\w+)$")
    for c in ("MIN", "FGA", "FTA", "TOV", "PTS"):
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0)
    d["poss_used"] = d["FGA"] + 0.44 * d["FTA"] + d["TOV"]
    tot = d.groupby(["game_id", "team"])[["MIN", "FGA", "poss_used", "PTS"]].transform("sum")
    d["min_share"] = d["MIN"] / (tot["MIN"] / 5).where(tot["MIN"] > 0)
    d["usage"] = d["poss_used"] / tot["poss_used"].where(tot["poss_used"] > 0)
    d["fga_share"] = d["FGA"] / tot["FGA"].where(tot["FGA"] > 0)
    d["pts_share"] = d["PTS"] / tot["PTS"].where(tot["PTS"] > 0)
    d["minutes"] = d["MIN"]
    d = d[d["minutes"] > 0].copy()
    d["player_key"] = d["player_id"].astype(str)
    d["sport"] = "nba"
    out = add_prior(d, ["minutes", "min_share", "usage", "fga_share", "pts_share"], WINDOWS["nba"])
    return out[["sport", "season", "game_id", "game_date", "team", "opponent", "player_id", "player", "minutes", "min_share",
                "usage", "fga_share", "pts_share", "prior_games"]
               + [c for c in out.columns if c.startswith("prior") and c != "prior_games"] + ["player_key"]]


def _toi(v) -> float:
    try:
        m, s = str(v).split(":")
        return int(m) + int(s) / 60
    except ValueError:
        return float("nan")


def _name(v) -> str:
    try:
        x = ast.literal_eval(v) if isinstance(v, str) and v.startswith("{") else v
        return x.get("default") if isinstance(x, dict) else str(x)
    except (ValueError, SyntaxError):
        return str(v)


def build_nhl(stats: Path, pp: Path | None) -> pd.DataFrame:
    d = pd.read_csv(stats)
    d = d[d["role"] == "skater"].copy()
    d["game_id"] = d["gamePk"].astype(str)
    d["game_date"] = d["date"].str[:10]
    d["player"] = d["player"].map(_name)
    d["minutes"] = d["timeOnIce"].map(_toi)
    d["shots"] = pd.to_numeric(d["shots"], errors="coerce").fillna(0)
    d["season"] = d["game_id"].str[:4]
    tot = d.groupby(["game_id", "team"])[["minutes", "shots"]].transform("sum")
    d["toi_share"] = d["minutes"] / tot["minutes"].where(tot["minutes"] > 0)
    d["shot_share"] = d["shots"] / tot["shots"].where(tot["shots"] > 0)
    metrics = ["minutes", "toi_share", "shot_share"]
    d["pp_toi_min"] = float("nan"); d["pp_share"] = float("nan"); d["sh_toi_min"] = float("nan")
    if pp and pp.is_file():
        p = pd.read_csv(pp)
        p["game_id"] = p["game_id"].astype(str)
        p["pp_toi_min"] = p["pp_toi_s"] / 60
        p["sh_toi_min"] = p["sh_toi_s"] / 60
        team_pp = p.groupby(["game_id", "team"])["pp_toi_min"].transform("max")  # the longest PP stint on the team ~ its PP time
        p["pp_share"] = p["pp_toi_min"] / team_pp.where(team_pp > 0)
        d = d.drop(columns=["pp_toi_min", "pp_share", "sh_toi_min"]).merge(
            p[["game_id", "player_id", "pp_toi_min", "pp_share", "sh_toi_min"]], on=["game_id", "player_id"], how="left")
        metrics += ["pp_toi_min", "pp_share", "sh_toi_min"]
    d["player_key"] = d["player_id"].astype(str)
    d["sport"] = "nhl"
    d["opponent"] = None
    out = add_prior(d, metrics, WINDOWS["nhl"])
    keep = ["sport", "season", "game_id", "game_date", "team", "opponent", "player_id", "player", "primary_position"] + metrics + ["prior_games"]
    return out[keep + [c for c in out.columns if c.startswith("prior") and c != "prior_games"] + ["player_key"]]


def build_nfl(stats: Path, snaps: Path | None) -> pd.DataFrame:
    d = pd.read_csv(stats, low_memory=False)
    d = d[d["season_type"] == "REG"].copy()
    d["game_date"] = d["season"].astype(str) + "-W" + d["week"].astype(int).map("{:02d}".format)  # week stands in for the date
    d["season"] = d["season"].astype(str)
    for c in ("carries", "targets", "receiving_air_yards", "attempts"):
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0)
    tot = d.groupby(["game_id", "team"])[["carries", "targets", "receiving_air_yards"]].transform("sum")
    d["carry_share"] = d["carries"] / tot["carries"].where(tot["carries"] > 0)
    d["target_share_calc"] = d["targets"] / tot["targets"].where(tot["targets"] > 0)
    d["air_yard_share_calc"] = d["receiving_air_yards"] / tot["receiving_air_yards"].where(tot["receiving_air_yards"] > 0)
    d["name_key"] = d["player_display_name"].map(norm_name)
    d["snap_pct"] = float("nan")
    metrics = ["carry_share", "target_share_calc", "air_yard_share_calc"]
    if snaps and snaps.is_file():
        s = pd.read_csv(snaps)
        s = s[s["game_type"] == "REG"].copy()
        s["name_key"] = s["player"].map(norm_name)
        s = s.drop_duplicates(["season", "week", "team", "name_key"])[["season", "week", "team", "name_key", "offense_pct"]]
        s["season"] = s["season"].astype(str)
        d["week"] = d["week"].astype(int)
        s["week"] = s["week"].astype(int)
        d = d.drop(columns=["snap_pct"]).merge(s.rename(columns={"offense_pct": "snap_pct"}), on=["season", "week", "team", "name_key"], how="left")
        metrics = ["snap_pct"] + metrics
    d["player"] = d["player_display_name"]
    d["opponent"] = d["opponent_team"]
    d["player_key"] = d["player_id"].astype(str)
    d["sport"] = "nfl"
    d = d[(d["carries"] + d["targets"] > 0) | (d.get("snap_pct", 0).fillna(0) > 0)].copy()
    out = add_prior(d, metrics, WINDOWS["nfl"])
    keep = ["sport", "season", "game_id", "game_date", "team", "opponent", "player_id", "player", "position"] + metrics + ["prior_games"]
    return out[keep + [c for c in out.columns if c.startswith("prior") and c != "prior_games"] + ["player_key"]]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True, choices=["nba", "nhl", "nfl"])
    ap.add_argument("--nba-log", type=Path)
    ap.add_argument("--nhl-stats", type=Path)
    ap.add_argument("--nhl-pp", type=Path)
    ap.add_argument("--nfl-stats", type=Path)
    ap.add_argument("--nfl-snaps", type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    if a.sport == "nba" and a.nba_log:
        df = build_nba(a.nba_log)
    elif a.sport == "nhl" and a.nhl_stats:
        df = build_nhl(a.nhl_stats, a.nhl_pp)
    elif a.sport == "nfl" and a.nfl_stats:
        df = build_nfl(a.nfl_stats, a.nfl_snaps)
    else:
        ap.error("the input file for that sport is required")
    df["knowable_when"] = "own values: after_game; prior*: pregame"
    a.out_dir.mkdir(parents=True, exist_ok=True)
    target = a.out_dir / f"share_of_work_{a.sport}.csv.gz"
    tmp = target.with_suffix(".tmp.gz")
    df.to_csv(tmp, index=False, compression="gzip")
    tmp.replace(target)
    print(f"[ok] {a.sport} rows={len(df)} players={df['player_key'].nunique()} -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
