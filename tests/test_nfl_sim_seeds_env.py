"""SYNDICATE_NFL_SIM_SEEDS: absent or invalid means 300 (default-off); a positive integer overrides."""
from __future__ import annotations

import importlib

import pytest


@pytest.fixture()
def gen():
    return importlib.import_module("scripts.generate_smartsim2_nfl_projections")


def test_absent_and_invalid_mean_the_old_default(gen, monkeypatch):
    monkeypatch.delenv("SYNDICATE_NFL_SIM_SEEDS", raising=False)
    assert gen.sim_seeds_per_game() == gen.SEEDS_PER_GAME == 300
    for bad in ("", "abc", "0", "-5", "2.5"):
        monkeypatch.setenv("SYNDICATE_NFL_SIM_SEEDS", bad)
        assert gen.sim_seeds_per_game() == 300


def test_a_positive_integer_overrides(gen, monkeypatch):
    monkeypatch.setenv("SYNDICATE_NFL_SIM_SEEDS", "2400")
    assert gen.sim_seeds_per_game() == 2400
