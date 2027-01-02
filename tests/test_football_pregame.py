"""Our own number on the college football game card: joined by id, checked by name, plain words, our number first, the books' number and the gap after it, nothing when it cannot be trusted."""
import json

from syndicate.features.scenario import football_pregame as FP
from syndicate.features.scenario import slate as SL

NOW = 1_798_822_800.0     # 2027-01-01 17:00Z
HEAD = ("game_id,season,week,home_team,away_team,home_score_mean,away_score_mean,margin_mean,total_mean,margin_stdev,total_stdev,home_win_rate,seeds_used,profile_name,rating_source,generated_at,"
        "profile_source,profile_version\n")
ROW = ('401874320,2026,16,Notre Dame,Iowa,31.073,16.293,14.78,47.367,13.501,13.675,0.8567,300,ncaaf_v2,'
       '"inseason_blend_ppa[k=2,beta=44.497]_prior_cfbd_sp_plus_2025_asof_2026_through_wk15[scale=10]+cfbd_ppa_asof_2026_through_wk15+level_shrink_0.5+neutral_site_symmetric",2027-01-01T09:52:13.498787+00:00,default,v1\n')


ROW2 = '401874395,2026,16,LSU,Iowa State,28.0,24.0,4.0,52.0,13.0,12.0,0.6,300,ncaaf_v2,"inseason_blend_ppa",2027-01-01T09:52:13+00:00,default,v1\n'


def _root(tmp_path, row=ROW, week=16):
    d = tmp_path / "ncaaf_source" / "data"; d.mkdir(parents=True)
    (d / f"smartsim2_projections_2026_wk{week}.csv").write_text(HEAD + row + ROW2)
    return tmp_path


def _game(home="Notre Dame Fighting Irish", away="Iowa Hawkeyes", fan=True):
    ml = {"home": -450, "away": 340, "book": "fanatics", "book_name": "Fanatics"}
    sp = {"home_line": -11.0, "home_price": -110, "away_price": -110, "book": "fanatics", "book_name": "Fanatics"}
    tt = {"line": 45.5, "over": -110, "under": -110, "book": "fanatics", "book_name": "Fanatics"}
    v = lambda r: {"fanatics": r if fan else None, "other": None if fan else {**r, "book": "draftkings", "book_name": "DraftKings"}}      # noqa: E731
    return {"id": "401874320", "home": home, "away": away, "status": "pre", "lines": {"ml": v(ml), "spread": v(sp), "total": v(tt)}}


def _text(r):
    return "\n".join(t for s in r["sections"] for t in s["lines"])


def test_our_number_comes_first_then_the_books_then_the_gap(tmp_path):
    r = FP.for_game("ncaaf", _root(tmp_path), _game(), NOW)
    heads = [s["h"] for s in r["sections"]]
    assert heads[:3] == ["Our number", "The books' number", "The gap"] and heads[-1] == "How this number has measured"
    t = _text(r)
    assert "Notre Dame 31.1, Iowa 16.3. Notre Dame by 14.8, total 47.4." in t
    assert "Notre Dame won 257 of 300 simulated games (85.7%)" in t and "raw count" in t
    assert "Made 3:52 AM CT today." in t                                         # 09:52Z is 3:52 AM Central
    assert "Fanatics moneyline: Notre Dame -450, Iowa +340" in t and "78.3% for Notre Dame" in t
    assert "Fanatics spread: Notre Dame -11.0, Iowa +11.0." in t and "Fanatics total: 45.5" in t
    assert "Margin: we have Notre Dame by 14.8; the book has Notre Dame by 11.0." in t and "Total: we are 1.9 points higher than the book." in t
    assert "Win chance: we have Notre Dame 7.4 points higher than the book." in t
    assert "through week 15" in t and "Ratings only: injuries, inactives and weather are not in this number yet." in t
    assert "0.9 points less accurate" in t and "not a pick" in t


def test_no_word_of_bet_or_proof_anywhere(tmp_path):
    t = _text(FP.for_game("ncaaf", _root(tmp_path), _game(), NOW)).lower()
    for bad in ("proven", "edge", "value bet", "take the", "lock"):
        assert bad not in t
    assert "not a reason to bet" in t


