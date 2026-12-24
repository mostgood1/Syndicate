"""Record the venue books the exit tick already reads, so depth and price lifetime can be measured later.

WHY. Fees and fills decide whether a claimed edge is real (execution owner, 2026-12-24). Kalshi's `venue_odds`
keeps the size at the touch, thinly (up to 48 points a market a day); Polymarket keeps no size at all. The exit
tick already reads one book per watched position every ~12 minutes (`execution_exits.fetch_polymarket_quotes`,
`fetch_quotes`) and throws the sizes away. This module writes them down. NO new venue call.

OFF BY DEFAULT: `SYNDICATE_VENUE_BOOK_RECORDER=on` (exact word, case-insensitive). Off, `fetch_polymarket_quotes`
returns exactly what it did and `record_tick` is never reached for work.

SAFETY, because it sits beside real exits:
  * it is called AFTER the exit work of a tick, and the state is already persisted by then;
  * `record_tick` NEVER raises: every error is printed (`[venue_book_recorder] ERROR ...`) and swallowed;
  * size caps: `MAX_ROWS_PER_TICK` rows a tick and `MAX_BYTES_PER_DAY` bytes a day, after which it writes nothing
    and says so once per day;
  * one file per UTC day: `<SYNDICATE_DATA_ROOT>/research/venue_books/<YYYY-MM-DD>.jsonl`, append-only.
A row: `{"at", "venue", "id", "bid", "bid_size", "ask", "ask_size", "bids", "asks"}` where, for Polymarket, `bids`
and `asks` are the best three `[price, qty]` levels per side and the price is the YES price (the venue quotes YES);
for Kalshi only the touch is read, so `bids`/`asks` are absent.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any, Mapping

ENV = "SYNDICATE_VENUE_BOOK_RECORDER"
MAX_ROWS_PER_TICK = 80
MAX_BYTES_PER_DAY = 25_000_000
LEVELS = 3

_lock = threading.Lock()
_capped_days: set[str] = set()


def enabled() -> bool:
    return str(os.environ.get(ENV) or "").strip().lower() == "on"


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _level(item: Any) -> list[float] | None:
    """`{"px": {"value": "0.5700"}, "qty": "2983.63"}` -> [0.57, 2983.63]."""
    if not isinstance(item, Mapping):
        return None
    px = item.get("px")
    price = _num(px.get("value") if isinstance(px, Mapping) else px)
    qty = _num(item.get("qty"))
    if price is None or qty is None:
        return None
    return [price, qty]


def levels(book: Any, n: int = LEVELS) -> dict[str, list[list[float]]]:
    """The best `n` levels per side of a raw Polymarket book ({bids, offers}); unreadable levels are skipped."""
    out: dict[str, list[list[float]]] = {"bids": [], "asks": []}
    if not isinstance(book, Mapping):
        return out
    for key, side in (("bids", "bids"), ("offers", "asks")):
        raw = book.get(key)
        if isinstance(raw, (list, tuple)):
            out[side] = [lv for lv in (_level(x) for x in raw[:n]) if lv is not None]
    return out


def root() -> Path:
    base = str(os.environ.get("SYNDICATE_DATA_ROOT") or "").strip()
    return (Path(base) if base else Path("data")) / "research" / "venue_books"


def _rows(at: str, kalshi: Mapping[str, Any], polymarket: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for slug, market in sorted((polymarket.get("markets") or {}).items()):
        if not isinstance(market, Mapping):
            continue
        lv = market.get("book_levels") or {}
        rows.append({"at": at, "venue": "polymarket", "id": slug, "bid": _num(market.get("yes_bid_dollars")),
                     "bid_size": _num(market.get("yes_bid_size_fp")), "ask": None,
                     "ask_size": _num(market.get("yes_ask_size_fp")),
                     "bids": lv.get("bids"), "asks": lv.get("asks")})
        if lv.get("asks"):
            rows[-1]["ask"] = lv["asks"][0][0] if lv["asks"][0] else None
    for ticker, market in sorted((kalshi.get("markets") or {}).items()):
        if not isinstance(market, Mapping):
            continue
        rows.append({"at": at, "venue": "kalshi", "id": ticker, "bid": _num(market.get("yes_bid_dollars")),
                     "bid_size": _num(market.get("yes_bid_size_fp")), "ask": _num(market.get("yes_ask_dollars")),
                     "ask_size": _num(market.get("yes_ask_size_fp"))})
    return rows


def record_tick(at: str, kalshi: Mapping[str, Any] | None, polymarket: Mapping[str, Any] | None,
                *, directory: Path | None = None) -> int:
    """Append this tick's quotes to today's file. Returns rows written. NEVER raises."""
    if not enabled():
        return 0
    try:
        day = str(at)[:10]
        rows = _rows(str(at), kalshi or {}, polymarket or {})[:MAX_ROWS_PER_TICK]
        if not rows:
            return 0
        folder = directory or root()
        path = folder / f"{day}.jsonl"
        with _lock:
            size = path.stat().st_size if path.exists() else 0
            if size >= MAX_BYTES_PER_DAY:
                if day not in _capped_days:
                    _capped_days.add(day)
                    print(f"[venue_book_recorder] DAY_CAP day={day} bytes={size} -- writing nothing more today",
                          flush=True)
                return 0
            folder.mkdir(parents=True, exist_ok=True)
            blob = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(blob)
        return len(rows)
    except Exception as exc:  # noqa: BLE001 -- a recorder must never reach the exit tick
        print(f"[venue_book_recorder] ERROR {type(exc).__name__}: {exc}"[:300], flush=True)
        return 0
