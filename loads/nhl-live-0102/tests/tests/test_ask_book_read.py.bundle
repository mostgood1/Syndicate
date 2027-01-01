"""The books' view and OUR READ on the live college card: middle number, best number, Fanatics number to look for, old quotes shown but never priced, no exchanges, no invented shooting detail."""
import json

from syndicate.features.scenario import book_read as BR
from syndicate.features.scenario import our_read as OR
from syndicate.features.scenario import slate as SL


def row(book, line, over, under, age=30, fan=False, gone=False):
    return {"book": book, "fanatics": fan, "line": line, "over": over, "under": under, "age_s": age, "seen_age_s": age, "gone": gone}


ROWS = [row("DraftKings", 70.5, -125, -110), row("BetMGM", 73.5, -125, -110), row("BetRivers", 70.5, -167, 104), row("Bovada", 70.5, -120, -110), row("Caesars", 71.5, -120, -110), row("FanDuel", 72.5, -114, -114)]


def test_middle_count_age_best_numbers_and_pace_assumption():
    r = BR.total_read(ROWS, None, "h1", None, 11.4, 8.6, 24, None)
    assert r["middle"] == 71.0 and r["n"] == 6 and not r["old"]
    assert r["best"]["under"]["line"] == 73.5 and r["best"]["under"]["book"] == "BetMGM" and r["best"]["under"]["from_middle"] == 2.5
    assert r["best"]["over"]["line"] == 70.5
    assert r["assumes"] == "speed up" and r["needs_pts"] == 47.0
    assert any("Fanatics number to look for" in t for t in r["lines"])
    assert any("books' own no-vig chance" in t for t in r["lines"])


def test_old_quotes_are_shown_but_no_chance_and_no_look_for_number():
    old = [row(b["book"], b["line"], b["over"], b["under"], age=600) for b in ROWS]
    r = BR.total_read(old, None, "h1", None, 11.4, 8.6, 24, None)
    assert r["old"] and "p_over_mid" not in r
    assert any("older than 3 minutes" in t for t in r["lines"]) and not any("number to look for" in t for t in r["lines"])


def test_exchanges_and_gone_books_are_never_counted():
    rows = ROWS + [row("Kalshi", 60.5, -110, -110), row("Polymarket", 90.5, -110, -110), row("Gone", 99.5, -110, -110, gone=True)]
    assert BR.total_read(rows, None, "h1", None, 11.4, 8.6, 24, None)["n"] == 6


def test_fanatics_position_against_the_middle_is_stated():
    fan = row("Fanatics", 72.5, -110, -110, fan=True)
    r = BR.total_read(ROWS + [fan], None, "h1", None, 11.4, 8.6, 24, fan)
    assert r["fanatics_vs_middle"] > 0 and any(t.startswith("Fanatics has 72.5") for t in r["lines"])


def test_spread_middle_best_number_and_cover_arithmetic():
    rows = [{"book": "A", "home_line": -18.5, "home_price": -115, "away_price": -110, "age_s": 20, "seen_age_s": 20},
            {"book": "B", "home_line": -19.5, "home_price": -118, "away_price": -122, "age_s": 20, "seen_age_s": 20},
            {"book": "C", "home_line": -17.5, "home_price": -125, "away_price": -105, "age_s": 20, "seen_age_s": 20}]
    r = BR.spread_read(rows, "Michigan", "Toledo", 2.0, 11.4, None)
    assert r["middle_home"] == -18.5 and r["best"]["home"]["line"] == -17.5 and r["best"]["away"]["line"] == 19.5
    assert any("short by 16.5" in t for t in r["lines"])


def test_our_read_says_shooting_splits_are_not_in_and_never_claims_a_chance_for_first_halves():
    g = {"home": "H", "away": "A", "possessions": 14.7, "home_fouls_half": 4, "away_fouls_half": 6, "bonus_teams": 0}
    out = OR.lines(g, "h1", 24.0, 8.6, 11.4, {"total": 163.1, "h1_total": 77.5, "sims": 200, "raw_total": 165.0, "calibration_games": 627}, "no table here", 71.0)
    txt = " ".join(out)
    assert "not in yet" in txt and "68 per 40" in txt and "163.1" in txt and "not this game's betting line" in txt and "slower" in txt


