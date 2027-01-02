#!/usr/bin/env python3
"""Absent-starter table from college basketball box scores, one row per team-game.

'Regular' (as known before a game) = a player who started at least half of the team's previous up-to-8 games and played
in at least half of them (so needs 3+ prior team games). Two kinds of columns, kept apart:
  inferred_out_*   KNOWABLE before the game: regulars (as of before the LAST game) who did not play in the last game.
                   Worked out by us from the box score, never an official status; knowable_when = after_previous_game.
  absent_*         the OUTCOME of this game: regulars (as of before this game) who did not play in it. Not knowable
                   before the game; use only for study and for live 'regular starter with no minutes' checks.
Usage: build_absent_starters.py --box cbb_box_mens.csv --out absent_starters_mens.csv
"""
import argparse, csv, collections, sys

N = 8


def played(r):
    try:
        return (not int(r["did_not_play"])) and float(r["minutes"] or 0) > 0
    except ValueError:
        return False


def regulars(history):
    """history: list of {player_id: (started, played, minutes, name)} for the prior games, oldest first."""
    last = history[-N:]
    if len(last) < 3:
        return {}
    agg = collections.defaultdict(lambda: [0, 0, 0.0, ""])
    for g in last:
        for pid, (s, p, m, name) in g.items():
            a = agg[pid]
            a[0] += s
            a[1] += p
            a[2] += m
            a[3] = name
    n = len(last)
    return {pid: {"name": a[3], "avg_min": round(a[2] / max(a[1], 1), 1), "starts": a[0]}
            for pid, a in agg.items() if a[0] * 2 >= n and a[1] * 2 >= n}


COLS = ["game_id", "game_start_utc", "sport", "team_id", "team", "opp_team_id", "home_away", "n_regulars_before",
        "inferred_out_count", "inferred_out_names", "inferred_out_minutes", "knowable_when_inferred",
        "absent_count", "absent_names", "absent_minutes", "absent_is_outcome"]


def build(box_rows):
    games = collections.defaultdict(dict)  # (team_id, game_id) -> meta + players
    for r in box_rows:
        g = games.setdefault((r["team_id"], r["game_id"]), {"meta": r, "players": {}})
        g["players"][r["player_id"]] = (int(r["starter"]), int(played(r)), float(r["minutes"] or 0) if played(r) else 0.0, r["player"])
    by_team = collections.defaultdict(list)
    for (tid, gid), g in games.items():
        by_team[tid].append((g["meta"]["game_start_utc"], gid, g))
    out = []
    for tid, lst in by_team.items():
        lst.sort()
        hist = []
        for start, gid, g in lst:
            reg = regulars(hist)
            prev_reg = regulars(hist[:-1]) if hist else {}
            inferred = [p for p in prev_reg if not hist[-1].get(p, (0, 0, 0, ""))[1]] if hist else []
            absent = [p for p in reg if not g["players"].get(p, (0, 0, 0, ""))[1]]
            m = g["meta"]
            out.append({"game_id": gid, "game_start_utc": start, "sport": m["sport"], "team_id": tid, "team": m["team"],
                        "opp_team_id": m["opp_team_id"], "home_away": m["home_away"], "n_regulars_before": len(reg),
                        "inferred_out_count": len(inferred), "inferred_out_names": "|".join(prev_reg[p]["name"] for p in inferred),
                        "inferred_out_minutes": round(sum(prev_reg[p]["avg_min"] for p in inferred), 1),
                        "knowable_when_inferred": "after_previous_game",
                        "absent_count": len(absent), "absent_names": "|".join(reg[p]["name"] for p in absent),
                        "absent_minutes": round(sum(reg[p]["avg_min"] for p in absent), 1), "absent_is_outcome": 1})
            hist.append(g["players"])
    out.sort(key=lambda r: (r["game_start_utc"], r["team_id"]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--box", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    with open(a.box, newline="") as f:
        rows = build(list(csv.DictReader(f)))
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(rows)
    print("team-games", len(rows), "with an inferred-out regular", sum(1 for r in rows if r["inferred_out_count"]),
          "with an absent regular", sum(1 for r in rows if r["absent_count"]))


if __name__ == "__main__":
    main()
