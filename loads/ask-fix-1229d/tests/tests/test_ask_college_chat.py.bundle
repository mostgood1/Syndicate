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


def test_assess_gives_a_call_the_chance_the_break_even_and_a_stretch():
    s = text(NC.reply("what about this game", None, game(), lines(160.5, -110, -110), MODEL, NOW))
    assert s.count("Not proven yet") >= 1 and "needs" in s and "Three minutes ahead" in s and "Numbers to wait for" in s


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


def test_blowout_under_is_mentioned_only_in_its_spot():
    import json
    from syndicate.features.scenario import ncaab_talk as NC
    M = json.load(open("syndicate/features/scenario/ncaab_totals_model_v1.json"))
    g = {"home": "A", "away": "B", "period": 2, "clock_seconds": 300.0, "home_pts": 80, "away_pts": 58,
         "final": False, "state": "in", "updated": "2026-12-29T00:00:00+00:00"}
    r = NC.reply("what about this game 80-58, 5:00 total 160.5 -110/-110", None, g, {}, M, 1000.0)
    t = " ".join(b.get("text", "") for b in r["blocks"])
    assert "Blowout under" in t and "Not confirmed yet" in t
    r = NC.reply("what about this game 80-58, 5:00 total 150.5 -110/-110", None, g, {}, M, 1000.0)
    assert "Blowout under" not in " ".join(b.get("text", "") for b in r["blocks"])


def test_with_a_live_line_the_main_chance_is_the_book_nudged_by_the_table_and_both_are_shown():
    import json
    from syndicate.features.scenario import ncaab_talk as NC
    M = json.load(open("syndicate/features/scenario/ncaab_totals_model_v1.json"))
    g = {"home": "A", "away": "B", "period": 2, "clock_seconds": 388.0, "home_pts": 69, "away_pts": 63, "final": False, "state": "in", "updated": "2026-12-29T00:00:00+00:00"}
    r = NC.reply("I bet $100 on over 158.5 at -115. 69-63, 6:28 left total 150.5 -110/-110", None, g, {}, M, 1000.0)
    t = " ".join(b.get("text", "") for b in NC.reply("where are we", r["state"], g, {}, M, 1005.0)["blocks"])
    assert "nudged by the table" in t and "table alone" in t and "The table alone, for comparison" in t
    r2 = NC.reply("I bet $100 on over 158.5 at -115. 69-63, 6:28 left", None, g, {}, M, 2000.0)
    t2 = " ".join(b.get("text", "") for b in NC.reply("where are we", r2["state"], g, {}, M, 2005.0)["blocks"])
    assert "no live line with prices" in t2 or "nudged" not in t2.split("Protection")[0]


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
