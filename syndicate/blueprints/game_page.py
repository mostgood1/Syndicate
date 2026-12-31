"""The single game page (display only, off unless `SYNDICATE_GAME_PAGE=on`; see `syndicate/features/shared/game_page.py`). Reads files the workers wrote; computes nothing heavy."""
from __future__ import annotations

from flask import Blueprint, abort, jsonify, render_template

from syndicate.features.shared import game_page as gp
from syndicate.features.shared.team_logos import logo_url

game_page_bp = Blueprint("syndicate_game_page", __name__)


def _projections(sport: str, game: dict) -> dict:
    """OUR projection from the loaders the rail and the NBA page share (`game_page.shared_projection`); {} when there is none."""
    from syndicate.features.shared.timezone import central_today_iso

    return gp.shared_projection(sport, game.get("home"), game.get("away"), game.get("start"), central_today_iso())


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
