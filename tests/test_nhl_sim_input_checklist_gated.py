"""nhl_sim_input_checklist: a gated special_teams read is a note while its gate is CLOSED and a failure once open."""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("nhl_sim_input_checklist_t", REPO / "scripts" / "nhl_sim_input_checklist.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class GatedReadTest(unittest.TestCase):
    def setUp(self) -> None:
        self.m = _load()

    def test_production_default_gate_is_closed(self) -> None:
        with mock.patch.dict(os.environ, {"SYNDICATE_NHL_PP_TIME_MODEL": ""}):
            self.assertFalse(self.m._gate_open("committed_per_game_recent"))

    def test_env_alone_does_not_open_it(self) -> None:
        # per_minor with the default pp_rate_source="season" still never reads the recent rate
        with mock.patch.dict(os.environ, {"SYNDICATE_NHL_PP_TIME_MODEL": "per_minor"}):
            self.assertFalse(self.m._gate_open("committed_per_game_recent"))

    def test_open_gate_fails_as_usual(self) -> None:
        self.m.GATED_SPECIAL_TEAMS_READS["committed_per_game_recent"] = (lambda: True, "x")
        self.assertTrue(self.m._gate_open("committed_per_game_recent"))

    def test_gate_error_counts_as_open(self) -> None:
        def boom():
            raise RuntimeError("cannot resolve")
        self.m.GATED_SPECIAL_TEAMS_READS["committed_per_game_recent"] = (boom, "x")
        self.assertTrue(self.m._gate_open("committed_per_game_recent"))

    def test_ungated_key_is_always_open(self) -> None:
        self.assertTrue(self.m._gate_open("pp_pct"))


if __name__ == "__main__":
    unittest.main()
