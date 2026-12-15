"""Leagues, markets and books as data, not code (todo row 13b, 2026-12-15).

`config/<name>.json` holds values that used to live only as module constants. Each reader keeps its
in-code constant as the DEFAULT and asks this registry only when `SYNDICATE_CONFIG_<NAME>` is on, so the
absent switch is byte-identical to before. `tests/test_config_registry.py` asserts config == constant for
every migrated value, so flipping the switch changes nothing until someone edits the JSON, and editing the
JSON without the switch changes nothing either.

`SYNDICATE_CONFIG_DIR` points at another directory (tests, a staged edit). The files ship with the checkout:
they are code-adjacent data, not fleet data under SYNDICATE_DATA_ROOT.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

CONFIG_DIR_ENV = "SYNDICATE_CONFIG_DIR"
_SWITCH_TEMPLATE = "SYNDICATE_CONFIG_{name}"
_ON = {"1", "true", "on", "yes"}
_cache: dict[tuple[str, str], dict[str, Any]] = {}


def config_dir(env: "dict[str, str] | None" = None) -> Path:
    environ = os.environ if env is None else env
    raw = str(environ.get(CONFIG_DIR_ENV) or "").strip()
    return Path(raw) if raw else Path(__file__).resolve().parents[3] / "config"


def config_enabled(name: str, env: "dict[str, str] | None" = None) -> bool:
    """Absent is OFF. Only an explicit 1/true/on/yes reads the file."""
    environ = os.environ if env is None else env
    return str(environ.get(_SWITCH_TEMPLATE.format(name=str(name).upper())) or "").strip().lower() in _ON


def load(name: str, env: "dict[str, str] | None" = None) -> dict[str, Any]:
    """The parsed `config/<name>.json`, cached per (dir, name). Raises on a missing or invalid file: a switch that is
    on and cannot read its file must fail loudly, not fall back quietly to a value someone meant to replace."""
    path = config_dir(env) / f"{name}.json"
    key = (str(path), name)
    if key not in _cache:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            raise ValueError(f"{path}: top level must be an object")
        _cache[key] = doc
    return _cache[key]


def reset_for_tests() -> None:
    _cache.clear()
