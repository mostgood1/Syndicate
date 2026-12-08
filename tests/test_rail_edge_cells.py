"""Rail tiers by graded group (user 2026-12-04 "Do both labelled"): the scorecard's live game-line groups served
small for the Games rail, and the page switch. Lane layer2-rail-monitor."""
from __future__ import annotations

import json

from syndicate.blueprints import model_scorecard as ms

SCORECARD = {
    "generated_at": "2026-12-03T11:30:01Z", "today_central": "2026-12-03",
    "sim_gap_ev": {"window": {"from": "2026-11-05", "to": "2026-12-02"}},
    "windows": {"28d": {
        "cells": [
            {"sport": "ncaab", "market": "totals", "segment": "full", "phase": "live", "verdict": "parity",
             "brier_diff": 0.006, "ci95": [-0.001, 0.013], "model_brier": 0.24, "market_brier": 0.234, "games": 876, "dates": 28},
            {"sport": "ncaab", "market": "totals", "segment": "full", "phase": "pregame", "verdict": "loses_to_market"},
            {"sport": "soccer", "market": "player_assists", "segment": "full", "phase": "live", "verdict": "beats_market"},
        ],
        "price_cells": [
            {"sport": "wncaab", "market": "totals", "segment": "full", "phase": "live", "verdict": "edge_holds",
             "realised_roi": 0.115, "roi_ci95": [0.032, 0.186], "predicted_ev": 0.2, "games": 313, "dates": 28},
        ],
    }},
}


def test_rail_cells_keeps_live_game_lines_only_and_both_grades():
    out = ms.rail_cells(SCORECARD)
    assert out["ok"] and out["generated_at"] == "2026-12-03T11:30:01Z"
    assert out["window_dates"] == {"from": "2026-11-05", "to": "2026-12-02"}
    assert set(out["cells"]) == {"ncaab|totals|full", "wncaab|totals|full"}
    assert out["cells"]["ncaab|totals|full"]["sim"]["verdict"] == "parity"
    assert "price" not in out["cells"]["ncaab|totals|full"]
    assert out["cells"]["wncaab|totals|full"]["price"]["roi_ci95"] == [0.032, 0.186]


def test_rail_cells_route_reads_the_published_scorecard(tmp_path, monkeypatch):
    from syndicate.app import app

    (tmp_path / "reports" / "model_scorecard").mkdir(parents=True)
    (tmp_path / ms.LATEST).write_text(json.dumps(SCORECARD), encoding="utf-8")
    monkeypatch.setattr(ms, "_data_root", lambda: tmp_path)
    res = app.test_client().get("/api/model-scorecard/rail-cells")
    assert res.status_code == 200
    assert set(res.get_json()["cells"]) == {"ncaab|totals|full", "wncaab|totals|full"}


def test_reasons_switch_is_on_when_absent_and_turns_off(monkeypatch):
    from syndicate.blueprints import intelligence as intel

    monkeypatch.delenv("SYNDICATE_RAIL_EDGE_REASONS", raising=False)
    assert intel._rail_edge_reasons_enabled() is True
    monkeypatch.setenv("SYNDICATE_RAIL_EDGE_REASONS", "0")
    assert intel._rail_edge_reasons_enabled() is False


def test_live_cell_k_keeps_live_cells_under_the_rail_key():
    table = {"ncaab|totals|full|live": 0.41, "nba|spreads_alt|full|live": 0.29, "ncaab|totals|full|pregame": 0.9}
    out = ms.live_cell_k(table, {"reason": "ok", "generated_at": "g", "expires_at": "e"})
    assert out["ok"] and out["reason"] == "ok" and out["expires_at"] == "e"
    assert out["cells"] == {"ncaab|totals|full": 0.41, "nba|spreads_alt|full": 0.29}


def test_live_cell_k_route_with_no_table_is_not_ok(monkeypatch):
    from syndicate.app import app
    from syndicate.features.shared import cell_calibration

    monkeypatch.setattr(cell_calibration, "active_table", lambda: None)
    monkeypatch.setattr(cell_calibration, "status", lambda: {"reason": "expired"})
    res = app.test_client().get("/api/model-scorecard/live-cell-k")
    assert res.status_code == 200
    body = res.get_json()
    assert body["ok"] is False and body["cells"] == {} and body["reason"] == "expired"
