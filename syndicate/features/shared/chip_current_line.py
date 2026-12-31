"""The pregame card's line, from the newest saved book lines -- Fanatics first -- instead of the sport's averaged `game_cards` number.

WHY (2026-12-31): the footer's "spread / o/u" came from `game_cards_<date>.csv` (`bookmaker = oddsapi_consensus`), an average that can be hours
old: SAS @ CHA read 208.5 / -9 while Fanatics' own total was 205.5. Of 60 comparable games, 40 differed by half a point or more on the total or spread.

SOURCE: the SAME small files The Syndicate page reads (`scenario/slate_board_<sport>.json` for NBA, NHL, college football and NFL; and
`scenario/live_total_lines_<ncaab|wncaab>.json` "pre" for college basketball, which holds totals only). Read once per file change (mtime), no network,
no heavy compute: web-safe. Joined by the ESPN game id when the card carries one (NBA, college basketball), else by `team_aliases.canonical_team`.

RULES: Fanatics' row when it has one; otherwise the middle of the other books, labelled "other books". Anything not checked within two hours is NOT shown:
the card says "no current line" and the old average is never used. Display only: nothing that picks, prices, stakes or grades reads `footer` or `line_now`."""
from __future__ import annotations

import json
import re
import statistics
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_AGE_S = 2 * 3600.0
BOARD_SPORTS = ("nba", "nhl", "ncaaf", "nfl")
HOOPS_SPORTS = ("ncaab", "wncaab")
SPORTS = BOARD_SPORTS + HOOPS_SPORTS
_MINUS = "\u2212"
_CACHE: dict[str, tuple[float, Any]] = {}
_LOCK = threading.Lock()


