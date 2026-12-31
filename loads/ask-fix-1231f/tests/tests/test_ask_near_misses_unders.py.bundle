"""The closest-props list also shows unders (with our number, the book's, the football reason and what past weeks at real DraftKings lines showed), but an under never opens a ticket."""
from syndicate.features.scenario import ticket_talk as TT

GAME = {"home": "Detroit Lions", "away": "New York Giants", "home_abbr": "DET", "away_abbr": "NYG", "event_id": "e"}


def _offers():
    out = []
    for name, team, stat, line in (("Over One", "DET", "rec", 4.5), ("Over Two", "NYG", "rec", 2.5), ("Under Close", "DET", "rec", 4.5), ("Under Far", "NYG", "car", 20.5), ("Under Low", "NYG", "rec", 6.5)):
        for side in ("over", "under"):
            out.append({"kind": "player", "player": name, "team": team, "stat": stat, "line": line, "side": side, "pos": "WR", "p_market": 0.5, "prices": {"draftkings": -110}})
    return out


def _chance(leg, offers):
    table = {("Over One", "over"): (0.40, 0.45), ("Over Two", "over"): (0.50, 0.50), ("Under Close", "under"): (0.60, 0.57), ("Under Far", "under"): (0.76, 0.54), ("Under Low", "under"): (0.45, 0.50)}
    ours, mkt = table.get((leg["player"], leg["side"]), (0.30, 0.50))
    return {"p_ours": ours, "p_market": mkt, "detail": {"recent_n": 5, "recent_side_hit": 3, "pre": 4.0}, "strength": "x", "why": None}


def test_unders_are_listed_with_numbers_football_reason_and_the_past_weeks_reading(monkeypatch):
    monkeypatch.setattr(TT, "leg_chance", _chance)
    monkeypatch.setattr(TT, "follows", lambda leg, game, story: f"football for {leg['player']}")
    rows = TT.near_misses(GAME, _offers(), "draftkings", story={})
    unders = [r for r in rows if r["leg"]["side"] == "under"]
    overs = [r for r in rows if r["leg"]["side"] == "over"]
    assert len(overs) <= 3 and 1 <= len(unders) <= 2
    by = {r["leg"]["player"]: r for r in unders}
    assert "Under Close" in by and "do not open a ticket yet" in by["Under Close"]["why"] and "hit 54% when we said 60%" in by["Under Close"]["why"]
    assert "Under Far" in by and "too far apart" in by["Under Far"]["why"] and "hit 53% when we said 69%" in by["Under Far"]["why"] and "the book was closer" in by["Under Far"]["why"]
    assert by["Under Far"]["p_ours"] == 0.76 and by["Under Far"]["p_market"] == 0.54 and by["Under Far"]["football"] == "football for Under Far"


def test_an_under_never_opens_a_ticket(monkeypatch):
    monkeypatch.setattr(TT, "leg_chance", _chance)
    legs = TT.opening_legs(GAME, _offers(), "draftkings")
    assert all(l["side"] == "over" for l in legs)


def test_matchup_wording_says_plainly_what_the_defense_is_and_which_way_it_cuts():
    game = {"home": "Detroit Lions", "away": "New York Giants", "home_abbr": "DET", "away_abbr": "NYG"}
    import syndicate.features.scenario.ticket_talk as T
    tf = {"teams": {"NYG": {"off": {"pass_att": 30, "pass_ypa": 7.1, "rush_att": 27, "rush_ypc": 4.0, "pts": 22}, "def_allowed": {"pass_ypa": 8.2, "rush_ypc": 4.3, "pts": 24}, "rank_def_allowed": {"pass_ypa": 28, "rush_ypc": 20}},
                   "DET": {"off": {"pass_att": 31, "pass_ypa": 8.8, "rush_att": 31, "rush_ypc": 4.7, "pts": 28}, "def_allowed": {"pass_ypa": 6.2, "rush_ypc": 3.9, "pts": 20}, "rank_def_allowed": {"pass_ypa": 3, "rush_ypc": 12}}}}
    import pytest
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(T, "team_form", lambda: tf)
        leg = {"kind": "player", "player": "X", "team": "NYG", "stat": "rec", "side": "over", "line": 4.5}
        assert "a tough defense, which works against the over (against the leg)" in T.follows(leg, game, {})
        assert "a tough defense, which helps the under (for the leg)" in T.follows({**leg, "side": "under"}, game, {})
        leg2 = {**leg, "team": "DET"}
        assert "a weak defense, which helps the over (for the leg)" in T.follows(leg2, game, {}) or "an average defense" in T.follows(leg2, game, {})
        tf["teams"]["NYG"]["rank_def_allowed"]["pass_ypa"] = 28
        assert "a weak defense, which helps the over (for the leg)" in T.follows({**leg, "team": "DET"}, game, {})
        assert "a weak defense, which works against the under (against the leg)" in T.follows({**leg, "team": "DET", "side": "under"}, game, {})
        assert "soft matchup" not in T.follows(leg, game, {}) and "tough matchup" not in T.follows(leg, game, {})


def test_calibration_is_off_by_default_and_pulls_toward_half_when_on(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNDICATE_ASK_CALIBRATE", raising=False)
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    assert TT.calibrate_enabled() is False
    pl = {"name": "Jameson Williams", "pos": "WR", "pre": {"rec": 4.5}, "last": {"rec": [5, 4, 6, 3, 4, 5]}}
    off = TT.matched_chance(pl, "rec", "over", 3.5)
    assert off is not None and off["p_raw"] is None
    monkeypatch.setenv("SYNDICATE_ASK_CALIBRATE", "1")
    on = TT.matched_chance(pl, "rec", "over", 3.5)
    assert on["p_raw"] == off["p"] and 0.5 < on["p"] < off["p"]
    under = TT.matched_chance(pl, "rec", "under", 3.5)
    assert abs(under["p"] + on["p"] - 1) < 1e-9                       # an over and its under still add to one
    assert abs(TT.calibrated(0.5) - 0.5) < 1e-12 and TT.calibrated(0.9) < 0.9 and TT.calibrated(0.1) > 0.1
