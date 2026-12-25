import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

from syndicate.features.scenario import scouting as S


def test_nba_notes_read_todays_file_only(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setenv("SYNDICATE_SCOUTING_NOTES", "on")
    (tmp_path / "scenario").mkdir()
    today = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")
    note = {"id": "n1", "type": "nba_injury_news", "headline": "X is out", "claim": None, "why": "w", "record": "not graded yet"}
    f = tmp_path / "scenario" / "scouting_nba.json"
    f.write_text(json.dumps({"date": today, "games": {"E1": {"notes": [note] * 7}}}))
    S._NBA_CACHE.clear()
    b = S.build({"sport": "nba", "event_id": "E1"})
    assert len(b["notes"]) == 5 and b["notes"][0]["record"] == "not graded yet"
    assert S.build({"sport": "nba", "event_id": "E2"})["notes"] == []
    f.write_text(json.dumps({"date": "2020-01-01", "games": {"E1": {"notes": [note]}}}))
    S._NBA_CACHE.clear()
    assert S.build({"sport": "nba", "event_id": "E1"})["notes"] == []        # a stale file is never shown


def test_builder_injury_and_coaching_notes(tmp_path):
    import scripts.build_scenario_scouting_nba as B
    d = tmp_path / "news" / "nba" / "injuries"; d.mkdir(parents=True)
    rows = [{"athlete": "A One", "captured_at": "2026-12-25T01:00:00Z", "event": "new", "status": "Out", "detail_type": "Foot", "team": "New York Knicks",
             "source_updated_at": "2026-12-25T00:50Z", "comment": "c"},
            {"athlete": "B Two", "captured_at": "2026-12-25T01:00:00Z", "event": "new", "status": "Day-To-Day", "team": "New York Knicks"},
            {"athlete": "B Two", "captured_at": "2026-12-25T02:00:00Z", "event": "cleared", "team": "New York Knicks"}]
    (d / "2026-12-25.jsonl").write_text("\n".join(json.dumps(r) for r in rows))
    inj, meta = B.injuries_for(tmp_path, "2026-12-25")
    assert [r["athlete"] for r in inj["New York Knicks"]] == ["A One"]            # cleared later: dropped
    coach = pd.DataFrame({"team": ["NYK", "BOS", "MIA", "ATL"], "season": "2026_27", "date": "2026-12-23", "n_prior_games": 30,
                          "prior_starter_share_close": [0.9, 0.7, 0.72, 0.71], "prior_starter_share_in_blowout": 0.4,
                          "prior_rotation_len_10min": 9.0, "prior_top_player_min": 35.0})
    n = B.coaching_note(coach, "NYK", "New York Knicks")
    assert n and n["record"] == "not graded yet" and "90%" in n["headline"]
    assert B.coaching_note(coach, "BOS", "Boston Celtics") is None                 # within one standard deviation: not a note


def test_status_is_rebuilt_from_every_day_in_order_and_a_stale_log_is_said_so(tmp_path):
    import scripts.build_scenario_scouting_nba as B
    d = tmp_path / "news" / "nba" / "injuries"; d.mkdir(parents=True)
    old = {"athlete": "Star Out", "captured_at": "2026-12-15T10:00:00Z", "event": "new", "status": "Out", "team": "Utah Jazz", "source_updated_at": "2026-12-15T09:00Z"}
    (d / "2026-12-15.jsonl").write_text(json.dumps(old))
    dtd = {"athlete": "Old Dtd", "captured_at": "2026-10-01T10:00:00Z", "event": "new", "status": "Day-To-Day", "team": "Utah Jazz", "source_updated_at": "2026-10-01T09:00Z"}
    (d / "2026-10-01.jsonl").write_text(json.dumps(dtd))
    (d / "2026-12-25.jsonl").write_text(json.dumps({"athlete": "Other", "captured_at": "2026-12-25T10:00:00Z", "event": "new", "status": "Out", "team": "Utah Jazz"}))
    inj, meta = B.injuries_for(tmp_path, "2026-12-25")
    assert {r["athlete"] for r in inj["Utah Jazz"]} == {"Star Out", "Other"}       # out since 12-15 still counts; a 3-month-old day-to-day does not
    assert B.log_is_fresh(meta, datetime.fromisoformat("2026-12-25T12:00:00+00:00"))
    assert not B.log_is_fresh(meta, datetime.fromisoformat("2026-12-30T12:00:00+00:00"))
    assert not B.log_is_fresh({"files": 0, "last_capture": ""})
