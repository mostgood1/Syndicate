"""Backfill the NFL stat-box archive (receptions, targets, attempts...) for finals already in the card archive.

`player_box_final` kept only the card's display fields, so past receptions cannot be graded from it. ESPN still serves
every old game's summary, so this re-reads each archived final event once (free, public, one GET per event, with a
pause between) and writes `nfl_source/api/player_stat_box_final/<event>.json` via `live_player_box.persist_stat_archive`.
It never overwrites an existing file and never touches the card archive. Run it on a worker host, not in a web request.

    py -3 scripts/backfill_nfl_stat_box_archives.py --dry-run
    py -3 scripts/backfill_nfl_stat_box_archives.py --pause 1.5 --limit 400
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from syndicate.features.nfl import live_player_box as lpb  # noqa: E402

_EVENT_FILE = re.compile(r"player_box_e(\d+)\.json$")


def archived_event_ids(directory: Path) -> list[str]:
    ids = []
    for path in sorted(directory.glob("player_box_e*.json")):
        match = _EVENT_FILE.search(path.name)
        if match:
            ids.append(match.group(1))
    return ids


def backfill(event_ids: list[str], *, pause: float, limit: int, dry_run: bool) -> dict[str, int]:
    out = {"considered": len(event_ids), "already": 0, "written": 0, "unread": 0, "would_fetch": 0}
    fetched = 0
    for event_id in event_ids:
        if lpb.stat_archive_path(event_id).exists():
            out["already"] += 1
            continue
        if fetched >= limit:
            break
        if dry_run:
            out["would_fetch"] += 1
            fetched += 1
            continue
        time.sleep(pause)
        fetched += 1
        rows = lpb.player_stat_rows_from_summary(lpb._fetch_summary(event_id))
        if not rows:
            out["unread"] += 1
            continue
        if lpb.persist_stat_archive(event_id, rows, force=True):
            out["written"] += 1
        else:
            out["unread"] += 1
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pause", type=float, default=1.5, help="seconds between ESPN reads (gentle)")
    parser.add_argument("--limit", type=int, default=400, help="max ESPN reads this run")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    directory = lpb.final_archive_path("0").parent
    ids = archived_event_ids(directory)
    print(f"[backfill_nfl_stat_box_archives] card archive {directory} -> {len(ids)} finals", flush=True)
    print(json.dumps(backfill(ids, pause=args.pause, limit=args.limit, dry_run=args.dry_run), sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
