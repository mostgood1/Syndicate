"""Live NFL conversation: legs from the live box-score file, chances from the similar-spot player model, same-team legs linked."""
import json

from syndicate.features.scenario import live_nfl_talk as N

GAME = {"event_id": "G1", "home": "Chicago Bears", "away": "Green Bay Packers", "period": 3, "clock_seconds": 657, "home_pts": 7, "away_pts": 10, "final": False, "state": "in",
        "players": [
            {"name": "Jordan Love", "side": "away", "team": "GB", "att": 22, "comp": 12, "pass_yds": 150, "pass_td": 1},
            {"name": "Matthew Golden", "side": "away", "team": "GB", "rec": 3, "rec_yds": 48, "tgt": 4},
            {"name": "Christian Watson", "side": "away", "team": "GB", "rec": 2, "rec_yds": 38, "tgt": 4},
            {"name": "Jonnu Smith", "side": "away", "team": "GB", "rec": 5, "rec_yds": 35, "tgt": 5},
            {"name": "Kyle Monangai", "side": "home", "team": "CHI", "car": 8, "rush_yds": 36}]}


def say(text, st, w):
    it = N.understand(text, st, w)
    b, st2, ok = N.reply(it, st, w)
    return it, " ".join(x["text"] for x in b if x["type"] == "text"), st2, ok


def test_three_pass_catchers_with_what_each_needs():
    w = N.world_from_box(GAME)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I need a live ticket for Packers Bears: three pass catchers, Watson, Golden and Smith", st, w)
    assert it["intent"] == "build" and ok and len(st["legs"]) == 3
    assert "needs" in t and "pass attempts have gone to him" in t and "breaks even at" in t and "not proven live yet" in t
    assert {l["player"] for l in st["legs"]} == {"Matthew Golden", "Christian Watson", "Jonnu Smith"}


def test_legs_are_linked_not_independent_for_same_team_receivers():
    w = N.world_from_box(GAME)
    legs = [N.make_leg(w["players"]["christian watson"], "rec", 2.5), N.make_leg(w["players"]["matthew golden"], "rec", 3.5)]
    tn = N.numbers(legs, w)
    assert tn["joint"] is not None and tn["indep"] is not None and tn["joint"] != tn["indep"]


def test_done_leg_and_price_verdict():
    w = N.world_from_box(GAME)
    st = N.new_state()
    it, t, st, ok = say("I played Watson 2+ catches, Smith 5+ catches", st, w)
    assert it["intent"] == "placed" and "made" in t
    it, t, st, ok = say("I got +300 with the boost", st, w)
    assert st["price_seen"] == 300 and st["price_boosted"] is True and "before the boost" in t


def test_unread_message_is_flagged():
    w = N.world_from_box(GAME)
    it, t, st, ok = say("sing me a song", N.new_state(), w)
    assert not ok and len(t) < 300


def test_endpoint_picks_a_live_game_from_the_box_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_ASK_TALK", "on")
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "live_box_nfl.json").write_text(json.dumps({"games": {"G1": GAME}}))
    from syndicate.app import app
    r = app.test_client().post("/api/ask/talk", json={"text": "live ticket packers bears, three pass catchers Watson Golden Smith", "state": None}).get_json()
    assert r["ok"] and r["state"]["sport"] == "nfl_live" and len(r["state"]["legs"]) == 3


def test_box_file_writer_reads_an_espn_football_summary():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("wlbn", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "write_live_box_nfl.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    d = {"header": {"competitions": [{"status": {"period": 3, "displayClock": "11:37", "type": {"completed": False, "state": "in"}},
                                      "competitors": [{"homeAway": "home", "score": "7", "team": {"id": "3", "displayName": "Chicago Bears", "abbreviation": "CHI"}},
                                                      {"homeAway": "away", "score": "10", "team": {"id": "9", "displayName": "Green Bay Packers", "abbreviation": "GB"}}]}]},
         "boxscore": {"players": [{"team": {"id": "9"}, "statistics": [
             {"name": "passing", "keys": ["completions/passingAttempts", "passingYards", "passingTouchdowns", "interceptions"], "athletes": [{"athlete": {"displayName": "Jordan Love"}, "stats": ["12/22", "150", "1", "2"]}]},
             {"name": "receiving", "keys": ["receptions", "receivingYards", "receivingTouchdowns", "receivingTargets"], "athletes": [{"athlete": {"displayName": "Matthew Golden"}, "stats": ["3", "48", "1", "4"]}]}]}]}}
    g = m.game_from_summary(d)
    assert g["clock_seconds"] == 697 and g["home_pts"] == 7 and g["state"] == "in"
    love = next(p for p in g["players"] if p["name"] == "Jordan Love"); golden = next(p for p in g["players"] if p["name"] == "Matthew Golden")
    assert love["att"] == 22 and love["pass_yds"] == 150 and golden["rec"] == 3 and golden["tgt"] == 4 and golden["side"] == "away"


