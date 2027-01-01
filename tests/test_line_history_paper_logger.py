"""The paper logger must see a game whose Central slate file is dated the day BEFORE the UTC date (every tip from 6 PM CT on is that game)."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

FIX = Path(__file__).parent / "fixtures" / "nba_props_2026-12-31_late_game.csv"    # real rows: the 2027-01-01T02:11Z tip (8:11 PM CT on 12-31), from the 12-31 file


def _logger():
    spec = importlib.util.spec_from_file_location("lhpl", Path(__file__).parent.parent / "scripts" / "line_history_paper_logger.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def _at(m, monkeypatch, iso):
    real = datetime
    class Clock(real):
        @classmethod
        def now(cls, tz=None):
            return real.fromisoformat(iso).replace(tzinfo=timezone.utc)
    monkeypatch.setattr(m, "datetime", Clock)
    return real.fromisoformat(iso).replace(tzinfo=timezone.utc)


def _serve(m, monkeypatch, files):
    asked = []
    def ro(cmd):
        asked.append(cmd)
        for day, path in files.items():
            if f"_{day}.csv" in cmd:
                return "".join(l for l in open(path) if l.startswith("20") )
        return ""
    monkeypatch.setattr(m, "ro", ro)
    return asked


def test_a_late_tip_is_found_after_6pm_central(monkeypatch):
    m = _logger()
    # 6:30 PM CT on 12-31 is 00:30Z on 01-01: UTC "today" is 01-01, the game's file is the 12-31 one
    now = _at(m, monkeypatch, "2027-01-01T00:30:00")
    asked = _serve(m, monkeypatch, {"2026-12-31": FIX})
    cur = m.current(now.replace(hour=0, minute=0, second=0, microsecond=0))
    assert any(k[2] == "3d321437ea99e86cb237f71333fad8fc" for k in cur) and len(cur) >= 10
    assert any("props_2026-12-31.csv" in c for c in asked)


def test_a_930pm_central_tip_on_the_same_kind_of_file(monkeypatch, tmp_path):
    m = _logger()
    # the same real rows moved to a 9:30 PM CT tip on 01-01 (03:30Z on 01-02), in the 01-01 file, read at 6:10 PM CT (00:10Z on 01-02)
    fx = tmp_path / "f.csv"
    fx.write_text(FIX.read_text().replace("2027-01-01T02:11:00Z", "2027-01-02T03:30:00Z"))
    now = _at(m, monkeypatch, "2027-01-02T00:10:00")
    _serve(m, monkeypatch, {"2027-01-01": fx})
    cur = m.current(now.replace(hour=0, minute=0, second=0, microsecond=0))
    assert len(cur) >= 10 and all(k[3] == "2027-01-02T03:30:00Z" for k in cur)


def test_nhl_reads_yesterdays_file_too(monkeypatch):
    m = _logger()
    now = _at(m, monkeypatch, "2027-01-01T00:30:00")
    asked = []
    monkeypatch.setattr(m, "ro", lambda cmd: asked.append(cmd) or "")
    monkeypatch.setattr(m, "nhl_schedule", lambda today: {})
    monkeypatch.setattr(m, "OUT", "/nonexistent/x"); monkeypatch.setattr(m, "NHL_LOG", "/nonexistent/x/log")
    monkeypatch.setattr(m.sys, "argv", ["x", "--dry"])
    m.nhl(now, now.replace(hour=0, minute=0, second=0, microsecond=0))
    days = sorted(c.split("date=")[1].split("/")[0] for c in asked if "date=" in c)
    assert days == ["2026-12-31", "2027-01-01", "2027-01-02"]
