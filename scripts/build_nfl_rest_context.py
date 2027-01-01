"""NFL rest context for the display-only rest gate: each team's usual starters and a conservative win-bound motivation class, in one small JSON file.

DISPLAY ONLY. Plain script, standard library only, no keys. Writes `<data root>/scenario/nfl_rest_context.json` whole to a temp name and renames it.
Sources (nflverse release files, cached 6 hours in --cache-dir): `snap_counts_<season>.csv` and `schedules_games.csv`.

Usual starter (the same rule the 2027-01-01 resting-starters test used): a player who took 50% or more of his team's snaps in the team's PREVIOUS
game and averaged 50% or more over the team's earlier games that season, top 22 by average share. Names are stored normalised (`nk`).

Motivation is a win-bound proxy that ignores tiebreakers, per conference: `eliminated` (even winning out trails the 7th-best floor of the others),
`top_seed_locked` (floor above the 2nd-best ceiling of the others), `clinched_berth` (floor above the 8th-best ceiling), else `alive`.
Only `top_seed_locked` is ever used as an early warning; the 51-cell test found no cover or total effect for the other classes.

    python scripts/build_nfl_rest_context.py --season 2026 --week 17 --out <data root>/scenario/nfl_rest_context.json
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

NFLV = "https://github.com/nflverse/nflverse-data/releases/download"
UA = "research-collector/1.0"
AFC = {"BAL", "BUF", "CIN", "CLE", "DEN", "HOU", "IND", "JAX", "KC", "LV", "LAC", "MIA", "NE", "NYJ", "PIT", "TEN"}
FIX = {"LAR": "LA", "WSH": "WAS", "JAC": "JAX", "OAK": "LV", "SD": "LAC", "STL": "LA"}
STARTER_SHARE = 0.5
TOP_N = 22


def nk(name) -> str:
    s = re.sub(r"[^a-z ]", "", str(name or "").lower().replace(".", "").replace("-", " "))
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", s).strip()


def _abbr(t: str) -> str:
    return FIX.get(t, t)


def usual_starters(snap_rows: list[dict], team: str, before_week: int) -> list[str]:
    """Names of the team's usual starters going into `before_week` (see module note). Pure."""
    shares: dict[str, dict[int, float]] = defaultdict(dict)
    weeks: set[int] = set()
    for r in snap_rows:
        if str(r.get("game_type") or "REG") != "REG" or _abbr(str(r.get("team"))) != team:
            continue
        try:
            wk = int(float(r["week"]))
            sh = max(float(r.get("offense_pct") or 0), float(r.get("defense_pct") or 0))
        except (KeyError, ValueError):
            continue
        if wk < before_week:
            weeks.add(wk)
            shares[nk(r.get("player"))][wk] = sh
    if not weeks:
        return []
    prev = max(weeks)
    avg = {n: sum(v.values()) / len(v) for n, v in shares.items()}
    cands = [n for n, v in shares.items() if avg[n] >= STARTER_SHARE and v.get(prev, 0.0) >= STARTER_SHARE]
    cands.sort(key=lambda n: -avg[n])
    return cands[:TOP_N]


def motivation(games: list[dict], week: int) -> dict[str, str]:
    """Class per team going into `week`. `games`: regular-season rows with week, home_team, away_team, home_score, away_score (blank = unplayed). Pure."""
    wins: dict[str, float] = defaultdict(float)
    rem: dict[str, int] = defaultdict(int)
    teams: set[str] = set()
    for g in games:
        h, a = _abbr(g["home_team"]), _abbr(g["away_team"])
        teams.update((h, a))
        played = str(g.get("home_score") or "").strip() not in ("", "NA") and int(float(g["week"])) < week
        if played:
            hs, as_ = float(g["home_score"]), float(g["away_score"])
            wins[h] += 1.0 if hs > as_ else 0.5 if hs == as_ else 0.0
            wins[a] += 1.0 if as_ > hs else 0.5 if hs == as_ else 0.0
        elif int(float(g["week"])) >= week:
            rem[h] += 1
            rem[a] += 1
    out: dict[str, str] = {}
    for t in teams:
        same = [x for x in teams if (x in AFC) == (t in AFC) and x != t]
        if len(same) < 8:
            out[t] = "alive"
            continue
        floor_ = sorted((wins[x] for x in same), reverse=True)
        ceil_ = sorted((wins[x] + rem[x] for x in same), reverse=True)
        if wins[t] + rem[t] < floor_[6]:
            out[t] = "eliminated"
        elif wins[t] > ceil_[1]:
            out[t] = "top_seed_locked"
        elif wins[t] > ceil_[7]:
            out[t] = "clinched_berth"
        else:
            out[t] = "alive"
    return out


def cached(path: Path, url: str, max_age_s: float) -> bytes:
    if path.exists() and time.time() - path.stat().st_mtime < max_age_s:
        return path.read_bytes()
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=90) as r:
        data = r.read()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return data


def build(season: int, week: int, snap_rows: list[dict], sched_rows: list[dict]) -> dict:
    reg = [g for g in sched_rows if str(g.get("season")) == str(season) and g.get("game_type") == "REG"]
    mot = motivation(reg, week)
    teams = {t: {"starters": usual_starters(snap_rows, t, week), "motivation": mot.get(t, "alive")} for t in sorted(mot)}
    return {"built": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "season": season, "week": week,
            "rule": "starters: 50%+ snaps in previous game and season average, top 22; motivation: conservative win bounds, tiebreakers ignored", "teams": teams}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--week", type=int, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cache-dir", type=Path, default=None)
    a = ap.parse_args(argv)
    cdir = a.cache_dir or a.out.parent / ".nfl_rest_cache"
    snaps = list(csv.DictReader(io.StringIO(cached(cdir / f"snap_counts_{a.season}.csv", f"{NFLV}/snap_counts/snap_counts_{a.season}.csv", 6 * 3600).decode("utf-8"))))
    sched = list(csv.DictReader(io.StringIO(cached(cdir / "schedules_games.csv", "https://github.com/nflverse/nfldata/raw/master/data/games.csv", 6 * 3600).decode("utf-8"))))
    doc = build(a.season, a.week, snaps, sched)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = a.out.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1), encoding="utf-8")
    os.replace(tmp, a.out)
    print(f"REST_CONTEXT teams={len(doc['teams'])} season={a.season} week={a.week} -> {a.out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
