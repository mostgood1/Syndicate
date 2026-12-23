"""Record-only capture of Polymarket US club-saves order books (NHL `saves-<club>-gte<N>` rungs), listing to puck drop.

Lane portfolio-monitor, 2026-12-22 (NHL owner's fillability question: the ask is on disk, the size at the touch is not).
STANDALONE: stdlib only, no repo imports, no keys. It reads PUBLIC market data from `gateway.polymarket.us`:
  * `GET /v1/sports/6/events?limit=N&active=true&closed=false`  -> the NHL events (this list carries only the 33 game
    markets per event, NOT the props);
  * `GET /v1/events/slug/<event slug>` -> one event with ALL its markets (183 on 12-22, the saves rungs among them);
  * `GET /v1/markets/<slug>/book` -> `marketData.bids` / `offers` (YES side, `px.value`, `qty`) and `state`.
The book is served from Cloudflare with `Cache-Control: max-age=30`, so a poll faster than 30 s reads the same copy.
It places NO order, touches no ledger and nothing in the money path. Off unless run: `run` does one pass; schedule it
every 5 minutes.

Each pass appends one JSON line per saves market whose game has not started to
`<data-root>/reports/intelligence/pm_saves_book/<UTC date>.jsonl`:
  ts, slug, game_start, state, yes_bid, yes_bid_qty, yes_ask, yes_ask_qty, no_bid (= 1 - yes_ask), no_ask (= 1 - yes_bid),
  bids[:3], offers[:3] (price, qty levels), http_ms.
NO ask size is the YES bid size and NO bid size is the YES offer size (one book, two views).
Pacing: PAUSE_S between requests, a 429 backs off max(Retry-After, 5 * 2**k) s up to RETRIES times and is counted, never
fatal. A pass is bounded by MAX_REQUESTS and MAX_SECONDS. Exit 0 always except an unreadable events list (exit 1).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

BASE = "https://gateway.polymarket.us"
NHL_SERIES = "6"
EVENTS_LIMIT = 60
PAUSE_S = 0.3
RETRIES = 3
MAX_REQUESTS = 400
MAX_SECONDS = 240.0
LEVELS = 3
LEAD_HOURS = 8.0  # ignore a game further out than this (nothing is quoted that early)


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def http_get(path: str) -> tuple[int, Any, dict[str, str]]:
    req = urllib.request.Request(BASE + path, headers={"User-Agent": "syndicate-pm-saves-capture"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8")), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        return exc.code, None, dict(exc.headers or {})
    except (urllib.error.URLError, OSError, ValueError):
        return 0, None, {}


Getter = Callable[[str], "tuple[int, Any, dict[str, str]]"]


class Paced:
    def __init__(self, get: Getter, *, sleep: Callable[[float], None] = time.sleep, max_requests: int = MAX_REQUESTS,
                 max_seconds: float = MAX_SECONDS, clock: Callable[[], float] = time.monotonic):
        self.get, self.sleep, self.clock = get, sleep, clock
        self.max_requests, self.deadline = max_requests, clock() + max_seconds
        self.requests = 0
        self.rate_limited = 0
        self.failed = 0

    def __call__(self, path: str) -> Any:
        for attempt in range(RETRIES + 1):
            if self.requests >= self.max_requests or self.clock() >= self.deadline:
                return None
            self.sleep(PAUSE_S)
            self.requests += 1
            status, doc, headers = self.get(path)
            if status == 200:
                return doc
            if status == 429:
                self.rate_limited += 1
                advice = _num({k.lower(): v for k, v in headers.items()}.get("retry-after")) or 0.0
                self.sleep(min(60.0, max(advice, 5.0 * 2 ** attempt)))
                continue
            self.failed += 1
            return None
        return None


def saves_markets(event_doc: Any, now: dt.datetime) -> list[dict[str, Any]]:
    """Open, unstarted `-saves-` markets of one event document (`/v1/events/slug/<slug>`)."""
    event = (event_doc or {}).get("event") or (event_doc or {})
    out = []
    for m in event.get("markets") or []:
        slug = str(m.get("slug") or "")
        if "-saves-" not in slug or m.get("closed"):
            continue
        start = _parse(m.get("gameStartTime") or event.get("startTime") or event.get("startDate"))
        if start is None or start <= now or (start - now).total_seconds() > LEAD_HOURS * 3600:
            continue
        out.append({"slug": slug, "game_start": start.isoformat().replace("+00:00", "Z")})
    return out


def upcoming_event_slugs(events_doc: Any, now: dt.datetime) -> list[str]:
    out = []
    for e in (events_doc or {}).get("events") or []:
        start = _parse(e.get("startTime") or e.get("startDate"))
        if e.get("slug") and start and now < start and (start - now).total_seconds() <= LEAD_HOURS * 3600:
            out.append(str(e["slug"]))
    return out


def _parse(value: Any) -> dt.datetime | None:
    if not value:
        return None
    try:
        return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00")).astimezone(dt.timezone.utc)
    except ValueError:
        return None


def _levels(rows: Any) -> list[tuple[float, float]]:
    out = []
    for r in rows or []:
        px = _num(((r or {}).get("px") or {}).get("value"))
        qty = _num((r or {}).get("qty"))
        if px is not None and qty is not None:
            out.append((px, qty))
    return out


def book_row(slug: str, game_start: str, doc: Any, now: dt.datetime, http_ms: int) -> dict[str, Any] | None:
    data = (doc or {}).get("marketData")
    if not isinstance(data, dict):
        return None
    bids = sorted(_levels(data.get("bids")), key=lambda x: -x[0])
    offers = sorted(_levels(data.get("offers")), key=lambda x: x[0])
    bid, ask = (bids[0] if bids else (None, None)), (offers[0] if offers else (None, None))
    return {"ts": now.isoformat().replace("+00:00", "Z"), "slug": slug, "game_start": game_start,
            "state": data.get("state"), "yes_bid": bid[0], "yes_bid_qty": bid[1], "yes_ask": ask[0],
            "yes_ask_qty": ask[1],
            "no_bid": None if ask[0] is None else round(1.0 - ask[0], 4),
            "no_ask": None if bid[0] is None else round(1.0 - bid[0], 4),
            "bids": bids[:LEVELS], "offers": offers[:LEVELS], "http_ms": http_ms}


def run_once(get: Paced, root: Path, now: dt.datetime) -> dict[str, Any]:
    events = get(f"/v1/sports/{NHL_SERIES}/events?limit={EVENTS_LIMIT}&active=true&closed=false")
    if events is None:
        return {"status": "events_unreadable", "rows": 0, "requests": get.requests}
    markets = []
    for slug in upcoming_event_slugs(events, now):
        markets += saves_markets(get(f"/v1/events/slug/{slug}"), now)
    out_dir = root / "reports" / "intelligence" / "pm_saves_book"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{now.strftime('%Y-%m-%d')}.jsonl"
    rows = 0
    with path.open("a", encoding="utf-8") as fh:
        for m in markets:
            t0 = time.monotonic()
            doc = get(f"/v1/markets/{m['slug']}/book")
            row = book_row(m["slug"], m["game_start"], doc, now, int((time.monotonic() - t0) * 1000))
            if row is not None:
                fh.write(json.dumps(row, sort_keys=True) + "\n")
                rows += 1
    return {"status": "ok", "markets": len(markets), "rows": rows, "requests": get.requests,
            "rate_limited": get.rate_limited, "failed": get.failed}


def run_loop(make_get: Callable[[], Paced], root: Path, *, interval_s: float = 300.0,
             clock: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
             sleep: Callable[[float], None] = time.sleep, max_hours: float = 14.0) -> dict[str, Any]:
    """One pass every `interval_s` until no NHL event is left to start (or `max_hours`). A no-game day exits at once."""
    t0, passes, rows = clock(), 0, 0
    while (clock() - t0).total_seconds() < max_hours * 3600:
        now, get = clock(), make_get()
        events = get(f"/v1/sports/{NHL_SERIES}/events?limit={EVENTS_LIMIT}&active=true&closed=false")
        if events is not None and not upcoming_event_slugs(events, now):
            break
        out = run_once(get, root, now)
        passes += 1
        rows += out.get("rows", 0)
        print("[pm_saves_book_capture] " + json.dumps(out, sort_keys=True), flush=True)
        sleep(max(5.0, interval_s - (clock() - now).total_seconds()))
    return {"status": "ok", "passes": passes, "rows": rows}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT") or "data")
    ap.add_argument("--loop", action="store_true", help="repeat every 5 minutes until the last NHL game of the day starts")
    args = ap.parse_args(argv)
    root = Path(args.data_root)
    if args.loop:
        print("[pm_saves_book_capture] LOOP " + json.dumps(run_loop(lambda: Paced(http_get), root), sort_keys=True), flush=True)
        return 0
    summary = run_once(Paced(http_get), root, dt.datetime.now(dt.timezone.utc))
    print("[pm_saves_book_capture] " + json.dumps(summary, sort_keys=True), flush=True)
    return 1 if summary["status"] != "ok" else 0


if __name__ == "__main__":
    raise SystemExit(main())
