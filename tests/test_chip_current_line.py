import json
from datetime import datetime, timezone

from syndicate.features.shared import chip_current_line as M

NOW = datetime(2026, 12, 31, 17, 30, tzinfo=timezone.utc).timestamp()


def _iso(minutes_ago):
    return datetime.fromtimestamp(NOW - minutes_ago * 60, timezone.utc).isoformat()


def _write(root, name, doc):
    (root / "scenario").mkdir(parents=True, exist_ok=True)
    (root / "scenario" / name).write_text(json.dumps(doc))
    M._CACHE.clear()


def _board(rows_spread, rows_total, rows_ml=()):
    return {"games": [{"id": "401910226", "home": "Charlotte Hornets", "away": "San Antonio Spurs",
                       "markets": {"spread": rows_spread, "total": rows_total, "ml": list(rows_ml)}}]}


def _chip(**kw):
    c = {"sport": "nba", "state": "pregame", "game_key": "401910226", "footer": "SAS \u22129 \u00b7 o/u 208.5",
         "away": {"abbr": "SAS", "name": "San Antonio Spurs"}, "home": {"abbr": "CHA", "name": "Charlotte Hornets"}}
    c.update(kw)
    return c


def test_fanatics_newest_line_replaces_the_old_average(tmp_path):
    _write(tmp_path, "slate_board_nba.json", _board(
        [{"book": "draftkings", "home_line": 8.5, "seen": _iso(2)}, {"book": "fanatics", "home_line": 8.5, "seen": _iso(5)}],
        [{"book": "draftkings", "line": 206.5, "seen": _iso(2)}, {"book": "fanatics", "line": 205.5, "seen": _iso(5)}]))
    chips = [_chip()]
    assert M.attach_current_lines(chips, tmp_path, NOW) == 1
    assert chips[0]["footer"] == "SAS \u22128.5 \u00b7 o/u 205.5 \u00b7 Fanatics, checked 5 min ago"
    assert chips[0]["line_now"]["book"] == "fanatics" and chips[0]["line_now"]["checked_age_s"] == 300


def test_without_fanatics_the_next_book_in_config_order_is_named_not_averaged(tmp_path):
    _write(tmp_path, "slate_board_nba.json", _board(
        [{"book": "fanduel", "home_line": 9.0, "seen": _iso(1)}, {"book": "draftkings", "home_line": 8.5, "seen": _iso(3)}],
        [{"book": "fanduel", "line": 207.5, "seen": _iso(1)}, {"book": "draftkings", "line": 206.5, "seen": _iso(3)}]))
    chips = [_chip()]
    M.attach_current_lines(chips, tmp_path, NOW)
    assert chips[0]["footer"] == "SAS \u22128.5 \u00b7 o/u 206.5 \u00b7 DraftKings, checked 3 min ago"
    assert chips[0]["line_now"]["who"] == "DraftKings"


def test_nothing_checked_within_two_hours_says_no_current_line_never_the_old_average(tmp_path):
    _write(tmp_path, "slate_board_nba.json", _board([{"book": "fanatics", "home_line": 8.5, "seen": _iso(180)}],
                                                    [{"book": "fanatics", "line": 205.5, "seen": _iso(180)}]))
    chips = [_chip()]
    M.attach_current_lines(chips, tmp_path, NOW)
    assert chips[0]["footer"] == "no current line" and chips[0]["line_now"] is None
    assert "208.5" not in chips[0]["footer"]


def test_unmatched_game_and_missing_file_say_no_current_line(tmp_path):
    chips = [_chip(game_key="1", away={"abbr": "X", "name": "Nowhere"}, home={"abbr": "Y", "name": "Else"})]
    M.attach_current_lines(chips, tmp_path, NOW)
    assert chips[0]["footer"] == "no current line"


def test_names_join_with_a_nickname_and_non_line_parts_are_kept(tmp_path):
    board = {"games": [{"id": "9", "away": "Baltimore Ravens", "home": "Cincinnati Bengals", "markets": {
        "spread": [{"book": "fanatics", "home_line": -10.5, "seen": _iso(4)}], "total": [{"book": "fanatics", "line": 51.5, "seen": _iso(4)}]}}]}
    _write(tmp_path, "slate_board_nfl.json", board)
    chip = {"sport": "nfl", "state": "pregame", "game_key": "2026_17_BAL_CIN", "footer": "TNF \u00b7 CIN \u221210 \u00b7 o/u 50",
            "away": {"abbr": "BAL", "name": "Baltimore Ravens"}, "home": {"abbr": "CIN", "name": "Cincinnati Bengals"}}
    M.attach_current_lines([chip], tmp_path, NOW)
    assert chip["footer"] == "CIN \u221210.5 \u00b7 o/u 51.5 \u00b7 Fanatics, checked 4 min ago\nTNF"   # odds on one line, the slot on its own


