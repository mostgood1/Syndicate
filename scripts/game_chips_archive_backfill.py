"""Copy the game-chips artifacts still in the keyvalue store to their disk archive (todo #871, 2026-12-03).

`game_chips_<date>.json` lives in the keyvalue store with a 10-day TTL; since `intelligence_state.write_game_chips`
also writes `reports/intelligence/game_chips_archive/`, every date published after the load is kept. This rescues
the dates published BEFORE it, while their keyvalue copy still exists. Run once on the fleet after the load, with
a role's env (the keyvalue backend and its URL), e.g.:

    env $(tr '\\0' '\\n' < /proc/<web gunicorn pid>/environ | grep -E '^(SYNDICATE_|REDIS)' | xargs) \\
        nice -n 19 python scripts/game_chips_archive_backfill.py --days 11

Never overwrites an archive file that exists (the publisher's own copy is as new or newer). Dry run by default.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--days", type=int, default=11, help="dates back from today to try (default 11)")
    parser.add_argument("--apply", action="store_true", help="write (default: report only)")
    args = parser.parse_args(argv)

    from pipeline.intelligence_state import _game_chips_archive_path, _game_chips_path
    from syndicate.features.shared.refresh_state_store import read_json_file, write_json_file
    from syndicate.features.shared.timezone import central_today_iso

    today = date.fromisoformat(central_today_iso())
    copied = present = missing = 0
    for back in range(1, max(1, args.days) + 1):
        day = (today - timedelta(days=back)).isoformat()
        archive = _game_chips_archive_path(day)
        if read_json_file(archive) is not None:
            present += 1
            print(f"{day} archive_present", flush=True)
            continue
        payload = read_json_file(_game_chips_path(day))
        if not isinstance(payload, dict):
            missing += 1
            print(f"{day} keyvalue_absent", flush=True)
            continue
        if args.apply:
            write_json_file(archive, payload)
        copied += 1
        print(f"{day} {'copied' if args.apply else 'would_copy'} chips={payload.get('chip_count')} "
              f"written_at={payload.get('written_at')}", flush=True)
    print(f"GAME_CHIPS_ARCHIVE_BACKFILL copied={copied} present={present} keyvalue_absent={missing} "
          f"apply={args.apply}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
