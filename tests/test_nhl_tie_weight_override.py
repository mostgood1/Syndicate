"""SYNDICATE_NHL_TIE_WEIGHT: a default-off override of the game-market regulation-tie weight.

Lane `nhl-period-lines` 2026-12-08. Absent means the fitted calibration, byte-identical. A set value
reaches the sim (reachability: off != on) and lowers the regulation tie when it is below the fit.
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

from syndicate.features.nhl.sim_engine.hockeysim import (
    HockeyGameFeatures,
    HockeyMarketLines,
    HockeyTeamFeatures,
    build_game_prediction,
)
from syndicate.features.nhl.sim_engine.hockeysim.adapters import (
    NHL_GAME_MARKET_CALIBRATION,
    TIE_WEIGHT_ENV,
    game_market_calibration,
    tie_weight_override,
)


def _game() -> HockeyGameFeatures:
    return HockeyGameFeatures(
        game_pk="2026020001",
        date="2026-12-08",
        home=HockeyTeamFeatures(name="HOME", period_goal_lambdas=(1.0, 1.05, 1.1), goals_per_60=3.1),
        away=HockeyTeamFeatures(name="AWAY", period_goal_lambdas=(0.95, 1.0, 1.05), goals_per_60=3.0),
        market=HockeyMarketLines(total_line=6.5, puck_line=-1.5),
    )


def _env(**kv):
    env = {k: v for k, v in os.environ.items() if k not in (TIE_WEIGHT_ENV, "SYNDICATE_NHL_TEAM_GOAL_PMFS",
                                                             "SYNDICATE_NHL_GAME_MARKET_CALIBRATION")}
    env.update(kv)
    return mock.patch.dict(os.environ, env, clear=True)


class TieWeightOverrideTest(unittest.TestCase):
    def test_absent_is_the_fit(self) -> None:
        with _env():
            self.assertIsNone(tie_weight_override())
            self.assertEqual(game_market_calibration(), dict(NHL_GAME_MARKET_CALIBRATION))

    def test_bad_values_fall_back_to_the_fit(self) -> None:
        for raw in ("", "  ", "abc", "nan", "inf", "-0.1", "2.5"):
            with self.subTest(raw=raw), _env(**{TIE_WEIGHT_ENV: raw}):
                self.assertIsNone(tie_weight_override())
                self.assertEqual(game_market_calibration()["tie_weight"], NHL_GAME_MARKET_CALIBRATION["tie_weight"])

    def test_value_overrides_only_tie_weight(self) -> None:
        with _env(**{TIE_WEIGHT_ENV: "0.4"}):
            cal = game_market_calibration()
        self.assertEqual(cal["tie_weight"], 0.4)
        for k, v in NHL_GAME_MARKET_CALIBRATION.items():
            if k != "tie_weight":
                self.assertEqual(cal[k], v)

    def test_legacy_switch_wins(self) -> None:
        with _env(**{TIE_WEIGHT_ENV: "0.4", "SYNDICATE_NHL_GAME_MARKET_CALIBRATION": "off"}):
            self.assertEqual(game_market_calibration()["tie_weight"], 0.0)

    def test_reachability_off_differs_from_on(self) -> None:
        with _env(SYNDICATE_NHL_TEAM_GOAL_PMFS="1"):
            off = build_game_prediction(_game(), n_sims=20000)
        with _env(SYNDICATE_NHL_TEAM_GOAL_PMFS="1", **{TIE_WEIGHT_ENV: "0.4"}):
            on = build_game_prediction(_game(), n_sims=20000)
        tie_off = off.team_goal_pmfs["reg"]["tie"]
        tie_on = on.team_goal_pmfs["reg"]["tie"]
        self.assertLess(tie_on, tie_off - 0.02)
        self.assertNotEqual(off.p_home_ml, on.p_home_ml)
        self.assertAlmostEqual(sum(on.team_goal_pmfs["reg"].values()), 1.0, places=9)

    def test_absent_is_byte_identical(self) -> None:
        with _env():
            a = build_game_prediction(_game(), n_sims=5000)
        with _env(**{TIE_WEIGHT_ENV: "garbage"}):
            b = build_game_prediction(_game(), n_sims=5000)
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