def test_card_carries_the_panels_for_a_live_game(tmp_path):
    sc = tmp_path / "scenario"; sc.mkdir()
    (sc / "live_box_ncaab.json").write_text(json.dumps({"updated": "2026-12-30T17:20:00+00:00", "games": {"9": {"home": "H", "away": "A", "home_pts": 11, "away_pts": 13, "period": 1, "clock_seconds": 684, "state": "in", "possessions": 14.7,
                                                                                                         "home_fouls_half": 4, "away_fouls_half": 6, "bonus_teams": 0}}, "upcoming": []}))
    t = "2026-12-30T17:20:00+00:00"
    (sc / "live_total_lines_ncaab.json").write_text(json.dumps({"updated": t, "games": {"9": {"h1": {"books": [{"book": b["book"].lower(), "line": b["line"], "over": b["over"], "under": b["under"], "at": t, "seen": t, "live": True} for b in ROWS]}}}}))
    now = SL._ts(t) + 5
    c = SL.card("ncaamb", tmp_path, "9", now)
    s = c["segments"]["h1"]
    assert s["books_read"]["middle"] == 71.0 and s["ours"] and any("not in yet" in x for x in s["ours"])
    assert s["fanatics"] is None


def _profile():
    t = lambda efg, tov: {"games": 12, "pace": 72.0, "ortg": 105.0, "drtg": 104.0, "efg": efg, "opp_efg": 0.5, "three_rate": 0.4, "three_pct": 0.33, "tov_rate": tov, "orb_rate": 0.3, "ft_rate": 0.3, "total_per_game": 150.0, "opp_net": 1.0}  # noqa: E731
    return {"teams": {"1": t(0.52, 0.15), "2": t(0.50, 0.16)}, "league": {"pace": 72, "ortg": 105, "efg": 0.51, "total_per_game": 150}}


def test_shooting_lines_name_cold_shooting_against_the_teams_norms_and_say_the_sample_is_small():
    g = {"home": "H", "away": "A", "home_id": "1", "away_id": "2", "possessions": 14.7,
         "home_box": {"fgm": 5, "fga": 20, "tpm": 1, "tpa": 8, "ftm": 2, "fta": 3, "orb": 2, "tov": 3}, "away_box": {"fgm": 4, "fga": 19, "tpm": 1, "tpa": 7, "ftm": 4, "fta": 6, "orb": 3, "tov": 3}}
    out = OR.shooting_lines(g, _profile())
    txt = " ".join(out)
    assert "cold shooting" in txt and "small sample" in txt and "5 of 20 shots" in txt
    assert OR.shooting_lines({k: v for k, v in g.items() if k != "home_box"}, _profile()) == []        # no live team box: nothing invented


def test_team_lines_compare_the_pace_so_far_with_the_two_teams_norms():
    g = {"home": "H", "away": "A", "home_id": "1", "away_id": "2"}
    out = OR.team_lines(g, _profile(), 9.0, 14.7)
    assert any("slower" in x for x in out) and any("not in our box scores" in x for x in out)
    assert OR.team_lines({"home": "H", "away": "A", "home_id": "9", "away_id": "2"}, _profile(), 9.0, 14.7)[0].startswith("The teams: no season profile")


def _sim_file(tmp_path, passed=True):
    sc = tmp_path / "scenario"; sc.mkdir(exist_ok=True)
    spots = [660, 600]
    rows = [[160 + (i % 5), 70 + (i % 9) - 4, 24 + (i % 5) - 2, 30 + (i % 7)] for i in range(120)]       # [total, h1, score at 660, score at 600]
    v = {"passed": passed, "spots": {"600": {"n": 900, "inside_80": 0.83, "mean_miss": -0.4}}}
    (sc / "ncaab_similar_first_half.json").write_text(json.dumps({"spots": spots, "band_score": 4, "band_total": 8, "validation": v, "rows": rows}))


