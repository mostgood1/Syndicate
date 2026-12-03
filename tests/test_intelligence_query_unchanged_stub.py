"""The board query's "you already hold this board" stub (lane surface-consistency-oversight, 2026-12-02).

The board page polls `/api/intelligence/query` every 60 s and re-downloaded the whole board (~4-5 MB gzip) each
tick only to find the hash unchanged and drop it unrendered. The page now sends `known_response_hash` +
`known_state_last_updated`; when both match, the server answers with a small stub. Opt-in: a request without them
gets the full response, byte for byte as before. Run against the real combined-board exit with the recorded board.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from syndicate.blueprints import intelligence as intel
from tests.test_intelligence_query_serialize_once import PAGE_BODY, SWITCH, _post, app  # noqa: F401 (fixture)

ROOT = Path(__file__).resolve().parents[1]


def _full(app_, monkeypatch, switch=None):
    if switch is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, switch)
    body, _ = _post(app_, PAGE_BODY)
    return body, json.loads(body)


@pytest.mark.parametrize("switch", [None, "off"])
def test_a_caller_holding_the_board_gets_the_stub(app, monkeypatch, switch):  # noqa: F811
    raw, full = _full(app, monkeypatch, switch)
    assert "response" in full and "unchanged" not in full
    body = dict(PAGE_BODY, known_response_hash=full["response_hash"],
                known_state_last_updated=full.get("state_last_updated") or "")
    stub_raw, _ = _post(app, body)
    stub = json.loads(stub_raw)

    assert stub["unchanged"] is True and "response" not in stub
    assert stub["response_hash"] == full["response_hash"] == stub["version"]
    assert stub.get("state_last_updated") == full.get("state_last_updated")
    assert len(stub_raw) < len(raw) / 50


def test_no_known_fields_is_byte_identical_to_before(app, monkeypatch):  # noqa: F811
    """off != on: the same request without the opt-in fields is the full response."""
    raw, _ = _full(app, monkeypatch)
    again, _ = _post(app, dict(PAGE_BODY, known_response_hash="", known_state_last_updated=""))
    assert again == raw


@pytest.mark.parametrize("change", ["hash", "state", "state_absent"])
def test_any_mismatch_sends_the_full_board(app, monkeypatch, change):  # noqa: F811
    raw, full = _full(app, monkeypatch)
    body = dict(PAGE_BODY, known_response_hash=full["response_hash"],
                known_state_last_updated=full.get("state_last_updated") or "")
    if change == "hash":
        body["known_response_hash"] = "0" * 64
    elif change == "state":
        body["known_state_last_updated"] = "1999-01-01T00:00:00Z"
    else:
        body.pop("known_state_last_updated")
    out, _ = _post(app, body)
    assert out == raw


def test_the_page_sends_the_fields_only_for_a_board_it_got_from_the_api():
    html = (ROOT / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")
    fn = html[html.index("function intelligenceQueryPayload"):html.index("async function loadIntelligence")]
    assert "payload.known_response_hash = lastResponseHash" in fn
    assert re.search(r"!opts\.forceRefresh && lastResponseHash && lastApiResponseHash === lastResponseHash", fn)
    load = html[html.index("async function loadIntelligence"):]
    load = load[:load.index("document.getElementById(\"board-toolbar\")")]
    # The stub returns before anything reads json.response, and only an API render sets lastApiResponseHash.
    assert load.index("json.unchanged === true") < load.index("rehydrateAliases(json.response)")
    assert "lastApiResponseHash = responseHash;" in load
    assert intel._client_already_holds("", {}) is False  # outside a request: never a stub


# --------------------------------------------------------------------------
# `drop_by_sport` (2026-12-03): the page never reads `by_sport`, and the query sends it whole.
# --------------------------------------------------------------------------


def test_drop_by_sport_is_opt_in_and_declared(app, monkeypatch):  # noqa: F811
    raw, full = _full(app, monkeypatch)
    has = "by_sport" in full["response"] or "by_sport" in (full["response"].get("_response_aliases") or {})
    out, _ = _post(app, dict(PAGE_BODY, drop_by_sport=True))
    slim = json.loads(out)["response"]
    assert "by_sport" not in slim
    assert "by_sport" not in (slim.get("_response_aliases") or {})
    if has:
        assert slim["_dropped_lists"] == ["by_sport"]
    assert slim["ranked_all"] == full["response"]["ranked_all"]
    # off: a request without the flag is the full response, byte for byte.
    again, _ = _post(app, PAGE_BODY)
    assert again == raw


def test_drop_by_sport_happens_before_hydrate(app, monkeypatch):  # noqa: F811
    """The page's request must not pay for regating and stamping the rows it drops."""
    import syndicate.blueprints.intelligence as intel

    seen = []
    real = intel._hydrate_board_response_payload

    def spy(payload):
        seen.append("by_sport" in (payload or {}))
        return real(payload)

    monkeypatch.setattr(intel, "_hydrate_board_response_payload", spy)
    import tests.test_intelligence_query_serialize_once as so

    recorded = so._recorded_board

    def with_by_sport():
        board = recorded()
        groups = {}
        for row in board.get("ranked_all") or []:
            groups.setdefault(str(row.get("sport") or "?"), []).append(dict(row))
        board["by_sport"] = groups
        return board

    monkeypatch.setattr(so, "_recorded_board", with_by_sport)
    _post(app, dict(PAGE_BODY, drop_by_sport=True))
    _post(app, PAGE_BODY)
    assert seen == [False, True]  # off != on: without the flag hydrate still sees by_sport


def test_drop_by_sport_unit():
    from flask import Flask
    tiny = Flask("t")
    payload = {"ranked_all": [1], "by_sport": {"nba": [1]}, "_response_aliases": {"by_sport": "x", "a": "b"}}
    with tiny.test_request_context(json={"drop_by_sport": True}):
        out = intel._drop_by_sport_if_requested(payload)
    assert "by_sport" not in out and out["_response_aliases"] == {"a": "b"} and out["_dropped_lists"] == ["by_sport"]
    assert "by_sport" in payload, "the caller's dict is not mutated"
    with tiny.test_request_context(json={}):
        assert intel._drop_by_sport_if_requested(payload) is payload
    assert intel._drop_by_sport_if_requested(payload) is payload  # outside a request


def test_the_page_asks_for_it_and_reads_by_sport_nowhere_else():
    html = (ROOT / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")
    fn = html[html.index("function intelligenceQueryPayload"):html.index("async function loadIntelligence")]
    assert "drop_by_sport: true" in fn
    code = [ln for ln in html.splitlines() if "by_sport" in ln and not ln.strip().startswith("//")]
    assert code == [ln for ln in code if "__group_ranked_all_by_sport__" in ln or "drop_by_sport: true" in ln]
    assert any("__group_ranked_all_by_sport__" in ln for ln in code)
