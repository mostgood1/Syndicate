"""Ask's opening list of today's games for one league (men's college first; women's and NBA join by adding a SLATES entry). Display only, web-safe: reads two small
files the writers keep fresh, no network, no model. Live games first (score, clock, the FANATICS full-game total with its age, one tap = the same answer as typing the
teams); games not started show the tip time and the Fanatics pregame total, marked NOT LIVE, with no bet call. Fanatics is the primary book: when it has no total the row
says so plainly and any other book is labelled as another book, never as Fanatics."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

# league -> files under <data root>/scenario and the flags the talk engine reads off a game
SLATES = {
    "ncaamb": {"title": "Men's college basketball", "box": "live_box_ncaab.json", "lines": "live_total_lines_ncaab.json", "periods": 2},
}
LINE_MAX_AGE_S = 300.0          # a live quote older than this is not shown as a live total
PRE_MAX_AGE_S = 6 * 3600.0      # a pregame quote older than this is "old", still shown with its age
MAX_ROWS = 150


def _load(root, name):
    try:
        return json.loads((Path(root) / "scenario" / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def _fan(books):
    return next((b for b in books or [] if "fanatic" in str(b.get("book") or "").lower() and b.get("line") is not None), None)


def _pick(books):
    """Fanatics' row if it has one; else the first other book, flagged so the page never calls it Fanatics."""
    f = _fan(books)
    if f:
        return f, True
    o = next((b for b in books or [] if b.get("line") is not None), None)
    return o, False


def _quote(row, is_fan, now, max_age):
    if not row:
        return None
    at = _ts(row.get("at"))
    age = round(now - at) if at is not None else None
    if age is not None and age > max_age:
        return {"fanatics": is_fan, "stale": True, "age_s": age, "book": row.get("book")}
    return {"fanatics": is_fan, "book": row.get("book"), "line": row.get("line"), "over": row.get("over"), "under": row.get("under"), "age_s": age, "stale": False}


def clock_label(g, periods=2):
    p = int(g.get("period") or 1)
    c = float(g.get("clock_seconds") or 0)
    per = ("1st half" if p == 1 else "2nd half") if p <= periods else f"OT{p - periods}"
    return f"{per} {int(c // 60)}:{int(c % 60):02d}"


def build(league: str, root, now: float | None = None) -> dict:
    cfg = SLATES.get(league)
    if not cfg:
        return {"league": league, "available": False, "games": []}
    now = time.time() if now is None else now
    box, lines = _load(root, cfg["box"]), _load(root, cfg["lines"])
    out = []
    for eid, g in (box.get("games") or {}).items():
        if g.get("state") != "in" or g.get("final"):
            continue
        books = (((lines.get("games") or {}).get(eid) or {}).get("g") or {}).get("books") or []
        row, is_fan = _pick([b for b in books if b.get("live", True)])
        out.append({"id": eid, "status": "live", "away": g.get("away"), "home": g.get("home"), "away_pts": g.get("away_pts"), "home_pts": g.get("home_pts"),
                    "clock": clock_label(g, cfg["periods"]), "quote": _quote(row, is_fan, now, LINE_MAX_AGE_S),
                    "turn": f"{g.get('away')} {g.get('home')} what is the total"})
    out.sort(key=lambda r: r["clock"])
    live_ids = {r["id"] for r in out}
    pre = []
    for u in box.get("upcoming") or []:
        if str(u.get("id")) in live_ids:
            continue
        tip = _ts(u.get("start"))
        if tip is not None and tip <= now:
            continue                     # past its tip time: the live box will carry it as soon as ESPN flips it
        books = (((lines.get("pre") or {}).get(str(u.get("id")))) or {}).get("books") or []
        row, is_fan = _pick(books)
        pre.append({"id": str(u.get("id")), "status": "pre", "away": u.get("away"), "home": u.get("home"), "tip": u.get("start"), "tip_ts": tip,
                    "quote": _quote(row, is_fan, now, PRE_MAX_AGE_S), "turn": None})
    pre.sort(key=lambda r: (r["tip_ts"] is None, r["tip_ts"] or 0))
    games = (out + pre)[:MAX_ROWS]
    return {"league": league, "title": cfg["title"], "available": True, "updated": box.get("updated"), "live": len(out), "games": games}
