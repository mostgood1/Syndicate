from syndicate.features.shared import cheat_sheets as cs


def _check():
    return {"price": -110, "book": "fanduel", "p_market": 0.5, "p_model": 0.58, "ev_market": -2.0, "ev_model": 10.0,
            "verdict": "neutral", "reasons": ["model 58% vs market 50% (above)"]}


def test_on_by_default_for_full_game_nhl_lines(monkeypatch):
    monkeypatch.delenv(cs.NHL_GAME_LINE_LABEL_ENV, raising=False)
    for m in ("h2h", "spreads", "totals"):
        out = cs.nhl_game_line_label("nhl", m, _check())
        assert out["reasons"][0] == cs.NHL_GAME_LINE_UNPROVEN_NOTE
        assert out["reasons"][0].startswith("Not proven yet.")  # the sheet's chip keys on this prefix


def test_changes_no_number_and_is_idempotent(monkeypatch):
    monkeypatch.delenv(cs.NHL_GAME_LINE_LABEL_ENV, raising=False)
    base = _check()
    once = cs.nhl_game_line_label("nhl", "h2h", base)
    for k in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
        assert once[k] == base[k]
    assert cs.nhl_game_line_label("nhl", "h2h", once) == once
    assert once["reasons"].count(cs.NHL_GAME_LINE_UNPROVEN_NOTE) == 1


def test_off_key_restores(monkeypatch):
    base = _check()
    for off in ("off", "0", "false", "no"):
        monkeypatch.setenv(cs.NHL_GAME_LINE_LABEL_ENV, off)
        assert cs.nhl_game_line_label("nhl", "h2h", base) == base


def test_other_sports_and_period_markets_untouched(monkeypatch):
    monkeypatch.delenv(cs.NHL_GAME_LINE_LABEL_ENV, raising=False)
    for sport, m in (("nfl", "totals"), ("nba", "h2h"), ("nhl", "totals_p1"), ("nhl", "h2h_p2"), ("nhl", "player_sog")):
        assert cs.nhl_game_line_label(sport, m, _check()) == _check()
