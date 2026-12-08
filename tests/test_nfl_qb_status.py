"""NFL QB-change capture (`SYNDICATE_NFL_QB_CHANGE_ADJ`), DEFAULT OFF. Spec:
`.syndicate/findings_2026-12-08_nfl_qb_change_prereg.md`.

REACHABILITY FIRST: off sends no request and writes nothing; shadow writes a capture whose E0_adj is exactly
E0 + 2.86 x. Then the frozen definitions: usual starter (mode, ties -> most recent), announced starter
(QB1 past Out/Doubtful), x (both flagged -> 0), and never-backfill.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts import capture_nfl_qb_status as C  # noqa: E402
from syndicate.features.nfl import qb_status as Q  # noqa: E402


def _pbp(rows):
    out = []
    for gid, week, team, gsis, name, attempts in rows:
        out += [{"season_type": "REG", "pass_attempt": "1", "passer_player_id": gsis, "passer_player_name": name,
                 "posteam": team, "game_id": gid, "week": str(week)}] * attempts
    return out


@pytest.mark.parametrize("raw,mode", [(None, "off"), ("", "off"), ("yes", "off"), ("1", "off"), ("SHADOW", "shadow"),
                                      ("on", "on"), (" off ", "off")])
def test_mode_absent_and_garbage_are_off(monkeypatch, raw, mode):
    if raw is None:
        monkeypatch.delenv(Q.ENV, raising=False)
    else:
        monkeypatch.setenv(Q.ENV, raw)
    assert Q.qb_change_mode() == mode


def test_game_starter_is_most_attempts_and_reg_only():
    rows = _pbp([("g1", 1, "KC", "A", "P.Mahomes", 30), ("g1", 1, "KC", "B", "J.Fields", 5)])
    rows += [{**rows[0], "season_type": "POST", "game_id": "p1"}] * 3
    s = Q.game_starters(rows)
    assert s == {("g1", "KC"): {"week": 1, "gsis": "A", "name": "P.Mahomes"}}


def test_usual_starter_is_the_mode_before_the_week_ties_to_most_recent():
    s = Q.game_starters(_pbp([("g1", 1, "KC", "A", "P.Mahomes", 30), ("g2", 2, "KC", "B", "J.Fields", 30),
                              ("g3", 3, "KC", "A", "P.Mahomes", 30), ("g4", 4, "KC", "B", "J.Fields", 30),
                              ("g5", 5, "KC", "B", "J.Fields", 30)]))
    assert Q.usual_starters(s, before_week=5)["KC"]["gsis"] == "B"  # 2-2 tie -> most recent (week 4, B)
    assert Q.usual_starters(s, before_week=4)["KC"]["gsis"] == "A"  # A 2, B 1
    assert Q.usual_starters(s, before_week=6)["KC"]["starts"] == 3  # weeks < 6 only


def test_announced_starter_skips_out_and_doubtful_only():
    depth = [{"espn_id": "1", "name": "Q One", "status": "Out"}, {"espn_id": "2", "name": "Q Two", "status": ""},
             {"espn_id": "3", "name": "Q Three", "status": ""}]
    assert Q.announced_starter(depth, {})["espn_id"] == "2"
    assert Q.announced_starter(depth, {"2": "Doubtful"})["espn_id"] == "3"  # league feed also counts
    assert Q.announced_starter(depth[1:], {"2": "Questionable"})["espn_id"] == "2"
    assert Q.announced_starter([depth[0]], {}) is None


def test_same_player_by_id_then_by_name():
    assert Q.same_player({"espn_id": "9", "name": "X"}, {"gsis": "G", "name": "P.Mahomes"}, {"G": "9"}) is True
    assert Q.same_player({"espn_id": "8", "name": "X"}, {"gsis": "G", "name": "P.Mahomes"}, {"G": "9"}) is False
    assert Q.same_player({"espn_id": "8", "name": "Patrick Mahomes"}, {"gsis": "G", "name": "P.Mahomes"}, {}) is True
    assert Q.same_player({"espn_id": "8", "name": "Justin Fields"}, {"gsis": "G", "name": "P.Mahomes"}, {}) is False
    assert Q.same_player({"espn_id": "8", "name": "Fields"}, {"gsis": "G", "name": "Mahomes"}, {}) is None


@pytest.mark.parametrize("home,away,x", [(False, False, 0), (True, False, -1), (False, True, 1), (True, True, 0),
                                         (None, False, None), (False, None, None)])
def test_x(home, away, x):
    assert Q.qb_change_x(home, away) == x


def test_depth_chart_and_league_feed_parsers():
    payload = {"depthchart": [{"positions": {"lde": {"athletes": []}}},
                              {"positions": {"qb": {"athletes": [
                                  {"id": 1, "displayName": "A B", "injuries": [{"status": "Out"}]},
                                  {"id": 2, "displayName": "C D", "injuries": []}]}}}]}
    assert Q.depth_chart_qbs(payload) == [{"espn_id": "1", "name": "A B", "status": "Out"},
                                          {"espn_id": "2", "name": "C D", "status": ""}]
    league = {"injuries": [{"injuries": [{"status": "Doubtful", "athlete": {
        "links": [{"href": "https://www.espn.com/nfl/player/_/id/4361272/x"}]}}]}]}
    assert Q.league_injury_status(league) == {"4361272": "Doubtful"}


def test_pregame_events_only_pre_and_maps_espn_codes():
    def ev(i, state, home, away):
        return {"id": i, "date": "2026-12-13T18:00Z", "competitions": [{"status": {"type": {"state": state}},
                "competitors": [{"homeAway": "home", "team": {"abbreviation": home, "id": "1"}},
                                {"homeAway": "away", "team": {"abbreviation": away, "id": "2"}}]}]}
    events = Q.pregame_events({"events": [ev("a", "pre", "LAR", "WSH"), ev("b", "in", "KC", "DEN")]})
    assert [(e["event_id"], e["home"], e["away"]) for e in events] == [("a", "LA", "WAS")]


def _capture(home_depth, away_depth, e0=3.0):
    usual = {"HOM": {"gsis": "H1", "name": "H.One"}, "AWY": {"gsis": "A1", "name": "A.One"}}
    depth = {"1": home_depth, "2": away_depth}
    return Q.build_capture(
        events=[{"event_id": "e", "kickoff": "2026-12-13T18:00Z", "home": "HOM", "away": "AWY", "home_id": "1",
                 "away_id": "2"}],
        usual=usual, gsis_to_espn={"H1": "11", "A1": "21"}, depth_for=lambda tid: depth[tid], league_status={},
        e0_for={("HOM", "AWY"): {"game_id": "g", "e0": e0}}, mode="shadow", now=datetime(2026, 12, 13, tzinfo=timezone.utc))


def test_E0_adj_is_exactly_E0_plus_q_x():
    starter_h = [{"espn_id": "11", "name": "H One", "status": ""}]
    backup_h = [{"espn_id": "11", "name": "H One", "status": "Out"}, {"espn_id": "12", "name": "H Two", "status": ""}]
    starter_a = [{"espn_id": "21", "name": "A One", "status": ""}]
    backup_a = [{"espn_id": "22", "name": "A Two", "status": ""}]
    assert _capture(starter_h, starter_a)["games"][0]["e0_adj"] == 3.0
    g = _capture(backup_h, starter_a)["games"][0]
    assert (g["x"], g["e0_adj"]) == (-1, round(3.0 - Q.Q_POINTS, 3))
    g = _capture(starter_h, backup_a)["games"][0]
    assert (g["x"], g["e0_adj"]) == (1, round(3.0 + Q.Q_POINTS, 3))
    g = _capture(backup_h, backup_a)["games"][0]
    assert (g["x"], g["e0_adj"]) == (0, 3.0)
    cap = _capture(starter_h, starter_a)
    assert cap["served_change"] is False and cap["mode"] == "shadow"


def test_a_failed_team_feed_is_unknown_not_unflagged():
    def boom(_tid):
        raise OSError("down")
    cap = Q.build_capture(events=[{"event_id": "e", "kickoff": "k", "home": "HOM", "away": "AWY", "home_id": "1",
                                   "away_id": "2"}], usual={}, gsis_to_espn={}, depth_for=boom, league_status={},
                          e0_for={}, mode="shadow", now=datetime(2026, 12, 13, tzinfo=timezone.utc))
    assert cap["games"][0]["x"] is None and cap["teams"]["HOM"]["error"]


def test_append_never_rewrites_an_earlier_capture(tmp_path):
    path = tmp_path / "qb_status_2026-12-13.json"
    assert Q.append_capture(path, {"captured_at": "1"}) == 1
    assert Q.append_capture(path, {"captured_at": "2"}) == 2
    assert [c["captured_at"] for c in json.loads(path.read_text())["captures"]] == ["1", "2"]


def test_REACHABILITY_off_sends_no_request_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv(Q.ENV, raising=False)

    def no_network(*_a, **_k):
        raise AssertionError("request sent while off")
    monkeypatch.setattr(Q, "fetch_json", no_network)
    monkeypatch.setattr(C.S, "data_path", lambda *p: tmp_path.joinpath(*p))
    assert C.main([]) == 0
    assert not list(tmp_path.iterdir())


def test_REACHABILITY_shadow_reaches_the_network(monkeypatch):
    monkeypatch.setenv(Q.ENV, "shadow")
    calls = []

    def fake(url, timeout=20.0):
        calls.append(url)
        return {"events": []}
    monkeypatch.setattr(Q, "fetch_json", fake)
    assert C.main(["--horizon-hours", "1"]) == 0
    assert calls and "scoreboard?dates=" in calls[0]
