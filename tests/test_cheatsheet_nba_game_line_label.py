from syndicate.features.shared import cheat_sheets as cs


def _check():
    return {"price": -110, "book": "fanduel", "p_market": 0.5, "p_model": 0.58, "ev_market": -2.0, "ev_model": 10.0,
            "verdict": "neutral", "reasons": ["model 58% vs market 50% (above)"]}


def test_on_by_default_for_full_game_nba_lines_and_changes_no_number(monkeypatch):
    monkeypatch.delenv(cs.NBA_GAME_LINE_LABEL_ENV, raising=False)
    base = _check()
    for m in ("h2h", "spreads", "totals"):
        out = cs.nba_game_line_label("nba", m, base)
        assert out["reasons"][0] == cs.NBA_GAME_LINE_UNPROVEN_NOTE and out["reasons"][0].startswith("Not proven yet.")
        for k in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
            assert out[k] == base[k]
        assert cs.nba_game_line_label("nba", m, out) == out  # idempotent: build and read time


def test_off_key_and_other_sports_and_props_untouched(monkeypatch):
    base = _check()
    for off in ("off", "0", "false", "no"):
        monkeypatch.setenv(cs.NBA_GAME_LINE_LABEL_ENV, off)
        assert cs.nba_game_line_label("nba", "h2h", base) == base
    monkeypatch.delenv(cs.NBA_GAME_LINE_LABEL_ENV, raising=False)
    for sport, m in (("nhl", "h2h"), ("nfl", "totals"), ("nba", "player_points"), ("nba", "totals_q1")):
        assert cs.nba_game_line_label(sport, m, base) == base


def test_cards_flag_default_on_and_off_key(monkeypatch):
    from syndicate.blueprints import nba

    monkeypatch.delenv(nba.NBA_GAME_LINE_UNPROVEN_ENV, raising=False)
    assert nba.nba_game_line_unproven_enabled()
    monkeypatch.setenv(nba.NBA_GAME_LINE_UNPROVEN_ENV, "off")
    assert not nba.nba_game_line_unproven_enabled()


def test_live_prior_served_flag_default_off(monkeypatch):
    from syndicate.blueprints import nba

    monkeypatch.delenv(nba.NBA_LIVE_PRIOR_SERVED_ENV, raising=False)
    assert not nba.nba_live_prior_served_enabled()
    monkeypatch.setenv(nba.NBA_LIVE_PRIOR_SERVED_ENV, "1")
    assert nba.nba_live_prior_served_enabled()
