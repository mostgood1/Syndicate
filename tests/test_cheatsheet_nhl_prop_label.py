from syndicate.features.shared import cheat_sheets as cs


def _row(sport="nhl", market="SOG"):
    return {"sport": sport, "market": market, "side": "over", "line": 2.5,
            "quote": {"price": -120, "fair_probability": 0.5, "bookmaker": "dk"},
            "projection": {"model_prob_over": 0.6, "model_skill": {"status": "unmeasured"}}}


def _reasons(**kw):
    return cs.price_check(_row(**kw), [1, 2, 3, 4, 5]).reasons


def test_off_when_key_absent(monkeypatch):
    monkeypatch.delenv(cs.NHL_PROP_LABEL_ENV, raising=False)
    r = _reasons()
    assert cs.NCAAF_PROP_TRUST_NOTE not in r
    assert "model skill not yet measured in this market" in r


def test_on_labels_the_three_losing_markets_first(monkeypatch):
    monkeypatch.setenv(cs.NHL_PROP_LABEL_ENV, "on")
    for m in ("SOG", "ASSISTS", "SAVES"):
        r = _reasons(market=m)
        assert r[0] == cs.NCAAF_PROP_TRUST_NOTE
        assert "model skill not yet measured in this market" not in r


def test_points_goals_other_sports_untouched(monkeypatch):
    monkeypatch.setenv(cs.NHL_PROP_LABEL_ENV, "on")
    assert cs.NCAAF_PROP_TRUST_NOTE not in _reasons(market="POINTS")
    assert cs.NCAAF_PROP_TRUST_NOTE not in _reasons(market="GOALS")
    assert cs.NCAAF_PROP_TRUST_NOTE not in _reasons(sport="nba", market="SOG")


def test_label_changes_no_number(monkeypatch):
    monkeypatch.delenv(cs.NHL_PROP_LABEL_ENV, raising=False)
    off = cs.price_check(_row(), [1, 2, 3, 4, 5])
    monkeypatch.setenv(cs.NHL_PROP_LABEL_ENV, "on")
    on = cs.price_check(_row(), [1, 2, 3, 4, 5])
    for f in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
        assert getattr(on, f) == getattr(off, f)
