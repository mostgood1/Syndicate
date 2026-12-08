"""Normalize once (`SYNDICATE_INTEL_NORMALIZE_ONCE`, absent = off; lead from surface-consistency-oversight, 2026-12-08).

The home board's query normalized the same rows 3-4 times (`recommendations` aliases `top_opportunities`, and the
nested `response` mirror holds the same lists) and built `rationale` for rows whose rationale the route then drops.
On must serve the same bytes as off, after the route's own drop.
"""

from __future__ import annotations

import copy
import json

from syndicate.blueprints import intelligence as bp
from syndicate.features import intelligence as intel

ENV = intel.NORMALIZE_ONCE_ENV


def _response():
    rows = [{"name": f"Player {i} Over 1.5", "pick": "Over 1.5", "market": "player_points", "sport": "nba",
             "edge": 0.03, "odds": "+110", "candidate_type": "prop", "detail": f"row {i}"} for i in range(5)]
    resp = {"top_opportunities": rows, "recommendations": rows, "top_live_opportunities": rows[:2]}
    resp["response"] = dict(resp)                     # the route's mirror: the same list objects
    return resp


def _count_rationale(monkeypatch):
    calls = []
    real = intel._candidate_rationale

    def counting(c):
        calls.append(1)
        return real(c)

    monkeypatch.setattr(intel, "_candidate_rationale", counting)
    return calls


def _served(resp):
    resp = dict(resp)
    resp.pop("response", None)
    return json.dumps(bp._drop_unconsumed_row_diagnostics(resp), sort_keys=True, default=str)


def test_on_normalizes_each_row_once_with_the_same_output(monkeypatch):
    calls = _count_rationale(monkeypatch)
    monkeypatch.delenv(ENV, raising=False)
    off = intel._attach_intelligence_response_aliases(_response())
    off_calls = len(calls)
    calls.clear()
    monkeypatch.setenv(ENV, "1")
    on = intel._attach_intelligence_response_aliases(_response())
    assert off_calls == 5 * 2 + 2 + 5 * 2 + 2 and len(calls) == 5      # 24 normalizations -> 5 distinct rows
    for key in ("top_opportunities", "recommendations", "top_live_opportunities"):
        assert on[key] == off[key] and on["response"][key] == off["response"][key]
    assert on["top_opportunities"][0] is not on["recommendations"][0]      # each list keeps its own dicts


def test_skip_rationale_serves_the_same_bytes_after_the_drop(monkeypatch):
    calls = _count_rationale(monkeypatch)
    monkeypatch.delenv(ENV, raising=False)
    off = intel._attach_intelligence_response_aliases(_response(), skip_rationale=True)   # off ignores the hint
    assert calls and all(r.get("rationale") for r in off["top_opportunities"])
    calls.clear()
    monkeypatch.setenv(ENV, "1")
    on = intel._attach_intelligence_response_aliases(_response(), skip_rationale=True, skip_rationale_nested=True)
    assert calls == [] and not any(r.get("rationale") for r in on["top_opportunities"])
    assert _served(on) == _served(off)


def test_a_rationale_already_present_is_kept(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    resp = _response()
    resp["top_opportunities"] = [dict(resp["top_opportunities"][0], rationale="kept")]
    out = intel._attach_intelligence_response_aliases(copy.deepcopy(resp), skip_rationale=True)
    assert out["top_opportunities"][0]["rationale"] == "kept"


def test_a_served_mirror_keeps_its_rationale(monkeypatch):
    """Surfaces review of PR 231: drop on, slim off, and a mirror the route did not build is SERVED, and the drop
    never touches it. The route passes skip_rationale_nested=False there, so the mirror reads as it did off."""
    monkeypatch.delenv(ENV, raising=False)
    off = intel._attach_intelligence_response_aliases(_response())
    monkeypatch.setenv(ENV, "1")
    on = intel._attach_intelligence_response_aliases(_response(), skip_rationale=True, skip_rationale_nested=False)
    for key in ("top_opportunities", "recommendations", "top_live_opportunities"):
        assert on["response"][key] == off["response"][key]
        assert all(r["rationale"] for r in on["response"][key])
    assert not any(r.get("rationale") for r in on["top_opportunities"])
    both = intel._attach_intelligence_response_aliases(_response(), skip_rationale=True, skip_rationale_nested=True)
    assert not any(r.get("rationale") for r in both["response"]["top_opportunities"])
