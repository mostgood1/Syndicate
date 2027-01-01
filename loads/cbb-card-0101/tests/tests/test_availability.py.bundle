"""One shared 'who is out' reader: one shape for every sport, honest about its source and age."""
from __future__ import annotations

import csv
import json
import os
import time

from syndicate.features.scenario import availability as AV

NOW = time.time()


def _touch(p, age_s=60):
    t = NOW - age_s
    os.utime(p, (t, t))


def test_nba_news_feed_is_one_source_never_confirmed_and_out_players_first(tmp_path):
    d = tmp_path / "news" / "_state"; d.mkdir(parents=True)
    f = d / "nba_injuries.json"
    f.write_text(json.dumps({"1": {"athlete": "B Player", "team": "Atlanta Hawks", "status": "Day-To-Day", "detail_type": "Knee", "source_updated_at": "2026-12-31T22:31Z", "return_date": "2027-01-02"},
                             "2": {"athlete": "A Player", "team": "Atlanta Hawks", "status": "Out", "detail_type": "Foot", "source_updated_at": "2026-12-28T23:11Z"},
                             "3": {"athlete": "Z Other", "team": "Boston Celtics", "status": "Out", "detail_type": "Toe", "source_updated_at": "2026-12-28T23:11Z"}}), encoding="utf-8")
    _touch(f)
    r = AV.for_game(tmp_path, "nba", {"home": "Atlanta Hawks", "away": "Celtics"}, NOW)
    assert r["available"] and [p["name"] for p in r["teams"]["home"]["players"]] == ["A Player", "B Player"]
    assert all(not p["confirmed"] and p["confirmation"] == "one source, not confirmed" for t in r["teams"].values() for p in t["players"])
    assert [p["name"] for p in r["teams"]["away"]["players"]] == ["Z Other"] and r["footer"] == AV.FOOTER
    assert "Atlanta Hawks: A Player (?) out, Foot, one source, not confirmed" in "\n".join(AV.lines(r))


def test_an_old_feed_or_a_sport_without_one_is_not_available(tmp_path):
    d = tmp_path / "news" / "_state"; d.mkdir(parents=True)
    f = d / "nhl_injuries.json"; f.write_text("{}", encoding="utf-8"); _touch(f, age_s=4 * 3600)
    assert AV.for_game(tmp_path, "nhl", {"home": "A", "away": "B"}, NOW)["available"] is False
    for s in ("ncaab", "wncaab", "soccer", "mlb"):
        assert AV.for_game(tmp_path, s, {"home": "A", "away": "B"}, NOW)["available"] is False
    assert AV.lines(AV.for_game(tmp_path, "ncaab", {}, NOW)) == []


def test_official_football_report_counts_as_confirmed_and_says_when_the_final_is_still_to_come(tmp_path):
    (tmp_path / "scenario").mkdir()
    f = tmp_path / "scenario" / "cfb_availability_latest.csv"
    cols = ["game", "team", "player", "position", "status", "report_time_utc", "source_url", "note", "source", "entered_at"]
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cols); w.writeheader()
        w.writerow({"game": "BYU @ Georgia", "team": "BYU", "player": "Bodie Schoonover", "position": "DE", "status": "out", "report_time_utc": "2027-01-01T01:10:00Z", "note": "Thursday evening report; final report still to come", "source": "official_report"})
        w.writerow({"game": "Iowa @ Notre Dame", "team": "Iowa", "player": "Someone", "position": "WR", "status": "out", "report_time_utc": "2027-01-01T01:10:00Z", "note": "Final report", "source": "official_report"})
    _touch(f)
    r = AV.for_game(tmp_path, "ncaaf", {"home": "Georgia Bulldogs", "away": "BYU Cougars"}, NOW)
    p = r["teams"]["away"]["players"][0]
    assert r["available"] and p["confirmed"] and p["source"] == "official report" and p["status"] == "Out"
    assert r["teams"]["away"]["note"] == "Report of Thu Dec 31, 7:10 PM CT. Final report still to come." and r["teams"]["home"]["none_listed"]
    r2 = AV.for_game(tmp_path, "ncaaf", {"home": "Notre Dame Fighting Irish", "away": "Iowa Hawkeyes"}, NOW)
    assert r2["teams"]["away"]["note"] == "Report of Thu Dec 31, 7:10 PM CT."
    miss = AV.for_game(tmp_path, "ncaaf", {"home": "Wake Forest", "away": "Texas"}, NOW)
    assert miss["available"] is False and "not been read yet" in miss["reason"]


def test_the_team_note_line_reads_as_a_sentence_with_a_colon(tmp_path):
    av = {"available": True, "footer": AV.FOOTER, "read_age_minutes": 5, "teams": {"away": {"name": "Texas", "players": [{"name": "A", "pos": "OL", "status": "Out", "detail": None, "confirmation": "official report"}], "note": "Final report still to come."}, "home": {"name": "Wake Forest", "players": [], "note": None}}}
    assert "Texas: Final report still to come." in AV.lines(av)


def test_a_card_says_how_old_the_report_is_and_a_dead_copy_is_not_shown_as_current(tmp_path):
    (tmp_path / "scenario").mkdir()
    f = tmp_path / "scenario" / "cfb_availability_latest.csv"
    f.write_text("game,team,player,position,status,report_time_utc,source_url,note,source,entered_at\nBYU @ Georgia,BYU,P One,DE,out,2027-01-01T01:10:00Z,,Final report,official_report,\n", encoding="utf-8")
    _touch(f, age_s=90 * 60)
    r = AV.for_game(tmp_path, "ncaaf", {"home": "Georgia", "away": "BYU"}, NOW)
    t = "\n".join(AV.lines(r))
    assert "Read 90 minutes ago." in t and "may be out of date" in t
    _touch(f, age_s=7 * 3600)
    r = AV.for_game(tmp_path, "ncaaf", {"home": "Georgia", "away": "BYU"}, NOW)
    assert r["available"] is False and AV.lines(r) == []


def test_nfl_reads_the_status_file_by_abbreviation_from_the_boards_full_names_and_adds_weather(tmp_path):
    (tmp_path / "scenario").mkdir()
    f = tmp_path / "scenario" / "nfl_status.json"
    built = time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(NOW - 600))
    f.write_text(json.dumps({"built": built, "abbr_map": {"WSH": "WAS"}, "games": {"WSH @ JAX": {"weather": {"status": "unavailable"}, "teams": {
        "WSH": {"injuries": [{"name": "A B", "pos": "S", "status": "Out", "confirmed": True, "injury": "Hamstring", "inactive": False, "as_of": built, "nflverse": "Out", "espn": "Out"}]}, "JAX": {"injuries": []}}}}}), encoding="utf-8")
    r = AV.for_game(tmp_path, "nfl", {"home": "Jacksonville Jaguars", "away": "Washington Commanders"}, NOW)
    assert r["available"] and r["teams"]["away"]["players"][0]["confirmed"] is True and r["teams"]["home"]["none_listed"]
    assert "Washington Commanders: A B (S) out, Hamstring, confirmed by two sources" in "\n".join(AV.lines(r))
