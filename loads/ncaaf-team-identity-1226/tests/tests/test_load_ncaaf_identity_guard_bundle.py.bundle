"""Proof for load bundle ncaaf-team-identity-1226 (PR 520 cards.py + PR 578's stale-kickoff guard in layer2_board.py).

PR 520 lets an NCAAF row carry a live game state. Before it, no NCAAF row did, so the shortlist's stale-kickoff cut (a market cannot be pregame more than
2 hours past its own kickoff) applied to every NCAAF row. A state exempts a row from that cut, so a row still priced on the PREGAME sim view would start
surviving into the last hour of a game. The guard keeps the cut for exactly those rows (sport ncaaf, a sim view that is not `live_*`), default on.
These tests run against the bundle's layer2_board.py and need nothing else from the tree.
"""
from __future__ import annotations

import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from syndicate.features.shared import layer2_board
from syndicate.features.shared.layer2_board import select_shortlist

_NOW = datetime(2026, 8, 8, 18, 0, tzinfo=timezone.utc)
_SWITCH = "SYNDICATE_SHORTLIST_STALE_KICKOFF_NCAAF_PREGAME_VIEW"


def _row(hours_ago: float, *, state="live", sport="ncaaf", sim_view="agrees") -> dict:
    started = (_NOW - timedelta(hours=hours_ago)).isoformat().replace("+00:00", "Z")
    row = {
        "sport": sport,
        "kind": "game",
        "ev_pct": 3.0,
        "commence_time": started,
        "market_state": "pregame",
        "quote": {"book_age_seconds": 3600.0},
        "score": {"score": 3.0},
        "sim_view": sim_view,
    }
    if state is not None:
        row["game"] = {"state": state}
    return row


class StaleKickoffGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self._env = mock.patch.dict(os.environ, {}, clear=False)
        self._env.start()
        os.environ.pop(_SWITCH, None)

    def tearDown(self) -> None:
        self._env.stop()

    def test_ncaaf_live_state_with_pregame_model_view_is_cut_after_the_ceiling(self) -> None:
        out = select_shortlist([_row(5.0)], now=_NOW)
        self.assertEqual(out["rows_stale_kickoff"], 1)
        self.assertEqual(len(out["rows"]), 0)

    def test_a_live_model_view_keeps_its_row(self) -> None:
        out = select_shortlist([_row(5.0, sim_view="live_agrees")], now=_NOW)
        self.assertEqual(len(out["rows"]), 1)

    def test_another_sport_with_a_state_is_still_left_to_the_gate(self) -> None:
        out = select_shortlist([_row(5.0, sport="mlb")], now=_NOW)
        self.assertEqual(len(out["rows"]), 1)

    def test_an_ncaaf_row_inside_the_ceiling_survives(self) -> None:
        out = select_shortlist([_row(1.5)], now=_NOW)
        self.assertEqual(len(out["rows"]), 1)

    def test_no_state_still_cuts_exactly_as_before(self) -> None:
        out = select_shortlist([_row(5.0, state=None, sport="mlb", sim_view="")], now=_NOW)
        self.assertEqual(out["rows_stale_kickoff"], 1)

    def test_the_off_switch_restores_the_exemption(self) -> None:
        with mock.patch.dict(os.environ, {_SWITCH: "off"}):
            self.assertEqual(len(select_shortlist([_row(5.0)], now=_NOW)["rows"]), 1)

    def test_unpriced_views_are_not_pregame_views(self) -> None:
        for view in ("", "unpriced", "none"):
            self.assertFalse(layer2_board._stale_kickoff_applies_despite_state(_row(5.0, sim_view=view)))


class WorkerSafetyTests(unittest.TestCase):
    def test_the_guard_reads_only_its_row_and_one_env_key_and_writes_nothing(self) -> None:
        row = _row(5.0)
        before = dict(row)
        layer2_board._stale_kickoff_applies_despite_state(row)
        self.assertEqual(row, before)
        source = Path(layer2_board.__file__).read_text(encoding="utf-8")
        start = source.index("def _stale_kickoff_applies_despite_state")
        body = source[start: source.index("\ndef ", start + 10)]
        for banned in ("open(", "write", "requests", "subprocess", "print("):
            self.assertNotIn(banned, body)

    def test_the_module_imports_cleanly_in_a_fresh_interpreter_under_worker_settings(self) -> None:
        env = dict(os.environ, SYNDICATE_HOSTED="true", SYNDICATE_SERVICE_NAME="local-refresh-worker")
        code = "import syndicate.features.shared.layer2_board as m; assert callable(m._stale_kickoff_applies_despite_state)"
        result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=240)
        self.assertEqual(result.returncode, 0, result.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
