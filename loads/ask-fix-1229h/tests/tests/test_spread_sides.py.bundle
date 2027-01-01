"""A flipped spread side is the worst error Ask can make: it tells the person the wrong team is the favourite. Run against real candidate rows (the game-line spreads and
moneylines of today's nfl, next day's nfl and nba files, 2026-12-26) for every sport the candidates file covers."""
import json
import re
from pathlib import Path

import pytest

from syndicate.features.scenario import ticket_sources as S
from syndicate.features.scenario import ticket_talk as T

FIX = json.loads((Path(__file__).parent / "fixtures" / "most_likely_game_lines_2026-12-26.json").read_text())


def _games(rows):
    by = {}
    for r in rows:
        by.setdefault(r["matchup"], []).append(r)
    return by


def _favourite_by_h2h(rows):
    """The side the moneyline favours, by the books' own chance: the mean over the matchup's h2h rows of each side."""
    p = {"home": [], "away": []}
    for r in rows:
        if r["market"] == "h2h" and r.get("p") is not None:
            p[r["side"]].append(r["p"])
    h, a = (sum(p[k]) / len(p[k]) if p[k] else None for k in ("home", "away"))
    return None if h is None or a is None or abs(h - a) < 0.04 else ("home" if h > a else "away")


@pytest.mark.parametrize("name", sorted(FIX))
def test_the_pick_text_gives_each_sides_own_signed_line_and_the_pair_is_consistent(name):
    seen = 0
    for mu, rows in _games(FIX[name]).items():
        sp = [r for r in rows if r["market"] == "spreads"]
        for r in sp:
            line = S._own_spread_line(r)
            assert line is not None, r["pick"]
            assert str(abs(line)).rstrip("0").rstrip(".") in r["pick"] or f"{abs(line):g}" in r["pick"]
            seen += 1
        # a pair at one number: the two sides carry opposite signs
        for r in sp:
            mate = [m for m in sp if m["side"] != r["side"] and abs(abs(S._own_spread_line(m)) - abs(S._own_spread_line(r))) < 1e-9 and m["p"] is not None]
            for m in mate:
                assert S._own_spread_line(m) == -S._own_spread_line(r), (r["pick"], m["pick"])
    assert seen > 3


@pytest.mark.parametrize("name", sorted(FIX))
def test_the_main_line_favourite_agrees_with_the_moneyline_favourite_for_every_game(name):
    checked = 0
    for mu, rows in _games(FIX[name]).items():
        fav = _favourite_by_h2h(rows)
        sp = [r for r in rows if r["market"] == "spreads" and r.get("p") is not None]
        if not fav or not sp:
            continue
        main = min(sp, key=lambda r: abs(r["p"] - 0.5))
        ln = S._own_spread_line(main)
        if abs(ln) < 1.0:
            continue
        # a row's own signed line is negative for the favourite: the row whose line is negative is the favourite's row
        fav_side_of_line = main["side"] if ln < 0 else ("home" if main["side"] == "away" else "away")
        assert fav_side_of_line == fav, f"{mu}: spread says {main['pick']} but the moneyline favours the {fav}"
        checked += 1
    assert checked >= 2


def test_the_old_reading_of_the_line_field_was_flipped_on_this_data():
    """The row's `line` field carries the away team's line on both rows: reading the home row's `line` as the home line flips the favourite on every game."""
    flipped = 0
    for mu, rows in _games(FIX["nfl_2026-12-26"]).items():
        for r in rows:
            if r["market"] == "spreads" and r["side"] == "home" and S._own_spread_line(r) is not None and r["line"] is not None and r["line"] != S._own_spread_line(r):
                flipped += 1
    assert flipped >= 1


def test_the_story_names_the_right_favourite_home_and_away_favourite_and_underdog():
    games = S.merge_games(S.games_from_candidates([{**r, "matchup": r["matchup"]} for r in FIX["nfl_2026-12-26"] + FIX["nfl_2026-12-27"]]))
    cands = [dict(r, p_market=r["p"]) for r in FIX["nfl_2026-12-26"] + FIX["nfl_2026-12-27"]]
    home_fav = away_fav = 0
    for g in games:
        offers = S.offers_for(g, cands)
        story = S.story_for(g, offers)
        fav_h2h = _favourite_by_h2h([r for r in FIX["nfl_2026-12-26"] + FIX["nfl_2026-12-27"] if r["event_id"] == g["event_id"]])
        if story["spread"] is None or fav_h2h is None or abs(story["spread"]) < 1:
            continue
        fav = "home" if story["spread"] < 0 else "away"
        assert fav == fav_h2h, f"{g['away']} at {g['home']}: story spread {story['spread']:+g} but the moneyline favours the {fav_h2h}"
        line = " ".join(T.story_text(g, story)) or ""
        nick = (g["home"] if fav == "home" else g["away"]).split()[-1]
        assert not line or f"The market has the {nick} by" in line
        home_fav += fav == "home"
        away_fav += fav == "away"
    assert home_fav >= 1 and away_fav >= 1                                             # both a home favourite and an away favourite were covered


