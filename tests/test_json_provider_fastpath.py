"""SYNDICATE_JSON_PROVIDER_FASTPATH: the app's JSON provider gives byte-identical text on and off."""
import datetime as dt
import math

import pytest

from syndicate.app import _NaNSafeJSONProvider
from flask import Flask

TREES = [
    {"b": 1, "a": [1.5, 2, "x"], "d": dt.date(2026, 12, 9), "nested": {"k": None, "t": True}},
    {"nan": math.nan, "inf": [math.inf, -math.inf, 1.0], "ok": "y"},
    [{"z": 0.1}, {"y": float("nan")}],
    "plain",
    {"uni": "café"},
]


def _provider():
    return _NaNSafeJSONProvider(Flask(__name__))


@pytest.mark.parametrize("tree", TREES)
def test_on_equals_off(monkeypatch, tree):
    p = _provider()
    monkeypatch.delenv("SYNDICATE_JSON_PROVIDER_FASTPATH", raising=False)
    off = p.dumps(tree)
    monkeypatch.setenv("SYNDICATE_JSON_PROVIDER_FASTPATH", "on")
    on = p.dumps(tree)
    assert on == off
    assert "NaN" not in on and "Infinity" not in on


def test_switch_is_reachable(monkeypatch):
    """off != on in the code path taken: on skips the walk for a finite tree."""
    import syndicate.app as app_mod

    calls = []
    real = app_mod.json_safe_value
    monkeypatch.setattr(app_mod, "json_safe_value", lambda v: calls.append(1) or real(v))
    p = _provider()
    monkeypatch.delenv("SYNDICATE_JSON_PROVIDER_FASTPATH", raising=False)
    p.dumps({"a": 1})
    assert calls == [1]
    monkeypatch.setenv("SYNDICATE_JSON_PROVIDER_FASTPATH", "1")
    p.dumps({"a": 1})
    assert calls == [1]


def test_caller_kwargs_still_win(monkeypatch):
    p = _provider()
    monkeypatch.setenv("SYNDICATE_JSON_PROVIDER_FASTPATH", "on")
    monkeypatch.delenv("SYNDICATE_JSON_PROVIDER_FASTPATH", raising=False)
    off = p.dumps({"b": 1, "a": 2}, sort_keys=False)
    monkeypatch.setenv("SYNDICATE_JSON_PROVIDER_FASTPATH", "on")
    assert p.dumps({"b": 1, "a": 2}, sort_keys=False) == off
