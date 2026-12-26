"""Backfill ESPN's public college-basketball game data (men's and women's) into compact local files.

OFF BY DEFAULT and manual: nothing schedules it. Free public ESPN feed, no key, no account, no AI. One request per
second-and-more: ``--pause`` (default 2 s) sits between EVERY request, the run stops at once on a 403 or 429, retries a
5xx or timeout up to 3 times with growing waits, and gives up after 10 failures in a row. It never works around a refusal.

    ~/venv/bin/python scripts/collect_espn_college_hoops_history.py --league ncaam --season 2024_25 --out-dir DIR

Per final game it stores ONE line (gzip, appended per date) in ``<out-dir>/<league>/games_<YYYY-MM-DD>.jsonl.gz``:
event id, date, teams (id, name, abbreviation, home or away, score, half scores), neutral site, conference game,
venue, attendance, the officials (names and roles), every play (sequence, period, clock, type, team, running score,
scoring flag, player ids, wall-clock time when ESPN has it, the text), the player box score (minutes, points, shots,
rebounds, assists, turnovers, steals, blocks, fouls, starter, did-not-play) and ESPN's own odds block if the game has
one (provider, spread, total; the timing of those numbers is NOT stated by ESPN, so treat as unverified, not a close).
Each line carries ``fetched_at``. Everything is as ESPN reported it after the game, so it is history, not pregame data.

Resume: ``<out-dir>/<league>/_done_events.txt`` lists finished event ids and ``_done_dates.txt`` the dates whose
scoreboard was fully walked, so a rerun (after a crash, a restart, or ``--max-games``) continues where it stopped. Memory
stays small (one game at a time). Disk is about 15-25 KB per game after compression.
"""

from __future__ import annotations

import argparse
import gzip
import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball"
PATHS = {"ncaam": "mens-college-basketball", "ncaaw": "womens-college-basketball"}
# regular season through the national championship, inclusive (a day or two of slack either side)
SEASONS = {
    "2020_21": ("2020-11-25", "2021-04-06"), "2021_22": ("2021-11-01", "2022-04-06"),
    "2022_23": ("2022-11-01", "2023-04-04"), "2023_24": ("2023-11-01", "2024-04-09"),
    "2024_25": ("2024-11-01", "2025-04-09"), "2025_26": ("2025-11-01", "2026-04-08"),
}
UA = "research-collector/1.0"
DROP_KEYS = {"links", "logo", "logos", "images", "headshot", "uid", "guid", "image"}


class Refused(Exception):
    """The site said no (403/429); stop the whole run."""


def fetch(url: str, pause: float) -> dict | None:
    """GET json; None for an exhausted retry on 5xx/timeouts; raises Refused on 403/429."""
    waits = [0, 20, 60]
    last = None
    for wait in waits:
        if wait:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = json.load(resp)
            time.sleep(pause)
            return body
        except urllib.error.HTTPError as exc:
            if exc.code in (403, 429):
                raise Refused(f"HTTP {exc.code} for {url}") from exc
            last = f"HTTP {exc.code}"
        except (urllib.error.URLError, TimeoutError, ValueError, OSError, http.client.HTTPException) as exc:
            last = f"{type(exc).__name__}: {exc}"
    print(f"[giving up on] {url}: {last}", flush=True)
    time.sleep(pause)
    return None


def strip(obj):
    if isinstance(obj, dict):
        return {k: strip(v) for k, v in obj.items() if k not in DROP_KEYS}
    if isinstance(obj, list):
        return [strip(v) for v in obj]
    return obj


