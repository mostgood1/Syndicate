"""Build each men's college team's season profile from the saved player-game box (ncaab_source/data/processed/player_game_box_<season>.csv) and write ONE small file,
<data root>/scenario/ncaab_team_profiles.json, that Ask's live card reads: tempo, offence and defence per 100 possessions, shooting, three-point rate, turnovers, offensive rebounds,
free throws and the strength of the opponents faced, plus the league average of each. Reads one saved file (about 11 MB), no network, no book, no paid call. Display data only.

    python scripts/build_ncaab_team_profiles.py --root <data root> [--season 2027] [--loop 21600]

A possession is the usual box-score estimate: shots tried, less offensive rebounds, plus turnovers, plus 0.475 of the free throws tried (the same as the live box writer uses)."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

COLS = ("pts", "fga", "fgm", "threes_att", "threes", "fta", "ftm", "oreb", "dreb", "tov", "min")
MIN_GAMES = 3


def _f(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def team_games(path: Path) -> dict:
    """{(game_id, team_id): {"opp": opp_id, "date": date, <COLS>: team totals}} summed over the team's players (did-not-play rows add nothing)."""
    out: dict = {}
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r.get("dnp") in ("1", "1.0", "True", "true"):
                continue
            k = (r["game_id"], r["team_id"])
            t = out.setdefault(k, {"opp": r["opp_id"], "date": r["date"], **{c: 0.0 for c in COLS}})
            for c in COLS:
                t[c] += _f(r.get(c))
    return out


def poss(t: dict) -> float:
    return t["fga"] - t["oreb"] + t["tov"] + 0.475 * t["fta"]


def profiles(tg: dict, min_games: int = MIN_GAMES) -> dict:
    by_game: dict = defaultdict(dict)
    for (gid, tid), t in tg.items():
        by_game[gid][tid] = t
    acc: dict = defaultdict(lambda: defaultdict(float))
    games: dict = defaultdict(list)
    for gid, sides in by_game.items():
        if len(sides) != 2:
            continue                                  # a game with one side saved cannot give a defence or an opponent
        (a, ta), (b, tb) = sorted(sides.items())
        for tid, me, op, oid in ((a, ta, tb, b), (b, tb, ta, a)):
            pm, po = poss(me), poss(op)
            if pm <= 20 or po <= 20:
                continue
            p = (pm + po) / 2
            m = acc[tid]
            m["games"] += 1; m["poss"] += p; m["pts"] += me["pts"]; m["opp_pts"] += op["pts"]
            for c in ("fga", "fgm", "threes_att", "threes", "fta", "ftm", "oreb", "tov"):
                m[c] += me[c]
            m["opp_dreb"] += op["dreb"]; m["opp_fga"] += op["fga"]; m["opp_fgm"] += op["fgm"]; m["opp_threes"] += op["threes"]; m["opp_tov"] += op["tov"]
            games[tid].append((oid, gid))
    teams: dict = {}
    for tid, m in acc.items():
        if m["games"] < min_games:
            continue
        pos = m["poss"]
        efg = (m["fgm"] + 0.5 * m["threes"]) / m["fga"] if m["fga"] else None
        opp_efg = (m["opp_fgm"] + 0.5 * m["opp_threes"]) / m["opp_fga"] if m["opp_fga"] else None
        teams[tid] = {"games": int(m["games"]), "pace": round(pos / m["games"], 1), "ortg": round(100 * m["pts"] / pos, 1), "drtg": round(100 * m["opp_pts"] / pos, 1),
                      "efg": round(efg, 3) if efg is not None else None, "opp_efg": round(opp_efg, 3) if opp_efg is not None else None,
                      "three_rate": round(m["threes_att"] / m["fga"], 3) if m["fga"] else None, "three_pct": round(m["threes"] / m["threes_att"], 3) if m["threes_att"] else None,
                      "tov_rate": round(m["tov"] / pos, 3), "orb_rate": round(m["oreb"] / (m["oreb"] + m["opp_dreb"]), 3) if (m["oreb"] + m["opp_dreb"]) else None,
                      "ft_rate": round(m["fta"] / m["fga"], 3) if m["fga"] else None, "pts_per_game": round(m["pts"] / m["games"], 1), "opp_pts_per_game": round(m["opp_pts"] / m["games"], 1),
                      "total_per_game": round((m["pts"] + m["opp_pts"]) / m["games"], 1)}
    # opponent level: the average of the opponents' own net rating (ortg - drtg) over the games played (a plain one-pass strength, not an adjusted rating)
    for tid, t in teams.items():
        nets = [teams[o]["ortg"] - teams[o]["drtg"] for o, _g in games[tid] if o in teams]
        t["opp_net"] = round(sum(nets) / len(nets), 1) if nets else None
        t["net"] = round(t["ortg"] - t["drtg"], 1)
    keys = ("pace", "ortg", "drtg", "efg", "opp_efg", "three_rate", "three_pct", "tov_rate", "orb_rate", "ft_rate", "pts_per_game", "total_per_game")
    league = {k: round(sum(t[k] for t in teams.values() if t.get(k) is not None) / max(1, sum(1 for t in teams.values() if t.get(k) is not None)), 3) for k in keys}
    return {"teams": teams, "league": league}


def build(root: Path, season: str) -> dict:
    src = root / "ncaab_source" / "data" / "processed" / f"player_game_box_{season}.csv"
    p = profiles(team_games(src))
    return {"updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), "season": season, "source": f"player_game_box_{season}.csv", "min_games": MIN_GAMES, **p}


def write(root: Path, season: str) -> dict:
    doc = build(root, season)
    out = root / "scenario" / "ncaab_team_profiles.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, out)
    return doc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=None)
    ap.add_argument("--season", default="2027")
    ap.add_argument("--loop", type=int, default=0)
    a = ap.parse_args()
    root = Path(a.root) if a.root else Path(os.environ.get("SYNDICATE_DATA_ROOT") or ".")
    while True:
        try:
            d = write(root, a.season)
            print(f"TEAM_PROFILES teams={len(d['teams'])} league_pace={d['league'].get('pace')}", flush=True)
        except Exception as exc:  # noqa: BLE001 -- keep the last file, try again next pass
            print(f"TEAM_PROFILES_FAILED {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        if not a.loop:
            return 0
        time.sleep(a.loop)


if __name__ == "__main__":
    raise SystemExit(main())
