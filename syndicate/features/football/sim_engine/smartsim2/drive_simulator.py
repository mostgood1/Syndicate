from __future__ import annotations

from dataclasses import replace
from random import Random
from typing import Any

from syndicate.features.football.sim_engine.smartsim2.calibration_profile import CalibrationProfile
from syndicate.features.football.sim_engine.smartsim2.calibration_profile import NFL_CALIBRATION_PROFILE
from syndicate.features.football.sim_engine.smartsim2.contracts import DriveResult
from syndicate.features.football.sim_engine.smartsim2.contracts import PossessionOutcome
from syndicate.features.football.sim_engine.smartsim2.contracts import PossessionState
from syndicate.features.football.sim_engine.smartsim2.contracts import PossessionStepResult
from syndicate.features.football.sim_engine.smartsim2.contracts import SmartSim2SimulationInput
from syndicate.features.football.sim_engine.smartsim2.drive_priors import build_drive_priors
from syndicate.features.football.sim_engine.smartsim2.play_simulator import PlayResult
from syndicate.features.football.sim_engine.smartsim2.play_simulator import simulate_play
from syndicate.features.football.sim_engine.smartsim2.play_state import PlayState
from syndicate.features.football.sim_engine.smartsim2.play_state import apply_situation_context
from syndicate.features.football.sim_engine.smartsim2.play_state import build_play_state_from_possession_state
from syndicate.features.football.sim_engine.smartsim2.possession_state import advance_possession_clock
from syndicate.features.football.sim_engine.smartsim2.situation_model import END_OF_HALF_WINDOW_SECONDS
from syndicate.features.football.sim_engine.smartsim2.situation_model import TRUE_FIELD_GOAL_RANGE_YARDLINE
from syndicate.features.football.sim_engine.smartsim2.situation_model import URGENCY_TRAILING
from syndicate.features.football.sim_engine.smartsim2.situation_model import URGENCY_TWO_MINUTE
from syndicate.features.football.sim_engine.smartsim2.situation_model import classify_situation
from syndicate.features.football.sim_engine.smartsim2.situation_model import classify_urgency
from syndicate.features.football.sim_engine.smartsim2.situation_model import end_of_half_bucket
from syndicate.features.football.sim_engine.smartsim2.situation_model import end_of_half_clock_table
from syndicate.features.football.sim_engine.smartsim2.situation_model import end_of_half_mode
from syndicate.features.football.sim_engine.smartsim2.situation_model import end_of_half_zone
from syndicate.features.football.sim_engine.smartsim2.situation_model import URGENCY_END_GAME_PRESERVATION
from syndicate.features.football.sim_engine.smartsim2.situation_model import URGENCY_HALFTIME_PRESERVATION
from syndicate.features.football.sim_engine.smartsim2.situation_model import fourth_down_buckets
from syndicate.features.football.sim_engine.smartsim2.situation_model import fourth_down_table
from syndicate.features.football.sim_engine.smartsim2.situation_model import non_offensive_rates


def _leader_grind(profile: CalibrationProfile) -> tuple[int, int] | None:
    """todo #808 v2: (seconds, min_lead) when `q4_leader_grind_seconds` is set, else None (off)."""
    seconds = getattr(profile, "q4_leader_grind_seconds", None)
    if seconds is None:
        return None
    return int(seconds), int(getattr(profile, "q4_leader_grind_min_lead", 9))


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# ---------------------------------------------------------------------------
# THE END-OF-HALF CLOCK -- todo #808, `CalibrationProfile.end_of_half_clock`.
#
# Every step below is first simulated exactly as before (same outcome, same rng
# draws); `_end_of_half_clock` then RE-TIMES it when it sits at the end of a half.
# OFF it returns its arguments untouched and draws nothing, which is what keeps
# the OFF stream byte-identical. ON, in regulation Q2 and Q4 only:
#
#   * a step that starts above the window and would end inside it stops at the
#     window (the NFL two-minute warning), or right after its live play when the
#     play itself crosses 2:00;
#   * a step that starts inside the window takes its clock from the measured
#     table: drive-ending steps run to the next team's first snap; an incompletion
#     or a no-play penalty stops the clock; an in-bounds snap goes out of bounds at
#     the measured rate, else the offense or the defense may call a timeout (while
#     it has one), else (NCAAF) a first down stops it, else the clock runs for the
#     offense's urgency mode.
# ---------------------------------------------------------------------------
_END_OF_HALF_DRIVE_END = {
    PossessionOutcome.TOUCHDOWN: "td",
    PossessionOutcome.FIELD_GOAL: "fg_good",
    PossessionOutcome.MISSED_FIELD_GOAL: "fg_miss",
    PossessionOutcome.PUNT: "punt",
    PossessionOutcome.TURNOVER: "turnover",
    PossessionOutcome.TURNOVER_ON_DOWNS: "tod",
    PossessionOutcome.SAFETY: "safety",
}
_END_OF_HALF_OOB_ELIGIBLE = {PossessionOutcome.GAIN, PossessionOutcome.EXPLOSIVE_GAIN}


