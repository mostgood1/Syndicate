"""Bet slip (lane `bet-slip`): reachability first (off writes nothing, on writes picks), then the rules, the price bar,
the ledger, settlement, mark-out and the level promotion. Hermetic: a temporary SYNDICATE_DATA_ROOT."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import bet_slip as bs

NOW = datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc)
DAY = "2026-12-07"
ON = {"SYNDICATE_BET_SLIP": "on"}


@pytest.fixture(autouse=True)
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_BET_SLIP", raising=False)
    return tmp_path


def _cell(price, line, seen=10.0, stale=False):
    return {"price": price, "line": line, "seen_age_seconds": seen, "stale": stale}


def live_total(*, event="e1", p_over=0.62, fair=0.50, qage=20.0, period=1, dk=(-110, -110), fan=(-115, -105),
               line=148.5, state="live", dk_seen=10.0):
    return {
        "sport": "ncaab", "kind": "game", "event_id": event, "market": "totals", "segment": "full", "line": line,
        "home_team": "UNC", "away_team": "Duke", "commence_time": "2026-12-08T00:00:00Z", "sides": ["over", "under"],
        "game": {"state": state, "home_score": 70, "away_score": 74},
        "live_gameline": {"model_home_win_prob": p_over, "market_fair_prob": fair, "priceable": True,
                          "quote_age_seconds": qage, "state_period": period, "model_total_mean": 152.8,
                          "state_home_score": 40, "state_away_score": 38},
        "cells": {"draftkings": {"over": _cell(dk[0], line, dk_seen), "under": _cell(dk[1], line, dk_seen)},
                  "fanatics": {"over": _cell(fan[0], line), "under": _cell(fan[1], line)}},
    }


def nhl_assists(*, p_over=0.45, fair=0.38, dk_over=150, dk_under=-220):
    return {
        "sport": "nhl", "kind": "prop", "event_id": "n1", "market": "ASSISTS", "segment": "full", "line": 0.5,
        "player_name": "Luke Hughes", "home_team": "NYR", "away_team": "NJD", "commence_time": "2026-12-08T00:10:00Z",
        "sides": ["over", "under"], "game": {"state": "pregame"},
        "projection": {"model_prob_over": p_over, "market_fair_prob_over": fair, "projected": 0.6},
        "cells": {"draftkings": {"over": _cell(dk_over, 0.5, 600), "under": _cell(dk_under, 0.5, 600)}},
    }


def run(grid, sport="ncaab", now=NOW, env=ON):
    return bs.record_round(grid, sport=sport, date_str=DAY, now=now, env=env)


def slip(sport="ncaab"):
    return json.loads(bs.slip_path(sport, DAY).read_text())


def test_off_writes_nothing_on_writes_a_pick(root):
    assert run([live_total()], env={}) == {"enabled": False}
    assert not (root / "reports").exists()
    out = run([live_total()])
    assert out["enabled"] and out["picks"] == 1 and out["logged"] == 1
    p = slip()["picks"][0]
    assert (p["book"], p["side"], p["price"], p["rule_id"], p["level"]) == (
        "draftkings", "over", -110, "L_ncaab_totals_first", "lean")
    assert p["stake_units"] == 0.5 and p["other_book"] == {"book": "fanatics", "price": -115}


def test_switch_values():
    assert not bs.bet_slip_enabled({})
    assert not bs.bet_slip_enabled({"SYNDICATE_BET_SLIP": "shadow"})
    assert bs.bet_slip_enabled({"SYNDICATE_BET_SLIP": "on"})


def test_first_sighting_then_second_half_rule_and_ledger_dedupes():
    run([live_total(period=1)])
    later = NOW + timedelta(seconds=60)
    out = run([live_total(period=1)], now=later)  # not first, first half: no rule fits
    assert out["picks"] == 0 and slip()["not_a_pick"].get("live_before_rule_period") == 1
    out = run([live_total(period=2)], now=later + timedelta(seconds=60))
    assert out["picks"] == 1 and slip()["picks"][0]["rule_id"] == "L_ncaab_totals_2h"
    run([live_total(period=2)], now=later + timedelta(seconds=90))
    ids = [p["rule_id"] for p in bs.read_picks("ncaab", DAY)]
    assert ids == ["L_ncaab_totals_first", "L_ncaab_totals_2h"]


def test_small_gap_old_quote_stale_book_and_bad_price_are_not_picks():
    assert run([live_total(p_over=0.55)])["picks"] == 0
    assert run([live_total(event="e2", qage=45.0)])["picks"] == 0
    assert run([live_total(event="e3", dk_seen=400.0, fan=(-115, -105))])["picks"] == 1  # Fanatics still current
    assert slip()["picks"][0]["book"] == "fanatics"
    out = run([live_total(event="e4", dk=(-400, 300), fan=(-450, 320))])
    assert out["picks"] == 0 and slip()["not_a_pick"].get("price_below_take_at") == 1


def test_under_side_when_sim_is_below_market():
    run([live_total(p_over=0.36)])
    assert slip()["picks"][0]["side"] == "under"


def test_take_at_is_the_shrunk_bar():
    run([live_total()])
    p = slip()["picks"][0]
    # p 0.62 vs fair 0.50, k 0.5 -> 0.56; +2% -> decimal 1.8214 -> -122 (rounded toward the worse price).
    assert p["p_used"] == 0.56 and p["take_at"] == -122


def test_nhl_assists_pregame_and_ev_band():
    out = run([nhl_assists()], sport="nhl")
    picks = slip("nhl")["picks"]
    assert out["picks"] == 1 and picks[0]["side"] == "over" and picks[0]["book"] == "draftkings"
    assert run([nhl_assists(p_over=0.30, fair=0.38)], sport="nhl")["picks"] == 0


def test_ncaaf_pregame_only_inside_the_proven_band():
    def row(p):
        return {"sport": "ncaaf", "kind": "game", "event_id": "f1", "market": "totals", "segment": "full",
                "line": 50.5, "sides": ["over", "under"], "game": {"state": "pregame"},
                "commence_time": "2026-12-20T00:00:00Z",
                "projection": {"model_prob_over": p, "market_fair_prob_over": 0.50},
                "cells": {"draftkings": {"over": _cell(-110, 50.5, 60), "under": _cell(-110, 50.5, 60)}}}
    # -110 = 1.909: p 0.555 -> +5.97% raw (in 5-8); p 0.58 -> +10.7% (outside).
    assert run([row(0.555)], sport="ncaaf")["picks"] == 1
    out = run([row(0.58)], sport="ncaaf")
    assert out["picks"] == 0 and slip("ncaaf")["not_a_pick"].get("outside_proven_ev_band") == 2  # both sides


def test_grid_final_settles_and_markout_is_taken_after_300s():
    run([live_total()])
    run([live_total(dk=(-125, 105))], now=NOW + timedelta(seconds=310))
    pid = bs.read_picks("ncaab", DAY)[0]["pick_id"]
    track = json.loads(bs.track_path("ncaab", DAY).read_text())[pid]
    assert track["markout_price"] == -125 and track["markout_pct"] > 0  # took -110; 5 min later the book wants -125
    final = live_total(state="final")
    final["game"].update({"home_score": 80, "away_score": 75})
    run([final], now=NOW + timedelta(hours=3))
    track = json.loads(bs.track_path("ncaab", DAY).read_text())[pid]
    assert track["result"] == "won"  # 155 > 148.5, over


def test_settle_game_line_orientation():
    assert bs.settle_game_line({"kind": "game", "market": "spreads", "side": "home", "line": -3.5}, 70, 75) == "won"
    assert bs.settle_game_line({"kind": "game", "market": "spreads", "side": "away", "line": 3.5}, 70, 75) == "lost"
    assert bs.settle_game_line({"kind": "game", "market": "totals", "side": "under", "line": 145}, 70, 75) == "push"
    assert bs.settle_game_line({"kind": "game", "market": "h2h", "side": "away"}, 77, 75) == "won"


def test_record_promotes_and_drops_on_its_own_record():
    rule = bs.RULES[0]
    picks = [{"pick_id": f"p{i}", "rule_id": rule.id, "level": "lean", "sport": "ncaab", "event_id": f"e{i % 40}",
              "price": -110} for i in range(120)]
    winning = {f"p{i}": {"result": "won" if i % 10 < 7 else "lost"} for i in range(120)}
    rec = bs.summarize(picks, winning)
    assert rec["rules"][rule.id]["games"] == 40 and bs.effective_level(rule, rec) == "bet"
    losing = {f"p{i}": {"result": "won" if i % 10 < 3 else "lost"} for i in range(120)}
    assert bs.effective_level(rule, bs.summarize(picks, losing)) == "dropped"
    assert bs.effective_level(rule, bs.summarize(picks[:20], winning)) == "lean"


def test_dropped_rule_shows_no_pick(root):
    rule = bs.RULES[0]
    bs._write_json(bs.record_path(), {"rules": {rule.id: {"games": 40, "graded": 120, "roi_lo95": -30.0,
                                                           "roi_hi95": -5.0}}})
    out = run([live_total()])
    assert out["picks"] == 0 and slip()["not_a_pick"].get("rule_dropped_by_record") == 1


def test_read_slip_off_and_expiry():
    assert bs.read_slip([DAY], env={}) == {"enabled": False}
    run([live_total()])
    now_view = bs.read_slip([DAY], now=NOW + timedelta(seconds=30), env=ON)
    assert len(now_view["picks"]) == 1 and not now_view["no_bet"]
    later = bs.read_slip([DAY], now=NOW + timedelta(seconds=200), env=ON)
    assert later["picks"] == [] and later["no_bet"]


def test_api_and_page(monkeypatch):
    from flask import Flask

    from syndicate.blueprints.bet_slip import bet_slip_bp

    app = Flask(__name__, template_folder=str(__import__("pathlib").Path(bs.__file__).resolve().parents[2] / "templates"))
    app.register_blueprint(bet_slip_bp)
    client = app.test_client()
    assert client.get("/api/bet-slip").get_json() == {"enabled": False}
    assert b"switched off" in client.get("/bet-slip").data
    monkeypatch.setenv("SYNDICATE_BET_SLIP", "on")
    body = client.get("/api/bet-slip").get_json()
    assert body["enabled"] and body["no_bet"] and body["picks"] == []
    assert b"No bet" in client.get("/bet-slip").data or b"list" in client.get("/bet-slip").data


def test_never_raises_into_the_grid_build(monkeypatch):
    monkeypatch.setattr(bs, "_record_round", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert bs.record_round([live_total()], sport="ncaab", date_str=DAY, env=ON)["error"].startswith("RuntimeError")


def test_grid_build_calls_the_slip(monkeypatch):
    """Reachability of the hook: the grid builder's module imports and calls record_round."""
    import inspect

    from syndicate.features.shared import book_grid_artifact as bga

    src = inspect.getsource(bga._build_book_grid_artifact)
    assert "record_round(grid, sport=sport, date_str=date_str)" in src


