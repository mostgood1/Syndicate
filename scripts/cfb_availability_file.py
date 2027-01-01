"""Check and standardise a college football availability file (one row per player on an OFFICIAL availability report).

OFF BY DEFAULT and manual. The College Football Playoff requires each team to publish an availability report three days before a game, with
daily updates and a final report 90 minutes before kickoff; the Big Ten, SEC, Big 12 and ACC publish their own for conference games. The
playoff's page shows the reports in an embedded app that needs a browser, so today's file is typed in from the official page; this script only
validates the typing, normalises the status words and writes the file other code reads.

    ~/venv/bin/python scripts/cfb_availability_file.py --in typed.csv --out-dir ~/data_collectors/collected/injuries/cfb_official

Input columns (header required): game, team, player, position, status, report_time_utc, source_url   (+ optional note)
  game             "Away @ Home", e.g. "Texas @ Wake Forest"
  status           one of: available, probable, questionable, doubtful, out, game time decision   (case does not matter)
  report_time_utc  when the report was published, ISO UTC, e.g. 2027-01-01T22:30:00Z (the final report is 90 minutes before kickoff)
  source_url       the official page the row came from (must be https)
Writes <out-dir>/cfb_availability_<YYYY-MM-DD of the report>.csv with the same columns plus ``source`` (= official_report) and ``entered_at``;
the "latest" file ``cfb_availability_latest.csv`` holds each game-and-team's NEWEST whole report (a player missing from the newest report is no longer listed); the daily files keep every row.
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

STATUSES = {"available", "probable", "questionable", "doubtful", "out", "game time decision"}
IN_COLS = ["game", "team", "player", "position", "status", "report_time_utc", "source_url"]
OUT_COLS = IN_COLS + ["note", "source", "entered_at"]


def check(rows: list) -> tuple:
    good, errors = [], []
    for n, r in enumerate(rows, start=2):
        miss = [c for c in IN_COLS if not (r.get(c) or "").strip()]
        if miss:
            errors.append(f"line {n}: empty {', '.join(miss)}")
            continue
        st = r["status"].strip().lower()
        if st not in STATUSES:
            errors.append(f"line {n}: status '{r['status']}' is not one of {sorted(STATUSES)}")
            continue
        try:
            datetime.strptime(r["report_time_utc"].strip(), "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            errors.append(f"line {n}: report_time_utc '{r['report_time_utc']}' is not like 2027-01-01T22:30:00Z")
            continue
        if not r["source_url"].strip().startswith("https://"):
            errors.append(f"line {n}: source_url must be https")
            continue
        if " @ " not in r["game"]:
            errors.append(f"line {n}: game must be 'Away @ Home'")
            continue
        good.append({**{c: r[c].strip() for c in IN_COLS}, "status": st, "note": (r.get("note") or "").strip()})
    return good, errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="src", required=True, type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    with open(a.src, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    good, errors = check(rows)
    for e in errors:
        print("[error]", e, file=sys.stderr)
    if errors:
        return 1
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    a.out_dir.mkdir(parents=True, exist_ok=True)
    by_day: dict = {}
    for r in good:
        by_day.setdefault(r["report_time_utc"][:10], []).append({**r, "source": "official_report", "entered_at": now})
    for day, rs in by_day.items():
        p = a.out_dir / f"cfb_availability_{day}.csv"
        new = not p.exists()
        with open(p, "a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=OUT_COLS)
            if new:
                w.writeheader()
            w.writerows(rs)
    # the latest file is each game-and-team's NEWEST whole report: a player on an older report but not on the newest one is no longer listed
    allrows = []
    for p in sorted(a.out_dir.glob("cfb_availability_20*.csv")):
        with open(p, newline="", encoding="utf-8") as fh:
            allrows.extend(csv.DictReader(fh))
    newest: dict = {}
    for r in allrows:
        k = (r["game"], r["team"])
        newest[k] = max(newest.get(k, ""), r["report_time_utc"])
    latest = {(r["game"], r["team"], r["player"]): r for r in allrows if r["report_time_utc"] == newest[(r["game"], r["team"])]}
    with open(a.out_dir / "cfb_availability_latest.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=OUT_COLS)
        w.writeheader()
        w.writerows(sorted(latest.values(), key=lambda r: (r["game"], r["team"], r["player"])))
    print(f"[ok] {len(good)} rows; latest file has {len(latest)} players")
    return 0


if __name__ == "__main__":
    sys.exit(main())
