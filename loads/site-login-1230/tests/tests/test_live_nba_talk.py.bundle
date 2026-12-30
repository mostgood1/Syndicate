"""The live NBA conversation: the message is read in one step and the reply is worked in another, so either can change alone."""
from syndicate.features.scenario import live_nba_sources as NS
from syndicate.features.scenario import live_nba_talk as T

EV = {"event_id": "E9", "home": "New York Knicks", "away": "San Antonio Spurs"}


def P(name, side, mn, pf, pts, reb=3, ast=3):
    return {"name": name, "side": side, "min": mn, "pf": pf, "pts": pts, "reb": reb, "ast": ast, "on": True, "starter": True}


def world(period=3, clock=62, home=61, away=68, towns_pf=4, towns_pts=15, final=False, with_box=True):
    box = {"games": {"1": {"home": EV["home"], "away": EV["away"], "updated": "2026-12-25T19:00:00Z", "period": period, "clock_seconds": clock, "home_pts": home, "away_pts": away, "final": final,
                           "players": [P("Jalen Brunson", "home", 28, 1, 16), P("Josh Hart", "home", 26, 3, 11), P("Karl-Anthony Towns", "home", 26, towns_pf, towns_pts),
                                       P("Mikal Bridges", "home", 26, 2, 4), P("Victor Wembanyama", "away", 24, 2, 23), P("Devin Vassell", "away", 27, 2, 10),
                                       P("Stephon Castle", "away", 21, 3, 3)]}}} if with_box else {}
    from datetime import datetime
    return NS.world_for(EV, grid={"cards": []}, state=None, box=box, now=datetime.fromisoformat("2026-12-25T19:00:20+00:00").timestamp())


def say(text, st, w):
    it = T.understand(text, st, w, [EV])
    blocks, st2, ok = T.reply(it, st, w, [EV])
    return it, blocks, st2, ok


def txt(blocks):
    return " ".join(b["text"] for b in blocks if b["type"] == "text")


def test_whole_live_conversation():
    w = world()
    st = T.new_state(EV)
    it, b, st, ok = say("I need a live SGP for Knicks Spurs", st, w)
    assert it["intent"] == "build" and ok and len(st["legs"]) == 3 and "Spurs" in txt(b)
    it, b, st, ok = say("i need 3 legs, +300", st, w)
    assert it["intent"] == "build" and it["target"] == 300 and st["target"] == 300          # a price with "legs" is a request, not a placed bet
    assert "breaks even at" in txt(b)
    it, b, st, ok = say("I played Brunson 20+, KAT u18.5, Hart 14+", T.new_state(EV), w)     # nicknames and loose typing
    assert it["intent"] == "placed" and [l["key"] for l in st["legs"]] == ["jalen brunson", "karl anthony towns", "josh hart"]
    assert [(l["side"], l["line"]) for l in st["legs"]] == [("over", 19.5), ("under", 18.5), ("over", 13.5)]
    it, b, st, ok = say("I got +675 with the boost", st, w)
    assert it["intent"] == "price" and st["price_seen"] == 675 and st["price_boosted"] is True
    assert "+540 before the boost" in txt(b) and "needs 13% to break even" in txt(b)
    assert 0.12 < T.ticket_numbers(st["legs"], w, st)["joint"] < 0.25


def test_foul_news_comes_from_the_box_and_the_user_can_correct_it():
    st = T.new_state(EV)
    _, _, st, _ = say("I played Brunson 20+, KAT u18.5, Hart 14+", st, world())
    it, b, st2, ok = say("i think KAT fouled out", st, world(towns_pf=5))
    assert "not 6" in txt(b)                                                                 # the feed says 5 fouls: do not just agree
    it, b, st2, ok = say("i think KAT fouled out", st, world(towns_pf=6))
    assert "has 6 fouls and is out" in txt(b)
    it, b, st3, ok = say("i think KAT fouled out", st, world(with_box=False))
    assert "can't see fouls" in txt(b)


def test_without_a_box_file_it_says_so_and_does_not_invent_fouls():
    w = world(with_box=False)
    _, b, st, ok = say("live sgp for knicks spurs", T.new_state(EV), w)
    assert ok and "no live" in txt(b).lower() or "isn't on the live board" in txt(b) or "feed" in txt(b)


