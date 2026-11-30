"""NBA live re-sim draws in worker processes (lane live-state-freshness-guard; the basketball owner's conditions:
default off, off != on, serial vs parallel byte-identical at the same seed, PYTHONHASHSEED in the children)."""

from __future__ import annotations

from concurrent.futures import Future

import numpy as np
import pytest

from syndicate.features.nba import live_resim as lr
from tests.test_nba_live_resim_fairness import DATE, RESULT, slate  # noqa: F401 -- the fixture


class InlineExecutor:
    """The pool's interface, run synchronously in this process: `.submit(job, **kwargs) -> Future((value, meta))`."""

    workers = 2

    def __init__(self):
        self.jobs: list[tuple[str, dict]] = []

    def submit(self, job, **kwargs):
        self.jobs.append((job, kwargs))
        fut: Future = Future()
        module, func = job.split(":", 1)
        assert (module, func) == ("syndicate.features.nba.live_resim", "pool_resim_job")
        fut.set_result((lr.pool_resim_job(**kwargs), {}))
        return fut


class FailingExecutor(InlineExecutor):
    def submit(self, job, **kwargs):
        self.jobs.append((job, kwargs))
        fut: Future = Future()
        fut.set_exception(RuntimeError("child died"))
        return fut


def test_workers_switch_absent_is_off_and_clamps():
    assert lr.resim_workers({}) == 0 == lr.DEFAULT_WORKERS
    assert lr.resim_workers({lr.WORKERS_ENV: "3"}) == 3
    assert lr.resim_workers({lr.WORKERS_ENV: "99"}) == lr.MAX_WORKERS
    assert lr.resim_workers({lr.WORKERS_ENV: "-1"}) == 0
    assert lr.resim_workers({lr.WORKERS_ENV: "x"}) == 0


def test_the_nba_job_is_allowed_through_the_pipe():
    from syndicate.features.shared.live_resim_workers import ALLOWED_JOBS

    assert lr.POOL_JOB in ALLOWED_JOBS


def test_off_runs_no_job_and_on_runs_every_live_game_through_the_pool(slate, monkeypatch):  # noqa: F811
    monkeypatch.delenv(lr.WORKERS_ENV, raising=False)
    off = _tick(slate)
    assert "resimTiming" not in off  # the off snapshot carries nothing new
    pool = InlineExecutor()
    on = _tick(slate, executor=pool)
    assert len(pool.jobs) == 3 and on["resimTiming"]["resim_jobs"] == 3
    # Same inputs, same numbers: every game row is identical; only the timing block is new.
    assert [g for g in off["games"]] != [] and _strip(on) == _strip(off)


def test_a_failed_worker_runs_the_game_here_with_the_same_result(slate):  # noqa: F811
    off = _tick(slate)
    on = _tick(slate, executor=FailingExecutor())
    assert on["resimTiming"]["worker_errors"] == 3
    assert _strip(on) == _strip(off)


def test_the_seed_sent_to_the_worker_is_the_serial_seed(slate, monkeypatch):  # noqa: F811
    serial_seeds = []
    stub = lr.resim_live_game

    def spy(inputs, gs, **kwargs):
        serial_seeds.append(kwargs.get("base_seed"))
        return stub(inputs, gs, **kwargs)

    monkeypatch.setattr(lr, "resim_live_game", spy)
    _tick(slate)
    pool = InlineExecutor()
    _tick(slate, executor=pool)
    pooled = [kwargs["base_seed"] for _job, kwargs in pool.jobs]
    # The pooled job calls the same function, so the spy saw 3 serial seeds and then 3 pooled ones.
    assert len(pooled) == 3 and serial_seeds[:3] == pooled == serial_seeds[3:]


def _tick(slate, **kwargs):  # noqa: F811
    """A tick from the same starting state: the fixture's state clock and the stub's cost reset, so two ticks see the
    same games at the same `as_of` and every game fits the budget in both paths."""
    slate["minute"] = 0
    slate["cost"] = 10.0
    return slate["tick"](now_minutes=10, **kwargs)


def _strip(snap):
    return {k: v for k, v in snap.items() if k not in ("resimTiming", "generatedAt", "elapsedSeconds")}


def test_real_engine_serial_and_worker_process_are_byte_identical_at_one_seed(monkeypatch):
    """The basketball owner's byte-identity condition, through a REAL child process (one GIL of its own) running the
    real engine at the same seed. The child is given this process's PYTHONHASHSEED (or "0")."""
    import os
    import pickle

    from syndicate.features.basketball_engine.resume import GameState
    from syndicate.features.shared.live_resim_workers import ResimWorkerPool
    from tests.basketball_engine_fixtures import synthetic_game_kwargs

    kw = synthetic_game_kwargs(np.random.default_rng(7), league="nba", entrypoint="simulate_pbp_game_boxscore")
    kw.pop("rng", None)
    gs = GameState(period=4, seconds_remaining=300, home_period_pts=(30, 30, 30, 15), away_period_pts=(25, 25, 25, 15))
    serial = lr.resim_live_game(kw, gs, sims=100, base_seed=1)
    env = dict(os.environ)
    env["PYTHONHASHSEED"] = env.get("PYTHONHASHSEED") or "0"
    pool = ResimWorkerPool(1, name="nba-live-resim-test", env=env, nice=0)
    try:
        import time

        fut = pool.submit(lr.POOL_JOB, inputs=dict(kw), game_state=gs, sims=100, base_seed=1,
                          deadline_epoch=time.time() + 120, league=lr.LEAGUE)
        value, _meta = fut.result(timeout=150)
    finally:
        pool.close()
    assert value == serial
    # Byte-identical as published: the lane is JSON in the snapshot.
    import json

    assert json.dumps(value, sort_keys=True, default=str) == json.dumps(serial, sort_keys=True, default=str)


def test_the_child_pool_gets_a_hash_seed(monkeypatch):
    created = {}

    class FakePool:
        def __init__(self, workers, *, name, env):
            created.update(workers=workers, name=name, env=env)
            self.workers = workers
            self.disabled = False

        def close(self):
            pass

    monkeypatch.setattr("syndicate.features.shared.live_resim_workers.ResimWorkerPool", FakePool)
    monkeypatch.setattr(lr, "_POOL", None)
    monkeypatch.delenv("PYTHONHASHSEED", raising=False)
    assert lr._nba_pool(0) is None
    pool = lr._nba_pool(3)
    assert created["workers"] == 3 and created["env"]["PYTHONHASHSEED"] == "0" and pool.workers == 3
    monkeypatch.setattr(lr, "_POOL", None)
