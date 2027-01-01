"""A message that names BOTH teams of a live college game is about that game, even when a pro team shares a nickname (Hornets, Bulls, Hawks, Eagles, Panthers...); a lone pro nickname still goes to the pro path."""
import json
import re

import pytest

from syndicate.features.scenario import live_nba_talk as NBA
from syndicate.features.scenario import ncaab_talk as NC

NBA_NICKS = sorted({k for k in NBA.NICKS if len(k) > 3})
NFL_NICKS = ["eagles", "panthers", "bears", "lions", "cardinals", "falcons", "rams", "giants", "jets", "dolphins", "packers", "chiefs", "saints", "titans", "texans", "colts", "jaguars",
             "raiders", "browns", "bengals", "seahawks", "vikings", "buccaneers", "steelers", "bills", "broncos", "chargers", "cowboys", "commanders", "patriots", "ravens", "49ers"]
NHL_NICKS = ["ducks", "flames", "bruins", "sabres", "blues", "penguins", "kraken", "wild", "oilers", "capitals", "hurricanes", "lightning", "avalanche", "predators", "senators", "sharks",
             "jets", "coyotes", "canadiens", "blackhawks", "devils", "islanders", "rangers", "flyers", "canucks", "stars"]
ALL = sorted(set(NBA_NICKS + NFL_NICKS + NHL_NICKS))


def college(home_nick, away_nick="Scarlet Knights", home_town="Delaware State", away_town="Rutgers"):
    return {"event_id": "9001", "home": f"{home_town} {home_nick.title()}", "away": f"{away_town} {away_nick}", "state": "in", "final": False, "period": 2, "clock_seconds": 600.0,
            "home_pts": 60, "away_pts": 50}


@pytest.mark.parametrize("nick", ALL)
def test_both_teams_named_beats_any_pro_nickname_and_a_lone_nickname_does_not(nick):
    g = college(nick)
    text = f"what about this game {g['home']} {g['away']}"
    assert NC.both_named(text, [g]) == [g]
    assert NC.both_named(f"what about {nick}", [g]) == []                      # a lone nickname names no college game
    if " " not in nick:                                                            # (a two-word nickname makes its first word look like a town in this synthetic name)
        assert NC.both_named(f"what about the {nick} and the knights", [g]) == []   # a nickname plus another team's nickname is not both teams
    assert NC.both_named(f"{nick} {g['away']}", [g]) == [g]                       # nickname beside a firmly named other team


def test_the_exact_failing_message_goes_to_the_college_game_not_the_nba_one(tmp_path, monkeypatch):
    from syndicate.app import app
    from syndicate.blueprints import scenario as S
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    sc = tmp_path / "scenario"
    sc.mkdir()
    model = json.load(open("syndicate/features/scenario/ncaab_totals_model_v1.json"))
    (sc / "ncaab_totals_model.json").write_text(json.dumps(model))
    g = college("Hornets")
    g.pop("event_id")
    g["updated"] = "2099-01-01T00:00:00+00:00"
    (sc / "live_box_ncaab.json").write_text(json.dumps({"updated": "2099-01-01T00:00:00+00:00", "games": {"9001": g}}))
    (sc / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {}}))
    (sc / "ask_ncaab.json").write_text('{"on": true}')
    (sc / "ask_talk.json").write_text('{"on": true}')
    from syndicate.features.scenario import live_nba_sources as NS
    monkeypatch.setattr(NS, "live_events", lambda: [{"event_id": "nba1", "home": "Orlando Magic", "away": "Charlotte Hornets", "commence": "2026-12-29T23:00:00+00:00"}])
    monkeypatch.setattr(S, "_nfl_box_games", lambda: [{"event_id": "nfl1", "home": "Philadelphia Eagles", "away": "Carolina Panthers", "state": "in", "final": False, "players": []}])
    c = app.test_client()
    r = c.post("/api/ask/talk", json={"text": "what about this game Delaware State Hornets Rutgers Scarlet Knights"}).get_json()
    t = " ".join(b.get("text", "") for b in r.get("blocks", []))
    assert r["state"]["sport"] == "ncaab_live" and "Delaware State Hornets" in t and "Magic" not in t
    assert S._is_nba_message("what about the Hornets", None) is True               # the plain pro question still routes to the NBA path
    assert S._college_game_named("what about the Hornets", None) is False
    # NFL nicknames in both college team names while an NFL game with those nicknames is live
    g2 = {"event_id": "9002", "home": "Georgia Southern Eagles", "away": "Pitt Panthers", "state": "in", "final": False, "period": 2, "clock_seconds": 600.0, "home_pts": 60, "away_pts": 50, "updated": "2099-01-01T00:00:00+00:00"}
    g2.pop("event_id")
    (sc / "live_box_ncaab.json").write_text(json.dumps({"updated": "2099-01-01T00:00:00+00:00", "games": {"9002": g2}}))
    r = c.post("/api/ask/talk", json={"text": "what about this game Georgia Southern Eagles Pitt Panthers"}).get_json()
    assert r["state"]["sport"] == "ncaab_live"
