"""Per-sport feed age alarm: is each data feed's newest file younger than its max age?

    python scripts/feed_freshness.py [--json] [--email] [--sport nba,nhl]

Gap list #14. Before this, only "did the job run" was alarmed; a feed could go stale while
every job reported ok (the 2026-08-15 MLB quote capture stopped for 5.8 h that way).
One table (FEEDS) drives it: a new feed is one line. Read-only: it lists file mtimes under the
fleet data root through one `python3` call in WSL and never opens a file. Exit 0 = all fresh,
1 = any STALE, 2 = a feed's files could not be read (unknown is not healthy).

A feed row = (sport, name, glob relative to the data root, max age hours, active months).
`months` is the calendar months the feed is expected to move; outside them a stale feed is
reported as OFFSEASON and does not alarm. "No file matched" is reported MISSING and alarms
only in season. The age is the newest file's mtime, so a family that rewrites old files
on every run reads fresh: this proves the writer ran, not that the content is correct.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

ALL = tuple(range(1, 13))
NFL_M = (9, 10, 11, 12, 1, 2)
NBA_M = (10, 11, 12, 1, 2, 3, 4, 5, 6)
MLB_M = (3, 4, 5, 6, 7, 8, 9, 10)
WNBA_M = (5, 6, 7, 8, 9, 10)
NCAAB_M = (11, 12, 1, 2, 3, 4)

# (sport, feed, glob under ~/syndicate-prod/data, max_age_hours, active months)
FEEDS: list[tuple[str, str, str, float, tuple[int, ...]]] = [
    ("nba", "odds quotes", "nba_source/tracking/book_quotes/*.jsonl", 2, NBA_M),
    ("nba", "book grid", "nba_source/data/book_grid/book_grid_*.json", 3, NBA_M),
    ("nba", "odds history", "nba_source/artifacts/nba/odds_history/*.json", 3, NBA_M),
    ("nhl", "odds quotes", "nhl_source/tracking/book_quotes/*.jsonl", 2, (10, 11, 12, 1, 2, 3, 4, 5, 6)),
    ("nhl", "book grid", "nhl_source/data/book_grid/book_grid_*.json", 3, (10, 11, 12, 1, 2, 3, 4, 5, 6)),
    ("nhl", "props recommendations", "nhl_source/data/processed/props_recommendations_*.csv", 6, (10, 11, 12, 1, 2, 3, 4, 5, 6)),
    ("nfl", "odds quotes", "nfl_source/tracking/book_quotes/*.jsonl", 3, NFL_M),
    ("nfl", "betting lines", "nfl_source/real_betting_lines_*.json", 3, NFL_M),
    ("nfl", "book grid", "nfl_source/data/book_grid/book_grid_*.json", 4, NFL_M),
    ("nfl", "qb status", "nfl_source/qb_status_*.json", 30, NFL_M),
    ("ncaaf", "odds quotes", "ncaaf_source/tracking/book_quotes/*.jsonl", 4, (8, 9, 10, 11, 12, 1)),
    ("ncaaf", "book grid", "ncaaf_source/data/book_grid/book_grid_*.json", 4, (8, 9, 10, 11, 12, 1)),
    ("ncaab", "odds quotes", "ncaab_source/tracking/book_quotes/*.jsonl", 2, NCAAB_M),
    ("ncaab", "book grid", "ncaab_source/data/book_grid/book_grid_*.json", 3, NCAAB_M),
    ("ncaab", "scoreboard", "ncaab_source/data/scoreboard/scoreboard_*.json", 3, NCAAB_M),
    ("wncaab", "odds quotes", "wncaab_source/tracking/book_quotes/*.jsonl", 3, NCAAB_M),
    ("wncaab", "scoreboard", "wncaab_source/data/scoreboard/scoreboard_*.json", 4, NCAAB_M),
    ("mlb", "live lens", "mlb_source/source_artifacts/data/live_lens/live_lens_*.jsonl", 3, MLB_M),
    ("mlb", "player game logs", "mlb_source/source_artifacts/data/derived/mlb_player_game_log_*.csv", 36, MLB_M),
    ("wnba", "schedule", "wnba_source/data/processed/schedule_*.csv", 36, WNBA_M),
    ("wnba", "injuries", "wnba_source/data/raw/injuries.csv", 36, WNBA_M),
    ("soccer", "odds opening", "soccer_source/tracking/odds_soccer_game_odds_opening_*.csv", 6, ALL),
    ("soccer", "book grid", "soccer_source/data/book_grid/book_grid_*.json", 4, ALL),
    ("soccer", "understat status", "soccer_source/_understat_status.json", 36, ALL),
    # 2026-12-31 (reason-data work): feeds that stopped for weeks without anyone noticing, plus the ones the written
    # reasons will read. nflverse player stats stood at week 3 from 10-02; the fleet's own weather loop last ran 09-30.
    ("nfl", "nflverse player stats", "nfl_source/tracking/nflverse/player_stats/player_stats_*.csv", 36, NFL_M),
    ("nfl", "weather loop", "reports/live_refresh_loop/last_weather_fetch.json", 36, (9, 10, 11, 12, 1)),
    ("nhl", "boxscore cache", "nhl_source/data/ingestion_cache/boxscore_*.json", 36, (10, 11, 12, 1, 2, 3, 4, 5, 6)),
    ("nhl", "player game stats", "nhl_source/source_artifacts/data/raw/player_game_stats.csv", 12, (10, 11, 12, 1, 2, 3, 4, 5, 6)),
    ("nba", "recon props", "nba_source/data/processed/recon_props_*.csv", 36, NBA_M),
]

# Runs inside WSL. argv[1] = JSON list of globs; prints {glob: [files, newest_epoch]}.
_REMOTE = r"""
import glob, json, os, sys
root = os.path.expanduser("~/syndicate-prod/data")
out = {}
for g in json.loads(sys.argv[1]):
    best, n = 0.0, 0
    for p in glob.iglob(os.path.join(root, g)):
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        n += 1
        best = max(best, m)
    out[g] = [n, best]