def test_a_player_who_has_the_total_is_done_or_dead():
    leg_over = {"key": "jalen brunson", "player": "Jalen Brunson", "stat": "pts", "side": "over", "line": 15.5}
    leg_under = {**leg_over, "side": "under"}
    w = world()
    assert T.leg_status(leg_over, w)["state"] == "done" and T.leg_status(leg_under, w)["state"] == "dead"
    w6 = world(towns_pf=6)
    under = {"key": "karl anthony towns", "player": "KAT", "stat": "pts", "side": "under", "line": 18.5}
    assert T.leg_status(under, w6)["state"] == "done"                                       # fouled out: he cannot add


def test_chances_move_the_way_basketball_does():
    leg = {"key": "josh hart", "player": "Josh Hart", "stat": "pts", "side": "over", "line": 13.5}
    early = T.leg_status(leg, world(period=3, clock=62))["p"]
    late = T.leg_status(leg, world(period=4, clock=120))["p"]
    assert late < early                                                                       # the same need with less time is less likely
    p5 = T.p_at_least(4.0, 3, "pts"); p9 = T.p_at_least(4.0, 9, "pts")
    assert 0 < p9 < p5 < 1


def test_unread_message_asks_one_short_question_and_is_flagged():
    it, b, st, ok = say("what is the meaning of life", T.new_state(EV), world())
    assert not ok and it["intent"] == "unknown" and len(txt(b)) < 300


def test_follow_speaks_only_when_something_changes():
    st = T.new_state(EV)
    _, _, st, _ = say("I played Brunson 20+, KAT u18.5, Hart 14+", st, world())
    _, _, st, _ = say("I got +675 with the boost", st, world())
    blocks, st = T.follow(st, world())
    assert blocks == []
    blocks, st = T.follow(st, world(towns_pf=6, towns_pts=15))
    assert "fouls" in txt(blocks) or "is made" in txt(blocks)


def test_endpoint_routes_nba_and_logs_misses(tmp_path, monkeypatch):
    import json
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_ASK_TALK", "on")
    monkeypatch.setattr(NS, "live_events", lambda: [EV])
    w = world()
    monkeypatch.setattr(NS, "world_for", lambda ev, **k: w)
    from syndicate.app import app
    c = app.test_client()
    r = c.post("/api/ask/talk", json={"text": "live sgp for knicks spurs", "state": None}).get_json()
    assert r["ok"] and r["state"]["sport"] == "nba" and len(r["state"]["legs"]) == 3
    r2 = c.post("/api/ask/talk", json={"text": "tell me a joke", "state": r["state"]}).get_json()
    assert r2["ok"]
    miss = (tmp_path / "scenario" / "ask_misses.jsonl").read_text().strip().splitlines()
    assert json.loads(miss[-1])["text"] == "tell me a joke"


