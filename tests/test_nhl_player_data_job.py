"""NHL player-data daily job: age alarm by default, rebuild only behind the env switch (plan row 17, 2026-12-14)."""
from __future__ import annotations

import datetime as dt
import os

from scripts import nhl_player_data_job as j

NOW = dt.datetime(2027, 1, 20, 11, 12, tzinfo=dt.timezone.utc)


def _touch(path, age_days):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    t = NOW.timestamp() - age_days * 86400
    os.utime(path, (t, t))


def _fill(root, subcommand, age_days):
    for path, _limit in j.expected_artifacts(root, subcommand, NOW.date()):
        _touch(path, age_days)


def _env(root, **extra):
    return {"SYNDICATE_NHL_SOURCE_ROOT": str(root), **extra}


def test_game_logs_alarm_fires_on_old_artifact(tmp_path, monkeypatch, capsys):
    _fill(tmp_path, "game-logs", 1)
    stats = tmp_path / "source_artifacts" / "data" / "raw" / "player_game_stats.csv"
    _touch(stats, 5)
    monkeypatch.setattr(j, "run_script", lambda *a, **k: (_ for _ in ()).throw(AssertionError("built")))
    assert j.main(["game-logs"], now=NOW, env=_env(tmp_path)) == j.AGE_STALE_RC
    assert "STALE" in capsys.readouterr().out


def test_missing_artifact_is_stale(tmp_path):
    assert j.main(["boxscore-pbp"], now=NOW, env=_env(tmp_path)) == j.AGE_STALE_RC


def test_quiet_on_fresh(tmp_path, capsys):
    for sub in ("game-logs", "boxscore-pbp"):
        _fill(tmp_path, sub, 1)
        assert j.main([sub], now=NOW, env=_env(tmp_path)) == 0
    assert "STALE" not in capsys.readouterr().out


def test_off_season_exits_zero_without_check(tmp_path):
    july = NOW.replace(month=7)
    assert j.main(["game-logs"], now=july, env=_env(tmp_path)) == 0


def test_switch_off_never_calls_builders(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(j, "run_script", lambda argv, env: calls.append(argv) or 0)
    for value in (None, "0", "off", ""):
        extra = {} if value is None else {j.DAILY_ENV: value}
        j.main(["boxscore-pbp"], now=NOW, env=_env(tmp_path, **extra))
    assert calls == []


def test_switch_on_calls_builders_then_checks_age(tmp_path, monkeypatch):
    calls = []
    envs = []

    def fake(argv, env):
        calls.append(argv[0])
        envs.append(env)
        return 0

    monkeypatch.setattr(j, "run_script", fake)
    # builders are faked, so nothing refreshes the files: stale artifacts still alarm after the build
    assert j.main(["boxscore-pbp"], now=NOW, env=_env(tmp_path, **{j.DAILY_ENV: "1"})) == j.AGE_STALE_RC
    assert calls == []  # boxscore-pbp is an alarm only: nothing to build
    calls.clear()
    _fill(tmp_path, "game-logs", 1)
    assert j.main(["game-logs"], now=NOW, env=_env(tmp_path, **{j.DAILY_ENV: "true"})) == 0
    assert calls == ["scripts/build_nhl_player_game_logs.py"]


def test_builder_failure_returns_its_rc(tmp_path, monkeypatch):
    monkeypatch.setattr(j, "run_script", lambda argv, env: 3)
    assert j.main(["game-logs"], now=NOW, env=_env(tmp_path, **{j.DAILY_ENV: "1"})) == 3


def test_closed_season_logs_only_need_to_exist(tmp_path):
    _fill(tmp_path, "game-logs", 1)
    raw = tmp_path / "source_artifacts" / "data" / "raw"
    for f in raw.glob("player_game_log_*.csv"):
        _touch(f, 67)
    assert j.main(["game-logs"], now=NOW, env=_env(tmp_path)) == 0
    (raw / "player_game_log_20242025.csv").unlink()
    assert j.main(["game-logs"], now=NOW, env=_env(tmp_path)) == j.AGE_STALE_RC
    _touch(raw / "player_game_log_20242025.csv", 67)
    _touch(raw / "player_game_log_20262027.csv", 5)  # current season, 3-day limit
    assert j.main(["game-logs"], now=NOW, env=_env(tmp_path)) == j.AGE_STALE_RC


def test_boxscore_pbp_checks_the_season_files_the_sim_reads(tmp_path):
    names = {p.name for p, _ in j.expected_artifacts(tmp_path, "boxscore-pbp", NOW.date())}
    assert {"player_rates_2026-2027.csv", "team_rates_2026-2027.csv", "team_special_teams_2026-2027.csv"} <= names
    assert not any(n.endswith("_latest.csv") for n in names)  # last season's frozen base is never age-checked
