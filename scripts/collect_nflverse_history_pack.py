"""Collect a multi-season nflverse history pack for player-prop and game research.

OFF BY DEFAULT: nothing schedules or imports this. Run it by hand, or wire a daily
timer later in its own PR. It makes no AI calls and uses only public nflverse release
files (no account, no key). It sleeps between downloads, streams each file to disk,
and holds one season's text in memory at a time.

Output (under ``--out-dir``, default ``<SYNDICATE_DATA_ROOT>/nfl_source/tracking/nflverse_history``):

    <feed>/<feed>_<season>.csv.gz      one file per feed and season
    officials/officials.csv.gz          all seasons in one release file
    schedules/schedules_games.csv.gz    all seasons, with roof / temp / wind
    lines/initial_lines.csv.gz, lines/closing_lines.csv.gz   opening (2021+) and closing lines, nfldata
    manifest.json                       what was collected, when, rows, bytes

Every row gets two extra leading columns, so a backtest can be honest about timing:

    collected_at     UTC time this script wrote the row (NOT when the fact happened)
    knowable_when    one of the codes in KNOWABLE below

Read ``knowable_when`` before using a column as a feature for a game that has not
happened yet. ``after_game`` rows may only feed LATER games (rolling priors).

    python scripts/collect_nflverse_history_pack.py --seasons 2018-2025
    python scripts/collect_nflverse_history_pack.py --feeds snap_counts --seasons 2024
    python scripts/collect_nflverse_history_pack.py --feeds participation,pbp --seasons 2016-2025   # heavy, opt in

Licence: nflverse-data is CC-BY-4.0 (attribute nflverse). FTN charting data carries its own terms (nflverse documents
it as CC-BY-SA 4.0; check before redistributing). Participation is published after a season (2026 not out yet).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = "https://github.com/nflverse/nflverse-data/releases/download"
GAMES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
UA = "research-collector/1.0"

# feed -> (release tag, filename template, per-season?, knowable_when code)
FEEDS: dict[str, tuple[str, str, bool, str]] = {
    "snap_counts": ("snap_counts", "snap_counts_{season}.csv", True, "after_game"),
    "stats_player": ("stats_player", "stats_player_week_{season}.csv", True, "after_game"),
    "injuries": ("injuries", "injuries_{season}.csv", True, "pregame_report"),
    "depth_charts": ("depth_charts", "depth_charts_{season}.csv", True, "pregame_weekly"),
    "pfr_pass": ("pfr_advstats", "advstats_week_pass_{season}.csv", True, "after_game"),
    "pfr_rush": ("pfr_advstats", "advstats_week_rush_{season}.csv", True, "after_game"),
    "pfr_rec": ("pfr_advstats", "advstats_week_rec_{season}.csv", True, "after_game"),
    "officials": ("officials", "officials.csv", False, "assigned_days_before_stored_after"),
    "pfr_def": ("pfr_advstats", "advstats_week_def_{season}.csv", True, "after_game"),  # pressures, coverage by defender
    "ftn_charting": ("ftn_charting", "ftn_charting_{season}.csv", True, "after_game"),  # 2022+, play action/motion/RPO...
    "ngs_passing": ("nextgen_stats", "ngs_passing.csv.gz", False, "after_game"),  # all seasons, weekly + season rows
    "ngs_receiving": ("nextgen_stats", "ngs_receiving.csv.gz", False, "after_game"),
    "ngs_rushing": ("nextgen_stats", "ngs_rushing.csv.gz", False, "after_game"),
    # who was on the field and the defence's coverage/pressure read, per play, 2016+. Trimmed to the columns below
    # (names and jersey numbers dropped: ids and positions carry the same information at a fraction of the size).
    "participation": ("pbp_participation", "pbp_participation_{season}.csv", True, "after_game"),
}

PARTICIPATION_KEEP = ["nflverse_game_id", "play_id", "possession_team", "offense_formation", "offense_personnel",
                      "defenders_in_box", "defense_personnel", "number_of_pass_rushers", "offense_players",
                      "defense_players", "ngs_air_yards", "time_to_throw", "was_pressure", "route",
                      "defense_man_zone_type", "defense_coverage_type"]
KEEP_COLUMNS = {"participation": PARTICIPATION_KEEP}
#: Left out of the default run because they are large (about 13-20 MB per pbp season, 6-10 MB per participation
#: season after trimming). Ask for them with --feeds pbp,participation.
HEAVY = {"pbp", "participation"}
#: Play-by-play is stored byte for byte as nflverse publishes it (no stamp columns; the manifest carries the time).
PBP_URL = BASE + "/pbp/play_by_play_{season}.csv.gz"

# nfldata (not release) files, one file for all seasons: feed -> (url, knowable_when)
NFLDATA_BASE = "https://raw.githubusercontent.com/nflverse/nfldata/master/data"
NFLDATA_FILES = {
    # COVERAGE (measured 2026-12-25): initial_lines holds ONLY season 2021 (1,088 rows, one book "WSGT");
    # closing_lines holds games 2006-2018 only. Neither reaches the current season: for 2019+ closing numbers use
    # the schedule file's spread_line / total_line / moneylines.
    "initial_lines": ("initial_lines.csv", "pregame_opening_sample"),
    "closing_lines": ("closing_lines.csv", "pregame_close"),
}

KNOWABLE = {
    "pregame_opening_sample": "early-week opening lines (spread/total/moneyline) as sampled by nfldata, from 2021; the sample time within the week is not recorded",
    "pregame_close": "closing lines, final at kickoff; use as the market benchmark, never as an input for the same game",
    "after_game": "final box-score-type values; usable only for games AFTER this one",
    "pregame_report": "practice/game-status report published before kickoff; the file keeps the last one per player-week, so the Friday status may overwrite earlier days",
    "pregame_weekly": "weekly depth chart; nflverse stores the version as of the file build, not each day",
    "assigned_days_before_stored_after": "crew is announced a few days before kickoff, but this file is built after the fact",
    "actual_not_forecast": "schedule temp/wind are what happened, not the forecast; roof/surface/stadium are pregame facts",
}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_out() -> Path:
    root = os.environ.get("SYNDICATE_DATA_ROOT") or "data"
    return Path(root) / "nfl_source" / "tracking" / "nflverse_history"


def _download(url: str) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    return body


def _download_raw(url: str) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _write_stamped(body: bytes, target: Path, knowable: str, collected_at: str, keep: list[str] | None = None) -> int:
    """Re-write a CSV as gzip with collected_at and knowable_when prepended. Returns rows."""
    target.parent.mkdir(parents=True, exist_ok=True)
    reader = csv.reader(io.StringIO(body.decode("utf-8", errors="replace")))
    header = next(reader, None)
    if not header:
        return 0
    idx = [header.index(c) for c in keep if c in header] if keep else list(range(len(header)))
    header = [header[i] for i in idx]
    rows = 0
    tmp = target.with_suffix(target.suffix + ".part")
    with gzip.open(tmp, "wt", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["collected_at", "knowable_when", *header])
        for row in reader:
            writer.writerow([collected_at, knowable, *[row[i] for i in idx]])
            rows += 1
    tmp.replace(target)
    return rows


def _schedule_knowable(body: bytes, target: Path, collected_at: str) -> int:
    """Schedule file mixes pregame facts and actual weather; label per column group in manifest."""
    return _write_stamped(body, target, "mixed_see_manifest", collected_at)


def _parse_seasons(text: str) -> list[int]:
    if "-" in text and "," not in text:
        a, b = text.split("-", 1)
        return list(range(int(a), int(b) + 1))
    return [int(v) for v in text.split(",") if v.strip()]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seasons", default="2018-2025")
    ap.add_argument("--feeds", default=",".join([*(f for f in FEEDS if f not in HEAVY), "schedule", *NFLDATA_FILES]))
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between downloads")
    ap.add_argument("--force", action="store_true", help="re-download files that already exist")
    args = ap.parse_args()

    out = Path(args.out_dir) if args.out_dir else _default_out()
    seasons = _parse_seasons(args.seasons)
    feeds = [f.strip() for f in args.feeds.split(",") if f.strip()]
    collected_at = _now()
    manifest_path = out / "manifest.json"
    manifest: dict = {"files": {}, "knowable_when": KNOWABLE}
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text())
            manifest["knowable_when"] = KNOWABLE
        except ValueError:
            pass
    failures = 0
    t0 = time.time()

    def record(key: str, target: Path, rows: int, knowable: str) -> None:
        manifest["files"][key] = {
            "path": str(target.relative_to(out)), "rows": rows,
            "bytes": target.stat().st_size, "collected_at": collected_at, "knowable_when": knowable,
        }

    for feed in feeds:
        if feed == "schedule":
            target = out / "schedules" / "schedules_games.csv.gz"
            if target.is_file() and not args.force:
                print(f"[kept] schedule {target}", flush=True)
                continue
            body = _download(GAMES_URL)
            if body is None:
                print("[failed] schedule", flush=True); failures += 1; continue
            rows = _schedule_knowable(body, target, collected_at)
            record("schedule", target, rows, "mixed_see_manifest")
            print(f"[fetched] schedule rows={rows}", flush=True)
            time.sleep(args.pause)
            continue
        if feed in NFLDATA_FILES:
            name, knowable = NFLDATA_FILES[feed]
            target = out / "lines" / (name + ".gz")
            if target.is_file() and not args.force:
                print(f"[kept] {feed}", flush=True)
                continue
            body = _download(f"{NFLDATA_BASE}/{name}")
            if body is None:
                print(f"[failed] {feed}", flush=True); failures += 1; continue
            rows = _write_stamped(body, target, knowable, collected_at)
            record(feed, target, rows, knowable)
            print(f"[fetched] {feed} rows={rows}", flush=True)
            time.sleep(args.pause)
            continue
        if feed == "pbp":
            for season in seasons:
                target = out / "pbp" / f"play_by_play_{season}.csv.gz"
                if target.is_file() and not args.force:
                    print(f"[kept] pbp/{season}", flush=True); continue
                try:
                    raw = _download_raw(PBP_URL.format(season=season))
                except Exception as exc:
                    print(f"[failed] pbp/{season}: {exc}", flush=True); failures += 1; continue
                if raw is None:
                    print(f"[missing] pbp/{season} (404)", flush=True); continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(raw)
                manifest["files"][f"pbp/{season}"] = {"path": str(target.relative_to(out)), "rows": None,
                    "bytes": target.stat().st_size, "collected_at": collected_at, "knowable_when": "after_game"}
                print(f"[fetched] pbp/{season} bytes={target.stat().st_size}", flush=True)
                del raw
                time.sleep(args.pause)
            continue
        if feed not in FEEDS:
            print(f"unknown feed {feed}; known: {sorted(FEEDS)}", flush=True); failures += 1; continue
        tag, template, per_season, knowable = FEEDS[feed]
        for season in (seasons if per_season else [0]):
            name = template.format(season=season)
            target = out / feed / (name[:-4] + ".csv.gz" if name.endswith(".csv") else name)
            key = f"{feed}/{season}" if per_season else feed
            if target.is_file() and not args.force:
                print(f"[kept] {key}", flush=True); continue
            try:
                body = _download(f"{BASE}/{tag}/{name}")
            except Exception as exc:  # network error: report, keep going
                print(f"[failed] {key}: {exc}", flush=True); failures += 1; continue
            if body is None:
                print(f"[missing] {key} (404)", flush=True); continue
            rows = _write_stamped(body, target, knowable, collected_at, KEEP_COLUMNS.get(feed))
            record(key, target, rows, knowable)
            print(f"[fetched] {key} rows={rows} bytes={target.stat().st_size}", flush=True)
            del body
            time.sleep(args.pause)

    out.mkdir(parents=True, exist_ok=True)
    manifest["schedule_columns_note"] = {
        "pregame": ["roof", "surface", "stadium", "away_rest", "home_rest", "spread_line", "total_line",
                    "away_moneyline", "home_moneyline", "away_qb_id", "home_qb_id", "referee"],
        "actual_not_forecast": ["temp", "wind"],
        "after_game": ["away_score", "home_score", "result", "total", "overtime"],
    }
    manifest["last_run"] = {"at": collected_at, "seconds": round(time.time() - t0, 1), "failures": failures}
    manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True))
    print(f"done in {time.time() - t0:.0f}s, failures={failures}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
