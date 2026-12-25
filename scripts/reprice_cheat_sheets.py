#!/usr/bin/env python
"""Light re-price of today's / tomorrow's cheat-sheet prop rows from the fresh book grid (DEFAULT-OFF: nothing schedules it).

Writes one new key, `fresh`, per prop row (see `syndicate/features/shared/sheet_reprice.py`); no other key of a sheet
changes. It is a separate entry point, not a flag of `build_cheat_sheets.py`, so the builder's file is untouched (it is
held by the `cheat-sheets` lane). It takes the builder's own build lock, so it never overlaps a build or a picks refresh.

    python scripts/reprice_cheat_sheets.py --data-root <root> --sports nfl,nba [--date YYYY-MM-DD] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_cheat_sheets as bcs  # noqa: E402
from syndicate.features.shared import cheat_sheets as cs  # noqa: E402
from syndicate.features.shared import sheet_reprice  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT") or "")
    ap.add_argument("--sports", default="nfl,nba,nhl,ncaaf,ncaab")
    ap.add_argument("--date", default=None, help="one day (default: today and tomorrow, US Central)")
    ap.add_argument("--dry-run", action="store_true", help="count only; write nothing")
    ap.add_argument("--now", default=None, help="ISO time to treat as now (a replay on a past slate)")
    args = ap.parse_args(argv)
    if not args.data_root:
        print("REFUSING: no --data-root", flush=True)
        return 2
    data_root = Path(os.path.expanduser(args.data_root))
    refusal = bcs.align_data_root(data_root)
    if refusal:
        print(f"REFUSING: {refusal}", flush=True)
        return 2
    bcs.inherit_sheet_switches(data_root)
    started = time.monotonic()
    lock = bcs.acquire_build_lock(data_root, holder="reprice")
    if lock is None:
        print("CHEAT_SHEET_REPRICE skipped: a sheet build holds the lock", flush=True)
        return 0
    try:
        today = bcs.central_today()
        dates = [args.date] if args.date else [today, (datetime.fromisoformat(today) + timedelta(days=1)).date().isoformat()]
        books = sorted(cs.price_books())
        now = datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else datetime.now(timezone.utc)
        for sport in [x.strip() for x in args.sports.split(",") if x.strip()]:
            for day in dates:
                path = data_root / "cheatsheets" / sport / f"{day}.json"
                try:
                    sheet = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                grid = sheet_reprice.load_grid(data_root, sport, day)
                if grid is None:
                    print(f"CHEAT_SHEET_REPRICE {sport} {day} no book grid -- left as is", flush=True)
                    continue
                counts = sheet_reprice.reprice_sheet(sheet, grid, books, now=now)
                if counts and not args.dry_run:
                    bcs.write_atomic(path, sheet)
                print(f"CHEAT_SHEET_REPRICE {sport} {day} {json.dumps(counts, sort_keys=True)} "
                      f"grid_at={grid.get('generated_at')}{' dry-run' if args.dry_run else ''}", flush=True)
        print(f"CHEAT_SHEET_REPRICE done secs={time.monotonic() - started:.1f}", flush=True)
        return 0
    finally:
        bcs.release_build_lock(lock)


if __name__ == "__main__":
    raise SystemExit(main())
