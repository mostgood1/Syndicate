"""College period totals serve the market when listed (`SYNDICATE_COLLEGE_PERIOD_TOTALS_MARKET_LEAGUES`)."""
from __future__ import annotations

from syndicate.features.shared import college_game_projections as cgp

ENV = cgp.PERIOD_TOTALS_MARKET_ENV
ROW = {"sides": ["over", "under"], "consensus": {"over": -110, "under": -110}}


def test_off_is_today(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    prob, meta = cgp._served(0.6, ROW, "totals", league="ncaab", game_date="2026-12-10", segment="h2")
    assert prob == 0.6 and meta["book_blend"] == "not applied: totals served raw"


def test_reachability_off_differs_from_on(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    off = cgp._served(0.6, ROW, "totals", league="ncaab", game_date="2026-12-10", segment="h2")[0]
    monkeypatch.setenv(ENV, "ncaab")
    on = cgp._served(0.6, ROW, "totals", league="ncaab", game_date="2026-12-10", segment="h2")[0]
    assert off != on and abs(on - 0.5) < 1e-9


def test_listed_league_period_total_serves_fair(monkeypatch):
    monkeypatch.setenv(ENV, "ncaab, wncaab")
    for seg in ("h1", "h2", "q3"):
        prob, meta = cgp._served(0.7, ROW, "totals", league="wncaab", game_date="2026-12-10", segment=seg)
        assert abs(prob - 0.5) < 1e-9 and meta["book_blend"] == "period_totals_market" and meta["p_model_raw"] == 0.7


def test_unlisted_league_or_no_two_sided_price_or_other_markets_untouched(monkeypatch):
    monkeypatch.setenv(ENV, "ncaab")
    assert cgp._served(0.7, ROW, "totals", league="wncaab", game_date="2026-12-10", segment="h2")[0] == 0.7
    assert cgp._served(0.7, {}, "totals", league="ncaab", game_date="2026-12-10", segment="h2")[0] == 0.7
    assert cgp._served(0.7, ROW, "team_totals", league="ncaab", game_date="2026-12-10", segment="h2")[0] == 0.7


def test_full_game_totals_keep_the_816_path(monkeypatch):
    monkeypatch.setenv(ENV, "ncaab")
    meta = cgp._served(0.7, ROW, "totals", league="ncaab", game_date="2026-12-10", segment="full")[1]
    assert meta["book_blend"] != "period_totals_market"
