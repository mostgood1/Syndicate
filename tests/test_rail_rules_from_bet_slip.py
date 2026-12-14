"""One rule set for rail greens (lane layer2-rail-monitor, 2026-12-08; Amyn 12-07 "unify the app").

With SYNDICATE_RAIL_RULES_FROM_BET_SLIP on, /api/rail-watch/sim-rules serves the Bet slip's live game rules
(`bet_slip.RULES`) and intelligence.html's `setLiveRailSimRules` replaces `LIVE_RAIL_SIM_RULES` with them. Absent =
off = the rail's own list. Display only; betting change no.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from syndicate.blueprints import rail_watch as rw

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"
FIELDS = ("sport", "market", "minGap", "maxQuoteAge", "sighting", "fromPeriod")


def _client():
    from flask import Flask

    app = Flask(__name__)
    app.register_blueprint(rw.rail_watch_bp)
    return app.test_client()


def test_route_absent_switch_is_on(monkeypatch):
    monkeypatch.delenv(rw.RULES_SWITCH, raising=False)
    body = _client().get("/api/rail-watch/sim-rules").get_json()
    assert body["enabled"] is True and body["rules"]


def test_route_off_serves_no_rules(monkeypatch):
    monkeypatch.setenv(rw.RULES_SWITCH, "off")
    body = _client().get("/api/rail-watch/sim-rules").get_json()
    assert body["ok"] is True and body["enabled"] is False and body["rules"] == []


def test_route_on_serves_only_live_game_rules(monkeypatch):
    monkeypatch.setenv(rw.RULES_SWITCH, "on")
    body = _client().get("/api/rail-watch/sim-rules").get_json()
    assert body["enabled"] is True and body["rules"]
    from syndicate.features.shared import bet_slip

    live_ids = {r.id for r in bet_slip.RULES if r.phase == "live" and r.kind == "game" and r.level != bet_slip.SHADOW}
    assert {r["id"].split(":")[0] for r in body["rules"]} == live_ids
    for rule in body["rules"]:
        if rule["sighting"] == "repeat":
            assert isinstance(rule.get("fromPeriod"), int)


def _js_block() -> str:
    src = TEMPLATE.read_text(encoding="utf-8")
    rules = re.search(r"  const LIVE_RAIL_SIM_RULES = \[.*?\n  \];", src, flags=re.S)
    fn = re.search(r"  const LIVE_RAIL_RULE_ACT = .*?\n  function setLiveRailSimRules\(payload\) \{.*?\n  \}\n", src,
                   flags=re.S)
    assert rules and fn, "rail rule list or setLiveRailSimRules not found"
    return rules.group(0) + "\n" + fn.group(0)


def _run(payload) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    harness = "%s\nconst before = JSON.stringify(LIVE_RAIL_SIM_RULES);\nconst applied = setLiveRailSimRules(%s);\n" \
              "process.stdout.write(JSON.stringify({applied, source: liveRailRulesSource, before: JSON.parse(before)," \
              " after: LIVE_RAIL_SIM_RULES}));" % (_js_block(), json.dumps(payload))
    out = subprocess.run([node, "-e", harness], capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def _shape(rules):
    return sorted(tuple(r.get(k) for k in FIELDS) for r in rules)


def test_off_keeps_the_rail_list_and_on_replaces_it(monkeypatch):
    off = _run({"ok": True, "enabled": False, "rules": []})
    assert off["applied"] is False and off["source"] == "rail" and off["after"] == off["before"]
    monkeypatch.setenv(rw.RULES_SWITCH, "on")
    on = _run({"ok": True, "enabled": True, "rules": rw.rail_sim_rules()})
    assert on["applied"] is True and on["source"] == "bet_slip"
    assert [r["id"] for r in on["after"]] != [r["id"] for r in off["after"]]  # off != on (reachability)
    assert all("act" in r for r in on["after"] if r["sport"] == "ncaab" and r["market"] == "totals")


def test_today_the_two_lists_agree_on_every_gating_field(monkeypatch):
    # Parity as of 2026-12-08: switching on changes the ids and wording, not which lines go green.
    monkeypatch.setenv(rw.RULES_SWITCH, "on")
    on = _run({"ok": True, "enabled": True, "rules": rw.rail_sim_rules()})
    assert _shape(on["after"]) == _shape(on["before"])


def test_a_malformed_payload_leaves_the_rail_list(monkeypatch):
    bad = _run({"ok": True, "enabled": True, "rules": [{"sport": "ncaab", "market": "totals", "minGap": 10,
                                                        "maxQuoteAge": 30, "sighting": "repeat"}]})
    assert bad["applied"] is False and bad["after"] == bad["before"]


# --- decision-engine owner's review (2026-12-08): only what the slip itself would show --------------------------

def _rule(rule_id, **kw):
    from dataclasses import replace

    from syndicate.features.shared import bet_slip

    base = next(r for r in bet_slip.RULES if r.id == "L_ncaaf_totals")
    return replace(base, id=rule_id, **kw)


def test_only_lean_or_bet_levels_colour(monkeypatch):
    from syndicate.features.shared import bet_slip

    monkeypatch.setattr(bet_slip, "active_rules", lambda env=None: (
        _rule("A"), _rule("B", level="bet"), _rule("C", level=bet_slip.SHADOW), _rule("D", level="paper")))
    assert [r["id"] for r in rw.rail_sim_rules(record={})] == ["A", "B"]


def test_a_dropped_rule_never_colours(monkeypatch):
    from syndicate.features.shared import bet_slip

    monkeypatch.setattr(bet_slip, "active_rules", lambda env=None: (_rule("A"), _rule("B")))
    monkeypatch.setattr(bet_slip, "effective_level", lambda rule, record: "dropped" if rule.id == "B" else rule.level)
    assert [r["id"] for r in rw.rail_sim_rules(record={})] == ["A"]


def test_a_rule_with_its_own_switch_off_is_skipped(monkeypatch):
    from syndicate.features.shared import bet_slip

    rules = (_rule("A"), _rule("B"))
    object.__setattr__(rules[1], "switch", "SYNDICATE_TEST_RULE_B") if hasattr(rules[1], "__dict__") else None
    monkeypatch.setattr(bet_slip, "active_rules", lambda env=None: rules)
    if not hasattr(rules[1], "switch"):
        pytest.skip("Rule has no `switch` field yet (PR 201)")
    assert [r["id"] for r in rw.rail_sim_rules(record={}, env={})] == ["A"]
    assert [r["id"] for r in rw.rail_sim_rules(record={}, env={"SYNDICATE_TEST_RULE_B": "on"})] == ["A", "B"]
