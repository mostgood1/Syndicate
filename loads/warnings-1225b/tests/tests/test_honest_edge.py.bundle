"""Honest pregame edge, PAGE PART ONLY (load commit): shown by default, off with SYNDICATE_BOARD_HONEST_EDGE=off."""
from __future__ import annotations

from syndicate.features.shared import honest_edge as he


# --- the page: read-time, web only ------------------------------------------


def test_blueprint_helper_is_none_off_and_carries_the_shift_on(monkeypatch):
    from syndicate.blueprints import intelligence as bp

    monkeypatch.delenv(he.STAMP_ENV, raising=False)
    assert bp._board_honest_edge() == {"a": he.SHIFT_A, "b": he.SHIFT_B}
    monkeypatch.setenv(he.STAMP_ENV, "off")
    assert bp._board_honest_edge() is None


def test_page_js_matches_python_and_shows_nothing_when_off():
    import json
    import shutil
    import subprocess
    from pathlib import Path

    import pytest

    if shutil.which("node") is None:
        pytest.skip("node not on PATH")
    html = (Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")
    start = html.index("  function honestEdgeValue(item) {")
    end = html.index("  function renderBlotterEv(item) {")
    block = html[start:end]
    script = """
    function itemQuote(i){return (i&&i.quote)||null;}
    function numeric(v){if(v===null||v===undefined||v==="")return null;const p=Number(v);return Number.isFinite(p)?p:null;}
    function firstNumeric(...vs){for(const v of vs){const p=numeric(v);if(p!==null)return p;}return null;}
    function evVsFairValue(i){return firstNumeric(i&&i.ev_vs_fair_pct, itemQuote(i)&&itemQuote(i).ev_pct);}
    function evNetValue(i){return numeric(i&&i.ev_net_pct);}
    function evFeeCharged(i){return evNetValue(i)!==null && String((i&&i.fee_basis)||"none")!=="none";}
    function itemIsLiveForPriceAge(i){return String(i.market_state||"")==="live";}
    function escapeHtml(s){return String(s);}
    let BOARD_HONEST_EDGE = null;
    """ + block + """
    const row = {quote:{price:-110, fair_probability:0.5262}};
    const out = {off: honestEdgeValue(row), offHtml: renderBlotterHonestEdge(row)};
    BOARD_HONEST_EDGE = %s;
    out.on = honestEdgeValue(row); out.html = renderBlotterHonestEdge(row);
    const ex = {quote:{price:-110, fair_probability:0.5262}, ev_vs_fair_pct:2.0, ev_net_pct:0.5, fee_basis:"kalshi"};
    out.fee = honestEdgeValue(ex);
    out.feeNoNet = honestEdgeValue({quote:{price:-110, fair_probability:0.5262}, ev_vs_fair_pct:2.0, fee_basis:"kalshi"});
    out.live = honestEdgeValue({quote:{price:-110, fair_probability:0.5262}, market_state:"live"});
    console.log(JSON.stringify(out));
    """ % json.dumps({"a": he.SHIFT_A, "b": he.SHIFT_B})
    res = json.loads(subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout)
    assert res["off"] is None and res["offHtml"] == "" and res["live"] is None
    assert abs(res["on"] - he.honest_ev_pct(-110, 0.5262)) < 1e-3 and "after normal closing drift" in res["html"]
    assert abs(res["fee"] - (res["on"] - 1.5)) < 1e-6 and abs(res["feeNoNet"] - res["on"]) < 1e-6
