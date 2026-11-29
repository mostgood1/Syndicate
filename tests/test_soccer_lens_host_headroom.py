"""The soccer live-lens host reserve (lane layer2-live-rail, 2026-11-29).

`SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB` (absent = OFF) lets a soccer lens tick that the fleet's DECLARED
role budget refuses (`low_headroom`) run anyway when the host's MemAvailable covers the reserve plus the tick's own
floor. Only on the declared-budget path; never under a real cgroup. Off must be today's gate exactly.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from syndicate.features.shared import live_lens_loop
from syndicate.features.shared import memory_observability

MIB = 1024 * 1024
REFUSED = {"current_mb": 3622.5, "max_mb": 3072.0, "headroom_mb": -550.5, "min_required_mb": 300.0,
           "sufficient": False, "basis": "reclaimable_cache"}
SUFFICIENT = {"current_mb": 1200.0, "max_mb": 3072.0, "headroom_mb": 1872.0, "min_required_mb": 300.0,
              "sufficient": True, "basis": "reclaimable_cache"}


def _env(**extra: str) -> dict[str, str]:
    base = {key: value for key, value in os.environ.items()
            if key not in ("SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB", "SYNDICATE_SOCCER_LIVE_LENS_MIN_HEADROOM_MB")}
    base.update(extra)
    return base


class SoccerHostReserveTickTests(unittest.TestCase):
    """off != on through the real `_run_live_lens_tick_for_sport`."""

    def _tick(self, env: dict[str, str], *, snapshot: dict | None, host_bytes: int | None, local_active: bool = True):
        builder = Mock(return_value={"date": "2026-11-29", "games": []})
        with patch.dict(os.environ, env, clear=True), patch.dict(
            live_lens_loop._LIVE_LENS_BUILDERS, {"soccer": builder}
        ), patch.dict(live_lens_loop._LIVE_LENS_VALIDATORS, {"soccer": lambda payload: True}), patch.object(
            live_lens_loop, "_soccer_live_lens_headroom_snapshot", return_value=None if snapshot is None else dict(snapshot)
        ), patch.object(
            memory_observability, "host_mem_available_bytes", return_value=host_bytes
        ), patch.object(
            memory_observability, "_local_memory_limit_active", return_value=local_active
        ), patch.object(live_lens_loop, "write_json_file") as mocked_write:
            result = live_lens_loop._run_live_lens_tick_for_sport("soccer", "2026-11-29")
        return result, builder, mocked_write

    def test_off_refused_tick_skips_exactly_as_before(self) -> None:
        result, builder, write = self._tick(_env(), snapshot=REFUSED, host_bytes=8000 * MIB)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "low_headroom")
        self.assertEqual(result["memoryHeadroom"], REFUSED)
        self.assertNotIn("host_override", result["memoryHeadroom"])
        builder.assert_not_called()
        write.assert_not_called()

    def test_on_with_host_room_runs_the_build(self) -> None:
        result, builder, write = self._tick(_env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"),
                                            snapshot=REFUSED, host_bytes=2738 * MIB)
        self.assertTrue(result["ok"])
        builder.assert_called_once_with("2026-11-29")
        write.assert_called_once()
        head = result["memoryHeadroom"]
        self.assertTrue(head["host_override"])
        self.assertTrue(head["sufficient"])
        self.assertFalse(head["declared_sufficient"])
        self.assertEqual(head["host_reserve_mb"], 2048)
        self.assertEqual(head["host_needed_mb"], 2348.0)

    def test_off_differs_from_on_on_the_same_inputs(self) -> None:
        off, off_builder, _ = self._tick(_env(), snapshot=REFUSED, host_bytes=4000 * MIB)
        on, on_builder, _ = self._tick(_env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"),
                                       snapshot=REFUSED, host_bytes=4000 * MIB)
        self.assertNotEqual(off["ok"], on["ok"])
        self.assertEqual(off_builder.call_count, 0)
        self.assertEqual(on_builder.call_count, 1)

    def test_on_without_host_room_still_refuses(self) -> None:
        # 2,347 MB available against 2,048 + 300 = 2,348 needed: one MB short refuses.
        result, builder, write = self._tick(_env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"),
                                            snapshot=REFUSED, host_bytes=2347 * MIB)
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "low_headroom")
        self.assertFalse(result["memoryHeadroom"]["host_override"])
        builder.assert_not_called()
        write.assert_not_called()

    def test_on_host_unreadable_refuses(self) -> None:
        result, builder, _ = self._tick(_env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"),
                                        snapshot=REFUSED, host_bytes=None)
        self.assertFalse(result["ok"])
        self.assertFalse(result["memoryHeadroom"]["host_override"])
        self.assertIsNone(result["memoryHeadroom"]["host_available_mb"])
        builder.assert_not_called()

    def test_on_under_a_real_cgroup_never_overrides(self) -> None:
        result, builder, _ = self._tick(_env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"),
                                        snapshot=REFUSED, host_bytes=8000 * MIB, local_active=False)
        self.assertFalse(result["ok"])
        self.assertNotIn("host_override", result["memoryHeadroom"])
        builder.assert_not_called()

    def test_on_a_sufficient_snapshot_is_untouched(self) -> None:
        result, builder, _ = self._tick(_env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"),
                                        snapshot=SUFFICIENT, host_bytes=100 * MIB)
        self.assertTrue(result["ok"])
        builder.assert_called_once()
        self.assertNotIn("memoryHeadroom", result)

    def test_on_an_unmeasurable_snapshot_proceeds_as_before(self) -> None:
        result, builder, _ = self._tick(_env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"),
                                        snapshot=None, host_bytes=None)
        self.assertTrue(result["ok"])
        builder.assert_called_once()

    def test_other_sports_are_not_reached(self) -> None:
        builder = Mock(return_value={"date": "2026-11-29", "games": []})
        with patch.dict(os.environ, _env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"), clear=True), patch.dict(
            live_lens_loop._LIVE_LENS_BUILDERS, {"mlb": builder}
        ), patch.object(
            live_lens_loop, "_mlb_live_lens_headroom_snapshot", return_value=dict(REFUSED)
        ), patch.object(memory_observability, "host_mem_available_bytes", return_value=8000 * MIB), patch.object(
            memory_observability, "_local_memory_limit_active", return_value=True
        ), patch.object(live_lens_loop, "write_json_file"):
            result = live_lens_loop._run_live_lens_tick_for_sport("mlb", "2026-11-29")
        self.assertFalse(result["ok"])
        self.assertEqual(result["reason"], "low_headroom")
        builder.assert_not_called()


class SoccerHostReserveSwitchTests(unittest.TestCase):
    def test_absent_zero_and_junk_are_off(self) -> None:
        for raw in (None, "", "0", "-5", "abc"):
            env = _env() if raw is None else _env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB=raw)
            with patch.dict(os.environ, env, clear=True):
                self.assertEqual(live_lens_loop._soccer_live_lens_host_reserve_mb(), 0, raw)

    def test_small_values_are_raised_to_the_floor(self) -> None:
        with patch.dict(os.environ, _env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="20"), clear=True):
            self.assertEqual(live_lens_loop._soccer_live_lens_host_reserve_mb(), 1024)
        with patch.dict(os.environ, _env(SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB="2048"), clear=True):
            self.assertEqual(live_lens_loop._soccer_live_lens_host_reserve_mb(), 2048)

    def test_off_returns_the_same_object(self) -> None:
        snap = dict(REFUSED)
        with patch.dict(os.environ, _env(), clear=True):
            self.assertIs(live_lens_loop._soccer_live_lens_host_override(snap), snap)


class HostMemAvailableTests(unittest.TestCase):
    def test_reads_memavailable_in_bytes(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "meminfo"
            path.write_text("MemTotal:       16124372 kB\nMemFree:  100 kB\nMemAvailable:    2738284 kB\n", encoding="ascii")
            self.assertEqual(memory_observability.host_mem_available_bytes(path), 2738284 * 1024)

    def test_missing_or_junk_is_none(self) -> None:
        with TemporaryDirectory() as tmp:
            self.assertIsNone(memory_observability.host_mem_available_bytes(Path(tmp) / "absent"))
            junk = Path(tmp) / "junk"
            junk.write_text("MemAvailable: lots\n", encoding="ascii")
            self.assertIsNone(memory_observability.host_mem_available_bytes(junk))
            none = Path(tmp) / "none"
            none.write_text("MemTotal: 1 kB\n", encoding="ascii")
            self.assertIsNone(memory_observability.host_mem_available_bytes(none))


if __name__ == "__main__":
    unittest.main()