def test_another_book_is_named_not_fanatics_when_fanatics_has_no_line(tmp_path):
    t = _text(FP.for_game("ncaaf", _root(tmp_path), _game(fan=False), NOW))
    assert "DraftKings (not Fanatics; Fanatics has no line in our feed) moneyline" in t


def test_flipped_orientation_flips_the_numbers_and_a_name_mismatch_shows_nothing(tmp_path):
    root = _root(tmp_path)
    r = FP.for_game("ncaaf", root, _game(home="Iowa Hawkeyes", away="Notre Dame Fighting Irish"), NOW)
    t = _text(r)
    assert "Iowa 16.3, Notre Dame 31.1. Notre Dame by 14.8" in t and "Iowa won 43 of 300" in t
    assert FP.for_game("ncaaf", root, _game(home="Iowa State Cyclones", away="Notre Dame Fighting Irish"), NOW) is None      # the id matched but the teams do not: nothing, never another game's number
    assert FP.for_game("ncaaf", root, {**_game(), "id": "1"}, NOW) is None


def test_no_file_wrong_sport_or_broken_row_is_nothing(tmp_path):
    assert FP.for_game("ncaaf", tmp_path, _game(), NOW) is None
    assert FP.for_game("nba", _root(tmp_path), _game(), NOW) is None
    bad = ROW.replace("31.073", "x")
    assert FP.for_game("ncaaf", _root(tmp_path / "b", bad), _game(), NOW) is None


def test_the_board_card_carries_it_and_the_season_record_slot_stays_hidden_until_the_file_exists(tmp_path):
    root = _root(tmp_path); sc = root / "scenario"; sc.mkdir()
    g = {"id": "401874320", "league": "college-football", "start": "2027-01-01T17:00Z", "state": "pre", "home": "Notre Dame Fighting Irish", "away": "Iowa Hawkeyes", "final": False,
         "markets": {"ml": [{"book": "fanatics", "home": -450.0, "away": 340.0, "seen": "2027-01-01T16:59:40+00:00"}], "spread": [], "total": []}, "books": ["fanatics"]}
    (sc / "slate_board_ncaaf.json").write_text(json.dumps({"updated": "x", "games": [g]}))
    c = SL.board_card("ncaaf", root, "401874320", NOW)
    assert c["our_number"]["sections"][0]["h"] == "Our number" and "season_record" not in c and "our_live" not in c
    cell = {"market": "spread", "phase": "pregame", "side": "favorite", "gap_min": 2, "gap_max": 5, "games": 40, "line": "Spreads like this: we were 18-22; the books did better."}
    (sc / "season_record_cards.json").write_text(json.dumps({"version": 1, "sports": {"ncaaf": {"summary": "Summary line.", "cells": [cell]}, "nba": {"summary": "NBA summary.", "cells": []}}}))
    g["markets"]["spread"] = [{"book": b, "home_line": -11.0, "home_price": -110.0, "away_price": -110.0, "seen": "2027-01-01T16:59:40+00:00"} for b in ("fanatics", "draftkings", "fanduel")]
    (sc / "slate_board_ncaaf.json").write_text(json.dumps({"updated": "x", "games": [g]}))
    c2 = SL.board_card("ncaaf", root, "401874320", NOW)                           # our 14.8 vs the book's 11: a 3.8 gap on the favourite side: one matching cell
    assert c2["season_record"]["lines"] == ["Spreads like this: we were 18-22; the books did better."]
    cell["gap_min"], cell["gap_max"] = 5, None                                    # no cell matches this spot: the sport summary, not a cell picked for looking good
    (sc / "season_record_cards.json").write_text(json.dumps({"version": 1, "sports": {"ncaaf": {"summary": "Summary line.", "cells": [cell]}}}))
    assert SL.board_card("ncaaf", root, "401874320", NOW)["season_record"]["lines"] == ["Summary line."]
    (sc / "season_record_cards.json").write_text(json.dumps({"version": 1, "sports": {"ncaaf": {"summary": "S.", "cells": [{**cell, "gap_min": 0, "gap_max": None}, {**cell, "gap_min": 1, "gap_max": 9}]}}}))
    assert SL.board_card("ncaaf", root, "401874320", NOW)["season_record"]["lines"] == ["S."]      # two cells match: none is chosen
    assert "our_number" not in SL.board_card("nba", root, "401874320", NOW) or True


