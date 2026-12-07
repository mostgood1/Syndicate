"""The board's PRICE EDGE badge on live props (2026-12-04): the scorecard's live prop groups whose price
return holds with its 95% CI above 0, nothing recomputed."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from syndicate.blueprints.intelligence import prop_price_edges

CELL = dict(phase="live", verdict="edge_holds", segment="full", games=176, dates=25,
            realised_roi=0.5856, roi_ci95=[0.36973, 1.71186], predicted_ev=1.3)


def _payload(*cells):
    return {"generated_at": "2026-12-03T11:30:01Z", "windows": {"28d": {"price_cells": list(cells)}},
            "sim_gap_ev": {"window": {"from": "2026-11-05", "to": "2026-12-02"}}}


def test_only_live_props_that_hold_above_zero():
    out = prop_price_edges(_payload(
        dict(CELL, sport="nhl", market="goals"),
        dict(CELL, sport="nfl", market="rushing yards", roi_ci95=[0.05483, 0.20198]),
        dict(CELL, sport="nhl", market="assists", phase="pregame"),
        dict(CELL, sport="nhl", market="sog", verdict="unproven"),
        dict(CELL, sport="soccer", market="player_shots", roi_ci95=[-0.1, 0.4]),
        dict(CELL, sport="wncaab", market="totals"),  # a game line: the rail's, not the board's
        dict(CELL, sport="nba", market="h2h_3_way"),
        dict(CELL, sport="nfl", market="receptions", roi_ci95=None),
    ))
    assert out["ok"] is True
    assert sorted(out["cells"]) == ["nfl|rushing yards|full", "nhl|goals|full"]
    assert out["cells"]["nhl|goals|full"]["games"] == 176
    assert sorted(out["pregame_cells"]) == ["nhl|assists|full"]  # its own map: a live row never borrows it
    assert out["window_dates"]["from"] == "2026-11-05"


def test_no_scorecard():
    assert prop_price_edges(None)["ok"] is False
    assert prop_price_edges({})["cells"] == {}


def test_route_reads_the_published_scorecard(monkeypatch):
    from syndicate.app import create_app
    import syndicate.blueprints.model_scorecard as ms

    monkeypatch.setattr(ms, "_read_json", lambda rel: (_payload(dict(CELL, sport="nhl", market="goals")), 200))
    app = create_app()
    app.testing = True
    res = app.test_client().get("/api/intelligence/prop-price-edges")
    assert res.status_code == 200 and res.headers["Cache-Control"] == "max-age=300"
    assert list(res.get_json()["cells"]) == ["nhl|goals|full"]
    monkeypatch.setattr(ms, "_read_json", lambda rel: ({"ok": False, "error": "not_published"}, 404))
    assert app.test_client().get("/api/intelligence/prop-price-edges").status_code == 404


TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def _extract(src: str, name: str) -> str:
    start = src.index(f"function {name}(")
    depth, i = 0, src.index("{", start)
    while True:
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
        if depth == 0:
            return src[start:i]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_badge_shows_only_on_a_live_row_of_a_graded_group():
    src = TEMPLATE.read_text(encoding="utf-8")
    js = "\n".join([
        "const escapeHtml = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/\"/g,'&quot;');",
        "let propPriceEdges = {ok:true, generated_at:'2026-12-03T11:30:01Z', window_dates:{from:'2026-11-05',to:'2026-12-02'},"
        " cells:{'nhl|goals|full':{realised_roi:0.5856, roi_ci95:[0.36973,1.71186], games:176}}};",
        _extract(src, "propPriceEdgeCell"), _extract(src, "propPregameGradesOn"), _extract(src, "propPriceEdgeBadge"),
        "const row = {sport:'nhl', market:'GOALS'};",
        "console.log(JSON.stringify([propPriceEdgeBadge(row,'live'), propPriceEdgeBadge(row,'pregame'),"
        " propPriceEdgeBadge({sport:'nhl', market:'ASSISTS'},'live')]));",
    ])
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout
    live, pre, other = __import__("json").loads(out)
    assert "board-badge--price-edge" in live and "PRICE EDGE +59% · 176 g" in live
    assert "not our sim&#39;s lean" in live or "not our sim's lean" in live
    assert "graded 12-03 11:30Z" in live and "11-05..12-02" in live
    assert pre == "" and other == ""


def test_both_card_paths_carry_it_and_it_loads_on_each_tick():
    src = TEMPLATE.read_text(encoding="utf-8")
    assert len(re.findall(r"propPriceEdgeBadge\(item, itemState\)", src)) >= 2
    assert "void loadPropPriceEdges();" in src and "void loadPropPriceEdges(); return loadIntelligence" in src


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_pregame_badge_only_when_the_browser_opted_in():
    src = TEMPLATE.read_text(encoding="utf-8")
    def run(opted: bool):
        js = "\n".join([
            "const escapeHtml = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/\"/g,'&quot;');",
            f"globalThis.localStorage = {{getItem: (k) => k === 'syndicate:rail-pregame-grades' ? '{'1' if opted else '0'}' : null}};",
            "let propPriceEdges = {ok:true, generated_at:'2026-12-06T11:30:02Z', window_dates:{}, cells:{},"
            " pregame_cells:{'nhl|saves|full':{realised_roi:0.62955, roi_ci95:[0.36044,0.98593], games:16}}};",
            _extract(src, "propPriceEdgeCell"), _extract(src, "propPregameGradesOn"), _extract(src, "propPriceEdgeBadge"),
            "const row = {sport:'nhl', market:'saves'};",
            "console.log(JSON.stringify([propPriceEdgeBadge(row,'pregame'), propPriceEdgeBadge(row,'live')]));",
        ])
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8", check=True).stdout
        return __import__("json").loads(out)
    pre, live = run(True)
    assert "PREGAME EDGE +63% · 16 g" in pre and "pregame NHL saves" in pre
    assert live == ""
    assert run(False) == ["", ""]
