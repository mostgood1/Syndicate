"""NBA and NHL pregame cards lead with our number, then the books', the gap, and (NHL) say when the win chance is blended toward the market."""
from __future__ import annotations

import json
import time

from syndicate.features.scenario import slate as SL

NOW = time.time()


def _board(root, sport, games):
    (root / "scenario").mkdir(parents=True, exist_ok=True)
    (root / "scenario" / f"slate_board_{sport}.json").write_text(json.dumps({"updated": "2027-01-01T20:00:00+00:00", "sport": sport, "games": games}), encoding="utf-8")


def _game(gid, home, away, start, **mk):
    seen = "2027-01-01T20:00:00+00:00"
    m = {"spread": [{"book": "fanatics", "home_line": 8.5, "home_price": -110, "away_price": -110, "seen": seen}], "total": [{"book": "fanatics", "line": 224.0, "over": -110, "under": -110, "seen": seen}], "ml": []}
    m.update(mk)
    return {"id": gid, "league": "nba", "start": start, "state": "pre", "home": home, "away": away, "markets": m, "books": ["fanatics"]}


def test_nba_card_leads_with_our_number_from_the_game_cards_file_then_the_gap(tmp_path):
    day = time.strftime("%Y-%m-%d", time.gmtime(NOW))
    start = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(NOW + 3600))
    d = tmp_path / "nba_source" / "data" / "processed"; d.mkdir(parents=True)
    (d / f"game_cards_{day}.csv").write_text("date,game_id,home_team,visitor_team,pred_margin,pred_total\n%s,9001,Utah Jazz,Boston Celtics,-11.17,227.67\n" % day, encoding="utf-8")
    _board(tmp_path, "nba", [_game("9001", "Utah Jazz", "Boston Celtics", start), _game("9002", "Denver Nuggets", "Phoenix Suns", start)])
    c = SL.board_card("nba", tmp_path, "9001", NOW)
    secs = c["our_number"]["sections"]
    assert [s["h"] for s in secs][:3] == ["Our number", "The books' number", "The gap"]
    t = "\n".join(x for s in secs for x in s["lines"])
    assert "Utah Jazz 108.2, Boston Celtics 119.4. Boston Celtics by 11.2, total 227.7." in t and "Total: we are 3.7 points higher than the book." in t and "Margin: we have Boston Celtics by 11.2; the book has Boston Celtics by 8.5." in t
    none = SL.board_card("nba", tmp_path, "9002", NOW)["our_number"]
    assert none["available"] is False and "not in yet" in none["sections"][0]["lines"][0]


def test_nhl_card_says_the_win_chance_is_blended_toward_the_market(tmp_path):
    day = time.strftime("%Y-%m-%d", time.gmtime(NOW))
    start = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(NOW + 3600))
    d = tmp_path / "nhl_source" / "data" / "processed"; d.mkdir(parents=True)
    (d / f"predictions_{day}.csv").write_text("home,away,proj_home_goals,proj_away_goals,p_home_ml,anchor_weight,anchor_state,date\nPittsburgh Penguins,Minnesota Wild,2.7,3.4,0.396,0.35,anchored,%s\n" % day, encoding="utf-8")
    g = _game("77", "Pittsburgh Penguins", "Minnesota Wild", start, ml=[{"book": "fanatics", "home": 190, "away": -235, "seen": "2027-01-01T20:00:00+00:00"}])
    g["league"] = "nhl"
    _board(tmp_path, "nhl", [g])
    t = "\n".join(x for s in SL.board_card("nhl", tmp_path, "77", NOW)["our_number"]["sections"] for x in s["lines"])
    assert "Pittsburgh Penguins 2.7, Minnesota Wild 3.4. Minnesota Wild by 0.7, total 6.1." in t
    assert "Win chance: Pittsburgh Penguins 39.6%." in t and "blended 35% of the way toward the market's price" in t and "Win chance: we have Pittsburgh Penguins" in t


def test_hockey_gap_has_no_margin_line_and_the_written_time_is_the_files_own_time(tmp_path):
    import os
    day = time.strftime("%Y-%m-%d", time.gmtime(NOW))
    start = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(NOW + 3600))
    d = tmp_path / "nhl_source" / "data" / "processed"; d.mkdir(parents=True)
    f = d / f"predictions_{day}.csv"
    f.write_text("home,away,proj_home_goals,proj_away_goals,p_home_ml,anchor_weight,anchor_state,date\nPittsburgh Penguins,Minnesota Wild,2.7,3.4,0.396,0.35,anchored,%s\n" % day, encoding="utf-8")
    old = NOW - 3 * 3600
    os.utime(f, (old, old))
    g = _game("77", "Pittsburgh Penguins", "Minnesota Wild", start)
    g["league"] = "nhl"
    _board(tmp_path, "nhl", [g])
    c = SL.board_card("nhl", tmp_path, "77", NOW)
    t = "\n".join(x for s in c["our_number"]["sections"] for x in s["lines"])
    assert "Margin:" not in t and "Total: we are" in t
    assert "last written" in t and "Made " not in t
    assert c["our_number"]["made_at"].startswith(time.strftime("%Y-%m-%dT%H:", time.gmtime(old)))
    assert c["season_record"]["lines"] == ["We do not have a graded NHL record for this yet."]


def test_no_number_and_no_lines_says_neither_is_in_yet(tmp_path):
    start = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(NOW + 86400))
    g = _game("55", "Charlotte Hornets", "Cleveland Cavaliers", start, spread=[], total=[], ml=[])
    _board(tmp_path, "nba", [g, _game("56", "Denver Nuggets", "Phoenix Suns", start)])
    bare = SL.board_card("nba", tmp_path, "55", NOW)["our_number"]["sections"][0]["lines"][0]
    assert "neither are the books' lines" in bare and "shown below" not in bare
    assert "shown below" in SL.board_card("nba", tmp_path, "56", NOW)["our_number"]["sections"][0]["lines"][0]


def test_a_write_time_in_the_future_is_never_shown(tmp_path):
    import os
    day = time.strftime("%Y-%m-%d", time.gmtime(NOW))
    start = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(NOW + 3600))
    d = tmp_path / "nhl_source" / "data" / "processed"; d.mkdir(parents=True)
    f = d / f"predictions_{day}.csv"
    f.write_text("home,away,proj_home_goals,proj_away_goals,p_home_ml,anchor_weight,anchor_state,date\nPittsburgh Penguins,Minnesota Wild,2.7,3.4,0.396,0.35,anchored,%s\n" % day, encoding="utf-8")
    os.utime(f, (NOW + 7200, NOW + 7200))
    g = _game("77", "Pittsburgh Penguins", "Minnesota Wild", start)
    g["league"] = "nhl"
    _board(tmp_path, "nhl", [g])
    t = "\n".join(x for s in SL.board_card("nhl", tmp_path, "77", NOW)["our_number"]["sections"] for x in s["lines"])
    assert "last written" not in t and "Our projected score" in t