def test_worker_rebuilds_record_with_grid_final_results():
    run([live_total()])
    final = live_total(state="final")
    final["game"].update({"home_score": 80, "away_score": 75})
    run([final], now=NOW + timedelta(hours=3))
    rec = json.loads(bs.record_path().read_text())
    assert rec["dates"] == [DAY] and rec["all"]["all"]["graded"] == 1 and rec["all"]["all"]["won"] == 1
    assert not bs.maybe_refresh_record(NOW + timedelta(hours=3, seconds=60))  # throttled to every 10 min


# ------------------------------------------------------------------ cheat-sheet Value, shadow (SYNDICATE_BET_SLIP_SHEET_VALUE)

SHEET_ON = {"SYNDICATE_BET_SLIP": "on", "SYNDICATE_BET_SLIP_SHEET_VALUE": "on"}


def _sheet_row(*, side="over", line=24.5, p_market=0.50, projected=27.0, verdict="neutral"):
    return {"event_id": "b1", "player": "Jalen Brunson", "market": "player_points", "line": line, "side": side,
            "projected": projected, "commence_time": "2026-12-08T00:30:00Z",
            "book_prices": {"draftkings": 110}, "books_quoting": 6,
            "check": {"p_market": p_market, "verdict": verdict, "price": 110}}


