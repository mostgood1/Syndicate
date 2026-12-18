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
    # no history: nothing is stable yet, so the differing cell is pending, not a change
    assert doc["disagreements"]["rail_tier_changes"] == []
    rail = {r["cell_key"]: r for r in doc["disagreements"]["rail_tier_pending"]}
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


# ---- step 2 (display only): min-across-sources stake, rail hysteresis, route --------------------------------------

def _mrow(cell, status, roi=None, verdict=None, ci=None, games=100):
    m = {}
    if roi is not None:
        m["roi_pct"] = cg.metric(roi, ci or [roi - 1, roi + 1])
    return {"cell_key": cell, "rule": "model", "status": status, "status_basis": "t", "flags": [],
            "metrics": m, "sample": {"bets": 200, "games": games, "dates": 10},
            "source": {"system": "scorecard", "verdict": verdict or {}}}


def _grow(cell, status, mult):
    return {"cell_key": cell, "rule": "registry", "status": status, "stake_multiplier": mult,
            "sample": {"bets": None, "games": 500, "dates": None}, "metrics": {}, "flags": [],
            "source": {"system": "registry"}}


def test_shared_stake_is_min_across_sources():
    reg77 = _grow("nba|totals|full|pregame", cg.PROVEN_LOSES, 0.77)
    parity = _mrow("nba|totals|full|pregame", cg.PARITY)
    assert cg.shared_stake_multiplier(reg77, parity) == 0.77
    assert cg.shared_stake_multiplier(reg77, _mrow("nba|totals|full|pregame", cg.INSUFFICIENT)) == 0.77
    assert cg.shared_stake_multiplier(reg77, None) == 0.77
    reg1 = _grow("nba|spreads|full|pregame", cg.PARITY, 1.0)
    loses = _mrow("nba|spreads|full|pregame", cg.PROVEN_LOSES, roi=-10, ci=[-14, -6])
    assert cg.shared_stake_multiplier(reg1, loses) == cg.stake_multiplier(0.06)
    d = cg.disagreements([reg77, parity])
    assert d["stake_multiplier_changes"] == []
    d = cg.disagreements([reg1, loses])
    assert [r["shared"] for r in d["stake_multiplier_changes"]] == [cg.stake_multiplier(0.06)]


def test_stable_rail_tier():
    assert cg.RAIL_STABLE_DAYS == 7
    assert cg.stable_rail_tier("green", ["green"] * 5, "red") == ("red", 6)
    assert cg.stable_rail_tier("green", ["green"] * 6, "red") == ("green", 7)
    assert cg.stable_rail_tier("green", ["green"] * 2 + [None] + ["green"] * 3, "red") == ("red", 3)
    assert cg.stable_rail_tier("green", ["yellow"] + ["green"] * 5, "red") == ("red", 1)
    assert cg.stable_rail_tier("green", []) == ("green", 1)


def test_rail_changes_need_history():
    cell = "nba|totals|full|live"
    row = _mrow(cell, cg.PROVEN_BEATS, verdict={"sim": "loses_market"})  # rail today red, shared green
    none = cg.disagreements([row])
    assert none["rail_tier_changes"] == []
    assert none["rail_tier_pending"] == [{"cell_key": cell, "rail_today": "red", "shared": "green",
                                          "days_stable": 1, "needed": 7}]
    short = cg.disagreements([row], tier_history={cell: ["green"] * 5})
    assert short["rail_tier_changes"] == [] and short["rail_tier_pending"][0]["days_stable"] == 6
    full = cg.disagreements([row], tier_history={cell: ["green"] * 6})
    assert [r["shared"] for r in full["rail_tier_changes"]] == ["green"] and full["rail_tier_pending"] == []
    assert cg.build([row], {}, tier_history={cell: ["green"] * 6})["rule"]["rail_stable_days"] == 7


def test_publisher_loads_tier_history(tmp_path):
    import json
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "scripts"))
    import publish_cell_grades as pub
    row = _mrow("nba|totals|full|live", cg.PROVEN_BEATS)
    for day in ("20261201", "20261202", "20261203", "20261204", "20261205", "20261206", "20261207", "20261210"):
        (tmp_path / f"cell_grades_{day}.json").write_text(json.dumps({"rows": [row]}), encoding="utf-8")
    (tmp_path / "cell_grades_20261208.json").write_text("{bad", encoding="utf-8")
    h = pub.load_tier_history(tmp_path, "20261210")
    assert h == {"nba|totals|full|live": ["green"] * 6}


def test_cell_grades_route(tmp_path, monkeypatch):
    import json
    from datetime import datetime, timedelta, timezone
    from flask import Flask
    from syndicate.blueprints import model_scorecard as route
    monkeypatch.setattr(route, "_data_root", lambda: tmp_path)
    app = Flask(__name__)
    app.register_blueprint(route.model_scorecard_bp)
    http = app.test_client()
    assert http.get("/api/evaluation/cell-grades").get_json() == {"available": False}
    path = tmp_path / "evaluation" / "cell_grades" / "cell_grades_latest.json"
    path.parent.mkdir(parents=True)
    doc = {"expires_at": (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat(),
           "rows": [{"cell_key": "nba|totals|full|live"}, {"cell_key": "nhl|totals|full|live"}],
           "disagreements": {"rail_tier_pending": [{"cell_key": "nhl|a|b|c"}, {"cell_key": "nba|a|b|c"}],
                             "conflicts": []}}
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert len(http.get("/api/evaluation/cell-grades").get_json()["rows"]) == 2
    f = http.get("/api/evaluation/cell-grades?sport=nba").get_json()
    assert [r["cell_key"] for r in f["rows"]] == ["nba|totals|full|live"]
    assert f["disagreements"]["rail_tier_pending"] == [{"cell_key": "nba|a|b|c"}]
    doc["expires_at"] = "2000-01-01T00:00:00+00:00"
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert http.get("/api/evaluation/cell-grades").get_json() == {"available": False}
