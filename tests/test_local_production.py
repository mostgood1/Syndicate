"""scripts/local_production.py -- the env each local role runs with.

The derivation is the whole risk surface: it decides which loops run where
(the fleet role spec's per-role flags), where data lands, and whether money is live.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts import local_production as lp


@pytest.fixture()
def settings(tmp_path: Path) -> lp.Settings:
    return lp.Settings(home=tmp_path / "home", port=12345)


@pytest.fixture(scope="module")
def spec():
    return lp.load_role_spec()


def _env(role, spec, settings, local=None, live=None):
    # `live` = the role's env snapshot layer (`fleet_env/<role>.json`).
    env, audit = lp.derive_role_env(role, spec, local or {}, settings, snapshot=live, base_env={})
    return env, audit


def test_spec_has_all_three_roles(spec):
    assert set(lp.ROLE_ORDER) <= set(spec)
    assert all(spec[r] for r in lp.ROLE_ORDER)


def test_render_paths_rewritten_to_one_shared_data_root(spec, settings):
    for role in lp.ROLE_ORDER:
        env, _ = _env(role, spec, settings)
        assert env["SYNDICATE_DATA_ROOT"] == str(settings.data_root)
        assert not any(str(v).startswith("/opt/render") for v in env.values()), role
    web, _ = _env("web", spec, settings)
    worker, _ = _env("refresh-worker", spec, settings)
    assert web["SYNDICATE_REPORTS_ROOT"] == worker["SYNDICATE_REPORTS_ROOT"]


def test_loop_ownership_comes_from_the_spec_per_role(spec, settings):
    web, _ = _env("web", spec, settings)
    rw, _ = _env("refresh-worker", spec, settings)
    low, _ = _env("live-odds-worker", spec, settings)
    # intelligence loop: refresh-worker only
    assert rw["SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP"] == "true"
    assert web["SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP"] == "false"
    assert low["SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP"] == "false"
    # live odds loop: live-odds-worker only
    assert low["SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP"] == "true"
    assert rw["SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP"] == "false"
    assert rw["SYNDICATE_REFRESH_LANE"] == "refresh-worker"
    assert low["SYNDICATE_REFRESH_LANE"] == "live-odds-worker"
    assert web["SYNDICATE_WEB_DYNO"] == "true" and rw["SYNDICATE_WEB_DYNO"] == "false"


def test_redis_state_mode_keeps_production_semantics(spec, settings):
    for role in lp.ROLE_ORDER:
        env, _ = _env(role, spec, settings)
        assert env["SYNDICATE_HOSTED"] == "true" and "RENDER" not in env  # step 3a: neutral name only
        assert env["SYNDICATE_REFRESH_STATE_BACKEND"] == "keyvalue"
        assert env["SYNDICATE_REFRESH_STATE_URL"] == settings.redis_url
        assert env["SYNDICATE_SERVICE_NAME"] == f"local-{role}" and "RENDER_SERVICE_NAME" not in env
        # one bootstrap, run by `up` itself, never three racing ones
        assert env["SYNDICATE_BOOTSTRAP_ON_START"] == "0"


def test_file_state_mode_clears_hosted_flags(spec, tmp_path):
    settings = lp.Settings(home=tmp_path, state="file")
    env, _ = _env("refresh-worker", spec, settings)
    assert env["SYNDICATE_REFRESH_STATE_BACKEND"] == "filesystem"
    assert "RENDER" not in env and "SYNDICATE_HOSTED" not in env
    assert "SYNDICATE_REQUIRE_HOSTED_STORAGE" not in env


def test_publish_url_dropped_on_a_shared_disk(spec, settings):
    env, _ = _env("refresh-worker", spec, settings)
    assert "SYNDICATE_WEB_PUBLISH_URL" not in env
    loop = lp.Settings(home=settings.home, port=12345, publish_loopback=True)
    env, _ = _env("refresh-worker", spec, loop)
    assert env["SYNDICATE_WEB_PUBLISH_URL"] == "http://127.0.0.1:12345"


def test_money_is_paper_unless_explicitly_allowed(spec, settings):
    armed = {"SYNDICATE_EXECUTION_MODE": "live", "SYNDICATE_EXECUTION_LIVE_ARMED": "1", "SYNDICATE_EXECUTION_ENABLED": "1"}
    env, _ = _env("live-odds-worker", spec, settings, live=armed)
    assert env["SYNDICATE_EXECUTION_MODE"] == "paper"
    assert env["SYNDICATE_EXECUTION_LIVE_ARMED"] == "0"
    assert not lp.money_is_live(env)
    allowed = lp.Settings(home=settings.home, allow_live_execution=True)
    env, _ = _env("live-odds-worker", spec, allowed, live=armed)
    assert lp.money_is_live(env)


def test_paper_execution_runs_by_default_and_the_local_file_can_stop_it(spec, settings):
    # ENABLED=0 silenced paper fills, venue settlement and ORDER_PATH on the
    # whole fleet (2026-10-02). Paper must RUN; only mode+armed keep money off.
    for role in ("live-odds-worker", "refresh-worker"):
        env, _ = _env(role, spec, settings, live={"SYNDICATE_EXECUTION_ENABLED": "0"})
        assert env["SYNDICATE_EXECUTION_ENABLED"] == "1"
        assert env["SYNDICATE_EXECUTION_MODE"] == "paper"
        assert env["SYNDICATE_EXECUTION_LIVE_ARMED"] == "0"
        assert not lp.money_is_live(env)
    env, _ = _env("live-odds-worker", spec, settings, local={"SYNDICATE_EXECUTION_ENABLED": "0"})
    assert env["SYNDICATE_EXECUTION_ENABLED"] == "0"


def test_layering_snapshot_over_spec_and_local_over_snapshot(spec, settings):
    live = {"SYNDICATE_LIVE_ODDS_REFRESH_INTERVAL_SECONDS": "90", "SOME_DASHBOARD_KEY": "{data_root}/x"}
    env, audit = _env("live-odds-worker", spec, settings, live=live)
    assert env["SYNDICATE_LIVE_ODDS_REFRESH_INTERVAL_SECONDS"] == "90"
    assert env["SOME_DASHBOARD_KEY"] == str(settings.data_root / "x")
    env, _ = _env("live-odds-worker", spec, settings, live=live, local={"SYNDICATE_LIVE_ODDS_REFRESH_INTERVAL_SECONDS": "120"})
    assert env["SYNDICATE_LIVE_ODDS_REFRESH_INTERVAL_SECONDS"] == "120"


def test_sync_false_keys_absent_until_supplied(spec, settings):
    env, audit = _env("refresh-worker", spec, settings)
    assert "EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN" not in env
    assert "EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN" in audit["unset"]
    env, audit = _env("refresh-worker", spec, settings, live={"EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN": "true"})
    assert env["EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN"] == "true"
    assert "EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN" not in audit["unset"]


def test_render_api_key_never_carried(spec, settings):
    env, _ = _env("web", spec, settings, live={"RENDER_API_KEY": "x"}, local={"RENDER_API_KEY": "y"})
    assert "RENDER_API_KEY" not in env


def test_stray_render_markers_in_operator_shell_do_not_leak(spec, settings):
    env, _ = lp.derive_role_env("web", spec, {}, settings, base_env={"RENDER_EXTERNAL_URL": "https://syndicate-an21.onrender.com"})
    assert "RENDER_EXTERNAL_URL" not in env


def test_env_file_parsing(tmp_path):
    path = tmp_path / "x.env"
    path.write_text('# c\nA=1\nexport B="two words"\nPEM="-----BEGIN-----\\nabc\\n-----END-----"\nC=\'q\'\n\nbad\n', encoding="utf-8")
    values = lp.parse_env_file(path)
    assert values == {"A": "1", "B": "two words", "PEM": "-----BEGIN-----\nabc\n-----END-----", "C": "q"}


def test_template_lists_every_value_less_spec_key(spec):
    text = lp.template_text(spec)
    for items in spec.values():
        for item in items:
            if item.source in {"generate", "from_web", "sync_false"}:
                assert item.key in text
    assert "ADMIN_TOKEN=" in text  # generated, not left blank


def test_web_command_is_a_production_server(spec, settings):
    env, _ = _env("web", spec, settings)
    command, server = lp.role_command("web", env, settings)
    assert server in {"gunicorn", "waitress"}
    assert "12345" in " ".join(command)


def test_worker_to_web_urls_point_at_local_web_never_onrender(spec, settings):
    for role in lp.ROLE_ORDER:
        env, _ = _env(role, spec, settings, live={"SYNDICATE_WNBA_LIVE_BOX_BASE_URL": "http://syndicate-an21:10000"})
        for key in ("SYNDICATE_INTERNAL_WEB_BASE_URL", "SYNDICATE_WNBA_LIVE_BOX_BASE_URL", "SYNDICATE_BASE_URL"):
            assert env[key] == "http://127.0.0.1:12345"
        assert not any("onrender.com" in str(v) or "syndicate-an21" in str(v) for v in env.values()), role


def test_web_counts_as_render_web_dyno_in_both_state_modes(spec, tmp_path):
    # Without a marker, syndicate/app.py starts the intelligence loop on web
    # regardless of its flag -- a second board builder on the same disk.
    for state in ("redis", "file"):
        env, _ = _env("web", spec, lp.Settings(home=tmp_path, state=state))
        assert env["SYNDICATE_SERVICE_ID"] == "local-web"
        assert env["SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP"] == "false"


def _down_args(home, timeout=30.0):
    return lp.parse_args(["--home", str(home), "down", "--timeout", str(timeout)])


def _write_pidfile(settings, supervisor_pid, roles=None, redis_pid=None):
    import json

    settings.run_dir.mkdir(parents=True, exist_ok=True)
    (settings.run_dir / lp.PIDFILE_NAME).write_text(
        json.dumps({"supervisor_pid": supervisor_pid, "roles": roles or {}, "redis_pid": redis_pid}), encoding="utf-8"
    )


def _dead_pid():
    import subprocess
    import sys

    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    return child.pid


def test_down_with_a_dead_supervisor_returns_at_once_and_reaps_orphans(settings):
    # psutil is a dev-only dependency (requirements-dev.txt says why it is kept off production's
    # list), and CI's pytest-baseline job does not install it: without it this path measures nothing
    # by design, so there is nothing to assert.
    pytest.importorskip("psutil")
    # 2026-09-30: `down` waited its full 90 s timeout on a supervisor that was
    # already gone, because only a live supervisor ever reads the stop file.
    import subprocess
    import sys
    import time

    orphan = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        _write_pidfile(settings, _dead_pid(), roles={"web": orphan.pid, "refresh-worker": _dead_pid()})
        started = time.monotonic()
        assert lp.cmd_down(_down_args(settings.home, timeout=30.0)) == 0
        assert time.monotonic() - started < 10
        assert orphan.wait(timeout=10) is not None  # the orphaned role was killed
        assert not (settings.run_dir / lp.PIDFILE_NAME).exists()
        assert not (settings.run_dir / "stop").exists()
    finally:
        if orphan.poll() is None:
            orphan.kill()


def test_down_with_a_live_supervisor_signals_it_and_waits(settings):
    import subprocess
    import sys
    import threading

    supervisor = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        _write_pidfile(settings, supervisor.pid)

        def _behave_like_a_supervisor():
            # a real supervisor sees the stop file and removes its own pidfile
            stop = settings.run_dir / "stop"
            for _ in range(100):
                if stop.exists():
                    (settings.run_dir / lp.PIDFILE_NAME).unlink(missing_ok=True)
                    return
                threading.Event().wait(0.05)

        watcher = threading.Thread(target=_behave_like_a_supervisor)
        watcher.start()
        # the restart-claim guard is covered in test_local_production_restart_guard.py
        args = _down_args(settings.home, timeout=30.0)
        args.unclaimed_ok = "test"
        assert lp.cmd_down(args) == 0
        watcher.join(timeout=10)
        assert supervisor.poll() is None  # a cooperative supervisor is NOT killed
    finally:
        supervisor.kill()


def test_down_with_no_pidfile_is_a_noop(settings):
    assert lp.cmd_down(_down_args(settings.home)) == 0


def test_down_runs_as_a_script_from_outside_the_repo(tmp_path):
    # 2026-09-30: `down` imported syndicate.* and died with ModuleNotFoundError
    # when run the way the runbook says -- as a script -- because only
    # scripts/ is on sys.path then. The in-process tests could not see it.
    import subprocess
    import sys

    script = lp.REPO_ROOT / "scripts" / "local_production.py"
    settings = lp.Settings(home=tmp_path / "home")
    _write_pidfile(settings, _dead_pid())
    result = subprocess.run(
        [sys.executable, str(script), "--home", str(settings.home), "down", "--timeout", "5"],
        cwd=str(tmp_path), capture_output=True, text=True, timeout=60,
        env={k: v for k, v in __import__("os").environ.items() if k != "PYTHONPATH"},
    )
    assert result.returncode == 0, result.stderr
    assert "stale pidfile" in result.stdout


def test_checkout_depth_matches_repo_root_from():
    # `#313`: pipeline/intelligence_state.py resolves parents[3] at import.
    # A checkout at a drive root's first level crashed web with IndexError.
    from syndicate.features.shared.source_roots import clear_source_root_caches, repo_root_from

    for root, expected in ((Path("/Syndicate"), False), (Path("/a/b/Syndicate"), True)):
        assert lp.checkout_depth_ok(root) is expected
        clear_source_root_caches()
        try:
            repo_root_from(root / "pipeline" / "intelligence_state.py")
            resolved = True
        except IndexError:
            resolved = False
        assert resolved is expected


def test_each_role_gets_its_render_plan_as_a_memory_ceiling(spec, settings):
    # Without a ceiling every headroom gate reads None and fails closed.
    for role, megabytes in lp.PLAN_MEMORY_MB.items():
        assert _env(role, spec, settings)[0]["SYNDICATE_LOCAL_MEMORY_LIMIT_MB"] == str(megabytes)
    override = {"SYNDICATE_LOCAL_MEMORY_LIMIT_MB": "8192"}
    assert _env("refresh-worker", spec, settings, local=override)[0]["SYNDICATE_LOCAL_MEMORY_LIMIT_MB"] == "8192"


def test_gunicorn_usable_does_not_require_gunicorn_on_path(monkeypatch):
    # The WSL boot task runs the venv python without activating the venv, so
    # its bin/ is not on PATH; web runs `python -m gunicorn` and never needs it.
    import types

    monkeypatch.setattr(lp, "IS_WINDOWS", False)
    monkeypatch.setattr(lp.shutil, "which", lambda name: None)
    monkeypatch.setattr(lp.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=0))
    assert lp.gunicorn_usable() is True
    monkeypatch.setattr(lp.subprocess, "run", lambda *a, **k: types.SimpleNamespace(returncode=1))
    assert lp.gunicorn_usable() is False


# --- scheduled jobs, rotation, backup, CI env (lane local-prod-gap-fixes) ----

import datetime as _dt  # noqa: E402
import shutil as _shutil  # noqa: E402
import sys as _sys  # noqa: E402


def _utc(y, m, d, hh, mm):
    return _dt.datetime(y, m, d, hh, mm, tzinfo=_dt.timezone.utc)


def test_every_render_cron_is_a_scheduled_job_and_none_publishes():
    # The three dashboard crons were missing locally (assessment 2026-10-01);
    # `--publish` would only HTTP-write onto the disk the job already wrote.
    jobs = {job.name: job for job in lp.SCHEDULED_JOBS}
    assert {"model-scorecard", "sim-input-reports", "ci-suite", "mlb-season-artifacts", "data-backup"} <= set(jobs)
    assert (jobs["sim-input-reports"].hour, jobs["sim-input-reports"].minute) == (7, 0)
    assert (jobs["ci-suite"].hour, jobs["ci-suite"].minute) == (8, 0)
    # Daily since 2026-12-14: the script rebuilds on Monday and is an age alarm the other days.
    assert (jobs["mlb-season-artifacts"].hour, jobs["mlb-season-artifacts"].weekday) == (9, None)
    # NHL player data (plan row 17): daily age alarm, rebuild only behind SYNDICATE_NHL_PLAYER_DATA_DAILY.
    assert (jobs["nhl-player-game-logs"].hour, jobs["nhl-player-game-logs"].minute) == (11, 12)
    assert (jobs["nhl-boxscore-pbp-cache"].hour, jobs["nhl-boxscore-pbp-cache"].minute) == (11, 13)
    assert "--no-pull" in jobs["sim-input-reports"].argv
    for job in lp.SCHEDULED_JOBS:
        assert "--publish" not in job.argv, job.name


def test_data_backup_job_keeps_two_local_snapshots_and_parses():
    # [2026-12-03, user] 7 hard-linked local snapshots grew the WSL disk until the PC ran
    # out of space; the off-disk archive keeps 2 nights. Only the job passes --keep 2: the
    # argparse default (7) for a manual `backup` is unchanged, and so is --offdisk-keep.
    job = {j.name: j for j in lp.SCHEDULED_JOBS}["data-backup"]
    assert job.argv[-3:] == ("backup", "--keep", "2")
    args = lp.parse_args([a.replace("{home}", "/tmp/h") for a in job.argv[1:]])
    assert args.keep == 2 and args.offdisk_keep == 2
    manual = lp.parse_args(["--home", "/tmp/h", "backup"])
    assert manual.keep == 7 and manual.offdisk_keep == 2


def test_job_is_due_daily_weekly_and_once_per_day():
    daily = lp.ScheduledJob("d", 7, 0, ("x",))
    weekly = lp.ScheduledJob("w", 9, 0, ("x",), weekday=0)
    monday, tuesday = _utc(2026, 10, 5, 9, 1), _utc(2026, 10, 6, 9, 1)
    assert not lp.job_is_due(daily, _utc(2026, 10, 5, 6, 59), None)
    assert lp.job_is_due(daily, monday, None)
    assert lp.job_is_due(daily, monday, "2026-10-04")
    assert not lp.job_is_due(daily, monday, "2026-10-05")
    assert lp.job_is_due(weekly, monday, None)
    assert not lp.job_is_due(weekly, tuesday, None)
    assert not lp.job_is_due(weekly, _utc(2026, 10, 5, 8, 59), None)


def test_interval_job_is_due_by_its_last_start_not_by_the_day():
    hourly = lp.ScheduledJob("h", 0, 0, ("x",), every_minutes=60)
    now = _utc(2026, 10, 20, 13, 0)
    assert lp.job_is_due(hourly, now, None, None)
    assert lp.job_is_due(hourly, now, "2026-10-20", "2026-10-20T12:00:00+00:00")
    assert not lp.job_is_due(hourly, now, "2026-10-20", "2026-10-20T12:30:00+00:00")
    assert lp.job_is_due(hourly, now, "2026-10-20", "garbage")
    shadow = {job.name: job for job in lp.SCHEDULED_JOBS}["kalshi-maker-shadow"]
    assert shadow.every_minutes == 60 and shadow.argv == ("scripts/run_kalshi_maker_shadow.py",)


def test_run_due_jobs_substitutes_home_runs_once_and_records_rc(settings):
    import json
    import time

    settings.run_dir.mkdir(parents=True, exist_ok=True)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    job = lp.ScheduledJob("probe", 0, 0, ("-c", "import sys; print('HOME=' + sys.argv[1]); sys.exit(3)", "{home}"))
    running: dict = {}
    now = _utc(2026, 10, 5, 12, 0)
    lp.run_due_jobs(settings, {}, running, now=now, jobs=(job,))
    assert "probe" in running
    running["probe"].wait(timeout=30)
    time.sleep(0.2)
    lp.run_due_jobs(settings, {}, running, now=now, jobs=(job,))  # reaps, does not relaunch
    assert running == {}
    state = json.loads((settings.run_dir / "scheduled_jobs.json").read_text(encoding="utf-8"))
    assert state["probe"]["last_run_date"] == "2026-10-05"
    assert state["probe"]["last_rc"] == 3
    log = (settings.logs_dir / "job-probe.log").read_text(encoding="utf-8")
    assert f"HOME={settings.home}" in log


def test_rotate_running_log_keeps_the_writers_handle_working(tmp_path):
    # A rename-rotation strands a live writer on the renamed file; copy+truncate
    # must leave the role's append-mode handle writing into the CURRENT log.
    log = tmp_path / "role.log"
    handle = log.open("a", encoding="utf-8")
    handle.write("old-line\n" * 50)
    handle.flush()
    assert lp.rotate_running_log(log, max_bytes=100) is True
    handle.write("new-line\n")
    handle.flush()
    handle.close()
    assert log.read_text(encoding="utf-8") == "new-line\n"
    assert (tmp_path / "role.log.1").read_text(encoding="utf-8").count("old-line") == 50
    assert lp.rotate_running_log(log, max_bytes=10_000) is False


def test_ci_env_carries_nothing_that_reaches_the_fleet(tmp_path: Path):
    base = {
        "PATH": "/usr/bin", "HOME": "/home/x", "RENDER": "true", "ADMIN_TOKEN": "t",
        "SYNDICATE_REFRESH_STATE_URL": "redis://127.0.0.1:6379/0", "SYNDICATE_DATA_ROOT": "/d",
        "KALSHI_PRIVATE_KEY": "k", "ODDS_API_KEY": "o", "PYTHONPATH": "/repo",
        "SYNDICATE_DEPLOY_CLAIM_DIR": "/claims",
    }
    env = lp.ci_env(tmp_path / "ci-home", base)
    # HOME is sandboxed, not passed through: see tests/test_local_production_ci_env.py.
    assert env["PATH"] == "/usr/bin" and env["HOME"] == str(tmp_path / "ci-home")
    for key in ("RENDER", "ADMIN_TOKEN", "SYNDICATE_REFRESH_STATE_URL", "SYNDICATE_DATA_ROOT",
                "KALSHI_PRIVATE_KEY", "ODDS_API_KEY", "PYTHONPATH", "SYNDICATE_DEPLOY_CLAIM_DIR"):
        assert key not in env


def test_ensure_redis_durable_turns_aof_on(monkeypatch):
    import types

    calls = []

    class Fake:
        def __init__(self, value):
            self.value = value

        def config_get(self, key):
            return {key: self.value}

        def config_set(self, key, value):
            calls.append((key, value))

        def config_rewrite(self):
            calls.append(("rewrite",))

    fake_redis = types.SimpleNamespace(Redis=types.SimpleNamespace(from_url=lambda *a, **k: Fake("no")))
    monkeypatch.setitem(_sys.modules, "redis", fake_redis)
    assert lp.ensure_redis_durable("redis://x") == "aof=enabled+persisted"
    assert calls == [("appendonly", "yes"), ("rewrite",)]
    fake_redis.Redis.from_url = lambda *a, **k: Fake("yes")
    assert lp.ensure_redis_durable("redis://x") == "aof=already-on"


@pytest.mark.skipif(_shutil.which("rsync") is None, reason="backup uses rsync (Linux/WSL host)")
def test_backup_snapshots_hardlinks_unchanged_files_and_prunes(tmp_path):
    import json
    import os

    home = tmp_path / "home"
    data = home / "data" / "mlb_source"
    data.mkdir(parents=True)
    (data / "a.json").write_text("same", encoding="utf-8")
    (data / "x.lock").write_text("held", encoding="utf-8")
    dest = tmp_path / "backup"
    offdisk = tmp_path / "offdisk"
    args = lambda: lp.parse_args(["--home", str(home), "--state", "file", "backup", "--dest", str(dest), "--keep", "2",  # noqa: E731
                                  "--offdisk", str(offdisk), "--offdisk-keep", "1"])

    assert lp.cmd_backup(args()) == 0
    first = lp._complete_snapshots(dest)
    assert len(first) == 1
    manifest = json.loads((first[0] / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["snapshot_files"] == manifest["source_files_at_start"] == 1  # the lock is excluded
    assert not (first[0] / "data" / "mlb_source" / "x.lock").exists()

    import time
    for _ in range(2):
        time.sleep(1.1)  # snapshot names have one-second resolution
        (data / "b.json").write_text(str(time.time()), encoding="utf-8")
        assert lp.cmd_backup(args()) == 0
    snaps = lp._complete_snapshots(dest)
    assert len(snaps) == 2  # --keep 2 pruned the oldest
    assert not list(dest.glob("*.partial"))
    a_old = os.stat(snaps[0] / "data" / "mlb_source" / "a.json")
    a_new = os.stat(snaps[1] / "data" / "mlb_source" / "a.json")
    assert a_old.st_ino == a_new.st_ino  # unchanged file is hard-linked, not copied

    # the off-disk copy is ONE archive of the newest snapshot, pruned to --offdisk-keep
    import tarfile

    archives = sorted(offdisk.glob("*.tar.gz"))
    assert [p.name for p in archives] == [f"{snaps[1].name}.tar.gz"]
    assert not list(offdisk.glob("*.partial"))
    with tarfile.open(archives[0]) as tar:
        names = tar.getnames()
    assert f"{snaps[1].name}/manifest.json" in names
    assert f"{snaps[1].name}/data/mlb_source/a.json" in names


def test_default_backup_dirs(settings, monkeypatch):
    monkeypatch.delenv("SYNDICATE_LOCAL_BACKUP_DIR", raising=False)
    monkeypatch.delenv("SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR", raising=False)
    # snapshots stay on the data root's filesystem (rsync needs mtimes; /mnt/c refuses utime)
    assert lp.default_backup_dir(settings, {}) == settings.home.parent / f"{settings.home.name}-backup"
    assert lp.default_backup_dir(settings, {"SYNDICATE_LOCAL_BACKUP_DIR": "/x"}) == Path("/x")
    assert lp.default_offdisk_dir({"SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR": "/y"}) == Path("/y")


# --- `status` stale flag: runtime diff, not commit stamp (lane local-prod-stale-flag) --


@pytest.fixture()
def git_repo(tmp_path, monkeypatch):
    import subprocess

    base = tmp_path.resolve()
    (base / "gitconfig").write_text("")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(base / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in ("GIT_AUTHOR", "GIT_COMMITTER"):
        monkeypatch.setenv(f"{key}_NAME", "test")
        monkeypatch.setenv(f"{key}_EMAIL", "test@example.invalid")
    repo = base / "repo"
    repo.mkdir()

    def git(*args):
        return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True).stdout.strip()

    def commit(path: str, text: str) -> str:
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        git("add", path)
        git("commit", "-q", "-m", path)
        return git("rev-parse", "HEAD")

    git("init", "-q")
    return repo, commit


def test_head_at_reads_the_reflog_at_a_moment(git_repo, monkeypatch):
    repo, commit = git_repo
    monkeypatch.setenv("GIT_COMMITTER_DATE", "1700000000 +0000")
    first = commit("syndicate/app.py", "v1\n")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "1700000100 +0000")
    second = commit("syndicate/app.py", "v2\n")
    assert lp.head_at(1700000050, repo) == first
    assert lp.head_at(1700000100, repo) == second
    assert lp.head_at(1699999999, repo) is None  # older than the reflog: no answer, not a guess


def test_role_code_prefers_the_reflog_over_a_stale_env_stamp(git_repo, monkeypatch):
    """2026-10-02: live-odds-worker's env said 927d1787 while it ran c1067485,
    loaded at a role-only restart. HEAD at its start time is the truth."""
    repo, commit = git_repo
    monkeypatch.setenv("GIT_COMMITTER_DATE", "1700000000 +0000")
    old = commit("syndicate/app.py", "v1\n")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "1700000100 +0000")
    new = commit("syndicate/app.py", "v2\n")
    monkeypatch.setattr(lp, "role_loaded_commit", lambda pid: old)
    monkeypatch.setattr(lp, "role_start_epoch", lambda pid, role="", **_: 1700000200.0)
    assert lp.role_code(123, "live-odds-worker", repo) == (new, "reflog")
    monkeypatch.setattr(lp, "role_start_epoch", lambda pid, role="", **_: 1600000000.0)
    assert lp.role_code(123, "live-odds-worker", repo) == (old, "env")


def test_proc_stat_start_ticks_splits_after_the_last_paren():
    rest = "S 1 4242 4242 0 -1 4194560 100 0 0 0 1 2 0 0 20 0 1 0 987654 123 456"
    assert lp.proc_stat_start_ticks(f"4242 (gunicorn: worker) x (y) {rest}") == 987654


class _FakeProc:
    def __init__(self, pid, created, kids=()):
        self.pid, self._created, self._kids = pid, created, list(kids)

    def create_time(self):
        return self._created

    def children(self):
        return self._kids


def _fake_psutil(monkeypatch, procs):
    import sys
    import types

    monkeypatch.setitem(sys.modules, "psutil", types.SimpleNamespace(Process=lambda pid: procs[pid]))


def test_role_start_epoch_prefers_the_precise_linux_start(monkeypatch):
    """psutil's create_time rides on whole-second btime (0.992 s early on the
    fleet, 2026-10-27); the precise start replaces it wherever it can be read."""
    kids = [_FakeProc(11, 1700000099.2), _FakeProc(12, 1700000105.0)]
    _fake_psutil(monkeypatch, {10: _FakeProc(10, 1600000000.0, kids), 20: _FakeProc(20, 1700000099.2)})
    monkeypatch.setattr(lp, "linux_start_epoch", lambda pid: None)
    assert lp.role_start_epoch(10, "web") == 1700000099.2
    assert lp.role_start_epoch(20, "refresh-worker") == 1700000099.2
    monkeypatch.setattr(lp, "linux_start_epoch", lambda pid: {11: 1700000100.19, 12: 1700000105.9, 20: 1700000100.19}[pid])
    assert lp.role_start_epoch(10, "web") == 1700000100.19  # oldest worker, not the master
    assert lp.role_start_epoch(20, "refresh-worker") == 1700000100.19


def test_a_role_started_just_after_an_ff_reads_the_new_commit(git_repo, monkeypatch):
    """2026-10-26: web's workers came up 07:49:13 by psutil after an ff stamped
    07:49:14, and `status` named the commit before the ff."""
    repo, commit = git_repo
    monkeypatch.setenv("GIT_COMMITTER_DATE", "1700000000 +0000")
    old = commit("syndicate/app.py", "v1\n")
    monkeypatch.setenv("GIT_COMMITTER_DATE", "1700000100 +0000")
    new = commit("syndicate/app.py", "v2\n")
    _fake_psutil(monkeypatch, {30: _FakeProc(30, 1700000099.2)})
    monkeypatch.setattr(lp, "linux_start_epoch", lambda pid: None)
    assert lp.role_code(30, "live-odds-worker", repo) == (old, "reflog")  # the defect, psutil alone
    monkeypatch.setattr(lp, "linux_start_epoch", lambda pid: 1700000100.19)
    assert lp.role_code(30, "live-odds-worker", repo) == (new, "reflog")


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="needs Linux /proc")
def test_linux_start_epoch_brackets_a_real_spawn():
    import subprocess
    import sys
    import time

    before = time.time()
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
    after = time.time()
    try:
        started = lp.linux_start_epoch(child.pid)
    finally:
        child.kill()
        child.wait()
    assert started is not None and before - 0.02 <= started <= after + 0.02


@pytest.mark.skipif(Path("/proc/self/stat").exists(), reason="Linux reads /proc")
def test_linux_start_epoch_is_none_off_linux():
    import os

    assert lp.linux_start_epoch(os.getpid()) is None


# --- 2026-11-11: the /proc start DRIFTS EARLY with age on WSL (~1 s per minute) ----------------------------
# refresh-worker pid 225134 spawned after its 20:45:28Z ff but read 106 s early by 22:4xZ, so `status` printed
# the pre-ff commit as STALE; live-odds-worker 246202 drifted from 22:34:48.9Z to 22:33:44.4Z, before its own
# 22:34:21Z ff. A wall-clock record made at spawn does not drift.


class _EnvProc(_FakeProc):
    def __init__(self, pid, created, kids=(), env=None):
        super().__init__(pid, created, kids)
        self._env = dict(env or {})

    def environ(self):
        return self._env


def _now_repo(git_repo, monkeypatch):
    """old commit, then the ff to new at T (whole seconds, ~2 h ago, so the role below has aged)."""
    import time

    repo, commit = git_repo
    t = int(time.time()) - 7200
    monkeypatch.setenv("GIT_COMMITTER_DATE", f"{t - 1000} +0000")
    old = commit("syndicate/app.py", "v1\n")
    monkeypatch.setenv("GIT_COMMITTER_DATE", f"{t} +0000")
    new = commit("syndicate/app.py", "v2\n")
    return repo, old, new, t


def test_role_spawn_stamp_reads_the_supervisors_instance_id(monkeypatch):
    _fake_psutil(monkeypatch, {
        1: _EnvProc(1, 0.0, env={"SYNDICATE_INSTANCE_ID": "local-live-odds-worker-1794440075"}),
        2: _EnvProc(2, 0.0, env={"SYNDICATE_INSTANCE_ID": "srv-abc123"}),          # a Render id: no stamp
        3: _EnvProc(3, 0.0, env={}),
        4: _FakeProc(4, 0.0),                                                     # environ unreadable
    })
    assert lp.role_spawn_stamp(1) == 1794440075.0
    assert lp.role_spawn_stamp(2) is None
    assert lp.role_spawn_stamp(3) is None
    assert lp.role_spawn_stamp(4) is None
    assert lp.role_spawn_stamp(None) is None


def test_an_aged_worker_reads_its_post_ff_commit_from_the_spawn_stamp(git_repo, monkeypatch):
    """The 225134 case: spawned 6 s after the ff, /proc now 106 s early (before the ff)."""
    repo, old, new, t = _now_repo(git_repo, monkeypatch)
    spawn = t + 6
    _fake_psutil(monkeypatch, {30: _EnvProc(30, spawn - 107, env={"SYNDICATE_INSTANCE_ID": f"local-refresh-worker-{spawn}"})})
    monkeypatch.setattr(lp, "linux_start_epoch", lambda pid: spawn - 106.0)
    monkeypatch.setattr(lp, "role_loaded_commit", lambda pid: old)
    assert lp.role_start_epoch(30, "refresh-worker") == float(spawn)
    assert lp.role_code(30, "refresh-worker", repo) == (new, "reflog")
    # the defect it replaces: the drifted /proc start alone names the pre-ff commit
    assert lp.head_at(spawn - 106.0, repo) == old


def test_a_spawn_stamp_far_from_the_proc_start_is_not_trusted(git_repo, monkeypatch):
    """A stamp that is not this process's own (minutes-to-hours off a 2 h-old process) falls back to /proc."""
    repo, old, new, t = _now_repo(git_repo, monkeypatch)
    estimate = t - 500.0                                                          # a process from before the ff
    _fake_psutil(monkeypatch, {31: _EnvProc(31, estimate, env={"SYNDICATE_INSTANCE_ID": f"local-refresh-worker-{t + 3000}"})})
    monkeypatch.setattr(lp, "linux_start_epoch", lambda pid: estimate)
    assert lp.role_start_epoch(31, "refresh-worker") == estimate
    assert lp.role_code(31, "refresh-worker", repo) == (old, "reflog")


