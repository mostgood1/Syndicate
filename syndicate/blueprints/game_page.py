"""The single game page (display only, off unless `SYNDICATE_GAME_PAGE=on`; see `syndicate/features/shared/game_page.py`). Reads files the workers wrote; computes nothing heavy."""
from __future__ import annotations

from flask import Blueprint, abort, jsonify, render_template

from syndicate.features.shared import game_page as gp
from syndicate.features.shared.team_logos import logo_url

game_page_bp = Blueprint("syndicate_game_page", __name__)


def _projections(sport: str, game: dict) -> dict:
    """{market: projection} for this game from the book-grid artifact's game rows (best effort; {} when the artifact or the game is not there)."""
    try:
        from syndicate.features.shared.book_grid_artifact import read_book_grid_artifact
        from syndicate.features.shared.timezone import central_today_iso
        from datetime import date, timedelta

        today = date.fromisoformat(central_today_iso())
        away, home = gp._norm(game.get("away")), gp._norm(game.get("home"))
        for d in (today, today + timedelta(days=1), today - timedelta(days=1)):
            art = read_book_grid_artifact(sport, d.isoformat()) or {}
            out: dict = {}
            for r in art.get("rows") or []:
                if r.get("kind") != "game" or not isinstance(r.get("projection"), dict):
                    continue
                if gp._norm(r.get("home_team")) == home and gp._norm(r.get("away_team")) == away:
                    out.setdefault(str(r.get("market")), r["projection"])
            if out:
                return out
    except Exception as exc:  # noqa: BLE001 -- the projection is an extra: the page serves without it
        print(f"GAME_PAGE_PROJECTION_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)
    return {}


def _page(sport: str, eid: str) -> dict:
    if not gp.enabled():
        abort(404)
    from syndicate.features.shared.refresh_state_store import data_root

    probe = gp.build(sport, eid, data_root())
    if probe.get("available"):
        proj = _projections(sport, probe)
        if proj:
            probe = gp.build(sport, eid, data_root(), projections=proj)
        probe["away_logo"] = logo_url(sport, probe["away"])
        probe["home_logo"] = logo_url(sport, probe["home"])
    return probe


@game_page_bp.get("/game/<sport>/<eid>")
def game_page(sport: str, eid: str):
    page = _page(sport, eid)
    return render_template("game_page.html", g=page, sport=sport), (200 if page.get("available") else 404)


@game_page_bp.get("/api/game-page/<sport>/<eid>")
def game_page_api(sport: str, eid: str):
    page = _page(sport, eid)
    return jsonify(page), (200 if page.get("available") else 404)
