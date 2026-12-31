"""Registry: sound, one id per rule, sport reason required above Watch, order-path rules mirrored and pinned to bet_slip.RULES, one stage function, dedupe."""
from __future__ import annotations

from syndicate.features.shared import bet_slip
from syndicate.features.shared import signal_rules as sr


def test_registry_is_sound():
    assert sr.validate() == []


def test_every_name_maps_to_one_id():
    assert sr.canonical_id("L_ncaab_totals_first") == sr.canonical_id("G1_ncaab_totals_first") == "G1_ncaab_totals_first"
    assert sr.canonical_id("L_ncaaf_totals") == sr.canonical_id("G5_ncaaf_totals_any")
    assert sr.canonical_id("Y_wncaab_totals") == sr.canonical_id("B1_wncaab_totals_first") == "B1_wncaab_totals"   # B1 and the probation rule are one rule
    assert sr.canonical_id("nonsense") is None


def test_every_bet_slip_rule_is_in_the_registry_and_matches():
    slip = {r.id: r for r in bet_slip.RULES}
    mirrored = {r["mirror_of"].split(":", 1)[1]: r for r in sr.rules() if str(r.get("mirror_of") or "").startswith("bet_slip.RULES:")}
    assert set(slip) == set(mirrored), "a Bet slip rule is missing from the registry, or the registry names one the slip does not have"
    for rid, r in mirrored.items():
        s = slip[rid]
        assert r["scope"]["sport"] == s.sport and r["scope"]["phase"] == s.phase, rid
        if s.min_gap_pp is not None:
            t = r["trigger"]
            assert (t["min_gap_pp"], t["max_quote_age_s"], t["sighting"], t.get("from_period")) == (s.min_gap_pp, s.max_quote_age_s, s.sighting, s.from_period), rid
        assert r["status"] == {"lean": "live", "bet": "live"}.get(s.level, s.level), rid


def test_order_path_rules_are_mirrors_and_say_so():
    reads = [r for r in sr.rules() if r["order_path"] == "reads"]
    # the first six are the decision engine's; the execution caps and gates (X_*) were added from the 12-31 audit and are mirrors too
    assert {"board_suggested", "college_live_C3_C4r", "live_cell_gate_trip", "live_cell_gate_rearm", "live_maker_only", "price_ev_calibration"} <= {r["id"] for r in reads}
    assert all(r["mirror"] for r in reads)
    assert all(r["id"].startswith("X_") for r in reads if r["id"] not in {"board_suggested", "college_live_C3_C4r", "live_cell_gate_trip", "live_cell_gate_rearm", "live_maker_only", "price_ev_calibration"})


def test_no_rule_without_a_sport_reason_rises_above_watch():
    for r in sr.rules():
        if not r.get("sport_reason"):
            assert sr.stage_of(r) in ("watch", "none"), r["id"]
    # even a perfect price-based record is held at Watch with no reason
    fake = {"status": "live", "record": {"basis": "price_you_can_take", "low": 5.0}, "sport_reason": None}
    assert sr.stage_of(fake) == "watch"


def test_stage_follows_the_evidence_not_a_typed_value():
    assert sr.stage_of("G1_ncaab_totals_first") == "watch"           # consensus fair record, no sport reason
    assert sr.stage_of("S_sheet_value_nba") == "none"                  # shadow
    assert sr.stage_of("blowout_under_men", "men_fanatics_30") == "opportunity"
    assert sr.stage_of("blowout_under_men", "men_fanatics_20_29") == "watch"
    assert sr.stage_of("blowout_under_women", "women_30") == "opportunity"
    assert sr.stage_of("blowout_under_women", "women_20_29") == "watch"
    assert sr.stage_of("blowout_under_men", "men_fanatics_30", forward_passed=True) == "place"
    assert sr.stage_of("blowout_under_men", "men_fanatics_30", forward_passed=True, stopped=True) == "watch"


def test_stage_and_funnel_rows_agree_for_blowout():
    import pytest
    ssr = pytest.importorskip("syndicate.features.shared.signal_score_rules")   # lands with PR 606; the check runs once both are on main
    for g, rec in ssr.RECORDS.items():
        rid = "blowout_under_women" if g.startswith("women") else "blowout_under_men"
        reg = sr.get(rid)["groups"]
        if g in reg:
            assert reg[g]["low"] == rec["lo"] and reg[g]["games"] == rec["games"], g
            assert (sr.stage_of(rid, g) == "opportunity") == (rec["lo"] > 0), g


