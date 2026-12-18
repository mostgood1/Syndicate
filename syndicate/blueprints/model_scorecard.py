"""Serves the daily model scorecard the `model-scorecard` cron publishes.

Lane `model-scorecard-cron` `[2026-09-17]`. Read-only: every route returns a file the cron
already wrote to this service's disk, so the web process computes nothing (the web/worker
split in CLAUDE.md). A missing file is a 404 that says what is missing, never an on-request
rebuild.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, jsonify, request

from syndicate.features.shared import skill_overlay

model_scorecard_bp = Blueprint("model_scorecard", __name__)

REPORT_DIR = "reports/model_scorecard"
LATEST = f"{REPORT_DIR}/model_scorecard_latest.json"
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _data_root() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return Path(data_root())


def _dated(day: str, suffix: str) -> str:
    # No ISO date in the published NAME: the workers' `pull_hot_artifacts(*<date>*)` would
    # otherwise copy every day's scorecard onto both worker disks on every cycle.
    return f"{REPORT_DIR}/model_scorecard_{day.replace('-', '')}.{suffix}"


def _read_json(relative: str) -> tuple[Any, int]:
    path = _data_root() / relative
    if not path.is_file():
        return {"ok": False, "error": "not_published", "path": relative}, 404
    try:
        return json.loads(path.read_text(encoding="utf-8")), 200
    except (OSError, ValueError) as exc:
        return {"ok": False, "error": f"unreadable: {type(exc).__name__}", "path": relative}, 500


@model_scorecard_bp.get("/api/model-scorecard")
def model_scorecard_latest():
    payload, status = _read_json(LATEST)
    return jsonify(payload), status


@model_scorecard_bp.get("/api/evaluation/cell-grades")
def cell_grades_latest():
    """The shadow shared cell grade the publisher wrote (display only; nothing here reads it for money). `{"available":
    false}` (200) when absent or past `expires_at`. `?sport=nba` keeps that sport's rows and disagreement entries."""
    from syndicate.features.shared import cell_grades

    doc = cell_grades.load_latest(path=_data_root() / "evaluation" / "cell_grades" / "cell_grades_latest.json")
    if doc is None:
        return jsonify({"available": False}), 200
    sport = str(request.args.get("sport") or "").strip().lower()
    if not sport:
        return jsonify(doc), 200

    def keep(item: Any) -> bool:
        return isinstance(item, dict) and str(item.get("cell_key") or "").split("|")[0].lower() == sport

    out = dict(doc)
    out["rows"] = [r for r in doc.get("rows") or [] if keep(r)]
    out["disagreements"] = {name: [r for r in (items or []) if keep(r)] if isinstance(items, list) else items
                            for name, items in (doc.get("disagreements") or {}).items()}
    out["sport"] = sport
    return jsonify(out), 200


RAIL_CELL_PHASES = frozenset({"live", "pregame"})
RAIL_CELL_MARKETS = frozenset({"totals", "totals_alt", "spreads", "spreads_alt", "h2h"})
_RAIL_SIM_FIELDS = ("verdict", "brier_diff", "ci95", "model_brier", "market_brier", "games", "dates")
_RAIL_PRICE_FIELDS = ("verdict", "realised_roi", "roi_ci95", "predicted_ev", "games", "dates")


def rail_cells(payload: Any, window: str = "28d", phase: str = "live") -> dict[str, Any]:
    """The scorecard's LIVE game-line groups, small enough for the Games rail to read every few minutes.

    User 2026-12-04 ("How are you calling out the edges ... as the reason a rail card is green"; green only when
    earned). Two grades per group, both the scorecard's own, nothing recomputed here: `sim` is the sim's probability
    against the market's (Brier; `beats_market` / `parity` / `loses_to_market` / `insufficient`), `price` is the return
    at the price shown (`edge_holds` / `unproven` / ...). Keyed `sport|market|segment`.

    `phase="pregame"` returns the scorecard's PREGAME groups instead (the rail's opt-in pregame grades, 2026-12-06).
    """
    if not isinstance(payload, dict):
        return {"ok": False, "error": "no_scorecard"}
    win = ((payload.get("windows") or {}).get(window)) or {}
    out: dict[str, dict[str, Any]] = {}
    for source, rows, fields in (("sim", win.get("cells"), _RAIL_SIM_FIELDS),
                                 ("price", win.get("price_cells"), _RAIL_PRICE_FIELDS)):
        for row in rows or []:
            if not isinstance(row, dict) or row.get("phase") != phase or row.get("market") not in RAIL_CELL_MARKETS:
                continue
            key = f"{row.get('sport')}|{row.get('market')}|{row.get('segment') or 'full'}"
            out.setdefault(key, {})[source] = {f: row.get(f) for f in fields}
    meta = payload.get("sim_gap_ev") or {}
    result = {"ok": True, "generated_at": payload.get("generated_at"), "today_central": payload.get("today_central"),
              "window": window, "phase": phase,
              "window_dates": (meta.get("window") or {}) if isinstance(meta, dict) else {}, "cells": out}
    result.update(_shared_grade_columns(out, phase))
    return result


