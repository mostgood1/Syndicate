"""The per-market summary on a board game: Fanatics first or 'not in our feed', the best OTHER line with its line and book, price comparisons only at the same line."""
import json
import time

from syndicate.features.scenario import board_summary as BS
from syndicate.features.scenario import slate as SL

NOW = 1_800_000_000.0


def _iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def _game(markets, books):
    return {"id": "9", "league": "nba", "start": "2026-12-31T18:00Z", "state": "pre", "home": "Charlotte Hornets", "away": "San Antonio Spurs", "markets": markets, "books": books}


def _write(tmp_path, g):
    (tmp_path / "scenario").mkdir(parents=True, exist_ok=True)
    (tmp_path / "scenario" / "slate_board_nba.json").write_text(json.dumps({"updated": _iso(NOW), "games": [g]}))


def test_total_best_other_by_line_then_price_and_same_line_comparison(tmp_path):
    rows = [{"book": "fanatics", "line": 211.5, "over": -110, "under": -110, "seen": _iso(NOW - 4200)},
            {"book": "draftkings", "line": 211.5, "over": -105, "under": -115, "seen": _iso(NOW - 60)},
            {"book": "fanduel", "line": 212.5, "over": -112, "under": -108, "seen": _iso(NOW - 120)},
            {"book": "betmgm", "line": 210.5, "over": -120, "under": +100, "seen": _iso(NOW - 30)}]
    _write(tmp_path, _game({"total": rows}, ["fanatics", "draftkings", "fanduel", "betmgm"]))
    c = SL.board_card("nba", tmp_path, "9", NOW)
    s = c["game"]["lines"]["total"]["summary"]
    assert s["fanatics"]["line"] == 211.5 and s["fanatics"]["age_s"] == 4200 and s["fanatics_note"] is None
    assert s["best_other_over"]["line"] == 210.5 and s["best_other_over"]["book"] == "BetMGM"       # lowest line is the best over
    assert s["best_other_under"]["line"] == 212.5 and s["best_other_under"]["book"] == "FanDuel"   # highest line is the best under
    same = s["same_line_as_fanatics"]
    assert same["n"] == 1 and same["best_over"]["price"] == -105 and same["best_under"]["price"] == -115
    assert s["middle"] == 211.5 and s["newest_age_s"] == 30 and s["oldest_age_s"] == 4200


def test_no_fanatics_says_so_and_never_borrows_another_book():
    s = BS.total([{"book": "draftkings", "line": 220.5, "over": -110, "under": -110, "seen_age_s": 10}])
    assert s["fanatics"] is None and s["fanatics_note"] == "not in our feed, check your screen" and "same_line_as_fanatics" not in s
    assert s["best_other_over"]["book"] == "draftkings"


def test_spread_best_home_and_away_carry_their_own_lines():
    rows = [{"book": "fanatics", "home_line": 8.5, "home_price": -110, "away_price": -110, "seen_age_s": 5},
            {"book": "fanduel", "home_line": 8.5, "home_price": -104, "away_price": -118, "seen_age_s": 5},
            {"book": "betmgm", "home_line": 9.5, "home_price": -115, "away_price": -105, "seen_age_s": 5},
            {"book": "draftkings", "home_line": 7.5, "home_price": +100, "away_price": -125, "seen_age_s": 5}]
    s = BS.spread(rows)
    assert s["best_other_home"]["home_line"] == 9.5 and s["best_other_home"]["book"] == "betmgm"     # +9.5 is the most points for the home side
    assert s["best_other_away"]["away_line"] == -7.5 and s["best_other_away"]["book"] == "draftkings"  # away -7.5 is the best away number
    assert s["same_line_as_fanatics"]["best_home"]["price"] == -104 and s["same_line_as_fanatics"]["best_away"]["price"] == -118


def test_moneyline_best_prices():
    rows = [{"book": "fanatics", "home": 300, "away": -375, "seen_age_s": 5}, {"book": "fanduel", "home": 310, "away": -380, "seen_age_s": 5}, {"book": "betmgm", "home": 290, "away": -360, "seen_age_s": 9}]
    s = BS.moneyline(rows)
    assert s["best_other_home"]["price"] == 310 and s["best_other_away"]["price"] == -360 and s["fanatics"]["home"] == 300
    assert BS.moneyline([])["fanatics"] is None


