from syndicate.features.shared import book_shortlist as bs
from syndicate.features.shared import portfolio_commit as pc


def _eff(book, price):
    prob = 100 / (price + 100) if price > 0 else -price / (-price + 100)
    return prob + (0.05 if book == "kalshi" else 0.0)


def test_default_picks_raw_best_and_fee_net_picks_sportsbook():
    prices = {"kalshi": -105, "draftkings": -108}
    assert bs.best_bettable(prices) == ("kalshi", -105)  # off = unchanged
    ru = {}
    assert bs.best_bettable(prices, effective_prob=_eff, runner_up=ru) == ("draftkings", -108)
    assert ru == {"bookmaker": "kalshi", "price": -105}


def test_fee_net_keeps_exchange_when_it_still_wins():
    prices = {"kalshi": 120, "draftkings": -108}
    assert bs.best_bettable(prices, effective_prob=_eff) == ("kalshi", 120)


def test_fee_failure_falls_back_to_raw():
    def boom(book, price):
        raise ValueError
    assert bs.best_bettable({"kalshi": -105, "draftkings": -108}, effective_prob=boom) == ("kalshi", -105)


def test_missing_fee_gate_helpers(monkeypatch):
    monkeypatch.delenv("SYNDICATE_PORTFOLIO_REQUIRE_NET_OF_FEE", raising=False)
    assert pc._require_net_of_fee() is False
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REQUIRE_NET_OF_FEE", "on")
    assert pc._require_net_of_fee() is True
    assert pc._is_fee_venue_row({"quote": {"bookmaker": "Kalshi"}}) is True
    assert pc._is_fee_venue_row({"quote": {"bookmaker": "draftkings"}}) is False


def test_commit_refuses_exchange_row_without_net_ev_only_when_on(monkeypatch):
    from tests.test_portfolio_commit import _row, _settings

    row = _row(quote={"price": -110, "bookmaker": "kalshi"})
    monkeypatch.delenv("SYNDICATE_PORTFOLIO_REQUIRE_NET_OF_FEE", raising=False)
    off = pc.commit_portfolio([row], selected_date="2026-08-22", settings=_settings())
    assert off["totals"]["positions"] == 1
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_REQUIRE_NET_OF_FEE", "on")
    on = pc.commit_portfolio([row], selected_date="2026-08-22", settings=_settings())
    assert on["totals"]["positions"] == 0
    assert on["refusals"].get("missing_net_of_fee_ev") == 1


def test_board_reachability_off_differs_from_on(monkeypatch):
    from tests.test_layer2_bettable_books_and_labels import _row as board_row
    from syndicate.features.shared.layer2_board import build_layer2_rows

    row = board_row(
        best={"home": {"price": -105, "bookmaker": "kalshi", "age_seconds": 20.0, "books_quoting": 4},
              "away": {"price": -110, "bookmaker": "kalshi", "age_seconds": 20.0, "books_quoting": 4}},
        cells={"kalshi": {"home": {"price": -105}, "away": {"price": -110}},
               "draftkings": {"home": {"price": -108}, "away": {"price": -112}}},
    )

    def home_book():
        out = build_layer2_rows([row])
        return [r["quote"]["bookmaker"] for r in out["opportunities"] if r.get("side") == "home"]

    monkeypatch.delenv("SYNDICATE_BOARD_BEST_PRICE_FEE_NET", raising=False)
    off = home_book()
    monkeypatch.setenv("SYNDICATE_BOARD_BEST_PRICE_FEE_NET", "on")
    on = home_book()
    assert off == ["kalshi"] and on == ["draftkings"], (off, on)
