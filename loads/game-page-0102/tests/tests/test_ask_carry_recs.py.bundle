"""2026-12-28 Ask changes: one ticket id across pregame and live, the carry into live, Ask's own ledger file, the recommendation log, multi-select keep, the placed button,
league-rank wording, and a leg opening only on our own tested number."""
import json

import pytest

from syndicate.blueprints import scenario as S
from syndicate.features import prediction_ledger as pls
from syndicate.features.shared import ask_bets as AB
from syndicate.features.scenario import ask_recs as AR
from syndicate.features.scenario import live_nfl_talk as N
from syndicate.features.scenario import ticket_talk as T

LIVE = {"event_id": "401", "home": "Dallas Cowboys", "away": "Jacksonville Jaguars", "period": 2, "clock_seconds": 420, "home_pts": 7, "away_pts": 10, "final": False, "state": "in",
        "players": [{"name": "Trevor Lawrence", "side": "away", "team": "JAX", "att": 14, "comp": 9, "pass_yds": 120, "pass_td": 1},
                    {"name": "George Pickens", "side": "home", "team": "DAL", "rec": 3, "rec_yds": 40, "tgt": 5},
                    {"name": "Ryan Flournoy", "side": "home", "team": "DAL", "rec": 2, "rec_yds": 22, "tgt": 3}]}
PRE_GAME = {"event_id": "b1c4", "home": "Dallas Cowboys", "away": "Jacksonville Jaguars", "home_abbr": "DAL", "away_abbr": "JAX"}


def _leg(player, team, stat, side, line, plus=None):
    return {"id": f"player:{player.lower().replace(' ', '_')}:{stat}:{side}", "kind": "player", "player": player, "team": team, "pos": None, "stat": stat, "side": side, "line": line, "plus": plus,
            "price": -110, "book": "draftkings", "source": "named"}


def _pregame_placed():
    legs = [_leg("Trevor Lawrence", "JAX", "pass_td", "over", 1.5, 2), _leg("George Pickens", "DAL", "rec", "under", 5.5), _leg("Ryan Flournoy", "DAL", "rec", "over", 2.5, 3)]
    st = T.new_state(PRE_GAME)
    st["legs"] = legs
    st["price_seen"], st["price_boosted"] = 381, True
    r = T.talk("I bet $100 at +381 boosted", st, [], {}, [PRE_GAME])
    return r["state"]


def test_the_same_ticket_has_one_ref_pregame_and_live():
    pre = _pregame_placed()
    assert pre["placed"]["stake"] == 100 and pre["placed"]["boosted"] is True
    w = N.world_from_box(LIVE)
    st = N.new_state({"event_id": "401", "home": LIVE["home"], "away": LIVE["away"]})
    st["n"] = 7
    it = N.understand("I played Lawrence 2+ passing TDs, Pickens under 5.5 catches and Flournoy 3+ catches at +381 boosted, $100", st, w)
    _b, live, _ok = N.reply(it, st, w)
    assert live["placed"]["ref"] == pre["placed"]["ref"]                       # a different event id and turn count do not make a second row


