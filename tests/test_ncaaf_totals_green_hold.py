"""G5 (NCAAF live totals green) hold: default off = byte-identical; on = the rule leaves the slip and the rail list."""
from pathlib import Path

from syndicate.blueprints import rail_watch as rw
from syndicate.features.shared import bet_slip

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def _client():
    from flask import Flask

    app = Flask(__name__)
    app.register_blueprint(rw.rail_watch_bp)
    return app.test_client()


def test_off_by_default_changes_nothing(monkeypatch):
    monkeypatch.delenv(bet_slip.NCAAF_TOTALS_GREEN_HOLD_ENV, raising=False)
    assert bet_slip.held_rule_ids() == ()
    assert any(r.id == "L_ncaaf_totals" for r in bet_slip.active_rules())
    body = _client().get("/api/rail-watch/sim-rules").get_json()
    assert body["held_rules"] == []


def test_on_drops_g5_from_slip_rail_route_and_names_the_hand_copy(monkeypatch):
    monkeypatch.setenv(bet_slip.NCAAF_TOTALS_GREEN_HOLD_ENV, "on")
    assert not any(r.id == "L_ncaaf_totals" for r in bet_slip.active_rules())
    assert any(r.id == "L_ncaab_totals_first" for r in bet_slip.active_rules())    # nothing else moves
    body = _client().get("/api/rail-watch/sim-rules").get_json()
    assert not any(r["sport"] == "ncaaf" and r["market"] == "totals" for r in body["rules"])
    assert "G5_ncaaf_totals_any" in body["held_rules"] and "L_ncaaf_totals" in body["held_rules"]


def test_page_applies_held_rules_to_its_list():
    html = TEMPLATE.read_text(encoding="utf-8")
    assert "body.held_rules" in html and "LIVE_RAIL_SIM_RULES.splice(i, 1)" in html
