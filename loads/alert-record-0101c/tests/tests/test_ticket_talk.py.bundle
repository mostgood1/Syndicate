"""Today's Packers-Bears exchange as the test script. Offer lines and prices below are FIXTURES (not live quotes)."""
import pytest

from syndicate.features.scenario import ticket_talk as T

GAME = {"event_id": "E1", "home": "Chicago Bears", "away": "Green Bay Packers", "home_abbr": "CHI", "away_abbr": "GB"}


def P(player, team, pos, stat, line, side="over", mkt=0.5, dk=None, fan=None):
    return {"kind": "player", "player": player, "team": team, "pos": pos, "stat": stat, "line": line, "side": side, "p_market": mkt, "prices": {"draftkings": dk, "fanatics": fan}}


OFFERS = [
    P("Josh Jacobs", "GB", "RB", "car", 15.5, mkt=0.50, dk=-130, fan=-125), P("Josh Jacobs", "GB", "RB", "car", 17.5, mkt=0.40, dk=+150),
    P("Christian Watson", "GB", "WR", "rec", 2.5, mkt=None, fan=-1100), P("Christian Watson", "GB", "WR", "rec", 3.5, mkt=0.62, fan=+105),
    P("Rome Odunze", "CHI", "WR", "rec", 2.5, mkt=0.72, dk=-250, fan=-260),
    P("Jordan Love", "GB", "QB", "att", 27.5, mkt=None, fan=-1100), P("Jordan Love", "GB", "QB", "att", 29.5, mkt=0.45, dk=+110),
    P("Caleb Williams", "CHI", "QB", "att", 30.5, mkt=0.60, dk=-110),
    P("Kyle Monangai", "CHI", "RB", "rush_yds", 29.5, mkt=0.78, fan=-300),
    {"kind": "total", "side": "under", "line": 57.0, "p_market": 0.73, "prices": {"draftkings": -250, "fanatics": -270}},
    {"kind": "side", "side": "win", "team": "CHI", "line": None, "p_market": 0.62, "prices": {"draftkings": -165, "fanatics": -170}},
    {"kind": "spread", "side": "home", "line": -3.2, "p_market": 0.5, "prices": {}},
]
STORY = {"spread": -3.2, "total": 47.5, "game_total": 47.5, "notes": []}   # today's market: Bears by 3.2, total about 47.5 (home line is negative)
GAMES = [GAME]


def turn(text, state, tap=None):
    return T.talk(text, state, OFFERS, STORY, GAMES, tap=tap)


def text_of(r):
    return " ".join((b.get("text") or " ".join(b.get("lines", []))) for b in r["blocks"])


def test_whole_exchange():
    r = turn("open packers bears", None)
    st = r["state"]
    assert st["game"]["event_id"] == "E1" and 1 <= len(st["legs"]) <= 3
    assert "Bears by 3.2" in text_of(r)                                        # today's market, not the old fixture
    # "Jacobs 16+ carries is the minimum": the carries line re-priced from matched players
    r = turn("Jacobs 16+ carries is the minimum", st); st = r["state"]
    jac = next(l for l in st["legs"] if l.get("player") == "Josh Jacobs")
    assert jac["line"] == 15.5 and jac["plus"] == 16
    # three named legs replace the ticket; the price is for that ticket
    r = turn("Odunze 3+, Watson 3+, under 57 is -135", r["state"]); st = r["state"]
    assert sorted(l["kind"] for l in st["legs"]) == ["player", "player", "total"] and st["price_seen"] == -135
    v = [b for b in r["blocks"] if b["type"] == "verdict"][0]["text"]
    assert v.startswith("Football first:") and "Bears by 3.2" in v and "Odunze 6 of 6" not in v                      # the football reason leads, not a percentage
    assert "92%" not in text_of(r)                              # the -1100 price has its cut removed (87%), so no raw 92% shows
    # two prices in one message = before and after the boost; "+138 boosted" alone = 2.38 decimal, +110 before a 25% boost
    r = turn("Odunze 3+, Watson 4+, under 57 at +110 (+138 boosted)", st); st = r["state"]
    assert st["price_seen"] == 110 and st["price_boosted"] is False and st["boost"] == 0.25
    r = turn("this is +138 WITH the boost", st); v = [b for b in r["blocks"] if b["type"] == "verdict"][0]["text"]
    assert "42%" in v and "+110" in v
    # a new price that comes with a leg not on the ticket: ask, never pile it on as a 4th leg
    n_before = len(r["state"]["legs"])
    r = turn("this is +150 w/o the boost, +188 with the boost. We feel this strong about a Bears win?", r["state"]); st = r["state"]
    assert len(st["legs"]) == n_before and st["price_seen"] == 150
    btn = [b for b in r["blocks"] if b["type"] == "buttons"][0]["items"]
    assert any(i["label"].startswith("Chicago Bears to win +") for i in btn)
    pick = next(i for i in btn if "Watson" in i["label"] and "total" in i["label"] and "Bears" in i["label"]); r = turn(pick["turn"], st); st = r["state"]                                        # tap a three-leg reading
    assert len(st["legs"]) == 3 and any(l["kind"] == "side" for l in st["legs"])
    v = [b for b in r["blocks"] if b["type"] == "verdict"][0]["text"]
    assert "35%" in v and "40%" in v                                                     # 1/2.875 and 1/2.5
    r = turn("how sure are we?", st)
    assert "judgment" in text_of(r) and "no better than the price" in text_of(r)
    # keep Watson and the under, find a better third
    keep = turn("I buy Watson and the under, we need a better 3rd leg", st)
    assert [l.get("player") or l["kind"] for l in keep["state"]["legs"]] == ["Christian Watson", "total"]
    picks = [b for b in keep["blocks"] if b["type"] == "pick"]
    assert picks and all(b["add"]["player"] != "Christian Watson" for b in picks)
    # legs changed: the old price is not applied to the new ticket
    r = turn("Love 28+ attempts", keep["state"])
    assert any(l.get("player") == "Jordan Love" and l["stat"] == "att" for l in r["state"]["legs"])
    assert "different ticket" in text_of(r) and not [b for b in r["blocks"] if b["type"] == "verdict"]


