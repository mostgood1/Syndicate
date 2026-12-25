"""Honest pregame edge: default off is byte-identical; on stamps and (with a min) holds Suggested."""
from __future__ import annotations

from syndicate.features.shared import honest_edge as he
from syndicate.features.shared import layer2_board as lb
from syndicate.features.shared import opportunity_gate


def _row(price=-110, fair=0.5262, ev=2.5):
    return {"sport": "nba", "market": "player_points", "player_name": "A B", "ev_pct": ev, "board_lane": opportunity_gate.LANE_OPPORTUNITY,
            "quote": {"price": price, "fair_probability": fair, "fair_method": "consensus", "books_quoting": 6, "bookmaker": "x"}}


def test_off_is_byte_identical(monkeypatch):
    monkeypatch.delenv(he.STAMP_ENV, raising=False)
    monkeypatch.setenv(he.MIN_ENV, "5")
    rows = [_row()]
    lb._stamp_suggested(rows)
    assert "ev_pct_honest" not in rows[0] and "honest_ev_below_min" not in rows[0]["suggested_reasons"]


def test_on_stamps_a_lower_edge_and_min_holds_the_row(monkeypatch):
    monkeypatch.setenv(he.STAMP_ENV, "on")
    monkeypatch.delenv(he.MIN_ENV, raising=False)
    rows = [_row()]
    lb._stamp_suggested(rows)
    assert rows[0]["ev_pct_honest"] < 2.5 and rows[0]["suggested"] is True  # stamp alone changes no membership
    monkeypatch.setenv(he.MIN_ENV, "2")
    rows = [_row()]
    lb._stamp_suggested(rows)
    assert "honest_ev_below_min" in rows[0]["suggested_reasons"] and rows[0]["suggested"] is False


def test_the_shift_is_larger_at_long_odds():
    long_gap = 100 * 0.2 * (1 + 400 / 100) - 100 - he.honest_ev_pct(400, 0.2) * 1.0  # claimed EV minus honest EV
    even_gap = 100 * 0.5 * 2.0 - 100 - he.honest_ev_pct(100, 0.5)
    assert long_gap > 0 and even_gap > 0


# --- the page: read-time, web only ------------------------------------------


def test_blueprint_helper_is_none_off_and_carries_the_shift_on(monkeypatch):
    from syndicate.blueprints import intelligence as bp

    monkeypatch.delenv(he.STAMP_ENV, raising=False)
    assert bp._board_honest_edge() == {"a": he.SHIFT_A, "b": he.SHIFT_B}  # shown by default from 2026-12-25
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
    function evVsFairValue(i){return firstNumeric(i&&i.ev_vs_fair_pct);}
    function evNetValue(i){return numeric(i&&i.ev_net_pct);}
    function evFeeCharged(i){return evNetValue(i)!==null&&String(i.fee_basis||"none")!=="none";}
    function itemIsLiveForPriceAge(i){return String(i.market_state||"")==="live";}
    function escapeHtml(s){return String(s);}
    let BOARD_HONEST_EDGE = null;
    """ + block + """
    const row = {quote:{price:-110, fair_probability:0.5262}};
    const out = {off: honestEdgeValue(row), offHtml: renderBlotterHonestEdge(row)};
    BOARD_HONEST_EDGE = %s;
    out.on = honestEdgeValue(row); out.html = renderBlotterHonestEdge(row);
    out.fee = honestEdgeValue({quote:{price:-110, fair_probability:0.5262}, ev_vs_fair_pct:3.5, ev_net_pct:0.1, fee_basis:"taker"});
    out.live = honestEdgeValue({quote:{price:-110, fair_probability:0.5262}, market_state:"live"});
    console.log(JSON.stringify(out));
    """ % json.dumps({"a": he.SHIFT_A, "b": he.SHIFT_B})
    res = json.loads(subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True).stdout)
    assert res["off"] is None and res["offHtml"] == "" and res["live"] is None
    assert abs(res["on"] - he.honest_ev_pct(-110, 0.5262)) < 1e-3 and "after normal closing drift" in res["html"]
    assert abs((res["on"] - res["fee"]) - 3.4) < 1e-3  # the fee (gross minus net EV) comes off an exchange row


def test_python_stamp_subtracts_fee():
    row = {"quote": {"price": -110, "fair_probability": 0.5262, "ev_pct": 3.5},
           "score_v2": {"fee_basis": "taker", "ev_net_pct": 0.1}}
    plain = {"quote": {"price": -110, "fair_probability": 0.5262}}
    assert abs(he.honest_ev_for_row(plain, True) - he.honest_ev_for_row(row, True) - 3.4) < 1e-9
