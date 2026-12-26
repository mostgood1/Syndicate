"""Signal-score counts: the stages, the empty last stage with its reason, and the default-off atomic writer."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import syndicate.features.shared.signal_score_counts as ssc

NOW = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)


def _rec(k, *, sport="nba", kind="prop", gs="pregame", mp=0.55, vc=None, t="2026-12-26T10:00:00Z", ct="2026-12-26T23:00:00Z"):
    return {"k": k, "sport": sport, "kind": kind, "gs": gs, "mp": mp, "vc": vc, "t": t, "ct": ct}


def _cell(doc, sport, phase, kind):
    return next(s for s in doc["stages"] if (s["sport"], s["phase"], s["type"]) == (sport, phase, kind))


def test_stage_counts_and_dedup():
    recs = [
        _rec("a"), _rec("a"),  # a repeat sighting of one line counts once
        _rec("b", mp=None),  # no sim
        _rec("c", vc=ssc.LOSES),  # sim, but the cell is a measured loser
        _rec("d", kind="game"),
        _rec("e", gs="live"),  # same sport, other phase
    ]
    doc = ssc.build_counts(recs, now=NOW)
    pre = _cell(doc, "nba", "pregame", "prop")
    assert (pre["all_lines"], pre["with_sim"], pre["eligible"]) == (3, 2, 1)
    assert _cell(doc, "nba", "pregame", "game")["all_lines"] == 1
    assert _cell(doc, "nba", "live", "prop")["all_lines"] == 1
    assert doc["totals"]["all_lines"] == 5


def test_last_stages_are_empty_and_say_why():
    doc = ssc.build_counts([_rec("a")], now=NOW)
    assert doc["proven"]["any"] is False
    assert doc["totals"]["opportunity"] == 0 and doc["totals"]["place"] == 0
    cell = doc["stages"][0]
    assert cell["blocked"] == {"opportunity": "no_proven_signal", "place": "no_opportunity"}
    assert set(doc["reason_text"]) == {"no_proven_signal", "no_opportunity"}
    assert doc["proven"]["why_empty"] == ssc.REASON_TEXT["no_proven_signal"]


def test_empty_input_is_a_valid_document():
    doc = ssc.build_counts([], now=NOW)
    assert doc["stages"] == [] and doc["totals"]["all_lines"] == 0 and doc["schema"] == 1


def test_junk_records_are_ignored():
    doc = ssc.build_counts([None, {}, {"k": "x"}, {"sport": "nba"}, _rec("ok")], now=NOW)
    assert doc["totals"]["all_lines"] == 1


def test_off_by_default_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv(ssc.ENV_FLAG, raising=False)
    assert ssc.refresh_counts("2026-12-26", data_root=tmp_path) == {"status": "off"}
    assert not (tmp_path / "signal_score").exists()


def test_on_writes_atomically_from_population_parts(tmp_path, monkeypatch):
    monkeypatch.setenv(ssc.ENV_FLAG, "on")
    reports = tmp_path / "reports"
    pop = reports / "intelligence" / "opportunity_population"
    pop.mkdir(parents=True)
    (pop / "2026-12-26__nba__part000.jsonl").write_text(json.dumps(_rec("a")) + "\nnot json\n" + json.dumps(_rec("b", mp=None)) + "\n")
    (pop / "2026-12-25__nba__part000.jsonl").write_text(json.dumps(_rec("old")) + "\n")  # another day: not counted
    out = ssc.refresh_counts("2026-12-26", now=NOW, reports_root=reports, data_root=tmp_path / "data")
    assert out["status"] == "written" and out["records"] == 2
    doc = json.loads((tmp_path / "data" / "signal_score" / "counts.json").read_text())
    assert doc["totals"]["all_lines"] == 2 and doc["totals"]["eligible"] == 1
    assert not list((tmp_path / "data" / "signal_score").glob("*.tmp*"))


def test_writer_failure_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv(ssc.ENV_FLAG, "1")
    blocker = tmp_path / "file"
    blocker.write_text("x")
    out = ssc.refresh_counts("2026-12-26", reports_root=tmp_path, data_root=blocker)  # data_root is a file
    assert out["status"] == "error"


def test_proven_signals_open_the_opportunity_code():
    doc = ssc.build_counts([_rec("a")], now=NOW, proven=[{"name": "x", "gain_lb": 0.001}])
    assert doc["proven"]["any"] is True and doc["proven"]["why_empty"] is None
    assert doc["stages"][0]["blocked"]["opportunity"] != "no_proven_signal"


def test_throttle_skips_a_second_count_inside_the_interval(tmp_path, monkeypatch):
    monkeypatch.setenv(ssc.ENV_FLAG, "on")
    monkeypatch.setenv(ssc.MIN_INTERVAL_ENV, "3600")
    ssc._last_run.clear()
    first = ssc.refresh_counts("2026-12-26", now=NOW, reports_root=tmp_path, data_root=tmp_path / "d", throttle=True)
    second = ssc.refresh_counts("2026-12-26", now=NOW, reports_root=tmp_path, data_root=tmp_path / "d", throttle=True)
    assert first["status"] == "written" and second == {"status": "throttled"}
    # an unthrottled call (a script or test) is never skipped
    assert ssc.refresh_counts("2026-12-26", now=NOW, reports_root=tmp_path, data_root=tmp_path / "d")["status"] == "written"


def test_the_shortlist_build_calls_the_counter_behind_the_flag():
    import inspect
    import pipeline.layer2_shortlist as shortlist

    src = inspect.getsource(shortlist.build_layer2_shortlist)
    assert "signal_score_counts" in src and "write_enabled()" in src and "throttle=True" in src
