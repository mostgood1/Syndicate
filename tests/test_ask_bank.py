"""The Ask question bank is data: it must stay valid, wide, and runnable through the current engines offline."""
from collections import Counter

from syndicate.features.ask_bank import coverage as C
from syndicate.features.ask_bank import loader


def test_bank_is_valid_and_wide():
    types = loader.load()
    assert loader.problems(types) == []
    assert len(types) >= 180
    assert sum(len(t["phrasings"]) for t in types) >= 1000
    sports = Counter(s for t in types for s in t["sports"])
    assert set(sports) == loader.SPORTS
    assert {p for t in types for p in t["phases"]} == loader.PHASES
    assert len({t["group"] for t in types}) >= 20


def test_amyns_own_words_are_kept():
    verb = [v for t in loader.load() for v in t["verbatim"]]
    assert any("14.5" in v for v in verb) and any("time dimension" in v for v in verb)


def test_harness_runs_offline_on_a_slice():
    types = [t for t in loader.load() if t["id"] in {"LEG-001", "PRC-001", "BLD-002", "WHY-001"}]
    rows = C.evaluate(types)["rows"]
    assert len(rows) == 4 and all(r["ctx"] for r in rows)
    assert not any(c["errors"] for r in rows for c in r["ctx"].values())
    assert all(C.verdict(r) in {"parsed", "weak", "none", "no engine", "untested"} for r in rows)
