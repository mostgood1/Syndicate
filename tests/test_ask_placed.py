"""'I placed a bet': any sport, any game state, a typed sentence or fields, backdated, duplicates asked about, listed under the saved bets."""
import json
from datetime import datetime, timezone

from syndicate.features.scenario import college_bets as CB
from syndicate.features.scenario import placed as PL


def _root(tmp_path):
    sc = tmp_path / "scenario"; sc.mkdir()
    (sc / "ask_log_bets.json").write_text('{"on": true}')
    box = lambda away, home, st="post": {"away": away, "home": home, "final": st == "post", "state": st}
    (sc / "live_box_wncaab.json").write_text(json.dumps({"games": {
        "401918044": box("Louisville Cardinals", "Boston College Eagles"), "401930001": box("Virginia Tech Hokies", "Pittsburgh Panthers"), "401930002": box("Kentucky Wildcats", "Florida Gators")}}))
    (sc / "live_box_ncaab.json").write_text(json.dumps({"games": {"401927001": box("Southern Miss Golden Eagles", "Georgia State Panthers"), "401940001": box("Virginia Tech Hokies", "Pittsburgh Panthers", "in")}}))
    (sc / "slate_board_nba.json").write_text(json.dumps({"games": [{"id": "401910300", "start": "2027-01-01T01:00Z", "state": "pre", "away": "Denver Nuggets", "home": "Minnesota Timberwolves"}]}))
    return tmp_path


def test_the_sentence_is_understood():
    p = PL.parse_sentence("I placed under 146.5 at -110 for $250 on Fanatics, Louisville Boston College")
    assert (p["side"], p["line"], p["price"], p["stake"], p["book"]) == ("under", 146.5, -110, 250.0, "Fanatics") and p["team_words"] == ["louisville", "boston", "college"]
    q = PL.parse_sentence("took Virginia Tech Pitt women u158.5 +120 boosted $250 DraftKings")
    assert (q["side"], q["line"], q["price"], q["stake"], q["book"], q["boosted"], q["women"]) == ("under", 158.5, 120, 250.0, "DraftKings", True, True)
    assert PL.parse_sentence("I bet the first half under 70.5 -110 $50")["seg"] == "h1" and PL.parse_sentence("Lakers spread -4 -110 $50").get("unsupported")


