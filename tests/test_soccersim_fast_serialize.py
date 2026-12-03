"""The soccer sim's fast serializer returns exactly what the original does (lane soccersim-fast-serialize).

`SYNDICATE_SOCCERSIM_FAST_SERIALIZE` is read at import, so the tests flip the module flag the import sets.
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from enum import Enum
from random import Random
from typing import Any

import pytest

from syndicate.features.soccer.sim_engine.soccersim import contracts
from syndicate.features.soccer.sim_engine.soccersim.contracts import SoccerSimSimulationInput
from syndicate.features.soccer.sim_engine.soccersim.match_simulator import simulate_match


class Colour(str, Enum):
    RED = "red"


class Plain(Enum):
    ONE = 1


@dataclass(frozen=True)
class Leaf:
    name: str
    score: float


@dataclass(frozen=True)
class Nest:
    leaf: Leaf
    colour: Colour
    plain: Plain
    tagged: dict[str, Any] = field(default_factory=dict)
    steps: tuple[Any, ...] = ()
    history: list[Any] = field(default_factory=list)


class MyMap(dict):
    pass


def _both(value, monkeypatch):
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", False)
    off = contracts._serialize(value)
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", True)
    on = contracts._serialize(value)
    return off, on


def test_absent_switch_is_off():
    env = {k: v for k, v in os.environ.items() if k != contracts.FAST_SERIALIZE_SWITCH}
    out = subprocess.run([sys.executable, "-c",
                          "from syndicate.features.soccer.sim_engine.soccersim import contracts as c;"
                          "print(c._FAST_SERIALIZE)"], capture_output=True, text=True, env=env, check=True)
    assert out.stdout.strip() == "False"


def test_nested_shapes_identical(monkeypatch):
    value = Nest(leaf=Leaf("a", 1.5), colour=Colour.RED, plain=Plain.ONE,
                 tagged={"k": Leaf("b", -0.25), 3: (None, True, 2)}, steps=(Leaf("c", 0.0), [1, "x"]),
                 history=[MyMap(z=Leaf("d", 9.75))])
    off, on = _both(value, monkeypatch)
    assert on == off
    assert on["colour"] == "red" and on["plain"] == 1 and on["tagged"]["3"] == [None, True, 2]


def test_a_dataclass_class_itself_fails_exactly_as_before(monkeypatch):
    """A dataclass CLASS with required fields has no attribute values; the original raises, and so does on."""
    for flag in (False, True):
        monkeypatch.setattr(contracts, "_FAST_SERIALIZE", flag)
        with pytest.raises(AttributeError):
            contracts._serialize(Leaf)


@pytest.mark.parametrize("seed", [0, 7, 11, 23])
def test_simulated_match_identical_off_and_on(monkeypatch, seed):
    inp = SoccerSimSimulationInput(home_team="ARS", away_team="LIV", seed=seed)
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", False)
    off = simulate_match(inp, rng=Random(seed)).to_dict()
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", True)
    on = simulate_match(inp, rng=Random(seed)).to_dict()
    assert on == off
    assert len(on["possession_log"]) > 10 and len(on["event_log"]) > 10


def test_on_reaches_the_fast_path(monkeypatch):
    calls = []
    real = contracts._serialize_fast

    def spy(value):
        calls.append(1)
        return real(value)

    monkeypatch.setattr(contracts, "_serialize_fast", spy)
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", False)
    simulate_match(SoccerSimSimulationInput(home_team="ARS", away_team="LIV", seed=1), rng=Random(1))
    assert calls == []
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", True)
    simulate_match(SoccerSimSimulationInput(home_team="ARS", away_team="LIV", seed=1), rng=Random(1))
    assert calls


# ------------------------------------------------------------------------------------------------ replace

@dataclass(frozen=True)
class WithPost:
    a: int
    b: int = 0

    def __post_init__(self):
        object.__setattr__(self, "b", self.a * 2)


@dataclass(frozen=True)
class WithNoInit:
    a: int
    b: int = field(init=False, default=5)


@dataclass(frozen=True)
class OwnInit:
    a: int

    def __init__(self, a):
        object.__setattr__(self, "a", a + 100)


@pytest.mark.parametrize("cls,kwargs,change", [
    (WithPost, {"a": 1}, {"a": 3}),
    (WithNoInit, {"a": 1}, {"a": 2}),
    (OwnInit, {"a": 1}, {"a": 2}),
    (Leaf, {"name": "x", "score": 1.0}, {"score": 2.5}),
])
def test_replace_equals_dataclasses_replace_off_and_on(monkeypatch, cls, kwargs, change):
    import dataclasses

    obj = cls(**kwargs)
    expected = dataclasses.replace(obj, **change)
    for flag in (False, True):
        monkeypatch.setattr(contracts, "_FAST_SERIALIZE", flag)
        got = contracts.replace(obj, **change)
        assert type(got) is cls and got == expected and got.__dict__ == expected.__dict__


def test_only_plain_frozen_classes_take_the_copy():
    assert contracts._replace_safe(Leaf) is True
    assert contracts._replace_safe(WithPost) is False
    assert contracts._replace_safe(WithNoInit) is False
    assert contracts._replace_safe(OwnInit) is False


def test_every_sim_state_class_is_copy_safe():
    from syndicate.features.soccer.sim_engine.soccersim import event_simulator, event_state, possession_state

    classes = {contracts.PossessionState}
    for module in (event_state, event_simulator, possession_state, contracts):
        for value in vars(module).values():
            if isinstance(value, type) and dataclasses_is(value):
                classes.add(value)
    assert classes and all(contracts._replace_safe(c) for c in classes), \
        [c.__name__ for c in classes if not contracts._replace_safe(c)]


def dataclasses_is(value):
    import dataclasses

    return dataclasses.is_dataclass(value)


@pytest.mark.parametrize("flag", [False, True])
def test_unknown_field_raises_as_before(monkeypatch, flag):
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", flag)
    with pytest.raises(TypeError):
        contracts.replace(Leaf("x", 1.0), nope=1)


# ------------------------------------------------------------------------------------------------ priors cache

def test_cached_priors_equal_a_fresh_build_for_every_state():
    from syndicate.features.soccer.sim_engine.soccersim import possession_priors as pp
    from syndicate.features.soccer.sim_engine.soccersim.contracts import PossessionState

    inp = SoccerSimSimulationInput(home_team="ARS", away_team="LIV", seed=3)
    states = [PossessionState(possession_owner=o, pitch_position=pos, phase="build_up", half=h, clock_remaining=c)
              for o in ("home", "away") for pos in (20, 55) for h in (1, 2) for c in (2700, 300)]
    fresh = [pp.build_possession_priors(inp, possession_state=s) for s in states]
    token = pp.MATCH_PRIORS_CACHE.set({})
    try:
        cached = [pp.build_possession_priors(inp, possession_state=s) for s in states]
        assert len(pp.MATCH_PRIORS_CACHE.get()) == 2          # one per owner
    finally:
        pp.MATCH_PRIORS_CACHE.reset(token)
    assert [c.to_dict() for c in cached] == [f.to_dict() for f in fresh]


def test_the_cache_is_open_only_inside_a_fast_match(monkeypatch):
    from syndicate.features.soccer.sim_engine.soccersim import possession_priors as pp

    seen = []
    real = pp._build_possession_priors

    def spy(*a, **k):
        seen.append(pp.MATCH_PRIORS_CACHE.get() is not None)
        return real(*a, **k)

    monkeypatch.setattr(pp, "_build_possession_priors", spy)
    inp = SoccerSimSimulationInput(home_team="ARS", away_team="LIV", seed=2)
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", False)
    simulate_match(inp, rng=Random(2))
    off_calls = len(seen)
    assert off_calls > 10 and not any(seen)
    seen.clear()
    monkeypatch.setattr(contracts, "_FAST_SERIALIZE", True)
    simulate_match(inp, rng=Random(2))
    assert 1 <= len(seen) <= 2 and all(seen)                  # built once per owner
    assert pp.MATCH_PRIORS_CACHE.get() is None                # closed after the match
