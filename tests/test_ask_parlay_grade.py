"""Ask's logged bets graded from the manual ledger: a ticket counts once; void legs drop out; boosts; read-only."""

from __future__ import annotations

import pytest

import syndicate.features.shared.ask_parlay_grade as g


def _parlay(rid="ask:p1", odds=600, stake=10.0, legs=None, boosted=False, joint_p=None):
    return {"id": rid, "bet_type": "parlay", "odds": odds, "stake": stake,
            "features_snapshot": {"source": "ask", "boosted": boosted, "joint_p": joint_p, "legs": legs or []}}


def _leg(result=None, price=200, pid="x"):
    return {"pick_id": pid, "result": result, "american_price": price}


def test_all_legs_won_pays_the_received_price():
    row = g.grade_parlay(_parlay(legs=[_leg("won"), _leg("won", 150), _leg("won", 100)], odds=700))
    assert row["result"] == "won" and row["pnl"] == pytest.approx(10 * 7.0)


def test_any_lost_leg_loses_even_with_open_legs():
    row = g.grade_parlay(_parlay(legs=[_leg("lost"), _leg(None), _leg("void")]))
    assert row["result"] == "lost" and row["pnl"] == -10.0


def test_open_while_a_leg_is_unresolved():
    assert g.grade_parlay(_parlay(legs=[_leg("won"), _leg(None)]))["result"] == "open"


def test_void_leg_drops_out_and_is_repriced_from_remaining_legs():
    # legs +100 (2.0) and +200 (3.0): full 6.0; void the +200 leg -> remaining 2.0
    row = g.grade_parlay(_parlay(legs=[_leg("won", 100), _leg("push", 200)], odds=500))
    assert row["result"] == "won" and row["pnl"] == pytest.approx(10 * (2.0 - 1.0)) and row["recomputed"]


def test_boost_is_kept_on_a_repriced_ticket():
    # unboosted 6.0, received 7.5 (boost x1.25); void the +200 leg -> 2.0 * 1.25 = 2.5
    row = g.grade_parlay(_parlay(legs=[_leg("won", 100), _leg("void", 200)], odds=650, boosted=True))
    assert row["pnl"] == pytest.approx(10 * (2.0 * (7.5 / 6.0) - 1.0))


def test_all_void_is_a_push_and_unpriced_void_is_ungradable():
    assert g.grade_parlay(_parlay(legs=[_leg("void"), _leg("push")]))["result"] == "push"
    legs = [_leg("won"), {"pick_id": "y", "result": "void"}]
    assert g.grade_parlay(_parlay(legs=legs))["result"] == "ungradable"


def test_a_ticket_counts_once_and_the_latest_record_wins():
    first, second = _parlay(legs=[_leg(None)]), _parlay(legs=[_leg("won")], odds=200)
    out = g.summarize([first, second, _parlay(rid="ask:p2", legs=[_leg("lost")])])
    assert out["logged_parlay"]["n"] == 2 and out["logged_parlay"]["won"] == 1 and out["logged_parlay"]["lost"] == 1


def test_non_ask_and_slip_records_are_ignored():
    slip = {"id": "slip:abc", "odds": -110, "stake": 10, "features_snapshot": {"source": "bet_slip"}}
    other = {"id": "ask:z", "odds": -110, "stake": 10, "features_snapshot": {"source": "bet_slip"}}
    assert g.select_ask([slip, other]) == []


def test_resolver_supplies_leg_results_and_summary_has_no_stakes():
    table = {"a": "won", "b": "won"}
    legs = [{"pick_id": "a", "american_price": 100}, {"pick_id": "b", "american_price": 100}]
    out = g.summarize([_parlay(legs=legs, odds=300, joint_p=0.3)], resolver=lambda leg: table.get(leg["pick_id"]))
    p = out["logged_parlay"]
    assert p["won"] == 1 and p["leg_hit_rate"] == 1.0 and p["mean_joint_p"] == 0.3 and p["joint_hit_rate"] == 1.0
    flat = repr(out)
    assert "stake" not in flat and "ask:p1" not in flat


def test_single_grades_like_a_slip_bet():
    rec = {"id": "ask:s1", "bet_type": "straight", "odds": -110, "stake": 11.0, "result": "won", "features_snapshot": {"source": "ask"}}
    assert g.grade_single(rec)["pnl"] == pytest.approx(10.0)
    assert g.summarize([rec])["logged"]["roi_pct"] == pytest.approx(90.91, abs=0.01)


def test_unreadable_ledger_is_empty_not_a_crash(tmp_path):
    assert g.ask_records(ledger_path=tmp_path / "missing.json") == []
