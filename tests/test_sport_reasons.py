"""scripts/sport_reasons.py: one plain-words reason per suggested bet from stored, dated facts. Default off; writes only its own file."""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("sport_reasons", Path(__file__).resolve().parents[1] / "scripts" / "sport_reasons.py")
SR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SR)


def _row(**kw):
    base = {"event_id": "e1", "player": "Ann Guard", "team_name": "Boston Celtics", "team": "Boston Celtics", "opponent": "NYK", "market": "player_points", "line": 20.5, "side": "over",
            "suggested": True, "commence_time": "2026-12-31T01:00:00Z", "projected": 22.1, "form_labels": ["2026-12-28", "2026-12-26"],
            "vs_opponent": {"games": 3, "hits": 2, "same_line": True, "results": [{"label": "2026-11-01", "value": 25, "hit": 1}]},
            "check": {"form5": {"games": 5, "hits": 3, "values": []}, "form10": {"games": 10, "hits": 6, "values": []}, "reasons": []}}
    base.update(kw)
    return base


TWO = {"ESPN": {}, "NBA official": {}}


def test_reason_is_built_from_dated_facts_and_price_is_never_in_it():
    r = SR.build_reason(_row(), "nba", "2026-12-30", TWO, None)
    assert r["has_reason"] and "projection is 22.1" in r["reason"].lower() or "our projection is 22.1" in r["reason"] and "3 of the last 5" in r["reason"] and "2 of 3 past games" in r["reason"]
    assert all("as_of" in f for f in r["facts"]) and r["says_nothing_about_price"] is True
    assert "price" not in r["reason"].lower() and "EV" not in r["reason"]


def test_nothing_stored_says_so_and_a_sheet_caution_is_carried_word_for_word():
    bare = _row(projected=None, vs_opponent=None, form_labels=[], check={"form5": {"games": 0}, "form10": {"games": 0}, "reasons": []})
    r = SR.build_reason(bare, "nba", "2026-12-30", TWO, None)
    assert not r["has_reason"] and r["reason"].startswith(SR.NO_REASON) and "projection" in r["not_stored"]
    c = _row(check={"form5": {"games": 5, "hits": 1}, "form10": {"games": 10, "hits": 4}, "reasons": ["Not a bet. Our numbers for this market have been worse than the sportsbooks' this season.", "best price beats the fair by +5.0%"]})
    r2 = SR.build_reason(c, "nhl", "2026-12-30", TWO, None)
    assert r2["caution"] == "Not a bet. Our numbers for this market have been worse than the sportsbooks' this season."
    assert "best price" not in r2["reason"] and "EV" not in r2["reason"]


def test_injury_needs_two_sources():
    both = {"ESPN": {"ann guard": {"status": "Out", "as_of": "2026-12-30"}}, "NBA official": {"ann guard": {"status": "OUT", "as_of": "2026-12-30"}}}
    assert SR.injury_fact("Ann Guard", both)["confirmed"] and SR.injury_fact("Ann Guard", both)["out"]
    one = {"ESPN": {"ann guard": {"status": "Out", "as_of": "2026-12-30"}}, "NBA official": {}}
    f = SR.injury_fact("Ann Guard", one)
    assert not f["confirmed"] and f["text"].startswith("UNCONFIRMED")
    only = {"ESPN": {}}
    f2 = SR.injury_fact("Ann Guard", only)
    assert f2["checked"] is False and "only one injury source" in f2["text"]
    assert SR.injury_fact("Bo Wing", TWO)["listed"] is False


