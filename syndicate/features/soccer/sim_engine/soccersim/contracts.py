from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, is_dataclass
from dataclasses import replace as _dataclass_replace
from enum import Enum
from typing import Any
from typing import Mapping


# Field names per dataclass TYPE, computed once.
#
# `_serialize` runs once per possession and once per step of every simulated
# half, so on a live tick it is called on the order of 100k times per in-play
# match (~300 simulations x ~200 possessions). It used to call
# `dataclasses.fields(value)` on each of those, and `fields()` builds a fresh
# tuple through `tuple(<generator>)` -- whose `_PyTuple_Resize` raises
# `SystemError: Objects/tupleobject.c:927: bad argument to internal function`
# when the half-built tuple's refcount is not 1. On live-odds-worker, which runs
# several sport loops at once, that killed a whole league's poll for a tick 8
# times between 2026-09-13 and 2026-09-20 (`LEAGUE_POLL_FAILED ...
# error=SystemError`, traceback through `contracts._serialize` ->
# `dataclasses.fields`). These classes are frozen and their field sets are
# static, so the call belongs once per TYPE, not once per VALUE.
#
# A race between two threads filling this dict is harmless: both compute the
# same tuple and the dict write is atomic.
_FIELD_NAMES: dict[type, tuple[str, ...]] = {}


def _field_names(cls: type) -> tuple[str, ...]:
    names = _FIELD_NAMES.get(cls)
    if names is None:
        names = tuple(item.name for item in fields(cls))
        _FIELD_NAMES[cls] = names
    return names


#: Exact-type dispatch for `_serialize` (lane soccersim-fast-serialize, 2026-12-03). Re-measured that day on 40
#: matches: `_serialize` was 17.1 s of 27.0 s profiled (166 ms a match), mostly `isinstance(value, Mapping)` going
#: through typing / abc `__instancecheck__` and `is_dataclass` on every primitive leaf. ABSENT = OFF = the original
#: path below, unchanged. Read once at import, like the profile constants: a role restart picks a change up.
FAST_SERIALIZE_SWITCH = "SYNDICATE_SOCCERSIM_FAST"  # also gates `replace` below
_FAST_SERIALIZE = str(os.environ.get(FAST_SERIALIZE_SWITCH) or "").strip().lower() in {"1", "on", "true", "yes"}
_LEAF_TYPES = frozenset({str, int, float, bool, type(None)})


def _serialize_fast(value: Any) -> Any:
    """`_serialize`'s output, by exact type first. Anything not an exact primitive / dict / list / tuple / dataclass
    type already seen goes to `_serialize_slow`, so subclasses (a str Enum, a Mapping that is not a dict) keep the
    original rule. The output is identical: each branch below is the branch the original takes for that exact type."""
    t = type(value)
    if t in _LEAF_TYPES:
        return value
    if t is dict:
        return {str(key): _serialize_fast(item) for key, item in value.items()}
    if t is tuple or t is list:
        return [_serialize_fast(item) for item in value]
    names = _FIELD_NAMES.get(t)
    if names is not None:  # a dataclass INSTANCE whose type `_field_names` already cached
        return {name: _serialize_fast(getattr(value, name)) for name in names}
    return _serialize_slow(value, _serialize_fast)


def _serialize(value: Any) -> Any:
    if _FAST_SERIALIZE:
        return _serialize_fast(value)
    return _serialize_slow(value, _serialize)