def _clock_draw(rng: Random, mean_sd: tuple[float, float]) -> int:
    """Whole seconds from a gamma with the cell's measured mean and sd (positive, mean-preserving)."""
    mean, sd = float(mean_sd[0]), float(mean_sd[1])
    if sd <= 0.0:
        return max(1, int(round(mean)))
    shape = (mean / sd) ** 2
    return max(1, int(round(rng.gammavariate(shape, mean / shape))))


def _end_of_half_clock(
    start: PossessionState,
    step: PossessionStepResult,
    end_state: PossessionState,
    *,
    terminal: PossessionOutcome | None,
    rng: Random,
    profile: CalibrationProfile,
    simulation_input: SmartSim2SimulationInput,
    kneel: bool = False,
    info: dict | None = None,
) -> tuple[PossessionStepResult, PossessionState]:
    """Re-time one step at the end of a half (see the block comment above).

    v2 (`end_of_half_clock_by_need`, `end_of_half_kneel_out`; pre-registered `9affd0cba`):
    every cell is keyed by quarter; `kneel=True` times a kneel (no out-of-bounds, no
    offense timeout; the defense may call one at its measured rate); with the by-need
    switch the offense's timeout rate in hurry mode is keyed on field position, and an
    offense out of timeouts in the last 60 s may spike -- the play then takes the
    measured time to the spike and `info["spike"]` is set for the caller to add the
    spike step.
    """
    if not profile.end_of_half_clock:
        return step, end_state
    quarter = int(start.quarter)
    half_end_quarters = (simulation_input.quarters // 2, simulation_input.quarters)
    if quarter not in half_end_quarters:
        return step, end_state
    table = end_of_half_clock_table(profile.name)
    window = END_OF_HALF_WINDOW_SECONDS
    clock = int(start.clock_remaining)
    natural = int(step.clock_consumed)
    timeouts_home, timeouts_away = end_state.timeouts_home, end_state.timeouts_away
    q_key = "2" if quarter == half_end_quarters[0] else "4"
    delta = table["delta"]
    by_bucket = table["delta_by_bucket"]
    offense_home = start.possession_owner == "home"
    off_left = (timeouts_home if offense_home else timeouts_away) or 0
    def_left = (timeouts_away if offense_home else timeouts_home) or 0
    diff = _owner_score_differential(start)
    b = end_of_half_bucket(min(clock, window))
    trail_key = f"{q_key}_{'trail' if diff >= 0 else 'lead'}"

    if kneel:
        if def_left >= 1 and rng.random() < table["p_to_def"][trail_key][b]:
            consumed = _clock_draw(rng, by_bucket[f"{q_key}_to_def"][b])
            if offense_home:
                timeouts_away = def_left - 1
            else:
                timeouts_home = def_left - 1
        else:
            consumed = _clock_draw(rng, delta[f"{q_key}_kneel"])
        if table["two_minute_warning"] and clock > window and clock - consumed < window:
            consumed = max(clock - window, int(round(table["kneel_live"])))
    elif clock > window:
        if not table["two_minute_warning"] or clock - natural >= window:
            return step, end_state
        consumed = min(natural, max(clock - window, int(round(table["live_seconds"]))))
    else:
        category = _END_OF_HALF_DRIVE_END.get(terminal) if terminal is not None else None
        if category is None and step.outcome == PossessionOutcome.PENALTY:
            category = "penalty"
        elif category is None and step.outcome == PossessionOutcome.INCOMPLETE_PASS:
            category = "incomplete"
        if category is not None:
            consumed = _clock_draw(rng, delta[category])
        else:
            # An in-bounds snap: gain, explosive gain, sack, or a fourth-down conversion.
            mode = end_of_half_mode(classify_urgency(
                quarter=quarter, seconds_remaining=clock, score_differential=diff,
                yardline=start.field_position, q2_ignores_score=profile.q2_urgency_ignores_score,
                concede_deficit=profile.trailing_concede_deficit,
                leader_grind=_leader_grind(profile),
            ))
            qm = f"{q_key}_{mode}"
            by_need = profile.end_of_half_clock_by_need and mode == "hurry"
            zone = end_of_half_zone(start.field_position)
            p_off = table["p_to_off_need"][f"{q_key}_{zone}"][b] if by_need else table["p_to_off"][qm][b]
            if step.outcome in _END_OF_HALF_OOB_ELIGIBLE and rng.random() < table["p_oob"][qm][b]:
                consumed = _clock_draw(rng, delta["oob"])
            elif off_left >= 1 and rng.random() < p_off:
                consumed = _clock_draw(rng, by_bucket[f"{q_key}_to_off"][b])
                if offense_home:
                    timeouts_home = off_left - 1
                else:
                    timeouts_away = off_left - 1
            elif def_left >= 1 and rng.random() < table["p_to_def"][trail_key][b]:
                consumed = _clock_draw(rng, by_bucket[f"{q_key}_to_def"][b])
                if offense_home:
                    timeouts_away = def_left - 1
                else:
                    timeouts_home = def_left - 1
            elif table["first_down_stop"] and step.yards_gained >= start.distance:
                consumed = _clock_draw(rng, delta["first_down"])
            elif (by_need and off_left == 0 and b <= 1 and end_state.down <= 3
                  and rng.random() < table["p_spike"][f"{q_key}_{zone}"]):
                consumed = _clock_draw(rng, delta["to_spike"])
                if info is not None:
                    info["spike"] = True
            else:
                consumed = _clock_draw(rng, by_bucket[f"{q_key}_run_{mode}"][b])
    consumed = max(0, min(clock, int(consumed)))
    end_state = replace(end_state, clock_remaining=max(0, clock - consumed),
                        timeouts_home=timeouts_home, timeouts_away=timeouts_away)
    return replace(step, clock_consumed=consumed, end_state=end_state), end_state


def _kick_waits(state: PossessionState, profile: CalibrationProfile) -> bool:
    """todo #808 v1 Amendment 3 (Q2: `q2_urgency_ignores_score` + `end_of_half_clock`)
    and v2 `q4_kick_waits` (Q4: + `end_of_half_clock`).

    An urgency field goal on downs 1-3 waits until one more running-clock play could
    end the half: the clock table's own last-bucket running time for the quarter.
    The league never kicks on an early down before the last 30 s (139 Q2 attempts in
    2024-25, median 3 s left, max 11 s); the <= 90 s gate kicked on 1st down at 1:25.
    4th down is unchanged. Draws nothing, so it cannot move the rng stream."""
    if not profile.end_of_half_clock or state.down >= 4:
        return False
    if state.quarter == 2 and profile.q2_urgency_ignores_score:
        key = "2_run_hurry"
    elif state.quarter == 4 and profile.q4_kick_waits:
        key = "4_run_hurry"
    else:
        return False
    run_hurry_last = end_of_half_clock_table(profile.name)["delta_by_bucket"][key][0][0]
    return state.clock_remaining > run_hurry_last


def _can_kneel_out(state: PossessionState, urgency: str, profile: CalibrationProfile,
                   simulation_input: SmartSim2SimulationInput) -> bool:
    """v2 `end_of_half_kneel_out`: a preservation offense kneels when kneeling runs out the
    clock even if the defense stops every kneel it can:
    `clock <= 40 * max(0, downs_left - defense_timeouts) + kneel_live * downs_left`,
    `downs_left = 5 - down` (40 s = the play clock, a rule; `kneel_live` = the measured
    snap-and-down time, Amendment 4). v3 `kneel_out_q4_only`: the game's last
    regulation quarter only. Draws nothing."""
    if not (profile.end_of_half_kneel_out and profile.end_of_half_clock):
        return False
    if urgency not in (URGENCY_END_GAME_PRESERVATION, URGENCY_HALFTIME_PRESERVATION):
        return False
    if int(state.quarter) not in (simulation_input.quarters // 2, simulation_input.quarters):
        return False
    if profile.kneel_out_q4_only and int(state.quarter) != simulation_input.quarters:
        return False
    defense_left = (state.timeouts_away if state.possession_owner == "home" else state.timeouts_home) or 0
    downs_left = 5 - int(state.down)
    kneel_live = float(end_of_half_clock_table(profile.name)["kneel_live"])
    return state.clock_remaining <= 40 * max(0, downs_left - defense_left) + kneel_live * downs_left


def _play_state_at(play_state: PlayState, seconds_remaining: int) -> PlayState:
    """The play state with a re-timed clock and its situation re-read (end-of-half clock only)."""
    updated = replace(play_state, seconds_remaining=max(0, int(seconds_remaining)))
    return apply_situation_context(updated, classify_situation(updated))


def _play_terminal_outcome(result: PlayResult) -> PossessionOutcome:
    if result.terminal_drive_outcome is not None:
        return result.terminal_drive_outcome
    return PossessionOutcome(result.outcome.value)


def _change_of_possession_spot(state: PossessionState, spot: int) -> int:
    return max(1, min(99, int(spot)))


def _punt_decision(
    state: PossessionState,
    priors: Any,
    rng: Random,
    profile: CalibrationProfile = NFL_CALIBRATION_PROFILE,
) -> bool:
    if state.down < 4:
        return False
    distance_factor = max(0.0, min(1.0, (state.distance - 3) / 10.0))
    # Neutral 4th-and-short aggression: real offenses go for it on short
    # distance around midfield instead of always punting.
    if state.distance <= 3 and state.field_position >= 42:
        return rng.random() < profile.fourth_down_short_distance_punt_probability
    if state.distance <= 6 and state.field_position >= 55:
        return rng.random() < profile.fourth_down_mid_distance_punt_probability
    if state.field_position < 40:
        return True
    if state.field_position < 55:
        return rng.random() < profile.fourth_down_midfield_punt_probability
    if state.field_position < TRUE_FIELD_GOAL_RANGE_YARDLINE:
        return rng.random() < profile.fourth_down_range_approach_punt_base + distance_factor * profile.fourth_down_range_approach_punt_scale
    # In true field-goal range and the field-goal attempt was already declined:
    # long distance still pins with a short punt, short distance goes for it.
    return rng.random() < profile.fourth_down_in_range_punt_base + distance_factor * profile.fourth_down_in_range_punt_scale


def _punt_result(state: PossessionState, priors: Any, rng: Random) -> tuple[PossessionState, int, int, bool]:
    gross_distance = max(24, min(67, int(round(rng.normalvariate(42.0 + priors.punt_probability * 10.0, 7.0)))))
    return_yards = max(0, min(28, int(round(rng.normalvariate(4.0 + priors.explosive_play_probability * 8.0, 5.0)))))
    gross_landing_spot = max(1, min(99, state.field_position + gross_distance))
    touchback = gross_landing_spot >= 100 or (gross_landing_spot >= 96 and rng.random() < 0.7)

    if touchback:
        next_spot = 25
    else:
        net_spot = gross_landing_spot - return_yards
        next_spot = max(1, min(99, 100 - net_spot))

    end_state = replace(
        state,
        field_position=next_spot,
        down=1,
        distance=10,
        possession_owner="away" if state.possession_owner == "home" else "home",
        drive_index=state.drive_index + 1,
        possession_index=state.possession_index + 1,
    )
    net_yards = max(0, gross_distance - return_yards)
    return end_state, gross_distance, net_yards, touchback


def _other(owner: str) -> str:
    return "away" if owner == "home" else "home"


def _add_points(state: PossessionState, team: str, points: int) -> PossessionState:
    if team == "home":
        return replace(state, score_home=state.score_home + points)
    return replace(state, score_away=state.score_away + points)


def _return_touchdown(state: PossessionState, outcome: PossessionOutcome, rng: Random, profile: CalibrationProfile) -> PossessionState:
    """H3: the team that just GAINED the ball (turnover, punt, or the kickoff after
    a score) returns it for a touchdown, then kicks off to the other side. `state`
    is the drive's end state, so its owner is already the returning team."""
    rates = non_offensive_rates(profile.name)
    if outcome == PossessionOutcome.TURNOVER:
        p = rates["def_td"]
    elif outcome == PossessionOutcome.PUNT:
        p = rates["punt_ret_td"]
    elif outcome in (PossessionOutcome.TOUCHDOWN, PossessionOutcome.FIELD_GOAL) and state.clock_remaining > 0:
        p = rates["ko_ret_td"]           # no kickoff once the clock has run out
    else:
        return state
    if rng.random() >= p:
        return state
    scorer = state.possession_owner
    state = _add_points(state, scorer, 7)
    return replace(state, possession_owner=_other(scorer), field_position=25, down=1, distance=10,
                   drive_index=state.drive_index + 1, possession_index=state.possession_index + 1)


def _fourth_down_draw(state: PossessionState, rng: Random, profile: CalibrationProfile) -> str:
    """go / fg / punt from the measured table (H2). One rng draw; ON only."""
    fp_bucket, togo_bucket = fourth_down_buckets(state.field_position, state.distance)
    p_go, p_fg, _p_punt = fourth_down_table(profile.name)["decision"][(fp_bucket, togo_bucket)]
    roll = rng.random()
    if roll < p_go:
        return "go"
    return "fg" if roll < p_go + p_fg else "punt"


def _fourth_down_conversion(state: PossessionState, profile: CalibrationProfile) -> float:
    """Measured P(first down or TD | go, to-go bucket) (H2)."""
    _fp_bucket, togo_bucket = fourth_down_buckets(state.field_position, state.distance)
    return float(fourth_down_table(profile.name)["conversion"][togo_bucket])


def _field_goal_decision(
    state: PossessionState,
    priors: Any,
    rng: Random,
    profile: CalibrationProfile = NFL_CALIBRATION_PROFILE,
) -> bool:
    if state.down < 4:
        return False
    if state.field_position >= TRUE_FIELD_GOAL_RANGE_YARDLINE - 3:
        if state.field_position < TRUE_FIELD_GOAL_RANGE_YARDLINE:
            # Long-range fringe (53-55 yard kicks): attempted, but not routine.
            return rng.random() < profile.field_goal_attempt_fringe_probability
        attempt_probability = _clamp(
            profile.field_goal_attempt_base_probability + (state.field_position - TRUE_FIELD_GOAL_RANGE_YARDLINE) * profile.field_goal_attempt_distance_scale,
            profile.field_goal_attempt_base_probability,
            0.97,
        )
        return rng.random() < attempt_probability
    return False


def _field_goal_make_probability(state: PossessionState, profile: CalibrationProfile = NFL_CALIBRATION_PROFILE) -> float:
    kick_distance = 17 + max(0, 100 - state.field_position)
    return _clamp(
        profile.field_goal_make_base - max(0.0, kick_distance - 25.0) * profile.field_goal_make_distance_penalty,
        profile.field_goal_make_floor,
        profile.field_goal_make_ceiling,
    )


def _missed_field_goal_result(state: PossessionState, clock_consumed: int) -> PossessionState:
    next_spot = _change_of_possession_spot(state, 100 - state.field_position)
    return replace(
        state,
        field_position=next_spot,
        down=1,
        distance=10,
        clock_remaining=max(0, state.clock_remaining - clock_consumed),
        possession_owner="away" if state.possession_owner == "home" else "home",
        drive_index=state.drive_index + 1,
        possession_index=state.possession_index + 1,
    )


def _owner_score_differential(state: PossessionState) -> int:
    if state.possession_owner == "home":
        return state.score_home - state.score_away
    return state.score_away - state.score_home


def _execute_field_goal(
    state: PossessionState,
    priors: Any,
    rng: Random,
    step_index: int,
    *,
    urgency_kick: bool = False,
    profile: CalibrationProfile = NFL_CALIBRATION_PROFILE,
) -> tuple[PossessionStepResult, PossessionState, PossessionOutcome, int]:
    if urgency_kick:
        clock_consumed = min(state.clock_remaining, 5)
    else:
        clock_consumed = min(state.clock_remaining, max(4, int(round(rng.normalvariate(priors.expected_clock_seconds * 0.09, 3.0)))))
    end_state = advance_possession_clock(state, clock_consumed)
    if rng.random() < _field_goal_make_probability(state, profile):
        score_home = end_state.score_home + 3 if end_state.possession_owner == "home" else end_state.score_home
        score_away = end_state.score_away + 3 if end_state.possession_owner == "away" else end_state.score_away
        end_state = replace(
            end_state,
            score_home=score_home,
            score_away=score_away,
            field_position=25,
            down=1,
            distance=10,
            possession_owner="away" if state.possession_owner == "home" else "home",
            drive_index=state.drive_index + 1,
            possession_index=state.possession_index + 1,
        )
        summary = f"{state.possession_owner} kicked a field goal" + (" as time expired" if urgency_kick else "")
        play_step = PossessionStepResult(
            step_index=step_index,
            start_state=state,
            end_state=end_state,
            outcome=PossessionOutcome.FIELD_GOAL,
            yards_gained=0,
            clock_consumed=clock_consumed,
            points_scored=3,
            summary=summary,
        )
        return play_step, end_state, PossessionOutcome.FIELD_GOAL, 3

    end_state = _missed_field_goal_result(state, clock_consumed)
    play_step = PossessionStepResult(
        step_index=step_index,
        start_state=state,
        end_state=end_state,
        outcome=PossessionOutcome.MISSED_FIELD_GOAL,
        yards_gained=0,
        clock_consumed=clock_consumed,
        points_scored=0,
        summary=f"{state.possession_owner} missed a field goal" + (" as time expired" if urgency_kick else ""),
    )
    return play_step, end_state, PossessionOutcome.MISSED_FIELD_GOAL, 0


def simulate_drive(
    possession_state: PossessionState,
    simulation_input: SmartSim2SimulationInput,
    *,
    rng: Random | None = None,
    profile: CalibrationProfile = NFL_CALIBRATION_PROFILE,
) -> DriveResult:
    rng = rng or Random(simulation_input.seed)
    state = possession_state
    # PROFILE THREADED. `profile` was already in scope here and simply was not
    # passed down, so `drive_priors` could never see a sport's calibration --
    # which is why the drive-loop scoring rate was unreachable from NCAAF's
    # profile while the rating weights beside it were tunable.
    priors = build_drive_priors(simulation_input, possession_state=state, profile=profile)
    q2_blind = bool(profile.q2_urgency_ignores_score)
    concede = profile.trailing_concede_deficit  # todo #859; None = off
    grind = _leader_grind(profile)  # todo #808 v2; None = off
    play_state = build_play_state_from_possession_state(state, q2_urgency_ignores_score=q2_blind, trailing_concede_deficit=concede, q4_leader_grind=grind)
    steps: list[PossessionStepResult] = []
    total_yards = 0
    total_clock = 0
    points_scored = 0
    possession_change = False
    next_owner = state.possession_owner
    terminal_outcome: PossessionOutcome | None = None
    max_plays = max(4, int(round(priors.expected_play_count * 2.2)) + 4)

    for _ in range(max_plays):
        if state.clock_remaining <= 0:
            terminal_outcome = PossessionOutcome.END_OF_HALF_STOP if state.quarter in {2, 4} else PossessionOutcome.END_OF_QUARTER_STOP
            break

        score_differential = _owner_score_differential(state)
        urgency = classify_urgency(
            quarter=state.quarter,
            seconds_remaining=state.clock_remaining,
            score_differential=score_differential,
            yardline=state.field_position,
            q2_ignores_score=q2_blind,
            concede_deficit=concede,
            leader_grind=grind,
        )

        # v2 KNEEL-OUT (todo #808, `end_of_half_kneel_out`): a preservation offense that can
        # run out the clock kneels -- -1 yard, no score, turnover or sack. A 4th-down kneel
        # that leaves time on the clock turns the ball over on downs. Draws nothing OFF.
        if _can_kneel_out(state, urgency, profile, simulation_input):
            kneel_end = replace(state, field_position=max(1, state.field_position - 1),
                                down=min(4, state.down + 1), distance=state.distance + 1)
            play_step = PossessionStepResult(
                step_index=len(steps) + 1, start_state=state, end_state=kneel_end,
                outcome=PossessionOutcome.GAIN, yards_gained=-1, clock_consumed=0, points_scored=0,
                summary=f"{state.possession_owner} took a knee",
            )
            play_step, kneel_end = _end_of_half_clock(state, play_step, kneel_end, terminal=None, rng=rng,
                                                      profile=profile, simulation_input=simulation_input, kneel=True)
            if state.down >= 4 and kneel_end.clock_remaining > 0:
                kneel_end = replace(kneel_end, possession_owner=_other(state.possession_owner),
                                    field_position=_change_of_possession_spot(kneel_end, 100 - kneel_end.field_position),
                                    down=1, distance=10, drive_index=state.drive_index + 1,
                                    possession_index=state.possession_index + 1)
                play_step = replace(play_step, end_state=kneel_end, outcome=PossessionOutcome.TURNOVER_ON_DOWNS)
                terminal_outcome = PossessionOutcome.TURNOVER_ON_DOWNS
                possession_change = True
            steps.append(play_step)
            total_yards -= 1
            total_clock += play_step.clock_consumed
            state = kneel_end
            if terminal_outcome is not None:
                break
            play_state = build_play_state_from_possession_state(state, q2_urgency_ignores_score=q2_blind, trailing_concede_deficit=concede, q4_leader_grind=grind)
            continue

        # Urgency field goal: take the points before the half or game expires.
        # The score gate is a Q4 rule; with `q2_urgency_ignores_score` ON it does
        # not apply in Q2 (todo #808), where the league kicks at any score.
        if (
            state.quarter != 1
            and state.quarter != 3
            and state.clock_remaining <= 90
            and state.field_position >= TRUE_FIELD_GOAL_RANGE_YARDLINE
            and (-9 <= score_differential <= 2 or (q2_blind and state.quarter == 2))
            and not _kick_waits(state, profile)
        ):
            play_step, end_state, terminal_outcome, points = _execute_field_goal(state, priors, rng, len(steps) + 1, urgency_kick=True, profile=profile)
            play_step, end_state = _end_of_half_clock(state, play_step, end_state, terminal=terminal_outcome, rng=rng,
                                                      profile=profile, simulation_input=simulation_input)
            steps.append(play_step)
            total_clock += play_step.clock_consumed
            points_scored += points
            possession_change = True
            state = end_state
            break

        if state.down == 4:
            go_for_it = (
                state.quarter >= 4
                and state.clock_remaining <= 300
                and score_differential < 0
                and urgency in {URGENCY_TRAILING, URGENCY_TWO_MINUTE}
                and state.field_position < TRUE_FIELD_GOAL_RANGE_YARDLINE
            )
            if go_for_it:
                clock_consumed = min(state.clock_remaining, max(4, int(round(rng.normalvariate(priors.expected_clock_seconds * 0.09, 3.0)))))
                end_state = advance_possession_clock(state, clock_consumed)
                conversion_probability = _clamp((0.62 - max(0, state.distance - 2) * 0.05) * profile.fourth_down_conversion_multiplier, 0.25, 0.62)
                if rng.random() < conversion_probability:
                    gained = max(state.distance, int(round(rng.normalvariate(state.distance + 2.0, 2.0))))
                    end_state = replace(
                        end_state,
                        field_position=max(1, min(99, end_state.field_position + gained)),
                        down=1,
                        distance=10,
                    )
                    play_step = PossessionStepResult(
                        step_index=len(steps) + 1,
                        start_state=state,
                        end_state=end_state,
                        outcome=PossessionOutcome.GAIN,
                        yards_gained=gained,
                        clock_consumed=clock_consumed,
                        points_scored=0,
                        summary=f"{state.possession_owner} converted on fourth down",
                    )
                    play_step, end_state = _end_of_half_clock(state, play_step, end_state, terminal=None, rng=rng,
                                                              profile=profile, simulation_input=simulation_input)
                    steps.append(play_step)
                    total_yards += gained
                    total_clock += play_step.clock_consumed
                    state = end_state
                    play_state = build_play_state_from_possession_state(state, q2_urgency_ignores_score=q2_blind, trailing_concede_deficit=concede, q4_leader_grind=grind)
                    continue
                next_spot = _change_of_possession_spot(end_state, 100 - end_state.field_position)
                end_state = replace(
                    end_state,
                    field_position=next_spot,
                    down=1,
                    distance=10,
                    possession_owner="away" if state.possession_owner == "home" else "home",
                    drive_index=state.drive_index + 1,
                    possession_index=state.possession_index + 1,
                )
                play_step = PossessionStepResult(
                    step_index=len(steps) + 1,
                    start_state=state,
                    end_state=end_state,
                    outcome=PossessionOutcome.TURNOVER_ON_DOWNS,
                    yards_gained=0,
                    clock_consumed=clock_consumed,
                    points_scored=0,
                    summary=f"{state.possession_owner} failed on fourth down",
                )
                play_step, end_state = _end_of_half_clock(state, play_step, end_state,
                                                          terminal=PossessionOutcome.TURNOVER_ON_DOWNS, rng=rng,
                                                          profile=profile, simulation_input=simulation_input)
                steps.append(play_step)
                total_clock += play_step.clock_consumed
                possession_change = True
                terminal_outcome = PossessionOutcome.TURNOVER_ON_DOWNS
                state = end_state
                break

            # H2: with `fourth_down_decision_model` ON the measured table decides
            # in ONE draw; OFF, the two ladders below run exactly as before (the
            # `if model_decision` guards keep their rng draws in the same order).
            model_decision = _fourth_down_draw(state, rng, profile) if profile.fourth_down_decision_model else None
            kick_field_goal = (model_decision == "fg") if model_decision else _field_goal_decision(state, priors, rng, profile)
            if kick_field_goal:
                play_step, end_state, terminal_outcome, points = _execute_field_goal(state, priors, rng, len(steps) + 1, profile=profile)
                play_step, end_state = _end_of_half_clock(state, play_step, end_state, terminal=terminal_outcome, rng=rng,
                                                          profile=profile, simulation_input=simulation_input)
                steps.append(play_step)
                total_clock += play_step.clock_consumed
                points_scored += points
                possession_change = True
                state = end_state
                break

            punt_now = (model_decision == "punt") if model_decision else _punt_decision(state, priors, rng, profile)
            if punt_now:
                clock_consumed = min(state.clock_remaining, max(4, int(round(rng.normalvariate(priors.expected_clock_seconds * 0.20, 4.0)))))
                end_state = advance_possession_clock(state, clock_consumed)
                end_state, gross_distance, net_distance, touchback = _punt_result(end_state, priors, rng)
                play_step = PossessionStepResult(
                    step_index=len(steps) + 1,
                    start_state=state,
                    end_state=end_state,
                    outcome=PossessionOutcome.PUNT,
                    yards_gained=net_distance,
                    clock_consumed=clock_consumed,
                    points_scored=0,
                    summary=(
                        f"{state.possession_owner} punted {gross_distance} yards"
                        + (" for a touchback" if touchback else f" and netted {net_distance} yards")
                    ),
                )
                play_step, end_state = _end_of_half_clock(state, play_step, end_state, terminal=PossessionOutcome.PUNT,
                                                          rng=rng, profile=profile, simulation_input=simulation_input)
                steps.append(play_step)
                # Punt distance is special-teams yardage, not offensive drive yardage.
                total_clock += play_step.clock_consumed
                possession_change = True
                terminal_outcome = PossessionOutcome.PUNT
                state = end_state
                break

            clock_consumed = min(state.clock_remaining, max(4, int(round(rng.normalvariate(priors.expected_clock_seconds * 0.12, 3.0)))))
            end_state = advance_possession_clock(state, clock_consumed)
            # Neutral go-for-it attempt: short distance converts realistically
            # instead of every declined kick/punt becoming a failed 4th down.
            conversion_probability = (
                _fourth_down_conversion(state, profile)
                if model_decision
                else _clamp((0.52 - max(0, state.distance - 2) * 0.06) * profile.fourth_down_conversion_multiplier, 0.15, 0.52)
            )
            if rng.random() < conversion_probability:
                gained = max(state.distance, int(round(rng.normalvariate(state.distance + 2.0, 2.0))))
                end_state = replace(
                    end_state,
                    field_position=max(1, min(99, end_state.field_position + gained)),
                    down=1,
                    distance=10,
                )
                play_step = PossessionStepResult(
                    step_index=len(steps) + 1,
                    start_state=state,
                    end_state=end_state,
                    outcome=PossessionOutcome.GAIN,
                    yards_gained=gained,
                    clock_consumed=clock_consumed,
                    points_scored=0,
                    summary=f"{state.possession_owner} converted on fourth down",
                )
                play_step, end_state = _end_of_half_clock(state, play_step, end_state, terminal=None, rng=rng,
                                                          profile=profile, simulation_input=simulation_input)
                steps.append(play_step)
                total_yards += gained
                total_clock += play_step.clock_consumed
                state = end_state
                play_state = build_play_state_from_possession_state(state, q2_urgency_ignores_score=q2_blind, trailing_concede_deficit=concede, q4_leader_grind=grind)
                continue
            next_spot = _change_of_possession_spot(end_state, 100 - end_state.field_position)
            end_state = replace(
                end_state,
                field_position=next_spot,
                down=1,
                distance=10,
                possession_owner="away" if state.possession_owner == "home" else "home",
                drive_index=state.drive_index + 1,
                possession_index=state.possession_index + 1,
            )
            play_step = PossessionStepResult(
                step_index=len(steps) + 1,
                start_state=state,
                end_state=end_state,
                outcome=PossessionOutcome.TURNOVER_ON_DOWNS,
                yards_gained=0,
                clock_consumed=clock_consumed,
                points_scored=0,
                summary=f"{state.possession_owner} turned the ball over on downs",
            )
            play_step, end_state = _end_of_half_clock(state, play_step, end_state,
                                                      terminal=PossessionOutcome.TURNOVER_ON_DOWNS, rng=rng,
                                                      profile=profile, simulation_input=simulation_input)
            steps.append(play_step)
            total_clock += play_step.clock_consumed
            possession_change = True
            terminal_outcome = PossessionOutcome.TURNOVER_ON_DOWNS
            state = end_state
            break

        if _punt_decision(state, priors, rng, profile):
            clock_consumed = min(state.clock_remaining, max(4, int(round(rng.normalvariate(priors.expected_clock_seconds * 0.24, 4.0)))))
            end_state = advance_possession_clock(state, clock_consumed)
            end_state, gross_distance, net_distance, touchback = _punt_result(end_state, priors, rng)
            play_step = PossessionStepResult(
                step_index=len(steps) + 1,
                start_state=state,
                end_state=end_state,
                outcome=PossessionOutcome.PUNT,
                yards_gained=net_distance,
                clock_consumed=clock_consumed,
                points_scored=0,
                summary=(
                    f"{state.possession_owner} punted {gross_distance} yards"
                    + (" for a touchback" if touchback else f" and netted {net_distance} yards")
                ),
            )
            play_step, end_state = _end_of_half_clock(state, play_step, end_state, terminal=PossessionOutcome.PUNT,
                                                      rng=rng, profile=profile, simulation_input=simulation_input)
            steps.append(play_step)
            # Punt distance is special-teams yardage, not offensive drive yardage.
            total_clock += play_step.clock_consumed
            possession_change = True
            terminal_outcome = PossessionOutcome.PUNT
            state = end_state
            break

        # H3: a snap from inside the offense's own 10 can end in a safety.
        if profile.non_offensive_scoring and state.field_position <= 10:
            rates = non_offensive_rates(profile.name)
            if rng.random() < rates["safety_1_5" if state.field_position <= 5 else "safety_6_10"]:
                clock_consumed = min(state.clock_remaining, max(3, int(round(rng.normalvariate(priors.expected_clock_seconds * 0.16, 4.0)))))
                end_state = _add_points(advance_possession_clock(state, clock_consumed), _other(state.possession_owner), 2)
                end_state = replace(end_state, possession_owner=_other(state.possession_owner),
                                    field_position=int(rates["free_kick_start"]), down=1, distance=10,
                                    drive_index=state.drive_index + 1, possession_index=state.possession_index + 1)
                play_step, end_state = _end_of_half_clock(state, PossessionStepResult(
                    step_index=len(steps) + 1, start_state=state, end_state=end_state,
                    outcome=PossessionOutcome.SAFETY, yards_gained=-state.field_position,
                    clock_consumed=clock_consumed, points_scored=0,
                    summary=f"{state.possession_owner} was tackled for a safety",
                ), end_state, terminal=PossessionOutcome.SAFETY, rng=rng, profile=profile,
                    simulation_input=simulation_input)
                steps.append(play_step)
                total_clock += play_step.clock_consumed
                possession_change = True
                terminal_outcome = PossessionOutcome.SAFETY
                state = end_state
                break

        play_result = simulate_play(play_state, state, simulation_input, priors=priors, rng=rng, profile=profile)
        terminal_outcome = play_result.terminal_drive_outcome
        outcome = PossessionOutcome(play_result.outcome.value)
        play_step = PossessionStepResult(
            step_index=len(steps) + 1,
            start_state=state,
            end_state=play_result.end_possession_state,
            outcome=outcome,
            yards_gained=play_result.yards_gained,
            clock_consumed=play_result.clock_consumed,
            points_scored=play_result.points_scored,
            summary=play_result.summary,
        )
        clock_info: dict = {}
        play_step, state = _end_of_half_clock(state, play_step, play_result.end_possession_state,
                                              terminal=terminal_outcome, rng=rng, profile=profile,
                                              simulation_input=simulation_input, info=clock_info)
        steps.append(play_step)
        total_yards += play_result.yards_gained
        total_clock += play_step.clock_consumed
        points_scored += play_result.points_scored
        play_state = play_result.end_state
        if state.clock_remaining != play_result.end_possession_state.clock_remaining:
            play_state = _play_state_at(play_state, state.clock_remaining)  # re-timed (end-of-half clock ON only)
        if clock_info.get("spike") and terminal_outcome is None and state.clock_remaining > 0:
            # v2 SPIKE (`end_of_half_clock_by_need`): its own step and snap -- an incompletion
            # with 0 yards that uses a down, timed by the measured spike delta.
            spike_clock = max(0, min(state.clock_remaining, _clock_draw(rng, end_of_half_clock_table(profile.name)["delta"]["spike"])))
            spike_end = replace(state, down=min(4, state.down + 1), clock_remaining=state.clock_remaining - spike_clock)
            steps.append(PossessionStepResult(
                step_index=len(steps) + 1, start_state=state, end_state=spike_end,
                outcome=PossessionOutcome.INCOMPLETE_PASS, yards_gained=0, clock_consumed=spike_clock,
                points_scored=0, summary=f"{state.possession_owner} spiked the ball",
            ))
            total_clock += spike_clock
            state = spike_end
            play_state = build_play_state_from_possession_state(state, q2_urgency_ignores_score=q2_blind, trailing_concede_deficit=concede, q4_leader_grind=grind)

        if terminal_outcome is not None:
            possession_change = terminal_outcome in {
                PossessionOutcome.TOUCHDOWN,
                PossessionOutcome.FIELD_GOAL,
                PossessionOutcome.MISSED_FIELD_GOAL,
                PossessionOutcome.PUNT,
                PossessionOutcome.TURNOVER,
                PossessionOutcome.TURNOVER_ON_DOWNS,
            }
            next_owner = state.possession_owner
            break

    if terminal_outcome is None:
        terminal_outcome = PossessionOutcome.END_OF_HALF_STOP if state.clock_remaining <= 0 and state.quarter in {2, 4} else PossessionOutcome.END_OF_QUARTER_STOP
        if state.clock_remaining <= 0:
            state = replace(state, clock_remaining=0)
    if profile.non_offensive_scoring:
        state = _return_touchdown(state, terminal_outcome, rng, profile)
    next_owner = state.possession_owner

    return DriveResult(
        drive_index=possession_state.drive_index,
        possession_index=possession_state.possession_index,
        start_state=possession_state,
        end_state=state,
        outcome=terminal_outcome,
        points_scored=points_scored,
        yards_gained=total_yards,
        clock_consumed=total_clock,
        play_count=len(steps),
        possession_change=possession_change,
        next_possession_owner=next_owner,
        steps=tuple(steps),
    )
