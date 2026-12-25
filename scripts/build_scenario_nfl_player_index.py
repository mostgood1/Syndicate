"""Build the NFL player-game index for scenario props (offline; the web never parses pbp).

One series per (game, player, stat): the player's cumulative stat at every 60-second checkpoint of
regulation, the team side, the final, and the mean of the player's PRIOR games for that stat (the stand-in
for a pregame expectation in history; >=3 prior games required). Stats: pass_yds, pass_att, pass_td,
rush_yds, rush_att, rec_yds, rec.

    ~/venv/bin/python scripts/build_scenario_nfl_player_index.py --pbp-dir DIR --out nfl_player_index.npz
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

STEP = 60
GRID = np.arange(0, 3601, STEP)
STATS = ["pass_yds", "pass_att", "pass_td", "rush_yds", "rush_att", "rec_yds", "rec"]
MIN_FINAL = {"pass_att": 8, "rush_att": 3, "rec": 1}  # role gate, applied via the stat that defines the role
ROLE_STAT = {"pass_yds": "pass_att", "pass_att": "pass_att", "pass_td": "pass_att",
             "rush_yds": "rush_att", "rush_att": "rush_att", "rec_yds": "rec", "rec": "rec"}
COLS = ["game_id", "season", "week", "season_type", "home_team", "away_team", "posteam", "qtr", "game_seconds_remaining",
        "passer_player_id", "passer_player_name", "passing_yards", "pass_attempt", "pass_touchdown", "sack",
        "rusher_player_id", "rusher_player_name", "rushing_yards", "rush_attempt",
        "receiver_player_id", "receiver_player_name", "receiving_yards", "complete_pass", "play_type"]


def _series(play_t, vals, ids, names):
    """-> {pid: (name, cumulative at GRID)} for the plays where id is not null."""
    out = {}
    m = pd.notna(ids)
    if not m.any():
        return out
    df = pd.DataFrame({"t": play_t[m], "v": vals[m], "id": ids[m], "name": names[m]})
    for pid, g in df.groupby("id", sort=False):
        order = np.argsort(g["t"].to_numpy(), kind="stable")
        t = g["t"].to_numpy()[order]
        v = np.nan_to_num(g["v"].to_numpy(dtype=float)[order])
        cum = np.cumsum(v)
        pos = np.searchsorted(t, GRID, side="right")
        arr = np.where(pos > 0, cum[np.maximum(pos - 1, 0)], 0.0)
        out[str(pid)] = (str(g["name"].iloc[0]), arr)
    return out


def build_game(g: pd.DataFrame):
    g = g[(g["qtr"] <= 4) & g["game_seconds_remaining"].notna()]
    if len(g) < 80:
        return [], set()
    t = 3600.0 - g["game_seconds_remaining"].to_numpy(dtype=float)
    home = str(g["home_team"].iloc[0])
    side_of = lambda team: 0 if str(team) == home else 1
    pa = g["pass_attempt"].fillna(0).to_numpy() == 1
    sk = g["sack"].fillna(0).to_numpy() == 1
    ra = g["rush_attempt"].fillna(0).to_numpy() == 1
    cp = g["complete_pass"].fillna(0).to_numpy() == 1
    team = g["posteam"].to_numpy()
    pid_pass = np.where(pa | sk, g["passer_player_id"].to_numpy(), None)
    # attempts: a sack is not an attempt
    out = []

    def add(stat, ids, names, vals, mask):
        ids = np.where(mask, ids, None)
        for pid, (name, arr) in _series(t, vals, ids, names).items():
            # team of the player: most common posteam on his plays
            sel = (ids == pid)
            tm = pd.Series(team[sel]).mode()
            out.append((stat, pid, name, side_of(tm.iloc[0]) if len(tm) else 0, arr))
    pids = g["passer_player_id"].to_numpy(); pn = g["passer_player_name"].to_numpy()
    add("pass_yds", pids, pn, g["passing_yards"].to_numpy(dtype=float), pa)
    add("pass_att", pids, pn, np.ones(len(g)), pa & ~sk)
    add("pass_td", pids, pn, g["pass_touchdown"].fillna(0).to_numpy(dtype=float), pa)
    rids = g["rusher_player_id"].to_numpy(); rn = g["rusher_player_name"].to_numpy()
    add("rush_yds", rids, rn, g["rushing_yards"].to_numpy(dtype=float), ra)
    add("rush_att", rids, rn, np.ones(len(g)), ra)
    vids = g["receiver_player_id"].to_numpy(); vn = g["receiver_player_name"].to_numpy()
    add("rec_yds", vids, vn, g["receiving_yards"].to_numpy(dtype=float), pa & cp)
    add("rec", vids, vn, np.ones(len(g)), pa & cp)
    # everyone who touched a play in any way (passer, rusher, intended receiver): "played", as books void players who do not
    inv = {str(x) for arr in (pids, rids, vids) for x in arr if isinstance(x, str)}
    return out, inv


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    involved: dict = {}
    rows = []  # (game_id, season, week, stat, pid, name, side, arr)
    for path in sorted(glob.glob(os.path.join(args.pbp_dir, "pbp_*.csv"))):
        df = pd.read_csv(path, usecols=COLS, low_memory=False)
        df = df[df["season_type"] == "REG"]
        for gid, g in df.groupby("game_id", sort=False):
            series, inv = build_game(g)
            involved[str(gid)] = inv
            for stat, pid, name, side, arr in series:
                rows.append((str(gid), int(g["season"].iloc[0]), int(g["week"].iloc[0]), stat, pid, name, side, arr))
        print(f"{Path(path).name}: {len(rows)} series so far", flush=True)
        del df
    # Role gate from information known BEFORE kickoff (2026-12-25 rebuild): a player is in the sample for a team game when, in 2+ of
    # that team's previous 4 games, he reached the role minimum (attempts / carries / catches). The game's own final is never used,
    # and a game where he did nothing is kept as a zero series. (The old gate kept only games with final >= minimum, so "over 0.5
    # receptions" read ~100%.)
    by_pid_stat: dict = defaultdict(dict)       # (pid, stat) -> {gid: row}
    names: dict = {}
    team_games: dict = defaultdict(dict)        # team -> {gid: (season, week)}
    side_team: dict = {}
    for r in rows:
        gid, season, week, stat, pid, name, side, arr = r
        parts = gid.split("_")
        team = parts[3] if side == 0 else parts[2]
        by_pid_stat[(pid, stat)][gid] = r
        names[pid] = name
        team_games[parts[3]][gid] = (season, week)
        team_games[parts[2]][gid] = (season, week)
        side_team[(pid, gid)] = (team, side)
    sel = []
    zero = np.zeros(len(GRID), dtype=float)
    seen_roles = set()
    for (pid, stat0), games in list(by_pid_stat.items()):
        role = ROLE_STAT[stat0]
        if (pid, role) in seen_roles:
            continue
        seen_roles.add((pid, role))
        stats = [x for x in STATS if ROLE_STAT[x] == role]
        teams = {side_team[(pid, g)][0] for g in games}
        role_rows = by_pid_stat.get((pid, role), {})
        for team in teams:
            order = sorted(team_games[team], key=lambda g: team_games[team][g])
            for i, gid in enumerate(order):
                prev = order[max(0, i - 4):i]
                hits = sum(1 for g in prev if g in role_rows and role_rows[g][7][-1] >= MIN_FINAL[role])
                if len(prev) < 4 or hits < 2:
                    continue
                season, week = team_games[team][gid]
                parts = gid.split("_")
                side = 0 if team == parts[3] else 1
                if gid not in role_rows and pid not in involved.get(gid, ()):
                    continue                    # did not play (books void him): not a zero game
                for st_ in stats:
                    r = by_pid_stat.get((pid, st_), {}).get(gid)
                    if r is not None and side_team[(pid, gid)][0] != team:
                        continue
                    sel.append(r if r is not None else (gid, season, week, st_, pid, names[pid], side, zero))
    sel.sort(key=lambda r: (r[1], r[2]))
    hist: dict = defaultdict(list)
    prior = np.full(len(sel), np.nan); prior_n = np.zeros(len(sel), dtype=np.int16)
    for i, (gid, season, week, stat, pid, name, side, arr) in enumerate(sel):
        h = hist[(pid, stat)]
        # prior games strictly before this (season, week)
        prev = [v for (s, w, v) in h if (s, w) < (season, week)]
        if len(prev) >= 3:
            prior[i] = float(np.mean(prev)); prior_n[i] = len(prev)
        h.append((season, week, arr[-1]))
    cum = np.array([r[7] for r in sel], dtype=np.int16)
    np.savez_compressed(args.out, game_id=np.array([r[0] for r in sel]), season=np.array([r[1] for r in sel], dtype=np.int16),
                        week=np.array([r[2] for r in sel], dtype=np.int8), stat=np.array([STATS.index(r[3]) for r in sel], dtype=np.int8),
                        pid=np.array([r[4] for r in sel]), name=np.array([r[5] for r in sel]), side=np.array([r[6] for r in sel], dtype=np.int8),
                        prior=prior.astype(np.float32), prior_n=prior_n, cum=cum, step=np.array(STEP))
    print(f"wrote {args.out}: {len(sel)} series, {Path(args.out).stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
