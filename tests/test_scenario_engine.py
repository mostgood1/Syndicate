"""Scenario engine: parser, similar-games core, answer, endpoint. No network, no live data."""
from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

import numpy as np
import pytest

from syndicate.features.scenario import answer as A
from syndicate.features.scenario import market as mk
from syndicate.features.scenario.parse import parse
from syndicate.features.scenario.similar import Index, similar, window_target
from syndicate.features.scenario.teams import find_teams

NAMES = ["Houston Texans", "Philadelphia Eagles", "Kansas City Chiefs", "Los Angeles Rams", "Los Angeles Chargers"]


def _p(q):
    return parse(q, NAMES, find_teams, "nfl")


def test_parse_o_u_is_not_a_side():
    p = _p("PHI HOU o/u 14.5 live - what's the script")
    assert p.teams == ["Philadelphia Eagles", "Houston Texans"] and p.line == 14.5
    assert p.side is None and p.market == "total" and p.live is True


def test_parse_period_side_price_and_state():
    p = _p("Texans @ Eagles 1st half under 17.5 at -115")
    assert (p.period, p.side, p.line, p.price) == ("h1", "under", 17.5, -115)
    q = _p("Chiefs team total over 24.5 Q3 4:30 KC 17 LAC 10")
    assert q.market == "team_total" and q.stated["period"] == 3 and q.stated["clock"] == 270
    assert q.stated["scores"] == {"Kansas City Chiefs": 17, "Los Angeles Chargers": 10}


def test_parse_spread_and_la_ambiguity():
    assert _p("Eagles -10.5 live").market == "spread"
    assert [t for t in _p("Rams game over 40.5").teams] == ["Los Angeles Rams"]
    assert _p("who is going to win tonight").teams == []


def _index(n=300, seed=1):
    rng = np.random.default_rng(seed)
    grid = 121
    h = np.zeros((n, grid)); a = np.zeros((n, grid))
    for g in range(n):
        for side in (h, a):
            pts = np.cumsum(rng.poisson(0.18, grid - 1) * 3 + (rng.random(grid - 1) < 0.02) * 4)
            side[g, 1:] = pts
    return Index([str(i) for i in range(n)], np.full(n, 2024), np.zeros(n), np.full(n, 45.0), h, a)


def test_similar_counts_each_game_once_and_shrinks():
    idx = _index()
    d = similar(idx, t=1800, we=3600, home_pts=10, away_pts=7, pre_total=45.0)
    assert d.n_games == 300 and len(d.values) == 300  # one sample per game
    assert 0 < d.ess <= 300
    assert 0.0 <= d.p_over(10.5) <= 1.0
    # with absurdly high shrink the answer is the plain average
    plain = similar(idx, t=1800, we=3600, home_pts=30, away_pts=30, pre_total=45.0, shrink=1e9)
    assert abs(plain.mean() - plain.unconditional_mean) < 0.05


def test_window_target_future_window_uses_ws():
    idx = _index()
    d = similar(idx, t=300, we=1800, home_pts=0, away_pts=0, pre_total=45.0, ws=900)
    direct = window_target(idx, 900, 1800, "total")
    assert abs(d.unconditional_mean - direct.mean()) < 1e-9


def test_price_math():
    assert A.american_to_prob(-110) == pytest.approx(0.5238, abs=1e-3)
    assert A.american_to_prob(+120) == pytest.approx(0.4545, abs=1e-3)
    # worst price: EV >= 3% means p*(1+b) >= 1.03
    w = A.worst_price(0.6)
    b = (-100 / w) if w < 0 else w / 100
    assert 0.6 * (1 + b) == pytest.approx(1.03, abs=0.02)
    assert A.us_price_for_chance(0.6) == -150


def _grid():
    def card(seg, side, line, price, age, fair=None):
        return {"event_id": "E1", "kind": "game", "market": "totals", "segment": seg, "side": side, "line": line,
                "odds": price, "home_team": "Philadelphia Eagles", "away_team": "Houston Texans",
                "quote": {"bookmaker": "bk", "book_age_seconds": age, "fair_probability": fair}}
    return {"cards": [card("h1", "over", 14.5, -115, 600), card("h1", "over", 17.5, 120, 20, 0.45),
                      card("h1", "under", 17.5, -134, 20, 0.55), card("full", "over", 34.5, -105, 30)]}


