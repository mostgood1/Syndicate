"""Ask prices a ticket at Fanatics (2026-12-30): the candidate file carries BOTH books' own price at the pick's line; a leg the asked book does not offer says so
and shows the other book for comparison; "over 32.5 pass attempts" is one player leg (no stray total); "what are the odds" answers. Display and Ask only."""
from syndicate.features.scenario import ticket_sources as S
from syndicate.features.scenario import ticket_talk as T
from syndicate.features.shared import most_likely as ML

GAME = {"event_id": "E1", "home": "Chicago Bears", "away": "Green Bay Packers", "home_abbr": "CHI", "away_abbr": "GB"}


def cell(price, line=None, seen=20.0):
    return {"price": price, "line": line, "seen_age_seconds": seen, "stale": False}


def test_book_quotes_carry_both_books_and_other_fanatics_line():
    row = {"cells": {"draftkings": {"over": cell(-104, 51.5), "under": cell(-110, 51.5)}, "fanatics": {"over": cell(-115, 52.0), "under": cell(-105, 52.0)}}, "line": 51.5}
    best, quotes = ML.best_book(row, "over", line=51.5, max_seen_age=300)
    out = ML._book_quotes(row, "over", quotes)
    assert out["draftkings"]["price"] == -104 and "fanatics" not in out           # Fanatics quotes 52.0, not this line
    assert out["fanatics_other_line"]["line"] == 52.0 and out["fanatics_other_line"]["price"] == -115
    row2 = {"cells": {"draftkings": {"under": cell(-104, 51.5)}, "fanatics": {"under": cell(-105, 51.5)}}, "line": 51.5}
    best, quotes = ML.best_book(row2, "under", line=51.5, max_seen_age=300)
    assert best["book"] == "draftkings"                                           # `dk_fanatics` still keeps the better price: unchanged
    out = ML._book_quotes(row2, "under", quotes)
    assert out["draftkings"]["price"] == -104 and out["fanatics"]["price"] == -105 and "fanatics_other_line" not in out


def test_offers_for_reads_both_books_and_old_files_still_work(monkeypatch):
    monkeypatch.setattr(T, "form", lambda: {"players": {}})
    cand = {"matchup": "GB @ CHI", "event_id": "E1", "market": "Totals", "side": "under", "line": 51.5, "p_market": 0.5, "books": 11, "player": None,
            "dk_fanatics": {"book": "draftkings", "price": -104}, "book_quotes": {"draftkings": {"price": -104}, "fanatics": {"price": -105, "age_seconds": 12}}}
    old = dict(cand, line=52.5); old.pop("book_quotes")
    offers = S.offers_for(GAME, [cand, old])
    by = {o["line"]: o for o in offers}
    assert by[51.5]["prices"] == {"draftkings": -104, "fanatics": -105} and by[51.5]["age"]["fanatics"] == 12
    assert by[52.5]["prices"] == {"draftkings": -104}                               # a candidate file from before this change: one book, as before


def test_ticket_leads_with_fanatics_and_names_a_leg_it_does_not_offer():
    both = {"kind": "total", "side": "under", "line": 57.0, "p_market": 0.73, "prices": {"draftkings": -250, "fanatics": -270}}
    dk_only = {"kind": "total", "side": "over", "line": 57.0, "p_market": 0.27, "prices": {"draftkings": 210}, "fanatics_other_line": {"line": 57.5, "price": 205}}
    leg = T.with_offer({"kind": "total", "player": None, "team": None, "stat": "total", "side": "under", "line": 57.0, "price": None, "book": None}, [both, dk_only], "fanatics")
    assert leg["book"] == "fanatics" and leg["price"] == -270 and "not_at" not in leg
    leg2 = T.with_offer({"kind": "total", "player": None, "team": None, "stat": "total", "side": "over", "line": 57.0, "price": None, "book": None}, [both, dk_only], "fanatics")
    assert leg2["book"] == "draftkings" and leg2["price"] == 210 and leg2["not_at"] == "fanatics"
    note = T.not_at_note(leg2)
    assert "Fanatics does not offer this at this line" in note and "DraftKings +210" in note and "57.5" in note and "different bet" in note
    assert T.not_at_note(leg) == ""
    none = T.with_offer({"kind": "total", "player": None, "team": None, "stat": "total", "side": "over", "line": 60.0, "price": None, "book": None}, [dict(dk_only, line=60.0, prices={})], "fanatics")
    assert "no other book price is saved" in T.not_at_note(none)


OFFERS = [
    {"kind": "player", "player": "Jordan Love", "team": "GB", "pos": "QB", "stat": "att", "line": 32.5, "side": "over", "p_market": 0.5, "prices": {"draftkings": -120, "fanatics": -120}},
    {"kind": "total", "side": "under", "line": 51.5, "p_market": 0.49, "prices": {"draftkings": -104, "fanatics": -105}},
]
STORY = {"spread": -3.2, "total": 51.5, "game_total": 51.5, "notes": []}


def test_pass_attempts_is_one_player_leg_not_also_a_total():
    legs = T.parse_legs("add Jordan Love over 32.5 pass attempts", {"GB", "CHI"}, GAME)
    assert [l["kind"] for l in legs] == ["player"] and legs[0]["line"] == 32.5
    legs = T.parse_legs("Jordan Love over 32.5 attempts and under 51.5", {"GB", "CHI"}, GAME)
    assert sorted(l["kind"] for l in legs) == ["player", "total"]                  # a real total still parses
    legs = T.parse_legs("under 51.5", {"GB", "CHI"}, GAME)
    assert [l["kind"] for l in legs] == ["total"]


def test_what_are_the_odds_answers_with_the_priced_ticket():
    st = T.talk("open packers bears", None, OFFERS, STORY, [GAME])["state"]
    st = T.talk("Jordan Love over 32.5 attempts, under 51.5", st, OFFERS, STORY, [GAME])["state"]
    r = T.talk("what are the odds", st, OFFERS, STORY, [GAME])
    assert not all(b.get("type") == "fallthrough" for b in r["blocks"])
    assert any(b.get("type") == "legs" for b in r["blocks"])
    items = [i for b in r["blocks"] if b.get("type") == "legs" for i in b["items"]]
    assert {i["book"] for i in items} == {"fanatics"}                              # the ticket is priced at Fanatics where Fanatics offers the leg
    empty = T.talk("what are the odds", T.new_state(GAME), OFFERS, STORY, [GAME])
    assert empty["blocks"][0]["type"] == "text" and "no ticket yet" in empty["blocks"][0]["text"]


def test_fanatics_current_line_comes_from_the_sibling_that_has_a_fresh_price():
    def c(line, bq):
        return {"event_id": "E1", "market": "Totals", "player": None, "side": "under", "line": line, "book_quotes": bq}
    stale = c(51.5, {"draftkings": {"price": -104, "line": 51.5}})
    fresh = c(52.0, {"fanatics": {"price": -110, "line": 52.0}})
    far = c(57.0, {"draftkings": {"price": -250, "line": 57.0}})
    ML._attach_fanatics_current_line([stale, fresh, far])
    assert stale["book_quotes"]["fanatics_other_line"]["line"] == 52.0 and stale["book_quotes"]["fanatics_other_line"]["price"] == -110
    assert far["book_quotes"]["fanatics_other_line"]["line"] == 52.0               # the nearest line Fanatics does quote
    assert "fanatics_other_line" not in fresh["book_quotes"]
