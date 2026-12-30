"""College totals bets the person SAVES from Ask's game card, on an explicit tap, into Ask's own ledger (`ask_ledger.json`, rows `ask:<ref>`, record only). Lane scenario-engine, 2026-12-30.

One row per bet (the same game, segment, side, line and price saved twice is one row). Each row keeps the market, side, line, price, stake, book, the game and when it was saved. A full-game
total is graded from the final box score when the game is final (under wins below the line, pushes on it); a first-half total is NOT graded yet (the box keeps no first-half score) and says
so. Nothing here places, sizes, holds or exits a bet, and nothing reads these rows to do so (see the reader audit in `ask_bets`). Off unless `scenario/ask_log_bets.json` {"on": true}."""
from __future__ import annotations

import json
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


def save(root, *, eid: str, seg: str, side: str, line, price, stake, book, ledger_path=None, now: float | None = None) -> dict:
    """Write one college total bet. Raises ValueError (message shown to the person) when it cannot."""
    if not AB.enabled(root):
        raise ValueError("saving bets is off")
    g = _box(root).get(str(eid))
    if not g:
        raise ValueError("that game is not on the live list any more")
    seg = seg if seg in SEGS else "g"
    side = "over" if side == "over" else "under"
    try:
        line = float(line)
    except (TypeError, ValueError):
        raise ValueError("the line must be a number") from None
    ref = AB.bet_ref("ncaab", eid, seg, side, f"{line:g}", price)
    sel = f"{side.title()} {line:g} {g.get('away')} @ {g.get('home')} ({SEGS[seg]})"
    t = time.time() if now is None else now
    date = datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d")
    row = AB.record_placed_ask(sport="ncaab", market="total" if seg == "g" else "total_h1", selection=sel, price=price, stake=stake, book=book, ref=ref,
                               game_key=f"ncaab|{date}|{eid}", game_date=date, ledger_path=ledger_path, now=datetime.fromtimestamp(t, timezone.utc),
                               extra={"college": True, "event_id": str(eid), "segment": seg, "side": side, "line": line, "home": g.get("home"), "away": g.get("away"),
                                      "grading": "from the final box score" if seg == "g" else "not graded yet (first-half scores are not kept)"})
    return {"ref": ref, "selection": sel, "id": row.get("id") if isinstance(row, dict) else AB.ASK_ID_PREFIX + ref}


def grade_total(side: str, line: float, final_total: float) -> str:
    return ("won" if final_total < line else "push" if final_total == line else "lost") if side == "under" else ("won" if final_total > line else "push" if final_total == line else "lost")


def listing(root, ledger_path=None, limit: int = 40) -> list[dict]:
    """The saved college bets, newest first, each with its result when it can be graded: full-game totals once the box shows the game final, else 'open' or 'not graded yet'."""
    from syndicate.features import prediction_ledger as pl

    box = _box(root)
    rows = []
    for r in pl.load_all_predictions(ledger_path=AB.ask_ledger_path(ledger_path)):
        snap = r.get("features_snapshot") or {}
        if snap.get("source") != "ask" or not snap.get("college"):
            continue
        g = box.get(str(snap.get("event_id")))
        if snap.get("segment") == "h1":
            result = "not graded yet"
        elif g and (g.get("final") or g.get("state") == "post"):
            result = grade_total(snap.get("side"), float(snap.get("line")), float(g.get("home_pts") or 0) + float(g.get("away_pts") or 0))
        else:
            result = "open"
        rows.append({"selection": r.get("selection"), "odds": r.get("odds"), "stake": r.get("stake"), "book": snap.get("book"), "saved_at": snap.get("placed_at"), "result": result})
    rows.sort(key=lambda x: str(x["saved_at"]), reverse=True)
    return rows[:limit]
