"""College basketball totals: the table lookup, the conversation, the live-state writer. Built on the real v1 table (tests/fixtures/ncaab_totals_model_v1.json) and a stored ESPN summary."""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from syndicate.features.scenario import ncaab_talk as T
from syndicate.features.scenario import ncaab_totals as N

FIX = Path(__file__).parent / "fixtures"
MODEL = json.loads((FIX / "ncaab_totals_model_v1.json").read_text())
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def iso(secs_ago=5):
    return (datetime.now(timezone.utc) - timedelta(seconds=secs_ago)).isoformat(timespec="seconds")


def game(**kw):
    g = {"event_id": "401", "home": "Duke Blue Devils", "away": "North Carolina Tar Heels", "period": 2, "clock_seconds": 300, "home_pts": 68, "away_pts": 64,
         "bonus_teams": 0, "conference": True, "state": "in", "final": False, "updated": iso(5), "last_play_at": iso(20)}
    g.update(kw)
    return g


LTS = {"g": {"line": 150.5, "over": -110, "under": -110, "book": "draftkings", "age_s": 12, "books": [
    {"book": "draftkings", "line": 150.5, "over": -110, "under": -110, "age_s": 12}, {"book": "fanatics", "line": 150.5, "over": -115, "under": -105, "age_s": 20}]},
       "h1": {"line": 66.5, "over": -110, "under": -110, "book": "draftkings", "age_s": 40, "books": [{"book": "draftkings", "line": 66.5, "over": -110, "under": -110, "age_s": 40}]}}


def say(text, st=None, g=None, lts=LTS, model=MODEL):
    r = T.reply(text, st, g or game(), lts, model)
    return r, " ".join(b["text"] for b in r["blocks"] if b["type"] == "text")


def test_table_lookup_interpolates_and_withholds():
    c = N.lookup(MODEL, "game_total_from_h2", 5.0, 8, 0, "CONF")
    assert c and c["n"] >= 30 and 15 < c["mean"] < 35 and c["sd"] > 3
    mid = N.lookup(MODEL, "game_total_from_h2", 5.5, 3, 2, "NONCONF")
    assert mid["interpolated"] and mid["rows"] == [5.0, 6.0]
    assert N.lookup(MODEL, "game_total_from_h2", 0.5, 3, 0, "CONF") is None          # inside the last minute
    assert N.lookup(MODEL, "h1_total", 19.9, 3, 0, "CONF") is None or abs(19.9 - 18) <= 3
    assert N.context_for("h1", 2) is None and N.context_for("g", 1) == "game_total_from_h1" and N.context_for("g", 3) is None
    assert [N.margin_band(m) for m in (0, 2, 3, 9, 10, 14, 15, 19, 20, 31)] == ["0-2", "0-2", "3-5", "6-9", "10-14", "10-14", "15-19", "15-19", "20+", "20+"]


def test_a_big_lead_scores_fewer_points_than_a_medium_one():
    small = N.lookup(MODEL, "game_total_from_h2", 5.0, 8, None, "NONCONF")["mean"]
    big = N.lookup(MODEL, "game_total_from_h2", 5.0, 24, None, "NONCONF")["mean"]
    assert big < small - 2


def test_a_total_bet_starts_from_the_books_line_then_the_basketball_and_never_says_bet_this():
    r, t = say("under 150.5 at -110, $100")
    assert "Best price for the under 150.5" in t and "Live line 150.5" in t
    assert "past games here finished about" in t and "Past games in this spot scored" in t
    assert t.index("Best price") < t.index("past games here finished") < t.index("Share of past games like this")
    assert "Not proven yet." in t and "bet this" not in t.lower() and "you should bet" not in t.lower()
    assert "Margin 4" in t and "Rough guide for the next minutes" in t and "break-even cash-out is about" in t and "Full hedge now" in t
    assert r["state"]["tbet"]["line"] == 150.5 and r["state"]["tbet"]["stake"] == 100


def test_the_bonus_and_a_blowout_show_up_as_reasons():
    r, t = say("under 150.5", g=game(bonus_teams=2, home_pts=70, away_pts=62))
    assert "2 teams are in the bonus" in t
    r, t = say("under 150.5", g=game(home_pts=95, away_pts=65))
    assert "Blowouts score about 4 fewer" in t


