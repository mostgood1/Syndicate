#!/usr/bin/env python3
"""Freshness check for the reason-data collectors (NFL nflverse pack, NHL PP/SH minutes, weather, injuries).

Read-only: looks at file ages and a content date in each feed's output folder and reports FRESH / STALE / MISSING /
OFFSEASON. It exists because several feeds stopped for weeks and nobody noticed (nflverse player stats since 10-02, the
fleet weather loop since 09-30, Understat since 11-18).

    python3 reasons_feeds_check.py [--farm DIR] [--nfl-pack DIR] [--nhl DIR] [--notify-cmd CMD] [--now ISO]

Writes ``<farm>/FRESHNESS.json`` and one ``ALERT_<feed>`` file per breached feed (removed when it clears). With
``--notify-cmd`` the command is run with the alert text on stdin when the breached set CHANGES (and every 24 h while it
stays breached), so a standing problem does not spam. Exit 0 = all fresh, 1 = any STALE/MISSING.

"Age" is the newest file's mtime. A content check is added where one exists (NFL: the snap-count week against the last
week the schedule says was played; NHL: the newest game date), because a job that rewrites an old file every run reads
fresh by mtime alone.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import glob
import gzip
import json
import os
import subprocess
import sys
from pathlib import Path

HOME = Path.home()
NFL_MONTHS = (9, 10, 11, 12, 1, 2)
NHL_MONTHS = (10, 11, 12, 1, 2, 3, 4, 5, 6)
WEATHER_MONTHS = (9, 10, 11, 12, 1)


def _newest(pattern: str) -> tuple[float | None, int]:
    best, n = None, 0
    for p in glob.iglob(pattern):
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        n += 1
        best = m if best is None or m > best else best
    return best, n


def _read_gz_csv(path: str):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt", newline="", encoding="utf-8") as fh:
        yield from csv.DictReader(fh)


def nfl_week_lag(pack: Path, now: dt.datetime, season: int | None = None) -> dict:
    """Snap-count max week vs the last REG week whose games finished more than 60 h ago."""
    season = season or (now.year if now.month >= 8 else now.year - 1)
    sched = pack / "schedules" / "schedules_games.csv.gz"
    snaps = pack / "snap_counts" / f"snap_counts_{season}.csv.gz"
    if not sched.is_file() or not snaps.is_file():
        return {"ok": None, "why": "schedule or snap counts missing"}
    due = 0
    for r in _read_gz_csv(str(sched)):
        if str(r.get("season")) != str(season) or r.get("game_type") != "REG" or not r.get("gameday"):
            continue
        try:
            day = dt.datetime.fromisoformat(r["gameday"]).replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        if (now - day).total_seconds() > (24 + 60) * 3600:
            due = max(due, int(float(r["week"])))
    have = 0
    for r in _read_gz_csv(str(snaps)):
        if r.get("game_type", "REG") == "REG":
            try:
                have = max(have, int(float(r["week"])))
            except (TypeError, ValueError):
                pass
    return {"ok": have >= due, "snap_week": have, "week_due": due}


def nhl_newest_game(nhl: Path, season: int) -> str | None:
    p = nhl / f"nhl_pp_toi_{season}.csv.gz"
    if not p.is_file():
        return None
    best = ""
    for r in _read_gz_csv(str(p)):
        best = max(best, (r.get("game_date") or "")[:10])
    return best or None


def evaluate(farm: Path, pack: Path, nhl: Path, now: dt.datetime) -> list[dict]:
    out = []
    ts = now.timestamp()

    def feed(name, pattern, max_h, months, extra=None):
        mtime, n = _newest(pattern)
        row = {"feed": name, "pattern": pattern, "files": n, "max_age_h": max_h}
        in_season = now.month in months
        if mtime is None:
            row["status"] = "MISSING" if in_season else "OFFSEASON"
        else:
            age = (ts - mtime) / 3600
            row["age_h"] = round(age, 1)
            row["status"] = "FRESH" if age <= max_h else ("STALE" if in_season else "OFFSEASON")
        if extra and row["status"] == "FRESH":
            bad = extra()
            if bad:
                row["status"], row["why"] = "STALE", bad
        out.append(row)

    season = now.year if now.month >= 8 else now.year - 1

    def nfl_extra():
        r = nfl_week_lag(pack, now)
        out_extra["nfl"] = r
        if r.get("ok") is False:
            return f"snap counts reach week {r['snap_week']} but the schedule says week {r['week_due']} was played"
        return None

    def nhl_extra():
        d = nhl_newest_game(nhl, season)
        out_extra["nhl_newest_game"] = d
        if not d:
            return "no rows"
        gap = (now.date() - dt.date.fromisoformat(d)).days
        if gap > 6 and not (now.month == 2 and now.day <= 10):
            return f"newest game date {d} is {gap} days old"
        return None

    out_extra: dict = {}
    for kind in ("snap_counts", "stats_player", "injuries", "depth_charts"):
        feed(f"nfl {kind}", str(pack / kind / f"{kind}_{'week_' if kind == 'stats_player' else ''}{season}.csv.gz")
             if kind != "stats_player" else str(pack / kind / f"stats_player_week_{season}.csv.gz"),
             36, NFL_MONTHS, nfl_extra if kind == "snap_counts" else None)
    for kind in ("pfr_pass", "pfr_rush", "pfr_rec", "pfr_def"):
        feed(f"nfl {kind}", str(pack / kind / f"advstats_week_{kind.split('_')[1]}_{season}.csv.gz"), 72, NFL_MONTHS)
    # participation is not checked: nflverse had published none for the current season on 2026-12-31 (404)
    feed("nhl pp/sh minutes", str(nhl / f"nhl_pp_toi_{season}.csv.gz"), 30, NHL_MONTHS, nhl_extra)
    feed("daily reasons tables", str(farm / "tables" / "tonight" / "tonight_games.csv"), 20, tuple(range(1, 13)))
    feed("nfl weather forecast", str(farm / "weather" / "nfl_weather_forecast_*.csv"), 30, WEATHER_MONTHS)
    feed("college weather forecast", str(farm / "weather" / "cfb_weather_forecast_*.csv"), 30, (12, 1))
    feed("injury snapshots", str(farm / "injuries" / "*" / "espn_injuries_*.csv"), 30, (9, 10, 11, 12, 1, 2, 3, 4, 5, 6))
    for r in out:
        r.update({k: v for k, v in out_extra.items() if r["feed"].startswith(k[:3]) and k in ("nfl", "nhl_newest_game")})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--farm", type=Path, default=HOME / "data_collectors" / "collected")
    ap.add_argument("--nfl-pack", type=Path, default=HOME / "nfl_history_pack")
    ap.add_argument("--nhl", type=Path, default=HOME / "nhl_history")
    ap.add_argument("--notify-cmd", default=None)
    ap.add_argument("--now", default=None)
    a = ap.parse_args()
    now = dt.datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else dt.datetime.now(dt.timezone.utc)
    rows = evaluate(a.farm, a.nfl_pack, a.nhl, now)
    bad = [r for r in rows if r["status"] in ("STALE", "MISSING")]
    a.farm.mkdir(parents=True, exist_ok=True)
    (a.farm / "FRESHNESS.json").write_text(json.dumps({"checked_at": now.isoformat(), "feeds": rows}, indent=1))
    for old in a.farm.glob("ALERT_*"):
        if old.name not in {f"ALERT_{r['feed'].replace(' ', '_').replace('/', '_')}" for r in bad}:
            old.unlink()
    for r in bad:
        (a.farm / f"ALERT_{r['feed'].replace(' ', '_').replace('/', '_')}").write_text(json.dumps(r, indent=1))
    for r in rows:
        print(f"{r['status']:9} {r['feed']:26} age_h={r.get('age_h')} {r.get('why', '')}")
    state_p = a.farm / ".freshness_state.json"
    state = json.loads(state_p.read_text()) if state_p.is_file() else {}
    key = ",".join(sorted(r["feed"] for r in bad))
    last = state.get("notified_at") or 0
    if bad and a.notify_cmd and (key != state.get("key") or ts_older(now, last, 24)):
        text = "reason-data feeds not fresh: " + "; ".join(f"{r['feed']} ({r['status']}{', ' + r['why'] if r.get('why') else ''})" for r in bad)
        subprocess.run(a.notify_cmd, shell=True, input=text, text=True, timeout=60)
        state = {"key": key, "notified_at": now.timestamp()}
    elif not bad:
        state = {}
    state_p.write_text(json.dumps(state))
    return 1 if bad else 0


def ts_older(now: dt.datetime, last: float, hours: float) -> bool:
    return (now.timestamp() - last) / 3600 >= hours


if __name__ == "__main__":
    sys.exit(main())