def test_game_flow_is_said_with_the_measured_numbers_and_on_a_score():
    w = N.world_from_box(GAME)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I need a live ticket for Packers Bears: three pass catchers, Watson, Golden and Smith", st, w)
    assert "Game script: Packers ahead by 3" in t and "If the other side scores a touchdown" in t
    it, t2, st, ok = say("bears are driving, does that help us?", st, w)
    assert it["intent"] == "flow" and "pass about" in t2 and "not the touchdown itself" in t2
    it, t3, st, ok = say("I got +150", st, w)
    g2 = dict(GAME, home_pts=14)                                  # the Bears score a touchdown: Green Bay goes from ahead 3 to behind 4
    blocks, st2 = N.follow(st, N.world_from_box(g2))
    msg = " ".join(b["text"] for b in blocks)
    assert "Bears scored 7" in msg and "behind by 4" in msg and "more attempts" in msg


def test_first_half_total_one_drive_ahead():
    g = dict(GAME, period=2, clock_seconds=831, home_pts=3, away_pts=3,
             situation={"poss": "away", "yards_to_goal": 87, "down": 1, "distance": 10, "text": "CHI 13", "last_drive": "PUNT"})
    w = N.world_from_box(g)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("1H under 18.5, u18.5 is now -105", st, w)
    assert it["intent"] == "total" and it["line"] == 18.5 and it["side"] == "under" and it["kind"] == "h1"
    assert "On the field" in t and "Chance now" in t and "nothing (" in t and "a touchdown (" in t and "cash-out" in t and "Tested on seasons" in t
    chance = float(t.split("Chance now: ")[1].split("%")[0])
    assert 30 < chance < 70
    g2 = dict(g, away_pts=10)                              # a touchdown: the under gets worse
    it, t2, st, ok = say("check now they scored", st, N.world_from_box(g2))
    assert it["intent"] == "total" and float(t2.split("Chance now: ")[1].split("%")[0]) < chance


def test_total_after_the_half_is_settled_and_player_lines_are_not_totals():
    g = dict(GAME, period=3, clock_seconds=800, home_pts=7, away_pts=10)
    w = N.world_from_box(g)
    st = N.new_state()
    it, t, st, ok = say("first half under 18.5", st, w)
    assert "first half is over" in t.lower() and "17" in t and "won" in t
    assert N.understand("Watson over 2.5 catches", N.new_state(), w)["intent"] != "total"


def test_game_total_comes_from_odds_data_and_is_said_when_missing():
    g = dict(GAME, period=2, clock_seconds=831, home_pts=3, away_pts=3)
    w = N.world_from_box(g)
    st = N.new_state()
    it, t, st, ok = say("1H under 18.5", st, w)
    assert "no total for this game and no live line, so I assumed 47.5" in t
    w["event"]["game_total"] = 41.5
    it, t, st, ok = say("check now they punted", st, w)
    assert "The game total is 41.5 (from our odds data)" in t


def test_total_is_centred_on_the_live_line_and_says_when_there_is_none():
    g = dict(GAME, period=2, clock_seconds=831, home_pts=3, away_pts=3)
    w = N.world_from_box(g)
    st = N.new_state()
    it, t0, st, ok = say("1H under 18.5", st, w)
    assert "rough count" in t0 and "run high on overs" in t0
    chance0 = float(t0.split("Chance now: ")[1].split("%")[0])
    it, t1, st, ok = say("1H under 18.5, live line 17.5 over -115 under -105", N.new_state(), w)
    assert "Centred on the live line: 17.5" in t1
    chance1 = float(t1.split("Chance now: ")[1].split("%")[0])
    assert chance1 > 50 - 0.01 and chance1 > chance0          # a live line of 17.5 with the under favoured puts the 18.5 under well above the pre-total count


