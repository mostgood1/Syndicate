"""The cheat-sheet builder takes every `SYNDICATE_SHEETS_*` switch refresh-worker sees in the fleet env file: its Windows
tasks export only SYNDICATE_DATA_ROOT, so a sheet switch loaded on the fleet never reached it. Absent everywhere = off."""
from __future__ import annotations

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.shared import cheat_sheets as cs

_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("build_cheat_sheets", _ROOT / "scripts" / "build_cheat_sheets.py")
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)
LEAD = cs.PICK_MAX_LEAD_ENV


def _home(tmp_path, text):
    (tmp_path / "data").mkdir()
    if text is not None:
        (tmp_path / "local_production.env").write_text(text, encoding="utf-8")
    return tmp_path / "data"


def test_absent_file_takes_nothing(tmp_path):
    env = {}
    assert B.inherit_sheet_switches(_home(tmp_path, None), env) == {} and env == {}


def test_only_sheet_keys_are_taken(tmp_path):
    env = {}
    text = f"{LEAD}=nhl=12\nSYNDICATE_SHEETS_HOLD_OUT_PREGAME_TOTALS=ncaab\nOTHER=1\n"
    assert B.inherit_sheet_switches(_home(tmp_path, text), env) == {
        LEAD: "nhl=12", "SYNDICATE_SHEETS_HOLD_OUT_PREGAME_TOTALS": "ncaab"}
    assert "OTHER" not in env


def test_refresh_workers_scoped_key_wins_and_another_roles_is_ignored(tmp_path):
    env = {}
    B.inherit_sheet_switches(_home(tmp_path, f"{LEAD}=nhl=6\nREFRESH_WORKER__{LEAD}=nhl=12\n"), env)
    assert env[LEAD] == "nhl=12"
    home2 = tmp_path / "h2"
    home2.mkdir()
    env = {}
    assert B.inherit_sheet_switches(_home(home2, f"WEB__{LEAD}=nhl=12\n"), env) == {}


def test_the_process_env_wins(tmp_path):
    env = {LEAD: "nhl=24"}
    assert B.inherit_sheet_switches(_home(tmp_path, f"{LEAD}=nhl=12\n"), env) == {} and env[LEAD] == "nhl=24"


def test_the_taken_switch_reaches_the_pick_hold(tmp_path, monkeypatch):
    monkeypatch.delenv(LEAD, raising=False)
    card = {"commence_time": "2026-12-09T00:00:00Z"}
    evening = datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc)
    assert cs.pick_too_early(card, sport="nhl", now=evening) is False          # off
    B.inherit_sheet_switches(_home(tmp_path, f"{LEAD}=nhl=12\n"))              # os.environ, as main() calls it
    try:
        assert cs.pick_too_early(card, sport="nhl", now=evening) is True       # on
    finally:
        monkeypatch.delenv(LEAD, raising=False)
