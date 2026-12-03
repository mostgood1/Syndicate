"""The Ask route prints one `[ask] ASK_STAGE_MS` line per snapshot answer, and
timing can never break an answer (2026-12-03: an Ask took 14-52 s on the fleet
and nothing said which stage)."""
from __future__ import annotations

import json
import os
from unittest.mock import patch

from flask import Flask

from syndicate.blueprints import ask_the_syndicate as ask_module
from syndicate.blueprints.ask_the_syndicate import ask_the_syndicate_bp

SNAP = {
    "query_type": "player_analysis",
    "recommendations": [{"selection": "Jayson Tatum Over 28.5", "model_probability": 0.62,
                         "market_probability": 0.54, "edge": 0.08, "expected_value": 0.12}],
    "local_only": True,
}
STAGES = ["route", "artifact_response", "snapshot_read", "resolve_board_row",
          "build_response", "focused_evidence", "briefing"]


def _ask(capsys):
    ask_module._RESPONSE_CACHE.clear()
    app = Flask(__name__)
    app.register_blueprint(ask_the_syndicate_bp)
    with patch.dict(os.environ, {"SYNDICATE_ASK_LLM_ENABLED": "false"}), \
            patch.object(ask_module, "collect_focused_evidence", return_value=None), \
            patch.object(ask_module, "read_latest_intelligence_state", return_value=dict(SNAP)):
        resp = app.test_client().post("/api/syndicate/query", json={
            "question": "What do you think of this spread?",
            "context": {"selected_date": "2026-06-10", "sport": "nba", "limit": 3}})
    out = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("[ask] ASK_STAGE_MS ")]
    return resp, out


def test_one_line_per_ask_with_every_stage(capsys):
    resp, out = _ask(capsys)
    assert resp.status_code == 200 and resp.get_json()["ok"]
    assert len(out) == 1
    line = json.loads(out[0][len("[ask] ASK_STAGE_MS "):])
    assert sorted(line["stages"]) == sorted(STAGES)
    assert line["answer_source"] == "snapshot" and line["has_snapshot"] is True
    assert line["total"] >= sum(line["stages"].values()) - 1


def test_a_failing_print_does_not_break_the_answer(capsys):
    with patch.object(ask_module, "print", side_effect=RuntimeError("boom"), create=True):
        resp, out = _ask(capsys)
    assert resp.status_code == 200 and resp.get_json()["ok"] and out == []
