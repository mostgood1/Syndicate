"""College totals bets the person SAVES from Ask's game card, on an explicit tap, into Ask's own ledger (`ask_ledger.json`, rows `ask:<ref>`, record only). Lane scenario-engine, 2026-12-30.

One row per bet (the same game, segment, side, line and price saved twice is one row). Each row keeps the market, side, line, price, stake, book, the game and when it was saved. A full-game
total is graded from the final box score when the game is final (under wins below the line, pushes on it); a first-half total is NOT graded yet (the box keeps no first-half score) and says
so. Nothing here places, sizes, holds or exits a bet, and nothing reads these rows to do so (see the reader audit in `ask_bets`). Off unless `scenario/ask_log_bets.json` {"on": true}."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.shared import ask_bets as AB

SEGS = {"g": "Full game", "h1": "1st half"}


def _box(root) -> dict:
    try:
        return json.loads((Path(root) / "scenario" / "live_box_ncaab.json").read_text(encoding="utf-8")).get("games") or {}
    except (OSError, ValueError):
        return {}


def _any_game(root, eid: str, away=None, home=None):
    """The game a bet is for: men's box, women's box, then a final on file, then the names the person's screen sent. A bet already placed never depends on the game still being listed or on any line of ours."""
    for name in ("live_box_ncaab.json", "live_box_wncaab.json"):
        try:
            g = (json.loads((Path(root) / "scenario" / name).read_text(encoding="utf-8")).get("games") or {}).get(eid)
        except (OSError, ValueError):
            g = None
        if g:
            return g
    f = _finals(root).get(eid)
    if f and f.get("away") and f.get("home"):
        return f
    if away and home:
        return {"away": str(away)[:60], "home": str(home)[:60]}
    return None


def save(root, *, eid: str, seg: str, side: str, line, price, stake, book, ledger_path=None, now: float | None = None, away=None, home=None, boosted=False) -> dict:
    """Write one college total bet. Raises ValueError (message shown to the person) when it cannot."""
    if not AB.enabled(root):
        raise ValueError("saving bets is off")
    g = _any_game(root, str(eid), away, home)
    if not g:
        raise ValueError("that game is not on the live list any more")
    seg = seg if seg in SEGS else "g"
    side = "over" if side == "over" else "under"
    try:
        line = float(line)
    except (TypeError, ValueError):
        raise ValueError("the line must be a number") from None
    ref = AB.bet_ref("ncaab", eid, seg, side, f"{line:g}", price)
    typed = str(book or "").strip()[:60]
    key = re.sub(r"[^a-z0-9]", "", typed.lower()) or "other"
    book_key = key if key in AB.BOOKS else "other"          # any sportsbook can be typed: one we do not list is saved as 'other' with the name kept
    sel = f"{side.title()} {line:g} {g.get('away')} @ {g.get('home')} ({SEGS[seg]})"
    t = time.time() if now is None else now
    date = game_date_central(g, t)
    row = AB.record_placed_ask(sport="ncaab", market="total" if seg == "g" else "total_h1", selection=sel, price=price, stake=stake, book=book_key, boosted=bool(boosted), ref=ref,
                               game_key=f"ncaab|{date}|{eid}", game_date=date, ledger_path=ledger_path, now=datetime.fromtimestamp(t, timezone.utc),
                               extra={"college": True, "event_id": str(eid), "segment": seg, "side": side, "line": line, "book_name": typed or None, "home": g.get("home"), "away": g.get("away"),
                                      "grading": "from the final box score" if seg == "g" else "not graded yet (first-half scores are not kept)"})
    return {"ref": ref, "selection": sel, "id": row.get("id") if isinstance(row, dict) else AB.ASK_ID_PREFIX + ref}


def grade_total(side: str, line: float, final_total: float) -> str:
    return ("won" if final_total < line else "push" if final_total == line else "lost") if side == "under" else ("won" if final_total > line else "push" if final_total == line else "lost")