def _shared_grade_columns(cells: dict[str, dict[str, Any]], phase: str) -> dict[str, Any]:
    """THE SHARED CELL GRADE ON THE RAIL (lane product-optimization-program; Amyn 2026-12-08 "yes to both",
    docs/ai_context/unify_greens_design.md Part 2). `SYNDICATE_CELL_GRADE_READERS` rail=off (absent): nothing added.
    shadow / on: each cell carries `shared` {status, line} and the certified rules their strict-read status; the page
    colours from them only when `shared_mode` is "on" (green = PROVEN_BEATS, yellow = PARITY, red otherwise)."""
    from syndicate.features.shared import cell_grades

    mode = cell_grades.reader_mode("rail")
    if mode == "off":
        return {}
    doc = cell_grades.load_latest()
    if not doc:
        return {"shared_mode": mode, "shared_graded_at": None}
    for key, cell in cells.items():
        g = cell_grades.grade_for(f"{key}|{phase}", doc=doc)
        cell["shared"] = {"status": g["status"], "line": g["line"]} if g else {"status": None,
                                                                              "line": "No current shared grade"}
    rules = {}
    for row in doc.get("rows") or []:
        rid = str(row.get("rule") or "")
        if rid.startswith("rail:"):
            rules[rid[5:]] = {"status": row.get("status"), "line": cell_grades.reason_line(row)}
    return {"shared_mode": mode, "shared_graded_at": doc.get("generated_at"), "shared_rules": rules}


@model_scorecard_bp.get("/api/model-scorecard/rail-cells")
def model_scorecard_rail_cells():
    payload, status = _read_json(LATEST)
    if status != 200:
        return jsonify(payload), status
    phase = str(request.args.get("phase") or "live").strip().lower()
    if phase not in RAIL_CELL_PHASES:
        return jsonify({"ok": False, "error": "phase must be live or pregame"}), 400
    response = jsonify(rail_cells(payload, phase=phase))
    response.headers["Cache-Control"] = "max-age=300"
    return response


def live_cell_k(table: Any, meta: Any) -> dict[str, Any]:
    """The served per-cell live k, keyed "sport|market|segment" (the rail's own key), for the rail's shown-edge
    shrink (display only, LIVE_RAIL_EDGE_CAP_ON in intelligence.html). Pregame cells are left out."""
    cells = {}
    for cell, k in (table or {}).items():
        parts = str(cell).split("|")
        if len(parts) == 4 and parts[3] == "live":
            cells["|".join(parts[:3])] = k
    meta = meta if isinstance(meta, dict) else {}
    return {"ok": bool(cells), "reason": meta.get("reason"), "generated_at": meta.get("generated_at"),
            "expires_at": meta.get("expires_at"), "cells": cells}


@model_scorecard_bp.get("/api/model-scorecard/live-cell-k")
def model_scorecard_live_cell_k():
    from syndicate.features.shared import cell_calibration

    table = cell_calibration.active_table()
    response = jsonify(live_cell_k(table, cell_calibration.status()))
    response.headers["Cache-Control"] = "max-age=300"
    return response


@model_scorecard_bp.get("/api/model-scorecard/<day>")
def model_scorecard_day(day: str):
    if not _DAY.match(day):
        return jsonify({"ok": False, "error": "day must be YYYY-MM-DD"}), 400
    payload, status = _read_json(_dated(day, "json"))
    return jsonify(payload), status


@model_scorecard_bp.get("/api/model-scorecard/overlay")
def model_scorecard_overlay():
    """The overlay file web holds, and what THIS process's scorer is using right now."""
    payload, status = _read_json(skill_overlay.OVERLAY_PATH)
    summary: dict[str, Any] = {"path": skill_overlay.OVERLAY_PATH, "file_status": status,
                               "switch_enabled": skill_overlay.overlay_enabled(),
                               "scorer_in_this_process": skill_overlay.status()}
    if status == 200 and isinstance(payload, dict):
        table, reason = skill_overlay.validate(payload)
        summary.update({"generated_at": payload.get("generated_at"), "expires_at": payload.get("expires_at"),
                        "window": payload.get("window"), "buckets": sorted((payload.get("buckets") or {}).keys()),
                        "valid": table is not None, "validation": reason})
    return jsonify(summary), 200


@model_scorecard_bp.get("/model-scorecard")
def model_scorecard_page():
    payload, status = _read_json(LATEST)
    if status != 200 or not isinstance(payload, dict):
        return Response("No model scorecard has been published yet.\n", status=404, mimetype="text/plain")
    day = str(payload.get("today_central") or "")
    path = _data_root() / _dated(day, "md") if _DAY.match(day) else None
    if path is None or not path.is_file():
        return Response(json.dumps(payload, indent=1), mimetype="application/json")
    return Response(path.read_text(encoding="utf-8"), mimetype="text/markdown; charset=utf-8")
