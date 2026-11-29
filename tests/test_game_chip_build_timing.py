"""`GAME_CHIPS_INLINE_BUILD`: per-sport wall and thread CPU for a chip build inside a web request
(lane past-date-chips-latency, 2026-11-29).

On 11-28 three browser loads of a past date's full board took 68-80 s and the log could not say which sport
held the time: only some providers print, none prints a pid, and two web workers interleave. The line gives each
stage `[wall_ms, thread_cpu_ms, chips]`; wall minus CPU is time the request thread waited (another thread's
interpreter lock, a GC pause, I/O). Builds outside a request (the worker's publisher, web's background restate)
and the book grid's lean builds do not print.
"""

from __future__ import annotations

import json
import os
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from syndicate.features.shared import game_chip_scoreboard as gcs


class _Provider:
    def __init__(self, games, delay=0.0):
        self._games, self._delay = games, delay

    def resolve_context(self, requested_date=None):
        return SimpleNamespace(context_label="test")

    def is_active(self, today_value=None, context_label=None):
        return False

    def games(self, context, is_active_today=False, include_upcoming=False):
        if self._delay:
            time.sleep(self._delay)  # waiting, not CPU: wall rises, thread CPU does not
        return list(self._games)


def _game(key):
    return {"game_id": key, "away_team": "AAA", "home_team": "BBB", "status": "scheduled"}


@pytest.fixture()
def providers():
    table = {"nba": _Provider([_game("n1"), _game("n2")], delay=0.05), "nhl": _Provider([_game("h1")])}
    with patch("syndicate.features.shared.sport_data_provider.get_sport_data_provider", side_effect=table.get), \
         patch.object(gcs, "_attach_board_plays", lambda *a, **k: None), \
         patch.object(gcs, "_attach_intervals", lambda *a, **k: None):
        yield table


def _timing_lines(text):
    return [json.loads(line.split(" ", 1)[1]) for line in text.splitlines() if line.startswith("GAME_CHIPS_INLINE_BUILD ")]


def test_a_request_build_prints_per_sport_wall_and_cpu(providers, capsys):
    from flask import Flask

    with Flask(__name__).test_request_context("/api/board/game-chips?date=2026-11-27"):
        chips = gcs._build_game_chips_uncached("2026-11-27", ("nba", "nhl"), ("t1",), time.monotonic())
    lines = _timing_lines(capsys.readouterr().out)
    assert len(lines) == 1
    line = lines[0]
    assert line["date"] == "2026-11-27"
    assert line["pid"] == os.getpid()
    assert line["chips"] == len(chips) == 3
    assert set(line["stages"]) == {"nba", "nhl", "attach"}
    nba_wall, nba_cpu, nba_chips = line["stages"]["nba"]
    assert nba_chips == 2
    assert nba_wall >= 40, "the provider slept 50 ms"
    assert nba_cpu < nba_wall, "a sleep is wall, not this thread's CPU"
    assert line["wait_ms"] == max(0, line["wall_ms"] - line["cpu_ms"])


def test_a_build_outside_a_request_does_not_print(providers, capsys):
    # The worker's publisher and web's background restate build chips too; this line is for the request path.
    gcs._build_game_chips_uncached("2026-11-27", ("nba", "nhl"), ("t2",), time.monotonic())
    assert _timing_lines(capsys.readouterr().out) == []


def test_a_lean_build_does_not_print(providers, capsys):
    from flask import Flask

    with Flask(__name__).test_request_context("/"):
        gcs._build_game_chips_uncached("2026-11-27", ("nba",), ("t3",), time.monotonic(), lean=True)
    assert _timing_lines(capsys.readouterr().out) == []


def test_the_chips_are_the_same_with_and_without_timing(providers, capsys):
    from flask import Flask

    plain = gcs._build_game_chips_uncached("2026-11-27", ("nba", "nhl"), ("t4",), time.monotonic())
    with Flask(__name__).test_request_context("/"):
        timed = gcs._build_game_chips_uncached("2026-11-27", ("nba", "nhl"), ("t5",), time.monotonic())
    assert plain == timed
