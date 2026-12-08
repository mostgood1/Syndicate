from syndicate.features.shared import cell_grades as cg


def _m(v, lo, hi, **kw):
    return cg.metric(v, [lo, hi], **kw)


def test_status_rule_clv_leads_roi_brakes():
    beats = {"clv_pct": _m(2, 0.5, 3.5), "roi_pct": _m(1, -2, 4)}
    assert cg.status_for(beats, bets=200, games=60, family_pass=True)[0] == cg.PROVEN_BEATS
    # family test not passed -> never PROVEN
    assert cg.status_for(beats, bets=200, games=60, family_pass=None)[0] == cg.UNPROVEN
    # ROI upper bound below zero drops it whatever CLV says
    braked = {"clv_pct": _m(2, 0.5, 3.5), "roi_pct": _m(-6, -10, -1)}
    assert cg.status_for(braked, bets=200, games=60, family_pass=True)[0] == cg.PROVEN_LOSES
    # conflict blocks PROVEN_BEATS
    assert cg.status_for(beats, bets=200, games=60, family_pass=True, conflict=True)[0] == cg.UNPROVEN


def test_status_floors_and_close_coverage():
    m = {"clv_pct": _m(2, 0.5, 3.5, coverage=0.6)}
    assert cg.status_for(m, bets=200, games=60, family_pass=True)[0] == cg.INSUFFICIENT
    m = {"roi_pct": _m(5, 1, 9, games=20)}
    assert cg.status_for(m, bets=500, games=90, family_pass=True)[0] == cg.INSUFFICIENT  # metric's own games
    m = {"roi_pct": _m(5, 1, 9)}
    assert cg.status_for(m, bets=50, games=90, family_pass=True)[0] == cg.INSUFFICIENT
    m = {"roi_pct": _m(1, -2, 4)}
    assert cg.status_for(m, bets=500, games=90, family_pass=False)[0] == cg.PARITY


def _scorecard():
    return {"generated_at": "2026-12-08T11:30:00Z", "windows": {"28d": {
        "cells": [{"sport": "ncaab", "market": "totals", "segment": "full", "phase": "live", "verdict": "beats_market",
                   "brier_diff": -0.004, "ci95": [-0.006, -0.002], "games": 200, "dates": 20, "lodo_stable": True}],
        "price_cells": [
            {"sport": "ncaab", "market": "totals", "segment": "full", "phase": "live", "verdict": "edge_fails",
             "realised_roi": -0.05, "roi_ci95": [-0.09, -0.01], "games": 180, "priced_rows": 900,
             "predicted_ev": 0.19, "ev_overstated": True, "lodo_stable": True},
            {"sport": "nhl", "market": "goals", "segment": "full", "phase": "live", "verdict": "edge_holds",
             "realised_roi": 0.7, "roi_ci95": [0.3, 1.5], "games": 182, "priced_rows": 8000, "lodo_stable": True}]}}}


def test_scorecard_conflict_and_price_only_rows():
    rows = cg.rows_from_scorecard(_scorecard(), {"cells": {"ncaab|totals|full|live": {"k": 0.41}}}, "x")
    by = {r["cell_key"]: r for r in rows}
    nb = by["ncaab|totals|full|live"]
    assert "conflict" in nb["flags"] and "overstated" in nb["flags"]
    assert nb["status"] == cg.PROVEN_LOSES and nb["metrics"]["k"]["value"] == 0.41
    nh = by["nhl|goals|full|live"]
    assert nh["status"] == cg.PROVEN_BEATS
    doc = cg.build(rows, {})
    assert doc["mode"] == "shadow"
    assert any(r["cell_key"] == "ncaab|totals|full|live" for r in doc["disagreements"]["conflicts"])
    # rail today paints the Brier win green; the shared grade does not
    rail = {r["cell_key"]: r for r in doc["disagreements"]["rail_tier_changes"]}
    assert rail["ncaab|totals|full|live"]["rail_today"] == "green"
    assert rail["ncaab|totals|full|live"]["shared"] == "red"