def test_amyns_four_bets_save_with_backdating_and_list_under_my_bets(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    now = datetime(2026, 12, 31, 21, 0, tzinfo=timezone.utc).timestamp()
    cases = [("I placed under 146.5 at -110 for $250 on Fanatics, Louisville Boston College", "11:39 AM", "Louisville Cardinals"),
             ("under 141.5 -135 $250 Fanatics Southern Miss Georgia State", "1:05 PM", "Southern Miss"),
             ("I placed Virginia Tech Pitt women under 158.5 at +120 boosted $250 DraftKings", None, "Virginia Tech Hokies @ Pittsburgh"),
             ("Kentucky Florida women u128.5 -130 $250 DraftKings", None, "Kentucky Wildcats @ Florida")]
    for text, when, expect in cases:
        r = PL.place(root, {"text": text, "placed_at": when}, ledger_path=led, now=now)
        assert r["saved"] and expect in r["selection"], r
    rows = CB.listing(root, ledger_path=led, now=now)
    assert len(rows) == 4 and all(r["game_date"] == "2026-12-31" for r in rows)
    boosted = [r for r in rows if r["boosted"]]
    assert len(boosted) == 1 and boosted[0]["odds"] == 120 and boosted[0]["book_name"] == "DraftKings"
    lou = next(r for r in rows if "Louisville" in r["selection"])
    assert lou["saved_at"].startswith("2026-12-31T17:39") and lou["backdated"] is True          # 11:39 AM Central = 17:39Z


def test_two_games_with_the_same_teams_ask_which_and_the_same_bet_twice_asks(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    r = PL.place(root, {"text": "under 158.5 +120 $250 DraftKings Virginia Tech Pitt"}, ledger_path=led)
    assert not r["saved"] and r["ask"] == "which_game" and {c["league"] for c in r["choices"]} == {"ncaab", "wncaab"}
    pick = next(c for c in r["choices"] if c["league"] == "wncaab")
    ok = PL.place(root, {"text": "under 158.5 +120 $250 DraftKings", "league": pick["league"], "game_id": pick["game_id"]}, ledger_path=led)
    assert ok["saved"]
    again = PL.place(root, {"text": "under 158.5 +120 $250 DraftKings", "league": pick["league"], "game_id": pick["game_id"]}, ledger_path=led)
    assert not again["saved"] and again["ask"] == "duplicate"
    assert PL.place(root, {"text": "under 158.5 +120 $250 DraftKings", "league": pick["league"], "game_id": pick["game_id"], "confirm_duplicate": True}, ledger_path=led)["saved"]
    assert len(CB.listing(root, ledger_path=led)) == 2


def test_other_sports_save_not_started_games_and_say_not_graded(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    r = PL.place(root, {"text": "over 231.5 -110 $50 FanDuel Denver Minnesota"}, ledger_path=led, now=datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc).timestamp())
    assert r["saved"] and r["league"] == "nba" and "not graded yet" in r["grading"]
    row = CB.listing(root, ledger_path=led, now=datetime(2026, 12, 31, 20, 0, tzinfo=timezone.utc).timestamp())[0]
    assert row["sport"] == "nba" and row["result"] == "open" and row["game_date"] == "2026-12-31"        # tip 7 PM Central on 12-31


def test_bad_input_gets_a_plain_reason_and_the_switch_is_respected(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    assert "I still need" in PL.place(root, {"text": "under 146.5 Louisville Boston College"}, ledger_path=led)["why"]
    assert "could not find" in PL.place(root, {"text": "under 146.5 -110 $50 Nowhere Atlantis"}, ledger_path=led)["why"]
    (root / "scenario" / "ask_log_bets.json").write_text('{"on": false}')
    assert PL.place(root, {"text": "under 146.5 -110 $50 Louisville Boston College"}, ledger_path=led)["why"] == "saving bets is off"


def test_a_spread_or_parlay_is_saved_as_written_and_the_person_marks_the_result(tmp_path):
    root = _root(tmp_path); led = tmp_path / "ledger.json"
    now = datetime(2026, 12, 29, 3, 0, tzinfo=timezone.utc).timestamp()
    r = PL.place(root, {"text": "I took Minnesota -8.5 spread at -110 $100 on Fanatics", "placed_at": "2026-12-28 7:10 PM"}, ledger_path=led, now=now)
    assert r["saved"] and r["selection"].startswith("I took Minnesota -8.5 spread") and r["grading"] == "not graded: mark it won or lost yourself"
    p = PL.place(root, {"text": "Lawrence prop parlay +450 $50 DraftKings", "kind": "other"}, ledger_path=led, now=now)
    assert p["saved"]
    w = PL.place(root, {"text": "I bet Minnesota -8.5 at -110 for $100 on Fanatics"}, ledger_path=led, now=now)         # no spread word and no over/under: still saved as written
    assert w["saved"] and w["price"] == -110 and w["stake"] == 100.0 and w["book"] == "Fanatics"
    assert PL.place(root, {"text": "Minnesota spread -8.5 $100"}, ledger_path=led, now=now)["why"].startswith("I still need: price")
    assert PL.place(root, {"text": "I took Minnesota -8.5 spread at -110 $100 on Fanatics", "placed_at": "2026-12-28 7:10 PM"}, ledger_path=led, now=now)["ask"] == "duplicate"
    rows = CB.listing(root, ledger_path=led, now=now)
    assert {x["result"] for x in rows} <= {"open", "not graded yet"} and all(x["manual"] for x in rows) and len(rows) == 3
    assert PL.set_result(root, r["id"], "won")["saved"] and PL.set_result(root, p["id"], "void")["saved"]
    rows = {x["id"]: x for x in CB.listing(root, ledger_path=led, now=now)}
    assert rows[r["id"]]["result"] == "won" and rows[r["id"]]["profit"] == 90.91 and rows[p["id"]]["result"] == "void" and rows[p["id"]]["profit"] == 0.0
    assert PL.set_result(root, r["id"], "open")["saved"] and {x["id"]: x for x in CB.listing(root, ledger_path=led, now=now)}[r["id"]]["result"] == "open"
    assert not PL.set_result(root, r["id"], "maybe")["saved"] and not PL.set_result(root, "x", "won")["saved"]
