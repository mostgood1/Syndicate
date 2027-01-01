"""Chip publisher host override (2027-01-01, display only).

Measured cause: by 10 AM CT the refresh-worker had climbed to its DECLARED 8,960 MB ceiling (a number nothing enforces on the fleet: there is no
cgroup) and the publisher's headroom gate skipped 92 of 101 ticks while the host had 16 GB free. A snapshot the declared ceiling refuses is now
re-judged against the host's MemAvailable. These tests pin the refusals as hard as the grant: every unknown refuses."""

from __future__ import annotations

import pytest

from syndicate.features.shared import game_chip_publisher as pub
from syndicate.features.shared import memory_observability as mo

pytestmark = pytest.mark.real_chip_publisher

MB = 1024 * 1024


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    pub._reset_for_tests()
    monkeypatch.delenv("SYNDICATE_GAME_CHIP_PUBLISH_SECONDS", raising=False)
    monkeypatch.delenv("SYNDICATE_GAME_CHIP_PUBLISH_ENABLED", raising=False)
    monkeypatch.delenv("SYNDICATE_GAME_CHIP_HOST_RESERVE_MB", raising=False)
    monkeypatch.setattr(mo, "_local_memory_limit_active", lambda: True)
    yield
    pub._reset_for_tests()


def _refused(_b):
    return {"sufficient": False, "headroom_mb": 150.0}


def _run(monkeypatch, *, available_mb, headroom=_refused):
    monkeypatch.setattr(mo, "host_mem_available_bytes", lambda path=None: None if available_mb is None else int(available_mb * MB))
    calls = {"n": 0}

    def build(d, s):
        calls["n"] += 1
        return [{"sport": "mlb"}]

    out = pub.maybe_publish_game_chips(now=1000.0, headroom=headroom, build=build, write=lambda d, c: None,
                                       today=lambda: "2026-09-08", sports=["mlb"])
    return out, calls["n"]


def test_a_refused_snapshot_publishes_when_the_host_has_room(monkeypatch, capsys):
    out, built = _run(monkeypatch, available_mb=16000)
    assert out is not None and built == 1
    assert "CHIP_PUBLISH_HOST_OVERRIDE" in capsys.readouterr().out
    assert pub.publisher_state()["skips"].get("headroom") is None


def test_the_host_must_cover_the_floor_plus_the_reserve(monkeypatch):
    # floor 600 + reserve 2048 = 2648 MB
    out, built = _run(monkeypatch, available_mb=2600)
    assert out is None and built == 0
    assert pub.publisher_state()["skips"].get("headroom") == 1
    pub._reset_for_tests()
    out, built = _run(monkeypatch, available_mb=2700)
    assert out is not None and built == 1


def test_an_unreadable_host_reading_refuses(monkeypatch):
    out, built = _run(monkeypatch, available_mb=None)
    assert out is None and built == 0


def test_the_reserve_switch_turns_the_override_off(monkeypatch):
    for value in ("0", "off"):
        pub._reset_for_tests()
        monkeypatch.setenv("SYNDICATE_GAME_CHIP_HOST_RESERVE_MB", value)
        out, built = _run(monkeypatch, available_mb=16000)
        assert out is None and built == 0, value


def test_a_real_cgroup_ceiling_is_never_overridden(monkeypatch):
    monkeypatch.setattr(mo, "_local_memory_limit_active", lambda: False)
    out, built = _run(monkeypatch, available_mb=16000)
    assert out is None and built == 0


def test_unmeasurable_declared_headroom_still_refuses(monkeypatch):
    out, built = _run(monkeypatch, available_mb=16000, headroom=lambda _b: None)
    assert out is None and built == 0


def test_a_sufficient_snapshot_is_untouched(monkeypatch, capsys):
    out, built = _run(monkeypatch, available_mb=None, headroom=lambda _b: {"sufficient": True, "headroom_mb": 3400.0})
    assert out is not None and built == 1
    assert "CHIP_PUBLISH_HOST_OVERRIDE" not in capsys.readouterr().out
