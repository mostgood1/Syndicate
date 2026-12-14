"""/ops console: the Fleet Status page (lane surface-consistency-oversight, 2026-12-14; plan docs/ai_context/ops_console_plan.md).

User 12-14 "yes do it": fleet and Redis health, host memory, build times, Windows-task results, games with no sim,
recent email alerts and the daily surface check, in the app instead of asked of a Claude session.

Web only READS two files that the Windows task `Syndicate ops status collect` writes every 5 minutes
(`scripts/ops_status/collect.py`): `<data root>/reports/ops_status/index.html` and `status.json`. No computation,
no fleet or Redis call, no fallback build.

    /ops               -> 302 to the dashboards hub (/ops/dashboards), which carries this page as a tab
    /ops/status        -> the page
    /ops/status.json   -> the JSON

OFF unless `SYNDICATE_OPS_STATUS=1` (absent = off): every route answers 404. Sign-in on every route is the hub's own
(`ops_dashboards._sign_in_refusal`: the portfolio username + hashed password, its failed-login throttle and signed
HttpOnly cookie; the admin token for scripts). The pages carry no secret values: the collector never reads env.
"""
from __future__ import annotations

import os
from html import escape
from pathlib import Path
from typing import Any

from flask import Blueprint, Response, redirect

from syndicate.blueprints import ops_dashboards

ops_status_bp = Blueprint("ops_status", __name__)

OPS_STATUS_ENV = "SYNDICATE_OPS_STATUS"
FOLDER = "ops_status"


def ops_status_enabled() -> bool:
    return str(os.environ.get(OPS_STATUS_ENV) or "").strip().lower() in {"1", "on", "true", "yes"}


def _file(name: str) -> Path:
    return ops_dashboards._data_root() / "reports" / FOLDER / name


@ops_status_bp.before_request
def _gate() -> Any:
    if not ops_status_enabled():
        return Response("Not found.", status=404, mimetype="text/plain")
    return ops_dashboards._sign_in_refusal()


@ops_status_bp.get("/ops")
def ops_root() -> Any:
    return redirect(ops_dashboards.HUB_PATH + "#status", code=302)


@ops_status_bp.get("/ops/status")
def ops_status_page() -> Any:
    try:
        page = _file("index.html").read_text(encoding="utf-8")
    except OSError:
        page = ("<!doctype html><title>Fleet Status</title><body style='font-family:system-ui;padding:24px'>"
                "<h1 style='font-size:18px'>Fleet Status has not been built yet</h1><p>The Windows task "
                f"<code>Syndicate ops status collect</code> writes <code>reports/{escape(FOLDER)}/index.html</code> "
                "every 5 minutes. This page only reads that file.</p></body>")
        return ops_dashboards._no_store(Response(page, status=404, mimetype="text/html"))
    return ops_dashboards._no_store(Response(page, mimetype="text/html"))


@ops_status_bp.get("/ops/status.json")
def ops_status_json() -> Any:
    try:
        body = _file("status.json").read_text(encoding="utf-8")
    except OSError:
        return ops_dashboards._no_store(Response('{"ok": false, "error": "not built yet"}', status=404,
                                                 mimetype="application/json"))
    return ops_dashboards._no_store(Response(body, mimetype="application/json"))