def test_old_score_or_old_line_means_no_price_advice():
    r, t = say("under 150.5 at -110", g=game(updated=iso(95)))
    assert "won't give a price opinion" in t and "Share of past games" not in t
    stale = {"g": dict(LTS["g"], age_s=130, books=[dict(LTS["g"]["books"][0], age_s=130)])}
    r, t = say("under 150.5 at -110", lts=stale)
    assert "seconds old: treat this as a rough read" in t
    r, t = say("under 150.5", g=game(last_play_at=iso(400)))
    assert "No new play for" in t


def test_first_half_total_and_what_is_the_total():
    g = game(period=1, clock_seconds=600, home_pts=30, away_pts=28)
    r, t = say("1H under 66.5 at -110", g=g)
    assert "First-half under 66.5" in t and "Share of past games like this that finished under 66.5" in t
    r, t = say("what is the total", g=g)
    assert r["blocks"][0]["type"] == "text" and "Full game: draftkings 150.5" in t and "First half: draftkings 66.5" in t and "40 s old" in t


def test_spans_that_are_over_are_said_and_overtime_is_not_priced():
    r, t = say("1H under 66.5", g=game(period=2))
    assert "The first half is over" in t
    r, t = say("game under 150.5", g=game(period=3, clock_seconds=200))
    assert "overtime" in t.lower() and "Share of past games" not in t


def test_hedge_without_a_bet_says_what_to_tell_it():
    r, t = say("should I hedge")
    assert "Tell me the bet, its price and your stake" in t


def test_a_missing_model_says_so():
    r, t = say("under 150.5 at -110", model=None)
    assert "table is not loaded" in t


def test_finding_the_game_from_the_text():
    gs = [game(), game(event_id="402", home="Kansas Jayhawks", away="Baylor Bears")]
    assert [g["event_id"] for g in T.find_games("duke total", gs)] == ["401"]
    assert [g["event_id"] for g in T.find_games("tar heels under", gs)] == ["401"]
    assert [g["event_id"] for g in T.find_games("kansas baylor game total", gs)] == ["402"]
    assert T.find_games("cowboys total", gs) == []


def test_the_live_writer_counts_team_fouls_in_the_half_from_the_plays():
    import write_live_box_ncaab as W
    d = json.loads((FIX / "espn_ncaab_summary_live_sample.json").read_text())
    g = W.game_from_summary(d)
    assert g["period"] == 2 and g["clock_seconds"] == 461 and (g["home_pts"], g["away_pts"]) == (83, 66)
    assert (g["home_fouls_half"], g["away_fouls_half"]) == (7, 8) and g["bonus_teams"] == 2 and g["double_bonus_teams"] == 0
    assert g["possessions"] and 50 < g["possessions"] < 80
    assert W.team_fouls_by_period(d["plays"])[1] == {"309": 14, "99": 8}


def _root(tmp_path, on=True):
    sc = tmp_path / "scenario"
    sc.mkdir()
    (sc / "ncaab_totals_model.json").write_text(json.dumps(MODEL))
    g = game()
    g.pop("event_id")
    (sc / "live_box_ncaab.json").write_text(json.dumps({"updated": iso(), "games": {"401": g}}))
    at = iso(10)
    (sc / "live_total_lines_ncaab.json").write_text(json.dumps({"updated": iso(), "games": {"401": {"g": {"line": 150.5, "fresh": True, "at": at, "book": "draftkings", "over": -110, "under": -110,
                                                                                                    "books": [{"book": "draftkings", "line": 150.5, "over": -110, "under": -110, "at": at}]}}}}))
    if on:
        (sc / "ask_ncaab.json").write_text('{"on": true}')
        (sc / "ask_talk.json").write_text('{"on": true}')


