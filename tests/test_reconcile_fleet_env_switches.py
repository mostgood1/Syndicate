"""The cheat-sheet reconcile takes the soccer settler surname switch from the fleet env file (its Windows task
exports only SYNDICATE_DATA_ROOT), so the sheets grade like the fleet. Absent everywhere = off."""
from __future__ import annotations

import importlib.util
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("reconcile_cheat_sheets", _ROOT / "scripts" / "reconcile_cheat_sheets.py")
R = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(R)
KEY = "SYNDICATE_SOCCER_SETTLER_SURNAME_MATCH"


def _home(tmp_path, text):
    (tmp_path / "data").mkdir()
    if text is not None:
        (tmp_path / "local_production.env").write_text(text, encoding="utf-8")
    return tmp_path / "data"


def test_absent_file_or_key_takes_nothing(tmp_path):
    env = {}
    assert R.inherit_fleet_switches(_home(tmp_path, None), env) == {} and KEY not in env
    env = {}
    assert R.inherit_fleet_switches(tmp_path / "data", env) == {}


def test_a_global_key_is_taken(tmp_path):
    env = {}
    assert R.inherit_fleet_switches(_home(tmp_path, f"{KEY}=on\nOTHER=1\n"), env) == {KEY: "on"}
    assert env == {KEY: "on"}                                    # only the listed switch, never OTHER


def test_refresh_workers_scoped_key_wins_and_another_roles_is_ignored(tmp_path):
    env = {}
    R.inherit_fleet_switches(_home(tmp_path, f"{KEY}=off\nREFRESH_WORKER__{KEY}=on\n"), env)
    assert env[KEY] == "on"
    home2 = tmp_path / "h2"; home2.mkdir()
    env = {}
    assert R.inherit_fleet_switches(_home(home2, f"WEB__{KEY}=on\n"), env) == {}


def test_the_process_env_wins(tmp_path):
    env = {KEY: "off"}
    assert R.inherit_fleet_switches(_home(tmp_path, f"{KEY}=on\n"), env) == {} and env[KEY] == "off"


def test_the_taken_switch_reaches_the_settler(tmp_path, monkeypatch):
    from syndicate.features.shared import population_outcomes_soccer as S
    monkeypatch.delenv(KEY, raising=False)
    assert S.surname_match_on() is False
    R.inherit_fleet_switches(_home(tmp_path, f"{KEY}=on\n"))           # os.environ, as main() calls it
    try:
        assert S.surname_match_on() is True
    finally:
        monkeypatch.delenv(KEY, raising=False)


def test_every_settler_grading_key_is_inherited():
    """A key the soccer settler reads but the reconcile does not inherit grades the sheets unlike the scorecard."""
    from syndicate.features.shared import population_outcomes_soccer as S
    keys = {v for k, v in vars(S).items() if k.endswith("_ENV") and isinstance(v, str) and v.startswith("SYNDICATE_")}
    assert keys and keys <= set(R.FLEET_ENV_SWITCHES), sorted(keys - set(R.FLEET_ENV_SWITCHES))


def test_fuzzy_name_switch_reaches_the_settler(tmp_path, monkeypatch):
    from syndicate.features.shared import population_outcomes_soccer as S
    monkeypatch.delenv(S.FUZZY_NAME_ENV, raising=False)
    assert S.fuzzy_name_on() is False
    env = {}
    assert R.inherit_fleet_switches(_home(tmp_path, f"REFRESH_WORKER__{S.FUZZY_NAME_ENV}=on\n"), env) == {S.FUZZY_NAME_ENV: "on"}
    monkeypatch.setenv(S.FUZZY_NAME_ENV, env[S.FUZZY_NAME_ENV])
    assert S.fuzzy_name_on() is True