def _serialize_slow(value: Any, recurse: Any) -> Any:
    """The original `_serialize` rule, recursing through `recurse` (itself, or the fast path)."""
    if is_dataclass(value):
        cls = value if isinstance(value, type) else type(value)
        return {name: recurse(getattr(value, name)) for name in _field_names(cls)}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, Mapping):
        return {str(key): recurse(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [recurse(item) for item in value]
    if isinstance(value, list):
        return [recurse(item) for item in value]
    return value


def replace(obj: Any, /, **changes: Any) -> Any:
    """`dataclasses.replace` for the sim's frozen state classes; while `SYNDICATE_SOCCERSIM_FAST` is on, a copy of the
    instance's `__dict__` with `changes` applied instead of a full `__init__` (re-measured 2026-12-03: 133,577
    `replace` calls, 6.4 s of 20.0 s profiled over 40 matches). The result is equal field for field: no class in
    `soccersim` defines `__post_init__`, an `init=False` field, `__slots__` or its own `__init__`, which are the only
    ways `replace`'s `__init__` call could differ from the copy (`tests/test_soccersim_fast_serialize.py` pins that).
    An unknown field name or any class outside that shape goes to `dataclasses.replace`, so it raises as before."""
    if _FAST_SERIALIZE:
        cls = type(obj)
        names = _FIELD_NAMES.get(cls)
        if names is None and is_dataclass(obj) and not isinstance(obj, type):
            names = _field_names(cls)
        if names is not None and _replace_safe(cls) and all(key in names for key in changes):
            new = object.__new__(cls)
            state = new.__dict__
            state.update(obj.__dict__)
            state.update(changes)
            return new
    return _dataclass_replace(obj, **changes)


_REPLACE_SAFE: dict[type, bool] = {}


def _replace_safe(cls: type) -> bool:
    """Is copying `__dict__` the same as `dataclasses.replace` for `cls`? Decided once per type."""
    safe = _REPLACE_SAFE.get(cls)
    if safe is None:
        init = getattr(cls, "__init__", None)
        code = getattr(init, "__code__", None)
        safe = (
            not hasattr(cls, "__post_init__")
            and "__slots__" not in cls.__dict__
            and all(item.init for item in fields(cls))
            and getattr(getattr(cls, "__dataclass_params__", None), "init", False)
            # a dataclass-generated __init__ is compiled from a string; a hand-written one has a real file
            and code is not None and code.co_filename == "<string>"
        )
        _REPLACE_SAFE[cls] = safe
    return safe


class PossessionOutcome(str, Enum):
    # Step-level (non-terminal) outcomes.
    ADVANCE = "advance"
    FAST_BREAK = "fast_break"
    RETAIN = "retain"
    FOUL_WON = "foul_won"
    CORNER_WON = "corner_won"
    # Terminal possession outcomes.
    GOAL = "goal"
    PENALTY_GOAL = "penalty_goal"
    PENALTY_MISSED = "penalty_missed"
    SHOT_SAVED = "shot_saved"
    SHOT_OFF_TARGET = "shot_off_target"
    SHOT_BLOCKED = "shot_blocked"
    TURNOVER = "turnover"
    OFFSIDE = "offside"
    END_OF_HALF_STOP = "end_of_half_stop"
    END_OF_MATCH_STOP = "end_of_match_stop"


@dataclass(frozen=True)
class PossessionState:
    possession_owner: str
    pitch_position: int
    phase: str
    half: int
    clock_remaining: int
    possession_index: int = 0
    score_home: int = 0
    score_away: int = 0
    home_team: str = "HOME"
    away_team: str = "AWAY"

    def to_dict(self) -> dict[str, Any]:
        return _serialize(self)


@dataclass(frozen=True)
class PossessionStepResult:
    step_index: int
    start_state: PossessionState
    end_state: PossessionState
    outcome: PossessionOutcome
    pitch_progress: int = 0
    clock_consumed: int = 0
    goals_scored: int = 0
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return _serialize(self)


@dataclass(frozen=True)
class PossessionResult:
    possession_index: int
    start_state: PossessionState
    end_state: PossessionState
    outcome: PossessionOutcome
    goals_scored: int = 0
    pitch_progress: int = 0
    clock_consumed: int = 0
    event_count: int = 0
    shot_taken: bool = False
    shot_on_target: bool = False
    corner_count: int = 0
    reached_final_third: bool = False
    reached_penalty_box: bool = False
    possession_change: bool = False
    next_possession_owner: str = ""
    steps: tuple[PossessionStepResult, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return _serialize(self)


@dataclass(frozen=True)
class HalfResult:
    half: int
    start_clock: int
    end_clock: int
    stoppage_seconds: int
    home_goals: int
    away_goals: int
    possession_count: int
    shot_count: int

    def to_dict(self) -> dict[str, Any]:
        return _serialize(self)


@dataclass(frozen=True)
class SoccerSimSimulationInput:
    home_team: str
    away_team: str
    seed: int | None = None
    halves: int = 2
    half_seconds: int = 2700
    home_attack_rating: float = 0.0
    home_defense_rating: float = 0.0
    away_attack_rating: float = 0.0
    away_defense_rating: float = 0.0
    pace_seconds_per_event: float = 12.0
    initial_pitch_position: int = 50
    initial_possession_owner: str = "home"
    knockout: bool = False
    feature_generation_payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return _serialize(self)


@dataclass(frozen=True)
class SoccerSimSimulationOutput:
    simulation_kind: str
    seed: int | None
    input_state: dict[str, Any]
    event_log: tuple[dict[str, Any], ...]
    possession_log: tuple[dict[str, Any], ...]
    half_log: tuple[dict[str, Any], ...]
    final_score: dict[str, int]
    win_probability: dict[str, float]
    spread: dict[str, float]
    total: dict[str, float]
    distribution_summary: dict[str, Any]
    compatibility_summary: dict[str, Any]
    final_state: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return _serialize(self)


MatchResult = SoccerSimSimulationOutput
SimulationOutput = SoccerSimSimulationOutput