def test_pregame_ticket_carries_into_live(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    pre = _pregame_placed()
    monkeypatch.setattr(S, "_nfl_box_games", lambda: [LIVE])
    st = S._carry_pregame_to_live(pre)
    assert st["sport"] == "nfl_live" and len(st["placed"]["legs"]) == 3 and st["placed"]["stake"] == 100 and st["placed"]["boosted"] is True
    assert st["placed"]["ref"] == pre["placed"]["ref"]
    monkeypatch.setattr(S, "_nfl_box_games", lambda: [])
    assert S._carry_pregame_to_live(pre)["sport"] == "nfl"                      # not live yet: unchanged


def test_ask_rows_go_to_their_own_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    AB.record_placed_ask(sport="nfl", market="straight", selection="x", price=100, stake=5, ref="r1")
    assert (tmp_path / "ask_ledger.json").exists()
    assert not any(str(r.get("id", "")).startswith("ask:") for r in pls.load_all_predictions())
    assert [r["id"] for r in pls.load_all_predictions(ledger_path=AB.ask_ledger_path())] == ["ask:r1"]


def test_rank_wording_names_the_worst_not_32nd_best():
    assert T.rank_phrase(32) == "worst in the league" and T.rank_phrase(1) == "best in the league"
    assert T.rank_phrase(31) == "2nd worst of 32" and T.rank_phrase(5) == "5th best of 32"


def test_card_and_ticket_use_our_number():
    assert T.used_p({"p_ours": 0.32, "p_market": 0.63}) == 0.32 and T.used_p({"p_ours": 0.7, "p_market": 0.5}) == 0.7


def test_under_support_counts_the_unders_and_against_is_not_called_support():
    leg = {"kind": "player", "player": "George Pickens", "stat": "rec", "side": "under", "line": 5.5}
    assert "stayed under 5.5" in T.side_hit_text(leg, {"recent_n": 6, "recent_side_hit": 4}, short=True)
    x = {"leg": {**leg, "id": "a"}, "detail": {"recent_n": 6, "recent_side_hit": 1, "pre": 5.5}, "p_ours": 0.3}
    assert "Against:" in T.lead_of(x, {}, None) and "Support:" not in T.lead_of(x, {}, None)


def test_keep_takes_several_legs_and_the_buttons_say_so():
    st = T.new_state(PRE_GAME)
    st["legs"] = [_leg("A One", "JAX", "rec", "over", 2.5, 3), _leg("B Two", "DAL", "rec", "over", 3.5, 4), _leg("C Three", "DAL", "att", "over", 20.5, 21)]
    r = T.talk("find a better third", st, [], {}, [PRE_GAME])
    b = next(x for x in r["blocks"] if x["type"] == "buttons")
    assert b["multi"]["done"] == "Done" and len(b["items"]) == 3
    ids = " ".join(i["turn"] for i in b["items"][:2])
    assert [l["id"] for l in T.keep_from("keep " + ids.lower(), st["legs"], [])] == [i["turn"] for i in b["items"][:2]]
    two = {**st, "legs": st["legs"][:2]}
    assert [i["label"] for i in T.buttons(two)["items"] if "third" in i["label"] or "better" in i["label"]] == ["Add a third leg"]
    assert T.buttons(st)["items"][0]["placed_form"] is True and "Where are we" not in [i["label"] for i in T.buttons(st)["items"]]
    assert [i["label"] for i in T.buttons({**st, "placed": {"x": 1}})["items"][:3]] == ["Where are we", "Cash out", "Should I hedge"]


def test_recommendation_log_is_once_per_ticket_and_grades_origin_apart(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_log_bets.json").write_text('{"on": true}')
    legs = [{**_leg("Trevor Lawrence", "JAX", "pass_td", "over", 1.5, 2), "source": "ours"}, _leg("Ryan Flournoy", "DAL", "rec", "over", 2.5, 3)]
    st = {"game": PRE_GAME, "legs": legs}
    items = [{"id": l["id"], "text": T.leg_text(l), "p_ours": 0.5, "p_market": 0.6, "price": -110, "book": "draftkings", "pulled_min": 12, "lead": "why", "strength": "tested"} for l in legs]
    blocks = [{"type": "legs", "items": items}]
    AR.record(tmp_path, st, blocks, 0.3, 0)
    AR.record(tmp_path, st, blocks, 0.3, 0)
    rows = AR.load(tmp_path)
    assert len(rows) == 1 and rows[0]["ticket_origin"] == "mixed" and [l["origin"] for l in rows[0]["legs"]] == ["recommended", "typed"]
    games = {"401": {**LIVE, "event_id": "401", "final": True, "state": "post", "players": [{"name": "Trevor Lawrence", "side": "away", "team": "JAX", "pass_td": 2},
                                                                                            {"name": "Ryan Flournoy", "side": "home", "team": "DAL", "rec": 1}]}}
    rep = AR.grade(tmp_path, games)
    assert rep["ticket_results"]["lost"] == 1 and rep["recommended"]["legs_won"] == 1 and rep["typed"]["legs_decided"] == 1 and rep["typed"]["legs_won"] == 0
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "off"))
    (tmp_path / "off").mkdir()
    AR.record(tmp_path / "off", {"game": PRE_GAME, "legs": legs}, blocks, 0.3, 0)
    assert not (tmp_path / "off" / "ask_recs").exists()                          # off unless the switch is on