def test_games_shaped_like_this_show_n_range_and_the_held_out_check(tmp_path):
    _sim_file(tmp_path)
    sim = OR.similar(tmp_path, 670, 24.0, 162.0, 71.0)
    assert sim["n"] >= 30 and sim["p10"] <= sim["mean"] <= sim["p90"] and sim["passed"]
    txt = " ".join(OR.similar_lines(sim, 24.0, 71.0))
    assert "not built from" in txt and "not a bet call" in txt and "83%" in txt


def test_a_table_that_failed_its_own_check_is_not_shown_and_no_pregame_total_means_no_picks(tmp_path):
    _sim_file(tmp_path, passed=False)
    assert "failed its own check" in " ".join(OR.similar_lines(OR.similar(tmp_path, 670, 24.0, 162.0), 24.0, None))
    assert "no pregame total" in " ".join(OR.similar_lines(OR.similar(tmp_path, 670, 24.0, None), 24.0, None))
    assert "outside the table" in " ".join(OR.similar_lines(OR.similar(tmp_path, 120, 24.0, 162.0), 24.0, None))


def test_women_similar_table_shows_only_when_it_passed_and_says_it_has_no_pregame_total(tmp_path):
    import json
    from syndicate.features.scenario import our_read as OR
    spots = [1200]
    rows = [[0, 140 + (i % 7), 60 + (i % 5)] for i in range(100)]
    def put(passed):
        (tmp_path / "scenario").mkdir(exist_ok=True)
        (tmp_path / "scenario" / "wncaab_similar_game.json").write_text(json.dumps({"spots": spots, "band_score": 5, "rows": rows, "validation": {"passed": passed, "spots": {"1200": {"n": 400, "inside_80": 0.8, "mean_miss": -0.2}}}}))
        OR._CACHE.clear()
    put(True)
    sim = OR.similar_women(tmp_path, 1200, 62.0, 130.5)
    txt = " ".join(OR.similar_lines(sim, 62.0, 130.5))
    assert sim["n"] == 100 and "NO pregame total" in txt and "women's" in txt and "not a bet call" in txt
    put(False)
    assert "not shown" in OR.similar_lines(OR.similar_women(tmp_path, 1200, 62.0), 62.0, None)[0]
    assert "outside the table" in OR.similar_women(tmp_path, 100, 62.0)["why"]


def test_basis_does_not_call_the_break_between_periods_feed_lag():
    from datetime import datetime, timezone
    from syndicate.features.scenario import our_read as OR
    now = 1_800_000_000.0
    iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat()  # noqa: E731
    g = {"away": "A", "home": "B", "away_pts": 25, "home_pts": 57, "clock_seconds": 0.0, "updated": iso(now - 13), "last_play_at": iso(now - 397)}
    t = OR.basis(g, "1st half 0:00", now)
    assert "end of a period" in t and "397" not in t and "behind the real game" not in t


def test_nba_similar_table_is_labelled_nba_and_hidden_when_it_failed(tmp_path):
    import json
    from syndicate.features.scenario import our_read as OR
    rows = [[0, 225 + (i % 9), 100 + (i % 5)] for i in range(120)]
    def put(passed):
        (tmp_path / "scenario").mkdir(exist_ok=True)
        (tmp_path / "scenario" / "nba_similar_game.json").write_text(json.dumps({"spots": [1440], "band_score": 7, "rows": rows, "validation": {"passed": passed, "spots": {"1440": {"n": 369, "inside_80": 0.79, "mean_miss": 0.2}}}}))
        OR._CACHE.clear()
    put(True)
    sim = OR.similar_women(tmp_path, 1440, 102.0, 232.5, nba=True)
    txt = " ".join(OR.similar_lines(sim, 102.0, 232.5))
    assert sim["n"] == 120 and "NBA 2025-26" in txt and "within 7" in txt and "NO pregame total" in txt
    put(False)
    assert "not shown" in OR.similar_lines(OR.similar_women(tmp_path, 1440, 102.0, nba=True), 102.0, None)[0]


