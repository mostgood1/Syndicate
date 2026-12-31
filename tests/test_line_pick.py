"""line_pick.py: Fanatics, then DraftKings, then the best fresh quote from any other book (named), and "no line" only when nobody has one. Segments never mix."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from syndicate.features.shared import line_pick as lp

ROOT = Path(__file__).resolve().parents[1]
LIMIT = 600


def q(book, line, price, age=30, market="totals", segment="full", side="over"):
    return {"book": book, "line": line, "price": price, "age_s": age, "market": market, "segment": segment, "side": side}


def test_fanatics_first_when_fresh():
    got = lp.pick_line([q("draftkings", 205.5, -110), q("fanatics", 205.0, -115), q("fanduel", 206.5, -105)], max_age_s=LIMIT)
    assert (got["book"], got["line"], got["source"], got["why_not"]) == ("fanatics", 205.0, "fanatics", None)


def test_falls_to_draftkings_when_fanatics_has_no_quote_and_says_why():
    got = lp.pick_line([q("draftkings", 105.5, -110, segment="h1"), q("fanduel", 106.5, -105, segment="h1")], max_age_s=LIMIT)
    assert got["book"] == "draftkings" and got["source"] == "draftkings" and "fanatics: no quote" in got["note"]


def test_falls_to_draftkings_when_fanatics_is_stale():
    got = lp.pick_line([q("fanatics", 205.5, -110, age=4000), q("draftkings", 206.0, -112)], max_age_s=LIMIT)
    assert got["book"] == "draftkings" and "fanatics: last checked over 600 s ago" in got["note"]


def test_best_other_names_the_book_takes_the_main_line_then_the_best_price():
    quotes = [q("fanduel", 105.5, -110), q("betmgm", 105.5, -105), q("betrivers", 105.5, -112), q("pinnacle", 106.5, +100)]
    got = lp.pick_line(quotes, max_age_s=LIMIT)
    assert got["source"] == "best_other" and got["book"] == "betmgm" and got["line"] == 105.5 and got["price"] == -105


def test_stale_other_books_are_ignored():
    got = lp.pick_line([q("fanduel", 105.5, -110, age=5000), q("betmgm", 105.5, -105, age=20)], max_age_s=LIMIT)
    assert got["book"] == "betmgm"


def test_no_line_only_when_no_book_has_one_and_it_says_which_kind_of_none():
    none = lp.pick_line([], max_age_s=LIMIT)
    assert none["line"] is None and none["book"] is None and "no sportsbook has quoted" in none["why_not"]
    stale = lp.pick_line([q("fanatics", 205.5, -110, age=9000), q("draftkings", 205.5, -110, age=9000)], max_age_s=LIMIT)
    assert stale["line"] is None and "over the limit" in stale["why_not"]


def test_exchanges_are_never_offered():
    got = lp.pick_line([q("kalshi", 205.5, +100), q("polymarket", 205.5, +100)], max_age_s=LIMIT)
    assert got["line"] is None


@pytest.mark.parametrize("segment", ["1h", "h1", "1q", "q3", "p2", "2h"])
def test_a_full_game_quote_never_stands_in_for_a_half_quarter_or_period(segment):
    rows = [q("fanatics", 205.5, -110, segment="full"), q("draftkings", 104.5, -110, segment=segment)]
    chosen = lp.select_quotes(rows, market="totals", segment=segment, side="over")
    assert [r["book"] for r in chosen] == ["draftkings"]
    got = lp.pick_line(chosen, max_age_s=LIMIT)
    assert got["book"] == "draftkings" and got["line"] == 104.5
    assert lp.pick_line(lp.select_quotes(rows, market="totals", segment="full", side="over"), max_age_s=LIMIT)["book"] == "fanatics"


def test_segment_and_book_aliases():
    assert lp.segment_key("1H") == "h1" and lp.segment_key("First Half") == "h1" and lp.segment_key("") == "full" and lp.segment_key("3Q") == "q3"
    assert lp.book_key("Fanatics Sportsbook") == "fanatics" and lp.book_key("DK") == "draftkings"


def test_1h_basketball_case_from_ask_fanatics_missing_dk_present():
    rows = [q("draftkings", 108.5, -115, market="totals", segment="1h"), q("fanduel", 109.5, -110, market="totals", segment="1h"),
            q("fanatics", 217.5, -110, market="totals", segment="full")]
    got = lp.pick_line(lp.select_quotes(rows, market="totals", segment="1H", side="over"), max_age_s=LIMIT)
    assert got["book"] == "draftkings" and got["line"] == 108.5 and got["why_not"] is None


def test_the_helper_holds_no_age_limit_of_its_own():
    text = (ROOT / "syndicate" / "features" / "shared" / "line_pick.py").read_text(encoding="utf-8")
    assert not re.search(r"(MAX|STALE)\w*(AGE|SECONDS)\w*\s*=\s*\d", text)
