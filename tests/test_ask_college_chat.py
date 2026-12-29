"""College live totals as a conversation: typed state wins, saved bets add up, protection table, counted chances. Uses the shipped table files only."""
import json
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.scenario import ncaab_chat as CH
from syndicate.features.scenario import ncaab_talk as NC
from syndicate.features.scenario import ncaab_totals as NT

D = Path(NT.__file__).parent
MODEL = json.loads((D / "ncaab_totals_model_v1.json").read_text())
NOW = 1_800_000_000.0


def game(h=69, a=63, clock=388):
    return {"event_id": "1", "home": "Old Dominion", "away": "Charleston Southern", "home_pts": h, "away_pts": a, "period": 2, "clock_seconds": clock, "state": "in",
            "updated": datetime.fromtimestamp(NOW, timezone.utc).isoformat(), "home_fouls_half": 5, "away_fouls_half": 2, "bonus_teams": 0}


def lines(line, o, u):
    return {"g": {"line": line, "fresh": True, "age_s": 10, "book": "draftkings", "books": [{"book": "draftkings", "line": line, "over": o, "under": u, "age_s": 10}]}}


def text(r):
    return "\n".join(b.get("text", "") for b in r["blocks"] if b.get("type") == "text")


def test_typed_numbers_win_and_are_announced():
    t, rest = CH.parse_state("I bet $100 on over 160.5 at -125. 72-66, 5:23 left, total 162.5 -110/-120")
    assert t["score"] == (72, 66) and t["clock_s"] == 323 and t["total"] == 162.5 and (t["over"], t["under"]) == (-110, -120)
    assert "162.5" not in rest and "-125" in rest and "72-66" not in rest
    r = NC.reply("72-66, 5:23 left, total 162.5 -110/-120", None, game(), {}, MODEL, NOW)
    s = text(r)
    assert "Using your numbers: 72-66, 5:23 left, total 162.5" in s and "Charleston Southern 66, Old Dominion 72, 2nd half 5:23" in s


def test_bets_are_saved_and_added_up_with_a_protection_table():
    st = None
    st = NC.reply("I bet $100 on over 158.5 at -115", st, game(), lines(158.5, -115, -105), MODEL, NOW)["state"]
    r = NC.reply("I bet $100 on over 160.5 at -125. 72-66, 5:23 left, total 162.5 -110/-120", st, game(), {}, MODEL, NOW + 300)
    assert len(r["state"]["tbets"]) == 2 and "2 bets on this game" in text(r)
    s = text(NC.reply("where are we", r["state"], game(), {}, MODEL, NOW + 310))
    assert "needs 21 more points" in s and "needs 23 more points" in s and "Protection: the under 162.5 at -120" in s
    assert "+$100 under 162.5" in s and "Chance you end ahead" in s and "Not proven yet" in s and "All 2 bets together" in s


def test_an_under_that_is_dead_is_not_called_lost_by_a_sign_error():
    st = {"tbets": [{"kind": "g", "side": "under", "line": 170.5, "price": -135, "stake": 100}]}
    s = text(NC.reply("where are we", st, game(77, 77, 186), lines(170.5, -110, -110), MODEL, NOW))
    assert "can afford only 16 more points" in s and "has already lost" not in s


def test_a_trailing_period_after_the_price_still_reads_the_price():
    r = NC.reply("I bet $100 on over 160.5 at -125.", None, game(), lines(160.5, -110, -110), MODEL, NOW)
    assert r["state"]["tbets"][0]["price"] == -125


def test_assess_gives_the_line_what_it_needs_a_book_anchored_range_and_plain_points_ahead():
    s = text(NC.reply("what about this game", None, game(), lines(160.5, -110, -110), MODEL, NOW))
    assert "needs" in s and "Three minutes ahead" in s and "Book chance at 160.5: about" in s and "not a bet call" in s
    assert "Numbers to wait for" not in s and "worth a look" not in s and "Wait:" not in s