def test_one_stage_wins_between_a_cell_colour_and_a_rule():
    assert sr.combine_stages("opportunity", "red") == {"stage": "watch", "colour": "yellow", "conflict": "cell_red"}
    assert sr.combine_stages("opportunity", "yellow")["stage"] == "watch"
    assert sr.combine_stages("watch", "green")["stage"] == "watch"
    assert sr.combine_stages("none", "green")["stage"] == "none"
    assert sr.combine_stages("opportunity", None)["stage"] == "opportunity"


def test_dedupe_merges_aliases_and_keeps_best_line_and_every_number():
    g = "ncaab|2026-12-31|a@b"
    hits = [{"rule_id": "B1_wncaab_totals_first", "game_key": g, "market": "totals", "segment": "full", "side": "over", "line": 140.5},
            {"rule_id": "Y_wncaab_totals", "game_key": g, "market": "totals", "segment": "full", "side": "over", "line": 139.5},
            {"rule_id": "L_ncaab_totals_first", "game_key": g, "market": "spreads", "segment": "full", "side": "home", "line": -6.5}]
    out = sr.dedupe(hits)
    tot = next(e for e in out if e["market"] == "totals")
    assert tot["rules"] == ["B1_wncaab_totals"] and tot["lines"] == [139.5, 140.5] and tot["best"]["line"] == 139.5   # an over wants the lowest line
    assert len(out) == 2                                      # a total and a spread on one game stay separate


def test_opposite_sides_on_one_market_conflict_and_hold_at_watch():
    g = "ncaab|2026-12-31|a@b"
    hits = [{"rule_id": "blowout_under_men", "game_key": g, "market": "totals", "segment": "full", "side": "under", "line": 150.5, "stage": "opportunity"},
            {"rule_id": "G1_ncaab_totals_first", "game_key": g, "market": "totals", "segment": "full", "side": "over", "line": 149.5}]
    out = sr.dedupe(hits)
    assert {e["side"] for e in out} == {"under", "over"}
    assert all(e["conflict"]["kind"] == "opposite_sides" and e["stage"] == "watch" and e["colour"] == "yellow" for e in out)


def test_unknown_rule_ids_are_kept_at_watch():
    out = sr.dedupe([{"rule_id": "mystery", "game_key": "g", "market": "totals", "segment": "full", "side": "over"}])
    assert out[0]["rules"] == ["mystery"] and out[0]["stage"] == "watch"


def test_real_price_records_carry_their_interval_level_and_none_lifts_a_stage():
    n = 0
    for r in sr.rules():
        for rec in r.get("real_price_records") or []:
            n += 1
            assert rec["basis"] == "price_you_can_take" and "interval" in rec and rec["source"], r["id"]
            assert rec["interval"] in (90, 95, 97.5, None)
        if r.get("real_price_records"):
            assert sr.stage_of(r) == "watch", r["id"]       # G1, S2, B1: records at real prices, none above zero, all Watch
    assert n == 6
    assert "line_offered_now" in sr.load()["definitions"]


def test_the_rail_colour_in_the_registry_is_the_one_the_stage_gives():
    for r in sr.rules():
        col = (r.get("surfaces") or {}).get("rail")
        if col:
            assert col == sr.COLOUR[sr.stage_of(r)], r["id"]     # G1, G5, B1, S2 and the Y rules: yellow, per Amyn's 12-31 06:09Z decision


def test_every_non_signal_entry_is_a_mirror_with_its_switch_and_colours_nothing():
    for r in sr.rules():
        if r.get("kind", "signal") != "signal":
            assert r["mirror"] and r["mirror_of"] and r["switch"]["env"] is not None and "default_when_absent" in r["switch"], r["id"]
            assert sr.stage_of(r) == "none", r["id"]


def test_as_found_records_each_current_value_and_a_proposal():
    af = sr.load()["definitions"]["as_found"]
    for k in ("proven", "fresh", "fair", "push_void_roi", "price_band", "ev_floor", "suggested"):
        assert af[k].get("proposed") and af[k].get("source"), k
    assert af["proven"]["current"] and af["fresh"]["current_live_quote_age_s"]["300"]
    assert sr.load()["definitions"]["stage"]["vocabulary"]["watch"] == "Watch"