def _ask(q, choice=None):
    idx = A.Index.from_json({"games": [{"id": str(i), "season": 2024, "spread": 0, "total": 45,
                                        "h": list(_index().h[i]), "a": list(_index().a[i])} for i in range(60)]})
    with mock.patch.object(mk, "latest_inplay_grid", return_value=(_grid(), {"age_seconds": 3})), \
         mock.patch.object(A.st, "nfl_game_state", return_value=None), \
         mock.patch.object(A, "_index", return_value=idx):
        return A.answer(q, choice=choice)


def test_answer_reads_unique_segment_and_never_recommends_on_a_stale_price():
    r = _ask("PHI HOU o/u 14.5 live")
    assert r["ok"] and r["parsed"]["period"] == "h1"
    assert r["recommendation"]["action"] == "NO BET"
    assert any("min old" in w for w in r["warnings"])


def test_leans_are_off_but_the_model_view_is_kept(monkeypatch):
    monkeypatch.setattr(A, "MIN_ESS", 1.0)
    monkeypatch.setattr(A, "MIN_EDGE", -1.0)
    r = _ask("PHI HOU 1st half over 17.5 Q1 2:45 HOU 7 PHI 0 at +120")
    rec = r["recommendation"]
    assert rec["action"] == "NO BET" and rec.get("model_view") and "switched off" in " ".join(rec["reasons"])
    monkeypatch.setattr(A, "LEANS_ENABLED", True)
    assert _ask("PHI HOU 1st half over 17.5 Q1 2:45 HOU 7 PHI 0 at +120")["recommendation"]["action"].startswith("LEAN")


def test_answer_states_the_score_and_clock_it_used_and_supports_replay():
    r = _ask("PHI HOU 1st half over 14.5 Q1 2:45 HOU 7 PHI 0")
    u = r["state_used"]
    assert (u["clock"], u["home_pts"], u["away_pts"], u["source"]) == ("Q1 2:45", 0, 7, "typed by you")
    assert r["similar"]["points_needed_to_go_over"] == 8
    assert r["similar"]["points_already_in_window"] == 0 or r["similar"]["points_already_in_window"] == 7


def test_pregame_total_read_from_schedule_file(tmp_path, monkeypatch):
    d = tmp_path / "nfl_source" / "tracking" / "nflverse"
    d.mkdir(parents=True)
    (d / "schedules_games.csv").write_text("game_id,season,game_type,week,gameday,weekday,gametime,away_team,away_score,home_team,spread_line,total_line\n"
                                           "2026_16_HOU_PHI,2026,REG,16,2026-12-24,Thursday,20:15,HOU,,PHI,-7,35.5\n")
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.features.scenario import pregame
    pg = pregame.lookup("Philadelphia Eagles", "Houston Texans", "2026-12-25T01:15:54Z")
    assert pg == {"total": 35.5, "spread": -7.0, "gameday": "2026-12-24"}
    assert pregame.lookup("Kansas City Chiefs", "Houston Texans", "2026-12-25T01:15:54Z") is None


def test_unclear_period_picks_likeliest_and_offers_the_others():
    r = _ask("PHI HOU over 20.5")
    assert r["ok"] and not r["clarify"]
    assert r["parsed"]["period"] in ("full", "h1", "h2", "q1", "q2", "q3", "q4")
    assert any("likeliest" in n or "only total" in n for n in r["notes"])


def test_line_outside_fresh_ladder_warns_it_predates_the_score():
    r = _ask("PHI HOU 1st half over 14.5 Q2 5:00 HOU 7 PHI 7")
    assert any("outside it" in w or "earlier score" in w for w in r["warnings"])