print(json.dumps(out))
"""


def read_fleet(globs: list[str], retries: int = 4) -> dict[str, list[float]]:
    """One WSL call; retried because `wsl` intermittently returns WSAETIMEDOUT under memory pressure."""
    import time

    last = ""
    # On the laptop (Linux) the data root is local: run the same reader directly, no wsl hop (2026-12-21 laptop move).
    argv = ([sys.executable, "-c", _REMOTE, json.dumps(globs)] if os.name != "nt"
            else ["wsl", "--", "python3", "-c", _REMOTE, json.dumps(globs)])
    for _ in range(retries):
        r = subprocess.run(argv, capture_output=True, timeout=120)
        if r.returncode == 0:
            return json.loads(r.stdout.decode("utf-8", "replace"))
        last = (r.stdout + r.stderr).decode("utf-16-le", "ignore") + r.stderr.decode("utf-8", "ignore")
        time.sleep(10)
    raise RuntimeError(f"wsl read failed after {retries} tries: {last[:200]!r}")


FARM_FRESHNESS = Path(os.environ.get(
    "SYNDICATE_REASONS_FRESHNESS", "/home/syndicate-dev/data_collectors/collected/FRESHNESS.json"))
FARM_CHECK_MAX_H = 9.0  # the check runs every 3 h; older than this means the check itself stopped


def farm_rows(now: dt.datetime, path: Path = FARM_FRESHNESS) -> list[dict[str, Any]]:
    """The reason-data collectors' own freshness file as alarm rows (one alert path, 2026-12-31).

    Absent file = not installed yet = no rows. Present but not rewritten for 9 h = a dead-man row, because a
    check that stopped says nothing about the feeds it watches.
    """
    try:
        doc = json.loads(path.read_text())
        checked = dt.datetime.fromisoformat(str(doc["checked_at"]).replace("Z", "+00:00"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError):
        return [{"sport": "reasons", "feed": "collector check unreadable", "files": 0, "age_h": None, "max_h": FARM_CHECK_MAX_H, "status": "STALE"}]
    age = round((now - checked).total_seconds() / 3600, 2)
    if age > FARM_CHECK_MAX_H:
        return [{"sport": "reasons", "feed": "collector check stopped", "files": 0, "age_h": age, "max_h": FARM_CHECK_MAX_H, "status": "STALE"}]
    return [{"sport": "reasons", "feed": f"collector: {f['feed']}", "files": int(f.get("files") or 0), "age_h": f.get("age_h"),
             "max_h": f.get("max_age_h"), "status": f["status"]} for f in doc.get("feeds", [])]


def judge(found: dict[str, list[float]], now: dt.datetime, feeds=FEEDS) -> list[dict[str, Any]]:
    rows = []
    ts = now.timestamp()
    for sport, name, glob, max_h, months in feeds:
        n, newest = found.get(glob, [0, 0.0])
        in_season = now.month in months
        age = None if not n else round((ts - newest) / 3600, 2)
        if age is None:
            status = "MISSING" if in_season else "OFFSEASON"
        elif age <= max_h:
            status = "FRESH"
        else:
            status = "STALE" if in_season else "OFFSEASON"
        rows.append({"sport": sport, "feed": name, "files": int(n), "age_h": age, "max_h": max_h, "status": status})
    return rows


STATE = (Path(r"C:\SyndicateProd\ops_status\feed_freshness_state.json") if os.name == "nt"
         else Path.home() / "syndicate-prod" / "run" / "feed_freshness_state.json")
REMAIL_HOURS = 6


def _should_email(bad: list[dict[str, Any]], now: dt.datetime, state: Path = STATE) -> bool:
    """Hourly task: email when the breached set changes, else at most every REMAIL_HOURS."""
    key = sorted(f"{r['sport']}/{r['feed']}" for r in bad)
    try:
        prev = json.loads(state.read_text())
    except Exception:
        prev = {}
    last = prev.get("at")
    fresh_enough = bool(last) and (now - dt.datetime.fromisoformat(last)).total_seconds() < REMAIL_HOURS * 3600
    if prev.get("key") == key and fresh_enough:
        return False
    try:
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"key": key, "at": now.isoformat()}))
    except OSError:
        pass
    return True


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--json", action="store_true")
    p.add_argument("--email", action="store_true", help="email Amyn through alert_mailer on any STALE/MISSING")
    p.add_argument("--sport", default="", help="comma list to limit")
    a = p.parse_args(argv)
    keep = {s.strip() for s in a.sport.split(",") if s.strip()}
    feeds = [f for f in FEEDS if not keep or f[0] in keep]
    now = dt.datetime.now(dt.timezone.utc)
    try:
        rows = judge(read_fleet([f[2] for f in feeds]), now, feeds)
        if not keep or "reasons" in keep:
            rows += farm_rows(now)
    except Exception as exc:
        print(f"UNKNOWN: {type(exc).__name__}: {exc}")
        return 2
    bad = [r for r in rows if r["status"] in ("STALE", "MISSING")]
    if a.json:
        print(json.dumps({"at": now.isoformat(), "ok": not bad, "rows": rows}, indent=2))
    else:
        for r in rows:
            age = "-" if r["age_h"] is None else f"{r['age_h']:.1f}h"
            print(f"{r['status']:9} {r['sport']:7} {r['feed']:22} age {age:>8}  max {r['max_h']}h  files {r['files']}")
    if bad and a.email and _should_email(bad, now):
        import alert_mailer
        import local_production as lp

        body = "Feed freshness breach:\n" + "\n".join(
            f"- {r['sport']} {r['feed']}: {r['status']} age {r['age_h']}h (max {r['max_h']}h)" for r in bad)
        alert_mailer.deliver(lp.Settings(home=lp.default_home()),
                             [{"kind": "alert", "subject": f"feed freshness: {len(bad)} stale", "body": body}], now)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
