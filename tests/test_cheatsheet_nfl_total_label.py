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
    for sport, m in (("ncaaf", "totals"), ("nfl", "spreads_h1"), ("nfl", "player_props"), ("nba", "totals"), ("nba", "spreads")):
        assert cs.nfl_total_label(sport, m, _check()) == _check()


def test_idempotent_and_applied_at_read_time(monkeypatch):
    monkeypatch.delenv(cs.NFL_TOTAL_LABEL_ENV, raising=False)
    once = cs.nfl_total_label("nfl", "totals", _check())
    assert cs.nfl_total_label("nfl", "totals", once)["reasons"].count(cs.NFL_TOTAL_TRUST_NOTE) == 1
    sheet = {"sport": "nfl", "date": "2026-12-24", "rows": [], "games": [],
             "game_lines": [{"event_id": "e", "market": "totals", "side": "over", "line": 36.5, "check": _check()},
                            {"event_id": "e", "market": "spreads", "side": "home", "line": 7.0, "check": _check()}]}
    lines = cs.page_payload([sheet])["nfl"]["game_lines"]
    assert lines[0]["check"]["reasons"][0] == cs.NFL_TOTAL_TRUST_NOTE
    assert lines[1]["check"]["reasons"][0] == cs.NFL_LINE_UNPROVEN_NOTE


def test_spreads_and_moneylines_are_not_proven_yet(monkeypatch):
    monkeypatch.delenv(cs.NFL_TOTAL_LABEL_ENV, raising=False)
    for m in ("spreads", "h2h"):
        out = cs.nfl_total_label("nfl", m, _check())
        assert out["reasons"][0] == cs.NFL_LINE_UNPROVEN_NOTE and out["reasons"][0].startswith("Not proven yet.")
        assert cs.nfl_total_label("nfl", m, out) == out
        assert out["verdict"] == "neutral" and out["p_model"] == 0.71
