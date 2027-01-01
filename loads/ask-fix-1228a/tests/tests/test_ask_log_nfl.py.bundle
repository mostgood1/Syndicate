"""NFL Ask ticket logging: live and pregame placed tickets and live totals reach the one ledger once, default off, and are graded after the final."""
import json

from syndicate.blueprints import scenario as S
from syndicate.features import prediction_ledger as pls
from syndicate.features.shared import ask_bets as AB
from syndicate.features.scenario import ask_leg_grade as G
from syndicate.features.scenario import ask_log_nfl as L
from syndicate.features.scenario import live_nfl_talk as N
from syndicate.features.scenario import ticket_talk as T

GAME = {"event_id": "G1", "home": "Indianapolis Colts", "away": "Cincinnati Bengals", "period": 3, "clock_seconds": 600, "home_pts": 10, "away_pts": 24, "final": False, "state": "in",
        "players": [{"name": "Joe Burrow", "side": "away", "team": "CIN", "att": 20, "comp": 14, "pass_yds": 150, "pass_td": 2},
                    {"name": "Ja'Marr Chase", "side": "away", "team": "CIN", "rec": 4, "rec_yds": 40, "tgt": 6},
                    {"name": "Tee Higgins", "side": "away", "team": "CIN", "rec": 3, "rec_yds": 30, "tgt": 5}]}
EV = {"event_id": "G1", "home": GAME["home"], "away": GAME["away"]}


def _on(tmp_path, monkeypatch, on=True):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_ASK_LOG_BETS", raising=False)
    (tmp_path / "scenario").mkdir(exist_ok=True)
    if on:
        (tmp_path / "scenario" / "ask_log_bets.json").write_text('{"on": true}')


def _live_state():
    w = N.world_from_box(GAME)
    st = N.new_state(EV)
    st["n"] = 1
    it = N.understand("I played Chase 5+ catches and Higgins 4+ catches at +260, $20", st, w)
    _b, st, _ok = N.reply(it, st, w)
    return st


def test_live_ticket_is_logged_once_and_only_when_on(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch, on=False)
    st = _live_state()
    assert st["placed"]["ref"] and st["placed"]["stake"] == 20
    S._sync_ticket_log(st)
    assert pls.load_all_predictions(ledger_path=AB.ask_ledger_path()) == []                                   # off: nothing written
    _on(tmp_path, monkeypatch)
    S._sync_ticket_log(st); S._sync_ticket_log(st)
    rows = pls.load_all_predictions(ledger_path=AB.ask_ledger_path())
    assert len(rows) == 1 and rows[0]["id"] == "ask:" + st["placed"]["ref"] and rows[0]["bet_type"] == "parlay" and rows[0]["odds"] == 260
    legs = rows[0]["legs"]
    assert {l["player"] for l in legs} == {"Ja'Marr Chase", "Tee Higgins"} and legs[0]["event_id"] == "G1" and legs[0]["stat"] == "rec"


