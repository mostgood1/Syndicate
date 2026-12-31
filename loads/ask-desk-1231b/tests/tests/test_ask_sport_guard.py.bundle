"""A question about one sport never gets another sport's ticket (2026-12-28: 'build me a 3 leg parlay for Cavaliers at Celtics' got the Lions-Giants NFL ticket)."""
import json

import pytest

from syndicate.features.scenario import sport_guard as SG

SAMPLES = {
    "nba": ["build me a 3 leg parlay for Cavaliers at Celtics", "Warriors Suns tonight", "NBA parlay", "cavs celtics over"],
    "college basketball": ["college basketball parlay for Kentucky", "ncaab ticket tonight", "March Madness bracket parlay"],
    "women's college basketball": ["women's college basketball parlay", "wncaab Duke Syracuse"],
    "wnba": ["wnba 3 leg parlay"],
    "mlb": ["mlb parlay tonight", "baseball ticket"],
    "nhl": ["nhl parlay", "hockey ticket for tonight"],
    "soccer": ["premier league parlay", "soccer 3 leg ticket", "mls ticket"],
    "college football": ["college football bowl parlay", "ncaaf ticket"],
}


@pytest.mark.parametrize("sport,text", [(s, t) for s, ts in SAMPLES.items() for t in ts])
def test_other_sport_questions_are_never_nfl(sport, text):
    assert SG.other_sport(text, {}) not in (None, "nfl"), text


@pytest.mark.parametrize("text", ["build me a parlay", "give me a same game parlay", "Lions Giants 3 leg parlay", "NFL parlay for the Lions", "football ticket tonight", "Gibbs 20+ carries and Skattebo 2+ catches"])
def test_nfl_questions_are_not_taken_for_another_sport(text):
    named = SG.names_nfl(text) or "gibbs" in text.lower()
    assert SG.other_sport(text, {}, nfl_named=named) is None, text


def test_college_team_names_from_todays_games_are_read():
    names = {"college basketball": ["Gardner-Webb Runnin' Bulldogs", "Kentucky Wildcats"]}
    assert SG.other_sport("parlay for Kentucky tonight", names) == "college basketball"
    assert SG.other_sport("parlay for Kentucky tonight", {}) is None                   # only today's file knows the name: no guess without it


def test_the_route_answers_a_basketball_question_with_a_plain_no_never_an_nfl_ticket(monkeypatch, tmp_path):
    from syndicate.app import app
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "ask_talk.json").write_text(json.dumps({"on": True}))
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.blueprints import scenario as S
    monkeypatch.setattr(S, "_candidates", lambda sport: [{"sport": "nfl", "family": "game", "market": "totals", "event_id": "E1", "matchup": "NYG @ DET", "commence_time": "2099-01-01T00:00:00Z",
                                                          "side": "over", "line": 48.5, "p_market": 0.5, "books": 3}])
    c = app.test_client()
    for text in ("build me a 3 leg parlay for Cavaliers at Celtics", "Pelicans at Raptors", "mlb parlay"):
        r = c.post("/api/ask/talk", json={"text": text, "state": None, "dry": True}).get_json()
        kinds = [b["type"] for b in r["blocks"]]
        assert "legs" not in kinds and "pick" not in kinds, (text, kinds)
        assert "can only build NFL tickets" in " ".join(b.get("text", "") for b in r["blocks"]), text
