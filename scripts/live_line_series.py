"""Read the fleet's per-book live quote log into a line series you can run code against (read-only, local files).

  python scripts/live_line_series.py FILE.jsonl.gz [--event ID] [--segment full|h1|h2|q1..q4] [--market totals|spreads] [--fresh 120] [--step 30]
  from scripts.live_line_series import consensus_series

Files: <sport>_source/tracking/book_quotes/<date>.jsonl.gz on the fleet, copied over the read-only login. Locally: ~/ledgers/nfl_q/q_<date>.jsonl.gz (25 NFL game days,
Oct 4 to Dec 24 2026) and ~/ledgers/nba_q/q_<date>.jsonl.gz. The log is CHANGE-ONLY: a row appears when a book's line or price changes, so a book that suspends
a market keeps showing its old line. `book_updated_at` is the book's own time; `captured_at` is when we saw it. A quote is FRESH at time t when the book updated within
`fresh` seconds of t and we saw it within 120 s of that update. For a line a bettor could take after an event, use `after=event_time` (only books that POSTED after it).
"""
from __future__ import annotations

import argparse
import gzip
import json
from datetime import datetime
from statistics import median


def ts(s: str) -> float:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def read(path: str, event: str | None = None, segment: str = "full", market: str = "totals", live_only: bool = True) -> dict[str, list[tuple]]:
    """{book: [(book_updated_ts, seen_ts, line, over_price, under_price), ...]} for one event (default: every event, keyed event|book)."""
    out: dict[str, dict] = {}
    for line in gzip.open(path, "rt"):
        r = json.loads(line)
        if r.get("kind") != "game" or r.get("market") != market or r.get("segment") != segment or r.get("line") is None or r.get("price") is None:
            continue
        if event and r["event_id"] != event:
            continue
        if live_only and r["captured_at"] < r["commence_time"]:
            continue
        key = f'{r["event_id"]}|{r["bookmaker"]}'
        u = ts(r["book_updated_at"])
        d = out.setdefault(key, {})
        cur = d.setdefault((u, float(r["line"])), {"seen": ts(r["captured_at"]), "over": None, "under": None})
        cur[r["selection"]] = r["price"]
    return {k: sorted((u, v["seen"], L, v["over"], v["under"]) for (u, L), v in d.items()) for k, d in out.items()}


def consensus_series(series: dict[str, list[tuple]], event: str, times: list[float], fresh: float = 120.0, after: float | None = None, min_books: int = 3):
    """[(t, median line or None, books)] at each time; only fresh quotes, and only books that posted after `after` when given."""
    books = {k: v for k, v in series.items() if k.startswith(event + "|")}
    out = []
    for t in times:
        lines = []
        for v in books.values():
            cand = [x for x in v if x[0] <= t]
            if not cand:
                continue
            u, seen, L, _o, _u = cand[-1]
            if t - u > fresh or seen - u > 120.0 or (after is not None and u < after):
                continue
            lines.append(L)
        out.append((t, median(lines) if len(lines) >= min_books else None, len(lines)))
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("file"); ap.add_argument("--event"); ap.add_argument("--segment", default="full"); ap.add_argument("--market", default="totals")
    ap.add_argument("--fresh", type=float, default=120.0); ap.add_argument("--step", type=float, default=30.0); a = ap.parse_args()
    s = read(a.file, a.event, a.segment, a.market)
    events = sorted({k.split("|")[0] for k in s})
    for ev in ([a.event] if a.event else events):
        ts_all = [x[0] for k, v in s.items() if k.startswith(ev + "|") for x in v]
        if not ts_all:
            continue
        t, grid = min(ts_all), []
        while t <= max(ts_all):
            grid.append(t); t += a.step
        print(ev, a.segment, a.market, "books", sum(1 for k in s if k.startswith(ev + "|")))
        for t, c, n in consensus_series(s, ev, grid, a.fresh):
            if c is not None:
                print(f"  {datetime.utcfromtimestamp(t).strftime('%H:%M:%S')}  line {c}  books {n}")


if __name__ == "__main__":
    main()