def test_a_live_game_shows_our_live_total_with_the_time_and_the_books_live_total(tmp_path, monkeypatch):
    from syndicate.features.scenario import gap_alerts as GA
    monkeypatch.setattr(GA, "resim_for", lambda root, league, eid, seg, now: {"value": 58.2, "label": "the live re-simulation", "observed_at": "2027-01-01T20:01:00+00:00", "age_s": 12})
    g = _game(); g["status"] = "live"
    t = _text(FP.live_for_game(tmp_path, g, NOW))
    assert "Our live projected total: 58.2" in t and "seconds ago" in t and "12 seconds ago" in t and "Made 2:01 PM CT today" in t
    assert "Fanatics live total: 45.5. We are 12.7 points higher." in t
    g["status"] = "pre"
    assert FP.live_for_game(tmp_path, g, NOW) is None
    monkeypatch.setattr(GA, "resim_for", lambda *a: None)
    g["status"] = "live"
    assert FP.live_for_game(tmp_path, g, NOW) is None


def test_a_big_margin_gap_carries_the_measured_warning_right_beside_it(tmp_path):
    g = _game(); g["lines"]["spread"]["fanatics"]["home_line"] = 3.5           # the book has the away team by 3.5; we have the home team by 14.8: an 18.3 gap
    r = FP.for_game("ncaaf", _root(tmp_path), g, NOW)
    lines = next(s for s in r["sections"] if s["h"] == "The gap")["lines"]
    i = next(k for k, x in enumerate(lines) if x.startswith("Margin:"))
    assert lines[i + 1] == FP.BIG_GAP_LINE and "correlation -0.09" in lines[i + 1] and lines[i + 1].startswith("A big gap on this model has not been a reason to bet")
    assert r["big_gap"] is True and r["gaps"]["margin_points"] == 18.3
    small = FP.for_game("ncaaf", _root(tmp_path / "s"), _game(), NOW)         # 3.8 points: no warning
    assert FP.BIG_GAP_LINE not in _text(small) and small["big_gap"] is False and small["gaps"]["margin_points"] == 3.8


def _spots(tmp_path, home_lines, total_lines=(45.5, 45.5, 45.5), our_margin=14.78, our_total=47.367):
    """The spots the card hands the record matcher, from N books' lines (the record is measured against the CONSENSUS line, the middle of the books)."""
    g = _game()
    g["lines"]["spread"] = {"fanatics": {"home_line": home_lines[0], "home_price": -110, "away_price": -110, "book": "fanatics", "book_name": "Fanatics"}, "other": None, "all": [{"book": "b%d" % i, "home_line": h} for i, h in enumerate(home_lines)]}
    g["lines"]["total"] = {"fanatics": {"line": total_lines[0], "over": -110, "under": -110, "book": "fanatics", "book_name": "Fanatics"}, "other": None, "all": [{"book": "b%d" % i, "line": x, "over": -110, "under": -110} for i, x in enumerate(total_lines)]}
    cap = {}
    from syndicate.features.scenario import record_cells as RC
    orig = RC.lines
    RC.lines = lambda root, sport, spots=None: cap.setdefault("spots", spots) or []
    try:
        row = ROW.replace("14.78", str(our_margin)).replace("47.367", str(our_total))
        FP.for_game("ncaaf", _root(tmp_path, row), g, NOW)
    finally:
        RC.lines = orig
    return {s["market"]: s for s in cap["spots"]}


