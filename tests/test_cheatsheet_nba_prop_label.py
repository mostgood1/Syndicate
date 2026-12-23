from syndicate.features.shared import cheat_sheets as cs

NOTE = "model skill not yet measured in this market"


def _row(sport="nba", market="player_points"):
    return {"sport": sport, "market": market, "side": "over", "line": 24.5,
            "quote": {"price": -110, "fair_probability": 0.5, "bookmaker": "dk"},
            "projection": {"model_prob_over": 0.55, "model_skill": {"status": "unmeasured"}}}


def _reasons(**kw):
    return cs.price_check(_row(**kw), [1, 2, 3, 4, 5]).reasons


def test_on_by_default_every_graded_market_says_not_proven_yet(monkeypatch):
    monkeypatch.delenv(cs.NBA_PROP_LABEL_ENV, raising=False)
    for m in ("player_points", "player_rebounds", "player_assists", "player_threes", "player_points_rebounds",
              "player_points_assists", "player_rebounds_assists", "player_points_rebounds_assists",
              "Points + Rebounds + Assists", "Threes"):
        r = _reasons(market=m)
        assert r[0] == cs.NBA_PROP_UNPROVEN_NOTE, m
        assert NOTE not in r


def test_no_market_is_held_as_not_a_bet_yet(monkeypatch):
    monkeypatch.delenv(cs.NBA_PROP_LABEL_ENV, raising=False)
    assert not cs.NBA_UNTRUSTED_PROP_MARKETS
    assert cs.NBA_PROP_TRUST_NOTE not in _reasons()


def test_off_key_restores_the_old_note_and_changes_no_number(monkeypatch):
    monkeypatch.delenv(cs.NBA_PROP_LABEL_ENV, raising=False)
    on = cs.price_check(_row(), [1, 2, 3, 4, 5])
    monkeypatch.setenv(cs.NBA_PROP_LABEL_ENV, "off")
    off = cs.price_check(_row(), [1, 2, 3, 4, 5])
    assert NOTE in off.reasons and cs.NBA_PROP_UNPROVEN_NOTE not in off.reasons
    for f in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
        assert getattr(on, f) == getattr(off, f)


def test_other_sports_and_unmeasured_markets_untouched(monkeypatch):
    monkeypatch.delenv(cs.NBA_PROP_LABEL_ENV, raising=False)
    assert cs.NBA_PROP_UNPROVEN_NOTE not in _reasons(sport="nhl", market="player_points")
    for m in ("player_steals", "player_blocks", "player_double_double"):
        assert cs.NBA_PROP_UNPROVEN_NOTE not in _reasons(market=m)


def test_props_page_card_carries_the_same_label(monkeypatch):
    from syndicate.features.nba import props as page
    monkeypatch.delenv(cs.NBA_PROP_LABEL_ENV, raising=False)
    summary = {"data": [{"player": "A B", "top_play": {"market": "pr", "side": "OVER", "line": 20.5, "ev_pct": 4.0}},
                        {"player": "C D", "top_play": {"market": "stl", "side": "OVER", "line": 1.5, "ev_pct": 4.0}}]}
    cards = page._cards_from_summary(summary)
    assert cs.NBA_PROP_UNPROVEN_NOTE in cards[0]["list_items"]
    assert {"label": "Our grade", "value": cs.NBA_PROP_UNPROVEN_NOTE} in cards[0]["metrics"]
    assert all("Our grade" != m["label"] for m in cards[1]["metrics"])
    monkeypatch.setenv(cs.NBA_PROP_LABEL_ENV, "off")
    assert all("Our grade" != m["label"] for m in page._cards_from_summary(summary)[0]["metrics"])
