"""Build a PREGAME closing-price table for NHL from tracking/book_quotes (read-only copies).

settlement_inputs/closing_lines is the BEST price across books at each book's last capture (not in-play: it is cut at
commence), hours old for slow books, and its NHL totals mix period lines under `full`. Here the close per (event, book, market, selection, line) is the LAST quote with
captured_at <= commence_time, and it must be no older than --max-age-min. Reads gz jsonl on stdin per day file:
    ssh host "cat .../2026-12-20.jsonl.gz" | python scripts/build_nhl_pregame_close_from_quotes.py --out part.csv
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
from datetime import datetime


def ts(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-age-min", type=float, default=180)
    a = ap.parse_args()
    last = {}
    with gzip.GzipFile(fileobj=sys.stdin.buffer) as fh:
        for raw in fh:
            try:
                q = json.loads(raw)
            except Exception:
                continue
            if q.get("kind") != "game" or q.get("segment") != "full" or q.get("market") not in ("h2h", "spreads", "totals"):
                continue
            try:
                cap, com = ts(q["captured_at"]), ts(q["commence_time"])
            except Exception:
                continue
            if cap > com or (com - cap).total_seconds() > a.max_age_min * 60 or q.get("price") is None:
                continue
            line = q.get("line")
            line = None if line is None or line != line else float(line)
            k = (q["event_id"], q["bookmaker"], q["market"], q["selection"], line)
            if k not in last or cap >= last[k][0]:
                last[k] = (cap, q["price"], q["date"], q["home_team"], q["away_team"], q["commence_time"])
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "event_id", "home_team", "away_team", "market", "selection", "line", "closing_bookmaker",
                    "closing_price", "captured_at", "commence_time", "sport"])
        for (ev, bk, mk, sel, ln), (cap, pr, d, h, aw, com) in last.items():
            w.writerow([d, ev, h, aw, mk, sel, "" if ln is None else ln, bk, pr, cap.isoformat(), com, "nhl"])


if __name__ == "__main__":
    main()