def _write_sheet(root, rows):
    path = root / "cheatsheets" / "nba" / f"{DAY}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"sport": "nba", "date": DAY, "section_rules": 9, "rows": rows}))
    bs._SHEET_CACHE.clear()


def nba_points(*, dk_over=110, dk_under=-140, line=24.5, state="pregame"):
    return {
        "sport": "nba", "kind": "prop", "event_id": "b1", "market": "player_points", "segment": "full", "line": line,
        "player_name": "Jalen Brunson", "home_team": "NYK", "away_team": "BOS",
        "commence_time": "2026-12-08T00:30:00Z", "sides": ["over", "under"], "game": {"state": state},
        "cells": {"draftkings": {"over": _cell(dk_over, line, 600), "under": _cell(dk_under, line, 600)}},
    }


def test_sheet_rule_is_off_unless_its_own_switch_is_on(root):
    _write_sheet(root, [_sheet_row()])
    out = run([nba_points()], sport="nba", env=ON)
    assert out.get("skipped") == "no_rule_for_sport" and not bs.picks_path("nba", DAY).exists()


def test_sheet_value_is_logged_as_shadow_and_never_shown(root):
    _write_sheet(root, [_sheet_row()])
    out = run([nba_points(dk_over=110)], sport="nba", env=SHEET_ON)  # 0.50 x 2.10 = +5% over the fair
    assert out["picks"] == 0 and out["shadow"] == 1 and out["logged"] == 1
    assert slip("nba")["picks"] == [] and slip("nba")["shadow_picks"] == 1
    (p,) = bs.read_picks("nba", DAY)
    assert p["level"] == "shadow" and p["stake_units"] == 0.0 and p["book"] == "draftkings" and p["price"] == 110
    assert p["source"] == "sheet" and p["rule_id"] == "S_sheet_value_nba" and p["sheet_key"]
    assert bs.read_slip([DAY], now=NOW, env=SHEET_ON)["picks"] == []