def test_ladder_rung_is_never_the_best_other_line_nebraska_florida_example():
    """2026-12-31 Nebraska-Florida: Polymarket listed a 39.5 total beside a board at 47.5-50.5; it must not show as the best under/over line."""
    lines = {"fanduel": 48.5, "williamhill_us": 48.5, "prophetx": 48.5, "coolbet": 49.5, "gtbets": 48.5, "novig": 49.5, "draftkings": 50.5, "betmgm": 47.5,
             "fanatics": 49.5, "kalshi": 49.5, "polymarket": 39.5}
    rows = [{"book": b, "line": ln, "over": -112, "under": -112} for b, ln in lines.items()]
    rows[-1].update(over=-900, under=+600)          # the Polymarket rung is also nowhere near even money
    out = BS.total(rows)
    assert out["fanatics"]["line"] == 49.5
    assert out["best_other_over"]["line"] == 47.5 and out["best_other_over"]["book"] != "polymarket"
    assert out["best_other_under"]["line"] == 50.5
    assert out["middle"] == 49.0
    # even when the rung is priced like a main line, being 10 points from the board keeps it out
    rows[-1].update(over=-112, under=-112)
    assert BS.total(rows)["best_other_over"]["line"] == 47.5


def test_far_spread_rung_is_not_the_best_other_spread():
    rows = [{"book": "fanatics", "home_line": -3.5, "home_price": -110, "away_price": -110},
            {"book": "draftkings", "home_line": -3.5, "home_price": -108, "away_price": -112},
            {"book": "kalshi", "home_line": -12.5, "home_price": -110, "away_price": -110}]
    out = BS.spread(rows)
    assert out["best_other_away"]["away_line"] == 3.5 and out["best_other_home"]["home_line"] == -3.5


def test_board_and_slate_rows_carry_logo_and_short_name_from_the_rail_source(tmp_path, monkeypatch):
    from syndicate.features.scenario import team_marks as TM
    calls = []
    monkeypatch.setattr(TM.TL, "logo_url", lambda sport, *names: calls.append((sport, names)) or f"https://x/{names[0].split()[-1]}.png")
    monkeypatch.setattr(TM, "short_name", lambda sport, name: str(name).split()[-1][:3].upper())
    _write(tmp_path, _game({"total": []}, []))
    g = SL.board("nba", tmp_path, now=NOW)["games"][0]
    assert g["away_logo"] == "https://x/Spurs.png" and g["home_logo"] == "https://x/Hornets.png"
    assert (g["away_short"], g["home_short"]) == ("SPU", "HOR")
    assert calls[0][0] == "nba"


def test_team_marks_unknown_team_is_none_not_a_guess():
    from syndicate.features.scenario import team_marks as TM
    r = TM.stamp({"away": "No Such Team", "home": "Nobody FC"}, "nba")
    assert r["away_logo"] is None and r["home_short"] is None


def test_short_label_rule_pro_league_code_college_espn_abbreviation(monkeypatch):
    """One label rule: pro teams show the league's own code (SAS, NYK, NOP, TBL), college teams ESPN's abbreviation (FLA, MISS, MIZ)."""
    from syndicate.features.scenario import team_marks as TM
    assert [TM.league_code("nba", x) for x in ("SA", "NY", "NO")] == ["SAS", "NYK", "NOP"]
    assert TM.league_code("nhl", "TB") == "TBL"
    assert [TM.league_code("ncaaf", x) for x in ("FLA", "MISS", "MIZ")] == ["FLA", "MISS", "MIZ"]
    assert [TM.league_code("ncaab", x) for x in ("FLA", "MISS", "MIZ")] == ["FLA", "MISS", "MIZ"]
    # end to end through the branding abbreviation index
    monkeypatch.setattr(TM, "_abbr_index", lambda sport: {TM.TL._norm("San Antonio Spurs"): "SA", TM.TL._norm("Tampa Bay Lightning"): "TB", TM.TL._norm("Ole Miss Rebels"): "MISS", TM.TL._norm("Missouri Tigers"): "MIZ", TM.TL._norm("Florida Gators"): "FLA"})
    assert TM.short_name("nba", "San Antonio Spurs") == "SAS" and TM.short_name("nhl", "Tampa Bay Lightning") == "TBL"
    assert (TM.short_name("ncaaf", "Ole Miss Rebels"), TM.short_name("ncaaf", "Missouri Tigers"), TM.short_name("ncaaf", "Florida Gators")) == ("MISS", "MIZ", "FLA")
