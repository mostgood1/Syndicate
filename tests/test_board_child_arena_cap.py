"""Board child glibc arena cap (lane `board-memory-owner`, 2026-12-08). Default-off: absent = no call."""

from __future__ import annotations

import pytest

from pipeline import board_build_process as bbp


def _recorder(result=True):
    calls = []

    def configure(n):
        calls.append(n)
        return result

    return calls, configure


@pytest.mark.parametrize("raw", [None, "", "0", "-2", "two"])
def test_off_makes_no_call(raw):
    calls, configure = _recorder()
    env = {} if raw is None else {bbp.CHILD_ARENA_MAX_ENV: raw}
    assert bbp.configure_child_arenas(env, configure=configure) is None
    assert calls == []


def test_on_caps_the_child_and_reports_it():
    calls, configure = _recorder()
    assert bbp.configure_child_arenas({bbp.CHILD_ARENA_MAX_ENV: "2"}, configure=configure) == {
        "max_arenas": 2,
        "applied": True,
    }
    assert calls == [2]


def test_reachability_off_vs_on():
    off_calls, off = _recorder()
    on_calls, on = _recorder()
    bbp.configure_child_arenas({}, configure=off)
    bbp.configure_child_arenas({bbp.CHILD_ARENA_MAX_ENV: "2"}, configure=on)
    assert off_calls == [] and on_calls == [2]


def test_a_refused_or_broken_cap_never_raises():
    _, refused = _recorder(result=False)
    assert bbp.configure_child_arenas({bbp.CHILD_ARENA_MAX_ENV: "2"}, configure=refused)["applied"] is False

    def boom(n):
        raise RuntimeError("no libc")

    assert bbp.configure_child_arenas({bbp.CHILD_ARENA_MAX_ENV: "2"}, configure=boom) == {"max_arenas": 2, "applied": False}


def test_the_child_inherits_the_switch_from_the_parent_env():
    env = bbp.child_env({bbp.CHILD_ARENA_MAX_ENV: "2"}, parent_pid=1, parent_booted_at=0.0)
    assert env[bbp.CHILD_ARENA_MAX_ENV] == "2"


def test_serve_main_caps_before_any_thread_starts():
    import inspect

    src = inspect.getsource(bbp._serve_main)
    assert src.index("configure_child_arenas()") < src.index("_start_lifeline(")
    assert src.index("configure_child_arenas()") < src.index("install_shutdown_recorder")
