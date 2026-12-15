import datetime as dt

from scripts import cheat_sheet_review_alert as alert

NOW = dt.datetime(2026, 12, 14, 14, 10, tzinfo=dt.timezone.utc)  # 8:10 AM CT


def _review(**kw):
    base = {"date": "2026-12-14", "scope": "official",
            "health": [{"level": "ok", "check": "season record", "detail": "fresh"}],
            "trends": {}, "flags": [], "price_flags": []}
    base.update(kw)
    return base


def _score(generated="2026-12-14T12:52:35+00:00", **kw):
    base = {"generated_at": generated, "record_check": {"checked": 5, "matched": 5, "mismatches": []},
            "versions": [1, 2]}
    base.update(kw)
    return base


def test_healthy_day_needs_no_look():
    r = alert.evaluate(_review(), _score(), NOW)
    assert not r["needs_look"] and r["fail"] == [] and r["warn"] == []


def test_warn_flag_stale_and_mismatch_each_need_a_look():
    warn = alert.evaluate(_review(health=[{"level": "warn", "check": "soccer", "detail": "79%"}]), _score(), NOW)
    assert warn["warn"] == ["soccer: 79%"] and warn["needs_look"]
    flag = alert.evaluate(_review(flags=["Value / nhl: FLAG"]), _score(), NOW)
    assert flag["flags"] and flag["needs_look"]
    stale = alert.evaluate(_review(date="2026-12-13"), _score(), NOW)
    assert stale["fail"] and "STALE" in stale["fail"][0]
    old_card = alert.evaluate(_review(), _score(generated="2026-12-14T09:00:00+00:00"), NOW)
    assert any("scorecard STALE" in w for w in old_card["warn"])
    bad = alert.evaluate(_review(), _score(record_check={"checked": 5, "matched": 4, "mismatches": ["x"]}), NOW)
    assert bad["fail"] and "MISMATCH" in bad["fail"][0]


def test_missing_files_are_loud():
    r = alert.evaluate(None, None, NOW)
    assert r["fail"] and r["warn"]
    assert alert.message(r)["subject"].startswith("cheat sheets:")
