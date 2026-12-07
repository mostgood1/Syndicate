"""The weekly MLB season-artifact job exits 0 in the off-season instead of failing (MLB caretaker, 2026-12-06)."""
from __future__ import annotations

import importlib.util
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    spec = importlib.util.spec_from_file_location("publish_mlb_season_artifacts_t",
                                                  ROOT / "scripts" / "publish_mlb_season_artifacts.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class _Clock(datetime):
    fixed = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.fixed


def test_off_season_skips_with_rc_0_and_builds_nothing(monkeypatch, capsys):
    mod = _load()
    monkeypatch.setattr(mod, "datetime", _Clock)
    monkeypatch.setattr(sys, "argv", ["publish_mlb_season_artifacts.py"])
    monkeypatch.setattr(mod, "_data_root", lambda: (_ for _ in ()).throw(AssertionError("must not build")))
    assert mod.main() == 0
    assert "SKIP off-season" in capsys.readouterr().out


def test_force_and_explicit_season_still_build(monkeypatch):
    mod = _load()
    monkeypatch.setattr(mod, "datetime", _Clock)
    for argv in (["x", "--force"], ["x", "--season", "2026"]):
        monkeypatch.setattr(sys, "argv", argv)
        monkeypatch.setattr(mod, "_data_root", lambda: (_ for _ in ()).throw(RuntimeError("reached build")))
        try:
            mod.main()
        except RuntimeError as exc:
            assert str(exc) == "reached build"
        else:
            raise AssertionError("expected the build path")


def test_in_season_builds(monkeypatch):
    mod = _load()

    class _June(_Clock):
        fixed = datetime(2026, 6, 1, tzinfo=timezone.utc)

    monkeypatch.setattr(mod, "datetime", _June)
    monkeypatch.setattr(sys, "argv", ["x"])
    monkeypatch.setattr(mod, "_data_root", lambda: (_ for _ in ()).throw(RuntimeError("reached build")))
    try:
        mod.main()
    except RuntimeError:
        pass
    else:
        raise AssertionError("expected the build path")
