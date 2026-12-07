"""Shadow scorecard v2: the grader sees the earliest sighting that carries a model number."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from syndicate.features.shared import model_scorecard_v2 as v2

CT = "2026-11-28T20:00:00Z"


def _rec(t, me=None, k="ncaaf|e1|h2h|home||full|", gs="pregame"):
    r = {"sport": "ncaaf", "k": k, "t": t, "ct": CT, "gs": gs, "px": -120, "fp": 0.55}
    if me is not None:
        r["me"] = me
    return r


def test_sightings_before_the_first_model_number_are_dropped():
    recs = [_rec("2026-11-22T10:00:00Z"), _rec("2026-11-23T10:00:00Z", me=4.0), _rec("2026-11-24T10:00:00Z", me=2.0)]
    kept = v2.earliest_with_model(recs)
    assert [r["t"] for r in kept] == ["2026-11-23T10:00:00Z", "2026-11-24T10:00:00Z"]
    assert min(kept, key=lambda r: r["t"])["me"] == 4.0, "the grader's earliest pick now carries me"


def test_a_group_with_no_model_number_is_left_whole():
    recs = [_rec("2026-11-22T10:00:00Z"), _rec("2026-11-23T10:00:00Z")]
    assert v2.earliest_with_model(recs) == recs


def test_groups_are_per_key_and_phase():
    other = _rec("2026-11-21T10:00:00Z", k="ncaaf|e1|h2h|away||full|")
    live = _rec("2026-11-28T20:30:00Z", gs="live")
    recs = [_rec("2026-11-22T10:00:00Z"), _rec("2026-11-23T10:00:00Z", me=1.0), other, live]
    kept = v2.earliest_with_model(recs)
    assert other in kept and live in kept and len(kept) == 3


def test_wrap_grade_reaches_the_grader_with_the_filtered_records():
    seen = {}

    def grade(records, chips, **kw):
        seen["records"] = list(records)
        return [], {}

    recs = [_rec("2026-11-22T10:00:00Z"), _rec("2026-11-23T10:00:00Z", me=4.0)]
    v2.wrap_grade(grade)(recs, {}, today="2026-12-01")
    assert len(seen["records"]) == 1, "off != on: v1 would hand the grader both sightings"


def test_v2_signature_wraps_v1_and_changes_with_the_variant():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "scripts"))
    spec = importlib.util.spec_from_file_location("pub_v2_t", root / "scripts" / "publish_model_scorecard_v2.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    v1 = json.dumps({"scorecard": 1, "core_code": "abc"}, sort_keys=True)
    sig = json.loads(mod.v2_signature(v1))
    assert sig["v1"] == json.loads(v1) and sig["variant"] == v2.VARIANT and sig["filter_code"]
    assert v2.STATE_PATH != __import__("syndicate.features.shared.model_scorecard", fromlist=["x"]).STATE_PATH
