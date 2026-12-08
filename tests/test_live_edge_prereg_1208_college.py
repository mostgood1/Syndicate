"""scripts/live_edge_prereg_1208_college.py: rule membership, window, grade-date refusal."""
from __future__ import annotations

import json

from scripts import live_edge_prereg_1208_college as pr


def _f(**kw):
    base = {"sport": "ncaab", "family": "spread", "segment": "full", "date": "2026-12-10", "side": "home",
            "event_id": "e", "espn_event_id": "g1", "hit": True, "p_model_side": 0.65, "p_fair_side": 0.5,
            "edge_pp": 15.0, "quote_age_seconds": 12.0, "state_period": 2.0,
            "recorded_at": "2026-12-10T02:00:30+00:00", "live_state_as_of": "2026-12-10T02:00:00+00:00"}
    base.update(kw)
    return base


def test_rule_membership_and_window():
    s1, s2 = pr.RULES["S1"][1], pr.RULES["S2"][1]
    assert s1(_f()) and s2(_f())
    assert not s1(_f(state_period=1.0)) and s2(_f(state_period=1.0))
    assert s1(_f(state_period=3.0))  # overtime counts
    assert not s1(_f(state_period=None)) and s2(_f(state_period=None))
    for bad in (dict(edge_pp=9.99), dict(quote_age_seconds=30.1), dict(quote_age_seconds=None), dict(family="spread_alt"),
                dict(family="total"), dict(segment="h2"), dict(sport="wncaab"), dict(date="2026-12-07"),
                dict(date="2026-12-22")):
        assert not s1(_f(**bad)) and not s2(_f(**bad)), bad


def test_count_only_prints_no_outcome_and_grade_refuses_before_date(tmp_path, capsys):
    path = tmp_path / "ctx.jsonl"
    path.write_text("\n".join(json.dumps(_f(espn_event_id=f"g{i}")) for i in range(5)), encoding="utf-8")
    assert pr.main(["--context", str(path), "--today", "2026-12-21"]) == 2
    assert pr.main(["--context", str(path), "--count-only", "--today", "2026-12-10"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rules"]["S1"] == {"label": pr.RULES["S1"][0], "flags": 5, "games": 5, "min_games": 60}
    assert "hit" not in json.dumps(out["rules"]).replace("hit_", "")
    assert pr.main(["--context", str(path), "--today", "2026-12-22"]) == 0


def test_strict_rules_drop_a_state_newer_than_the_quote():
    s3, s4 = pr.RULES["S3"][1], pr.RULES["S4"][1]
    assert s3(_f()) and s4(_f())                                     # quote at 02:00:18, state 02:00:00
    late = _f(live_state_as_of="2026-12-10T02:00:20+00:00")          # state newer than the quote
    assert pr.RULES["S1"][1](late) and not s3(late) and not s4(late)
    assert not s4(_f(live_state_as_of=None)) and not s4(_f(recorded_at="x"))
    assert not s3(_f(state_period=1.0)) and s4(_f(state_period=1.0))
