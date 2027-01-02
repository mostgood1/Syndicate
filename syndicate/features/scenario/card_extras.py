"""Extras attached to the Ask cards (display only, additive): the team-trends file's facts for the game, and the game page's own facts for the same game.

`attach(card, league, root, eid)` only ever ADDS keys to a card that is already available, and it never raises: a missing, stale or broken file, or any failure in the
game page builder, leaves the card exactly as it was. It reads files the workers wrote (web does no heavy computation); nothing here is computed from a feed.

  card["trends"] = {"built_ok", "built_at", "home": teams[id], "away": teams[id], "today": the game's entry}   from data/scenario/team_trends/team_trends_<sport>.json
  card["page"]   = {"ours", "gap_note", "avail", "shape"}   from `game_page.build`, the function the game page uses, so the two pages cannot disagree
"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any

# card league -> (team_trends file sport, board-file sport that holds the ESPN team ids, game-page sport or None); college basketball has game pages too (ncaab, wncaab)
LEAGUES = {
    "nba": ("nba", "nba", "nba"), "nbalive": ("nba", "nba", "nba"),
    "nhl": ("nhl", "nhl", "nhl"), "nhllive": ("nhl", "nhl", "nhl"),
    "nfl": ("nfl", "nfl", "nfl"),
    "ncaaf": ("ncaaf", "ncaaf", "ncaaf"), "ncaaflive": ("ncaaf", "ncaaf", "ncaaf"),
    "soccer": ("soccer", "soccer", "soccer"),
    "ncaamb": ("ncaab_men", "ncaab", "ncaab"), "ncaaw": ("ncaab_women", "wncaab", "wncaab"),
}
_CACHE: dict[str, tuple[float, Any]] = {}


def _read(path: Path) -> Any:
    """A JSON file, cached by modification time; None when it is missing or broken."""
    try:
        mt = path.stat().st_mtime
        hit = _CACHE.get(str(path))
        if hit and hit[0] == mt:
            return hit[1]
        doc = json.loads(path.read_text(encoding="utf-8"))
        _CACHE[str(path)] = (mt, doc)
        return doc
    except (OSError, ValueError):
        return None


def _ids(root: Any, board_sport: str, eid: str) -> tuple[str, str] | None:
    doc = _read(Path(root) / "scenario" / f"slate_board_{board_sport}.json") or {}
    row = next((g for g in doc.get("games") or [] if str(g.get("id")) == str(eid)), None)
    if not row or not row.get("home_id") or not row.get("away_id"):
        return None
    return str(row["home_id"]), str(row["away_id"])


def trends(root: Any, league: str, eid: str) -> dict[str, Any] | None:
    spec = LEAGUES.get(league)
    if not spec:
        return None
    doc = _read(Path(root) / "scenario" / "team_trends" / f"team_trends_{spec[0]}.json")
    ids = _ids(root, spec[1], eid)
    if not isinstance(doc, dict) or not ids:
        return None
    teams = doc.get("teams") or {}
    home, away = teams.get(ids[0]), teams.get(ids[1])
    today = next((t for t in doc.get("today") or [] if str(t.get("espn_event_id")) == str(eid)), None)
    if not (home or away or today):
        return None
    return {"sport": doc.get("sport"), "built_ok": bool(doc.get("built_ok")), "built_at": doc.get("built_at"), "home": home, "away": away, "today": today}


_PAGE_TTL_S = 20.0          # the card routes are polled every 15 s on a live game; the game page's builder runs at most about that often per game
_WAIT_S = 1.0               # a card request never waits longer than this for the builder; a slower build finishes in the background and the next poll reads it from the cache
_PAGE: dict[tuple[str, str, str], tuple[float, Any]] = {}
_FLIGHT: dict[tuple[str, str, str], Future] = {}      # one build per game at a time: a second request for the same game waits on the first one's result
_LOCK = threading.Lock()
_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="card-extras")


def _build_and_store(key: tuple[str, str, str], root: Any, league: str, eid: str, now: float) -> Any:
    try:
        val = _page_facts(root, league, eid, now)
        with _LOCK:
            if len(_PAGE) > 200:
                _PAGE.clear()
            _PAGE[key] = (now, val)
        return val
    finally:
        with _LOCK:
            _FLIGHT.pop(key, None)


def page_facts(root: Any, league: str, eid: str, now: float, wait_s: float | None = None) -> dict[str, Any] | None:
    """`_page_facts`, cached for 20 seconds per game (the result, and a None, both). Built once at a time per game, and waited on for at most about a second:
    if the build is slower, this returns the last cached value (or None) and the build fills the cache for the next poll."""
    key = (str(root), league, str(eid))
    hit = _PAGE.get(key)
    if hit and 0 <= now - hit[0] < _PAGE_TTL_S:
        return hit[1]
    with _LOCK:
        fut = _FLIGHT.get(key)
        if fut is None:
            fut = _POOL.submit(_build_and_store, key, root, league, eid, now)
            _FLIGHT[key] = fut
    try:
        return fut.result(timeout=_WAIT_S if wait_s is None else wait_s)
    except FutureTimeout:
        return hit[1] if hit else None


def _page_facts(root: Any, league: str, eid: str, now: float) -> dict[str, Any] | None:
    """Our number, the gap note, who is out and (football) the game shape, from the game page's own shared builder (the same call the page route makes, so the two cannot disagree).
    That call may build the rail's chip projection, which is why `page_facts` bounds the wait."""
    spec = LEAGUES.get(league)
    if not spec or not spec[2]:
        return None
    from syndicate.features.shared import game_page as gp

    page, _chip = gp.build_with_numbers(spec[2], eid, root, now=now)
    if not page.get("available"):
        return None
    out: dict[str, Any] = {"ours": page.get("ours"), "gap_note": page.get("gap_note"), "avail": page.get("avail")}
    shape = ((page.get("college") or {}).get("shape"))
    if shape:
        out["shape"] = shape
    return out


def attach(card: dict[str, Any], league: str, root: Any, eid: str, now: float | None = None) -> dict[str, Any]:
    """Add `trends` and `page` to an available card. Never raises; a failure leaves the card untouched."""
    if not isinstance(card, dict) or not card.get("available"):
        return card
    now = time.time() if now is None else now
    for key, fn in (("trends", lambda: trends(root, league, eid)), ("page", lambda: page_facts(root, league, eid, now))):
        try:
            val = fn()
            if val:
                card[key] = val
        except Exception as exc:  # noqa: BLE001 -- an extra must never break the card
            print(f"CARD_EXTRAS_{key.upper()}_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)
    return card
