"""Layer 2 per-sport timing (lane `board-memory-owner`, 2026-12-08). Default-off: absent = no line, the loop
iterates `sport_slugs` itself."""

from __future__ import annotations

import pytest

from pipeline import layer2_shortlist as l2

FLAG = "SYNDICATE_LAYER2_SPORT_TIMING"


def _fake_build(seen):
    @l2._reports_sport_timing
    def build(selected_date, sport_slugs):
        for slug in l2._timed_sports(sport_slugs):
            if slug == "skip":
                continue
            seen.append(slug)
        return {"ok": True}

    return build


def test_off_prints_nothing_and_passes_the_iterable_through(monkeypatch, capsys):
    monkeypatch.delenv(FLAG, raising=False)
    slugs = ["nba", "nhl"]
    assert l2._timed_sports(slugs) is slugs
    seen: list[str] = []
    assert _fake_build(seen)("2026-12-08", slugs) == {"ok": True}
    assert seen == ["nba", "nhl"]
    assert "LAYER2_STAGE_TIMING" not in capsys.readouterr().out


def test_on_prints_one_line_with_every_sport_including_a_continue(monkeypatch, capsys):
    monkeypatch.setenv(FLAG, "1")
    seen: list[str] = []
    _fake_build(seen)("2026-12-08", ["nba", "skip", "nhl"])
    out = capsys.readouterr().out
    assert seen == ["nba", "nhl"]
    lines = [line for line in out.splitlines() if "LAYER2_STAGE_TIMING " in line]
    assert len(lines) == 1
    for token in ("date=2026-12-08", "total_s=", "pre_loop_s=", "loop_s=", "post_loop_s=", '"nba"', '"skip"', '"nhl"'):
        assert token in lines[0]


def test_reachability_off_vs_on(monkeypatch, capsys):
    monkeypatch.delenv(FLAG, raising=False)
    _fake_build([])("d", ["nba"])
    off = capsys.readouterr().out
    monkeypatch.setenv(FLAG, "on")
    _fake_build([])("d", ["nba"])
    on = capsys.readouterr().out
    assert "LAYER2_STAGE_TIMING" not in off and "LAYER2_STAGE_TIMING" in on


def test_a_raising_build_still_reports_and_reraises(monkeypatch, capsys):
    monkeypatch.setenv(FLAG, "1")

    @l2._reports_sport_timing
    def build(selected_date, sport_slugs):
        for _ in l2._timed_sports(sport_slugs):
            raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        build("d", ["nba"])
    assert "LAYER2_STAGE_TIMING" in capsys.readouterr().out
    assert getattr(l2._SPORT_TIMING, "build", None) is None


def test_the_real_build_is_wired():
    import inspect

    assert "_timed_sports(sport_slugs)" in inspect.getsource(l2.build_layer2_shortlist)