def compact_game(summary: dict, fetched_at: str) -> dict | None:
    """Reduce one ESPN summary payload to the stored record (None when it has no final competition)."""
    comps = ((summary.get("header") or {}).get("competitions")) or []
    if not comps:
        return None
    comp = comps[0]
    status = (comp.get("status") or {}).get("type") or {}
    if status.get("name") != "STATUS_FINAL":
        return None
    names = {}
    for t in (summary.get("boxscore") or {}).get("teams") or []:
        tm = t.get("team") or {}
        names[str(tm.get("id"))] = (tm.get("displayName"), tm.get("abbreviation"))
    teams = []
    for c in comp.get("competitors") or []:
        tid = str(c.get("id") or (c.get("team") or {}).get("id"))
        nm = names.get(tid, (None, None))
        teams.append({"id": tid, "name": nm[0] or (c.get("team") or {}).get("displayName"), "abbr": nm[1] or (c.get("team") or {}).get("abbreviation"),
                      "side": c.get("homeAway"), "score": c.get("score"), "winner": c.get("winner"),
                      "halves": [ls.get("displayValue") for ls in c.get("linescores") or []]})
    info = summary.get("gameInfo") or {}
    venue = info.get("venue") or {}
    plays = []
    for p in summary.get("plays") or []:
        plays.append([p.get("sequenceNumber"), (p.get("period") or {}).get("number"), (p.get("clock") or {}).get("displayValue"),
                      (p.get("type") or {}).get("text"), (p.get("team") or {}).get("id"), p.get("awayScore"), p.get("homeScore"),
                      int(bool(p.get("scoringPlay"))), p.get("scoreValue"),
                      [str((x.get("athlete") or {}).get("id")) for x in p.get("participants") or []],
                      p.get("wallclock"), p.get("text")])
    box = []
    for tp in (summary.get("boxscore") or {}).get("players") or []:
        tid = str((tp.get("team") or {}).get("id"))
        for stat in tp.get("statistics") or []:
            keys = stat.get("keys") or stat.get("names") or []
            rows = [{"id": str((a.get("athlete") or {}).get("id")), "name": (a.get("athlete") or {}).get("displayName"),
                     "starter": bool(a.get("starter")), "dnp": bool(a.get("didNotPlay")), "stats": a.get("stats")} for a in stat.get("athletes") or []]
            box.append({"team_id": tid, "keys": keys, "labels": stat.get("labels"), "players": rows})
    return {
        "event_id": str(summary.get("header", {}).get("id")), "date": comp.get("date"), "neutral": comp.get("neutralSite"),
        "conference_game": comp.get("conferenceCompetition"), "season": (summary.get("header") or {}).get("season"),
        "teams": teams, "venue": {"id": venue.get("id"), "name": venue.get("fullName"), "address": venue.get("address")},
        "attendance": info.get("attendance"),
        "officials": [{"name": o.get("fullName") or o.get("displayName"), "role": (o.get("position") or {}).get("displayName"), "order": o.get("order")}
                      for o in info.get("officials") or []],
        "plays": plays, "box": box, "pickcenter": strip(summary.get("pickcenter") or []), "fetched_at": fetched_at,
    }


def read_set(path: Path) -> set[str]:
    return set(path.read_text(encoding="utf-8").split()) if path.exists() else set()


def append_line(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as fh:
        fh.write(text + "\n")


def run(league: str, start: date, end: date, out_dir: Path, pause: float, max_games: int) -> int:
    root = out_dir / league
    root.mkdir(parents=True, exist_ok=True)
    done_events, done_dates = read_set(root / "_done_events.txt"), read_set(root / "_done_dates.txt")
    path = PATHS[league]
    fetched = failures = 0
    day = start
    while day <= end:
        ds = day.isoformat()
        if ds in done_dates:
            day += timedelta(days=1)
            continue
        sb = fetch(f"{BASE}/{path}/scoreboard?dates={day.strftime('%Y%m%d')}&groups=50&limit=400", pause)
        if sb is None:
            failures += 1
            if failures >= 10:
                print("10 failures in a row; stopping", flush=True)
                return 1
            day += timedelta(days=1)
            continue
        complete = True
        for ev in sb.get("events") or []:
            eid = str(ev.get("id"))
            state = ((ev.get("status") or {}).get("type") or {}).get("completed")
            if eid in done_events or not state:
                continue
            if max_games and fetched >= max_games:
                print(f"--max-games {max_games} reached at {ds}", flush=True)
                return 0
            summ = fetch(f"{BASE}/{path}/summary?event={eid}", pause)
            if summ is None:
                failures += 1
                complete = False
                if failures >= 10:
                    print("10 failures in a row; stopping", flush=True)
                    return 1
                continue
            failures = 0
            rec = compact_game(summ, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
            if rec is None:
                done_events.add(eid)
                append_line(root / "_done_events.txt", eid)
                continue
            with gzip.open(root / f"games_{ds}.jsonl.gz", "ab") as fh:
                fh.write((json.dumps(rec, separators=(",", ":")) + "\n").encode("utf-8"))
            done_events.add(eid)
            append_line(root / "_done_events.txt", eid)
            fetched += 1
        if complete:
            done_dates.add(ds)
            append_line(root / "_done_dates.txt", ds)
            print(f"[ok] {league} {ds} games so far this run={fetched}", flush=True)
        day += timedelta(days=1)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--league", choices=sorted(PATHS), required=True)
    ap.add_argument("--season", choices=sorted(SEASONS), help="named season window")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--pause", type=float, default=2.0)
    ap.add_argument("--max-games", type=int, default=0, help="stop after this many games (0 = no limit)")
    args = ap.parse_args()
    if args.season:
        s, e = SEASONS[args.season]
    else:
        s, e = args.start, args.end
    if not s or not e:
        ap.error("give --season or both --start and --end")
    out_dir = Path(args.out_dir) if args.out_dir else Path(os.environ.get("SYNDICATE_DATA_ROOT") or "data") / "college_hoops_history"
    try:
        return run(args.league, date.fromisoformat(s), date.fromisoformat(e), out_dir, args.pause, args.max_games)
    except Refused as exc:
        print(f"[refused] {exc}; stopping, not working around it", flush=True)
        return 2


if __name__ == "__main__":
    sys.exit(main())
