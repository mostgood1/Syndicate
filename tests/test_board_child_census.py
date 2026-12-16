"""Heap census for the board child: default off, bounded, and it finds a planted big container."""
import json

from pipeline import board_child_census as census
from pipeline import board_build_process as bbp

PLANTED = {i: [i] * 3 for i in range(30_000)}


def test_off_by_default_and_on_values(monkeypatch):
    monkeypatch.delenv(census.CENSUS_ENV, raising=False)
    assert census.census_enabled() is False
    for v in ("1", "on", "TRUE"):
        monkeypatch.setenv(census.CENSUS_ENV, v)
        assert census.census_enabled() is True
    monkeypatch.setenv(census.CENSUS_ENV, "0")
    assert census.census_enabled() is False


def test_census_names_the_planted_module_global():
    doc = json.loads(census.census_line(3).split(" ", 1)[1])
    assert doc["build"] == 3 and doc["gc_objects"] > 0 and doc["types"]
    owners = [c["owner"] for c in doc["containers"]]
    assert f"{__name__}.PLANTED" in owners


class _Guard:
    def acquire(self, *a):
        return True

    def release(self):
        pass


def _recycler(counter):
    return bbp.PostBuildRecycler(_Guard(), decide=lambda trim: (False, "ok", {}), completed=lambda: counter[0])


def test_recycler_census_off_is_silent_and_on_is_bounded(monkeypatch):
    logs = []
    monkeypatch.setattr(bbp, "_log", logs.append)
    c = [0]
    r = _recycler(c)
    monkeypatch.delenv(census.CENSUS_ENV, raising=False)
    c[0] = 1
    r.poll()
    assert not [l for l in logs if "BOARD_CHILD_CENSUS" in l]          # off != on
    monkeypatch.setenv(census.CENSUS_ENV, "on")
    monkeypatch.setenv(census.CENSUS_MAX_ENV, "2")
    for n in (2, 3, 4):
        c[0] = n
        r.poll()
    assert len([l for l in logs if l.startswith("BOARD_CHILD_CENSUS ")]) == 2   # capped per child