def test_rest_is_worked_out_only_from_stored_dates():
    r = SR.fact_player_rest(_row(form_labels=["2026-12-29"]))
    assert r and r["days"] == 1 and "back-to-back" in r["text"]
    assert SR.fact_player_rest(_row(form_labels=["26-W13", "26-W12"])) is None      # football weeks are not dates
    games = [{"date": "2026-12-29", "home_team": "Boston Celtics", "visitor_team": "X"}, {"date": "2026-12-27", "home_team": "Y", "visitor_team": "Boston Celtics"}]
    t = SR.team_rest("Boston Celtics", "2026-12-30", games)
    assert t["days"] == 1 and t["games_7d"] == 2
    assert SR.team_rest("Nobody", "2026-12-30", games) is None


def _root(tmp_path: Path, rows):
    (tmp_path / "cheatsheets" / "nba").mkdir(parents=True)
    (tmp_path / "cheatsheets" / "nba" / "2026-12-30.json").write_text(json.dumps({"generated_at": "2026-12-30T13:00:00Z", "rows": rows}))
    (tmp_path / "news" / "_state").mkdir(parents=True)
    (tmp_path / "news" / "_state" / "nba_injuries.json").write_text(json.dumps({"1": {"athlete": "Ann Guard", "status": "Out", "source_updated_at": "2026-12-30T10:00Z"}}))
    raw = tmp_path / "nba_source" / "data" / "raw"
    raw.mkdir(parents=True)
    with (raw / "injuries.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["team", "player", "status", "injury", "date", "source"])
        w.writerow(["BOS", "Ann Guard", "OUT", "knee", "2026-12-30", "nba_official"])
    return tmp_path


def test_default_off_then_forced_writes_only_its_own_file(tmp_path):
    root = _root(tmp_path, [_row(), _row(player="Not Suggested", suggested=False)])
    res = SR.run(root, "2026-12-30", ["nba"])
    assert res["written"] is False and not (root / "reports").exists()
    (root / "sport_reasons").mkdir()
    (root / "sport_reasons" / "switch.json").write_text(json.dumps({"on": True}))
    res = SR.run(root, "2026-12-30", ["nba"])
    assert res["written"] is True and res["rows"] == 1
    doc = json.loads((root / "reports" / "sport_reasons" / "sport_reasons_2026-12-30.json").read_text())
    assert doc["rows"][0]["facts"][-1]["out"] is True and "OUT by both" in doc["rows"][0]["reason"]
    assert doc["sports"]["ncaab"]["suggested"] == 0
    assert sorted(p.name for p in root.iterdir()) == ["cheatsheets", "nba_source", "news", "reports", "sport_reasons"]


def test_script_reads_and_never_calls_the_network_or_a_model():
    src = (Path(__file__).resolve().parents[1] / "scripts" / "sport_reasons.py").read_text()
    for bad in ("requests", "urllib", "http.client", "socket", "subprocess", "openai", "anthropic"):
        assert bad not in src


def test_role_and_starter_flag_come_from_stored_files_and_never_from_a_guess():
    rot = {"through": "2026-12-23", "players": {"ann guard": {"name": "Ann Guard", "role": "starter", "avg_min": 34.4, "games": 90}}}
    st = {"ann guard": {"is_starter": True, "prob": "1.0", "team": "BOS", "as_of": "2026-12-30"}}
    f = SR.fact_role("Ann Guard", rot, st)
    assert "Projected to start" in f["text"] and "34 minutes (90 games through 2026-12-23)" in f["text"]
    assert SR.fact_role("Nobody", rot, st) is None
    assert SR.fact_role("Ann Guard", {}, {})is None
    r = SR.build_reason(_row(), "nba", "2026-12-30", TWO, None, rot, st)
    assert r["reason"].startswith("Projected to start")        # role first
    assert r["facts"][0]["kind"] == "role"


def test_board_candidate_joins_a_sheet_row_only_where_the_line_matches():
    cand = {"event_id": "e1", "player_name": "Ann Guard", "market": "player_points", "line": 20.5, "side": "over", "home_team": "Boston Celtics", "away_team": "New York Knicks",
            "commence_time": "2026-12-31T01:00:00Z", "projection": {"projected": 22.1, "model_skill": {"verdict": "model never backtested -- projection is unvalidated"}}}
    st = {"ann guard": {"is_starter": True, "prob": "1.0", "team": "BOS", "as_of": "2026-12-30"}}
    same = SR.candidate_row(cand, st, _row())
    assert same["sheet_match"] == "exact" and same["vs_opponent"] and same["opponent"] == "New York Knicks"
    diff = SR.candidate_row(dict(cand, line=22.5), st, _row())
    assert diff["vs_opponent"] is None and diff["form_labels"] and "player only" in diff["sheet_match"]
    none = SR.candidate_row(cand, st, None)
    assert none["form_labels"] == [] and none["vs_opponent"] is None
    assert none["check"]["reasons"][0].startswith("Not proven yet: Model never backtested")


def test_candidate_file_rows_are_added_and_game_lines_are_counted(tmp_path):
    root = _root(tmp_path, [_row()])
    (root / "layer2" / "order_candidates").mkdir(parents=True)
    cands = {"generated_at": "2026-12-30T19:00:00Z", "rows": [
        {"sport": "nba", "kind": "prop", "suggested": True, "event_id": "e9", "player_name": "Bo Wing", "market": "player_points", "line": 9.5, "side": "under",
         "home_team": "Boston Celtics", "away_team": "New York Knicks", "commence_time": "2026-12-31T01:00:00Z", "projection": {"projected": 8.0}},
        {"sport": "nba", "kind": "game_line", "suggested": True, "event_id": "e9", "market": "total", "line": 220.5, "side": "over"},
        {"sport": "nba", "kind": "prop", "suggested": False, "event_id": "e9", "player_name": "Skip Me", "market": "player_points", "line": 1.5, "side": "over"}]}
    (root / "layer2" / "order_candidates" / "order_candidates_2026-12-30.json").write_text(json.dumps(cands))
    res = SR.run(root, "2026-12-30", ["nba"], force=True)
    doc = json.loads(Path(res["path"]).read_text())
    keys = {r["player"]: r for r in doc["rows"]}
    assert set(keys) == {"Ann Guard", "Bo Wing"} and keys["Bo Wing"]["origins"] == ["board candidate file"] and keys["Bo Wing"]["has_reason"]
    assert doc["sports"]["game_lines"]["suggested"] == 1 and doc["sports"]["game_lines"]["with_reason"] == 0
    assert doc["read_contract"]["fallback"].startswith("no row for the key")


def test_a_bet_against_our_own_projection_is_marked_not_suggested():
    against = SR.build_reason(_row(projected=18.0), "nba", "2026-12-30", TWO, None)       # over 20.5 but we project 18
    assert against["projection_agrees"] is False and "not suggested" in against["not_suggested_reason"]
    ok = SR.build_reason(_row(), "nba", "2026-12-30", TWO, None)
    assert ok["projection_agrees"] is True and ok["not_suggested_reason"] is None
    none = SR.build_reason(_row(projected=None), "nba", "2026-12-30", TWO, None)
    assert none["projection_agrees"] is None and none["not_suggested_reason"] is None


def _log_root(tmp_path: Path, rows):
    p = tmp_path / "nba_source" / "data" / "processed"
    p.mkdir(parents=True, exist_ok=True)
    with (p / "player_game_log_2026.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["game_id", "date", "season", "season_type", "TEAM_ABBREVIATION", "opponent", "home_away", "PLAYER_ID", "PLAYER_NAME", "position", "starter", "MIN", "PTS", "REB", "AST", "FG3M", "STL", "BLK", "TOV", "source"])
        for i, (d, mn, st, pts) in enumerate(rows):
            w.writerow([i, d, 2026, "regular", "BOS", "NYK", "home", 1, "Ann Guard", "G", st, mn, pts, 4, 5, 2, 0, 0, 1, "espn"])
    return tmp_path


def test_game_log_gives_last_five_minutes_form_against_this_line_and_rest(tmp_path):
    rows = [("2026-12-%02d" % d, m, s, pt) for d, m, s, pt in [(29, 32.0, 1, 24.0), (27, 30.0, 1, 18.0), (25, 28.0, 1, 22.0), (23, 0.0, 0, 0.0), (21, 35.0, 1, 30.0), (19, 33.0, 1, 12.0)]]
    root = _log_root(tmp_path, rows)
    logs = SR.read_player_logs(root, "nba")
    assert logs["newest"] == "2026-12-29"
    r = SR.build_reason(_row(), "nba", "2026-12-30", TWO, None, None, {"ann guard": {"is_starter": True, "prob": "1", "team": "BOS", "as_of": "2026-12-30"}}, logs)
    kinds = {f["kind"]: f for f in r["facts"]}
    assert kinds["role"]["last5_minutes"] == [32.0, 30.0, 28.0, 35.0, 33.0]          # the 0-minute game (did not play) is not counted
    assert kinds["form"]["hits5"] == 3 and kinds["form"]["n10"] == 5                    # over 20.5: 24, 22, 30 yes; 18, 12 no
    assert kinds["player_rest"]["days"] == 1
    assert "played 32, 30, 28, 35, 33 minutes in his last 5" in r["reason"]
    assert SR.read_player_logs(tmp_path / "nowhere", "nba") == {}


def test_tidy_per_sport_file_wins_when_it_exists(tmp_path):
    _log_root(tmp_path, [("2026-12-29", 30.0, 1, 10.0)])
    (tmp_path / "player_logs").mkdir()
    with (tmp_path / "player_logs" / "nba_player_games.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["sport", "game_date", "player_key", "player_id", "player_name", "team", "opponent", "home_away", "game_id", "source", "source_asof", "minutes", "pts", "reb", "ast", "threes", "stl", "blk", "tov", "starter"])
        w.writerow(["nba", "2026-12-28", "ann guard", "1", "Ann Guard", "BOS", "NYK", "home", "9", "x", "x", 20, 5, 1, 1, 0, 0, 0, 0, 0])
    logs = SR.read_player_logs(tmp_path, "nba")
    assert logs["source"] == "nba_player_games.csv" and logs["players"]["ann guard"][0]["min"] == 20.0 and logs["players"]["ann guard"][0]["pts"] == 5.0


def test_nhl_tidy_file_joins_abbreviated_names_and_reads_ice_time_and_shots(tmp_path):
    (tmp_path / "player_logs").mkdir()
    with (tmp_path / "player_logs" / "nhl_player_games.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["sport", "game_date", "player_key", "player_id", "player_name", "team", "opponent", "home_away", "game_id", "source", "source_asof", "role", "position", "toi_minutes", "shots", "goals", "assists", "blocked"])
        for i, (d, toi, sh) in enumerate([("2026-12-28", 20.5, 3), ("2026-12-26", 19.0, 1), ("2026-12-22", 21.0, 4), ("2026-12-20", 18.0, 2), ("2026-12-19", 20.0, 3)]):
            w.writerow(["nhl", d, "b marchand", "8473419", "B. Marchand", "BOS", "TOR", "home", str(i), "x", "x", "skater", "L", toi, sh, 0, 1, 0])
    logs = SR.read_player_logs(tmp_path, "nhl")
    row = _row(player="Brad Marchand", market="SOG", line=1.5, side="over", team_name="Boston Bruins", form_labels=[], vs_opponent=None, check={"reasons": []})
    r = SR.build_reason(row, "nhl", "2026-12-30", TWO, None, None, None, logs)
    kinds = {f["kind"]: f for f in r["facts"]}
    assert "minutes of ice time" in kinds["role"]["text"] and "started" not in kinds["role"]["text"]
    assert kinds["form"]["hits5"] == 4 and kinds["form"]["last5_values"] == [3.0, 1.0, 4.0, 2.0, 3.0]