def test_live_total_is_logged_as_one_straight_row(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    st = {"sport": "nfl_live", "game": EV, "tbet": {"kind": "game", "side": "under", "line": 47.5, "price": -110, "stake": 50, "ref": "abc123", "sig": "x"}}
    S._sync_ticket_log(st); S._sync_ticket_log(st)
    rows = pls.load_all_predictions(ledger_path=AB.ask_ledger_path())
    assert len(rows) == 1 and rows[0]["market"] == "game_total" and rows[0]["stake"] == 50
    assert rows[0]["features_snapshot"]["total"] == {"kind": "game", "side": "under", "line": 47.5}


FINAL = {"G1": {**GAME, "event_id": "G1", "final": True, "state": "post", "home_pts": 17, "away_pts": 38}}


def test_each_leg_is_graded_from_the_final_box():
    r = G.resolve_leg
    assert r({"kind": "player", "player": "Joe Burrow", "stat": "pass_td", "side": "over", "line": 1.5, "event_id": "G1"}, FINAL) == "won"
    assert r({"kind": "player", "player": "Tee Higgins", "stat": "rec", "side": "over", "line": 3.5, "event_id": "G1"}, FINAL) == "lost"
    assert r({"kind": "player", "player": "Tee Higgins", "stat": "rec", "side": "over", "line": 3.0, "event_id": "G1"}, FINAL) == "push"
    assert r({"kind": "player", "player": "Nobody Here", "stat": "rec", "side": "over", "line": 1.5, "event_id": "G1"}, FINAL) == "push"      # did not play: void
    assert r({"kind": "total", "side": "over", "line": 54.5, "event_id": "G1"}, FINAL) == "won"        # 17 + 38 = 55
    assert r({"kind": "total", "side": "under", "line": 55.0, "event_id": "G1"}, FINAL) == "push"
    assert r({"kind": "spread", "team": "Cincinnati Bengals", "line": -20.5, "event_id": "G1"}, FINAL) == "won"                  # won by 21
    assert r({"kind": "spread", "team": "Cincinnati Bengals", "line": -21.0, "event_id": "G1"}, FINAL) == "push"
    assert r({"kind": "spread", "team": "Indianapolis Colts", "line": 20.5, "event_id": "G1"}, FINAL) == "lost"
    assert r({"kind": "side", "team": "Indianapolis Colts", "event_id": "G1"}, FINAL) == "lost"
    assert r({"kind": "player", "player": "Joe Burrow", "stat": "pass_td", "side": "over", "line": 1.5, "event_id": "G1"}, {}) is None        # not final: open
    assert r({"kind": "player", "player": "Joe Burrow", "stat": "pass_td", "side": "over", "line": 1.5, "home": GAME["home"], "away": GAME["away"]}, FINAL) == "won"   # found by teams


def test_settle_writes_each_decided_ticket_once_and_leaves_open_ones(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    st = _live_state()
    st["placed"]["legs"] = [{"player": "Joe Burrow", "key": "joe burrow", "stat": "pass_td", "side": "over", "line": 1.5}, {"player": "Ja'Marr Chase", "key": "ja'marr chase", "stat": "rec", "side": "over", "line": 3.5}]
    S._sync_ticket_log(st)
    S._sync_ticket_log({"sport": "nfl_live", "game": EV, "tbet": {"kind": "h1", "side": "under", "line": 24.5, "price": -110, "stake": 10, "ref": "h1ref", "sig": "y"}})
    (tmp_path / "scenario" / "live_box_nfl.json").write_text(json.dumps({"games": {"G1": FINAL["G1"]}}))
    rep = {r["id"]: r for r in G.settle(tmp_path, write=False)}
    assert rep["ask:" + st["placed"]["ref"]]["result"] == "won" and not rep["ask:" + st["placed"]["ref"]]["written"]
    assert rep["ask:h1ref"]["result"] == "open" and rep["ask:h1ref"].get("needs_half_score")
    G.settle(tmp_path, write=True); G.settle(tmp_path, write=True)
    rows = {r["id"]: r for r in pls.load_all_predictions(ledger_path=AB.ask_ledger_path())}
    won = rows["ask:" + st["placed"]["ref"]]
    assert won["result"]["outcome"] == "win" and abs(won["result"]["pnl"] - 20 * 2.6) < 0.01
    assert not rows["ask:h1ref"].get("result")


def _game():
    return {"event_id": "G1", "home": GAME["home"], "away": GAME["away"], "home_abbr": "IND", "away_abbr": "CIN"}


def test_pregame_ticket_is_noted_with_its_stake_and_logged(tmp_path, monkeypatch):
    _on(tmp_path, monkeypatch)
    st = T.new_state(_game())
    res = T.talk("I bet under 47 at -110, $125", st, [], {}, [_game()])
    placed = res["state"]["placed"]
    assert placed["stake"] == 125 and placed["price"] == -110 and placed["ref"] and placed["legs"][0]["kind"] == "total"
    assert any("Noted:" in b.get("text", "") for b in res["blocks"])
    S._sync_ticket_log(res["state"]); S._sync_ticket_log(res["state"])
    rows = pls.load_all_predictions(ledger_path=AB.ask_ledger_path())
    assert len(rows) == 1 and rows[0]["stake"] == 125 and rows[0]["features_snapshot"]["leg"]["kind"] == "total"


def test_a_question_without_a_stake_is_not_a_placed_bet():
    st = T.new_state(_game())
    res = T.talk("is under 47 at -110 good?", st, [], {}, [_game()])
    assert not res["state"].get("placed") and not any("Noted:" in b.get("text", "") for b in res["blocks"])


def test_prop_markets_in_display_words_are_read_like_the_key_words():
    """The 12-27 candidate file named props "Passing TDs" / "Rushing Attempts"; only the key spellings were read, so Ask saw no player legs."""
    from syndicate.features.scenario import ticket_sources as TS
    for name, stat in [("Passing TDs", "pass_td"), ("Passing Attempts", "att"), ("Rushing Attempts", "car"), ("Rushing Yards", "rush_yds"), ("Receiving Yards", "rec_yds"),
                       ("Receptions", "rec"), ("Passing Yards", "pass_yds"), ("player_pass_tds", "pass_td"), ("player_rush_attempts", "car"), ("player_reception_yds", "rec_yds")]:
        assert TS._stat_of(name) == stat, name
    assert TS._stat_of("Anytime TD") is None


def test_a_typed_spread_is_priced_from_the_spread_offer_at_its_own_line():
    from syndicate.features.scenario import ticket_talk as TT
    offers = [{"kind": "spread", "side": "away", "line": 3.0, "p_market": 0.5, "prices": {"draftkings": -107}},
              {"kind": "spread", "side": "home", "line": -3.0, "p_market": 0.5, "prices": {"draftkings": -113}}]
    away = TT.with_offer({"kind": "spread", "team": "CLE", "stat": "spread", "side": "cover", "line": 3.0, "home": False, "price": None, "book": None}, offers, "draftkings")
    home = TT.with_offer({"kind": "spread", "team": "BAL", "stat": "spread", "side": "cover", "line": -3.0, "home": True, "price": None, "book": None}, offers, "draftkings")
    assert away["price"] == -107 and home["price"] == -113
    other = TT.with_offer({"kind": "spread", "team": "CLE", "stat": "spread", "side": "cover", "line": 4.0, "home": False, "price": None, "book": None}, offers, "draftkings")
    assert other["price"] is None                                   # a line the books don't show: no invented price


def test_game_line_fill_skips_half_and_team_totals_listed_as_totals():
    from syndicate.features.scenario import ticket_talk as TT
    g = {"home": "New York Jets", "away": "New England Patriots", "home_abbr": "NYJ", "away_abbr": "NE"}
    def tot(line, side, books, p, price=-110):
        return {"kind": "total", "side": side, "line": line, "p_market": p, "books": books, "prices": {"draftkings": price}}
    offers = [tot(7.5, "over", 12, .5), tot(7.5, "under", 12, .5), tot(41.5, "over", 9, .49), tot(41.5, "under", 9, .51)]
    legs = TT.game_line_legs(g, offers, "draftkings", 2)
    assert [(l["kind"], l["side"], l["line"]) for l in legs] == [("total", "under", 41.5)]
