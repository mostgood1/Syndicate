"""scripts/live_edge_prereg_1222.py: rule membership (post-offset flags only), sample floor, grade-date refusal."""
from __future__ import annotations

import json

from scripts import live_edge_prereg_1222 as pr


def _f(**kw):
    base = {"sport": "wncaab", "family": "total", "segment": "full", "date": "2026-12-23", "side": "over",
            "event_id": "e", "espn_event_id": "g1", "hit": True, "p_model_side": 0.65, "p_fair_side": 0.5,
            "edge_pp": 15.0, "quote_age_seconds": 12.0, "recorded_at": "2026-12-23T01:00:30+00:00"}
    base.update(kw)
    return base


def test_rule_membership_and_window():
    rule = pr.RULES["B1F"][1]
    assert rule(_f()) and rule(_f(edge_pp=-12.0)) and rule(_f(edge_pp=12.0, quote_age_seconds=30.0))
    assert rule(_f(recorded_at="2026-12-22T09:39:00Z", date="2026-12-22"))
    for bad in (dict(edge_pp=11.99), dict(quote_age_seconds=30.1), dict(quote_age_seconds=None), dict(family="spread"),
                dict(segment="h2"), dict(sport="nba"), dict(sport="ncaab"), dict(date="2026-12-21"),
                dict(date="2027-01-05"), dict(recorded_at="2026-12-22T09:38:59+00:00", date="2026-12-22"),
                dict(recorded_at=None), dict(recorded_at="not a time")):
        assert not rule(_f(**bad)), bad


def test_sample_floor_is_stated_and_thin_below_it(tmp_path):
    assert pr.MIN_GAMES == 100
    rows = [_f(espn_event_id=f"g{i}") for i in range(30)]
    out = pr.grade(rows, count_only=False)["B1F"]
    assert out["verdict"] == "THIN" and out["min_games"] == 100


def test_count_only_prints_no_outcome_and_grade_refuses_before_date(tmp_path, capsys):
    path = tmp_path / "ctx.jsonl"
    path.write_text("\n".join(json.dumps(_f(espn_event_id=f"g{i}")) for i in range(5)), encoding="utf-8")
    assert pr.main(["--context", str(path), "--today", "2027-01-04"]) == 2
    assert pr.main(["--context", str(path), "--count-only", "--today", "2026-12-23"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rules"]["B1F"] == {"label": pr.RULES["B1F"][0], "flags": 5, "games": 5, "min_games": 100}
    assert "hit" not in json.dumps(out["rules"]).replace("hit_", "")
    assert pr.main(["--context", str(path), "--today", "2027-01-05"]) == 0
