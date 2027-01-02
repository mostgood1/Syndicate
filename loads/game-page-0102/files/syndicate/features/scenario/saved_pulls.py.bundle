"""Fill a missing DraftKings/Fanatics prop price on a candidate from the day's SAVED prop pulls (display only, Ask's own module).

The alt-ladder job pays for DraftKings and Fanatics prop prices about 80 minutes before each kickoff and saves them in
`<sport>_source/tracking/alt_ladders/<date>.jsonl`. The book grid carries only a few of them before kickoff, so a prop candidate often had
no DraftKings/Fanatics price although one was bought and saved. This fills ONLY a missing price, from the latest saved capture that matches
the player, market, line and side exactly, never after kickoff, never older than 90 minutes, always stamped with its capture time
(`captured_at`, `source: "saved pull"`). A name that two saved spellings could claim gets no price. Two saved sources: the alt-ladder pulls (overs only) and
the regular pull's latest-quote file `tracking/book_quotes/<date>.state.json` (main lines, overs AND unders).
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
BASE_TO_NAME = {v: k for k, v in MARKETS.items()}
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


def read_book_quotes(sport: str, date_str: str, *, now: datetime | None = None, max_age: float = MAX_AGE_SECONDS, root=None) -> list[dict[str, Any]]:
    """DraftKings/Fanatics main-line prop quotes (over and under) from the regular pull's latest-quote file, no older than `max_age` seconds.
    Key: sport|prop|event|book|segment|market|selection|player|line  ->  [line, price, captured_at]. A missing or unreadable file is an empty list."""
    from pathlib import Path

    if root is None:
        from syndicate.features.shared.refresh_state_store import data_root

        root = data_root()
    now = now or datetime.now(timezone.utc)
    path = Path(root) / f"{sport}_source" / "tracking" / "book_quotes" / f"{date_str}.state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out: list[dict[str, Any]] = []
    for key, val in state.items():
        if "|prop|" not in key or not isinstance(val, list) or len(val) < 3:
            continue
        parts = key.split("|")
        if len(parts) < 9 or parts[3] not in BOOKS or parts[4] != "full" or parts[6] not in ("over", "under") or parts[5].lower() not in MARKETS:
            continue
        cap = parse_utc(val[2])
        if cap is None or val[1] is None or not 0 <= (now - cap).total_seconds() <= max_age:
            continue
        line = val[0] if val[0] is not None else parts[8]
        out.append({"captured_at": val[2], "event_id": parts[2], "bookmaker": parts[3], "market": parts[5], "player": parts[7], "side": parts[6], "line": line, "price": val[1]})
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
        side = str(r.get("side")).lower()
        market = str(r.get("market") or BASE_TO_NAME.get(str(r.get("base_market")), "")).lower()
        if cap is None or side not in ("over", "under") or not market or not r.get("event_id") or r.get("bookmaker") not in BOOKS:
            continue
        who = (r["event_id"], name_key(r.get("player")))
        spellings.setdefault(who, set()).add(str(r.get("player")))
        slot = index.setdefault((who, market, line, side), {})
        old = slot.get(r["bookmaker"])
        if old is None or cap > old[0]:
            slot[r["bookmaker"]] = (cap, price)
    counts = {"prop_rows_without_price": 0, "filled": 0, "no_capture": 0, "ambiguous_name": 0, "too_old_or_started": 0, "unsupported": 0}
    for c in cands:
        if c.get("family") != "prop" or c.get("dk_fanatics") or not c.get("player"):
            continue
        counts["prop_rows_without_price"] += 1
        market = str(c.get("market") or "").strip().lower()
        side = str(c.get("side")).lower()
        if market not in MARKETS or side not in ("over", "under") or c.get("line") is None:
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
            slot = index.get((who, market, float(c["line"]), side))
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


# ---------------------------------------------------------------- anytime touchdown prices (a price only: there is no tested chance number for it)
def read_anytime_td(sport: str, date_str: str, *, now: datetime | None = None, max_age: float = MAX_AGE_SECONDS, root=None) -> list[dict[str, Any]]:
    """DraftKings/Fanatics 'Anytime TD' yes-quotes from the regular pull's latest-quote file, no older than `max_age` seconds. A quote that changed after
    kickoff is dropped by the caller (it needs the game's start time). A missing file is an empty list."""
    from pathlib import Path

    if root is None:
        from syndicate.features.shared.refresh_state_store import data_root

        root = data_root()
    now = now or datetime.now(timezone.utc)
    path = Path(root) / f"{sport}_source" / "tracking" / "book_quotes" / f"{date_str}.state.json"
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out: list[dict[str, Any]] = []
    for key, val in state.items():
        if "|prop|" not in key or "|Anytime TD|" not in key or not isinstance(val, list) or len(val) < 3:
            continue
        parts = key.split("|")
        if len(parts) < 8 or parts[3] not in BOOKS or parts[4] != "full" or parts[6] != "yes":
            continue
        cap = parse_utc(val[2])
        if cap is None or val[1] is None or not 0 <= (now - cap).total_seconds() <= max_age:
            continue
        out.append({"captured_at": val[2], "event_id": parts[2], "book": parts[3], "player": parts[7], "price": val[1]})
    return out


def anytime_rows(quotes: list[dict[str, Any]], cands: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Candidate-shaped rows (one per player and book) for Ask: the game's matchup and kickoff come from the candidate rows of the same event; a quote for an
    event the candidate file does not know, or captured at or after its kickoff, is dropped."""
    info: dict[str, tuple[Any, Any]] = {}
    for c in cands:
        if c.get("event_id") and c.get("commence_time"):
            info.setdefault(c["event_id"], (c.get("matchup"), c.get("commence_time")))
    rows = []
    for q in quotes:
        mu, ct = info.get(q["event_id"], (None, None))
        cap, start = parse_utc(q["captured_at"]), parse_utc(ct)
        if mu is None or cap is None or start is None or cap >= start:
            continue
        try:
            price = int(q["price"])
        except (TypeError, ValueError):
            continue
        rows.append({"market": "Anytime TD", "side": "yes", "player": q["player"], "event_id": q["event_id"], "matchup": mu, "commence_time": ct,
                     "dk_fanatics": {"book": q["book"], "label": BOOK_LABELS.get(q["book"], q["book"]), "price": price, "break_even": 1 / american_to_decimal(price),
                                     "captured_at": q["captured_at"], "source": SOURCE}})
    return rows


def anytime_path(sport: str, date_str: str, root=None):
    from pathlib import Path

    if root is None:
        from syndicate.features.shared.refresh_state_store import data_root

        root = data_root()
    return Path(root) / "most_likely" / f"anytime_td_{sport}_{date_str}.json"


def write_anytime(rows: list[dict[str, Any]], sport: str, date_str: str, root=None) -> None:
    """A temp file, then a rename: a reader never sees half a file."""
    path = anytime_path(sport, date_str, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"sport": sport, "date": date_str, "built_at": datetime.now(timezone.utc).isoformat(), "rows": rows}, separators=(",", ":")), encoding="utf-8")
    tmp.replace(path)


def load_anytime(sport: str, date_str: str, *, now: datetime | None = None, max_age: float = MAX_AGE_SECONDS, root=None) -> list[dict[str, Any]]:
    """What Ask reads (web-safe: one small file): the rows no older than `max_age` seconds. Missing or unreadable is empty."""
    now = now or datetime.now(timezone.utc)
    try:
        doc = json.loads(anytime_path(sport, date_str, root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for r in doc.get("rows") or []:
        cap = parse_utc(((r.get("dk_fanatics") or {}).get("captured_at")))
        if cap is not None and 0 <= (now - cap).total_seconds() <= max_age:
            out.append(r)
    return out
