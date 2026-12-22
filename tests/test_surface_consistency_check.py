"""Tests for scripts/surface_consistency_check.py (lane surface-consistency-oversight, todo #861).

Each check is tested on a fixture that must PASS and one that must FAIL, so a check
that can only ever say OK (or only OVER) is caught here rather than on the fleet.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("surface_consistency_check", ROOT / "scripts" / "surface_consistency_check.py")
scc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scc)


def _l2_row(**kw):
    row = {
        "event_id": "e1",
        "market": "player_points",
        "player_name": "A Player",
        "side": "over",
        "line": 20.5,
        "segment": "full",
        "ev_pct": 4.0,
        "suggested": True,
        "is_live": False,
        "model_probability_cal": 0.5,
        "quote": {"fair_probability": 0.5, "bookmaker": "betmgm", "price": 110},
        "projection": {"p_model_raw": 0.6},
    }
    row.update(kw)
    return row


def _cheat_row(**kw):
    row = {
        "event_id": "e1",
        "market": "player_points",
        "player": "A Player",
        "side": "over",
        "line": 20.5,
        "suggested": True,
        "check": {"p_market": 0.5, "p_model": 0.5, "ev_market": 4.0, "book": "betmgm", "price": 110, "verdict": "value"},
    }
    row.update(kw)
    return row


def test_line_key_normalises_market_side_and_line():
    assert scc.line_key("e1", "player_points", "A Player", "Yes", 20.4) == scc.line_key("e1", "POINTS", "a player ", "over", 20.5)
    assert scc.line_key("e1", "h2h", None, "home", None)[4] is None


def test_american_to_prob():
    assert abs(scc.american_to_prob(100) - 0.5) < 1e-12
    assert abs(scc.american_to_prob(-200) - 2 / 3) < 1e-12
    assert scc.american_to_prob(50) is None  # not an American price
    assert scc.american_to_prob(None) is None


def test_same_price_ev_passes_when_evs_agree_and_fails_when_they_differ():
    l2 = scc.layer2_records({"rows": [_l2_row()]})
    same = scc.cheat_records({"rows": [_cheat_row()]})
    assert scc.check_same_price_ev(l2, same, name="cheat")["bad"] == 0
    differ = scc.cheat_records({"rows": [_cheat_row(check={"p_market": 0.48, "ev_market": 1.0, "book": "betmgm", "price": 110})]})
    out = scc.check_same_price_ev(l2, differ, name="cheat")
    assert out["n"] == 1 and out["bad"] == 1


def test_same_price_ev_ignores_a_different_price():
    # age can move the price; only an identical price makes an EV gap a method gap
    l2 = scc.layer2_records({"rows": [_l2_row()]})
    moved = scc.cheat_records({"rows": [_cheat_row(check={"p_market": 0.5, "ev_market": 1.0, "book": "betmgm", "price": 105})]})
    assert scc.check_same_price_ev(l2, moved, name="cheat")["n"] == 0


def _ev(p, price, fee=0.0):
    from syndicate.features.shared.cheat_sheets import ev_pct

    return ev_pct(p, price, fee)


def test_same_price_ev_compares_the_boards_net_ev_not_its_gross():
    # 2026-11-27: 10 of 25 "gaps" were the board's GROSS ev_pct against the sheet's NET ev_market.
    fee = 0.02
    net = _ev(0.5, 110, fee)
    row = _l2_row(ev_pct=_ev(0.5, 110), score_v2={"ev_net_pct": net, "fee_per_contract": fee},
                  quote={"fair_probability": 0.5, "bookmaker": "kalshi", "price": 110})
    l2 = scc.layer2_records({"rows": [row]})
    sheet_net = scc.cheat_records({"rows": [_cheat_row(check={"p_market": 0.5, "ev_market": net, "book": "kalshi", "price": 110})]})
    assert scc.check_same_price_ev(l2, sheet_net, name="cheat")["bad"] == 0
    # a sheet that showed the GROSS number at a fee venue is a real disagreement
    sheet_gross = scc.cheat_records({"rows": [_cheat_row(check={"p_market": 0.5, "ev_market": _ev(0.5, 110), "book": "kalshi", "price": 110})]})
    assert scc.check_same_price_ev(l2, sheet_gross, name="cheat")["bad"] == 1
    # a row without score_v2 still compares its ev_pct (a sportsbook: gross == net)
    plain = scc.layer2_records({"rows": [_l2_row()]})
    assert plain[next(iter(plain))]["ev_judged"] == 4.0


def test_same_price_ev_reads_a_moved_fair_as_age_and_a_rule_gap_as_bad():
    # the board's fair moved 0.50 -> 0.52 after the sheet was published; the price stayed +110
    row = _l2_row(ev_pct=_ev(0.52, 110), quote={"fair_probability": 0.52, "bookmaker": "betmgm", "price": 110})
    l2 = scc.layer2_records({"rows": [row]})
    then = scc.cheat_records({"rows": [_cheat_row(check={"p_market": 0.5, "ev_market": _ev(0.5, 110), "book": "betmgm", "price": 110})]})
    out = scc.check_same_price_ev(l2, then, name="cheat")
    assert out["n"] == 1 and out["bad"] == 0 and out["fair_moved"] == 1
    # the same move, but the sheet's EV is 2 pts off its own fair: the rule differs
    off = scc.cheat_records({"rows": [_cheat_row(check={"p_market": 0.5, "ev_market": _ev(0.5, 110) - 2.0, "book": "betmgm", "price": 110})]})
    out = scc.check_same_price_ev(l2, off, name="cheat")
    assert out["bad"] == 1 and out["fair_moved"] == 0
    assert abs(out["examples"][0]["after_fair_move"] - 2.0) < 0.02


def test_same_price_ev_moved_fair_uses_the_fee_formula():
    # Kalshi at +9900 (1c): a 0.01 pp fair move is about 1 pt of EV -- measured 2026-11-27, it read as a rule gap
    fee = 0.0007
    row = _l2_row(ev_pct=_ev(0.0097, 9900), score_v2={"ev_net_pct": _ev(0.0097, 9900, fee), "fee_per_contract": fee},
                  quote={"fair_probability": 0.0097, "bookmaker": "kalshi", "price": 9900})
    l2 = scc.layer2_records({"rows": [row]})
    then = scc.cheat_records({"rows": [_cheat_row(check={"p_market": 0.0096, "ev_market": _ev(0.0096, 9900, fee), "book": "kalshi", "price": 9900})]})
    out = scc.check_same_price_ev(l2, then, name="cheat")
    assert out["bad"] == 0 and out["fair_moved"] == 1


def test_pick_flag_checks_the_sheets_verdict_against_the_board_flag_it_copied():
    l2 = scc.layer2_records({"rows": [_l2_row()]})
    assert scc.check_pick_flag(l2, scc.cheat_records({"rows": [_cheat_row()]}))["bad"] == 0
    # the board's pick, but the sheet's verdict is not "value": the sheet refused the board's pick
    refused = _cheat_row(check={"p_market": 0.5, "ev_market": 4.0, "book": "betmgm", "price": 110, "verdict": "neutral"})
    assert scc.check_pick_flag(l2, scc.cheat_records({"rows": [refused]}))["bad"] == 1
    # "value" on a row the board did not suggest
    assert scc.check_pick_flag(l2, scc.cheat_records({"rows": [_cheat_row(suggested=False)]}))["bad"] == 1


def test_pick_flag_reports_a_board_change_since_the_sheet_without_counting_it():
    l2 = scc.layer2_records({"rows": [_l2_row(suggested=False)]})  # the board dropped it after the sheet was published
    out = scc.check_pick_flag(l2, scc.cheat_records({"rows": [_cheat_row()]}))
    assert out["bad"] == 0 and out["changed_since_sheet"] == 1 and out["on_board_now"] == 1


def test_pick_flag_skips_a_rebuilt_game_the_board_never_judged():
    # a rebuilt row keeps the price rule: "value" with no board flag is not a disagreement
    payload = {"rows": [_cheat_row(suggested=False)], "games": [{"event_id": "e1", "rebuilt": True}]}
    out = scc.check_pick_flag({}, scc.cheat_records(payload))
    assert out["n"] == 0 and out["bad"] == 0


def test_ask_headline_flags_non_picks_and_off_sport_rows_and_only_reports_model_skill():
    good = {"structured_response": {"top_opportunities": [
        {"sport": "nba", "suggested": True, "model_skill_status": "measured", "model_skill_verdict": "beats the close"},
        # a board pick on price whose sim is rated as losing is NOT bad: the verdict is information
        {"sport": "nba", "suggested": True, "model_skill_status": "measured", "model_skill_verdict": "loses to the close"},
    ]}}
    out = scc.check_ask_headline(good, asked_sport="nba")
    assert (out["bad"], out["losing_model"]) == (0, 1)
    bad = {
        "structured_response": {
            "top_opportunities": [
                {"sport": "nfl", "suggested": True, "model_skill_status": "measured", "model_skill_verdict": "loses to the de-vigged market"},
                {"sport": "nba", "model_skill_status": "unmeasured", "model_skill_verdict": "never backtested"},
            ]
        }
    }
    out = scc.check_ask_headline(bad, asked_sport="nba")
    assert (out["bad"], out["not_a_board_pick"], out["off_sport"], out["losing_model"], out["unmeasured_model"]) == (2, 1, 1, 1, 1)


def test_sim_attribution_catches_the_market_number_under_the_sims_name():
    l2 = scc.layer2_records({"rows": [_l2_row()]})  # sim ladder 0.60, fair 0.50
    card = {"event_id": "e1", "market": "player_points", "player": "A Player", "side": "over", "line": 20.5}
    lying = {"board_contract": {"cards": [dict(card, detail="Our sim has A Player over 20.5 points at 50.0%; the market says 50.0%.")]}}
    honest = {"board_contract": {"cards": [dict(card, detail="Our sim has A Player over 20.5 points at 60.0%; the market says 50.0%.")]}}
    assert scc.check_sim_attribution(lying, l2)["bad"] == 1
    assert scc.check_sim_attribution(honest, l2)["bad"] == 0


_LINE = {"event_id": "e1", "market": "player_points", "player_name": "A Player", "side": "over", "line": 20.5, "segment": "full"}


def _fleet(*, board_at="2026-11-28T19:27:00+00:00", plan_at="2026-11-28T13:28:15-06:00", suggested=True, positions=None, polymarket=None):
    """The alignment reader's document: compact board rows and the live plans' compact positions."""
    row = dict(_LINE, suggested=suggested)
    other = dict(_LINE, event_id="e2", suggested=True)
    return {
        "board": {"written_at": board_at, "rows": [row, other]},
        "plans": {
            "live_kalshi": {"generated_at": plan_at, "positions": positions if positions is not None else [dict(_LINE, placeable=True)]},
            "live_polymarket": polymarket if polymarket is not None else {"generated_at": plan_at, "positions": []},
        },
    }


def test_live_plan_follows_board_passes_on_a_suggested_position_of_the_same_build():
    out = scc.check_live_plan_follows_board(_fleet(), {}, {})
    assert out["n"] == 1 and out["bad"] == 0 and out["board_rebuilt"] == 0
    assert out["venues"]["kalshi"]["same_build"] is True and out["venues"]["kalshi"]["suggested"] == 1


def test_live_plan_follows_board_counts_a_same_build_position_that_is_not_a_pick():
    out = scc.check_live_plan_follows_board(_fleet(suggested=False), {}, {})
    assert out["bad"] == 1 and out["examples"][0]["state"] == "not_suggested"
    off = scc.check_live_plan_follows_board(_fleet(positions=[dict(_LINE, event_id="e9")]), {}, {})
    assert off["bad"] == 1 and off["examples"][0]["state"] == "off_board"


def test_live_plan_follows_board_reports_an_older_plan_as_rebuilt_not_bad():
    # board written 19:40Z, the plan 19:28:15Z: the plan came from the build before, so its flags may have moved since
    out = scc.check_live_plan_follows_board(_fleet(board_at="2026-11-28T19:40:00Z", suggested=False), {}, {})
    assert out["bad"] == 0 and out["board_rebuilt"] == 1 and out["venues"]["kalshi"]["same_build"] is False


def test_live_plan_follows_board_counts_an_ev_floor_position_on_any_build():
    tagged = [dict(_LINE, live_ev_floor=0)]
    for board_at in ("2026-11-28T19:27:00+00:00", "2026-11-28T19:40:00Z"):  # same build, then rebuilt since
        out = scc.check_live_plan_follows_board(_fleet(board_at=board_at, positions=tagged), {}, {})
        assert out["bad"] == 1 and out["board_rebuilt"] == 0
        assert out["examples"][0]["state"] == "ev_floor_extra"


def test_live_plan_follows_board_unparseable_stamp_is_not_same_build():
    out = scc.check_live_plan_follows_board(_fleet(board_at="not a time", suggested=False), {}, {})
    assert out["bad"] == 0 and out["board_rebuilt"] == 1


def test_live_plan_follows_board_counts_a_missing_venue_plan():
    out = scc.check_live_plan_follows_board(_fleet(polymarket={"absent": True}), {}, {})
    assert out["bad"] == 1 and out["venues"]["polymarket"] == {"plan": "absent"}


def test_live_plan_follows_board_reports_orders_without_judging_them():
    l2 = scc.layer2_records({"rows": [_l2_row(suggested=False)]})
    live = {"orders": [dict(_LINE, mode="live"), dict(_LINE, mode="paper")]}
    out = scc.check_live_plan_follows_board(_fleet(), live, l2)
    assert out["orders_today"] == 1 and out["orders_on_board_now"] == 1 and out["orders_suggested_now"] == 0
    assert out["bad"] == 0


def test_the_stage_a_plan_is_no_longer_fetched():
    assert all("/api/portfolio/plan" not in path for _m, path, _b in scc._endpoints("2026-11-28").values())


def test_main_reads_an_unreadable_fleet_as_incomplete(monkeypatch):
    monkeypatch.setattr(scc, "fetch_all", lambda *a, **k: ({}, {}))
    monkeypatch.setattr(scc, "read_fleet_plans", lambda day: ({}, "reader rc 1"))
    monkeypatch.setattr(scc, "read_fleet_verdict", lambda day: ({"doc": None}, None))
    import _base_url  # scripts/ is on sys.path once the module is loaded

    monkeypatch.setattr(_base_url, "admin_token", lambda *a, **k: "t")
    assert scc.main(["--base-url", "http://127.0.0.1:10000", "--date", "2026-11-28"]) == 2


def test_venue_price_hidden():
    l2 = scc.layer2_records({"rows": [_l2_row(quote={"fair_probability": 0.5, "bookmaker": "betmgm", "price": -250})]})
    base = {"event_id": "e1", "market": "points", "player_name": "A Player", "side": "over", "line": 20.5, "segment": "full", "book": "kalshi"}
    better = {"orders": [dict(base, requested_price=-213)]}
    worse = {"orders": [dict(base, requested_price=-260)]}
    assert scc.check_venue_price_hidden(better, l2)["bad"] == 1
    assert scc.check_venue_price_hidden(worse, l2)["bad"] == 0


def test_venue_price_hidden_counts_only_a_venue_the_board_does_not_show():
    # 12-01: kalshi -285 against a board best of bovada -290. Since step 1e the card shows any Kalshi / Polymarket
    # price the row's grid holds (`venue_prices`), so only a venue absent from the grid (and not the best book) is hidden.
    base = {"event_id": "e1", "market": "spreads_alt", "player_name": None, "side": "home", "line": -1.5, "segment": "full"}
    order = {"orders": [dict(base, book="kalshi", requested_price=-285, ev_pct=2.5)]}

    def board(**quote):
        q = {"fair_probability": 0.72, "bookmaker": "bovada", "price": -290, **quote}
        return scc.layer2_records({"rows": [_l2_row(**{k: v for k, v in base.items()}, quote=q)]})

    hidden = scc.check_venue_price_hidden(order, board(book_prices={"bovada": -290, "draftkings": -300}))
    assert (hidden["n"], hidden["bad"], hidden["beat_best_but_shown"]) == (1, 1, 0)
    assert hidden["examples"][0]["board_venues"] == []

    same = scc.check_venue_price_hidden(order, board(book_prices={"bovada": -290, "kalshi": -285}))
    assert (same["bad"], same["beat_best_but_shown"], same["shown_at_other_price"]) == (0, 1, 0)

    other = scc.check_venue_price_hidden(order, board(book_prices={"bovada": -290, "kalshi": -310}))
    assert (other["bad"], other["beat_best_but_shown"], other["shown_at_other_price"]) == (0, 1, 1)
    assert other["shown_examples"][0]["board_shows"] == "kalshi -310"

    # a Polymarket order matches the grid's `polymarket_us` key too
    poly = {"orders": [dict(base, book="polymarket", requested_price=-285)]}
    assert scc.check_venue_price_hidden(poly, board(book_prices={"bovada": -290, "polymarket_us": -280}))["bad"] == 0

    # the venue IS the board's best book: it is the Best price itself
    best = scc.check_venue_price_hidden(order, board(bookmaker="kalshi", price=-290, book_prices={"kalshi": -290}))
    assert best["bad"] == 0 and best["beat_best_but_shown"] == 1


def test_venue_price_hidden_counts_a_price_the_live_tag_names_as_shown():
    # 12-02: Kalshi -113 on an alt spread, the row held no venue price, the tag said only "order resting at Kalshi".
    # Since 8869f8bad the buyer's entry carries `price` and the tag reads "order resting at Kalshi -113".
    base = {"event_id": "e1", "market": "spreads_alt", "player_name": None, "side": "home", "line": -1.5, "segment": "full"}
    order = {"orders": [dict(base, book="kalshi", requested_price=-113)]}
    l2 = scc.layer2_records({"rows": [_l2_row(**base, quote={"fair_probability": 0.5, "bookmaker": "betmgm",
                                                              "price": -115, "book_prices": {"betmgm": -115}})]})

    def verdict(entry):
        line = {k: base[k] for k in ("event_id", "market", "player_name", "side", "line")}
        return {"doc": {"lines": {"l2_x": {**line, "state": entry["state"], "venues": {"kalshi": entry}}}}}

    before = scc.check_venue_price_hidden(order, l2, verdict({"state": "ordered"}))  # a pre-8869f8bad document
    assert (before["bad"], before["shown_in_tag"]) == (1, 0)
    assert (scc.check_venue_price_hidden(order, l2, None)["bad"]) == 1  # no document at all
    after = scc.check_venue_price_hidden(order, l2, verdict({"state": "ordered", "price": -113}))
    assert (after["bad"], after["shown_in_tag"], after["shown_at_other_price"]) == (0, 1, 0)
    filled = scc.check_venue_price_hidden(order, l2, verdict({"state": "bought", "price": -110}))
    assert (filled["bad"], filled["shown_in_tag"], filled["shown_at_other_price"]) == (0, 1, 1)
    assert filled["shown_examples"][0]["tag_shows"] == "kalshi -110"
    # a rejected order's entry names no price the buyer paid: still hidden
    rejected = scc.check_venue_price_hidden(order, l2, verdict({"state": "rejected", "price": -113}))
    assert rejected["bad"] == 1


def test_venue_price_hidden_matches_a_quarter_order_to_a_segmentless_tag_line():
    # 12-08: two filled q2 alt orders counted hidden. The verdict document's lines carry no `segment`, and the
    # check keyed every such line `full`. Now a segment-less line matches on the other five fields, once.
    base = {"event_id": "e1", "market": "spreads_alt", "player_name": None, "side": "away", "line": -1.5}
    order = {"orders": [dict(base, segment="q2", book="polymarket", requested_price=-117)]}
    l2 = scc.layer2_records({"rows": [_l2_row(**base, segment="q2", quote={"fair_probability": 0.5, "bookmaker": "fanduel",
                                                                          "price": -122, "book_prices": {"fanduel": -122}})]})
    entry = {"state": "bought", "price": -117}

    def doc(*lines):
        return {"doc": {"lines": {f"l2_{i}": {**base, **extra, "state": "bought", "venues": {"polymarket": entry}}
                                  for i, extra in enumerate(lines)}}}

    one = scc.check_venue_price_hidden(order, l2, doc({}))
    assert (one["bad"], one["shown_in_tag"], one["tag_ambiguous"]) == (0, 1, 0)
    two = scc.check_venue_price_hidden(order, l2, doc({}, {}))  # the full line and the q2 line both fit: not judged
    assert (two["bad"], two["shown_in_tag"], two["tag_ambiguous"]) == (0, 0, 1)
    seg = scc.check_venue_price_hidden(order, l2, doc({"segment": "q2"}, {"segment": "full"}))  # exact key wins
    assert (seg["bad"], seg["shown_in_tag"], seg["tag_ambiguous"]) == (0, 1, 0)
    other = scc.check_venue_price_hidden(order, l2, doc({"segment": "q1"}))  # a different quarter never matches
    assert (other["bad"], other["shown_in_tag"]) == (1, 0)


def test_sport_card_bias():
    layer1 = {"games": [{"away_team": "Away Club", "home_team": "Home Club", "rows": [{"market": "h2h", "segment": "full", "consensus": {"away": 100, "home": -120}}]}]}
    fair_away = scc.american_to_prob(100) / (scc.american_to_prob(100) + scc.american_to_prob(-120))
    on_fair = {"games": [{"away_name": "Away Club", "home_name": "Home Club", "betting": {"p_away_win": fair_away}}]}
    biased = {"games": [{"away_name": "Away Club", "home_name": "Home Club", "betting": {"p_away_win": fair_away + 0.05}}]}
    assert scc.check_sport_card_bias(on_fair, layer1)["bad"] == 0
    out = scc.check_sport_card_bias(biased, layer1, min_games=1)
    assert out["bad"] == 1 and abs(out["mean_signed_pp"] - 5.0) < 0.01
    thin = scc.check_sport_card_bias(biased, layer1)  # 1 game < the default 5: reported, not judged
    assert (thin["bad"], thin["thin"], round(thin["mean_signed_pp"], 2)) == (0, True, 5.0)
    games = [dict(layer1["games"][0], away_team=f"{c}away", home_team=f"{c}home") for c in "abcde"]
    cards5 = {"games": [{"away_name": f"{c}away", "home_name": f"{c}home", "betting": {"p_away_win": fair_away + 0.05}}
                        for c in "abcde"]}
    five = scc.check_sport_card_bias(cards5, {"games": games})
    assert (five["n"], five["bad"], five["thin"]) == (5, 1, False)


def test_sport_card_bias_skips_games_already_in_play():
    # 2026-11-29 22:34Z: a pregame card's 0.34 against a live +769/-1403 read as +27.78 pp of "away bias"
    rows = [{"market": "h2h", "segment": "full", "consensus": {"away": 769, "home": -1403}}]
    cards = {"games": [{"away_name": "Away Club", "home_name": "Home Club", "betting": {"p_away_win": 0.34}}]}
    for state in ("live", "final", "LIVE"):
        out = scc.check_sport_card_bias(cards, {"games": [{"away_team": "Away Club", "home_team": "Home Club",
                                                           "state": state, "rows": rows}]})
        assert (out["n"], out["bad"], out["skipped_in_play"]) == (0, 0, 1)
    # pregame, or no state at all: still compared
    for extra in ({"state": "pregame"}, {}):
        out = scc.check_sport_card_bias(cards, {"games": [{"away_team": "Away Club", "home_team": "Home Club",
                                                           "rows": rows, **extra}]}, min_games=1)
        assert (out["n"], out["bad"], out["skipped_in_play"]) == (1, 1, 0)


def test_history_line_and_rc():
    checks = [{"check": "a", "n": 5, "bad": 0, "limit": 0, "verdict": "OK", "examples": [1, 2]},
              {"check": "b", "n": 2, "bad": 1, "limit": 0, "verdict": "OVER"}]
    assert scc.reading_rc(checks, {}) == 1
    assert scc.reading_rc(checks[:1], {}) == 0
    assert scc.reading_rc(checks[:1], {"l2": "HTTP 503"}) == 2  # incomplete outranks a pass
    reading = {"date": "2026-11-29", "read_from": "t0", "read_to": "t1", "fetch_errors": {}, "checks": checks}
    line = scc.history_line(reading, 1)
    assert line == {"date": "2026-11-29", "read_from": "t0", "read_to": "t1", "rc": 1, "fetch_errors": {},
                    "checks": {"a": {"n": 5, "bad": 0, "verdict": "OK"}, "b": {"n": 2, "bad": 1, "verdict": "OVER"}}}
    scc.json.dumps(line)


def test_run_checks_on_an_empty_reading_is_all_ok_with_n_zero():
    # nothing to compare is not a disagreement; main() separately exits 2 on fetch errors
    checks = scc.run_checks({})
    assert checks and all(c["verdict"] == "OK" and c["n"] == 0 for c in checks)


# --- live_tag_follows_verdict (#861 step 3b) -------------------------------------------------------------------------


def _verdict(lines, generated_at="2026-11-28T23:40:00Z"):
    from syndicate.features.shared import live_verdict

    return {"doc": {"schema": live_verdict.SCHEMA, "generated_at": generated_at, "venue_order": ["kalshi"],
                    "lines": lines}}


_BOUGHT = {"state": "bought", "venues": {"kalshi": {"state": "bought"}}}


def _served(label, state, generated_at="2026-11-28T23:40:00Z"):
    return {"label": label, "state": state, "generated_at": generated_at}


def test_live_tag_matches_and_differs_and_missing():
    verdict = _verdict({"l2_a": _BOUGHT, "l2_b": _BOUGHT, "l2_c": _BOUGHT})
    got = {
        "ask_all": {"structured_response": {"top_opportunities": [
            {"pick_id": "l2_a", "suggested": True, "live_verdict": _served("Live buyer: bought", "bought")},
            {"pick_id": "l2_b", "suggested": True, "live_verdict": _served("Live buyer: passed", "not_bought")},
            {"pick_id": "l2_c", "suggested": True},
        ]}},
    }
    out = scc.check_live_tag_follows_verdict(verdict, got)
    assert out["surfaces"]["ask_all"] == {"n": 3, "match": 1, "differs": 1, "missing": 1}
    assert out["bad"] == 2


def test_live_tag_from_an_older_document_is_reported_not_counted():
    verdict = _verdict({"l2_a": _BOUGHT})
    got = {"nhl_cards": {"games": [{"board_picks": [
        {"pick_id": "l2_a", "suggested": True,
         "live_verdict": _served("Live buyer: buying", "buying", generated_at="2026-11-28T23:20:00Z")}]}]}}
    out = scc.check_live_tag_follows_verdict(verdict, got)
    assert out["surfaces"]["nhl_cards"] == {"n": 1, "doc_rewritten": 1}
    assert out["bad"] == 0


def test_live_tag_skips_the_ask_answers_unrendered_board_contract():
    """The Ask answer embeds `board_contract.cards`; no Ask page reads it, so its untagged picks are not missing."""
    verdict = _verdict({"l2_a": _BOUGHT, "l2_b": _BOUGHT})
    got = {"ask_all": {
        "structured_response": {"top_opportunities": [
            {"pick_id": "l2_a", "suggested": True, "live_verdict": _served("Live buyer: bought", "bought")}]},
        "board_contract": {"cards": [{"pick_id": "l2_b", "suggested": True}]},
    }}
    out = scc.check_live_tag_follows_verdict(verdict, got)
    assert out["surfaces"]["ask_all"] == {"n": 1, "match": 1}
    assert out["bad"] == 0


def test_cheat_page_picks_read_from_the_pages_embedded_data_and_follow_the_verdict():
    """The tag lives only on the cheat-sheet PAGE (`page_payload`); its picks are read from `const DATA = ...`."""
    import json

    data = {"nfl": {"picks": [
        {"pick_id": "l2_a", "on_board": True, "bet": "Under 2.5 </b>",
         "live_verdict": _served("Live buyer: bought", "bought")},
        {"pick_id": "l2_b", "on_board": True},                      # Suggested, judged, untagged: missing
        {"pick_id": "l2_gone", "on_board": False},                 # dropped and unjudged: not counted
    ]}, "nhl": {"rows": []}}
    html = ("<script>const DATA = " + json.dumps(data).replace("</", "<\\/") + ";\nconst META = {};</script>")
    got = {"cheat_page": scc.cheat_page_picks(html)}
    assert [p["pick_id"] for p in got["cheat_page"]["picks"]] == ["l2_a", "l2_b", "l2_gone"]
    assert got["cheat_page"]["picks"][2]["suggested"] is False
    out = scc.check_live_tag_follows_verdict(_verdict({"l2_a": _BOUGHT, "l2_b": _BOUGHT}), got)
    assert out["surfaces"]["cheat_page"] == {"n": 2, "match": 1, "missing": 1}
    assert scc.cheat_page_picks("<html>no data</html>") == {}


def test_live_tag_non_picks_without_a_tag_are_not_counted_and_no_document_counts_nothing():
    verdict = _verdict({})
    got = {"ask_all": {"structured_response": {"top_opportunities": [{"pick_id": "l2_x", "suggested": False}]}}}
    assert scc.check_live_tag_follows_verdict(verdict, got)["n"] == 0
    none = scc.check_live_tag_follows_verdict({"doc": None}, got)
    assert none["no_document"] is True and none["bad"] == 0


def test_pick_flag_does_not_count_a_deliberate_held_out_total_but_still_reports_it():
    l2 = scc.layer2_records({"rows": [_l2_row()]})
    held = _cheat_row(check={"p_market": 0.5, "ev_market": 4.0, "book": "betmgm", "price": 110, "verdict": "held_out"})
    out = scc.check_pick_flag(l2, scc.cheat_records({"rows": [held]}))
    assert out["bad"] == 0 and out["held_out_flagged"] == 1
    # a held_out row the board did not flag agrees already (not "value", not Suggested)
    unflagged = _cheat_row(suggested=False, check={"p_market": 0.5, "ev_market": 4.0, "book": "betmgm", "price": 110, "verdict": "held_out"})
    assert scc.check_pick_flag(l2, scc.cheat_records({"rows": [unflagged]}))["bad"] == 0
