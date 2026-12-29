#!/usr/bin/env python3
"""Build the compact rotation-facts file the NBA answers show: usual minutes, the rest pattern, and a player's minutes and points with and without key teammates.

Inputs (made by the rotation study, scripts/nba_player_rotation_rows.py and nba_player_rotation_table.py; NOT in the repo):
    rows.csv.gz                       one row per player-game: minutes and points by quarter, team, game id, date, name
    nba_player_rotation_table.csv     one row per player: games, avg_min, sit rates, exit/return clocks, Q4 minutes by game type
Output: syndicate/features/scenario/data/nba_rotation_facts.json. No number in the table is changed: it is copied, rounded, with its sample sizes. The with/without splits are
counted here: a teammate counts as 'without' only on games his team played between his first and last game for that team where he has no minutes.
    python scripts/nba_rotation_facts.py --rows ~/rotation_work/rows.csv.gz --table ~/rotation_work/nba_player_rotation_table.csv
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

KEY_TEAMMATE_MIN = 24.0      # a key teammate averages this many minutes
MIN_WITHOUT = 5              # games without him, at least
MIN_WITH = 10                # games with him, at least
KEEP = 4                     # splits kept per player
OUT = Path(__file__).resolve().parents[1] / "syndicate" / "features" / "scenario" / "data" / "nba_rotation_facts.json"


def _r(x, d=1):
    return None if x is None or pd.isna(x) else round(float(x), d)


def splits(rows: pd.DataFrame, table: pd.DataFrame) -> dict[str, list[dict]]:
    rows = rows.copy()
    rows["pid"] = rows["pid"].astype(str)
    rows["mins"] = rows[["min_q1", "min_q2", "min_q3", "min_q4"]].sum(axis=1)
    rows["pts"] = rows[["pts_q1", "pts_q2", "pts_q3", "pts_q4"]].sum(axis=1)
    played = rows[rows["mins"] >= 1.0]
    avg = table.set_index(table["espn_id"].astype(str))["avg_min"].to_dict()
    out: dict[str, list[dict]] = {}
    by_team_game = played.groupby(["team", "game_id"])
    team_games = {t: sorted(g["game_id"].unique(), key=lambda gid: g["date"][g["game_id"] == gid].iloc[0]) for t, g in rows.groupby("team")}
    games_of = {(t, gid): grp for (t, gid), grp in by_team_game}
    for team, grp in played.groupby("team"):
        key_mates = [p for p in grp["pid"].unique() if avg.get(p, 0) >= KEY_TEAMMATE_MIN]
        for t_id in key_mates:
            tg = grp[grp["pid"] == t_id]["game_id"].unique().tolist()
            seq = team_games[team]
            first, last = min(seq.index(g) for g in tg), max(seq.index(g) for g in tg)
            window = seq[first:last + 1]
            wo = [g for g in window if g not in set(tg)]
            if len(wo) < MIN_WITHOUT:
                continue
            for p_id, pg in grp.groupby("pid"):
                if p_id == t_id or avg.get(p_id, 0) < 12:
                    continue
                inwin = pg[pg["game_id"].isin(window)]
                w_with, w_wo = inwin[inwin["game_id"].isin(tg)], inwin[inwin["game_id"].isin(wo)]
                if len(w_wo) < MIN_WITHOUT or len(w_with) < MIN_WITH:
                    continue
                out.setdefault(p_id, []).append({"id": t_id, "n_wo": int(len(w_wo)), "n_w": int(len(w_with)), "min_wo": _r(w_wo["mins"].mean()), "min_w": _r(w_with["mins"].mean()),
                                                 "pts_wo": _r(w_wo["pts"].mean()), "pts_w": _r(w_with["pts"].mean())})
    for p_id, lst in out.items():
        lst.sort(key=lambda x: -abs(x["pts_wo"] - x["pts_w"]))
        out[p_id] = lst[:KEEP]
    return out


def build(rows: pd.DataFrame, table: pd.DataFrame) -> dict:
    names = rows.drop_duplicates("pid").set_index(rows.drop_duplicates("pid")["pid"].astype(str))["name"].to_dict()
    sp = splits(rows, table)
    players = {}
    for _, r in table.iterrows():
        pid = str(int(r["espn_id"]))
        players[pid] = {"name": r["name"], "team": r["team"], "role": r["role"], "games": int(r["games"]), "avg_min": _r(r["avg_min"]),
                        "q2": [_r(r["sit_rate_q2"], 2), int(r["n_sit_q2"]), _r(r["exit_clock_q2"], 0), _r(r["return_clock_q2"], 0)],
                        "q4": [_r(r["sit_rate_q4"], 2), int(r["n_sit_q4"]), _r(r["exit_clock_q4"], 0), _r(r["return_clock_q4"], 0)],
                        "q4min": {"close": [_r(r["q4min_close"]), int(r["n_close"])], "mid": [_r(r["q4min_mid"]), int(r["n_mid"])], "blow": [_r(r["q4min_blow"]), int(r["n_blow"])]},
                        "with_without": [{**s, "name": names.get(s["id"]) or (players.get(s["id"]) or {}).get("name")} for s in sp.get(pid, [])]}
    for p in players.values():                                                           # names for teammates that come later in the table
        for s in p["with_without"]:
            s["name"] = s["name"] or (players.get(s["id"]) or {}).get("name")
    return {"v": 1, "source": "ESPN play logs and box scores, regular season, regulation only", "through": str(pd.to_datetime(rows["date"]).max().date()), "players": players}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", required=True)
    ap.add_argument("--table", required=True)
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    rows, table = pd.read_csv(a.rows), pd.read_csv(a.table)
    doc = build(rows, table)
    Path(a.out).write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    n_ww = sum(1 for p in doc["players"].values() if p["with_without"])
    print(f"players={len(doc['players'])} with_without={n_ww} through={doc['through']} -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