def test_price_disagreement_is_said_and_the_seen_price_wins():
    r = turn("Watson 3+", T.new_state(GAME) | {"game": GAME})
    assert "Check:" not in text_of(r) or "book" in text_of(r)
    r = turn("Watson 3+ at -135", r["state"])
    assert r["state"]["price_seen"] == -135


def test_line_not_offered_reprices_the_named_leg():
    st = turn("Jacobs 16+ carries", T.new_state(GAME) | {"game": GAME})["state"]
    r = turn("the lowest line is 18+", st)
    jac = r["state"]["legs"][0]; assert jac["line"] == 17.5 and jac["plus"] == 18


def test_boost_math():
    assert round(T.boosted(2.5, 0.25), 3) == 2.875 and T.american_of(2.875) == 188
    assert round(T.unboosted(2.38, 0.25), 3) == 2.104
    assert T.parse_price("this is +150 w/o the boost")["with_boost"] is False
    assert T.parse_price("it shows +188 with the 25% boost")["boost"] == 0.25


def test_joint_uses_correlations_and_flips_for_unders():
    a = {"kind": "player", "team": "GB", "stat": "att", "side": "over"}; b = {"kind": "player", "team": "GB", "stat": "rec", "side": "over"}
    indep = 0.6 * 0.6
    assert T.joint([a, b], [0.6, 0.6]) > indep                      # attempts and catches move together
    b_under = dict(b, side="under")
    assert T.joint([a, b_under], [0.6, 0.6]) < indep                # over attempts with under catches is harder


def test_endpoint_default_off_then_on(monkeypatch, tmp_path):
    from syndicate.app import app
    import syndicate.blueprints.scenario as sc
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    c = app.test_client()
    monkeypatch.delenv("SYNDICATE_ASK_TALK", raising=False)
    assert c.post("/api/ask/talk", json={"text": "open"}).get_json()["enabled"] is False
    monkeypatch.setenv("SYNDICATE_ASK_TALK", "on")
    monkeypatch.setattr(sc, "_board_games", lambda sport: [{"event_id": "E1", "home": "Chicago Bears", "away": "Green Bay Packers"}])
    cands = [{"matchup": "Green Bay Packers @ Chicago Bears", "market": "player_receptions", "player": "Rome Odunze", "side": "over", "line": 2.5, "p_market": 0.72,
              "dk_fanatics": {"book": "draftkings", "price": -250}},
             {"matchup": "Green Bay Packers @ Chicago Bears", "market": "totals", "side": "under", "line": 56.5, "p_market": 0.5, "dk_fanatics": {"book": "fanatics", "price": -110}}]
    monkeypatch.setattr(sc, "_candidates", lambda sport: cands)
    r = c.post("/api/ask/talk", json={"text": "", "tap": "ping"}).get_json()
    assert r["enabled"] is True and r["blocks"] == [{"type": "fallthrough"}]
    r = c.post("/api/ask/talk", json={"text": "open packers bears", "state": None}).get_json()
    assert r["state"]["game"]["event_id"] == "E1" and [l["player"] for l in r["state"]["legs"]] == ["Rome Odunze"]
    r2 = c.post("/api/ask/talk", json={"text": "this is +150 w/o the boost", "state": r["state"]}).get_json()
    assert any(b["type"] == "verdict" for b in r2["blocks"]) and r2["state"]["price_seen"] == 150
    r3 = c.post("/api/ask/talk", json={"text": "what is the capital of France", "state": r2["state"]}).get_json()
    assert r3["blocks"] == [{"type": "fallthrough"}]                      # not a ticket turn: today's Ask answers


