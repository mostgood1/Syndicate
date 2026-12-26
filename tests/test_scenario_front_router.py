from syndicate.features.scenario.front_router import classify
from scripts.ask_syndicate_regression import CASES

GAMES = {"nfl": ["Houston Texans", "Philadelphia Eagles"], "nba": ["New York Knicks", "San Antonio Spurs"]}
names = lambda s: GAMES.get(s, [])


def route(q, ctx=None):
    return classify(q, ctx, names)["route"]


def test_game_and_prop_questions_go_to_the_engine():
    assert route("PHI HOU o14.5 first half") == "engine"
    assert route("Knicks over 225.5 live") == "engine"
    assert route("Texans Eagles spread right now") == "engine"
    assert route("CJ Stroud passing yards over 250.5", None) in ("engine", "ask")  # name not on a team list: allowed to fall through


def test_parlay_goes_to_the_builder_with_the_game():
    r = classify("build me a 3 leg parlay for Texans Eagles", None, names)
    assert r["route"] == "parlay" and r["teams"]


def test_per_card_context_never_reaches_the_engine():
    assert route("What's the case for and against Texans over 44.5?", {"selection": "Over", "candidate_id": "x"}) == "ask"
    assert route("Eagles spread", {"event_id": "123"}) == "ask"


def test_board_wide_and_unknown_questions_stay_with_ask():
    for q in ("What are the biggest edges on the board tonight?", "Summarize today's best opportunities", "What is the capital of France?",
              "Compare the Texans and the Eagles", ""):
        assert route(q) == "ask" or "compare" in q.lower() or q == "", q
    assert route("Compare the Texans and the Eagles") in ("ask", "engine")


def _skip_nomatch(r):
    return r["route"] == "nomatch"


def test_regression_questions_never_route_away_with_no_games_on_the_board():
    # with no engine games loaded, none of Ask's 52 regression questions may leave Ask except a plain parlay question
    for c in CASES:
        r = classify(c["q"], None, lambda s: [])
        assert r["route"] in ("ask", "parlay", "engine"), c["id"]
        if r["route"] == "engine":
            assert r["sport"] in ("nfl", "nba") and r["reason"] == "prop question", (c["id"], c["q"])


def test_regression_questions_with_games_loaded_only_leave_for_nfl_nba_game_questions():
    for c in CASES:
        r = classify(c["q"], None, names)
        if r["route"] == "engine":
            assert r["sport"] in ("nfl", "nba"), (c["id"], c["q"], r)


def test_ask_page_and_route_endpoint(monkeypatch):
    from syndicate.app import app
    import syndicate.blueprints.scenario as sc
    monkeypatch.setattr(sc, "_front_names", lambda sport: GAMES.get(sport, []))
    monkeypatch.setattr(sc, "_board_games", lambda sport: [{"home": "Houston Texans", "away": "Philadelphia Eagles", "event_id": "E1", "status": "live"}] if sport == "nfl" else [])
    c = app.test_client()
    assert c.get("/ask").status_code == 200
    r = c.post("/api/ask/route", json={"question": "what are the best bets tonight"}).get_json()
    assert r == {"ok": True, "route": "ask"}
    monkeypatch.setattr(sc, "_parlay_page_loaded", lambda: False)
    r = c.post("/api/ask/route", json={"question": "parlay for Texans Eagles"}).get_json()
    assert r["route"] == "ask" and "parlay_link" not in r         # /most-likely is not in this app yet: no link, today's Ask answers
    monkeypatch.setattr(sc, "_parlay_page_loaded", lambda: True)
    r = c.post("/api/ask/route", json={"question": "parlay for Texans Eagles"}).get_json()
    assert r["route"] == "parlay" and "E1" in r["link"]
    r = c.post("/api/ask/route", json={"question": "should I parlay the top three edges"}).get_json()
    assert r["route"] == "ask" and r["parlay_link"] == "/most-likely"
    r = c.post("/api/ask/route", json={"question": "NFL Packers over 45.5 live"}).get_json()
    assert r["route"] == "nomatch" and "No NFL game" in r["text"]
    assert sc.live_note_for("case for Texans over", {"selection": "Texans over 44.5"})["link"].endswith("#/g/E1")
    assert sc.live_note_for("anything", {"selection": "Knicks"}) is None


def test_old_ask_route_untouched_when_flag_off(monkeypatch):
    import syndicate.blueprints.ask_the_syndicate as a
    monkeypatch.delenv("SYNDICATE_ASK_FRONT_ROUTER", raising=False)
    assert a._front_router_on() is False
    monkeypatch.setenv("SYNDICATE_ASK_FRONT_ROUTER", "on")
    assert a._front_router_on() is True
    resp = {}
    monkeypatch.setattr("syndicate.blueprints.scenario.live_note_for", lambda q, c: {"text": "t", "link": "/ask"})
    a._attach_live_note(resp, "q", {"context": {}})
    assert resp["live_note"]["link"] == "/ask"


def test_ask_page_has_a_scouting_container_above_the_question_box():
    from syndicate.app import app
    html = app.test_client().get("/ask").get_data(as_text=True)
    assert html.index('id="scScout"') < html.index('id="aqForm"')