def test_college_basketball_total_only_and_says_last_moved(tmp_path):
    _write(tmp_path, "live_total_lines_ncaab.json", {"pre": {"77": {"books": [{"book": "fanatics", "line": 145.5, "at": _iso(49)}]}}})
    chip = {"sport": "ncaab", "state": "pregame", "game_key": "77", "footer": "GAST \u22127 \u00b7 o/u 147.5", "away": {"abbr": "A", "name": "A"}, "home": {"abbr": "B", "name": "B"}}
    M.attach_current_lines([chip], tmp_path, NOW)
    assert chip["footer"] == "o/u 145.5 \u00b7 Fanatics, last moved 49 min ago"
    assert chip["line_now"]["checked_age_s"] is None and chip["line_now"]["changed_age_s"] == 49 * 60


def test_only_pregame_chips_of_covered_sports_are_touched(tmp_path):
    live = _chip(state="live", footer=None)
    soccer = _chip(sport="soccer")
    M.attach_current_lines([live, soccer], tmp_path, NOW)
    assert live["footer"] is None and "line_now" not in live and soccer["footer"].endswith("208.5")


def test_book_order_puts_fanatics_first_and_skips_non_bettable_books():
    order = M.book_order()
    assert order[0] == "fanatics" and "kalshi" not in order and "polymarket" not in order and "draftkings" in order


def test_college_basketball_spread_is_used_when_the_writer_has_one(tmp_path):
    _write(tmp_path, "live_total_lines_ncaab.json", {
        "pre": {"77": {"books": [{"book": "fanatics", "line": 145.5, "at": _iso(49)}]}},
        "spreads": {"77": {"g": {"books": [{"book": "fanatics", "home_line": -7.0, "at": _iso(49), "seen": _iso(3)}]}}}})
    chip = {"sport": "ncaab", "state": "pregame", "game_key": "77", "footer": "", "away": {"abbr": "AAA", "name": "A"}, "home": {"abbr": "BBB", "name": "B"}}
    M.attach_current_lines([chip], tmp_path, NOW)
    assert chip["footer"].startswith("BBB \u22127 \u00b7 o/u 145.5 \u00b7 Fanatics")


def test_goalies_sit_on_their_own_line_under_the_odds():
    chip = _chip(sport="nhl", footer="Goalies: A. Smith \u00b7 B. Jones \u00b7 SAS \u22129")
    out = M.restate_footer("nhl", chip, None)
    assert out == "no current line\nGoalies: A. Smith \u00b7 B. Jones"


def _books(spec):
    """spec: [(book, total line, over, under)] -> a board game with total rows only."""
    return {"games": [{"id": "401910226", "home": "Charlotte Hornets", "away": "San Antonio Spurs",
                       "markets": {"spread": [], "ml": [], "total": [{"book": b, "line": ln, "over": o, "under": u, "seen": _iso(3)} for b, ln, o, u in spec]}}]}


def test_without_fanatics_or_draftkings_the_most_common_number_at_its_best_price_wins(tmp_path):
    spec = [("fanduel", 208.5, -110, -110), ("betmgm", 208.5, -105, -115), ("betrivers", 208.5, -112, -108), ("caesars", 207.5, 100, -120), ("williamhill_us", 209.5, -110, -110)]
    _write(tmp_path, "slate_board_nba.json", _books(spec))
    chip = _chip()
    M.attach_current_lines([chip], tmp_path, NOW)
    assert chip["line_now"]["total"] == 208.5 and chip["line_now"]["book"] == "betmgm"      # the 208.5 books, best of the two prices is BetMGM's -105
    assert "BetMGM" in chip["footer"] or "Betmgm" in chip["footer"]


def test_draftkings_still_comes_before_a_better_priced_other_book(tmp_path):
    spec = [("draftkings", 207.5, -115, -105), ("fanduel", 208.5, 105, -125), ("betmgm", 208.5, 110, -130)]
    _write(tmp_path, "slate_board_nba.json", _books(spec))
    chip = _chip()
    M.attach_current_lines([chip], tmp_path, NOW)
    assert chip["line_now"]["book"] == "draftkings"