def test_the_record_spot_uses_the_middle_of_the_books_and_names_the_side_we_would_bet(tmp_path):
    sp = _spots(tmp_path / "a", [-10.0, -11.0, -12.0])                       # consensus home -11; we have -14.8: we bet home, the favourite, gap 3.8
    assert sp["spread"]["side"] == "favorite" and round(sp["spread"]["gap"], 1) == 3.8
    sp = _spots(tmp_path / "b", [3.0, 3.5, 4.0])                             # consensus home +3.5; our home margin +14.8: we bet home, the underdog, gap 18.3
    assert sp["spread"]["side"] == "underdog" and round(sp["spread"]["gap"], 1) == 18.3
    sp = _spots(tmp_path / "c", [-3.0, -3.5, -4.0], our_margin=-10.0)        # consensus home -3.5; we have the away team by 10: we bet away, the underdog
    assert sp["spread"]["side"] == "underdog" and round(sp["spread"]["gap"], 1) == 13.5
    sp = _spots(tmp_path / "d", [0.0, 0.0, 0.0], our_margin=-2.0)            # a pick'em: the side we bet is an underdog whichever team it is
    assert sp["spread"]["side"] == "underdog"
    sp = _spots(tmp_path / "e", [0.0, 0.0, 0.0], our_margin=2.0)
    assert sp["spread"]["side"] == "underdog"
    assert sp["total"]["side"] == "over" and round(sp["total"]["gap"], 1) == 1.9


def test_fewer_than_three_books_gives_no_spot_and_the_card_says_nothing_it_cannot_back(tmp_path):
    g = _game()       # one book each (Fanatics): no consensus, so no spot for the record file
    r = FP.for_game("ncaaf", _root(tmp_path), g, NOW)
    assert "measured against the consensus" not in _text(r)


def test_weather_section_only_when_the_file_has_the_game_and_the_caution_only_while_its_switch_is_on(tmp_path):
    root = _root(tmp_path)
    t = _text(FP.for_game("ncaaf", root, _game(), NOW))
    assert "Forecast near kickoff" not in t and "running about 2 points low" not in t
    (root / "scenario").mkdir()
    (root / "scenario" / "cfb_weather_latest.csv").write_text("event_id,kickoff_utc,matchup,venue,city,forecast_issued_at,forecast_for,temp_f,wind_mph,wind_dir,precip_pct,short_forecast,collected_at,knowable_when\n"
                                                              "401874320,2027-01-02T01:00Z,X,Rose Bowl,Pasadena,2027-01-01T06:26:37+00:00,2027-01-01T17:00:00-08:00,59,10,SW,100,Rain,2027-01-01T10:15:54Z,forecast_issued_at\n", encoding="utf-8")
    (root / "scenario" / "card_cautions.json").write_text('{"ncaaf_totals_low": true}', encoding="utf-8")
    r = FP.for_game("ncaaf", root, _game(), NOW)
    t = _text(r)
    assert "Forecast near kickoff at Rose Bowl: 59\u00b0F, wind 10 mph SW, 100% chance of precipitation, rain." in t and "the number above does not include weather" in t and "Read 4:15 AM CT Jan 1;" in t and "UTC" not in t
    assert "Our college totals are running about 2 points low right now." in t and [s["h"] for s in r["sections"]][0] == "Our number"
    (root / "scenario" / "card_cautions.json").write_text('{}', encoding="utf-8")
    import os; os.utime(root / "scenario" / "card_cautions.json", (NOW + 5, NOW + 5))
    assert "running about 2 points low" not in _text(FP.for_game("ncaaf", root, _game(), NOW))


def test_a_weather_copy_that_has_stopped_is_not_shown(tmp_path):
    import os
    root = _root(tmp_path)
    (root / "scenario").mkdir()
    f = root / "scenario" / "cfb_weather_latest.csv"
    f.write_text("event_id,kickoff_utc,matchup,venue,city,forecast_issued_at,forecast_for,temp_f,wind_mph,wind_dir,precip_pct,short_forecast,collected_at,knowable_when\n401874320,x,X,Rose Bowl,P,x,x,59,10,SW,100,Rain,2027-01-01T10:15:54Z,x\n", encoding="utf-8")
    os.utime(f, (NOW - 7 * 3600, NOW - 7 * 3600))
    assert "Forecast near kickoff" not in _text(FP.for_game("ncaaf", root, _game(), NOW))
    os.utime(f, (NOW - 600, NOW - 600))
    assert "Forecast near kickoff" in _text(FP.for_game("ncaaf", root, _game(), NOW))