def _read(path: Path) -> dict:
    """The file's JSON, re-read only when its mtime changes. Missing or unreadable -> {} (the card then says 'no current line')."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return {}
    key = str(path)
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] == mtime:
            return hit[1]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    doc = doc if isinstance(doc, dict) else {}
    with _LOCK:
        _CACHE[key] = (mtime, doc)
    return doc


def _ts(value: Any) -> float | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _canon(sport: str, name: Any) -> str:
    try:
        from syndicate.features.shared.team_aliases import canonical_team

        return str(canonical_team(sport, str(name or "")) or name or "").strip().lower()
    except Exception:  # noqa: BLE001
        return str(name or "").strip().lower()


_FALLBACK_BOOK_ORDER = ("draftkings", "fanduel", "betmgm", "williamhill_us", "betrivers", "betonlineag", "bovada", "pinnacle", "espnbet", "hardrockbet")
_BOOK_NAMES = {"fanatics": "Fanatics", "draftkings": "DraftKings", "fanduel": "FanDuel", "betmgm": "BetMGM", "williamhill_us": "Caesars", "caesars": "Caesars",
               "betrivers": "BetRivers", "betonlineag": "BetOnline", "betonline.ag": "BetOnline", "bovada": "Bovada", "pinnacle": "Pinnacle", "espnbet": "ESPN BET",
               "hardrockbet": "Hard Rock", "mybookie.ag": "MyBookie", "mybookieag": "MyBookie", "lowvig.ag": "LowVig", "circa sports": "Circa"}
_NOT_BETTABLE = ("kalshi", "polymarket", "novig", "prophetx")
_ORDER_CACHE: list[str] | None = None


def book_order() -> list[str]:
    """Fanatics first (Amyn's primary book), then the order in config/books.json `default_books`; the in-code order if the file cannot be read."""
    global _ORDER_CACHE
    if _ORDER_CACHE is None:
        order: list[str] = ["fanatics"]
        try:
            cfg = json.loads((Path(__file__).resolve().parents[3] / "config" / "books.json").read_text(encoding="utf-8"))
            for b in cfg.get("default_books") or []:
                b = str(b).lower()
                if b not in order and not any(x in b for x in _NOT_BETTABLE):
                    order.append(b)
        except (OSError, ValueError):
            order += list(_FALLBACK_BOOK_ORDER)
        _ORDER_CACHE = order
    return _ORDER_CACHE


def book_name(book: str) -> str:
    b = str(book or "").lower()
    return _BOOK_NAMES.get(b, b.title())


def _rank(book: str) -> int:
    order = book_order()
    b = str(book or "").lower()
    if b in order:
        return order.index(b)
    return len(order) + (0 if not any(x in b for x in _NOT_BETTABLE) else 1000)


def _dec(american: float) -> float:
    return 1 + american / 100 if american > 0 else 1 + 100 / abs(american)


def _best_price(row: dict, price_keys: tuple) -> float | None:
    """The better (higher decimal) of the row's two side prices, or None. A footer names no side, so 'best price' is the better of the two."""
    ps = [p for p in (_num(row.get(k)) for k in price_keys) if p is not None and p != 0]
    return max(ps, key=_dec) if ps else None


def _fresh_rows(rows: list, line_key: str, now: float, price_keys: tuple = ()) -> dict[str, dict]:
    """book -> {line, checked_age_s, changed_age_s} for rows within the limit. Freshness is judged on when we last CHECKED the book (`seen`).
    The college basketball totals file records only when the book last CHANGED the number (`at`): such a row is judged on that, says so (`checked_age_s` None),
    and so is withheld once the number has not moved for two hours even if it is still posted -- the safe direction, never a guessed check time."""
    out: dict[str, dict] = {}
    for row in rows or []:
        book = str(row.get("book") or "").lower()
        line, seen, at = _num(row.get(line_key)), _ts(row.get("seen")), _ts(row.get("at"))
        if not book or any(x in book for x in _NOT_BETTABLE) or line is None:
            continue
        judged = seen if seen is not None else at
        if judged is None or now - judged > MAX_AGE_S:
            continue
        out[book] = {"line": line, "checked_age_s": None if seen is None else max(0.0, now - seen), "changed_age_s": None if at is None else max(0.0, now - at),
                     "price": _best_price(row, price_keys)}
    return out


PRIMARY_BOOKS = ("fanatics", "draftkings")


def _choose(markets: dict[str, dict[str, dict]]) -> tuple[str, dict[str, dict]] | None:
    """One book for the whole card. Fanatics first, then DraftKings, whichever has any fresh line. When both are missing: the BEST AVAILABLE fresh line, not the config order
    (Amyn 2026-12-31). A footer has no side to favour, so the number is the most common one among the fresh books (totals first, else spreads), and the book is the one posting
    it at the best price (the better of its two side prices); a tie goes to the config order. A card never mixes books."""
    books = {b for m in markets.values() for b in m}
    if not books:
        return None
    book = next((b for b in PRIMARY_BOOKS if b in books), None)
    if book is None:
        key = "total" if markets.get("total") else "spread_home"
        rows = markets.get(key) or {}
        if rows:
            counts: dict[float, int] = {}
            for r in rows.values():
                counts[r["line"]] = counts.get(r["line"], 0) + 1
            top = max(counts.values())
            modal = {ln for ln, c in counts.items() if c == top}
            # several equally common numbers: the one nearest the middle of all the fresh numbers
            if len(modal) > 1:
                mid = sorted(r["line"] for r in rows.values())[len(rows) // 2]
                modal = {min(modal, key=lambda ln: abs(ln - mid))}
            cands = [b for b, r in rows.items() if r["line"] in modal]
            book = min(cands, key=lambda b: (-(_dec(rows[b]["price"]) if rows[b].get("price") else 0.0), _rank(b)))
        else:
            book = min(books, key=_rank)
    return book, {k: m[book] for k, m in markets.items() if book in m}


def _board_game(root: Path, sport: str, chip: dict) -> dict | None:
    doc = _read(root / "scenario" / f"slate_board_{sport}.json")
    games = doc.get("games") if isinstance(doc.get("games"), list) else []
    key = str(chip.get("game_key") or "")
    for game in games:
        if key and str(game.get("id")) == key:
            return game
    away, home = _canon(sport, (chip.get("away") or {}).get("name")), _canon(sport, (chip.get("home") or {}).get("name"))
    if not away or not home:
        return None
    def same(chip_name: str, board_name: str) -> bool:
        # the card says "SMU" or "Ole Miss", the board "SMU Mustangs" / "Ole Miss Rebels": equal, or one is the other plus a nickname
        return chip_name == board_name or board_name.startswith(chip_name + " ") or chip_name.startswith(board_name + " ")

    for game in games:
        if same(away, _canon(sport, game.get("away"))) and same(home, _canon(sport, game.get("home"))):
            return game
    return None


def current_line(sport: str, chip: dict, root: Path, now: float) -> dict | None:
    """{'book', 'who', 'spread_home', 'total', 'ml_home', 'ml_away', 'checked_age_s', 'changed_age_s'} from the newest saved lines of ONE bettable book
    (Fanatics, else the next in config order, named), or None when no book was checked within two hours. Only each book's main line (the files carry one per book)."""
    sport = str(sport or "").lower()
    markets: dict[str, dict[str, dict]] = {}
    ml_rows: dict[str, dict] = {}
    if sport in BOARD_SPORTS:
        game = _board_game(Path(root), sport, chip)
        if not game:
            return None
        mk = game.get("markets") or {}
        markets["spread_home"] = _fresh_rows(mk.get("spread") or [], "home_line", now, ("home_price", "away_price"))
        markets["total"] = _fresh_rows(mk.get("total") or [], "line", now, ("over", "under"))
        for r in mk.get("ml") or []:
            if _num(r.get("home")) is not None and _num(r.get("away")) is not None:
                ml_rows[str(r.get("book") or "").lower()] = r
    elif sport in HOOPS_SPORTS:
        doc = _read(Path(root) / "scenario" / f"live_total_lines_{sport}.json")
        pre = (doc.get("pre") or {}).get(str(chip.get("game_key") or "")) or {}
        markets["total"] = _fresh_rows(pre.get("books") or [], "line", now, ("over", "under"))
        # the writer's `spreads` table ({espn id: {"g": {"books": [{book, home_line, at, seen?}]}}}); empty today for men's, absent for women's
        full = ((doc.get("spreads") or {}).get(str(chip.get("game_key") or "")) or {}).get("g") or {}
        markets["spread_home"] = _fresh_rows(full.get("books") or [], "home_line", now, ("home_price", "away_price"))
    else:
        return None
    markets = {k: v for k, v in markets.items() if v}
    picked = _choose(markets)
    if not picked:
        return None
    book, rows = picked
    ml = ml_rows.get(book)
    return {
        "book": book, "who": book_name(book),
        "spread_home": rows["spread_home"]["line"] if "spread_home" in rows else None,
        "total": rows["total"]["line"] if "total" in rows else None,
        "ml_home": _num(ml.get("home")) if ml else None, "ml_away": _num(ml.get("away")) if ml else None,
        "checked_age_s": None if any(r["checked_age_s"] is None for r in rows.values()) else int(max(r["checked_age_s"] for r in rows.values())),
        "changed_age_s": None if any(r["changed_age_s"] is None for r in rows.values()) else int(max(r["changed_age_s"] for r in rows.values())),
    }


def _line_text(v: float) -> str:
    return f"{abs(v):g}"


def _odds_text(v: float) -> str:
    n = int(round(v))
    return f"+{n}" if n > 0 else f"{_MINUS}{abs(n)}"


def _is_line_part(part: str) -> bool:
    """The parts of the old footer that are a book line (spread, o/u, favourite moneyline) -- replaced; goalies, probables and the NFL slot are kept."""
    p = part.strip()
    return p.startswith("o/u ") or p == "PK" or bool(re.match(r"^\S+\s+[\u2212+-]?\d+(\.\d+)?$", p))


def _age_text(age_s: float | None) -> str:
    if age_s is None:
        return ""
    m = int(age_s // 60)
    return "checked just now" if m < 1 else f"checked {m} min ago"


def restate_footer(sport: str, chip: dict, line: dict | None) -> str | None:
    """The footer with its book-line parts replaced by the current line (or 'no current line'). Parts that are not a line are kept."""
    keep = [p.strip() for p in str(chip.get("footer") or "").split("\u00b7") if p.strip() and not _is_line_part(p)]
    away, home = str((chip.get("away") or {}).get("abbr") or "AWY"), str((chip.get("home") or {}).get("abbr") or "HOM")
    # THE ODDS ARE ONE LINE; goalies, probables and the NFL slot go on their own line under it (joined by a newline, which the rail draws as a line break)
    parts: list[str] = []
    note = " \u00b7 ".join(keep)
    def done() -> str:
        odds = " \u00b7 ".join(parts)
        return f"{odds}\n{note}" if note else odds
    if not line:
        parts.append("no current line")
        return done()
    sp, tot = line.get("spread_home"), line.get("total")
    if sport == "nhl":
        mh, ma = line.get("ml_home"), line.get("ml_away")
        if mh is not None and ma is not None:
            parts.append(f"{home} {_odds_text(mh)}" if mh <= ma else f"{away} {_odds_text(ma)}")
    elif sp is not None:
        parts.append("PK" if sp == 0 else (f"{home} {_MINUS}{_line_text(sp)}" if sp < 0 else f"{away} {_MINUS}{_line_text(sp)}"))
    if tot is not None:
        parts.append(f"o/u {tot:g}")
    if line.get("checked_age_s") is not None:
        parts.append(f"{line['who']}, {_age_text(line.get('checked_age_s'))}")
    else:  # only the last change is on file: say that, not "checked"
        ch = line.get("changed_age_s")
        parts.append(f"{line['who']}, last moved {int((ch or 0) // 60)} min ago" if ch is not None and ch < 5400 else f"{line['who']}, last moved {round((ch or 0) / 3600, 1):g} h ago")
    return done()


def attach_current_lines(chips: list, root: Path, now: float | None = None) -> int:
    """Rewrite each PREGAME chip's `footer` from the newest saved lines and add `line_now`. Returns how many chips were restated. Never raises."""
    import time

    now = time.time() if now is None else now
    n = 0
    for chip in chips or []:
        if not isinstance(chip, dict) or chip.get("state") != "pregame":
            continue
        sport = str(chip.get("sport") or "").lower()
        if sport not in SPORTS:
            continue
        try:
            line = current_line(sport, chip, root, now)
        except Exception:  # noqa: BLE001 -- never show the old average on a failure: say there is no current line
            line = None
        chip["line_now"] = line
        chip["footer"] = restate_footer(sport, chip, line)
        n += 1
    return n