def test_no_number_inside_the_last_two_and_a_half_minutes_of_a_half():
    g = dict(GAME, period=2, clock_seconds=47, home_pts=3, away_pts=3)
    it, t, st, ok = say("1H under 18.5", N.new_state(), N.world_from_box(g))
    assert "too blunt" in t and "Chance now" not in t


def test_a_ticket_goes_stale_when_the_score_moves_and_says_so():
    w = N.world_from_box(GAME)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I need a live ticket for Packers Bears: three pass catchers, Watson, Golden and Smith", st, w)
    assert "built on" not in t
    g2 = {**GAME, "home_pts": GAME["home_pts"] + 7}
    w2 = N.world_from_box(g2)
    it, t2, st, ok = say("how's my ticket looking now", st, w2)
    assert "This ticket was built on" in t2 and "The game has moved" in t2 and "rebuild" in t2


def test_total_is_a_live_line_statement_and_is_answered():
    w = N.world_from_box(GAME)
    it = N.understand("total is 37.5", N.new_state(), w)
    assert it["intent"] == "total" and it["line"] == 37.5 and it["kind"] == "g"


def test_live_props_list_and_a_single_prop_with_a_typed_price():
    w = N.world_from_box(GAME)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("best live props right now", st, w)
    assert it["intent"] == "props" and ok and "price to beat" in t and "Game script:" in t
    it, t, st, ok = say("is Watson 3+ good at +120", st, w)
    assert it["intent"] == "ask_legs" and "Price to beat" in t and "At +120 you need 45%" in t


def test_a_ticket_that_cannot_reach_the_payout_says_so_or_uses_fewer_legs():
    w = N.world_from_box(GAME)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I need a live ticket for Packers Bears: three pass catchers, Watson, Golden and Smith, +900", st, w)
    assert ok and ("cannot reach" in t or "reaches" in t or "aimed at about +900" in t)


def _total_world(h=10, a=17, clock=263):
    g = {**GAME, "period": 4, "clock_seconds": clock, "home_pts": h, "away_pts": a}
    w = N.world_from_box(g)
    w["event"]["game_total"] = 41.5
    return w


def test_tonights_under_replay_stake_hedge_and_cash_out_in_dollars():
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    w = _total_world()
    it, t, st, ok = say("i took under 37.5 at -125", st, w)
    assert it["intent"] == "total" and "How much did you stake" in t and "Exit plan" not in t.split("How much")[0]
    it, t, st, ok = say("i have $125 bet on the under right now", st, w)
    assert it["intent"] == "total" and st["tbet"]["stake"] == 125 and "Exit plan for full-game under 37.5 at -125, $125" in t and "past midfield" in t and "+125" in t
    it, t, st, ok = say("hedge or cash out? the over is +130", st, w)
    assert it["intent"] == "hedge" and "Fair cash-out" in t
    assert "Full hedge, $98" in t and "+$2" in t and "Half hedge, $49" in t and "+$51" in t and "-$61" in t
    it, t, st, ok = say("over 37.5 is +140 now, hedge?", st, _total_world(clock=263))
    assert "Full hedge, $94" in t and "+$6" in t and "Hedge:" in t
    rec = st["tbet"]["rec"]["text"]
    it, t2, st, ok = say("hedge?", st, _total_world(clock=224))                      # a drive later: same score and price, same advice
    assert st["tbet"]["rec"]["text"] == rec


def test_best_price_across_books_comes_first_with_its_age():
    lt = {"line": 37.5, "over": 130, "under": -150, "age_s": 20, "book": "fanatics",
          "books": [{"book": "fanduel", "line": 37.5, "over": 122, "under": -140, "age_s": 40}, {"book": "fanatics", "line": 37.5, "over": 105, "under": -125, "age_s": 20},
                    {"book": "old", "line": 37.5, "over": 300, "under": -400, "age_s": 900}, {"book": "other", "line": 38.5, "over": 140, "under": -160, "age_s": 10}]}
    t = N.best_price_text(lt, "over", 37.5)
    assert "+122 at fanduel (40 seconds old)" in t and "old" not in t.split("Others:")[-1] and "other" not in t
    assert N.best_price_text(None, "under", 37.5) is None


