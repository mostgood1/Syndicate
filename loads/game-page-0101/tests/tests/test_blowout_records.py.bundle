"""One records file (scenario/blowout_records.json) feeds the men's and women's blowout flags on the Ask card and the funnel's record groups; a missing or broken file keeps today's text and numbers; an empty plan size shows none."""
import json
import pathlib
import shutil

import pytest

from syndicate.features.scenario import blowout as BO
from syndicate.features.scenario import blowout_records as BR
from syndicate.features.shared import signal_score_rules as ssr

FIX = pathlib.Path(__file__).parent / "desk_fixtures" / "blowout_records.json"      # the evaluation owner's file, sha256 07697ffd...


def g(home=88, away=58, left=270.0, period=2, **kw):
    d = {"home": "Houston", "away": "Corpus Christi", "home_pts": home, "away_pts": away, "period": period, "clock_seconds": left, "state": "in", "final": False}
    d.update(kw)
    return d


def fan(line=170.5, under=-115, age=30):
    return {"line": line, "over": -105, "under": under, "age_s": age}


@pytest.fixture
def root(tmp_path, monkeypatch):
    (tmp_path / "scenario").mkdir()
    monkeypatch.setattr(BR, "_root", lambda root=None: tmp_path)
    BR._CACHE["key"] = None
    return tmp_path


def put(root, doc=None):
    p = root / "scenario" / "blowout_records.json"
    if doc is None:
        shutil.copy(FIX, p)
    else:
        p.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding="utf-8")


def test_no_file_or_a_broken_file_keeps_todays_text_and_numbers(root):
    old = " ".join(BO.flag(g(), fan())["lines"])
    assert "76% of 59" in old and "Plan size for a lead of 30+: $50." in old
    for bad in ("not json {", {"schema": "other", "rows": []}, {"schema": "blowout_records_v1", "rows": "x"}, "[]"):
        put(root, bad)
        assert " ".join(BO.flag(g(), fan())["lines"]) == old
        assert ssr._rec("men_fanatics_30")[0] is ssr.RECORDS["men_fanatics_30"]


def test_the_men_fanatics_flag_reads_the_file_with_its_status_wording_and_no_plan_size_when_empty(root):
    put(root)
    t = " ".join(BO.flag(g(), fan())["lines"])                       # lead 30
    assert "the under won 58 of 102 games, +5.9% return (90% range -9.3% to +21.2%)" in t and "Status: not proven: the return is positive but the 90% range includes zero" in t
    assert "Delay: ESPN state read 40 s late" in t and "76% of 59" not in t and "Plan size" not in t and "$50" not in t
    w = " ".join(BO.flag(g(home=84, away=58), fan(line=165.5))["lines"])      # lead 26
    assert "86 of 145 games, +11.5% return (90% range -1.1% to +24.6%)" in w and "53% of 97" not in w and "Plan size" not in w


def test_a_plan_size_the_file_carries_is_shown_and_nothing_else_is(root):
    d = json.loads(FIX.read_text())
    for r in d["rows"]:
        if r["book"] == "Fanatics" and r["lead_band"] == "30+" and r["sport"] == "men's college":
            r["plan_size"] = 40
    put(root, d)
    assert "Plan size for a lead of 30+: $40." in " ".join(BO.flag(g(), fan())["lines"])


def test_a_row_that_cannot_be_graded_shows_its_own_status_and_no_numbers(root):
    d = json.loads(FIX.read_text())
    for r in d["rows"]:
        if r["book"] == "Fanatics" and r["lead_band"] == "30+" and r["sport"] == "men's college":
            r.update(games=None, return_pct=None, range90_pct=None, status="not graded: no quotes")
    put(root, d)
    t = " ".join(BO.flag(g(), fan())["lines"])
    assert "not graded: no quotes" in t and "76% of 59" not in t and "return (90% range" not in t


def test_the_funnel_reads_the_same_numbers_and_the_plan_size_is_empty(root):
    put(root)
    r = ssr._record("men_fanatics_30")
    assert (r["games"], r["return_pct"], r["low_90"], r["high_90"]) == (102, 5.9, -9.3, 21.2) and r["status"].startswith("not proven")
    assert ssr._rec("men_fanatics_30")[0]["plan"] is None and ssr._rec("men_other_30")[0]["plan"] is None
    assert ssr._rec("men_other_30")[0]["lo"] == 24.0 and ssr._rec("women_30")[0]["lo"] == 27.7 and ssr._rec("women_20_29")[0]["lo"] == -19.8
    assert ssr._rec("men_fanatics_30")[0]["lo"] < 0           # the 30+ Fanatics group no longer clears the "low bound above zero" need, so it reads as a watch, not an opportunity


def test_the_women_flag_is_the_funnel_group_and_the_file_note_is_carried(root):
    put(root)
    from syndicate.features.scenario import blowout as B
    f = B.flag_women({"home": "A", "away": "B", "home_pts": 80, "away_pts": 50, "period": 4, "clock_seconds": 240.0, "state": "in", "final": False},
                     [{"book": "draftkings", "line": 160.5, "over": -110, "under": -115, "age_s": 20, "seen_age_s": 10, "gone": False}], 1000.0)
    t = " ".join(f["lines"])
    assert "the under won 88 of 117 games, +40.0% return" in t and "+46.5%" not in t and "paused" in t and "Plan size" not in t


def test_a_rule_the_alert_record_file_marks_paused_is_held_at_watch_with_its_note_and_nothing_is_raised(root):
    from tests.test_signal_score_rules import NOW, _iso, _write
    g = {"home": "W Home", "away": "W Away", "period": 4, "clock_seconds": 240, "home_pts": 50, "away_pts": 100, "state": "in",
         "clock_moved_at": _iso(NOW - 3), "score_moved_at": _iso(NOW - 3), "updated": _iso(NOW - 3), "home_fouls_half": 1, "away_fouls_half": 2, "bonus_teams": 0}
    _write(root, "live_box_wncaab.json", {"updated": _iso(NOW - 5), "games": {"w1": g}})
    _write(root, "live_total_lines_wncaab.json", {"games": {"w1": {"g": {"books": [{"book": "betmgm", "line": 182.5, "over": -105, "under": -110, "at": _iso(NOW - 8), "live": True}]}}}})
    women = lambda: [r for r in ssr.build(root, NOW)["rows"] if r["rule_id"] == "blowout_under_women"][0]
    assert women()["stage"] == "opportunity" and "paused_note" not in women()
    (root / "scenario" / "gap_record.json").write_text(json.dumps({"rows": [], "paused_rules": {"blowout_under_w": "Paused: tracking on paper."}}), encoding="utf-8")
    r = women()
    assert r["stage"] == "watch" and r["watch_kind"] == "paused" and r["paused_note"] == "Paused: tracking on paper." and r["plan_size_display_only"] is None
