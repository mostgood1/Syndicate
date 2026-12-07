"""Bet slip page and API (lane `bet-slip`): "place this bet" at DraftKings and Fanatics.

WEB-SAFE. Both routes only read the files refresh-worker's book-grid build writes (`bet_slip.record_round`) and the
nightly grader's `record.json`. No simulation, no grid build, no fallback computation: with nothing on disk the page
says "No bet right now". With `SYNDICATE_BET_SLIP` absent or off the API answers `{"enabled": false}` and the page
says the slip is switched off.
"""
from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, jsonify, render_template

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
        payload = read_slip(_slate_dates())
    except Exception as exc:  # never a 500 for a display: say what failed
        payload = {"enabled": True, "error": f"{type(exc).__name__}: {exc}"[:200], "picks": [], "no_bet": True}
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response


@bet_slip_bp.get("/bet-slip")
def bet_slip_page():
    from syndicate.features.shared.bet_slip import bet_slip_enabled

    response = render_template("bet_slip.html", enabled=bet_slip_enabled())
    return response, 200, {"Cache-Control": "no-store"}