def test_box_file_writer_reads_an_espn_summary():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("wlb", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "write_live_box_nba.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    keys = ["minutes", "points", "threePointFieldGoalsMade-threePointFieldGoalsAttempted", "rebounds", "assists", "steals", "blocks", "fouls"]
    d = {"header": {"competitions": [{"status": {"period": 4, "displayClock": "0:24", "type": {"completed": False, "state": "in"}},
                                      "competitors": [{"homeAway": "home", "score": "84", "team": {"id": "18", "displayName": "New York Knicks"}},
                                                      {"homeAway": "away", "score": "87", "team": {"id": "24", "displayName": "San Antonio Spurs"}}]}]},
         "boxscore": {"players": [{"team": {"id": "18"}, "statistics": [{"keys": keys, "athletes": [
             {"athlete": {"displayName": "Karl-Anthony Towns"}, "starter": True, "active": False, "stats": ["35", "15", "1-4", "9", "2", "0", "1", "6"]},
             {"athlete": {"displayName": "Bench Guy"}, "didNotPlay": True, "stats": []}]}]}]}}
    g = m.game_from_summary(d)
    assert g["home"] == "New York Knicks" and g["clock_seconds"] == 24 and len(g["players"]) == 1
    p = g["players"][0]
    assert p["pf"] == 6 and p["out"] is True and p["pts"] == 15 and p["side"] == "home"


def test_a_question_about_one_leg_does_not_replace_the_ticket_and_one_typo_is_forgiven():
    st = T.new_state(EV)
    _, _, st, _ = say("I played Brunson 20+, KAT u18.5, Hart 14+", st, world())
    it, b, st2, ok = say("what are the chances Hart gets 16+?", st, world())
    assert it["intent"] == "ask_legs" and len(st2["legs"]) == 3 and "unchanged" in txt(b)
    it, b, st2, ok = say("brunsen 22+ pts", T.new_state(EV), world())
    assert it["intent"] == "set_legs" and st2["legs"][0]["key"] == "jalen brunson"


def test_switch_file_turns_the_conversation_on_and_off_without_a_restart(tmp_path, monkeypatch):
    import json
    import syndicate.blueprints.scenario as sc
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_ASK_TALK", raising=False)
    assert sc.talk_enabled() is False
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_talk.json").write_text(json.dumps({"on": True}))
    assert sc.talk_enabled() is True
    (tmp_path / "scenario" / "ask_talk.json").write_text(json.dumps({"on": False}))
    monkeypatch.setenv("SYNDICATE_ASK_TALK", "on")
    assert sc.talk_enabled() is False                                                         # the file wins over the environment


def test_phrases_that_carry_a_price_are_read_for_what_they_ask():
    from syndicate.features.scenario import ask_phrases as AP
    assert AP.first("they offered +300 to cash out") == "cashout" and AP.first("let me know if watson gets hurt") == "watch"
    assert AP.first("what does it need now") == "needs" and AP.first("one leg left") == "needs"
    assert AP.first("get me a +500 ticket") == "build" and AP.asks_of("i need 3 legs, +300") == {"n_legs": 3, "target": 300}
    assert AP.first("i got +300 with the boost") is None


def test_unpriced_markets_are_said_plainly():
    from syndicate.features.scenario import ask_phrases as AP
    assert AP.first("is there value on Love 20+ completions") == "noprice" and AP.unpriced("both teams to score and corners") == "both teams to score"
    assert AP.unpriced("first half receiving yards for Watson") == "half and quarter player props" and AP.unpriced("Watson 3+ catches") is None
    from syndicate.features.scenario import live_nfl_talk as N
    it = N.understand("price on Love 25+ completions?", N.new_state(), {"event": {"home": "Chicago Bears", "away": "Green Bay Packers"}, "state": {"period": 1, "clock_seconds": 600, "home_pts": 0, "away_pts": 0}, "players": {}})
    assert it["intent"] == "no_price"
    b, _, ok = N.reply(it, N.new_state(), {"event": {"home": "Chicago Bears", "away": "Green Bay Packers"}, "state": {"period": 1, "clock_seconds": 600, "home_pts": 0, "away_pts": 0}, "players": {}})
    assert ok and "don't collect prices for NFL completions" in b[0]["text"]


def test_scenario_page_goes_to_the_chat_page_when_the_switch_is_on(tmp_path, monkeypatch):
    import json
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_ASK_TALK", raising=False)
    c = app.test_client()
    assert c.get("/scenario").status_code == 200                 # switch off: the old page as before
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_talk.json").write_text(json.dumps({"on": True}))
    r = c.get("/scenario?sport=nfl")
    assert r.status_code == 302 and r.headers["Location"] == "/ask?sport=nfl"


def _one_leg_left(home, away):
    w = world(period=3, clock=1, home=home, away=away, towns_pf=2, towns_pts=15)
    st = T.new_state(EV)
    it, b, st, ok = say("I played Brunson 15+ points, Hart 10+ points, KAT 18+ points at +675 $20", st, w)
    assert len(st["legs"]) == 3
    return w, st


def test_fourth_quarter_minutes_shrink_with_the_lead_on_both_sides():
    assert T.q4_lead_factor(3) == 1.0 and T.q4_lead_factor(8) == 1.0
    assert 0.6 < T.q4_lead_factor(15) < 0.64 and T.q4_lead_factor(30) == 0.55
    assert T.q4_minutes_factor(4, 12, -15) == T.q4_minutes_factor(4, 12, 15)          # leading or trailing, starters sit
    assert T.q4_minutes_factor(3, 12, 15) > T.q4_minutes_factor(4, 12, 15)            # in the third the lead counts half
    assert T.q4_minutes_factor(2, 30, 20) == 1.0


def test_a_big_deficit_lowers_the_last_leg_against_a_close_game():
    wc, stc = _one_leg_left(home=70, away=72)
    wb, stb = _one_leg_left(home=61, away=76)
    pc = T.ticket_numbers(stc["legs"], wc, stc)["statuses"][2]
    pb = T.ticket_numbers(stb["legs"], wb, stb)["statuses"][2]
    assert pb["p"] < pc["p"] and pb["minutes_left"] < pc["minutes_left"]


def test_one_leg_left_leads_with_the_lock_in_and_hedges_the_same_line():
    w, st = _one_leg_left(home=61, away=76)
    st["placed"] = {"legs": st["legs"], "price": 675, "boosted": True, "dec": 7.75, "stake": 20.0, "last": ["done", "done", "live"], "pf": {}}
    it, b, st2, ok = say("what is the cash out", st, w)
    t = [x["text"] for x in b]
    assert "One leg left" in t[1] and "lock in profit first" in t[1] and "fair cash-out" in t[1]
    assert "same line" in t[2] and "under 17.5" in t[2] and "no result where both bets lose" in t[2]
    it, b, _, _ = say("hedge it, the under is -140", st, w)
    assert "-140" in " ".join(x["text"] for x in b)


def test_hedge_lines_leave_no_gap():
    from syndicate.features.scenario import hedge as H
    assert H.line_gap("over", 17.5, 17.5) == 0 and H.line_gap("over", 17.5, 18.5) == 0
    assert H.line_gap("over", 17.5, 16.5) == 1 and H.line_gap("under", 17.5, 18.5) == 1
    assert H.line_gap("over", 18, 18) == 0                                              # equal integer lines push, they do not lose
    assert H.same_line_hedge("over", 17.5) == {"side": "under", "line": 17.5}
    t = H.lock_in_table(20, 7.75, 0.2, (-110,))
    assert abs(t["rows"][0]["hedge"] - 20 * 7.75 / (1 + 100 / 110)) < 1e-6


def test_close_game_points_chance_matches_the_recorded_table():
    # recorded: starters with 14-18 points and 22-28 minutes after three quarters, trailing 4-8: 62% to get 3+ in the fourth (n=307); within 3: 62%
    w = world(period=3, clock=1, home=60, away=68, towns_pf=2, towns_pts=16)
    w["players"]["karl anthony towns"]["min"] = 25
    leg = {"key": "karl anthony towns", "stat": "pts", "side": "over", "line": 18.5, "player": "Towns"}
    p = T.leg_status(leg, w)["p"]
    assert 0.57 < p < 0.67
    assert T.PTS_Q4_SCALE[0] < T.PTS_Q4_SCALE[1] < 1.0


# ---- logging a ticket from the live chat: read the line, short stat questions, log once, exit plan, cash-out and hedge
def _den_gsw_world():
    from datetime import datetime
    ev = {"event_id": "E7", "home": "Denver Nuggets", "away": "Golden State Warriors"}
    mk = {"pts": "player_points", "reb": "player_rebounds", "ast": "player_assists", "threes": "player_threes"}
    cards = []
    for name, side, lines in (("Brandin Podziemski", "away", {"pts": [17.5], "reb": [4.5], "ast": [4.5]}), ("Jamal Murray", "home", {"pts": [20.5], "reb": [4.5], "ast": [6.5], "threes": [2.5, 4.5]}),
                              ("Nikola Jokic", "home", {"pts": [27.5], "reb": [10.5], "ast": [9.5]})):
        for stat, ls in lines.items():
            for line in ls:
                cards.append({"event_id": "E7", "kind": "prop", "market": mk[stat], "player_name": name, "player_side": side, "line": line, "side": "over", "odds": -110, "actual": 5.0,
                              "quote": {"bookmaker": "draftkings"}})
    box = {"games": {"1": {"home": ev["home"], "away": ev["away"], "updated": "2026-12-26T02:00:00Z", "period": 2, "clock_seconds": 300, "home_pts": 50, "away_pts": 48, "final": False,
                           "players": [P("Brandin Podziemski", "away", 16, 1, 9), P("Jamal Murray", "home", 17, 1, 11), P("Nikola Jokic", "home", 18, 2, 12)]}}}
    return ev, NS.world_for(ev, grid={"cards": cards}, state=None, box=box, now=datetime.fromisoformat("2026-12-26T02:00:20+00:00").timestamp())


TICKET = "PodZ 19+, Murray 5+, Jokic 11+ placed $125 for +195"


def _talker(w, evs):
    def talk(text, st):
        it = T.understand(text, st, w, evs)
        b, st2, ok = T.reply(it, st, w, evs)
        return it, b, st2
    return talk


def test_murray_5_plus_is_threes_when_ask_just_suggested_it_and_jokic_is_asked():
    ev, w = _den_gsw_world()
    talk = _talker(w, [ev])
    st = T.new_state(ev)
    st["legs"] = [{"key": "jamal murray", "player": "Jamal Murray", "stat": "threes", "side": "over", "line": 4.5, "stat_explicit": True}]      # Ask suggested "Murray over 4.5 threes"
    it, b, st = talk(TICKET, st)
    assert it["intent"] == "placed" and txt(b).startswith("Nikola Jokic 11+: ") and "Murray" not in txt(b)
    assert "rebounds" in txt(b) and "assists" in txt(b)
    it, b, st = talk("assists", st)
    assert [l["stat"] for l in st["legs"]] == ["pts", "threes", "ast"]
    t = txt(b)
    assert "Murray 5+ as threes (what we were just talking about)" in t and "Podziemski 19+ as points" in t and "Exit plan on $125 at +195" in t and "leg to watch" in t


def test_without_that_suggestion_murray_5_plus_is_asked_not_guessed_and_threes_is_offered():
    ev, w = _den_gsw_world()
    talk = _talker(w, [ev])
    it, b, st = talk(TICKET, T.new_state(ev))
    assert txt(b).startswith("Jamal Murray 5+: ") and "threes" in txt(b) and "rebounds" in txt(b)
    assert "threes" in [x["turn"] for x in b[-1]["items"]]
    it, b, st = talk("threes", st)
    assert txt(b).startswith("Nikola Jokic 11+: ")
    it, b, st = talk("assists", st)
    assert [l["stat"] for l in st["legs"]] == ["pts", "threes", "ast"] and st["placed"]["stake"] == 125.0 and st["placed"]["price"] == 195
    assert "Noted:" in txt(b)


def test_ticket_logged_once_with_hedge_and_cashout(tmp_path, monkeypatch):
    ev, w = _den_gsw_world()
    talk = _talker(w, [ev])
    st = T.new_state(ev)
    st["legs"] = [{"key": "jamal murray", "player": "Jamal Murray", "stat": "threes", "side": "over", "line": 4.5, "stat_explicit": True}]
    it, b, st = talk(TICKET, st)
    it, b, st = talk("assists", st)
    from syndicate.blueprints import scenario as S
    from syndicate.features import prediction_ledger as pls
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_ASK_LOG_BETS", raising=False)
    S._sync_ticket_log(st)
    assert pls.load_all_predictions(ledger_path=__import__('syndicate.features.shared.ask_bets', fromlist=['x']).ask_ledger_path()) == []                                         # off: nothing written
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_log_bets.json").write_text('{"on": true}')
    S._sync_ticket_log(st); S._sync_ticket_log(st)
    rows = pls.load_all_predictions(ledger_path=__import__('syndicate.features.shared.ask_bets', fromlist=['x']).ask_ledger_path())
    assert len(rows) == 1 and rows[0]["bet_type"] == "parlay" and rows[0]["stake"] == 125 and rows[0]["odds"] == 195 and len(rows[0]["legs"]) == 3
    assert "Jamal Murray over 4.5 threes" in rows[0]["selection"]
    it, b, st = talk("hedged Jokic under 10.5 assists, $60 at -120", st)
    assert it["intent"] == "hedged" and "Recorded the hedge" in txt(b)
    it, b, st = talk("cashed out for $150", st)
    assert it["intent"] == "cashed_out" and "+$25" in txt(b) and st["placed"]["closed"] is True
    S._sync_ticket_log(st)
    rows = {r["id"]: r for r in pls.load_all_predictions(ledger_path=__import__('syndicate.features.shared.ask_bets', fromlist=['x']).ask_ledger_path())}
    ref = "ask:" + st["placed"]["ref"]
    assert len(rows) == 2 and rows[ref]["result"]["pnl"] == 25.0 and rows[ref + ":h1"]["odds"] == -120
    assert T.follow(st, w)[0] == []                                                 # a closed ticket is not followed
    it, b, _ = talk("what is the cash out", st)
    assert it["intent"] == "status"                                                 # a question is still a question
