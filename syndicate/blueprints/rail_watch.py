"""Rail Watch: serve the Layer 2 Games Rail monitor page (user 2026-11-20: "make this dashboard self contained so it
doesnt use up ccredits", then "Page on the fleet app").

The page is rendered OFF the request path by the Windows task `SyndicateRailWatch`
(`scripts/rail_monitor/railwatch_tick.py`, every 20 min), which writes one self-contained HTML file onto the data
root. Web only reads that file: no computation, no fleet calls, no fallback build when it is missing (a 404 page
says so instead).
"""
from __future__ import annotations

from pathlib import Path

from flask import Blueprint, Response

rail_watch_bp = Blueprint("rail_watch", __name__)

_MISSING = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><title>Rail Watch</title></head>"
            "<body style=\"font-family:system-ui,sans-serif;padding:24px\"><h1>Rail Watch</h1>"
            "<p>The page has not been rendered yet. It is written every 20 minutes (10 AM to 2 AM CST) by the "
            "SyndicateRailWatch task.</p></body></html>")


def _data_root() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return Path(data_root())


def _page_path() -> Path:
    return _data_root() / "reports" / "rail_watch" / "index.html"


@rail_watch_bp.get("/rail-watch")
def rail_watch_page():
    try:
        page = _page_path().read_text(encoding="utf-8")
    except OSError:
        return Response(_MISSING, status=404, mimetype="text/html")
    response = Response(page, mimetype="text/html")
    response.headers["Cache-Control"] = "no-store"
    return response


# ONE RULE SET FOR GREENS (lane layer2-rail-monitor, 2026-12-08; Amyn 12-07 "unify the app, stop siloing").
# The rail's green rules were a hand copy (intelligence.html `LIVE_RAIL_SIM_RULES`) of the Bet slip's live game rules
# (`bet_slip.RULES`, lane syndicate-decision-engine). Two copies let a green and a slip pick disagree, and every new or
# revoked cell had to change twice. With `SYNDICATE_RAIL_RULES_FROM_BET_SLIP` on, this route serves the slip's LIVE
# GAME rules in the rail's own shape and the rail colours from them (ON when absent since 2026-12-08; off = the JS list). Reads
# module constants only (no file, no fleet call). Display only: no order path reads either list. Betting change: no.
RULES_SWITCH = "SYNDICATE_RAIL_RULES_FROM_BET_SLIP"


def rail_rules_enabled(env=None) -> bool:
    import os

    # ON by default from 2026-12-08 (Amyn, 14:32Z: "Merge and switch on" to PR 205): absent = on, so it loads with
    # the fleet's next ff + reload-web and needs no env change. 0 / false / off / no turns it off.
    raw = str((env if env is not None else os.environ).get(RULES_SWITCH) or "").strip().lower()
    return raw not in ("0", "false", "off", "no")


SHOWN_LEVELS = ("lean", "bet")


def rail_sim_rules(record=None, env=None) -> list[dict]:
    """The Bet slip's live game rules, one rail rule per market, in the shape `LIVE_RAIL_SIM_RULES` uses.

    Only what the slip itself would show (decision-engine owner's review of PR 205, 2026-12-08): the rules
    `bet_slip.active_rules()` runs (each rule's own switch respected), at an EFFECTIVE level of lean or bet on the
    slip's own record (`effective_level`; a whitelist, so shadow, paper and dropped never colour green)."""
    from syndicate.features.shared import bet_slip

    if record is None:
        record = bet_slip._read_json(bet_slip.record_path())
    out: list[dict] = []
    for rule in bet_slip.active_rules(env):
        if rule.phase != "live" or rule.kind != "game" or rule.min_gap_pp is None or rule.max_quote_age_s is None:
            continue
        if getattr(rule, "source", "grid") != "grid":
            continue
        switch = getattr(rule, "switch", None)
        if switch:
            import os

            raw = str((env if env is not None else os.environ).get(switch) or "").strip().lower()
            if raw not in ("1", "true", "on", "yes"):
                continue
        level = bet_slip.effective_level(rule, record)
        if level not in SHOWN_LEVELS:
            continue
        for market in rule.markets:
            entry = {"id": rule.id if len(rule.markets) == 1 else f"{rule.id}:{market}", "sport": rule.sport,
                     "market": market, "minGap": float(rule.min_gap_pp), "maxQuoteAge": float(rule.max_quote_age_s),
                     "sighting": rule.sighting, "record": rule.record, "level": level}
            if rule.from_period is not None:
                entry["fromPeriod"] = int(rule.from_period)
            out.append(entry)
    return out


@rail_watch_bp.get("/api/rail-watch/sim-rules")
def rail_watch_sim_rules():
    from flask import jsonify

    enabled = rail_rules_enabled()
    from syndicate.features.shared import rail_held_rules

    payload = {"ok": True, "enabled": enabled, "source": "bet_slip.RULES",
               "rules": rail_sim_rules() if enabled else [],
               # Rules the page shows YELLOW "unproven under current pricing" instead of green (its hand copy included); [] when off.
               "held_rules": list(rail_held_rules.held_rule_ids())}
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return response