def test_endpoint_logs_and_never_calls_out(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.app import app
    c = app.test_client()
    assert c.get("/scenario").status_code == 200
    assert c.post("/api/scenario/ask", json={}).status_code == 400
    with mock.patch.object(mk, "latest_inplay_grid", return_value=(_grid(), {})), mock.patch.object(A.st, "nfl_game_state", return_value=None):
        r = c.post("/api/scenario/ask", json={"question": "PHI HOU o/u 14.5"})
    assert r.status_code == 200 and r.get_json()["id"]
    logs = list((tmp_path / "scenario").glob("scenario_log_*.jsonl"))
    assert logs and json.loads(logs[0].read_text().splitlines()[0])["question"] == "PHI HOU o/u 14.5"


def test_prop_answer_uses_state_expectation_and_never_beyond_lean(tmp_path, monkeypatch):
    import json as _j
    (tmp_path / "nfl_source").mkdir()
    (tmp_path / "nfl_source" / "nfl_prop_projections_2026_wk16.json").write_text(_j.dumps({"sim_rows": [
        {"market": "passing_yards::c.j. stroud::200.5", "entity": "C.J. Stroud", "projected_value": 240.0, "projected_sd": 80, "player_team": "HOU", "sample_games": 14}]}))
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    grid = _grid()
    for side, price in (("over", -115), ("under", -115)):
        grid["cards"].append({"event_id": "E1", "kind": "prop", "market": "Passing Yards", "player_name": "C.J. Stroud", "side": side,
                              "line": 215.5, "odds": price, "home_team": "Philadelphia Eagles", "away_team": "Houston Texans",
                              "quote": {"bookmaker": "bk", "book_age_seconds": 20, "fair_probability": 0.5}})
    from syndicate.features.scenario import props as P
    tot = Index.from_json({"games": [{"id": f"g{i}", "season": 2024, "spread": 0, "total": 45, "h": list(_index().h[i]), "a": list(_index().a[i])} for i in range(60)]})
    rng = np.random.default_rng(3)
    n = 400
    cum = np.cumsum(rng.poisson(4.0, (n, 61)), axis=1).astype(np.int16)
    pidx = P.PropIndex(np.zeros(n, dtype=np.int8), np.zeros(n, dtype=np.int8), np.full(n, 2024), np.full(n, 240.0, dtype=np.float32), cum,
                       rng.normal(0, 7, (n, 61)).astype(np.float32), np.array(["x"] * n), np.array(["p"] * n))
    with mock.patch.object(mk, "latest_inplay_grid", return_value=(grid, {})), mock.patch.object(A.st, "nfl_game_state", return_value=None), \
         mock.patch.object(A, "_props_index", return_value=pidx):
        r = A.answer("CJ Stroud passing yards over 215.5 Q2 10:00 HOU 14 PHI 3", choice={"so_far": 140, "price": -115})
    assert r["ok"], r
    assert r["prop"]["player"] == "C.J. Stroud" and r["prop"]["so_far"] == 140 and r["prop"]["expectation"] == 240.0
    assert r["recommendation"]["action"].split(" (")[0] in ("NO BET", "LEAN OVER", "LEAN UNDER")
    assert len(r["script_effect"]) == 3 and "untested" in r["recommendation"]["label"].lower()
    # asked for his stat so far with nothing typed and no live box: it asks rather than guessing
    with mock.patch.object(mk, "latest_inplay_grid", return_value=(grid, {})), mock.patch.object(A.st, "nfl_game_state", return_value=None), \
         mock.patch.object(A, "_props_index", return_value=pidx):
        r2 = A.answer("CJ Stroud passing yards over 215.5 Q2 10:00 HOU 14 PHI 3")
    assert not r2["ok"] and r2.get("needs_input") == "so_far"


# ---- automatic board: nothing may need to be typed -------------------------------------------------

FIXTURE = Path(__file__).parent / "fixtures" / "scenario_replay" / "hou_phi_2026-12-25T0141Z.json"


def _replay_board():
    from syndicate.features.scenario.board import build_board
    from syndicate.features.scenario.sources import replay_sources
    src = replay_sources(str(FIXTURE))
    return build_board(src)


def test_board_fills_every_field_from_recorded_sources_with_nothing_typed():
    board = _replay_board()
    assert len(board["games"]) == 1
    g = board["games"][0]
    assert g["status"] == "live" and not g.get("missing"), g.get("missing")
    u = g["state_used"]
    # game, score, clock, possession, pregame total all present without any input
    for k in ("home_pts", "away_pts", "clock", "pregame_total", "pregame_total_source", "possession", "down_distance"):
        assert u.get(k) not in (None, ""), f"{k} had to be typed"
    assert (u["away_pts"], u["home_pts"], u["clock"]) == (7, 0, "Q1 2:45")
    assert u["pregame_total"] == 35.5 and "nflverse" in u["pregame_total_source"]
    assert g["script"] and g["projected_script"]
    ok = [m for m in g["markets"] if m["status"] == "ok"]
    assert len(ok) >= 6
    for m in ok:
        assert m["recommendation"]["action"], m
        if m["kind"] == "total":
            # line, price and the price's age are all read, never asked for
            assert m["line"] is not None and m["price_age_seconds"] is not None
            assert any(o["price"] is not None for o in m["recommendation"]["options"])
            assert m["similar"]["effective_games"] > 0
    assert not any("clarify" in m for m in ok)
    # the already-decided Q1 5.5 line (7 points in) is not offered as a bet
    assert any("1st quarter" in d["label"].lower() for d in g["decided"])
    # ranking: leans, if any, come first
    # leans are switched off after the live-price test: nothing on the board may say LEAN
    assert not any(str(m["recommendation"]["action"]).startswith("LEAN") for m in ok)
    assert A.LEANS_ENABLED is False


def test_board_says_plainly_when_live_data_is_missing():
    from syndicate.features.scenario.board import Sources, build_game
    from syndicate.features.scenario.sources import replay_sources
    src = replay_sources(str(FIXTURE))
    bare = Sources(grid=src.grid, state_for=lambda g: {"in_progress": True, "final": False, "period": 1, "clock_seconds": None,
                                                        "home_pts": None, "away_pts": None},
                   pregame_for=src.pregame_for, index=src.index)
    g = build_game(src.grid["cards"][0] and {"event_id": "3f226ec5402c6ec4d84a59be80c2fa67", "home": "Philadelphia Eagles",
                                             "away": "Houston Texans", "commence": None}, bare)
    assert g["missing"] and "can't price" in g["missing"][0] and not g["markets"]
    nogrid = Sources(grid={"cards": []}, state_for=src.state_for, pregame_for=src.pregame_for, index=src.index)
    g2 = build_game({"event_id": "x", "home": "Philadelphia Eagles", "away": "Houston Texans"}, nogrid)
    assert g2["status"] == "live" or g2["status"] == "soon"


def test_board_endpoints_read_the_snapshot_and_report_a_missing_one(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.app import app
    from syndicate.blueprints import scenario as sb
    sb._SNAP.clear()
    c = app.test_client()
    r = c.get("/api/scenario/board").get_json()
    assert r["ok"] is False and "Nothing is guessed" in r["missing"]
    board = _replay_board(); board["source"] = "replay"
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "snapshot_nfl.json").write_text(json.dumps(board, default=str))
    sb._SNAP.clear()
    r = c.get("/api/scenario/board").get_json()
    assert r["ok"] and r["games"][0]["status"] == "live" and r["games"][0]["away_pts"] == 7 and r["games"][0]["leans"] >= 0
    g = c.get("/api/scenario/game/3f226ec5402c6ec4d84a59be80c2fa67").get_json()
    assert g["ok"] and g["game"]["markets"] and not g["stale"]
    assert c.get("/api/scenario/game/nope").status_code == 404


def test_board_props_are_numbers_only_and_need_the_live_box(tmp_path, monkeypatch):
    (tmp_path / "nfl_source").mkdir()
    (tmp_path / "nfl_source" / "nfl_prop_projections_2026_wk16.json").write_text(json.dumps({"sim_rows": [
        {"market": "passing_yards::c.j. stroud::200.5", "entity": "C.J. Stroud", "projected_value": 240.0, "projected_sd": 80,
         "player_team": "HOU", "sample_games": 14}]}))
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.features.scenario.board import Sources, build_game
    from syndicate.features.scenario.sources import replay_sources
    src = replay_sources(str(FIXTURE))
    game = {"event_id": "3f226ec5402c6ec4d84a59be80c2fa67", "home": "Philadelphia Eagles", "away": "Houston Texans", "commence": None}
    # synthetic box (NOT recorded): proves the wiring; the fixture itself carries no box
    box = [{"player_name": "C.J. Stroud", "pass_yards": 69.0, "pass_attempts": 9.0}]
    with_box = Sources(grid=src.grid, state_for=src.state_for, pregame_for=src.pregame_for, index=src.index, box_for=lambda g: box)
    g = build_game(game, with_box)
    props = [m for m in g["markets"] if m["kind"] == "prop"]
    assert props, g.get("props_note")
    assert all(str(m["recommendation"]["action"]) == "NO BET" and "never lean" in m["recommendation"]["reasons"][0] for m in props)
    no_box = Sources(grid=src.grid, state_for=src.state_for, pregame_for=src.pregame_for, index=src.index, box_for=lambda g: None)
    g2 = build_game(game, no_box)
    assert not [m for m in g2["markets"] if m["kind"] == "prop"] and "live box score" in g2["props_note"]


def test_page_builds_the_board_itself_when_no_worker_snapshot(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.app import app
    from syndicate.blueprints import scenario as sb
    from syndicate.features.scenario import sources
    sb._SNAP.clear(); sb._WEB_BUILT.clear()
    with mock.patch.object(sources, "live_sources", side_effect=lambda sport="nfl": sources.replay_sources(str(FIXTURE), sport)):
        r = app.test_client().get("/api/scenario/board").get_json()
        assert r["ok"] and r["games"][0]["status"] == "live" and "built by the page" in r["source"]
        monkeypatch.setenv("SYNDICATE_SCENARIO_WEB_BUILD", "off")
        sb._WEB_BUILT.clear()
        assert app.test_client().get("/api/scenario/board").get_json()["ok"] is False


def test_angles_lines_are_shown_for_a_scheduled_game():
    from syndicate.features.scenario import angles
    g = angles.for_game("PHI", "HOU", "2026-12-24", "Philadelphia Eagles", "Houston Texans")
    assert g and g["groups"] and g["tried"]
    tags = {x["tag"] for grp in g["groups"] for x in grp["lines"]}
    assert tags <= {"matters", "small effect", "too few games to tell", "no effect beyond the line"}
    assert len([x for grp in g["groups"] for x in grp["lines"]]) == 21     # every angle is shown, even when it moves nothing
    assert angles.for_game("PHI", "HOU", "1999-01-01", "a", "b") is None


def test_views_are_logged_once_per_five_minutes_with_state_for_grading():
    from syndicate.features.scenario.board import view_rows
    board = _replay_board()
    memory = {}
    first = view_rows(board, memory)
    assert first and all(r["side"] in ("over", "under", "home", "away") or r["side"] for r in first)
    assert all(r["state"]["clock_seconds"] is not None and r["p"] > 0 for r in first)
    assert view_rows(board, memory) == []                      # same minute: nothing new
    board["built_at"] = board["built_at"] + 301
    assert len(view_rows(board, memory)) == len(first)


def test_count_props_include_zero_games_and_stay_whole_numbers():
    """Parlay-thread bug: Moore over 0.5 receptions read 99% against 47% at the books. Counts were rescaled as if continuous, and the
    history had no row for a receiver who caught nothing. Now: whole numbers, zero games present, levels outside the history refused."""
    import numpy as np
    from syndicate.features.scenario import answer as A, props_answer as PA
    from syndicate.features.scenario.props import similar_spot, STATS
    assert "rec" in PA.LIVE_PROP_STATS and "rush_yds" in PA.HELD_PROP_STATS
    pi = A._props_index()
    rec_final = pi.cum[pi.stat == STATS.index("rec")][:, -1]
    assert 0.05 < float((rec_final == 0).mean()) < 0.25          # zero-catch games exist (about 12%)
    d = similar_spot(pi, stat="rec", t=0, so_far=0, margin=0, expect=2.0)
    assert d is not None and all(float(x).is_integer() for x in d.values)
    assert 0.75 < d.p_over(0.5) < 0.95                            # a 2-catch player catches at least one most games, not 99%+
    assert similar_spot(pi, stat="rec", t=0, so_far=0, margin=0, expect=0.1) is None   # a level the history never saw: no answer


def test_tonight_lines_from_a_recorded_espn_summary():
    from syndicate.features.scenario import tonight
    c = json.loads((FIXTURE.parent / "tonight_hou_phi_2026-12-25T0219Z.json").read_text())
    lines = tonight.lines(c, "PHI", "HOU", "Philadelphia Eagles", "Houston Texans")
    assert any("Houston Texans: 25 plays, 100 yards" in l for l in lines) and any(l.startswith("Drives:") for l in lines)
    assert tonight.compact({}) is None


def test_grader_scores_logged_total_views_against_final_linescores():
    import importlib.util
    spec = importlib.util.spec_from_file_location("grader", str(Path(__file__).resolve().parents[1] / "scripts" / "grade_scenario_views.py"))
    g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
    final = {"home_linescores": [3, 7, 0, 7], "away_linescores": [7, 0, 3, 0], "status": "Final"}      # h1 total 17, full 27
    views = [{"kind": "total", "period": "h1", "line": 14.5, "side": "over", "p": 0.6, "market_p": 0.5, "market": "total_h1", "event_id": "e"},
             {"kind": "total", "period": "full", "line": 27.0, "side": "under", "p": 0.55, "market_p": 0.5, "market": "total_full", "event_id": "e"},   # push: dropped
             {"kind": "total", "period": "full", "line": 30.5, "side": "over", "p": 0.55, "market_p": 0.5, "market": "total_full", "event_id": "e"}]
    r = g.grade(views, final)
    assert [x["won"] for x in r] == [True, False] and len(r) == 2


def test_nba_board_builds_with_48_minute_windows_and_never_leans(monkeypatch):
    """Synthetic NBA state on the recorded grid's shape (lines scaled to NBA size): proves length-2880 windows, no lean, numbers only."""
    import copy
    import numpy as np
    from syndicate.features.scenario.board import Sources, build_game
    from syndicate.features.scenario.similar import Index
    fx = json.loads(FIXTURE.read_text())
    grid = copy.deepcopy(fx["grid"])
    for c in grid["cards"]:
        if c.get("market") == "totals" and c.get("line") is not None:
            c["line"] = round(float(c["line"]) * 5.5 - 0.5, 1) + 0.5
    rng = np.random.default_rng(7)
    n, L = 400, 97
    inc = rng.poisson(1.9, size=(n, L - 1)); inc2 = rng.poisson(1.9, size=(n, L - 1))
    h = np.concatenate([np.zeros((n, 1)), np.cumsum(inc, 1)], 1); a = np.concatenate([np.zeros((n, 1)), np.cumsum(inc2, 1)], 1)
    idx = Index([str(i) for i in range(n)], np.full(n, 2025), np.zeros(n), np.full(n, 224.0) + rng.normal(0, 8, n), h, a, 2880)
    state = {"event_id": "x", "period": 2, "clock_seconds": 300, "home_pts": 55, "away_pts": 52, "home_by_period": [28, 27], "away_by_period": [25, 27],
             "in_progress": True, "final": False, "status": "In Progress"}
    src = Sources(grid=grid, state_for=lambda g: state, pregame_for=lambda g: {"total": 224.5, "spread": 3.0, "gameday": "2026-12-25"}, index=idx, now=1.0)
    g = build_game({"event_id": "3f226ec5402c6ec4d84a59be80c2fa67", "home": "Boston Celtics", "away": "Miami Heat", "commence": None}, src, "nba")
    assert g["state_used"]["length"] == 2880 and g["state_used"]["elapsed"] == 1140
    ms = [m for m in g["markets"] if m["kind"] == "total"]
    assert ms and not any(str((m["recommendation"] or {}).get("action", "")).startswith("LEAN") for m in g["markets"] if m.get("recommendation"))
    q3 = [m for m in ms if m["id"] == "total_q3"]
    assert not q3 or q3[0]["similar"]["points_already_in_window"] == 0
    assert "angles" in g and g["angles"] is None            # NFL-only angles are not shown for NBA


def test_nba_web_state_comes_from_the_apps_stored_live_state_with_no_network(monkeypatch):
    import urllib.request
    from syndicate.features.nba import cards
    from syndicate.features.scenario import nba_live
    payload = {"games": [{"home": "BOS", "away": "MIA", "home_pts": 51, "away_pts": 48, "period": 2, "clock": "3:30", "in_progress": True, "final": False, "event_id": "401909098"},
                         {"home": "GS", "away": "DEN", "home_pts": 0, "away_pts": 0, "period": None, "clock": "", "in_progress": False, "final": False}]}
    monkeypatch.setattr(cards, "_local_live_state_payload", lambda day: payload)
    def boom(*a, **k):
        raise AssertionError("web path made a network call")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    s = nba_live.stored_state_for({"home": "Boston Celtics", "away": "Miami Heat"})
    assert s["period"] == 2 and s["clock_seconds"] == 210 and s["home_pts"] == 51 and s["in_progress"] is True
    assert nba_live.stored_state_for({"home": "Golden State Warriors", "away": "Denver Nuggets"})["in_progress"] is False   # GS -> GSW canonical join
    assert nba_live.stored_state_for({"home": "Utah Jazz", "away": "Miami Heat"}) is None


def test_shared_factor_lines_tags_and_grouping():
    from syndicate.features.shared import factor_lines as F
    assert F.tag_for(0.2, 14, 21, 2000) == "matters"
    assert F.tag_for(0.003, 13, 21, 1051) == "small effect"
    assert F.tag_for(-0.01, 5, 21, 100) == "too few games to tell"
    assert F.tag_for(-0.04, 4, 21, 5000) == "no effect beyond the line"
    a = F.factor_line("x", "X", "g1", on=False, tag="matters", shift=0.1)
    b = F.factor_line("y", "Y", "g1", on=True, tag="small effect", shift=-0.2)
    grp = F.group_lines([a, b], {"g1": "One"}, ["g1"])
    assert grp[0]["lines"][0]["angle"] == "y" and grp[0]["moves"] == 0.3        # lines that apply come first
