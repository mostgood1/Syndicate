"""Soccer player history as known before each match: how often he starts, how long he plays, shots and shots on target per 90 minutes over his last 5, 10 and 20
matches, and against THIS opponent before, plus rest.

OFF BY DEFAULT; an offline table, nothing in the app reads it. Input: the ESPN per-match player logs the fleet already keeps
(``soccer_source/<league>/history/player_match_log_<year>.csv``: starter, minutes, shots, shots on target, goals, assists; about 320,000 rows,
2024 to now, 13 leagues and cups), copied read-only into a folder. No new collection and no outside request.

One row per player-match (``soccer_player_history.csv.gz``). Columns:
  ids        league, season, date, event_id (match), player_id, player_name, team, opponent, side, position (as played that day)
  before     ``*_l5_before``, ``*_l10_before``, ``*_l20_before``  over his previous 5 / 10 / 20 matches in ANY competition in the files, and
             ``*_vs_opp_before`` over his previous matches against this same opponent (all files; ``vs_opp_matches_n_before`` says how many):
               starts_rate_pct            share of those matches he started, in percent
               minutes_mean               average minutes
               shots_per90 / shots_on_target_per90 / goals_per90 / assists_per90   minutes-weighted (total / total minutes x 90)
               matches_n                  how many matches the mean is over (fewer than the window early on)
               minutes_sum                total minutes behind the per-90 rates; a rate over under ~180 minutes is noise (one shot in a 1-minute cameo is 90 per 90)
             days_rest_before (days since his previous match), team_days_rest_before, opponent_days_rest_before, matches_in_last_14d_before
  after      ``actual_*`` starter, minutes, shots, shots_on_target, goals, assists of THIS match (known only after it; never inputs)
Only ``*_before`` columns and the rest columns may be used as inputs; a test rebuilds the table from a log cut off before a match and gets the same values.

Caveats: the source lists players who appeared (1% of rows are 0-minute substitutes), so an unused squad player has no row and ``starts_rate_pct`` is
the share of matches he appeared in that he started. Shots in cup ties after 90 minutes count their extra-time minutes. A player who changes club keeps
his history. ``--holdout-from`` (default 2026-12-14) sends those matches to ``*_holdout.csv.gz``, never summarised here.
A second file, ``soccer_player_latest.csv.gz``, holds each player's state after his last match (same columns, ``as_of`` = that date) for tonight's joins.

    ~/venv/bin/python scripts/build_soccer_player_history.py --logs-dir ~/reasons_inputs/soccer --out-dir OUT
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

WINDOWS = (5, 10, 20)
STATS = ["shots", "shots_on_target", "goals", "assists"]


def load(folder: Path) -> pd.DataFrame:
    frames = []
    for p in sorted(folder.glob("*.csv")):
        d = pd.read_csv(p, low_memory=False)
        if "league" in d.columns and len(d):
            frames.append(d)
    d = pd.concat(frames, ignore_index=True).drop_duplicates(["event_id", "player_id"])
    d["date"] = d["date"].astype(str).str[:10]
    d["player_id"] = d["player_id"].astype(str)
    d["event_id"] = d["event_id"].astype(str)
    for c in ["minutes", "starter"] + STATS:
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0.0)
    return d.sort_values(["date", "event_id", "player_id"]).reset_index(drop=True)


def _agg(block: pd.DataFrame, tag: str) -> dict:
    """block: the rows a feature is taken over (already only earlier matches)."""
    n = len(block)
    out = {f"matches_n_{tag}": n}
    if not n:
        return out
    mins = block["minutes"].sum()
    out[f"starts_rate_pct_{tag}"] = 100.0 * block["starter"].mean()
    out[f"minutes_mean_{tag}"] = block["minutes"].mean()
    out[f"minutes_sum_{tag}"] = mins
    for s in STATS:
        out[f"{s}_per90_{tag}"] = float(block[s].sum() / mins * 90.0) if mins > 0 else np.nan
    return out


def build(d: pd.DataFrame) -> pd.DataFrame:
    # team schedule: a team's previous match date, for the team and opponent rest columns
    tm = d.groupby(["team", "event_id"], sort=False)["date"].first().reset_index().sort_values(["team", "date", "event_id"])
    tm["prev_team_date"] = tm.groupby("team")["date"].shift(1)
    tm_prev = {(r.team, r.event_id): r.prev_team_date for r in tm.itertuples(index=False)}
    rows = []
    for pid, g in d.groupby("player_id", sort=False):
        g = g.sort_values(["date", "event_id"]).reset_index(drop=True)
        dates = pd.to_datetime(g["date"]).to_numpy()
        for i in range(len(g)):
            r = g.iloc[i]
            # strictly earlier DATES only: a second match on the same day (never real) must not see the first
            j = i
            while j > 0 and g["date"].iat[j - 1] == r["date"]:
                j -= 1
            prior = g.iloc[:j]
            row = {"league": r["league"], "season": r["season"], "date": r["date"], "event_id": r["event_id"], "player_id": pid, "player_name": r["player_name"],
                   "team": r["team"], "opponent": r["opponent"], "side": r["side"], "position": r["position"]}
            for w in WINDOWS:
                row.update(_agg(prior.tail(w), f"l{w}_before"))
            row.update(_agg(prior[prior["opponent"] == r["opponent"]], "vs_opp_before"))
            row["days_rest_before"] = (pd.Timestamp(r["date"]) - pd.Timestamp(prior["date"].iat[-1])).days if j else np.nan
            row["matches_in_last_14d_before"] = int((dates[:j] >= (dates[i] - np.timedelta64(14, "D"))).sum())
            tp = tm_prev.get((r["team"], r["event_id"]))
            row["team_days_rest_before"] = (pd.Timestamp(r["date"]) - pd.Timestamp(tp)).days if isinstance(tp, str) else np.nan
            op = tm_prev.get((r["opponent"], r["event_id"]))
            row["opponent_days_rest_before"] = (pd.Timestamp(r["date"]) - pd.Timestamp(op)).days if isinstance(op, str) else np.nan
            for c in ["starter", "minutes"] + STATS:
                row[f"actual_{c}"] = r[c]
            rows.append(row)
    return pd.DataFrame(rows)


def latest(d: pd.DataFrame) -> pd.DataFrame:
    """each player's state AFTER his last match: the same *_before columns computed over all of his matches."""
    rows = []
    for pid, g in d.groupby("player_id", sort=False):
        g = g.sort_values(["date", "event_id"])
        last = g.iloc[-1]
        row = {"player_id": pid, "player_name": last["player_name"], "team": last["team"], "last_league": last["league"], "as_of": last["date"]}
        for w in WINDOWS:
            row.update(_agg(g.tail(w), f"l{w}_now"))
        rows.append(row)
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--logs-dir", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--holdout-from", default="2026-12-14")
    a = ap.parse_args()
    d = load(a.logs_dir)
    t = build(d)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    hold = t["date"] >= a.holdout_from
    t[~hold].to_csv(a.out_dir / "soccer_player_history.csv.gz", index=False, compression="gzip")
    t[hold].to_csv(a.out_dir / "soccer_player_history_holdout.csv.gz", index=False, compression="gzip")
    latest(d).to_csv(a.out_dir / "soccer_player_latest.csv.gz", index=False, compression="gzip")
    print(f"[ok] soccer_player_history: train={int((~hold).sum())} holdout={int(hold.sum())} columns={t.shape[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