def test_a_player_below_the_table_gets_no_tested_number():
    pl = {"name": "Low Volume", "pos": "WR", "pre": {"rec": 0.7}, "last": {"rec": [1, 0, 1, 0, 1, 0]}}
    assert T.matched_chance(pl, "rec", "over", 0.5) is None                     # 0.7 is under the lowest bin (0.8): WRs there caught 1+ in 46% of 2025-26 games, the bin said 63%
    ok = T.matched_chance({**pl, "pre": {"rec": 1.0}}, "rec", "over", 0.5)
    assert ok and 0.4 < ok["p"] < 0.9


def test_a_tough_matchup_is_listed_against_the_leg():
    game = {"home_abbr": "DAL", "away_abbr": "JAX", "home": "Dallas Cowboys", "away": "Jacksonville Jaguars"}
    teams = {"DAL": {"off": {"pass_att": 33, "pass_ypa": 8.5, "rush_att": 29, "rush_ypc": 4.4}, "def_allowed": {"pass_ypa": 8.9, "rush_ypc": 5.2}, "rank_def_allowed": {"pass_ypa": 32, "rush_ypc": 31}},
             "JAX": {"off": {"pass_att": 34, "pass_ypa": 6.5, "rush_att": 30, "rush_ypc": 3.8}, "def_allowed": {"pass_ypa": 6.1, "rush_ypc": 3.6}, "rank_def_allowed": {"pass_ypa": 1, "rush_ypc": 5}}}
    import pytest
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(T, "team_form", lambda: {"teams": teams})
        over = {"kind": "player", "player": "X", "team": "DAL", "stat": "rec", "side": "over", "line": 2.5}
        assert "a tough defense, which works against the over (against the leg)" in T.follows(over, game, {})
        assert "a tough defense, which helps the under (for the leg)" in T.follows({**over, "side": "under"}, game, {})
        assert "a weak defense, which helps the over (for the leg)" in T.follows({**over, "team": "JAX"}, game, {})



def test_a_dry_request_is_answered_but_never_saved(tmp_path, monkeypatch):
    """The day check's test tickets ("I played ... at +200, $10") must not become bet rows once saving is on."""
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_log_bets.json").write_text('{"on": true}')
    pre = _pregame_placed()
    from flask import Flask, g
    app = Flask("t")
    with app.test_request_context("/"):
        g.ask_dry = True
        S._sync_ticket_log(pre)
        S._log({"kind": "x"})
    assert not (tmp_path / "ask_ledger.json").exists() and not list((tmp_path / "scenario").glob("scenario_log_*"))
    with app.test_request_context("/"):
        g.ask_dry = False
        S._sync_ticket_log(pre)
    assert len(pls.load_all_predictions(ledger_path=AB.ask_ledger_path())) == 1


@pytest.fixture(autouse=True)
def _ask_book_first_off():
    """These tests pin Ask's previous numbers (ours first); option A (the book's chance first, 2026-12-28) is tested in tests/test_ask_book_first.py. Plain environ, no monkeypatch fixture
    (a monkeypatch requested by an autouse fixture tears down after the cache-clearing fixtures in conftest and breaks other tests)."""
    import os
    had = os.environ.get("SYNDICATE_ASK_BOOK_FIRST")
    os.environ["SYNDICATE_ASK_BOOK_FIRST"] = "0"
    try:
        yield
    finally:
        if had is None:
            os.environ.pop("SYNDICATE_ASK_BOOK_FIRST", None)
        else:
            os.environ["SYNDICATE_ASK_BOOK_FIRST"] = had