def test_the_chance_is_a_count_of_past_games_and_grows_as_the_line_drops():
    sp = NT.load_spots()
    a = NT.spots_chance_over(sp, 5.38, 6, 138, 34.6, 150.5)
    b = NT.spots_chance_over(sp, 5.38, 6, 138, 34.6, 170.5)
    assert a["p"] > b["p"] and a["n"] >= 30 and 0 <= b["p"] <= a["p"] <= 1
    assert NT.spots_chance_over(sp, 14.0, 6, 100, 26.0, 150.5) is None  # more than 10:00 left: not covered, the page falls back


def test_a_final_of_167_wins_both_overs_and_an_under_170_5():
    over158 = {"side": "over", "line": 158.5, "price": -115, "stake": 100}
    over160 = {"side": "over", "line": 160.5, "price": -125, "stake": 100}
    under170 = {"side": "under", "line": 170.5, "price": -135, "stake": 100}
    for b in (over158, over160, under170):
        assert CH.pnl(b, 167) > 0
    assert CH.pnl(under170, 171) == -100 and CH.pnl(over160, 160) == -100


def test_a_close_game_needs_two_more_points_of_edge_before_a_lean():
    c = CH.calc(game(70, 69, 300), MODEL)
    px = {"line": 150.5, "over": -110, "under": -110, "age_s": 5}
    c2 = dict(c, margin=1)
    c3 = dict(c, margin=12)
    # same table chance, same price: the close one leans only when its edge clears 8 points, the other when it clears 6
    p = CH.p_side(c2, "over", 150.5)
    call_close, _ = CH.call_for(c2, px, game())
    call_open, _ = CH.call_for(c3, px, game())
    be = 1 / 1.909
    edge_close = max(CH.p_side(c2, s, 150.5) for s in ("over", "under")) - be
    assert call_close in ("nocall", "pass") and (call_close == "nocall") == (edge_close >= 0.08)
    CH.LEANS_ENABLED = True
    try:
        call_close, _ = CH.call_for(c2, px, game())
        assert (call_close.startswith("lean")) == (edge_close >= 0.08)
    finally:
        CH.LEANS_ENABLED = False


def test_no_lean_is_ever_said_while_leans_are_switched_off():
    c = CH.calc(game(70, 69, 300), MODEL)
    px = {"line": 130.5, "over": -110, "under": -110, "age_s": 5}
    call, why = CH.call_for(c, px, game())
    assert call == "nocall" and "disagree" in why and "357 games" in why and "nudged by the table" in why
    assert "Lean" not in CH.say_call(call, why).split(":")[0]


def test_a_full_game_bet_in_the_first_half_counts_the_whole_game_clock():
    g = dict(game(26, 22, 388), period=1)
    st = {"tbets": [{"kind": "g", "side": "over", "line": 150.5, "price": -110, "stake": 50}]}
    s = text(NC.reply("where are we", st, g, lines(148.5, -110, -110), MODEL, NOW))
    assert "needs 103 more points in 26:28" in s and "in 6:28" not in s


def test_typed_bet_line_carries_to_next_question_with_its_age():
    import json
    from syndicate.features.scenario import ncaab_talk as NC
    M = json.load(open("syndicate/features/scenario/ncaab_totals_model_v1.json"))
    g = {"home": "Old Dominion", "away": "Charleston Southern", "period": 2, "clock_seconds": 388.0, "home_pts": 69, "away_pts": 63,
         "final": False, "state": "in", "updated": "2026-12-29T00:00:00+00:00"}
    r = NC.reply("over 158.5 -115 $100 at 69-63, 6:28", None, g, {}, M, 1000.0)
    r2 = NC.reply("what about this game", r["state"], g, {}, M, 1030.0)
    txt = " ".join(b.get("text", "") for b in r2["blocks"])
    assert "no live book line" not in txt and "158.5" in txt and "30 seconds old" in txt