def test_one_sided_price_has_its_cut_removed():
    assert round(T.implied(-1100), 3) == 0.917 and round(T.fair_from(-1100), 3) == 0.873
    assert round(T.fair_from(-1100, +650), 3) == 0.873                      # both sides shown: the exact de-vig


def test_alternate_spread_leg_and_shared_table_rules():
    spread_offer = {"kind": "spread", "side": "home", "line": -3.5, "p_market": 0.50, "prices": {}}
    offers = OFFERS + [spread_offer]
    r = T.talk("Watson 3+, under 57, Bears +3.5", T.new_state(GAME), offers, STORY, GAMES)
    kinds = sorted(l["kind"] for l in r["state"]["legs"])
    assert kinds == ["player", "spread", "total"]
    sp = [l for l in r["state"]["legs"] if l["kind"] == "spread"][0]
    x = T.leg_chance(sp, offers)
    assert 0.66 < x["p_ours"] < 0.76 and "NFL games since 2018" in x["strength"]
    # shared table: catches are the average of two methods, minus 3 points at 70%+ for 3+, and carries/attempts use the role method
    w = T.form()["players"][T.nk("Christian Watson")]
    m3 = T.matched_chance(w, "rec", "over", 2.5)
    assert m3["method"] == "blend" and "never saw" in m3["record"]
    q = T.matched_chance(T.form()["players"][T.nk("Caleb Williams")], "att", "over", 27.5)
    assert q["method"] == "role"


def test_build_phrases_open_the_game_like_the_word_open_does():
    for msg in ("build me a parlay for Bears Packers", "need a Bears Packers SGP", "I want a ticket for the Bears game",
                "need something pregame that uses the boost", "give me a same game parlay"):
        r = turn(msg, None)
        assert r["state"]["game"]["event_id"] == "E1", msg
        assert any(b["type"] == "legs" for b in r["blocks"]), msg


def test_leg_count_target_and_boost_are_read_and_the_price_is_not_a_seen_price():
    r = turn("need Bears Packers +100 3 legs, 25% boost", None)
    st = r["state"]
    assert st["asks"] == {"n_legs": 3, "target": 100} and st["boost"] == 0.25
    assert st.get("price_seen") is None and len(st["legs"]) <= 3
    r2 = turn("need a Bears Packers parlay, two legs", None)
    assert len(r2["state"]["legs"]) <= 2 and r2["state"]["asks"]["n_legs"] == 2


def test_a_named_ticket_is_not_taken_for_a_build_request():
    r = turn("open Bears Packers", None)
    r = turn("Odunze 3+, Watson 3+, under 57 is -135", r["state"])
    assert [l["kind"] for l in r["state"]["legs"]].count("player") == 2 and r["state"]["price_seen"] == -135


def test_a_team_that_is_not_on_the_board_is_said_not_swapped_for_another_game():
    r = turn("build me a parlay for Rams Seahawks", None)
    t = text_of(r)
    assert "don't have Los Angeles Rams's game on the board" in t or "don't have Seattle Seahawks's game on the board" in t
    assert r["state"].get("game") is None
    r2 = turn("build me a parlay for Bears Packers", None)
    assert r2["state"]["game"]["event_id"] == "E1"


def test_games_are_listed_before_kickoff_from_the_candidate_rows():
    from syndicate.features.scenario import ticket_sources as S
    cands = [{"event_id": "E9", "matchup": "LAR @ SEA"}, {"event_id": "E9", "matchup": "LAR @ SEA"}, {"event_id": "E1", "matchup": "Green Bay Packers @ Chicago Bears"}, {"event_id": "E5", "matchup": "Bad @ Name"}]
    games = S.games_from_candidates(cands)
    assert [(g["away"], g["home"], g["away_abbr"], g["home_abbr"]) for g in games] == [("Los Angeles Rams", "Seattle Seahawks", "LA", "SEA"), ("Green Bay Packers", "Chicago Bears", "GB", "CHI")]
    merged = S.merge_games([{"event_id": "B", "home": "Seattle Seahawks", "away": "Los Angeles Rams", "home_abbr": "SEA", "away_abbr": "LA"}], games)
    assert len(merged) == 2 and merged[0]["event_id"] == "B"


def test_story_total_is_the_full_game_line_not_a_half_or_alternate():
    from syndicate.features.scenario import ticket_sources as S
    offers = [{"kind": "total", "side": "over", "line": ln, "p_market": pm, "prices": {}}
              for ln, pm in ((19.0, 0.50), (19.5, 0.45), (38.5, 0.49), (41.5, 0.40), (35.5, 0.60), (7.5, 0.5), (7.0, 0.5))]
    assert S.story_for({}, offers)["total"] == 38.5