def _web_log(tmp_path, lines, name="web.log"):
    logs = tmp_path / "logs"
    logs.mkdir(exist_ok=True)
    (logs / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return logs


def test_gunicorn_worker_boot_epoch_reads_the_workers_own_boot_line(tmp_path):
    import datetime as dt

    logs = _web_log(tmp_path, [
        "2026-11-11T23:38:21.866Z [2026-11-11 17:38:21 -0600] [1234] [INFO] Booting worker with pid: 1234",
        # LATER in the file, so a search for "pid: 1234" from the end meets this line first
        "2026-11-11T23:39:00.000Z [2026-11-11 17:39:00 -0600] [12345] [INFO] Booting worker with pid: 12345",
        "[2026-11-11 17:40:37 -0600] [777] [INFO] Booting worker with pid: 777",
    ])
    iso = dt.datetime(2026, 11, 11, 23, 38, 21, 866000, tzinfo=dt.timezone.utc).timestamp()
    assert lp.gunicorn_worker_boot_epoch(1234, logs) == pytest.approx(iso, abs=1e-3)        # not pid 12345's line
    assert lp.gunicorn_worker_boot_epoch(12345, logs) == pytest.approx(iso + 38.134, abs=1e-3)
    bracket = dt.datetime(2026, 11, 11, 23, 40, 37, tzinfo=dt.timezone.utc).timestamp()
    assert lp.gunicorn_worker_boot_epoch(777, logs) == pytest.approx(bracket, abs=1e-3)      # gunicorn's own stamp, -0600
    assert lp.gunicorn_worker_boot_epoch(999, logs) is None
    assert lp.gunicorn_worker_boot_epoch(1234, None) is None
    (logs / "web.log").write_text("", encoding="utf-8")                           # rotated away: read web.log.1
    _web_log(tmp_path, ["2026-11-11T23:38:21.866Z [x] Booting worker with pid: 1234"], name="web.log.1")
    assert lp.gunicorn_worker_boot_epoch(1234, logs) == pytest.approx(iso, abs=1e-3)


def test_an_aged_web_worker_reads_its_post_ff_commit_from_its_boot_line(git_repo, monkeypatch, tmp_path):
    import datetime as dt

    repo, old, new, t = _now_repo(git_repo, monkeypatch)
    boot = t + 4.5
    iso = dt.datetime.fromtimestamp(boot, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
    logs = _web_log(tmp_path, [f"{iso}Z [g] [41] [INFO] Booting worker with pid: 41"])
    kids = [_EnvProc(41, 0.0), _EnvProc(42, 0.0)]
    # workers inherit the MASTER's stamp: it must not be read for web
    _fake_psutil(monkeypatch, {40: _EnvProc(40, 0.0, kids, env={"SYNDICATE_INSTANCE_ID": f"local-web-{t - 30000}"})})
    monkeypatch.setattr(lp, "linux_start_epoch", lambda pid: {41: boot - 90.0, 42: boot + 600.0}[pid])
    assert lp.role_start_epoch(40, "web", logs_dir=logs) == pytest.approx(boot, abs=1e-3)
    assert lp.role_code(40, "web", repo, logs_dir=logs) == (new, "reflog")
    assert lp.role_start_epoch(40, "web") == boot - 90.0                          # no logs: the /proc estimate


def test_status_passes_its_logs_dir_to_role_code(tmp_path, monkeypatch, capsys):
    """The call site `status` (and preflight, which parses it) runs: without `logs_dir`, web's boot line is never read."""
    import argparse
    import json
    import os

    home = tmp_path / "home"
    settings = lp.Settings(home=home, port=1)                                     # nothing listens on port 1
    settings.run_dir.mkdir(parents=True)
    settings.logs_dir.mkdir(parents=True)
    (settings.run_dir / lp.PIDFILE_NAME).write_text(json.dumps({
        "supervisor_pid": os.getpid(), "started_at": "t", "state": "redis", "port": 1,
        "roles": {"web": os.getpid(), "refresh-worker": os.getpid()},
    }), encoding="utf-8")
    seen = []
    monkeypatch.setattr(lp, "role_code", lambda pid, role="", repo=None, logs_dir=None: seen.append((role, logs_dir)) or ("", "env"))
    args = argparse.Namespace(home=str(home), port=1, host="127.0.0.1", state="redis", redis_url=settings.redis_url, lines=0)
    lp.cmd_status(args)
    capsys.readouterr()
    assert seen == [("web", settings.logs_dir), ("refresh-worker", settings.logs_dir)]


def test_a_ledger_only_gap_is_not_stale(git_repo):
    repo, commit = git_repo
    loaded = commit("syndicate/app.py", "v1\n")
    head = commit(".syndicate/deploys.md", "entry\n")
    commit("docs/runbook.md", "x\n")
    head = commit("tests/test_x.py", "x\n")
    assert lp.runtime_files_between(loaded, head, repo) == []
    note = lp.code_stamp_note(loaded, head, diff=lambda a, b: lp.runtime_files_between(a, b, repo))
    assert "no role code changed -- nothing to load" in note and "STALE" not in note


def test_a_code_gap_is_stale_and_counted(git_repo):
    repo, commit = git_repo
    loaded = commit("syndicate/app.py", "v1\n")
    commit(".syndicate/deploys.md", "entry\n")
    head = commit("syndicate/app.py", "v2\n")
    assert lp.runtime_files_between(loaded, head, repo) == ["syndicate/app.py"]
    note = lp.code_stamp_note(loaded, head, diff=lambda a, b: lp.runtime_files_between(a, b, repo))
    assert "STALE -- 1 runtime file(s) changed" in note


def test_an_undiffable_commit_reads_stale_not_current(git_repo):
    # Unknown must not take the permissive branch.
    repo, commit = git_repo
    head = commit("syndicate/app.py", "v1\n")
    assert lp.runtime_files_between("0" * 40, head, repo) is None
    note = lp.code_stamp_note("0" * 40, head, diff=lambda a, b: lp.runtime_files_between(a, b, repo))
    assert "STALE?" in note and "treat as stale" in note


def test_a_supervisor_only_gap_does_not_mark_roles_stale(git_repo):
    # No role imports the supervisor or the host install tooling.
    repo, commit = git_repo
    loaded = commit("syndicate/app.py", "v1\n")
    commit("scripts/local_production.py", "supervisor v2\n")
    head = commit("deploy/local/install_windows_task.ps1", "x\n")
    assert lp.runtime_files_between(loaded, head, repo) == []
    head2 = commit("scripts/run_refresh_worker.py", "worker v2\n")   # a role entrypoint IS runtime
    assert lp.runtime_files_between(loaded, head2, repo) == ["scripts/run_refresh_worker.py"]


def test_same_commit_has_no_note():
    assert lp.code_stamp_note("abc", "abc") == ""


# --- reload-web (lane web-restart-healthz): HUP, not TERM -------------------

def test_reload_progress_waits_for_the_full_new_set_then_for_the_old_to_drain():
    old = {10, 11}
    assert lp.reload_progress(old, {10, 11}, 2) == "booting"
    assert lp.reload_progress(old, {10, 11, 20}, 2) == "booting"
    assert lp.reload_progress(old, {10, 20, 21}, 2) == "draining"
    assert lp.reload_progress(old, {20, 21}, 2) == "done"


def test_reload_progress_is_not_done_while_a_new_worker_is_missing():
    # an old worker exiting before its replacement booted is not a finished reload
    assert lp.reload_progress({10, 11}, {20}, 2) == "booting"


def test_reload_web_is_a_subcommand_with_bounded_defaults():
    args = lp.parse_args(["reload-web"])
    assert args.func is lp.cmd_reload_web
    assert args.timeout == 300.0 and args.interval == 2.0


def test_reload_web_without_a_pidfile_sends_nothing_and_fails(tmp_path, capsys):
    args = lp.parse_args(["--home", str(tmp_path), "reload-web"])
    assert lp.cmd_reload_web(args) == 1
    assert "not running" in capsys.readouterr().out
