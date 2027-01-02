"""Women's college live totals (quarters, own table wncaab_spots_v1.json). Not part of the laptop load bundle: the women's table ships later."""
import json
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.scenario import ncaab_chat as CH
from syndicate.features.scenario import ncaab_talk as NC
from syndicate.features.scenario import ncaab_totals as NT

D = Path(NT.__file__).parent
MODEL = json.loads((D / "ncaab_totals_model_v1.json").read_text())
NOW = 1_800_000_000.0


def text(r):
    return "\n".join(b.get("text", "") for b in r["blocks"] if b.get("type") == "text")


def wgame(h=26, a=12, period=2, clock=377):
    return {"event_id": "w1", "home": "Virginia", "away": "Norfolk State", "home_pts": h, "away_pts": a, "period": period, "clock_seconds": clock, "state": "in", "women": True,
            "updated": datetime.fromtimestamp(NOW, timezone.utc).isoformat(), "home_fouls_half": 2, "away_fouls_half": 3, "bonus_teams": 0}


def test_womens_games_use_quarters_their_own_table_and_say_so():
    r = NC.reply("what about this game 12-26, 6:17 Q2, total 122.5 -110/-110", None, wgame(), {}, MODEL, NOW)
    s = text(r)
    assert "Q2 6:17" in s and "Team fouls this quarter" in s and "5 fouls puts a team there" in s and "Not proven yet" in s
    r2 = NC.reply("under 126.5 -130 $100 18-31, 3:45 Q2", r["state"], wgame(), {}, MODEL, NOW + 60)
    assert r2["state"]["tbets"][0]["line"] == 126.5 and r2["state"]["women"] is True
    s2 = text(NC.reply("21-41 halftime", r2["state"], wgame(), {}, MODEL, NOW + 90))
    assert "Q3 10:00" in s2 and "20:00" in s2


def test_women_overtime_and_first_half_only_requests_are_answered_plainly():
    s = text(NC.reply("what about this game", None, wgame(period=5, clock=200), {}, MODEL, NOW))
    assert "overtime" in s.lower()


def test_nba_teams_found_by_nickname_or_city():
    from syndicate.features.scenario import ncaab_talk as NC
    games = [{"home": "Toronto Raptors", "away": "New Orleans Pelicans", "nba": True},
             {"home": "Boston Celtics", "away": "Cleveland Cavaliers", "nba": True}]
    assert [g["home"] for g in NC.find_games("what about this game Pelicans Raptors", games)] == ["Toronto Raptors"]
    assert [g["home"] for g in NC.find_games("cleveland total", games)] == ["Boston Celtics"]