def test_failed_rules_and_unknown_ids_never_show_above_watch():
    # an id with no registry row is capped at Watch
    assert sr.stage_of("no_such_rule_anywhere") == "watch"
    for rid in ("P_nhl_player_points", "EPL_live_winner"):
        r = sr.get(rid)
        assert r and r["failed_test"] is True and r["max_stage"] == "watch" and r["order_path"] == "none"
        assert sr.stage_of(rid) == "watch"
        assert sr.stage_of(rid, forward_passed=True) == "watch"
    # even a rule that otherwise earns Opportunity is held by max_stage
    good = {"id": "x", "status": "live", "kind": "signal", "sport_reason": {"t": 1}, "record": {"basis": "price_you_can_take", "low": 5.0}, "max_stage": "watch"}
    assert sr.stage_of(good) == "watch" and sr.stage_of({**good, "max_stage": None}) == "opportunity"
    assert sr.validate() == []
    # the pregame NHL points record on file is the failed one
    assert sr.get("P_nhl_player_points")["record"]["low"] < 0 and sr.get("P_nhl_player_points")["record"]["games"] == 138


def _r(**kw):
    base = {"suggested": True, "sport": "nba", "market": "player_points", "quote": {"fair_probability": 0.50}, "model_probability": 0.55,
            "projection": {"model_skill": {"verdict_class": "beats_market"}}}
    base.update(kw)
    return base


def test_suggested_label_needs_a_reason():
    assert sr.suggested_label(_r(suggested=False)) is None
    assert sr.suggested_label(_r()) == "Suggested"
    assert sr.suggested_label(_r(model_probability=0.505)) == "Better price"      # 0.5 point is not a reason
    assert sr.suggested_label(_r(model_probability=None)) == "Better price"       # unknown is not a reason
    assert sr.suggested_label(_r(sim_view="disagrees")) == "Better price"
    for v in ("parity", "loses_to_market", None, "insufficient"):          # a cell that tied, lost or was never graded
        assert sr.suggested_label(_r(projection={"model_skill": {"verdict_class": v}})) == "Better price", v
    assert sr.suggested_label(_r(projection={})) == "Better price"
    assert sr.suggested_label(_r(sport="nhl", market="spreads")) == "Better price"  # ungraded market
    # a real sport reason qualifies alone, but not against our own number
    assert sr.suggested_label(_r(model_probability=0.502, sport_reason_real=True)) == "Suggested"
    assert sr.suggested_label(_r(model_probability=0.45, sport_reason_real=True)) == "Better price"
    assert sr.suggested_label(_r(model_probability=None, sport_reason_real=True)) == "Suggested"


def test_sim_backs_equals_cheat_sheet_copy():
    from syndicate.features.shared import cheat_sheets as cs

    for view in (None, "agrees", "disagrees", "neutral", "unpriced", "live_agrees"):
        for sport, market in (("nba", "player_points"), ("nhl", "spreads"), ("nhl", "alternate_spreads"), ("nfl", "totals")):
            for pm, pk in ((0.55, 0.5), (0.505, 0.5), (0.45, 0.5), (None, 0.5), (0.6, None)):
                pick = {"sim_view": view, "sport": sport, "market": market, "p_model": pm, "p_market": pk}
                assert sr.sim_backs(view, sport, market, pm, pk) == cs.sim_backs_pick(pick), pick


def test_sport_reason_plus_price_is_suggested_without_the_price_flag_and_is_labelled():
    row = {"suggested": False, "sport_reason_real": True, "check": {"price": -130}, "projection": {"model_skill": {"verdict_class": "loses_to_market"}},
           "sport": "nfl", "market": "Rushing Attempts"}
    assert sr.suggested_label(row) == "Suggested"
    assert sr.suggested_tier(row) == "Backed by our data, not proven yet"
    assert "worse than the books" in sr.suggested_grade_note(row)
    row2 = {**row, "projection": {"model_skill": {"verdict_class": "beats_market"}}}
    assert sr.suggested_tier(row2) == "Proven market" and sr.suggested_grade_note(row2) is None
    assert sr.suggested_label({**row, "check": {}}) is None                        # no price at a book: not a play yet
    assert sr.suggested_label({**row, "suggested": True, "sport_reason_real": False, "model_probability": None, "quote": {"fair_probability": 0.5}}) == "Better price"
    assert "tied" in sr.suggested_grade_note({**row, "projection": {"model_skill": {"verdict_class": "parity"}}})
    assert "not been graded" in sr.suggested_grade_note({**row, "projection": {}})
