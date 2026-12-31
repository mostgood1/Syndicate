"""Top plays by stage (display only, default off): the config is None when off, the words come from the registry, the selection rules hold under node."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from syndicate.features.shared import signal_rules as sr
from syndicate.features.shared import top_plays_stage as tps

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "syndicate" / "static" / "shared" / "top_plays_stage.js"
NODE = shutil.which("node")


def test_off_when_absent_or_other(monkeypatch):
    monkeypatch.delenv(tps.SWITCH, raising=False)
    assert tps.config() is None
    monkeypatch.setenv(tps.SWITCH, "0")
    assert tps.config() is None


def test_on_reads_the_registry(monkeypatch):
    monkeypatch.setenv(tps.SWITCH, "on")
    cfg = tps.config()
    vocab = sr.load()["definitions"]["stage"]["vocabulary"]
    assert cfg["words"]["watch"] == vocab["watch"] and cfg["words"]["place"] == vocab["place"]
    assert cfg["rule"]["stage"] == sr.stage_of("board_suggested")
    assert cfg["colour"]["watch"] == sr.COLOUR["watch"]


def _select(items, tab="sport"):
    cfg = {"words": {"watch": "Watch", "opportunity": "Opportunity", "place": "Place this bet"}, "rule": {"stage": "watch"}, "max_watch": 6}
    script = "const t=require(%s);const p=JSON.parse(process.argv[1]);process.stdout.write(JSON.stringify(t.select(p.items,p.cfg,p.tab,10)));" % json.dumps(str(JS))
    r = subprocess.run([NODE, "-e", script, json.dumps({"items": items, "cfg": cfg, "tab": tab})], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_selection_rules():
    items = [
        {"id": "a", "sim_view": "contradicts", "sport_reason": "x"},
        {"id": "b", "sim_view": "live_disagrees", "sport_reason": "x"},
        {"id": "c", "sheet_verdict": {"kind": "not_a_bet"}, "sport_reason": "x"},
        {"id": "d"},
        {"id": "e", "sport_reason": "Starting QB out"},
        {"id": "f", "signal_stage": {"stage": "opportunity"}},
    ]
    out = _select(items)
    assert [c["item"]["id"] for c in out["cards"]] == ["f", "e"]
    assert out["dropped"] == {"sim": 2, "not_a_bet": 1, "no_reason": 1}


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_empty_row_says_why_and_agree_tab_carries_note():
    out = _select([{"id": "d"}, {"id": "a", "sim_view": "contradicts"}], tab="agree")
    assert out["cards"] == [] and "No bet is at Opportunity" in out["empty"]
    assert "no sport reason" in out["empty"] and "sim disagrees" in out["empty"]
    assert "no edge" in out["note"]


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_watch_capped_and_fanatics_only_when_row_carries_prices():
    items = [{"id": str(i), "sport_reason": "r", "fanatics_line": {"has": False}} for i in range(9)]
    out = _select(items)
    assert len(out["cards"]) == 6 and out["cards"][0]["fanatics"] == {"has": False}
    assert _select([{"id": "z", "sport_reason": "r"}])["cards"][0]["fanatics"] is None
    got = _select([{"id": "y", "sport_reason": "r", "fanatics_line": {"line": 4.5, "price": -110}}])["cards"][0]["fanatics"]
    assert got == {"has": True, "price": {"line": 4.5, "price": -110}}


def test_the_stage_script_never_reads_a_field_the_served_strip_drops():
    from syndicate.blueprints import intelligence as intel

    text = JS.read_text(encoding="utf-8")
    for name in intel._UNCONSUMED_QUOTE_FIELDS:
        assert not re.search(rf"\.{name}\b|[\"']{name}[\"']", text), name


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_tag_is_short_reason_own_line_and_fanatics_line_and_price():
    script = ("const t=require(%s);process.stdout.write(JSON.stringify([t.badgeText({stage:'watch',reason:'r'},{words:{watch:'Watch'}}),"
              "t.reasonLine({reason:'r'}),t.fanaticsText({has:true,price:{line:4.5,price:-110}}),t.fanaticsText({has:true,price:-110}),t.fanaticsText({has:false})]));" % json.dumps(str(JS)))
    r = subprocess.run([NODE, "-e", script], capture_output=True, text=True, timeout=30)
    assert json.loads(r.stdout) == ["Watch", "r", "Fanatics 4.5 -110", "Fanatics -110", "No Fanatics line"]
