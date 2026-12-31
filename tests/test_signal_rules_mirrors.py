"""Parity for the registry's mirrored rows: every pinned constant is read from its source file and compared; every named switch exists in the code;
the switch defaults that matter most are exercised. A row without a pin says "NOT verified by a test" in its `source` and nothing here claims more.
Display only: reads source text, imports nothing that places an order."""
from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from syndicate.features.shared import signal_rules as sr

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "syndicate" / "features" / "shared"


def _resolve(file: str) -> Path:
    return ROOT / file if file.startswith("scripts/") else SHARED / file


def _module_constants(path: Path) -> dict[str, ast.AST]:
    out: dict[str, ast.AST] = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = node.value
                elif isinstance(t, ast.Tuple) and isinstance(node.value, ast.Tuple) and len(t.elts) == len(node.value.elts):
                    for n, v in zip(t.elts, node.value.elts):   # `A, B = 40, 20`
                        if isinstance(n, ast.Name):
                            out[n.id] = v
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            out[node.target.id] = node.value
    return out


def _norm(v):
    return [_norm(x) for x in v] if isinstance(v, (list, tuple)) else v


def _value(path: Path, name: str, consts: dict[str, ast.AST]):
    """The constant's value, evaluating the module's own constants in file order with plain arithmetic only (3 * 3600, AGE_EDGES_S[-1])."""
    env: dict = {}
    for k, node in consts.items():
        try:
            env[k] = eval(compile(ast.Expression(node), str(path), "eval"), {"__builtins__": {}}, dict(env))
        except Exception:  # noqa: BLE001  (a call or an import: not a pinned kind)
            continue
    assert name in env, f"{path.name}:{name} is not a plain constant"
    return env[name]


PINS = [(r["id"], *p) for r in sr.rules() for p in (r.get("pins") or [])]


def test_there_are_pins_for_the_new_rows():
    assert len(PINS) >= 80


@pytest.mark.parametrize("rid,file,name,expected", PINS, ids=[f"{p[0]}:{p[2]}" for p in PINS])
def test_pinned_constant_matches_its_source(rid, file, name, expected):
    path = _resolve(file)
    consts = _module_constants(path)
    assert name in consts, f"{rid}: {file} has no module constant {name}; the registry row is out of date"
    assert _norm(_value(path, name, consts)) == _norm(expected), f"{rid}: {file}:{name} changed; update the registry row"


def test_rows_without_pins_say_they_are_not_verified():
    for r in sr.rules():
        if r.get("mirror") and r.get("kind", "signal") != "signal" and not r.get("pins"):
            assert any(w in str(r.get("source", "")).lower() for w in ("not verified", "not re-verified")), r["id"]


def _all_source_text() -> str:
    parts = []
    for base in ("syndicate", "pipeline", "scripts"):
        for p in (ROOT / base).rglob("*.py"):
            try:
                parts.append(p.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                pass
    return "\n".join(parts)


def test_every_named_switch_exists_in_the_code():
    text = _all_source_text()
    missing: list[str] = []
    for r in sr.rules():
        env = str((r.get("switch") or {}).get("env") or "")
        for tok in re.findall(r"\b(?:SYNDICATE|MLB)_[A-Z0-9_]*[A-Z0-9]\b", env):
            if tok not in text:
                # a pattern written as {A,B} or <VENUE> or a prefix such as ..._* is checked by its stem
                stem_ok = any(t.startswith(tok) for t in re.findall(r"\b(?:SYNDICATE|MLB)_[A-Z0-9_]+\b", text))
                if not stem_ok:
                    missing.append(f"{r['id']}: {tok}")
    assert not missing, missing


@pytest.fixture
def clean_env(monkeypatch):
    for k in ("SYNDICATE_EXECUTION_MODE", "SYNDICATE_EXECUTION_LIVE_ARMED", "SYNDICATE_EXECUTION_KILL_SWITCH", "SYNDICATE_LIVE_CELL_GATE",
              "SYNDICATE_LIVE_MAKER_ONLY", "SYNDICATE_KALSHI_LIP_PILOT", "SYNDICATE_INPLAY_MIN_ASK"):
        monkeypatch.delenv(k, raising=False)
    return monkeypatch


def test_default_when_absent_execution_switches(clean_env):
    from syndicate.features.shared import execution_ledger as el

    assert el.execution_mode() == "paper"
    clean_env.setenv("SYNDICATE_EXECUTION_MODE", "livee")
    assert el.execution_mode() == "paper"          # a typo is paper
    clean_env.setenv("SYNDICATE_EXECUTION_MODE", "live")
    assert el.execution_mode() == "live"
    clean_env.delenv("SYNDICATE_EXECUTION_MODE")
    assert el.live_execution_armed() is False      # absent = not armed
    clean_env.setenv("SYNDICATE_EXECUTION_LIVE_ARMED", "on")
    assert el.live_execution_armed() is True


def test_default_when_absent_gates(clean_env):
    from syndicate.features.shared import live_cell_gate, live_maker_only, kalshi_lip_pilot, inplay_entries_live as iel

    assert live_cell_gate.enabled() is False and live_maker_only.enabled() is False and kalshi_lip_pilot.mode() == "off"
    clean_env.setenv("SYNDICATE_LIVE_CELL_GATE", "on")
    assert live_cell_gate.enabled() is True
    clean_env.setenv("SYNDICATE_KALSHI_LIP_PILOT", "live")
    assert kalshi_lip_pilot.mode() == "live"
    clean_env.setenv("SYNDICATE_KALSHI_LIP_PILOT", "yes")
    assert kalshi_lip_pilot.mode() == "off"        # anything but shadow or live is off
    assert iel.inplay_min_ask() == 0.55
    clean_env.setenv("SYNDICATE_INPLAY_MIN_ASK", "off")
    assert iel.inplay_min_ask() is None


def test_kill_switch_env_values(clean_env):
    from syndicate.features.shared import execution_guard as eg

    clean_env.setenv("SYNDICATE_EXECUTION_KILL_SWITCH", "engaged")
    assert eg.kill_switch_engaged()["engaged"] is True
    clean_env.setenv("SYNDICATE_EXECUTION_KILL_SWITCH", "1")
    assert eg.kill_switch_engaged()["source"] == "env"