# ---- the answers built on those lines (Sunday bundle): a price no book carries, one-bet questions, the game from the players, total and hedge questions
def _priced(r):
    r = dict(r, p_market=r["p"])
    if r["market"] in ("h2h", "spreads", "totals"):
        pr = 1 / r["p"]
        r["dk_fanatics"] = {"book": "draftkings", "price": round(-100 * r["p"] / (1 - r["p"])) if r["p"] > 0.5 else round(100 * (1 - r["p"]) / r["p"])}
    return r


def _talk_world():
    rows = [_priced(r) for r in FIX["nfl_2026-12-26"]]
    for pl, stat, line, p in (("Joe Burrow", "player_pass_tds", 2.5, 0.53), ("Samaje Perine", "player_rush_attempts", 6.5, 0.53), ("Jack Endries", "player_receiving_yds", 9.5, 0.49)):
        for side, pp in (("over", p), ("under", 1 - p)):
            rows.append({"family": "prop", "market": stat, "dk_fanatics": {"book": "draftkings", "price": -125 if side == "over" else 100}, "player": pl, "side": side, "line": line, "p": pp, "p_market": pp, "matchup": "CIN @ IND", "event_id": rows[0]["event_id"], "sport": "nfl"})
    games = S.games_from_candidates(rows)
    g = next(x for x in games if x["home_abbr"] == "IND")
    offers = S.offers_for(g, rows)
    return games, g, offers, S.story_for(g, offers)


def _say(text, st, world):
    games, g, offers, story = world
    gg = (st or {}).get("game") or g
    res = T.talk(text, st, S.offers_for(gg, [dict(r, p_market=r["p"]) for r in FIX["nfl_2026-12-26"]] + _extra_props()), story, games)
    return res


def _extra_props():
    return [dict(r) for r in []]


def _txt(res):
    return " ".join(b.get("text", "") for b in res["blocks"] if b.get("type") in ("text", "verdict"))


def test_a_price_no_book_carries_is_not_a_yes():
    w = _talk_world()
    games, g, offers, story = w
    st = None
    res = T.talk("tell me about Bengals Colts", st, offers, story, games)
    st = res["state"]
    res = T.talk("is the Bengals ML a good bet at -150", st, offers, story, games)
    t = _txt(res)
    assert "Yes." not in t and "I can't back" in t and "check the line and the side" in t
    assert any(b["type"] == "verdict" and b["yes"] is False for b in res["blocks"])


def test_a_question_about_one_bet_does_not_change_the_ticket():
    games, g, offers, story = _talk_world()
    res = T.talk("tell me about Bengals Colts", None, offers, story, games)
    st = res["state"]
    before = [l["id"] for l in st["legs"]]
    res = T.talk("Colts +9.5 at -110 good?", st, offers, story, games)
    assert [l["id"] for l in res["state"]["legs"]] == before and "your ticket is unchanged" in _txt(res)
    assert not re.search(r"for all [2-9]", _txt(res))


def test_a_pasted_ticket_finds_its_game_from_the_players_and_reads_the_price():
    games, g, offers, story = _talk_world()
    res = T.talk("I have Burrow over 2.5 passing TDs, Perine 7+ rushing attempts, Endries 10+ receiving yards at +450", None, offers, story, games)
    assert res["state"]["game"]["home_abbr"] == "IND" and len(res["state"]["legs"]) == 3 and res["state"]["price_seen"] == 450
    assert "Tell me the price you see" not in _txt(res)


def test_total_and_hedge_questions_are_answered_not_dropped():
    games, g, offers, story = _talk_world()
    res = T.talk("what is the total", T.talk("tell me about Bengals Colts", None, offers, story, games)["state"], offers, story, games)
    assert res["blocks"][0].get("type") == "text" and "total" in _txt(res).lower()
    res = T.talk("should I hedge", None, offers, story, games)
    assert "Tell me the bet, its price and your stake" in _txt(res)


def test_weather_never_prints_nan():
    games, g, offers, story = _talk_world()
    res = T.talk("tell me about Bengals Colts", None, offers, story, games)
    assert "nan" not in _txt(res).lower().split() and "Weather: nan" not in _txt(res) and "nan mph" not in _txt(res)


def test_syndicate_page_is_the_ask_page_when_the_chat_is_on(tmp_path, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    (tmp_path / "scenario").mkdir()
    c = app.test_client()
    (tmp_path / "scenario" / "ask_talk.json").write_text('{"on": true}')
    r = c.get("/syndicate?sport=nba&q=x")
    assert r.status_code == 302 and r.headers["Location"] == "/ask?sport=nba&q=x"
    assert 'href="/ask"' in c.get("/ask").get_data(as_text=True)
    assert c.get("/syndicate?view=classic").status_code == 200        # the old page stays reachable for its charts and edge list
    assert "Charts and full edge list" in (Path(__file__).parent.parent / "syndicate/static/scenario/ask.js").read_text()
    (tmp_path / "scenario" / "ask_talk.json").write_text('{"on": false}')
    assert c.get("/syndicate").status_code == 200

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
