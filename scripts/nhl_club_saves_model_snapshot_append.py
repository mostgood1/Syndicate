#!/usr/bin/env python3
"""NHL club saves model snapshot, append-only per rung (record-only; wraps `nhl_club_saves_model_snapshot.snapshot`).

Lane portfolio-monitor, 2026-12-23. Why a wrapper: `nhl_club_saves_model_snapshot.py` freezes the WHOLE day's file at its first
non-empty run, but Polymarket lists the saves rungs game by game (12-20: first sightings 12:43Z, 17:30Z, 17:51Z, 21:06Z, 21:27Z;
12-21: 11:12Z, 16:05Z, 17:02Z, 17:56Z, 19:34Z), so a one-shot at any single time prices only the rungs listed so far and the
rest of the night counts as unpriced. This wrapper re-runs the SAME `snapshot()` every `--interval` seconds and appends each slug it has
not recorded yet. An existing row is NEVER changed (the file is rewritten atomically as old rows verbatim + new rows), so every row is
what was known before THAT game's puck drop: `snapshot()` itself skips a game that has started.

    python scripts/nhl_club_saves_model_snapshot_append.py --data-root <data-root> --date 2026-12-27 --loop
Stops itself after the last puck drop of the date (read from the same start-time source as the snapshot). A date with no games exits
at once. Output: `<data-root>/reports/nhl_club_saves_model/<date>.csv`, same columns as the one-shot script (it can also be run once
without --loop). Nothing here is read by the board or by execution.
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import nhl_club_saves_model_snapshot as S  # noqa: E402

FIELDS = S.FIELDS


def read_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def append_new(path: Path, new_rows: list[dict[str, Any]]) -> int:
    """Old rows verbatim, then rows whose slug is not yet recorded. Atomic. Returns the number appended."""
    old = read_rows(path)
    seen = {r["slug"] for r in old}
    add = [r for r in new_rows if r["slug"] not in seen]
    if not add:
        return 0
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(old)
        w.writerows(add)
    os.replace(tmp, path)
    return len(add)


def last_drop(root: Path, date: str) -> datetime | None:
    """Latest puck drop of the date, from the snapshot's own start-time source; None when the date has no games."""
    cache = root / "nhl_source" / "data" / "ingestion_cache"
    drops = [datetime.fromisoformat(v.replace("Z", "+00:00")) for (d, _c), v in S.starts_for(cache, date).items() if d == date and v]
    return max(drops) if drops else None


def run_once(root: Path, date: str, out: Path, now: datetime, snap: Callable[..., Any] = S.snapshot) -> dict[str, Any]:
    rows, counts = snap(root, date, now)
    added = append_new(out, rows)
    return {"date": date, "at": now.isoformat(timespec="seconds"), "priced_now": len(rows), "appended": added, **counts}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--date", required=True)
    ap.add_argument("--out")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--interval", type=float, default=600.0)
    ap.add_argument("--as-of", help="test only: treat this UTC time (ISO) as now (single pass)")
    a = ap.parse_args(argv)
    root = Path(os.path.expanduser(a.data_root))
    out = Path(a.out) if a.out else root / "reports" / "nhl_club_saves_model" / f"{a.date}.csv"
    if a.as_of or not a.loop:
        now = datetime.fromisoformat(a.as_of.replace("Z", "+00:00")) if a.as_of else datetime.now(timezone.utc)
        print("[model_snapshot_append] " + str(run_once(root, a.date, out, now)), flush=True)
        return 0
    end = last_drop(root, a.date)
    while end is not None and datetime.now(timezone.utc) < end:
        print("[model_snapshot_append] " + str(run_once(root, a.date, out, datetime.now(timezone.utc))), flush=True)
        time.sleep(a.interval)
    print(f"[model_snapshot_append] DONE date={a.date} last_drop={end.isoformat() if end else None}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
