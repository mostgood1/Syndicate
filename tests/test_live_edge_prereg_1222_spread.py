"""scripts/live_edge_prereg_1222_spread.py: membership, team-keyed first sighting, floor, grade-date refusal, next-quote read."""
from __future__ import annotations

import json

from scripts import live_edge_prereg_1222_spread as pr


def _f(**kw):
    base = {"sport": "ncaab", "family": "spread", "segment": "full", "date": "2026-12-23", "side": "home",
            "event_id": "e1", "espn_event_id": "g1", "line": -4.5, "hit": True, "p_model_side": 0.65,
            "p_fair_side": 0.5, "edge_pp": 15.0, "quote_age_seconds": 12.0, "state_home_score": 30,
            "state_away_score": 28, "final_home": 80, "final_away": 70,
            "recorded_at": "2026-12-23T01:00:30+00:00"}
    base.update(kw)
    return base


def test_rule_membership_and_window():
    assert pr._s2f(_f()) and pr._s2f(_f(edge_pp=-10.0)) and pr._s2f(_f(quote_age_seconds=30.0))
    assert pr._s2f(_f(recorded_at="2026-12-22T21:00:00Z", date="2026-12-22"))
    for bad in (dict(edge_pp=9.99), dict(quote_age_seconds=30.1), dict(quote_age_seconds=None), dict(family="spread_alt"),
                dict(family="total"), dict(segment="h2"), dict(sport="wncaab"), dict(date="2026-12-21"),
                dict(date="2027-01-05"), dict(recorded_at="2026-12-22T20:59:59+00:00", date="2026-12-22"),
                dict(recorded_at=None)):
        assert not pr._s2f(_f(**bad)), bad


def test_first_sighting_is_keyed_by_team_across_a_label_flip():
    a = _f(home_team="Duke", away_team="UNC", side="home", line=-4.5, recorded_at="2026-12-23T01:00:00+00:00")
    flipped = _f(home_team="UNC", away_team="Duke", side="away", line=4.5, recorded_at="2026-12-23T01:05:00+00:00")
    other_team = _f(home_team="UNC", away_team="Duke", side="home", line=4.5, recorded_at="2026-12-23T01:06:00+00:00")
    rows, removed = pr.select([flipped, a, other_team])
    assert removed == 1 and {r["recorded_at"] for r in rows} == {a["recorded_at"], other_team["recorded_at"]}
    # different lines for the same team are separate first sightings, as in the grader
    rows, removed = pr.select([a, _f(home_team="Duke", away_team="UNC", side="home", line=-5.5)])
    assert removed == 0 and len(rows) == 2


def test_floor_and_refusal(tmp_path, capsys):
    assert pr.MIN_GAMES == 100
    out = pr.grade([_f(espn_event_id=f"g{i}") for i in range(30)], count_only=False)["S2F"]
    assert out["verdict"] == "THIN" and out["min_games"] == 100
    path = tmp_path / "ctx.jsonl"
    path.write_text("\n".join(json.dumps(_f(espn_event_id=f"g{i}")) for i in range(5)), encoding="utf-8")
    assert pr.main(["--context", str(path), "--today", "2027-01-04"]) == 2
    assert pr.main(["--context", str(path), "--count-only", "--today", "2026-12-23"]) == 0
    res = json.loads(capsys.readouterr().out)["rules"]["S2F"]
    assert res == {"label": pr.LABEL, "flags": 5, "games": 5, "duplicate_flags_removed": 0, "min_games": 100}
    assert pr.main(["--context", str(path), "--today", "2027-01-05"]) == 0


def test_next_quote_read_uses_the_home_frame_and_the_flag_side(tmp_path):
    day = tmp_path / "ncaab_source" / "data" / "live_gameline_ledger"
    day.mkdir(parents=True)
    rows = [
        {"market": "spreads", "segment": "full", "event_id": "e1", "line": -4.5, "market_fair_prob": 0.50,
         "recorded_at": "2026-12-23T01:00:30+00:00"},
        {"market": "spreads", "segment": "full", "event_id": "e1", "line": -4.5, "market_fair_prob": 0.60,
         "recorded_at": "2026-12-23T01:02:00+00:00"},
    ]
    (day / "live_gameline_ledger_2026-12-23.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    home = pr._next_quote_read([_f(side="home", hit=True)], tmp_path)
    away = pr._next_quote_read([_f(side="away", hit=True)], tmp_path)
    assert home["hit_minus_fair_pp_at_next_quote"] == 40.0 and home["median_delay_s"] == 90.0
    assert away["hit_minus_fair_pp_at_next_quote"] == 60.0
    assert pr._next_quote_read([_f()], None) == {"status": "no --ledger-root"}