def test_sheets_rows_keep_version_and_flag_divergence():
    sc = {"generated_at": "t", "by_sport": [
        {"section": "value", "sport": "nba", "rules": 1, "n": 520, "games": 300, "roi_pct": -4.5,
         "roi_ci": [-12.0, 3.0], "excess_pts": -3.8, "excess_ci": [-8, 1]}],
        "close_by_sport": [{"section": "value", "sport": "nba", "rules": 1, "ev_close_pct": 3.45,
                            "ev_close_ci": [2.0, 4.9], "coverage_pct": 90.0, "with_close": 470}]}
    rows = cg.rows_from_sheets(sc, "x")
    assert rows[0]["rule"] == "sheet:value@v1" and rows[0]["venue"] == "best_price"
    assert "clv_roi_diverge" in rows[0]["flags"]
    assert rows[0]["status"] == cg.UNPROVEN  # CLV proven but no family test across sections


def test_tournament_rows():
    sb = {"run_date": "2026-12-07", "tracked": {"a": {
        "direction": "beats", "rule": "P1_ev_lb", "cell": "sport=nba|phase=pregame|ev_band=ev5-8",
        "survived_on": "2026-12-01", "status": "CONFIRMED",
        "forward": {"n": 150, "events": 60, "mean": 1.2, "se": 0.3, "z": 4.0}}}}
    r = cg.rows_from_tournament(sb, "x")[0]
    assert r["cell_key"] == "nba|*|full|pregame" and r["rule"] == "tournament:P1_ev_lb"
    assert r["status"] == cg.PROVEN_BEATS and r["dims"] == {"ev_band": "ev5-8"}


def test_live_needs_strict_read():
    sc = _scorecard()
    rows = cg.rows_from_scorecard(sc, None, "x")
    doc = cg.build(rows, {})
    nh = {r["cell_key"]: r for r in doc["rows"]}["nhl|goals|full|live"]
    assert nh["status"] == cg.UNPROVEN and "strict_unverified" in nh["flags"]
    greens = {g["cell_key"]: g for g in doc["disagreements"]["live_greens_vs_strict"]}
    assert greens["nhl|goals|full|live"]["strict"] == "unverified"
    rows = cg.rows_from_scorecard(sc, None, "x")
    ok = cg.build(rows, {}, strict={"cells": {"nhl|goals|full|live": {"pass": True}},
                                     "rail_rules": {"G1": {"cell_key": "ncaab|totals|full|live", "pass": False}}})
    nh = {r["cell_key"]: r for r in ok["rows"]}["nhl|goals|full|live"]
    assert nh["status"] == cg.PROVEN_BEATS and "strict_ok" in nh["flags"]
    rr = [g for g in ok["disagreements"]["live_greens_vs_strict"] if g["green_by"] == "rail_rule:G1"]
    assert rr and rr[0]["strict"] == "fail"
    rows = cg.rows_from_scorecard(sc, None, "x")
    bad = cg.build(rows, {}, strict={"cells": {"nhl|goals|full|live": {"pass": False}}})
    assert "strict_fails" in {r["cell_key"]: r for r in bad["rows"]}["nhl|goals|full|live"]["flags"]


def test_old_spread_strict_evidence_is_void():
    sc = {"generated_at": "t", "windows": {"28d": {"cells": [], "price_cells": [
        {"sport": "ncaab", "market": "spreads", "segment": "full", "phase": "live", "verdict": "edge_holds",
         "realised_roi": 0.1, "roi_ci95": [0.02, 0.2], "games": 200, "priced_rows": 900, "lodo_stable": True}]}}}
    old = cg.build(cg.rows_from_scorecard(sc, None, "x"), {},
                   strict={"cells": {"ncaab|spreads|full|live": {"pass": True, "as_of": "2026-12-07"}}})
    r = old["rows"][0]
    assert r["status"] == cg.UNPROVEN and "strict_evidence_void" in r["flags"]
    new = cg.build(cg.rows_from_scorecard(sc, None, "x"), {},
                   strict={"cells": {"ncaab|spreads|full|live": {"pass": True, "as_of": "2026-12-08"}}})
    assert new["rows"][0]["status"] == cg.PROVEN_BEATS


def test_stake_multiplier_mirrors_registry_curve():
    from syndicate.features.shared import measured_market_skill as mms
    assert (cg.SKILL_GAIN, cg.SKILL_FLOOR) == (mms.SKILL_GAIN, mms.SKILL_FLOOR)
    for loss in (None, 0.0, 0.02, 0.05, 0.3):
        note = {"status": "measured", "established_loss_rel": loss}
        assert abs(cg.stake_multiplier(loss) - mms.skill_reliability(note)) < 1e-4