def test_the_served_route_answers_a_college_total_only_when_the_switch_is_on(tmp_path, monkeypatch):
    from syndicate.app import app
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    _root(tmp_path)
    c = app.test_client()
    r = c.post("/api/ask/talk", json={"text": "duke under 150.5 at -110, $100"}).get_json()
    t = " ".join(b.get("text", "") for b in r["blocks"])
    assert r["state"]["sport"] == "ncaab_live" and "Share of past games like this that finished under 150.5" in t and "Not proven yet." in t
    r2 = c.post("/api/ask/talk", json={"text": "what is the total", "state": r["state"]}).get_json()
    assert "Full game: draftkings 150.5" in " ".join(b.get("text", "") for b in r2["blocks"])
    (tmp_path / "scenario" / "ask_ncaab.json").write_text('{"on": false}')
    r3 = c.post("/api/ask/talk", json={"text": "duke under 150.5 at -110"}).get_json()
    assert (r3.get("state") or {}).get("sport") != "ncaab_live"


def test_the_pace_span_matches_the_table_for_a_full_game_question_asked_in_the_first_half(monkeypatch):
    seen = {}
    real = N.pace_shift
    monkeypatch.setattr(N, "pace_shift", lambda cell, pts, elapsed, left: seen.update(pts=pts, elapsed=elapsed, left=left) or real(cell, pts, elapsed, left))
    say("game under 150.5", g=game(period=1, clock_seconds=600, home_pts=30, away_pts=28))
    assert seen == {"pts": 58.0, "elapsed": 10.0, "left": 30.0}          # half so far over the half's minutes; 10 left in the half plus the 20 of the second
    seen.clear()
    say("game under 150.5", g=game(period=2, clock_seconds=300, home_pts=68, away_pts=64))
    assert seen == {"pts": 132.0, "elapsed": 35.0, "left": 5.0}           # whole game so far
    seen.clear()
    say("1H under 66.5", g=game(period=1, clock_seconds=600, home_pts=30, away_pts=28))
    assert seen["left"] == 10.0


def test_a_normal_pace_game_is_not_pushed_to_the_floor_in_a_first_half_game_question():
    r, t = say("game under 150.5", g=game(period=1, clock_seconds=600, home_pts=30, away_pts=28))
    assert "running slower than usual" not in t


def test_first_half_totals_are_not_priced_inside_two_minutes():
    r, t = say("1H under 66.5", g=game(period=1, clock_seconds=110, home_pts=30, away_pts=28))
    assert "don't price a first-half total now" in t and "Share of past games" not in t
    r, t = say("game under 150.5", g=game(period=1, clock_seconds=110, home_pts=30, away_pts=28))
    assert "Share of past games like this that finished under 150.5" in t


def test_with_no_live_quote_the_page_uses_the_typed_line_and_says_so():
    r, t = say("under 150.5 at -110", lts={})
    assert "no live book quote for this game, so I'm using the line you typed (150.5)" in t


def test_the_wording_is_evidence_not_an_edge():
    r, t = say("under 140.5 at -110, $100")
    for bad in ("a lean", "bad price", "Lowest price worth taking", "edge", "fair total is", "bet this"):
        assert bad not in t, bad
    assert "the price needs 52%" in t and "Rough guide for the next minutes" in t and "Not proven yet." in t


def test_a_typed_over_says_points_needed_pace_and_team_fouls():
    from syndicate.features.scenario import ncaab_talk as NC
    g = {"home": "Old Dominion", "away": "Charleston Southern", "home_fouls_half": 8, "away_fouls_half": 5}
    t = NC.need_line(g, "over", 160.5, 141.0, 5.13, 34.87, 2, 1)
    assert "needs 20 more points" in t and "3.9 a minute against 4.0 a minute so far" in t
    assert "Old Dominion 8" in t and "one team is in the bonus" in t
    u = NC.need_line(g, "under", 160.5, 141.0, 5.13, 34.87, 2, 0)
    assert "afford only 19 more points" in u and "neither team is in the bonus" in u


def test_a_team_name_and_the_word_total_shows_the_lines():
    from syndicate.features.scenario import ncaab_talk as NC
    assert NC.understand("Old Dominion total", None, None)["intent"] == "view"
    assert NC.understand("Old Dominion over 160.5 at -125, $100", None, None)["intent"] != "view"
