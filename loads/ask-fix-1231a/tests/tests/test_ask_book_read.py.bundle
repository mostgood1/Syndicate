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