# ---- nothing typed is dropped in silence: a leg that cannot be priced is named back with the reason
def _open():
    return turn("open packers bears", None)["state"]


def test_unpriceable_legs_are_named_back():
    st = _open()
    r = turn("Chicago Bears team total over 22.5", st)
    assert 'I left out "Chicago Bears team total over 22.5"' in text_of(r) and "team total" in text_of(r)
    r = turn("anytime TD Odunze", st)            # parsed now: shown as a leg with no price saved, never dropped
    item = next(i for b in r["blocks"] if b["type"] == "legs" for i in b["items"] if i["text"] == "Rome Odunze anytime TD")
    assert item["price"] is None and item["p_ours"] is None and item["p_market"] is None
    r = turn("Joe Schmo 5+ catches", st)
    assert 'I left out "Joe Schmo 5+ catches"' in text_of(r)


def test_part_of_a_message_skipped_is_said_but_the_rest_is_priced():
    st = _open()
    r = turn("Odunze 3+ catches, Joe Schmo 5+ catches", st)
    t = text_of(r)
    assert 'I left out "Joe Schmo 5+ catches"' in t
    assert any(b["type"] == "legs" for b in r["blocks"])
    assert 'I left out "Odunze' not in t


def test_price_and_question_fragments_are_not_reported_as_skipped():
    st = _open()
    for msg in ("Odunze 3+ catches at +300", "I bet $20 at +400", "why?"):
        assert "I left out" not in text_of(turn(msg, st))


def test_nicknames_and_a_slip_still_find_the_team():
    legs = T.parse_legs("Packrs +3", {"GB", "CHI"}, GAME)
    assert legs and legs[0]["kind"] == "spread" and legs[0]["team"] == "GB"
    assert T.alias_text("Niners -2.5", {"home": "Kansas City Chiefs", "away": "San Francisco 49ers"}) == "49ers -2.5"


# ---- anytime touchdown: the book's price only, never a number for the whole ticket
def _td_offers(player="Josh Jacobs", team="GB", price=-120, book="draftkings"):
    return OFFERS + [{"kind": "td", "player": player, "team": team, "pos": "RB", "stat": "td", "side": "yes", "line": None, "p_market": None, "prices": {book: price}}]


def test_anytime_td_leg_is_parsed_and_shows_the_books_chance_but_no_number_of_ours():
    r = T.talk("Jacobs anytime TD", _open(), _td_offers(), STORY, GAMES)
    item = next(i for b in r["blocks"] if b["type"] == "legs" for i in b["items"] if i["text"] == "Josh Jacobs anytime TD")
    assert item["text"] == "Josh Jacobs anytime TD" and item["p_ours"] is None and abs(item["p_market"] - 120 / 220) < 1e-6 and item["price"] == -120
    assert "don't have a tested number" in item["lead"]


def test_ticket_with_an_anytime_td_never_claims_a_number_for_all_legs():
    st = _open()
    r = T.talk("Odunze 3+ catches, Jacobs anytime TD", st, _td_offers(), STORY, GAMES)
    st = r["state"]
    assert sum(1 for l in st["legs"] if l["kind"] == "td") == 1
    r = T.talk("I bet 20 at +300", st, _td_offers(), STORY, GAMES)
    t = text_of(r)
    assert "can't say whether that price clears it" in t and "We have" not in t and "The other leg: " in t
    summ = T.ticket_summary(st, _td_offers())
    assert summ["td_n"] == 1 and "The other leg" in T.together_text(summ, 2) and "can't give a number for all 2" in T.together_text(summ, 2)


def test_saved_anytime_td_quotes_become_candidate_rows_only_before_kickoff():
    from syndicate.features.scenario import saved_pulls as SP
    cands = [{"event_id": "E1", "matchup": "GB @ CHI", "commence_time": "2026-12-27T18:00:00Z"}]
    q = [{"captured_at": "2026-12-27T17:00:00+00:00", "event_id": "E1", "book": "draftkings", "player": "Josh Jacobs", "price": -120},
         {"captured_at": "2026-12-27T18:30:00+00:00", "event_id": "E1", "book": "fanatics", "player": "Josh Jacobs", "price": -125},
         {"captured_at": "2026-12-27T17:00:00+00:00", "event_id": "ZZ", "book": "fanatics", "player": "X Y", "price": 100}]
    rows = SP.anytime_rows(q, cands)
    assert len(rows) == 1 and rows[0]["market"] == "Anytime TD" and rows[0]["dk_fanatics"]["price"] == -120 and rows[0]["dk_fanatics"]["source"] == "saved pull"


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
