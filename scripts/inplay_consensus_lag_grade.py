"""Measure the consensus lag behind in-play Suggested rows, offline, from the quote change log.

Lane `inplay-fresh-price-loss` `[2026-12-03]`, area decision-engine. In-play Suggested rows on
freshly moved prices lose (`inplay_suggested_age_grade.py`: 31-300 s book age -4.13% / -2.20%
against +3.47% promised). The guess is that the priced book has moved and the other books --
the consensus the fair is made of -- have not yet, so the +EV is the gap, not an edge.

The board row does not record the other books' ages, and adding them means editing two files
other lanes claim. But the fleet keeps every price CHANGE per book
(`<sport>_source/tracking/book_quotes/<date>.jsonl.gz`, one line per change with
`book_updated_at`), so the other books' clocks at the sighting instant can be rebuilt:

  for a graded Suggested sighting at time t, priced at book B, for each OTHER book quoting the
  same (event, market, segment, selection, line): its last change at or before t; its age is
  t - book_updated_at. `ca` = the median of those ages over books whose age <= 900 s (the live
  lane's own book-clock ceiling). `ba_log` = the same for B, a check against the recorded `ba`.

READ-ONLY. Joins `suggested_set_state.json` (graded, phase live) to the recorder (`ba`) and to the
change log. Slices fresh rows (ba <= 300) by whether the priced book moved AFTER the consensus
(`ca - ba` > 60 s: B leads) or not. Run under nice 19 on the fleet host.
"""

from __future__ import annotations

import argparse
import gzip
import json
import math
import os
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inplay_suggested_age_grade import join_ba, load_graded, summarise  # noqa: E402

LIVE_BOOK_CLOCK_MAX = 900.0


def _ts(text):
    if not text:
        return None
    text = str(text).replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(text).timestamp()
    except ValueError:
        return None


def _line_key(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(f):
        return None
    return round(f, 2)


def parse_k(k):
    event, market, player, segment, side, line = (k.split("|") + [""] * 6)[:6]
    return event, market, (player or "").strip().lower(), segment or "full", side, _line_key(line) if line else None


def load_changes(root, sport, date, events):
    """{(event, market, player, segment, side, line): {book: sorted [(updated_ts, ...)]}} for `events`."""
    out = defaultdict(lambda: defaultdict(list))
    for d in (date, (datetime.fromisoformat(date) + timedelta(days=1)).date().isoformat()):
        path = os.path.join(root, f"{sport}_source", "tracking", "book_quotes", f"{d}.jsonl.gz")
        if not os.path.exists(path):
            continue
        with gzip.open(path, "rt") as fh:
            for line in fh:
                hit = False
                for ev in events:
                    if ev in line:
                        hit = True
                        break
                if not hit:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if rec.get("event_id") not in events:
                    continue
                key = (rec.get("event_id"), rec.get("market"), (rec.get("player_name") or "").strip().lower(),
                       rec.get("segment") or "full", rec.get("selection"), _line_key(rec.get("line")))
                upd = _ts(rec.get("book_updated_at")) or _ts(rec.get("captured_at"))
                cap = _ts(rec.get("captured_at"))
                if upd is None or cap is None:
                    continue
                out[key][str(rec.get("bookmaker"))].append((cap, upd))
    for books in out.values():
        for lst in books.values():
            lst.sort()
    return out


def ages_at(books, t):
    """{book: age seconds at t} from each book's last captured change at or before t."""
    res = {}
    for book, lst in books.items():
        i = bisect_right(lst, (t, float("inf")))
        if i:
            res[book] = t - lst[i - 1][1]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT"))
    ap.add_argument("--sport", default="nba")
    ap.add_argument("--from", dest="date_from", default="2026-10-15")
    ap.add_argument("--to", dest="date_to", default="2026-12-02")
    ap.add_argument("--resamples", type=int, default=500)
    args = ap.parse_args(argv)
    if not args.data_root:
        sys.exit("--data-root or SYNDICATE_DATA_ROOT is required (the fleet data root)")
    rows = [r for r in load_graded(args.data_root, args.date_from, args.date_to) if r["sport"] == args.sport]
    found = join_ba(args.data_root, rows)
    by_date = defaultdict(list)
    for r in rows:
        rec = found.get((r["date"], r["sport"], r["k"], r["t"]))
        if rec is None or rec.get("ba") is None:
            continue
        by_date[r["date"]].append(dict(r, ba=rec["ba"], bk=rec.get("bk") or r.get("bk")))
    cells = defaultdict(list)
    stats = defaultdict(int)
    ba_check = []
    for date in sorted(by_date):
        day = by_date[date]
        events = {parse_k(r["k"])[0] for r in day}
        changes = load_changes(args.data_root, args.sport, date, events)
        for r in day:
            stats["rows"] += 1
            key = parse_k(r["k"])
            books = changes.get(key)
            t = _ts(r["t"])
            if not books or t is None:
                stats["no_log_key"] += 1
                continue
            ages = ages_at(books, t)
            own = ages.get(str(r["bk"]))
            if own is not None:
                ba_check.append(abs(own - r["ba"]))
            others = sorted(a for b, a in ages.items() if b != str(r["bk"]) and 0 <= a <= LIVE_BOOK_CLOCK_MAX)
            if not others:
                stats["no_consensus_clock"] += 1
                continue
            ca = others[len(others) // 2] if len(others) % 2 else (others[len(others) // 2 - 1] + others[len(others) // 2]) / 2
            stats["joined"] += 1
            fresh = r["ba"] <= 300
            age = "fresh<=300" if fresh else "old>300"
            gap = ca - r["ba"]
            if gap > 60:
                lead = "B_moved_after_consensus(gap>60)"
            elif gap < -60:
                lead = "consensus_moved_after_B(gap<-60)"
            else:
                lead = "together(|gap|<=60)"
            cells[(age, lead)].append(r)
            cab = "ca<=60" if ca <= 60 else ("ca61-300" if ca <= 300 else "ca>300")
            cells[(age, cab)].append(r)
    ba_check.sort()
    print(f"sport {args.sport} {args.date_from}..{args.date_to}  " + "  ".join(f"{k} {v}" for k, v in sorted(stats.items())))
    if ba_check:
        print(f"recorded ba vs change-log ba, |diff| p50 {ba_check[len(ba_check) // 2]:.0f}s "
              f"p90 {ba_check[int(0.9 * len(ba_check))]:.0f}s (n {len(ba_check)})")
    print(f"{'age|consensus':<46}{'bets':>7}{'games':>7}{'roi%':>8}{'mktEV%':>8}  ci95")
    for key in sorted(cells):
        s = summarise(cells[key], args.resamples)
        if s["games"] < 30:
            continue
        print(f"{key[0] + '|' + key[1]:<46}{s['bets']:>7}{s['games']:>7}{s['roi_pct']:>8}"
              f"{str(s['market_ev_pct']):>8}  {s['ci95']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
