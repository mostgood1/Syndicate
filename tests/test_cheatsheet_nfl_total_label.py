from syndicate.features.shared import cheat_sheets as cs


def _check():
    return {"price": -108, "book": "betmgm", "p_market": 0.5, "p_model": 0.71, "ev_market": -3.7, "ev_model": 36.4,
            "verdict": "neutral", "reasons": ["model 71% vs market 50% (above)"]}


def test_on_by_default_for_nfl_totals_and_segments(monkeypatch):
    monkeypatch.delenv(cs.NFL_TOTAL_LABEL_ENV, raising=False)
    for m in ("totals", "totals_h1", "Totals"):
        out = cs.nfl_total_label("nfl", m, _check())
        assert out["reasons"][0] == cs.NFL_TOTAL_TRUST_NOTE
        assert out["reasons"][0].startswith("Not a bet.")  # the sheet's chip keys on this prefix


def test_changes_no_number_and_off_key_restores(monkeypatch):
    monkeypatch.delenv(cs.NFL_TOTAL_LABEL_ENV, raising=False)
    base = _check()
    on = cs.nfl_total_label("nfl", "totals", base)
    for k in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
        assert on[k] == base[k]
    monkeypatch.setenv(cs.NFL_TOTAL_LABEL_ENV, "off")
    assert cs.nfl_total_label("nfl", "totals", base) == base


def test_other_sports_and_markets_untouched(monkeypatch):
    monkeypatch.delenv(cs.NFL_TOTAL_LABEL_ENV, raising=False)
    for sport, m in (("ncaaf", "totals"), ("nfl", "spreads"), ("nfl", "h2h"), ("nba", "totals")):
        assert cs.nfl_total_label(sport, m, _check()) == _check()
