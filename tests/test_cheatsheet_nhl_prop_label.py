from syndicate.features.shared import cheat_sheets as cs


def _row(sport="nhl", market="SOG"):
    return {"sport": sport, "market": market, "side": "over", "line": 2.5,
            "quote": {"price": -120, "fair_probability": 0.5, "bookmaker": "dk"},
            "projection": {"model_prob_over": 0.6, "model_skill": {"status": "unmeasured"}}}


def _reasons(**kw):
    return cs.price_check(_row(**kw), [1, 2, 3, 4, 5]).reasons


def test_off_key_disables(monkeypatch):
    monkeypatch.setenv(cs.NHL_PROP_LABEL_ENV, "off")
    r = _reasons()
    assert cs.NHL_PROP_TRUST_NOTE not in r
    assert "model skill not yet measured in this market" in r


def test_on_by_default_held_markets_say_not_a_bet(monkeypatch):
    monkeypatch.delenv(cs.NHL_PROP_LABEL_ENV, raising=False)
    for m in ("SOG", "POINTS", "SAVES"):
        r = _reasons(market=m)
        assert r[0] == cs.NHL_PROP_TRUST_NOTE and "sportsbooks" in r[0]
        assert "model skill not yet measured in this market" not in r


def test_assists_goals_say_not_proven_yet(monkeypatch):
    monkeypatch.delenv(cs.NHL_PROP_LABEL_ENV, raising=False)
    for m in ("ASSISTS", "GOALS"):
        assert _reasons(market=m)[0] == cs.NHL_PROP_UNPROVEN_NOTE


def test_other_sports_and_markets_untouched(monkeypatch):
    monkeypatch.delenv(cs.NHL_PROP_LABEL_ENV, raising=False)
    r = _reasons(sport="nba", market="SOG")
    assert cs.NHL_PROP_TRUST_NOTE not in r and cs.NHL_PROP_UNPROVEN_NOTE not in r
    assert cs.NHL_PROP_TRUST_NOTE not in _reasons(market="totals")


def test_label_changes_no_number(monkeypatch):
    monkeypatch.setenv(cs.NHL_PROP_LABEL_ENV, "off")
    off = cs.price_check(_row(), [1, 2, 3, 4, 5])
    monkeypatch.delenv(cs.NHL_PROP_LABEL_ENV, raising=False)
    on = cs.price_check(_row(), [1, 2, 3, 4, 5])
    for f in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
        assert getattr(on, f) == getattr(off, f)