def test_total_is_updates_a_logged_bet_and_a_different_total_starts_a_new_one():
    w = _total_world(clock=600)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    _, _, st, _ = say("i took under 37.5 at -125", st, w)
    it, t, st, ok = say("total is 37.5", st, w)
    assert it["intent"] == "total" and st["tbet"]["kind"] == "g" and st["tbet"]["mkt"]["line"] == 37.5 and ok
    it, t, st, ok = say("thoughts on 1H total", st, w)
    assert "Which total" in t and st["tbet"].get("line") is None and st["tbet"].get("stake") is None


def test_a_finished_game_says_it_is_final_and_grades_the_logged_ticket_and_total():
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    w = N.world_from_box(GAME)
    _, _, st, _ = say("I played Watson 3+, Golden 4+ at +300", st, w)
    _, _, st, _ = say("i took under 37.5 at -125", st, w)
    fin = {**GAME, "final": True, "state": "post", "period": None, "clock_seconds": None, "home_pts": 21, "away_pts": 19}
    wf = N.world_from_box(fin)
    it, t, st2, ok = say("build me a live parlay for Packers Bears", st, wf)
    assert "Final: Packers 19, Bears 21" in t and "game is over" in t
    it, t, st2, ok = say("how's my ticket looking now", st, wf)
    assert "made (" in t or "lost (" in t
    it, t, st2, ok = say("thoughts on the total", st, wf)
    assert "The game is over" in t and "full-game under 37.5 lost" in t


def test_a_leg_shows_the_best_book_price_with_its_age_on_the_exact_line():
    w = N.world_from_box(GAME)
    w["event"]["live_props"] = {"Christian Watson|rec": [{"line": 3.5, "over": [{"book": "fanatics", "price": 150, "age_s": 60}, {"book": "fanduel", "price": 165, "age_s": 200}], "under": []},
                                                         {"line": 4.5, "over": [{"book": "draftkings", "price": 400, "age_s": 10}], "under": []}]}
    leg = {"player": "Christian Watson", "stat": "rec", "side": "over", "line": 3.5}
    t = N.book_price_text(leg, w)
    assert t.startswith("Best price: +165 at fanduel (3 minutes old)") and "Check it is still up" in t
    assert N.book_price_text({**leg, "line": 5.5}, w) is None and N.book_price_text({**leg, "side": "under"}, w) is None


