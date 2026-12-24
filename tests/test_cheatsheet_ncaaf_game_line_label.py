from syndicate.features.shared import cheat_sheets as cs


def _check():
    return {"price": -110, "book": "betmgm", "p_market": 0.5, "p_model": 0.71, "ev_market": -3.7, "ev_model": 36.4,
            "verdict": "neutral", "reasons": ["model 71% vs market 50% (above)"]}


def test_on_by_default_for_ncaaf_full_game_lines(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_GAME_LINE_LABEL_ENV, raising=False)
    for m in ("spreads", "h2h", "totals"):
        out = cs.ncaaf_game_line_label("ncaaf", m, _check())
        assert out["reasons"][0] == cs.NCAAF_GAME_LINE_TRUST_NOTE
        assert out["reasons"][0].startswith("Not a bet.")  # the sheet's chip keys on this prefix


def test_changes_no_number_and_off_key_restores(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_GAME_LINE_LABEL_ENV, raising=False)
    base = _check()
    on = cs.ncaaf_game_line_label("ncaaf", "totals", base)
    for k in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
        assert on[k] == base[k]
    monkeypatch.setenv(cs.NCAAF_GAME_LINE_LABEL_ENV, "off")
    assert cs.ncaaf_game_line_label("ncaaf", "totals", base) == base


def test_other_sports_and_markets_untouched(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_GAME_LINE_LABEL_ENV, raising=False)
    for sport, m in (("nfl", "totals"), ("ncaab", "spreads"), ("ncaaf", "totals_h1"), ("ncaaf", "player_props")):
        assert cs.ncaaf_game_line_label(sport, m, _check()) == _check()


def test_idempotent_and_applied_at_read_time(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_GAME_LINE_LABEL_ENV, raising=False)
    once = cs.ncaaf_game_line_label("ncaaf", "h2h", _check())
    assert cs.ncaaf_game_line_label("ncaaf", "h2h", once)["reasons"].count(cs.NCAAF_GAME_LINE_TRUST_NOTE) == 1
    sheet = {"sport": "ncaaf", "date": "2026-12-24", "rows": [], "games": [],
             "game_lines": [{"event_id": "e", "market": "totals", "side": "over", "line": 51.5, "check": _check()}]}
    lines = cs.page_payload([sheet])["ncaaf"]["game_lines"]
    assert lines[0]["check"]["reasons"][0] == cs.NCAAF_GAME_LINE_TRUST_NOTE