def test_cash_out_is_the_same_number_in_both_answers():
    import json, re
    from syndicate.features.scenario import ncaab_talk as NC
    M = json.load(open("syndicate/features/scenario/ncaab_totals_model_v1.json"))
    g = {"home": "Old Dominion", "away": "Charleston Southern", "period": 2, "clock_seconds": 388.0, "home_pts": 69, "away_pts": 63,
         "final": False, "state": "in", "updated": "2026-12-29T00:00:00+00:00"}
    r = NC.reply("I bet $100 on over 158.5 at -115. 69-63, 6:28 left total 158.5 -110/-110", None, g, {}, M, 1000.0)
    t1 = " ".join(b.get("text", "") for b in r["blocks"])
    r2 = NC.reply("where are we", r["state"], g, {}, M, 1005.0)
    t2 = " ".join(b.get("text", "") for b in r2["blocks"])
    a = re.search(r"fair cash-out is about \$(\d+)", t1).group(1)
    b = re.search(r"fair cash-out about \$(\d+)", t2).group(1)
    assert a == b


def test_blowout_under_paragraph_is_held_back():
    import json
    from syndicate.features.scenario import ncaab_talk as NC
    M = json.load(open("syndicate/features/scenario/ncaab_totals_model_v1.json"))
    g = {"home": "A", "away": "B", "period": 2, "clock_seconds": 300.0, "home_pts": 80, "away_pts": 58,
         "final": False, "state": "in", "updated": "2026-12-29T00:00:00+00:00"}
    r = NC.reply("what about this game 80-58, 5:00 total 160.5 -110/-110", None, g, {}, M, 1000.0)
    t = " ".join(b.get("text", "") for b in r["blocks"])
    assert "Blowout under" not in t and "past games finished under" not in t  # held back until its test result is in
    r = NC.reply("what about this game 80-58, 5:00 total 150.5 -110/-110", None, g, {}, M, 1000.0)
    assert "Blowout under" not in " ".join(b.get("text", "") for b in r["blocks"])


def test_with_a_live_line_the_main_chance_is_the_book_nudged_by_the_table_and_both_are_shown():
    import json
    from syndicate.features.scenario import ncaab_talk as NC
    M = json.load(open("syndicate/features/scenario/ncaab_totals_model_v1.json"))
    g = {"home": "A", "away": "B", "period": 2, "clock_seconds": 388.0, "home_pts": 69, "away_pts": 63, "final": False, "state": "in", "updated": "2026-12-29T00:00:00+00:00"}
    r = NC.reply("I bet $100 on over 158.5 at -115. 69-63, 6:28 left total 150.5 -110/-110", None, g, {}, M, 1000.0)
    t = " ".join(b.get("text", "") for b in NC.reply("where are we", r["state"], g, {}, M, 1005.0)["blocks"])
    assert "nudged a little toward our past-game table" in t and "The table alone, for comparison" not in t and "table alone says" not in t
    r2 = NC.reply("I bet $100 on over 158.5 at -115. 69-63, 6:28 left", None, g, {}, M, 2000.0)
    t2 = " ".join(b.get("text", "") for b in NC.reply("where are we", r2["state"], g, {}, M, 2005.0)["blocks"])
    assert "No live line with both prices" in t2 and "Table chance" not in t2


def _two_books(fan_u=-110, dk_u=-105):
    rows = [{"book": "draftkings", "line": 150.5, "over": -115, "under": dk_u, "age_s": 8}, {"book": "fanatics", "line": 150.5, "over": -110, "under": fan_u, "age_s": 20}]
    return {"g": {"line": 150.5, "fresh": True, "age_s": 8, "book": "draftkings", "books": rows}}


def test_fanatics_leads_the_view_and_the_bet_price_and_better_elsewhere_is_only_a_comparison():
    s = text({"blocks": NC.view_blocks(game(), _two_books(), NOW)})
    assert s.index("fanatics 150.5") < s.index("draftkings 150.5")
    r = NC.reply("I bet $100 on under 150.5 at -110", None, game(), _two_books(), MODEL, NOW)
    t = text(r)
    assert "Fanatics under 150.5: -110 (20 s old). Better elsewhere: -105 at draftkings" in t