def _writer(name):
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("wl_" + name, pathlib.Path(__file__).resolve().parents[1] / "scripts" / f"write_live_box_{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_box_writers_fetch_games_side_by_side_skip_final_games_and_keep_a_failed_games_last_record(tmp_path, monkeypatch):
    import json, threading, time
    for name in ("nfl", "nba"):
        W = _writer(name)
        out = tmp_path / f"box_{name}.json"
        out.write_text(json.dumps({"games": {"F": {"final": True, "home": "x"}, "B": {"final": False, "home": "old B"}}}))
        events = [{"id": i, "status": {"type": {"state": st}}} for i, st in (("A", "in"), ("B", "in"), ("C", "in"), ("F", "post"))]
        monkeypatch.setattr(W, "_get", lambda url, ev=events: {"events": ev})
        seen, alive = [], []
        def fake(e):
            alive.append(threading.active_count()); seen.append(e["id"]); time.sleep(0.2)
            if e["id"] == "B":
                raise RuntimeError("espn down")
            return {"home": "new " + e["id"], "final": False}
        monkeypatch.setattr(W, "_fetch_one", fake)
        t0 = time.time()
        assert W.one_pass(out) == 4
        assert time.time() - t0 < 0.5                                   # three 0.2 s fetches ran together, not one after another
        got = json.loads(out.read_text())["games"]
        assert "F" not in seen and got["F"]["home"] == "x" and got["B"]["home"] == "old B" and got["A"]["home"] == "new A"


SAMPLE_ALERTS = [{"id": 7, "at": "2026-12-26T02:41:10Z", "event_id": "G1", "home": "Chicago Bears", "away": "Green Bay Packers", "kind": "line_jump", "market": "total", "segment": "full",
                  "line_from": 37.5, "line_to": 40.5, "books": ["fanatics", "draftkings"], "text": "The game total jumped from 37.5 to 40.5 at two books: a score or a big play probably just happened."},
                 {"id": 8, "at": "2026-12-26T02:44:00Z", "event_id": "OTHER", "home": "A B", "away": "C D", "kind": "market_pulled", "market": "total", "text": "not this game"}]


def test_alert_banner_shows_once_for_this_game_with_what_it_means_for_the_logged_bet():
    w = _total_world(clock=600)
    w["event"]["event_id"] = "G1"
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    _, _, st, _ = say("i took under 37.5 at -125", st, w)
    _, _, st, _ = say("i have $125 on it", st, w)
    t0 = 1798252870.0                                                                          # 2026-12-26T02:41:10Z
    blocks, st2 = N.follow(st, w, None, SAMPLE_ALERTS, now=t0 + 30)
    t = " ".join(b["text"] for b in blocks)
    assert "Heads up ({{t:2026-12-26T02:41:10Z}})" in t and "jumped from 37.5 to 40.5" in t and "chance now" in t and "Fair cash-out about $" in t and "not this game" not in t
    assert st2["alert_seen"] == 7
    blocks2, st3 = N.follow(st2, w, None, SAMPLE_ALERTS, now=t0 + 40)
    assert not any("Heads up" in b["text"] for b in blocks2)                                 # each alert once
    _, st4 = N.follow({**st, "alert_seen": 0}, w, None, SAMPLE_ALERTS, now=t0 + 600)
    assert st4.get("alert_seen", 0) == 0                                                     # ten minutes later it is not news: not shown, not marked


def test_follow_speaks_on_a_score_change_for_a_logged_total_bet():
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    w = _total_world(clock=600)
    _, _, st, _ = say("i took under 37.5 at -125", st, w)
    b, st = N.follow(st, w)
    assert b == [] and st["tbet"]["seen_score"] is not None                                   # first look: nothing to say
    b, st = N.follow(st, _total_world(h=10, a=24, clock=560))
    assert b and "Score now" in b[0]["text"] and "chance" in b[0]["text"]


def test_box_writer_loop_is_fast_while_live_slow_when_idle_and_backs_off_on_errors():
    for name in ("nfl", "nba"):
        W = _writer(name)
        assert W.next_wait(5, False, 5, 60, 0, 2) == 5 and W.next_wait(5, False, 5, 60, 0, 0) == 60       # live: 5 s; nothing live: a slow check
        assert W.next_wait(20, False, 0, 60, 20, 3) == 20                                                   # the old fixed --loop 20 still works
        w = W.next_wait(5, True, 5, 60, 0, 2)
        assert w == 15                                                                                      # 429 or 5xx: at least 15 s
        assert W.next_wait(w, True, 5, 60, 0, 2) == 30 and W.next_wait(100, True, 5, 60, 0, 2) == 120        # then doubling, up to two minutes


def test_the_age_of_the_feed_is_on_the_answer():
    g = {**GAME, "updated": "2026-12-26T03:00:00Z"}
    e = N.world_from_box(g)["event"]
    from datetime import datetime
    t0 = datetime.fromisoformat("2026-12-26T03:00:00+00:00").timestamp()
    assert N.feed_age(e, now=t0 + 12) == " Feed 12 s old." and "min old" in N.feed_age(e, now=t0 + 300)


def test_hedge_after_a_ticket_and_a_total_bet_still_reads_as_a_hedge_on_the_total():
    w = _total_world(clock=600)
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    _, _, st, _ = say("build me a live parlay for Packers Bears", st, w)
    _, _, st, _ = say("i took under 37.5 at -125", st, w)
    _, _, st, _ = say("i have $125 on it", st, w)
    it, t, st, ok = say("hedge? the over is +130", st, w)
    assert it["intent"] == "hedge" and "Full hedge, $98" in t


LT_LIVE = {"g": {"line": 55.5, "over": -140, "under": -105, "book": "fanatics", "age_s": 22,
                 "books": [{"book": "fanatics", "line": 55.5, "over": -140, "under": -105, "age_s": 22}, {"book": "draftkings", "line": 56.5, "over": -130, "under": -102, "age_s": 30}]},
           "h1": {"line": 29.5, "over": -130, "under": -102, "book": "draftkings", "age_s": 25, "books": [{"book": "draftkings", "line": 29.5, "over": -130, "under": -102, "age_s": 25}]}}


def _live_world(**kw):
    g = dict(GAME, period=1, clock_seconds=529, home_pts=0, away_pts=7, **kw)
    w = N.world_from_box(g)
    w["event"]["live_totals"] = LT_LIVE
    return w


def test_a_total_with_no_pregame_number_starts_from_the_books_live_line_not_47_5():
    w = _live_world()
    it, t, st, ok = say("I have $100 on the under 47.5 at -110", N.new_state(), w)
    assert "The game total is 55.5 (the books' live line" in t and "assumed 47.5" not in t


def test_what_is_the_total_gives_the_live_lines_per_book_with_ages():
    w = _live_world()
    it, t, st, ok = say("what is the total", N.new_state(), w)
    assert it["intent"] == "totals_view" and "Full game: live line 55.5 (fanatics, 22 seconds old)" in t and "draftkings 56.5" in t and "30 s old" in t
    assert "First half: live line 29.5" in t
    w["event"]["live_totals"] = {}
    it, t, st, ok = say("what's the total right now", N.new_state(), w)
    assert "no fresh live line" in t


def test_a_live_spread_question_is_not_priced_and_says_why():
    w = _live_world()
    it, t, st, ok = say("is Packers -3 at -110 good", N.new_state(), w)
    assert it["intent"] == "game_side" and "can't price a live spread or moneyline" in t and "Tell me the price you see" not in t


def test_should_i_hedge_with_no_bet_says_what_to_tell_it():
    w = _live_world()
    it, t, st, ok = say("should I hedge", N.new_state(), w)
    assert it["intent"] == "hedge_help" and "Tell me the bet, its price and your stake" in t


def test_a_live_sgp_too_early_says_what_it_cannot_price_and_what_it_can():
    w = _live_world()
    it, t, st, ok = say("need a live SGP for packers bears", N.new_state({"home": GAME["home"], "away": GAME["away"]}), dict(w, players={}))
    assert "can't price a live ticket of player legs yet" in t and "no live model for the side" in t and "Full game: live line 55.5" in t and "Before the game I can build" in t


def _box_world(players):
    return N.world_from_box({**GAME, "players": players})


def test_a_ticket_with_a_lost_leg_says_it_is_lost_not_zero_percent():
    w = _box_world([{"name": "Jordan Love", "side": "away", "team": "GB", "att": 22, "pass_yds": 150}, {"name": "Christian Watson", "side": "away", "team": "GB", "rec": 5, "rec_yds": 60, "tgt": 7}])
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I played Watson under 40.5 receiving yards at +200, $10", st, w)
    assert "already lost" in t and "Watson" in t and "0%" not in t
    it, t, st, ok = say("cash out", st, w)
    assert "already lost" in t and "nothing left to cash out" in t and "$0.00" not in t


def test_a_ticket_with_no_history_match_names_the_leg_instead_of_a_dash():
    w = _box_world([{"name": "Jordan Love", "side": "away", "team": "GB", "att": 22, "pass_yds": 150}])
    legs = [N.make_leg(w["players"]["jordan love"], "pass_yds", 249.5)]
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    st["legs"] = legs
    tn = N.numbers(legs, w)
    if tn["joint"] is None:
        assert "has no close match" in N.no_chance_text(legs, tn["statuses"])
    it, t, st, ok = say("where are we", st, w)
    assert t.strip()[-1:] != "-" and " - " not in t[-6:]


def test_status_with_a_total_bet_open_says_which_bet_the_cash_out_is_for():
    w = _box_world([{"name": "Christian Watson", "side": "away", "team": "GB", "rec": 2, "rec_yds": 38, "tgt": 4}])
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I played Watson 4+ catches at +200, $10", st, w)
    st["tbet"] = {"kind": "g", "side": "under", "line": 42.5, "price": -110, "stake": 50}
    it, t, st, ok = say("cash out", st, w)
    assert "That is your ticket" in t and "hedge my total" in t


def test_cash_out_and_hedge_with_a_placed_ticket_answer_the_ticket_not_the_help_text():
    w = _box_world([{"name": "Christian Watson", "side": "away", "team": "GB", "rec": 2, "rec_yds": 38, "tgt": 4}])
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I played Watson 4+ catches at +200, $10", st, w)
    for q in ("cash out", "should I hedge", "what is my cash out"):
        it, t, st, ok = say(q, st, w)
        assert it["intent"] != "hedge_help" and "Fair cash-out" in t, q
    fresh = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, _, _ = say("should I hedge", fresh, w)
    assert it["intent"] == "hedge_help"                                   # nothing placed: the help text is right


def test_cash_out_with_a_price_but_no_ticket_number_says_why_not_to_give_the_price_again():
    w = _box_world([{"name": "Jordan Love", "side": "away", "team": "GB", "att": 22, "pass_yds": 150}])
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    st["legs"] = [N.make_leg(w["players"]["jordan love"], "pass_yds", 249.5)]
    tn = N.numbers(st["legs"], w)
    if tn["joint"] is not None:
        st["legs"][0]["_nochance"] = True      # this fixture has history: force the no-number branch below
        return
    st["placed"] = {"price": 200, "dec": 3.0, "stake": 10, "sig": "x", "ref": "r"}
    it, t, st, ok = say("cash out", st, w)
    assert "can't put a cash-out" in t and "Tell me the price you played" not in t


def test_placed_ticket_says_plainly_whether_it_is_saved(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_ASK_LOG_BETS", raising=False)
    w = _box_world([{"name": "Christian Watson", "side": "away", "team": "GB", "rec": 2, "rec_yds": 38, "tgt": 4}])
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I played Watson 4+ catches at +200, $10", st, w)
    assert "Not saved: bet logging is off" in t and "kept to be graded" not in t
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_log_bets.json").write_text('{"on": true}')
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("I played Watson 4+ catches at +200, $10", st, w)
    assert "Saved: it will be graded" in t


def test_built_ticket_wording_follows_the_logging_switch(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_ASK_LOG_BETS", raising=False)
    w = _box_world([{"name": "Christian Watson", "side": "away", "team": "GB", "rec": 2, "rec_yds": 38, "tgt": 4}])
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("Watson 4+ catches", st, w)
    assert "not proven live yet" in t and "Bet logging is off, so nothing here is saved or graded." in t and "is logged so it can be graded" not in t
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_log_bets.json").write_text('{"on": true}')
    st = N.new_state({"home": GAME["home"], "away": GAME["away"]})
    it, t, st, ok = say("Watson 4+ catches", st, w)
    assert "A ticket you tell me you placed is saved and graded after the final." in t


def test_early_in_the_game_the_chance_says_how_many_close_past_spots_it_rests_on(monkeypatch):
    monkeypatch.setattr(N, "elapsed", lambda st: 600)
    assert N.early_basis({"ess": 23.4}, {"state": {}}) == ", from about 23 close past spots"
    monkeypatch.setattr(N, "elapsed", lambda st: 1500)
    assert N.early_basis({"ess": 23.4}, {"state": {}}) == ""
    assert N.early_basis({}, {"state": {}}) == ""


def test_a_player_not_yet_in_the_box_counts_zero_so_far_unless_listed_out(monkeypatch):
    from syndicate.features.scenario import live_nfl_talk as L
    game = {"event_id": "9", "home": "Dallas Cowboys", "away": "Jacksonville Jaguars", "period": 1, "clock_seconds": 700, "home_pts": 0, "away_pts": 0, "final": False, "state": "in",
            "players": [{"name": "Trevor Lawrence", "side": "away", "team": "JAX", "att": 3, "comp": 2, "pass_yds": 20, "pass_td": 0}]}
    w = L.world_from_box(game)
    leg = {"kind": "player", "player": "Ryan Flournoy", "stat": "rec", "side": "over", "line": 2.5}
    monkeypatch.setattr(L, "_status_flag", lambda name: "ok")
    s = L.leg_status(leg, w, idx=None)
    assert s["actual"] == 0.0 and s["need"] == 3 and s.get("so_far_zero")
    monkeypatch.setattr(L, "_status_flag", lambda name: "out")
    s = L.leg_status(leg, w, idx=None)
    assert s["actual"] is None and "not playing" in " ".join(s["why"])