def test_sheet_value_needs_the_book_itself_inside_2_to_10_pct(root):
    _write_sheet(root, [_sheet_row()])
    assert run([nba_points(dk_over=-102)], sport="nba", env=SHEET_ON)["shadow"] == 0   # +-1%: below the bar
    bs.picks_path("nba", DAY).unlink(missing_ok=True)
    assert run([nba_points(dk_over=125)], sport="nba", env=SHEET_ON)["shadow"] == 0    # +12.5%: suspect


def test_sheet_filter_sim_must_back_the_side_and_no_suspect_or_one_sided(root):
    for row in (_sheet_row(projected=22.0), _sheet_row(verdict="suspect_price"), _sheet_row(verdict="one_sided_fair")):
        _write_sheet(root, [row])
        assert run([nba_points()], sport="nba", env=SHEET_ON)["shadow"] == 0


def test_sheet_line_needs_the_same_grid_line_still_pregame(root):
    _write_sheet(root, [_sheet_row()])
    assert run([nba_points(line=25.5)], sport="nba", env=SHEET_ON)["shadow"] == 0
    assert slip("nba")["not_a_pick"].get("sheet_line_not_on_grid") == 1
    assert run([nba_points(state="live")], sport="nba", env=SHEET_ON)["shadow"] == 0


def test_shadow_stays_out_of_the_slip_record_and_promotes_to_lean_only():
    rule = next(r for r in bs.RULES if r.id == "S_sheet_value_nba")
    picks = [{"pick_id": f"s{i}", "rule_id": rule.id, "level": "shadow", "sport": "nba", "event_id": f"e{i % 40}",
              "price": -110} for i in range(120)]
    winning = {f"s{i}": {"result": "won" if i % 10 < 7 else "lost"} for i in range(120)}
    rec = bs.summarize(picks, winning)
    assert "all" not in rec["all"] and "nba" not in rec["sports"] and rec["levels"]["shadow"]["graded"] == 120
    assert bs.effective_level(rule, rec) == "lean"
    assert bs.effective_level(rule, bs.summarize(picks[:20], winning)) == "shadow"
    losing = {f"s{i}": {"result": "won" if i % 10 < 3 else "lost"} for i in range(120)}
    assert bs.effective_level(rule, bs.summarize(picks, losing)) == "dropped"


# ------------------------------------------------------------------------------ "I placed this" (SYNDICATE_BET_SLIP_PLACED)

PLACED_ON = {"SYNDICATE_BET_SLIP": "on", "SYNDICATE_BET_SLIP_PLACED": "on"}


def _one_live_pick():
    run([live_total()])
    (p,) = bs.read_picks("ncaab", DAY)
    return p


