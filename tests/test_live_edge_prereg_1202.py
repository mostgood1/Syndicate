"""scripts/live_edge_prereg_1202.py: rule membership, window, verdict order, grade-date refusal."""
from __future__ import annotations

import json

from scripts import live_edge_prereg_1202 as pr


def _f(**kw):
    base = {"sport": "ncaab", "family": "total", "segment": "full", "date": "2026-12-05", "side": "over",
            "in_bonus": "over 1", "event_id": "e", "espn_event_id": "g1", "hit": True,
            "p_model_side": 0.6, "p_fair_side": 0.5, "edge_pp": 10.0}
    base.update(kw)
    return base


def test_rule_membership_and_window():
    r1 = pr.RULES["R1"][1]
    assert r1(_f())
    assert not r1(_f(in_bonus="over 0"))
    assert not r1(_f(side="under", in_bonus="under 2"))
    assert not r1(_f(date="2026-12-01"))  # before the window: training data
    assert not r1(_f(date="2026-12-16"))
    assert not r1(_f(segment="h1"))
    assert pr.RULES["R2"][1](_f(sport="wncaab", side="under", in_bonus="under 1"))
    assert pr.RULES["R3"][1](_f(sport="wncaab", run_2min=1.5)) and not pr.RULES["R3"][1](_f(run_2min=1.49))
    assert pr.RULES["R4"][1](_f(family="ml", margin_for_flag=3)) and not pr.RULES["R4"][1](_f(family="ml", margin_for_flag=2))
    assert pr.RULES["R5"][1](_f(sport="nba", family="spread", margin_for_flag=0))
    assert not pr.RULES["R5"][1](_f(sport="nba", family="spread", margin_for_flag=1))


def test_verdict_order():
    assert pr.verdict({"games": 10, "hit_minus_fair_pp": 9, "hit_minus_fair_pp_ci": [1, 15]}, 30) == "THIN"
    assert pr.verdict({"games": 50, "hit_minus_fair_pp": 5, "hit_minus_fair_pp_ci": [0.5, 9]}, 30) == "PASS"
    assert pr.verdict({"games": 50, "hit_minus_fair_pp": 2.0, "hit_minus_fair_pp_ci": [0.5, 3.5]}, 30) == "OPEN"
    assert pr.verdict({"games": 50, "hit_minus_fair_pp": 0.0, "hit_minus_fair_pp_ci": [-3, 2.3]}, 30) == "FAIL"


def test_count_only_prints_no_outcome_and_grade_refuses_before_date(tmp_path, capsys):
    path = tmp_path / "ctx.jsonl"
    path.write_text("\n".join(json.dumps(_f(espn_event_id=f"g{i}")) for i in range(5)), encoding="utf-8")
    assert pr.main(["--context", str(path), "--today", "2026-12-10"]) == 2
    assert pr.main(["--context", str(path), "--count-only", "--today", "2026-12-10"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["rules"]["R1"] == {"label": pr.RULES["R1"][0], "flags": 5, "games": 5, "min_games": 100}
    assert "hit" not in json.dumps(out["rules"]).replace("hit_", "")
    assert pr.main(["--context", str(path), "--today", "2026-12-16"]) == 0
