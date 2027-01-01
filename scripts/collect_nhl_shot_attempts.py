"""Collect every NHL shot attempt (goal, shot on goal, missed, blocked) with its location, from the league's public play-by-play.

OFF BY DEFAULT and manual; nothing in the app reads the output. Source: ``https://api-web.nhle.com/v1/gamecenter/<id>/play-by-play``
(public, no key, the same api-web host the schedule and boxscore collectors already use). One request per game, ``--pause`` seconds
(default 2) before EACH, a generic User-Agent, 404 = not played yet, and a stop after 5 consecutive failures (a refusal).
Per-game results are cached in ``--cache-dir`` so a stopped run resumes. Regular season only (game ids 02xxxx, up to 1,312 a season).

    ~/venv/bin/python scripts/collect_nhl_shot_attempts.py --seasons 2025,2026 --out-dir DIR --cache-dir SCRATCH

``--seasons`` are START years (2025 = 2025-26). Only games the league marks OFF or FINAL are kept. Writes
``<out-dir>/nhl_shot_attempts_<season>.csv.gz`` (rewritten as it goes), one row per attempt:

  game_id, game_start_utc, event_id, period, period_type, seconds_elapsed (game clock from puck drop, regulation and overtime; shootouts dropped),
  event (goal | shot-on-goal | missed-shot | blocked-shot), shooter_id, shooter_team, home_away (of the shooter's team), shot_type,
  x_ft, y_ft (rink feet, rotated so the shooter's team attacks toward +x; the goal line centre is x=89, y=0), distance_ft, angle_deg (0 = straight on, 90 = level with the goal line, above 90 = from behind it),
  skaters_for, skaters_against (on ice incl. none of the goalies), empty_net (the defending goalie is off), goalie_id (defending goalie, blank if none),
  seconds_since_prev_attempt_same_team and prev_attempt_event (rebound features, within the same period), goals_for, goals_against (before this attempt),
  collected_at, knowable_when (= after_game).

Locations are the league's own tracking coordinates; a few attempts have none (blank x_ft, y_ft, distance_ft, angle_deg).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

UA = "research-collector/1.0"
GAMES_PER_SEASON = 1312
GOAL_X = 89.0
EVENTS = ("goal", "shot-on-goal", "missed-shot", "blocked-shot")
COLUMNS = ["game_id", "game_start_utc", "event_id", "period", "period_type", "seconds_elapsed", "event", "shooter_id", "shooter_team", "home_away",
           "shot_type", "x_ft", "y_ft", "distance_ft", "angle_deg", "skaters_for", "skaters_against", "empty_net", "goalie_id",
           "seconds_since_prev_attempt_same_team", "prev_attempt_event", "goals_for", "goals_against", "collected_at", "knowable_when"]


class Refused(RuntimeError):
    pass


def _clock(s: str) -> int:
    m, sec = s.split(":")
    return int(m) * 60 + int(sec)


def parse_game(pbp: dict, stamp: str) -> list:
    """Shot attempts of one finished game, in play order."""
    gid = str(pbp["id"])
    home_id, away_id = pbp["homeTeam"]["id"], pbp["awayTeam"]["id"]
    abbr = {home_id: pbp["homeTeam"]["abbrev"], away_id: pbp["awayTeam"]["abbrev"]}
    out, prev = [], {}  # prev: team id -> (period, seconds, event)
    score = {home_id: 0, away_id: 0}
    for p in sorted(pbp.get("plays", []), key=lambda x: x.get("sortOrder", 0)):
        ev = p.get("typeDescKey")
        if ev not in EVENTS:
            continue
        per = p["periodDescriptor"]
        if per.get("periodType") == "SO":
            continue
        d = p.get("details", {})
        team = d.get("eventOwnerTeamId")
        shooter = d.get("shootingPlayerId") or d.get("scoringPlayerId")
        if team not in abbr or shooter is None:
            continue
        secs = (per["number"] - 1) * 1200 + _clock(p["timeInPeriod"]) if per["number"] <= 3 else 3600 + (per["number"] - 4) * 300 + _clock(p["timeInPeriod"])
        home = team == home_id
        code = str(p.get("situationCode", ""))
        sk_for = sk_against = None
        empty = None
        if len(code) == 4 and code.isdigit():
            ag, asks, hsk, hg = (int(c) for c in code)
            sk_for, sk_against = (hsk, asks) if home else (asks, hsk)
            empty = int((ag if home else hg) == 0)
        x = y = dist = ang = None
        if d.get("xCoord") is not None and d.get("yCoord") is not None:
            side = p.get("homeTeamDefendingSide")
            if side in ("left", "right"):
                # the home team defends `side`, so it attacks the other end; the away team attacks the home team's end
                toward_pos = (side == "left") == home
                sgn = 1.0 if toward_pos else -1.0
                x, y = d["xCoord"] * sgn, float(d["yCoord"])
                dist = math.hypot(GOAL_X - x, y)
                ang = math.degrees(math.atan2(abs(y), GOAL_X - x))
        pv = prev.get(team)
        since = prev_ev = None
        if pv and pv[0] == per["number"]:
            since, prev_ev = secs - pv[1], pv[2]
        other = away_id if home else home_id
        out.append({"game_id": gid, "game_start_utc": pbp.get("startTimeUTC", ""), "event_id": p.get("eventId"), "period": per["number"], "period_type": per.get("periodType"),
                    "seconds_elapsed": secs, "event": ev, "shooter_id": shooter, "shooter_team": abbr[team], "home_away": "home" if home else "away",
                    "shot_type": d.get("shotType", ""), "x_ft": x, "y_ft": y, "distance_ft": None if dist is None else round(dist, 2),
                    "angle_deg": None if ang is None else round(ang, 2), "skaters_for": sk_for, "skaters_against": sk_against, "empty_net": empty,
                    "goalie_id": d.get("goalieInNetId", ""), "seconds_since_prev_attempt_same_team": since, "prev_attempt_event": prev_ev,
                    "goals_for": score[team], "goals_against": score[other], "collected_at": stamp, "knowable_when": "after_game"})
        prev[team] = (per["number"], secs, ev)
        if ev == "goal":
            score[team] += 1
    return out


def _fetch(url: str, pause: float, state: dict, stop_after: int):
    time.sleep(pause)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            state["fails"] = 0
            return resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            state["fails"] = 0
            return None
        state["fails"] += 1
    except (urllib.error.URLError, TimeoutError):
        state["fails"] += 1
    if state["fails"] >= stop_after:
        raise Refused(f"{state['fails']} consecutive failures at {url}")
    return None


def write_season(path: Path, rows: list) -> None:
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seasons", default="2025")
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--cache-dir", required=True, type=Path)
    ap.add_argument("--pause", type=float, default=2.0)
    ap.add_argument("--stop-after-errors", type=int, default=5)
    ap.add_argument("--max-games", type=int, default=GAMES_PER_SEASON)
    ap.add_argument("--stop-after-unplayed", type=int, default=0, help="daily mode: stop a season after this many unplayed games in a row (0 = walk every id)")
    args = ap.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    state = {"fails": 0}
    args.out_dir.mkdir(parents=True, exist_ok=True)
    args.cache_dir.mkdir(parents=True, exist_ok=True)
    for season in (int(s) for s in args.seasons.split(",") if s.strip()):
        rows, unplayed_run, played = [], 0, 0
        try:
            for n in range(1, args.max_games + 1):
                gid = f"{season}02{n:04d}"
                cache = args.cache_dir / f"shots_{gid}.json"
                if cache.is_file():
                    rows.extend(json.loads(cache.read_text()))
                    played += 1
                    continue
                txt = _fetch(f"https://api-web.nhle.com/v1/gamecenter/{gid}/play-by-play", args.pause, state, args.stop_after_errors)
                if not txt:
                    unplayed_run += 1
                    if args.stop_after_unplayed and unplayed_run >= args.stop_after_unplayed:
                        break
                    continue
                pbp = json.loads(txt)
                if pbp.get("gameState") not in ("OFF", "FINAL"):
                    unplayed_run += 1 if pbp.get("gameState") in ("FUT", "PRE") else 0
                    if args.stop_after_unplayed and unplayed_run >= args.stop_after_unplayed:
                        break
                    continue
                unplayed_run = 0
                g = parse_game(pbp, stamp)
                cache.write_text(json.dumps(g))
                rows.extend(g)
                played += 1
                if played % 50 == 0:
                    write_season(args.out_dir / f"nhl_shot_attempts_{season}.csv.gz", rows)
                    print(f"[{season}] {played} games, {len(rows)} attempts", flush=True)
        except Refused as exc:
            print(f"[stop] {exc}", file=sys.stderr)
            write_season(args.out_dir / f"nhl_shot_attempts_{season}.csv.gz", rows)
            return 1
        write_season(args.out_dir / f"nhl_shot_attempts_{season}.csv.gz", rows)
        print(f"[ok] {season}: {played} games, {len(rows)} attempts", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
