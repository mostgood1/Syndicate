"""SYNDICATE_KALSHI_COLLEGE_EITHER_ORDER (absent = off): college basketball blobs may be written home-first."""
from syndicate.features.shared import kalshi_catalogue as cat
from syndicate.features.shared.kalshi_catalogue import match_event_blob

NAMES = {"HOU": "Houston", "ALA": "Alabama", "PUR": "Purdue", "WIS": "Wisconsin"}
# ESPN: Alabama AT Houston. Kalshi wrote KXNCAAMBGAME-26DEC08HOUALA (Houston first).
GAME = {"away_team": "Alabama Crimson Tide", "home_team": "Houston Cougars", "event_id": "espn:401906764"}


def test_off_by_absence_reversed_blob_does_not_match(monkeypatch):
    monkeypatch.delenv(cat.COLLEGE_EITHER_ORDER_ENV, raising=False)
    assert cat._candidate_blobs(GAME, "ncaab") == [(GAME["away_team"], GAME["home_team"])]
    assert match_event_blob("HOUALA", [GAME], sport="ncaab", code_names=NAMES)["status"] == "no_match"


def test_on_reversed_blob_matches_and_away_first_still_does(monkeypatch):
    monkeypatch.setenv(cat.COLLEGE_EITHER_ORDER_ENV, "on")
    for sport in ("ncaab", "wncaab"):
        assert match_event_blob("HOUALA", [GAME], sport=sport, code_names=NAMES)["status"] == "ok"
        assert match_event_blob("ALAHOU", [GAME], sport=sport, code_names=NAMES)["status"] == "ok"


def test_on_does_not_reach_other_sports(monkeypatch):
    monkeypatch.setenv(cat.COLLEGE_EITHER_ORDER_ENV, "on")
    assert cat._candidate_blobs(GAME, "nba") == [(GAME["away_team"], GAME["home_team"])]


def test_on_two_games_that_fit_still_refuse(monkeypatch):
    monkeypatch.setenv(cat.COLLEGE_EITHER_ORDER_ENV, "on")
    rematch = {"away_team": "Houston Cougars", "home_team": "Alabama Crimson Tide", "event_id": "espn:2"}
    assert match_event_blob("HOUALA", [GAME, rematch], sport="ncaab", code_names=NAMES)["status"] == "ambiguous"
