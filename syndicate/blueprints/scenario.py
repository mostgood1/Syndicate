"""/scenario page and /api/scenario/ask. Reads only precomputed artifacts; no model call, no book call."""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from flask import Blueprint, jsonify, render_template, request

scenario_bp = Blueprint("scenario", __name__)


def _log(entry: dict) -> None:
    try:
        from syndicate.features.shared.refresh_state_store import data_root
        d = Path(data_root()) / "scenario"
        d.mkdir(parents=True, exist_ok=True)
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with open(d / f"scenario_log_{day}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str, separators=(",", ":")) + "\n")
    except Exception as exc:  # noqa: BLE001 -- logging must never break an answer
        print(f"SCENARIO_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)


def _log_entry(qid: str, question: str, choice: dict, res: dict) -> dict:
    rec = res.get("recommendation") or {}
    sim = res.get("similar") or {}
    parsed = res.get("parsed") or {}
    return {
        "v": 1, "id": qid, "at": datetime.now(timezone.utc).isoformat(), "question": question, "choice": choice,
        "sport": res.get("sport"), "ok": res.get("ok"), "event_id": (res.get("game") or {}).get("event_id"),
        "home": (res.get("game") or {}).get("home"), "away": (res.get("game") or {}).get("away"),
        "market": parsed.get("market"), "period": parsed.get("period"), "line": parsed.get("line"),
        "side": rec.get("side"), "action": rec.get("action"), "price": rec.get("price"),
        "state": res.get("state_used"), "p_over": sim.get("p_over"), "n_eff": sim.get("effective_games"),
        "plain_p_over": sim.get("plain_p_over"), "points_in_window": sim.get("points_already_in_window"),
        "clarify": [c.get("field") for c in res.get("clarify") or []], "warnings": res.get("warnings"),
    }


@scenario_bp.route("/scenario")
def scenario_page():
    return render_template("scenario/scenario.html")


@scenario_bp.route("/api/scenario/examples")
def scenario_examples():
    from syndicate.features.scenario.answer import sample_questions
    return jsonify({"examples": sample_questions()})


@scenario_bp.route("/api/scenario/ask", methods=["POST"])
def scenario_ask():
    from syndicate.features.scenario.answer import answer
    body = request.get_json(silent=True) or {}
    question = str(body.get("question") or "").strip()[:500]
    if not question:
        return jsonify({"ok": False, "error": "question is required"}), 400
    choice = body.get("choice") if isinstance(body.get("choice"), dict) else {}
    sport = str(body.get("sport") or "nfl").lower()
    qid = uuid.uuid4().hex[:12]
    try:
        res = answer(question, sport=sport, choice=choice)
    except Exception as exc:  # noqa: BLE001
        print(f"SCENARIO_ANSWER_FAILED {type(exc).__name__}: {exc}", flush=True)
        return jsonify({"ok": False, "error": "The scenario engine hit an error; nothing was priced."}), 500
    res["id"] = qid
    _log(_log_entry(qid, question, choice, res))
    return jsonify(res)
