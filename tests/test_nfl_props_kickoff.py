"""Lane nfl-props-kickoff: started games' in-play CSV lines never reach the pregame prop path (switch on)."""
from datetime import datetime, timezone

import pytest

from syndicate.features.nfl import props as P

NOW = datetime(2026, 12, 13, 19, 0, tzinfo=timezone.utc)


def _row(player, game_time, line="50.5", over="-110", under="-110", book="dk"):
    return {"player": player, "team": "", "market": "Receiving Yards", "line": line, "over_price": over,
            "under_price": under, "book": book, "event": "", "game_time": game_time,
            "home_team": "Philadelphia Eagles", "away_team": "Indianapolis Colts", "is_ladder": "False"}


ROWS = (
    _row("Started Guy", "2026-12-13T18:00:00Z"),
    _row("Later Guy", "2026-12-13T21:25:00Z"),
    _row("No Kickoff Guy", ""),
)


@pytest.fixture
def raw(monkeypatch):
    monkeypatch.setattr(P, "_nfl_raw_player_props", lambda season, week: ROWS)


def test_switch_is_absent_means_off():
    assert P.drop_started_enabled({}) is False
    assert P.drop_started_enabled({P.DROP_STARTED_ENV: "0"}) is False
    assert P.drop_started_enabled({P.DROP_STARTED_ENV: "on"}) is True


def test_kickoff_parse():
    assert P.prop_kickoff_utc({"game_time": "2026-12-13T18:00:00Z"}) == datetime(2026, 12, 13, 18, tzinfo=timezone.utc)
    assert P.prop_kickoff_utc({"game_time": "garbage"}) is None
    assert P.prop_kickoff_utc({}) is None


def test_off_is_unchanged(raw, monkeypatch):
    monkeypatch.delenv(P.DROP_STARTED_ENV, raising=False)
    players = {r["player"] for r in P._best_price_player_props(2026, 14, now=NOW)}
    assert players == {"Started Guy", "Later Guy", "No Kickoff Guy"}


def test_on_drops_started_and_unknown(raw, monkeypatch, capsys):
    monkeypatch.setenv(P.DROP_STARTED_ENV, "1")
    players = {r["player"] for r in P._best_price_player_props(2026, 14, now=NOW)}
    assert players == {"Later Guy"}
    assert "NFL_PROPS_DROP_STARTED season=2026 week=14 kept=1 started=1 no_kickoff=1" in capsys.readouterr().out


def test_reachability_off_differs_from_on(raw, monkeypatch):
    monkeypatch.delenv(P.DROP_STARTED_ENV, raising=False)
    off = P._best_price_player_props(2026, 14, now=NOW)
    monkeypatch.setenv(P.DROP_STARTED_ENV, "1")
    on = P._best_price_player_props(2026, 14, now=NOW)
    assert len(off) != len(on)


def test_on_odds_rows_carry_commence_time(raw, monkeypatch):
    monkeypatch.setenv(P.DROP_STARTED_ENV, "1")
    monkeypatch.setattr(P, "_week_prop_rows", lambda season, week, now=None: [ROWS[1]])
    odds_rows, _ = P.nfl_props_rows_for_week(2026, 14, use_artifact=False)
    assert odds_rows, "the quoted line must produce odds rows even when the player cannot be resolved"
    assert {r.get("commence_time") for r in odds_rows} == {"2026-12-13T21:25:00Z"}


def test_off_odds_rows_have_no_commence_time(raw, monkeypatch):
    monkeypatch.delenv(P.DROP_STARTED_ENV, raising=False)
    odds_rows, _ = P.nfl_props_rows_for_week(2026, 14, use_artifact=False)
    assert odds_rows and all("commence_time" not in r for r in odds_rows)


def test_backtest_quote_loader_drops_in_play_snapshots(tmp_path):
    import json
    import importlib.util
    spec = importlib.util.spec_from_file_location("bt_nfl", "scripts/backtest_nfl_lines_props.py")
    bt = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bt)
    d = tmp_path / "tracking" / "book_quotes"
    d.mkdir(parents=True)
    base = {"kind": "prop", "segment": "full", "home_team": "Philadelphia Eagles", "away_team": "Indianapolis Colts",
            "commence_time": "2026-12-13T18:00:00Z", "bookmaker": "dk", "market": "Receiving Yards",
            "player_name": "Later Guy", "line": 50.5, "selection": "Over", "price": -110}
    rows = [dict(base, snapshot_ts="2026-12-13T17:50:00Z"), dict(base, snapshot_ts="2026-12-13T19:30:00Z", line=30.5)]
    (d / "2026_wk14.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    quotes, src = bt.load_quotes(tmp_path, [2026])
    assert [q["line"] for q in quotes] == [50.5]
    assert src["dropped_after_kickoff"] == 1
