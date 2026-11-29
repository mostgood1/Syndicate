"""Read-only: which bookmakers carry WNCAAB full-game spreads, pre-tip vs after tip, Central 11-21..11-28 (by commence)."""
import json
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

CT = ZoneInfo("America/Chicago")
ROOT = os.path.expanduser("~/syndicate-prod/data/wncaab_source/tracking/book_quotes")


def utc(v):
    t = str(v or "").strip()
    try:
        d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


pre_books, post_books, all_books = Counter(), Counter(), Counter()
first_book = {}  # event -> (cap, book, pre?)
pre_events_by_book = defaultdict(set)
d = date(2026, 11, 19)
while d <= date(2026, 11, 30):
    p = os.path.join(ROOT, d.isoformat() + ".jsonl")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8", errors="replace"):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            tip, cap = utc(r.get("commence_time")), utc(r.get("snapshot_ts") or r.get("captured_at"))
            if not tip or not cap or not (date(2026, 11, 21) <= tip.astimezone(CT).date() <= date(2026, 11, 28)):
                continue
            book = r.get("bookmaker")
            all_books[book] += 1
            if r.get("market") != "spreads" or str(r.get("segment") or "full") not in ("full", "full_game"):
                continue
            ev = r.get("event_id")
            if cap < tip:
                pre_books[book] += 1
                pre_events_by_book[book].add(ev)
            else:
                post_books[book] += 1
            fb = first_book.get(ev)
            if fb is None or cap < fb[0]:
                first_book[ev] = (cap, book, cap < tip)
    d += timedelta(days=1)
print("all rows by book:", dict(all_books.most_common()))
print("pre-tip full spread rows by book:", dict(pre_books.most_common()))
print("pre-tip EVENTS with a full spread, by book:", {b: len(s) for b, s in sorted(pre_events_by_book.items(), key=lambda kv: -len(kv[1]))})
print("post-tip full spread rows by book:", dict(post_books.most_common()))
print("first spread book for games whose first spread came AFTER tip:",
      dict(Counter(b for _c, b, pre in first_book.values() if not pre).most_common()))
print("first spread book for games anchored pre-tip:",
      dict(Counter(b for _c, b, pre in first_book.values() if pre).most_common()))
