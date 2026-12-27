"""Fill a missing DraftKings/Fanatics prop price on a candidate from the day's SAVED prop pulls (display only, Ask's own module).

The alt-ladder job pays for DraftKings and Fanatics prop prices about 80 minutes before each kickoff and saves them in
`<sport>_source/tracking/alt_ladders/<date>.jsonl`. The book grid carries only a few of them before kickoff, so a prop candidate often had
no DraftKings/Fanatics price although one was bought and saved. This fills ONLY a missing price, from the latest saved capture that matches
the player, market, line and side exactly, never after kickoff, never older than 90 minutes, always stamped with its capture time
(`captured_at`, `source: "saved pull"`). A name that two saved spellings could claim gets no price. Over-only: the saved ladders hold no unders.
Nothing here places, sizes, grades or flags a bet; it calls no outside service.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from syndicate.features.shared.bet_slip import BOOK_LABELS, american_to_decimal

MAX_AGE_SECONDS = 90 * 60
MARKETS = {"receptions": "player_receptions", "receiving yards": "player_reception_yds", "rushing yards": "player_rush_yds",
           "rushing attempts": "player_rush_attempts", "passing yards": "player_pass_yds", "passing attempts": "player_pass_attempts",
           "passing tds": "player_pass_tds", "interceptions": "player_pass_interceptions"}
SOURCE = "saved pull"
BOOKS = ("draftkings", "fanatics")


def name_key(name: Any) -> str:
    words = [w for w in re.sub(r"[^a-z ]+", " ", str(name or "").lower()).split() if w not in ("jr", "sr", "ii", "iii", "iv")]
    return " ".join(words)


def parse_utc(text: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def read_saved_pulls(sport: str, date_str: str, *, now: datetime | None = None, max_age: float = MAX_AGE_SECONDS, root=None) -> list[dict[str, Any]]:
    """The DraftKings/Fanatics rows of the day's saved pulls no older than `max_age` seconds, read line by line (the file is ~20 MB;
    nothing else is kept). A missing file is an empty list."""
    from pathlib import Path

    if root is None:
        from syndicate.features.shared.refresh_state_store import data_root

        root = data_root()
    now = now or datetime.now(timezone.utc)
    path = Path(root) / f"{sport}_source" / "tracking" / "alt_ladders" / f"{date_str}.jsonl"
    out: list[dict[str, Any]] = []
    try:
        handle = open(path, encoding="utf-8")
    except OSError:
        return out
    with handle:
        for line in handle:
            if '"draftkings"' not in line and '"fanatics"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("bookmaker") not in BOOKS or r.get("price") is None:
                continue
            cap = parse_utc(r.get("captured_at"))
            if cap is None or not 0 <= (now - cap).total_seconds() <= max_age:
                continue
            out.append({k: r.get(k) for k in ("captured_at", "event_id", "bookmaker", "base_market", "player", "side", "line", "price", "commence_time")})
    return out


def overlay(cands: list[dict[str, Any]], pulls: list[dict[str, Any]], *, now: datetime | None = None, max_age: float = MAX_AGE_SECONDS) -> dict[str, int]:
    """Fill `dk_fanatics` on prop candidates that have none, in place. Never overwrites a grid price. Returns what happened, counted."""
    now = now or datetime.now(timezone.utc)
    index: dict[tuple, dict[str, tuple[datetime, int]]] = {}
    spellings: dict[tuple, set[str]] = {}
    for r in pulls:
        cap = parse_utc(r.get("captured_at"))
        try:
            line, price = float(r["line"]), int(r["price"])
        except (TypeError, ValueError, KeyError):
            continue
        if cap is None or str(r.get("side")).lower() != "over" or not r.get("event_id") or r.get("bookmaker") not in BOOKS:
            continue
        who = (r["event_id"], name_key(r.get("player")))
        spellings.setdefault(who, set()).add(str(r.get("player")))
        slot = index.setdefault((who, r.get("base_market"), line), {})
        old = slot.get(r["bookmaker"])
        if old is None or cap > old[0]:
            slot[r["bookmaker"]] = (cap, price)
    counts = {"prop_rows_without_price": 0, "filled": 0, "no_capture": 0, "ambiguous_name": 0, "too_old_or_started": 0, "unsupported": 0}
    for c in cands:
        if c.get("family") != "prop" or c.get("dk_fanatics") or not c.get("player"):
            continue
        counts["prop_rows_without_price"] += 1
        base = MARKETS.get(str(c.get("market") or "").strip().lower())
        if base is None or str(c.get("side")).lower() != "over" or c.get("line") is None:
            counts["unsupported"] += 1
            continue
        start = parse_utc(c.get("commence_time"))
        if start is None or start <= now:
            counts["too_old_or_started"] += 1
            continue
        who = (c.get("event_id"), name_key(c.get("player")))
        if len(spellings.get(who, ())) > 1:
            counts["ambiguous_name"] += 1
            continue
        try:
            slot = index.get((who, base, float(c["line"])))
        except (TypeError, ValueError):
            slot = None
        best = None
        for book, (cap, price) in (slot or {}).items():
            if (now - cap).total_seconds() > max_age or cap >= start:
                continue
            dec = american_to_decimal(price)
            if dec and (best is None or dec > best[3]):
                best = (book, cap, price, dec)
        if best is None:
            counts["too_old_or_started" if slot else "no_capture"] += 1
            continue
        book, cap, price, dec = best
        c["dk_fanatics"] = {"book": book, "label": BOOK_LABELS.get(book, book), "price": price, "break_even": round(1 / dec, 4),
                            "age_seconds": round((now - cap).total_seconds()), "captured_at": cap.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": SOURCE}
        counts["filled"] += 1
    return counts
