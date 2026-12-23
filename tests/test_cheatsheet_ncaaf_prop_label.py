from syndicate.features.shared import cheat_sheets as cs


def _row(sport="ncaaf", market="Rushing Yards"):
    return {"sport": sport, "market": market, "side": "over", "line": 16.5,
            "quote": {"price": -120, "fair_probability": 0.5, "bookmaker": "dk"},
            "projection": {"model_prob_over": 0.79, "model_skill": {"status": "unmeasured"}}}


def test_label_on_by_default_for_the_three_held_markets(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_PROP_LABEL_ENV, raising=False)
    for m in ("Rushing Yards", "Receiving Yards", "Receptions"):
        check = cs.price_check(_row(market=m), [1, 2, 3, 4, 5])
        assert cs.NCAAF_PROP_TRUST_NOTE in check.reasons
        assert "model skill not yet measured in this market" not in check.reasons
        assert check.reasons[0] == cs.NCAAF_PROP_TRUST_NOTE
        assert check.reasons[0].startswith("Not a bet. Our numbers for this market have been worse than the books' this season.")


def test_off_key_restores_the_old_note_and_changes_no_number(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_PROP_LABEL_ENV, raising=False)
    on = cs.price_check(_row(), [1, 2, 3, 4, 5])
    monkeypatch.setenv(cs.NCAAF_PROP_LABEL_ENV, "off")
    off = cs.price_check(_row(), [1, 2, 3, 4, 5])
    assert "model skill not yet measured in this market" in off.reasons
    for f in ("p_model", "p_market", "ev_model", "ev_market", "verdict", "price"):
        assert getattr(on, f) == getattr(off, f)


def test_other_sports_and_unheld_markets_untouched(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_PROP_LABEL_ENV, raising=False)
    assert cs.NCAAF_PROP_TRUST_NOTE not in cs.price_check(_row(sport="nfl"), [1, 2, 3, 4, 5]).reasons
    assert cs.NCAAF_PROP_TRUST_NOTE not in cs.price_check(_row(market="Passing Yards"), [1, 2, 3, 4, 5]).reasons


def test_sport_is_read_from_the_projection_when_the_row_has_none(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_PROP_LABEL_ENV, raising=False)
    row = _row(sport="")
    row.pop("sport")
    row["projection"]["basis"] = "ncaaf_prop_model_probability"
    assert cs.NCAAF_PROP_TRUST_NOTE in cs.price_check(row, [1, 2, 3, 4, 5]).reasons


def test_every_live_market_spelling_is_matched():
    # the five market strings the live NCAAF sheet rows carry (12-18..12-23): only these three are held
    live = {"Receptions", "Passing TDs", "Receiving Yards", "Rushing Yards", "Passing Yards", "Passing Attempts"}
    held = {m for m in live if m.strip().casefold() in cs.NCAAF_UNTRUSTED_PROP_MARKETS}
    assert held == {"Receptions", "Receiving Yards", "Rushing Yards"}


def test_ncaaf_receiving_yards_gets_the_note_but_passing_yards_and_nfl_do_not(monkeypatch):
    monkeypatch.delenv(cs.NCAAF_PROP_LABEL_ENV, raising=False)
    got = lambda **kw: cs.NCAAF_PROP_TRUST_NOTE in cs.price_check(_row(**kw), [1, 2, 3, 4, 5]).reasons
    assert got(sport="ncaaf", market="Receiving Yards")
    assert not got(sport="ncaaf", market="Passing Yards")
    assert not got(sport="nfl", market="Receiving Yards")


def test_table_verdict_cells_dim_a_held_row_like_the_cards():
    from pathlib import Path
    html = (Path(cs.__file__).resolve().parents[2] / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    cell = '<td><span class="chip ${c.verdict}${dimVerdict(c) ? " muted" : ""}">'
    assert html.count(cell) == 2          # the lines table and the Every prop table
    assert 'td .chip { white-space: nowrap; }' in html


def test_table_chips_are_compact_so_the_widest_label_fits_at_1024():
    from pathlib import Path
    html = (Path(cs.__file__).resolve().parents[2] / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    assert ".tbl td .chip { font-size: 11px; letter-spacing: .03em; padding: 3px 5px; margin-right: 0; }" in html
