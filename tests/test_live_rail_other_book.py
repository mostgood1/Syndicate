from syndicate.features.shared.live_rail_rows import best_other_price, trim_row


def test_best_other_skips_primary_books_and_exchanges():
    assert best_other_price({"fanatics": 120, "draftkings": 115, "kalshi": 200, "fanduel": -110, "betmgm": -105}) == ("BetMGM", -105)
    assert best_other_price({"draftkings": 100}) is None
    assert best_other_price({"fanduel": 105, "betrivers": 110})[1] == 110


def test_trim_row_carries_other_book_only_when_prices_exist():
    row = trim_row({"quote": {"book_prices": {"draftkings": None, "caesars": -108}}})
    assert row["quote"]["draftkings_price"] is None and row["quote"]["other_price"] == -108
    assert "other_price" not in trim_row({"quote": {"book_prices": {"fanatics": -110}}})["quote"]
    assert "other_price" not in trim_row({"quote": {}})["quote"]