def _client(monkeypatch, env):
    from flask import Flask

    from syndicate.blueprints.bet_slip import bet_slip_bp

    for k in ("SYNDICATE_BET_SLIP", "SYNDICATE_BET_SLIP_PLACED"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    app = Flask(__name__)
    app.register_blueprint(bet_slip_bp)
    return app.test_client()


def test_placed_route_is_off_unless_its_own_switch_is_on(root, monkeypatch):
    p = _one_live_pick()
    client = _client(monkeypatch, ON)
    res = client.post("/api/bet-slip/placed", json={"pick_id": p["pick_id"], "price": -110, "stake_dollars": 5})
    assert res.status_code == 404 and bs.placed_by_pick() == {}
    assert "placed" not in bs.build_record(NOW) and bs.read_slip([DAY], now=NOW, env=ON)["placed_enabled"] is False


def test_placed_writes_the_manual_portfolio_and_shows_on_the_slip(root, monkeypatch):
    p = _one_live_pick()
    client = _client(monkeypatch, PLACED_ON)
    res = client.post("/api/bet-slip/placed", json={"pick_id": p["pick_id"], "price": -115, "stake_dollars": 7.5,
                                                    "book": "fanatics", "market": "IGNORED", "side": "IGNORED"})
    assert res.status_code == 200 and res.get_json()["id"] == "slip:" + p["pick_id"]
    from syndicate.features import prediction_ledger as pl

    (rec,) = [r for r in pl.load_all_predictions() if r["id"] == "slip:" + p["pick_id"]]
    snap = rec["features_snapshot"]
    assert rec["odds"] == -115 and rec["stake"] == 7.5 and rec["market"] == p["market"]  # re-derived, not the client's
    assert snap["book"] == "fanatics" and snap["pick"] == p["side"] and snap["shown_price"] == p["price"]
    shown = bs.read_slip([DAY], now=NOW, env=PLACED_ON)["picks"][0]
    assert shown["placed"]["price"] == -115 and shown["placed"]["book"] == "fanatics"
    # Re-placing replaces; a bad price, a bad book and an unknown pick are refused.
    client.post("/api/bet-slip/placed", json={"pick_id": p["pick_id"], "price": -105, "stake_dollars": 5})
    assert [r["odds"] for r in pl.load_all_predictions() if r["id"] == "slip:" + p["pick_id"]] == [-105]
    for bad in ({"price": 50}, {"price": -110, "stake_dollars": 0}, {"price": -110, "book": "fanduel"}):
        body = {"pick_id": p["pick_id"], "stake_dollars": 5, **bad}
        assert client.post("/api/bet-slip/placed", json=body).status_code == 400
    assert client.post("/api/bet-slip/placed", json={"pick_id": "2026-12-07|ncaab|nope", "price": -110,
                                                     "stake_dollars": 5}).status_code == 400


def test_undo_only_inside_ten_minutes(root):
    p = _one_live_pick()
    bs.record_placed(p["pick_id"], price=-110, stake_dollars=5, now=NOW)
    assert not bs.undo_placed(p["pick_id"], now=NOW + timedelta(minutes=11))
    assert bs.undo_placed(p["pick_id"], now=NOW + timedelta(minutes=5)) and bs.placed_by_pick() == {}


def test_placed_record_grades_at_the_real_price_beside_the_shown_price(root, monkeypatch):
    p = _one_live_pick()
    bs.record_placed(p["pick_id"], price=+100, stake_dollars=10, now=NOW)
    monkeypatch.setenv("SYNDICATE_BET_SLIP_PLACED", "on")
    bs._write_json(bs.track_path("ncaab", DAY), {p["pick_id"]: {"result": "won"}})
    placed = bs.build_record(NOW)["placed"]
    assert placed["placed"] == 1 and placed["graded"] == 1 and placed["pnl_dollars"] == 10.0
    assert placed["roi_unit_at_placed_pct"] == 100.0
    assert placed["roi_unit_at_shown_pct"] == round(100.0 * (bs.american_to_decimal(p["price"]) - 1.0), 2)
    assert placed["slippage_pct"] is not None


def test_open_manual_bets_contract_for_the_exposure_reader(root):
    from syndicate.features.shared.decision_manual_bets import all_manual_bets, open_manual_bets
    from syndicate.features.shared.event_concentration import axis_key

    assert open_manual_bets() == []
    p = _one_live_pick()
    bs.record_placed(p["pick_id"], price=-110, stake_dollars=8, book="draftkings", now=NOW)
    (bet,) = [b for b in all_manual_bets(now=NOW) if b["status"] == "open"]
    want = {"id", "book", "event_id", "sport", "market", "segment", "side", "line", "player_name", "stake_dollars",
            "american_price", "status"}
    assert want <= set(bet) and bet["event_id"] == p["event_id"] and bet["book"] == "draftkings"
    assert bet["stake_dollars"] == 8 and bet["american_price"] == -110 and bet["side"] == p["side"]
    assert axis_key(bet) == "total|full"
    # Settled by the pick's own result, or by age.
    bs._write_json(bs.track_path("ncaab", DAY), {p["pick_id"]: {"result": "won"}})
    assert [b["status"] for b in all_manual_bets(now=NOW)] == ["settled"]
    bs._write_json(bs.track_path("ncaab", DAY), {})
    assert [b["status"] for b in all_manual_bets(now=NOW + timedelta(hours=9))] == ["settled"]


def test_board_vintage_on_every_pick_and_sla_refusal_is_off_by_default(root):
    built = NOW - timedelta(hours=3)  # before the 00:10Z face-off, so the pregame pick has not expired
    run([nhl_assists()], sport="nhl", now=built)
    later = built + timedelta(minutes=20)
    (p,) = bs.read_slip([DAY], now=later, env=ON)["picks"]
    assert p["board_age_seconds"] == 1200.0 and p["board_built_at"]
    out = bs.read_slip([DAY], now=later, env={**ON, "SYNDICATE_BET_SLIP_BOARD_SLA_SECONDS": "600"})
    assert out["picks"] == [] and out["not_a_pick"]["board_past_sla"] == 1
    assert len(bs.read_slip([DAY], now=later, env={**ON, "SYNDICATE_BET_SLIP_BOARD_SLA_SECONDS": "1800"})["picks"]) == 1


# ------------------------------------------------------------------------------ BetMGM paper (SYNDICATE_BET_SLIP_BETMGM_PAPER)

MGM_ON = {"SYNDICATE_BET_SLIP": "on", "SYNDICATE_BET_SLIP_BETMGM_PAPER": "on"}


def _with_mgm(row, over=115, under=-145):
    line = row["line"]
    row["cells"]["betmgm"] = {"over": _cell(over, line, 600), "under": _cell(under, line, 600)}
    return row


def test_betmgm_paper_is_off_unless_its_own_switch_is_on(root):
    _write_sheet(root, [_sheet_row()])
    assert run([_with_mgm(nba_points())], sport="nba", env=ON).get("skipped") == "no_rule_for_sport"
    assert not any(r.books == ("betmgm",) for r in bs.active_rules(SHEET_ON))
    assert {r.id for r in bs.active_rules(MGM_ON) if r.level == "paper"} == {
        "M_sheet_value_nba", "M_sheet_value_nhl", "M_sheet_value_nfl"}


def test_betmgm_paper_is_logged_at_betmgm_price_and_never_shown(root):
    _write_sheet(root, [_sheet_row()])
    out = run([_with_mgm(nba_points(dk_over=-120), over=115)], sport="nba", env=MGM_ON)  # DK below the bar; MGM +7.5%
    assert out["picks"] == 0 and out["shadow"] == 1
    (p,) = bs.read_picks("nba", DAY)
    assert p["level"] == "paper" and p["book"] == "betmgm" and p["price"] == 115 and p["stake_units"] == 0.0
    assert p["rule_id"] == "M_sheet_value_nba" and p["source"] == "sheet"
    assert bs.read_slip([DAY], now=NOW, env=MGM_ON)["picks"] == []


def test_betmgm_paper_and_dk_shadow_of_one_line_are_both_kept(root):
    _write_sheet(root, [_sheet_row()])
    env = {**MGM_ON, "SYNDICATE_BET_SLIP_SHEET_VALUE": "on"}
    out = run([_with_mgm(nba_points(dk_over=110), over=115)], sport="nba", env=env)
    assert out["shadow"] == 2
    assert {(p["level"], p["book"]) for p in bs.read_picks("nba", DAY)} == {("shadow", "draftkings"),
                                                                           ("paper", "betmgm")}


def test_betmgm_paper_never_promotes_and_stays_out_of_the_record():
    rule = next(r for r in bs.RULES if r.id == "M_sheet_value_nba")
    picks = [{"pick_id": f"m{i}", "rule_id": rule.id, "level": "paper", "sport": "nba", "event_id": f"e{i % 40}",
              "price": -110} for i in range(120)]
    winning = {f"m{i}": {"result": "won" if i % 10 < 7 else "lost"} for i in range(120)}
    rec = bs.summarize(picks, winning)
    assert "nba" not in rec["sports"] and rec["levels"]["paper"]["graded"] == 120
    assert rec["rules"][rule.id]["graded"] == 120
    assert bs.effective_level(rule, rec) == "paper"


def test_betmgm_close_is_tracked_at_betmgm(root):
    _write_sheet(root, [_sheet_row()])
    run([_with_mgm(nba_points(dk_over=-120), over=115)], sport="nba", env=MGM_ON)
    later = NOW + timedelta(minutes=30)
    bs._update_tracks([_with_mgm(nba_points(dk_over=-120), over=105)], "nba", DAY, later)
    (t,) = json.loads(bs.track_path("nba", DAY).read_text()).values()
    assert t["close_price"] == 105 and t["clv_pct"] > 0


# ---- measured per-cell k (SYNDICATE_BET_SLIP_CELL_K): off != shadow != on, live rules only --------------------------

CELL_TABLE = {"ncaab|totals|full|live": 0.2, "nhl|assists|full|pregame": 0.1}


def test_cell_k_switch_values():
    assert bs.cell_k_mode({}) == "off"
    assert bs.cell_k_mode({"SYNDICATE_BET_SLIP_CELL_K": "shadow"}) == "shadow"
    assert bs.cell_k_mode({"SYNDICATE_BET_SLIP_CELL_K": "on"}) == "on"
    assert bs.cell_k_mode({"SYNDICATE_BET_SLIP_CELL_K": "junk"}) == "off"


def test_cell_k_off_reads_no_table_and_changes_nothing(root, monkeypatch):
    def boom(mode):
        raise AssertionError("off must not read the table")
    monkeypatch.setattr(bs, "_cell_k_table", lambda mode: None if mode == "off" else boom(mode))
    assert run([live_total()])["picks"] == 1
    p = slip()["picks"][0]
    assert "cell_k" not in p and p["take_at"] == -122
    assert slip()["cell_k"] == {"mode": "off", "cells": 0}


def test_cell_k_shadow_keeps_the_pick_and_counts_the_drop(root, monkeypatch):
    monkeypatch.setattr(bs, "_cell_k_table", lambda mode: dict(CELL_TABLE))
    out = run([live_total()], env={**ON, "SYNDICATE_BET_SLIP_CELL_K": "shadow"})
    assert out["picks"] == 1
    p = slip()["picks"][0]
    # logit k 0.2: p' = 0.5245, +2% -> -106; DK -110 does not clear it.
    assert p["take_at"] == -122 and p["cell_k"] == 0.2 and p["take_at_cell_k"] == -106 and p["cell_k_take"] is False
    assert slip()["cell_k"] == {"mode": "shadow", "cells": 2, "cell_k_would_drop": 1}
    assert "cell_k_would_drop" not in slip()["not_a_pick"]


def test_cell_k_on_decides_live_rules_on_the_cell_k(root, monkeypatch):
    monkeypatch.setattr(bs, "_cell_k_table", lambda mode: dict(CELL_TABLE))
    env = {**ON, "SYNDICATE_BET_SLIP_CELL_K": "on"}
    out = run([live_total()], env=env)
    assert out["picks"] == 0 and slip()["not_a_pick"].get("price_below_take_at") == 1
    # A cell the table does not carry keeps the flat k.
    monkeypatch.setattr(bs, "_cell_k_table", lambda mode: {"nba|totals|full|live": 0.2})
    assert run([live_total(event="e9")], env=env)["picks"] == 1


def test_cell_k_never_touches_a_pregame_band_rule(root, monkeypatch):
    monkeypatch.setattr(bs, "_cell_k_table", lambda mode: dict(CELL_TABLE))
    base = run([nhl_assists()], sport="nhl")["picks"]
    on = run([nhl_assists()], sport="nhl", env={**ON, "SYNDICATE_BET_SLIP_CELL_K": "on"})["picks"]
    assert base == on
    assert all("cell_k" not in p for p in slip("nhl")["picks"])


def test_cell_key_matches_cell_calibration_normalisation():
    rule = next(r for r in bs.RULES if r.id == "L_ncaab_totals_first")
    c = bs.Candidate(rule=rule, sport=" NCAAB", event_id="e", market="Totals ", segment=" FULL ", side="over",
                     line=148.5, p_model=0.6, p_fair=0.5, row={})
    assert bs._cell_key(c) == "ncaab|totals|full|live"
    assert bs._cell_key(bs.Candidate(rule=rule, sport="ncaab", event_id="e", market="totals", segment="  ",
                                     side="over", line=148.5, p_model=0.6, p_fair=0.5, row={})) == "ncaab|totals|full|live"


# ---- pick guards (SYNDICATE_BET_SLIP_PICK_GUARDS, default off; decision engine 2026-12-09) ----

GUARDS = {**ON, "SYNDICATE_BET_SLIP_PICK_GUARDS": "on"}
BEFORE = datetime(2026, 12, 7, 23, 0, tzinfo=timezone.utc)  # 70 min before the nhl_assists puck drop (00:10Z)


def test_guards_off_still_shows_a_pregame_pick_after_start():
    # NOW (02:00Z) is after nhl_assists' 00:10Z start: today's behaviour shows it; that is what the guard fixes.
    assert run([nhl_assists()], sport="nhl")["picks"] == 1


def test_guard_drops_pregame_pick_after_start_but_not_before():
    assert run([nhl_assists()], sport="nhl", env=GUARDS)["picks"] == 0
    assert slip("nhl")["not_a_pick"].get("pregame_after_start") == 1
    assert bs.read_picks("nhl", DAY) == []
    assert run([nhl_assists()], sport="nhl", now=BEFORE, env=GUARDS)["picks"] == 1


def test_guard_refuses_the_opposite_side_of_a_shown_pick():
    assert run([nhl_assists()], sport="nhl", now=BEFORE, env=GUARDS)["picks"] == 1  # over shown
    flipped = nhl_assists(p_over=0.30, fair=0.38, dk_over=150, dk_under=-175)  # model now likes the under
    out = run([flipped], sport="nhl", now=BEFORE + timedelta(minutes=5), env=GUARDS)
    assert out["picks"] == 0 and slip("nhl")["not_a_pick"].get("opposite_side_already_shown") == 1
    assert [p["side"] for p in bs.read_picks("nhl", DAY)] == ["over"]
    # Without the guard the under is shown and logged beside the over (the 12-08 Hertl case).
    out = run([flipped], sport="nhl", now=BEFORE + timedelta(minutes=6))
    assert out["picks"] == 1 and sorted(p["side"] for p in bs.read_picks("nhl", DAY)) == ["over", "under"]


def test_apply_pick_guards_same_round_keeps_the_better_side_and_ignores_shadow_history():
    base = {"phase": "pregame", "event_id": "n1", "market": "assists", "segment": "full", "player": "Roman Josi",
            "line": 0.5, "commence_time": "2026-12-09T01:00:00Z"}
    over = {**base, "side": "over", "ev_after_shrink_pct": 3.0}
    under = {**base, "side": "under", "ev_after_shrink_pct": 1.0}
    counts: dict[str, int] = {}
    shadow_history = [{**base, "side": "under", "level": bs.SHADOW}]
    kept = bs.apply_pick_guards([under, over], shadow_history, now=BEFORE, counts=counts)
    assert kept == [over] and counts == {"opposite_side_already_shown": 1}
    live = {**base, "phase": "live", "side": "over", "ev_after_shrink_pct": 2.0}
    assert bs.apply_pick_guards([live], [], now=NOW + timedelta(days=2), counts={}) == [live]


def test_pick_carries_every_books_quote_for_the_page_and_the_headline_is_unchanged():
    """Fanatics first is DISPLAY only: the pick lists both books' own line, price and age, and the headline book, price, take-at and
    stake are exactly what they were. `quotes` is not part of the pick id."""
    run([live_total(dk=(-110, -110), fan=(-115, -105), dk_seen=10.0)])
    p = slip()["picks"][0]
    assert (p["book"], p["price"], p["other_book"]) == ("draftkings", -110, {"book": "fanatics", "price": -115})
    by_book = {q["book"]: q for q in p["quotes"]}
    assert set(by_book) == {"draftkings", "fanatics"}
    assert by_book["fanatics"]["price"] == -115 and by_book["fanatics"]["line"] == 148.5
    assert by_book["draftkings"]["seen_age_seconds"] == 10.0
    assert "quotes" not in p["pick_id"]


def test_no_fanatics_quote_is_absent_from_quotes_not_invented():
    g = live_total()
    g["cells"].pop("fanatics")
    run([g])
    p = slip()["picks"][0]
    assert [q["book"] for q in p["quotes"]] == ["draftkings"] and p["other_book"] is None


def test_page_shows_fanatics_first_and_says_no_fanatics_line():
    from pathlib import Path

    html = (Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "bet_slip.html").read_text(encoding="utf-8")
    assert "no Fanatics line" in html and html.index("booksHtml(p)") < html.index('<div class="action">')
    assert html.index('row("fanatics")') < html.index('row("draftkings")')


def test_fanatics_at_a_different_number_is_shown_marked_and_never_changes_the_pick():
    g = live_total(dk=(-110, -110), fan=(-105, -115))
    g["cells"]["fanatics"] = {"over": _cell(-105, 149.5), "under": _cell(-115, 149.5)}
    run([g])
    p = slip()["picks"][0]
    # headline, bar and other_book are exactly as before: a different number is not a quote for this bet
    assert (p["book"], p["price"], p["line"], p["other_book"]) == ("draftkings", -110, 148.5, None)
    fan = [q for q in p["quotes"] if q["book"] == "fanatics"]
    assert len(fan) == 1 and fan[0]["line"] == 149.5 and fan[0]["same_line"] is False and fan[0]["price"] == -105
    assert [q["same_line"] for q in p["quotes"] if q["book"] == "draftkings"] == [True]


def test_stale_fanatics_cell_at_a_different_number_is_not_shown():
    g = live_total()
    g["cells"]["fanatics"] = {"over": _cell(-105, 149.5, stale=True), "under": _cell(-115, 149.5, stale=True)}
    run([g])
    assert [q["book"] for q in slip()["picks"][0]["quotes"]] == ["draftkings"]
