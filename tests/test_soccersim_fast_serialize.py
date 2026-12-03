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
