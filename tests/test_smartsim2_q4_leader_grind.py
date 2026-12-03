"""todo #808 v2: the college Q4 leader grinds (`CalibrationProfile.q4_leader_grind_seconds` / `_min_lead`), lane
ncaaf-q4-leader-grind. DEFAULT OFF.

REACHABILITY FIRST (`model_engine_standard.md`). OFF is byte-identical to the engine before this change: digests pinned
on the pre-change code at `5add5b759` (`.syndicate/findings_2026-12-03_ncaaf_end_of_half_heldout.md`, V2
PRE-REGISTRATION). ON changes a mid-Q4 lead. Then the rule itself, at the function the engine calls.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import replace

import pytest

from syndicate.features.football.sim_engine.smartsim2.calibration_profile import (
    NFL_CALIBRATION_PROFILE_DEFAULT,
    CalibrationProfile,
)
from syndicate.features.football.sim_engine.smartsim2.contracts import SmartSim2SimulationInput
from syndicate.features.football.sim_engine.smartsim2.game_simulator import simulate_game
from syndicate.features.football.sim_engine.smartsim2.ncaaf_calibration_profile import (
    NCAAF_CALIBRATION_PROFILE_DEFAULT,
)
from syndicate.features.football.sim_engine.smartsim2.situation_model import (
    URGENCY_END_GAME_PRESERVATION,
    URGENCY_FOUR_MINUTE,
    URGENCY_NEUTRAL,
    URGENCY_TRAILING,
    classify_urgency,
)

NFL = NFL_CALIBRATION_PROFILE_DEFAULT
NCAAF = NCAAF_CALIBRATION_PROFILE_DEFAULT
EOH = dict(halftime_kickoff=True, q2_urgency_ignores_score=True, end_of_half_clock=True, end_of_half_kneel_out=True,
           end_of_half_clock_by_need=True, q4_kick_waits=True, kneel_out_q4_only=True)
# Home up 14 with 7:00 left and the ball: the state the rule exists for.
LEAD_MID_Q4 = dict(initial_quarter=4, initial_clock_seconds=420, initial_score_home=31, initial_score_away=17,
                   initial_possession_owner="home", initial_field_position=30)

# sha256 over `simulate_game(...).to_dict()` (json, sort_keys), seeds 1..20, from the code BEFORE this change.
PINNED_OFF_DIGESTS = {
    "ncaaf_pregame": "2b2b1a67ebc85873c99b6113b5619a29c68954cb1a66762093bb744b50cb7c36",
    "ncaaf_lead_mid_q4": "5b992cc632b87350308e539243129104d92a46b6ed60a108c2386c998aaa01c4",
    "ncaaf_808_lead_mid_q4": "6a9a327ce025001d5f08d2fc2866125e9fe3378974f349e1a2e698f7d25f9f04",
    "nfl_808_lead_mid_q4": "bf33574da4d91cf76ec370b380aa901734afc36fc38a52bbd726d5cec81c6b23",
}


def _digest(profile: CalibrationProfile, **kw) -> str:
    h = hashlib.sha256()
    for seed in range(1, 21):
        inp = SmartSim2SimulationInput(home_team="H", away_team="A", seed=seed, home_offense_rating=0.1,
                                       away_defense_rating=-0.05, **kw)
        h.update(json.dumps(simulate_game(inp, profile=profile).to_dict(), sort_keys=True).encode())
    return h.hexdigest()


@pytest.mark.parametrize("name,profile,kw", [
    ("ncaaf_pregame", NCAAF, {}),
    ("ncaaf_lead_mid_q4", NCAAF, LEAD_MID_Q4),
    ("ncaaf_808_lead_mid_q4", replace(NCAAF, **EOH), LEAD_MID_Q4),
    ("nfl_808_lead_mid_q4", replace(NFL, **EOH), LEAD_MID_Q4),
])
def test_REACHABILITY_off_is_byte_identical_to_the_pre_change_engine(name, profile, kw):
    assert profile.q4_leader_grind_seconds is None
    assert _digest(profile, **kw) == PINNED_OFF_DIGESTS[name]


def test_REACHABILITY_on_changes_a_mid_q4_lead():
    on = replace(NCAAF, **EOH, q4_leader_grind_seconds=480, q4_leader_grind_min_lead=9)
    assert _digest(on, **LEAD_MID_Q4) != PINNED_OFF_DIGESTS["ncaaf_808_lead_mid_q4"]


def test_REACHABILITY_min_lead_alone_is_inert():
    # The min lead is read only when the seconds are set.
    assert _digest(replace(NCAAF, **EOH, q4_leader_grind_min_lead=1), **LEAD_MID_Q4) == \
        PINNED_OFF_DIGESTS["ncaaf_808_lead_mid_q4"]


def test_profile_carries_the_switch_in_to_dict():
    d = replace(NCAAF, q4_leader_grind_seconds=360, q4_leader_grind_min_lead=15).to_dict()
    assert d["q4_leader_grind_seconds"] == 360 and d["q4_leader_grind_min_lead"] == 15


# --------------------------------------------------------------------------
# THE RULE, at `classify_urgency`
# --------------------------------------------------------------------------

def _u(quarter, secs, diff, grind=(480, 9)):
    return classify_urgency(quarter=quarter, seconds_remaining=secs, score_differential=diff, yardline=30,
                            leader_grind=grind)


def test_leader_up_enough_inside_the_window_grinds():
    assert _u(4, 420, 14) == URGENCY_FOUR_MINUTE
    assert _u(4, 480, 9) == URGENCY_FOUR_MINUTE


def test_outside_the_window_lead_too_small_or_not_q4_is_unchanged():
    assert _u(4, 481, 14) == URGENCY_NEUTRAL
    assert _u(4, 420, 8) == URGENCY_NEUTRAL
    assert _u(3, 420, 21) == URGENCY_NEUTRAL
    assert _u(5, 420, 21) == _u(5, 420, 21, grind=None)


def test_existing_states_keep_precedence():
    assert _u(4, 140, 14) == URGENCY_END_GAME_PRESERVATION
    assert _u(4, 300, -10) == URGENCY_TRAILING
    assert _u(4, 420, 14, grind=None) == URGENCY_NEUTRAL
