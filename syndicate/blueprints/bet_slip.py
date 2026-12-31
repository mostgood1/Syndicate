"""Bet slip page and API (lane `bet-slip`): "place this bet" at DraftKings and Fanatics.

WEB-SAFE. Both routes only read the files refresh-worker's book-grid build writes (`bet_slip.record_round`) and the
nightly grader's `record.json`. No simulation, no grid build, no fallback computation: with nothing on disk the page
says "No bet right now". With `SYNDICATE_BET_SLIP` absent or off the API answers `{"enabled": false}` and the page
says the slip is switched off.
"""
from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, jsonify, render_template, request

bet_slip_bp = Blueprint("bet_slip", __name__)


def _slate_dates() -> list[str]:
    from syndicate.features.shared.timezone import central_today_iso

    today = central_today_iso()
    # Late games run past midnight Central on the previous slate's date.
    return [today, (date.fromisoformat(today) - timedelta(days=1)).isoformat()]


@bet_slip_bp.get("/api/bet-slip")
def bet_slip_api():
    from syndicate.features.shared.bet_slip import read_slip

    try:
        from syndicate.features.shared.rail_held_rules import hide_held_picks

        payload = hide_held_picks(read_slip(_slate_dates()))  # held rules: hidden here only; the worker still logs and grades them
    except Exception as exc:  # never a 500 for a display: say what failed
        payload = {"enabled": True, "error": f"{type(exc).__name__}: {exc}"[:200], "picks": [], "no_bet": True}
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response


@bet_slip_bp.post("/api/bet-slip/placed")
def bet_slip_placed():
    """"I placed this": Amyn's real price and stake for one slip pick, into the manual-portfolio ledger (the store
    /portfolio reads) as `slip:<pick_id>`. Re-derived from the logged pick; the client sends only the id, the price,
    the stake and the book. Off (`SYNDICATE_BET_SLIP_PLACED` absent) -> 404. A small append, like /api/portfolio/bets."""
    from syndicate.features.shared import bet_slip as bs

    if not (bs.bet_slip_enabled() and bs.placed_enabled()):
        return jsonify({"ok": False, "error": "placing from the slip is switched off"}), 404
    body = request.get_json(silent=True) or {}
    pick_id = str(body.get("pick_id") or "")[:400]
    try:
        if body.get("undo"):
            ok = bs.undo_placed(pick_id)
            return jsonify({"ok": ok, **({} if ok else {"error": "nothing to undo (or older than 10 minutes)"})}), (
                200 if ok else 409)
        rec = bs.record_placed(pick_id, price=body.get("price"), stake_dollars=body.get("stake_dollars"),
                               book=body.get("book"), portfolio_id=body.get("portfolio_id") or None)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "id": rec.get("id"), "odds": rec.get("odds"), "stake": rec.get("stake")}), 200


def _watch_label_enabled() -> bool:
    """Display only. ON unless SYNDICATE_BET_SLIP_WATCH_LABEL is 0/off/false/no: adds the rail's 'Watch' line to college totals picks.
    It never hides a pick or changes a stake, price or grade."""
    import os

    return str(os.environ.get("SYNDICATE_BET_SLIP_WATCH_LABEL") or "").strip().lower() not in {"0", "off", "false", "no"}


@bet_slip_bp.get("/bet-slip")
def bet_slip_page():
    from syndicate.features.shared.bet_slip import bet_slip_enabled

    response = render_template("bet_slip.html", enabled=bet_slip_enabled(), watch_label=_watch_label_enabled())
    return response, 200, {"Cache-Control": "no-store"}