def test_women_and_nba_tables_come_with_the_code_when_no_data_file_is_saved(tmp_path):
    from syndicate.features.scenario import our_read as OR
    OR._CACHE.clear()
    w = OR.similar_women(tmp_path, 1200, 70.0, 130.5)
    n = OR.similar_women(tmp_path, 1440, 102.0, 232.5, nba=True)
    assert w and w["passed"] and w["n"] > 300 and n and n["passed"] and n["n"] > 100


def test_women_get_this_games_shooting_without_a_season_comparison():
    from syndicate.features.scenario import our_read as OR
    g = {"home": "H", "away": "A", "home_box": {"fgm": 9, "fga": 20, "tpm": 2, "tpa": 6, "ftm": 3, "fta": 4, "tov": 5, "orb": 3}, "away_box": {"fgm": 3, "fga": 6, "tpm": 0, "tpa": 1, "ftm": 0, "fta": 0, "tov": 2, "orb": 1}}
    t = " ".join(OR.shooting_lines(g, {"teams": {}}, women=True))
    assert "9 of 20 shots" in t and "No season norms" in t and "against its season" not in t and "too few to read" in t


def test_women_and_nba_tables_wait_until_six_minutes_are_played():
    from syndicate.features.scenario import our_read as OR
    OR._CACHE.clear()
    assert "too early" in OR.similar_women("/nonexistent", 2870, 2.0, nba=True)["why"]
    assert "too early" in OR.similar_women("/nonexistent", 2390, 2.0)["why"]
    assert OR.similar_women("/nonexistent", 1440, 100.0, nba=True)["n"] > 100


def _hrow(book, line, over, under, fan=False):
    return {"book": book, "fanatics": fan, "line": line, "over": over, "under": under, "age_s": 10, "seen_age_s": 10}


def test_hockey_best_only_from_main_number_and_never_mybookie():
    rows = [_hrow("Fanatics", 5.5, -110, -110, True), _hrow("DraftKings", 5.5, -105, -115),
            _hrow("MyBookie", 4.5, -200, 150), _hrow("BetMGM", 6.5, 140, -180)]
    r = BR.total_read(rows, None, "g", None, None, 40, 3, rows[0], unit="goal")
    assert r["main_line"] == 5.5
    assert r["best"]["over"]["line"] == 5.5 and r["best"]["under"]["line"] == 5.5
    assert r["best"]["over"]["book"] != "MyBookie" and r["best"]["under"]["book"] != "MyBookie"
    assert {a["book"] for a in r["alternate_lines"]} == {"BetMGM"}     # MyBookie is not even offered as an alternate to lead
    assert any(t.startswith("Alternate line, main is 5.5") for t in r["lines"])


def test_hockey_main_falls_back_to_draftkings_then_other_sports_unchanged():
    rows = [_hrow("DraftKings", 5.5, -105, -115), _hrow("BetMGM", 4.5, -150, 120)]
    r = BR.total_read(rows, None, "g", None, None, 40, 3, None, unit="goal")
    assert r["main_line"] == 5.5 and r["best"]["over"]["line"] == 5.5
    r2 = BR.total_read(rows, None, "g", None, None, 40, 3, None, unit="point")
    assert "alternate_lines" not in r2 and r2["best"]["over"]["line"] == 4.5


def test_hockey_overtime_share_and_same_basis_need():
    from syndicate.features.scenario import hockey_ot as OT
    from syndicate.features.scenario import hockey_read as HR
    tied_late, lead3_late, tied_early = OT.extra_goals(0, 2.0), OT.extra_goals(3, 2.0), OT.extra_goals(0, 50.0)
    assert tied_late["extra"] > 0.8 and lead3_late["extra"] < 0.05 and 0.15 < tied_early["extra"] < 0.3 and tied_late["games"] >= 100
    assert OT.extra_goals(0, None) is None and OT.extra_goals(0, 0) is None
    g = {"home": "A", "away": "B", "home_pts": 2, "away_pts": 2, "period": 3}
    txt = " ".join(HR.lines(g, 50.0, 10.0, 6.5))
    assert "includes about 0.58" in txt and "overtime" in txt and "in the 10 minutes of regulation left" in txt
    assert "overtime, so the regulation pace read does not apply" in " ".join(HR.lines(dict(g, period=4), 60.0, None, 6.5))
