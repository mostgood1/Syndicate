"""The single game page (display only, off unless `SYNDICATE_GAME_PAGE=on`; see `syndicate/features/shared/game_page.py`). Reads files the workers wrote; computes nothing heavy."""
from __future__ import annotations

from flask import Blueprint, abort, jsonify, render_template

from syndicate.features.shared import game_page as gp
from syndicate.features.shared.team_logos import logo_url

game_page_bp = Blueprint("syndicate_game_page", __name__)


def _live_grid(page: dict) -> list:
    """The live lines for this game from the rail's own rows (`live_rail_rows`): ours, the book and its name, and the age. [] when the rail has none."""
    try:
        from syndicate.features.shared.live_grid_rows import live_grid_rows
        from syndicate.features.shared.live_rail_rows import live_rail_payload
        from syndicate.features.shared.timezone import central_today_iso

        if not page.get("odds_event"):
            return []
        return live_grid_rows(live_rail_payload(central_today_iso()).get("rows") or [], {"event_id": page["odds_event"]})
    except Exception as exc:  # noqa: BLE001 -- an extra
        print(f"GAME_PAGE_LIVE_GRID_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)
        return []


@game_page_bp.route("/api/game-page/status")
def game_page_status():
    """Whether the page is switched on, for the links that point at it (always 200, never 404; reveals nothing else)."""
    from syndicate.features.shared.refresh_state_store import data_root

    root = data_root()
    on = bool(gp.switched_on(root))
    return jsonify({"on": on, "games": gp.available_ids(root)} if on else {"on": False})


@game_page_bp.post("/api/game-page/resolve")
def game_page_resolve():
    """For surfaces whose game ids are not ESPN's: {"items": [{"k", "sport", "away", "home", "start"}]} -> {"ids": {k: page id or null}}. Off = empty. Reads only the saved board files."""
    from flask import request

    from syndicate.features.shared.refresh_state_store import data_root

    root = data_root()
    if not gp.switched_on(root):
        return jsonify({"ids": {}})
    body = request.get_json(silent=True) or {}
    cache: dict = {}
    ids = {}
    for it in (body.get("items") or [])[:200]:
        if not isinstance(it, dict) or it.get("sport") not in gp.SPORTS:
            continue
        sp = it["sport"]
        if sp not in cache:
            cache[sp] = gp.board_rows(root, sp)
        ids[str(it.get("k"))] = gp.resolve_board_id(sp, it.get("away"), it.get("home"), it.get("start"), cache[sp])
    return jsonify({"ids": ids})


def _page(sport: str, eid: str) -> dict:
    from syndicate.features.shared.refresh_state_store import data_root

    if not gp.switched_on(data_root()):
        abort(404)

    probe, chip = gp.build_with_numbers(sport, eid, data_root())
    if probe.get("available"):
        if chip and sport not in gp.COLLEGE:
            probe["away_code"] = (chip.get("away") or {}).get("abbr") or probe.get("away_code")
            probe["home_code"] = (chip.get("home") or {}).get("abbr") or probe.get("home_code")
        if probe.get("status") in ("pre", "live") and sport not in ("ncaaf", "nfl"):
            from syndicate.features.shared import game_page_college as GC
            pchip = chip if (chip and (chip.get("intervals") or {}).get("source") != "live_resim") else gp.live_chip(sport, probe, live=False)
            probe["shape_periods"] = GC.period_shape(pchip)       # the sim's expected points by period, from the rail's own pregame chip
        probe["live_grid"] = _live_grid(probe) if probe.get("status") == "live" else []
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
