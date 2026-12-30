"""The Syndicate live desk (static/desk/live_desk.js): display only, off unless switched on.

The pure parts (row text, ordering, not-started counts) run under node; the browser part is guarded by the switch and
holds no write call. Skipped when node is not installed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "syndicate" / "static" / "desk" / "live_desk.js"
CSS = ROOT / "syndicate" / "static" / "desk" / "live_desk.css"

NODE = shutil.which("node")


def _run(payload: dict) -> dict:
    script = (
        "const d=require(%s);const p=JSON.parse(process.argv[1]);"
        "const out={rows:d.deskRows(p.results),ns:d.notStarted(p.results)};"
        "process.stdout.write(JSON.stringify(out));" % json.dumps(str(JS))
    )
    res = subprocess.run([NODE, "-e", script, json.dumps(payload)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def _g(gid, away, home, status="live", **extra):
    base = {"id": gid, "away": away, "home": home, "status": status, "away_pts": 10, "home_pts": 12, "clock": "H1 5:00"}
    base.update(extra)
    return base


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_only_live_games_flagged_first_then_sport_order():
    results = {
        "ncaamb": {"games": [
            _g("a", "Army", "Navy"),
            _g("b", "Temple", "Rice", flag={"state": "qualifies", "title": "Blowout under"}),
            _g("c", "Pre", "Game", status="pre"),
            _g("d", "Done", "Game", status="final"),
        ]},
        "ncaaw": {"games": [_g("e", "Ball", "Kent")]},
        "nba": {"games": [_g("f", "Bos", "Chi", detail="Q2 4:00", has_lines=True)]},
    }
    out = _run({"results": results})
    ids = [r["id"] for r in out["rows"]]
    assert ids == ["b", "a", "e", "f"], ids  # flagged first, then men's, women's, NBA; no pre or final
    assert out["ns"] == ["Men's college 1"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_row_text_names_the_book_and_never_invents_a_line():
    results = {"ncaamb": {"games": [
        _g("1", "A", "B", quote={"fanatics": True, "line": 150.5, "over": -110, "under": -110, "age_s": 30}),
        _g("2", "C", "D", quote={"fanatics": False, "book": "DraftKings", "line": 140.5, "over": -105, "under": -115}),
        _g("3", "E", "F"),
        _g("4", "G", "H", quote={"stale": True, "age_s": 400}),
    ]}, "nhl": {"games": [_g("5", "X", "Y", has_lines=False)]}}
    rows = {r["id"]: r["line"] for r in _run({"results": results})["rows"]}
    assert rows["1"].startswith("Fanatics total 150.5 (over -110, under -110)")
    assert "not Fanatics" in rows["2"] and "Fanatics: none" in rows["2"]
    assert "check your screen" in rows["3"]
    assert "not shown" in rows["4"]
    assert rows["5"] == "No lines saved for this game yet"


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_missing_leagues_are_skipped_without_error():
    out = _run({"results": {"ncaamb": None, "nba": {"games": []}}})
    assert out == {"rows": [], "ns": []}


def test_the_desk_is_off_by_default_and_writes_nothing():
    src = JS.read_text(encoding="utf-8")
    assert 'localStorage.getItem("syDesk") === "1"' in src and "if (!enabled()) return;" in src
    assert "POST" not in src and "method:" not in src  # reads only
    assert CSS.exists() and "@container" in CSS.read_text(encoding="utf-8")
