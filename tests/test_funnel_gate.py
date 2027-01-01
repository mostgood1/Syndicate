from syndicate.features.shared import funnel_gate as fg


def _lifting_reg():
    """The live registry with the NBA line-jump lead switched back on, for the tests of the gate's mechanics."""
    import copy
    reg = copy.deepcopy(fg._registry()); reg["reasons"]["nba_line_jump_under"]["lifts"] = True
    return reg


R = _lifting_reg()


def test_nba_line_jump_under_does_not_lift_a_play_by_default():
    out = fg.stage_for(row(), "nba", [F("line_history", "for")], steady=True)
    assert out["funnel_stage"] == "all" and out["funnel_reason"] is None
    assert any(c["kind"] == "line_history" for c in out["funnel_context"])   # still shown as context


def F(kind, stance, value="v", label=None):
    return {"kind": kind, "stance": stance, "label": label or kind, "value": value}


def row(side="under", market="player_assists", **ck):
    base = {"p_model": 0.62, "p_posterior": 0.60, "price": -130, "book": "draftkings", "reasons": []}
    base.update(ck)
    return {"side": side, "market": market, "check": base, "book_prices": {"draftkings": -130}}


def test_nba_watch_then_opportunity_needs_price_and_grade():
    r = row()
    out = fg.stage_for(r, "nba", [F("line_history", "for")], steady=True, reg=R)
    assert out["funnel_stage"] == "opportunity"       # no forward test has passed, so not Place
    assert "forward test" in out["funnel_blocked"]
    assert fg.stage_for(row(side="over"), "nba", [F("line_history", "for")], steady=True, reg=R)["funnel_stage"] == "all"
    assert fg.stage_for(r, "nba", [F("line_history", "for")], steady=False, reg=R)["funnel_stage"] == "all"
    low = row(p_posterior=0.50)
    o = fg.stage_for(low, "nba", [F("line_history", "for")], steady=True, reg=R)
    assert o["funnel_stage"] == "watch" and "does not clear" in o["funnel_blocked"]
    worse = row(reasons=["Not a bet. Our numbers for this market have been worse than the sportsbooks' this season."])
    assert fg.stage_for(worse, "nba", [F("line_history", "for")], steady=True, reg=R)["funnel_stage"] == "watch"


def test_fanatics_first_then_draftkings():
    r = row(); r["book_prices"] = {"fanatics": -170, "draftkings": -130}
    pc = fg.price_clear(r)
    assert pc["book"] == "fanatics" and pc["clears"] is False           # 0.60 < 0.63


def test_nhl_role_markets_and_nfl_cap():
    r = row(market="POINTS", side="over")
    assert fg.stage_for(r, "nhl", [F("role", "for")])["funnel_stage"] == "opportunity"
    assert fg.stage_for(row(market="SOG", side="over"), "nhl", [F("role", "for")])["funnel_stage"] == "all"
    nfl = fg.stage_for(row(), "nfl", [F("line_history", "for")], steady=True)
    assert nfl["funnel_stage"] == "watch" and nfl["funnel_reason"]["early_lead"] and "early lead" in nfl["funnel_blocked"]


def test_context_keeps_all_facts_with_tracks(monkeypatch):
    out = fg.stage_for(row(), "nba", [F("role", "against"), F("matchup", "neutral")], steady=True)
    kinds = {c["kind"]: c for c in out["funnel_context"]}
    assert kinds["role"]["stance"] == "against" and kinds["role"]["track"]


def test_default_off_touches_nothing(monkeypatch):
    monkeypatch.delenv(fg.ENV_SWITCH, raising=False)
    rows = [row()]
    assert fg.stamp_rows(rows, "nba", lambda r: []) == {} and "funnel_stage" not in rows[0]
    monkeypatch.setenv(fg.ENV_SWITCH, "on")
    monkeypatch.setattr(fg, "_registry", lambda: R)
    assert fg.stamp_rows(rows, "nba", lambda r: [F("line_history", "for")], lambda r: True)["opportunity"] == 1 and rows[0]["funnel_stage"] == "opportunity"


def test_watch_without_our_number_never_reaches_opportunity_and_says_why():
    # a projection exists (mean next to the line) but no probability: the projection has not beaten the book
    r = row(p_model=None); r["projected"] = 35.7; r["line"] = 39.5
    out = fg.stage_for(r, "nba", [F("line_history", "for")], steady=True, reg=R)
    assert out["funnel_stage"] == "watch" and out["funnel_projection"] == {"value": 35.7, "line": 39.5}
    assert out["funnel_number_note"] == "Our projection here hasn't beaten the book, so it doesn't count toward the pick" and out["funnel_blocked"] == out["funnel_number_note"]
    # no projection at all
    out = fg.stage_for(row(p_model=None), "nba", [F("line_history", "for")], steady=True, reg=R)
    assert out["funnel_stage"] == "watch" and out["funnel_number_note"] == "No number from us yet" and "funnel_projection" not in out
    # with our number and a clearing price: Opportunity, no note
    ok = fg.stage_for(row(), "nba", [F("line_history", "for")], steady=True, reg=R)
    assert ok["funnel_stage"] == "opportunity" and "funnel_number_note" not in ok
