"""Most Likely page and API: the props and game lines most likely to hit, ranked by chance and not by EV.

WEB-SAFE and display only (betting change: no). Reads the bounded book-grid artifacts the worker already writes, one sport at a time,
through `syndicate.features.shared.most_likely`; no simulation. On by default; `SYNDICATE_MOST_LIKELY=off` switches it off.
"""
from __future__ import annotations

import os
from datetime import date, timedelta

from flask import Blueprint, jsonify, render_template, request

most_likely_bp = Blueprint("most_likely", __name__)


def _enabled() -> bool:
    return os.environ.get("SYNDICATE_MOST_LIKELY", "on").strip().lower() not in ("off", "0", "false", "no")


def _dates() -> list[str]:
    from syndicate.features.shared.timezone import central_today_iso

    today = central_today_iso()
    d = date.fromisoformat(today)
    return [today, (d + timedelta(days=1)).isoformat()]


def _prob(name: str, default: float) -> float:
    try:
        value = float(request.args.get(name, default))
    except (TypeError, ValueError):
        return default
    value = value / 100 if value > 1 else value  # 65 and 0.65 both mean 65%
    return min(max(value, 0.0), 1.0)


@most_likely_bp.get("/api/most-likely")
def most_likely_api():
    if not _enabled():
        return jsonify({"enabled": False, "picks": []})
    from syndicate.features.shared import most_likely as ml

    raw = (request.args.get("sports") or request.args.get("sport") or "all").strip().lower()
    sports = None if raw in ("all", "") else [x for x in raw.split(",") if x in ml.SPORTS]
    games = [g for g in (request.args.get("games") or "").split(",") if g] or None
    phase = "live" if request.args.get("phase") == "live" else "pregame"
    try:
        legs = int(request.args.get("legs")) if request.args.get("legs") else None
    except ValueError:
        legs = None
    kind = request.args.get("kind", "all") if request.args.get("kind") in ("game", "prop") else "all"
    books = "dk_fanatics" if request.args.get("books") == "dk_fanatics" else "any"
    try:
        limit = int(request.args.get("limit", 150))
    except ValueError:
        limit = 150
    try:
        payload = ml.most_likely(sports=sports, dates=_dates(), min_prob=_prob("min_prob", ml.DEFAULT_MIN_PROB), games=games, legs=legs, phase=phase,
                                 max_prob=_prob("max_prob", ml.DEFAULT_MAX_PROB), kind=kind, books=books, limit=limit,
                                 alt=request.args.get("alt") in ("1", "on", "true"))
    except Exception as exc:  # a display never 500s: say what failed
        payload = {"enabled": True, "error": f"{type(exc).__name__}: {exc}"[:200], "picks": []}
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response


@most_likely_bp.get("/parlay-builder")
@most_likely_bp.get("/most-likely")
def most_likely_page():
    from syndicate.features.shared import most_likely as ml

    html = render_template("most_likely.html", enabled=_enabled(), sports=ml.SPORTS,
                           default_min=int(ml.DEFAULT_MIN_PROB * 100), default_max=int(ml.DEFAULT_MAX_PROB * 100))
    return html, 200, {"Cache-Control": "no-store"}


@most_likely_bp.post("/api/most-likely/placed")
def most_likely_placed():
    """"I placed this": records the ticket in its own folder so the result counts in the record. Display-side logging only."""
    if not _enabled():
        return jsonify({"ok": False, "error": "off"}), 404
    from syndicate.features.shared import most_likely as ml

    body = request.get_json(silent=True) or {}
    res = ml.log_placed(body if isinstance(body, dict) else {})
    return jsonify(res), (200 if res.get("ok") else 400)