def game_date_central(g: dict, saved_at: float) -> str:
    """The game's own date in Central: from its start time when the game record carries one (box or final), else the Central date of the moment the bet is saved. Never the UTC date, which
    reads 12-31 for a 12-30 game saved after 6 PM Central."""
    d = _chicago_date((g or {}).get("start"))
    if d:
        return d
    from zoneinfo import ZoneInfo
    return datetime.fromtimestamp(saved_at, ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")


def _chicago_date(start):
    """The game's date in Chicago from ESPN's start time (the saved game_date is the day the bet was saved, in UTC, so a late game reads as the next day)."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.fromisoformat(str(start).replace("Z", "+00:00")).astimezone(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    except (TypeError, ValueError, ImportError):
        return None


def _finals(root) -> dict:
    try:
        return json.loads((Path(root) / "scenario" / "ask_finals.json").read_text(encoding="utf-8")).get("games") or {}
    except (OSError, ValueError):
        return {}


def profit_at(price, stake, result: str):
    """Profit at the saved price for a settled bet (None while open or not confirmed): a win pays stake*100/|price| on a minus price, stake*price/100 on a plus price."""
    if result in ("push", "void"):
        return 0.0
    if result == "lost":
        return -round(float(stake or 0), 2)
    if result != "won" or price is None or not stake:
        return None
    p = float(price)
    return round(float(stake) * (100.0 / abs(p) if p < 0 else p / 100.0), 2)


def _final_for(snap: dict, finals: dict, box: dict):
    """(away, home, away_pts, home_pts, h1_away, h1_home, source) from a final that matches the saved game by id AND both team names, or None."""
    eid = str(snap.get("event_id"))
    f = finals.get(eid)
    if f and f.get("final") and f.get("away") == snap.get("away") and f.get("home") == snap.get("home"):
        return f["away"], f["home"], f.get("away_pts"), f.get("home_pts"), f.get("h1_away"), f.get("h1_home"), "ESPN final", f.get("start")
    g = box.get(eid)
    if g and (g.get("final") or g.get("state") == "post") and g.get("away") == snap.get("away") and g.get("home") == snap.get("home"):
        return g["away"], g["home"], g.get("away_pts"), g.get("home_pts"), None, None, "live box", None
    return None


def listing(root, ledger_path=None, limit: int = 40, now: float | None = None) -> list[dict]:
    """The saved college bets, newest first, each settled when a final is on file: result (won, lost, push, open, or not confirmed when the game date has passed and no final matches the
    saved game by id and team names), final_score, graded total, profit at the saved price and game date. Full-game totals from the final score; first-half totals from the first-half
    line score. Never guessed: no matching final means 'open' (game not over yet) or 'not confirmed'."""
    from syndicate.features import prediction_ledger as pl

    box, finals = _box(root), _finals(root)
    from syndicate.features.scenario import placed as PL
    manual = PL.manual_results(root)
    from zoneinfo import ZoneInfo
    today = datetime.fromtimestamp(time.time() if now is None else now, ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    rows = []
    for r in pl.load_all_predictions(ledger_path=AB.ask_ledger_path(ledger_path)):
        snap = r.get("features_snapshot") or {}
        if snap.get("source") != "ask" or not (snap.get("college") or snap.get("placed_api")):      # college saves, and every sport's 'I placed a bet' rows (placed.py)
            continue
        seg = "h1" if snap.get("segment") == "h1" else "g"
        fin = _final_for(snap, finals, box)
        result, score, total, src, played = "open", None, None, None, snap.get("game_date")
        if fin:
            away, home, ap, hp, h1a, h1h, src, start = fin
            played = _chicago_date(start) or played
            score = f"{away} {ap}, {home} {hp}"
            if seg == "g" and ap is not None and hp is not None:
                total = float(ap) + float(hp)
            elif seg == "h1" and h1a is not None and h1h is not None:
                total = float(h1a) + float(h1h)
            if total is not None:
                result = grade_total(snap.get("side"), float(snap.get("line")), total)
            else:
                result = "not confirmed"
        elif not snap.get("college"):
            result = "open" if str(snap.get("game_date") or today) >= today else "not graded yet"      # other sports have no finals source yet
        elif str(snap.get("game_date") or today) < today:
            result = "not confirmed"
        if snap.get("manual_grade") or result in ("open", "not graded yet"):
            ov = manual.get(r.get("id"))
            if ov and ov.get("result") in ("won", "lost", "push", "void"):
                result, src = ov["result"], "marked by you"
        rows.append({"id": r.get("id"), "selection": r.get("selection"), "odds": r.get("odds"), "stake": r.get("stake"), "book": snap.get("book"), "book_name": snap.get("book_name") or snap.get("book"), "boosted": bool(snap.get("boosted")), "saved_at": snap.get("placed_at"),
                     "segment": seg, "side": snap.get("side"), "line": snap.get("line"), "event_id": snap.get("event_id"), "away": snap.get("away"), "home": snap.get("home"),
                     "game_date": played, "result": result, "final_score": score, "graded_total": total, "profit": profit_at(r.get("odds"), r.get("stake"), result),
                     "final_source": src, "sport": r.get("sport"), "league": snap.get("league"), "college": bool(snap.get("college")), "grading": snap.get("grading"), "backdated": bool(snap.get("backdated")), "manual": bool(snap.get("manual_grade"))})
    rows.sort(key=lambda x: str(x["saved_at"]), reverse=True)
    return rows[:limit]


# What saving can do today, for the page to turn its form on (read by /api/ask/college_bets): a bet already placed is saved from the typed game, side, number, price, stake and book, with no line of ours needed.
CAPABILITIES = {"save_any_game": True, "womens": True, "finished_games": True, "boosted": True, "any_book": True}
