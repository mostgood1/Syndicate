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
