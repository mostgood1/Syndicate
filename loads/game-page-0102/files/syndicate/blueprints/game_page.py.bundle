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


COLLEGE = ("ncaaf", "ncaab", "wncaab")


def _espn_codes(chip: dict, page: dict, sport: str) -> dict:
    """For college, ESPN's team abbreviation (the page's own) wins everywhere, including inside the projection text; the chip's label (FLO) never overrides it."""
    if sport not in COLLEGE or not chip:
        return chip
    return {**chip, "away": {**(chip.get("away") or {}), "abbr": page.get("away_code")}, "home": {**(chip.get("home") or {}), "abbr": page.get("home_code")}}


def _live_chip(sport: str, page: dict, live: bool = True) -> dict | None:
    """The rail's own live chip for this game (same cached scoreboard build the rail reads), with its interval projection refreshed at serve time as the scoreboard does. None when absent."""
    try:
        from syndicate.features.shared.game_chip_intervals import attach_interval_projections
        from syndicate.features.shared.game_chip_scoreboard import build_game_chips
        from syndicate.features.shared.timezone import central_today_iso

        date = central_today_iso()
        chips = build_game_chips(date, [sport])
        chip = gp.match_chip(chips, page)
        if chip is None:
            return None
        attach_interval_projections([chip], date, live_only=live)
        return chip
    except Exception as exc:  # noqa: BLE001 -- an extra
        print(f"GAME_PAGE_CHIP_FAILED {type(exc).__name__}: {exc}"[:200], flush=True)
        return None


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

    return jsonify({"on": bool(gp.switched_on(data_root()))})


def _page(sport: str, eid: str) -> dict:
    from syndicate.features.shared.refresh_state_store import data_root

    if not gp.switched_on(data_root()):
        abort(404)

    probe = gp.build(sport, eid, data_root())
    chip = None
    if probe.get("available"):
        is_live = probe.get("status") == "live"
        chip = _live_chip(sport, probe) if is_live else None
        proj = gp.chip_projection(_espn_codes(chip, probe, sport)) if chip else {}
        if not proj and not is_live:
            proj = _projections(sport, probe)          # NBA / NFL shared loaders first
            if not proj:                                # NHL, college: the rail's chip projection, same source as the rail
                chip = _live_chip(sport, probe, live=False)
                proj = gp.chip_projection(_espn_codes(chip, probe, sport)) if chip else {}
        if proj:
            probe = gp.build(sport, eid, data_root(), projections=proj)
        if chip and sport not in COLLEGE:
            probe["away_code"] = (chip.get("away") or {}).get("abbr") or probe.get("away_code")
            probe["home_code"] = (chip.get("home") or {}).get("abbr") or probe.get("home_code")
        if probe.get("status") in ("pre", "live") and sport not in ("ncaaf", "nfl"):
            from syndicate.features.shared import game_page_college as GC
            pchip = chip if (chip and (chip.get("intervals") or {}).get("source") != "live_resim") else _live_chip(sport, probe, live=False)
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