def test_no_fanatics_line_is_said_plainly_never_passed_off_as_fanatics():
    lt = lines(150.5, -115, -105)
    s = text({"blocks": NC.view_blocks(game(), lt, NOW)})
    assert "Fanatics has no live line in our quotes" in s
    t = text(NC.reply("I bet $100 on under 150.5 at -110", None, game(), lt, MODEL, NOW))
    assert "Fanatics has no live quote for the 150.5 line" in t and "(not Fanatics)" in t
    assert "not a Fanatics line" in t or "Fanatics has none fresh" in t


def test_when_fanatics_has_its_own_number_at_another_line_it_is_named():
    rows = [{"book": "draftkings", "line": 140.5, "over": -115, "under": -105, "age_s": 8}, {"book": "fanatics", "line": 141.5, "over": -110, "under": -110, "age_s": 20}]
    lt = {"g": {"line": 141.5, "fresh": True, "age_s": 8, "book": "fanatics", "books": rows}}
    t = text(NC.reply("I bet $100 on over 140.5 at -110", None, game(), lt, MODEL, NOW))
    assert "Fanatics' own total is 141.5 (o -110, u -110) (20 s old), not 140.5." in t and "(not Fanatics)" in t


def _line_book(fan=True, age=30):
    rows = [{"book": "fanatics", "line": 150.5, "over": -110, "under": -120, "age_s": age}] if fan else [{"book": "draftkings", "line": 150.5, "over": -110, "under": -120, "age_s": age}]
    return {"g": {"line": 150.5, "fresh": True, "age_s": age, "book": rows[0]["book"], "over": -110, "under": -120, "books": rows},
            "h1": {"line": 75.5, "fresh": True, "age_s": age, "book": "caesars", "over": -110, "under": -120, "books": [{"book": "caesars", "line": 75.5, "over": -110, "under": -120, "age_s": age}]}}


def _first_half_game(clock=697.0, h=18, a=19):
    g = game(h, a, clock)
    g["period"] = 1
    return g


def test_1H_and_first_half_and_half_answer_the_first_half_not_the_full_game():
    for q in ("what about this game 1H", "what about this game first half", "thoughts on the half", "what about this game 1st half"):
        s = text(NC.reply(q, None, _first_half_game(), _line_book(), MODEL, NOW))
        assert "first-half total" in s and "in the half" in s, q
        assert "Fanatics has no live first-half total in our quotes right now. caesars (not Fanatics) has 75.5" in s, q
        assert "150.5" not in s, q                                   # no full-game line in a first-half answer
    full = text(NC.reply("what about this game", None, _first_half_game(), _line_book(), MODEL, NOW))
    assert "Fanatics full-game total 150.5" in full and "first-half" not in full


def test_second_half_wording_is_not_taken_for_the_first_half():
    g = game()
    for q in ("what about this game 2nd half", "what about this game at halftime"):
        s = text(NC.reply(q, None, g, _line_book(), MODEL, NOW))
        assert "full-game total" in s, q


def test_1H_after_the_first_half_says_it_is_over():
    s = text(NC.reply("what about this game 1H", None, game(), _line_book(), MODEL, NOW))
    assert "The first half is over" in s


def test_no_view_shows_a_table_only_percentage_or_a_worth_a_look_threshold():
    import re
    for q in ("what about this game", "what about this game 1H", "Virginia Clemson I bet $100 on under 150.5 at -110", "I have $100 on over 150.5 at -110. where are we"):
        for lts in (_line_book(), {}):
            for gm in (game(), _first_half_game()):
                s = text(NC.reply(q.replace("Virginia Clemson ", ""), None, gm, lts, MODEL, NOW))
                assert "worth a look" not in s and "Numbers to wait for" not in s and "table alone" not in s and "Share of past games" not in s and "Wait:" not in s, (q, s[:300])
                assert not re.search(r"over at [\d.]+ then \d+%", s), (q, s[:300])


def test_an_old_line_says_it_may_have_moved_and_shows_its_age_and_nothing_more():
    s = text(NC.reply("what about this game", None, game(), _line_book(age=116), MODEL, NOW))
    assert "It is 1 min 56 s old and may have moved." in s or "116" in s or "1:56" in s or "old and may have moved" in s
    assert "Wait" not in s and "Type what your screen shows" not in s
