import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import local_production as lp


def _at(minute):
    return dt.datetime(2026, 12, 22, 8, minute, tzinfo=dt.timezone.utc)


def test_off_by_default_changes_nothing():
    job = lp.ScheduledJob("j", 0, 0, ("x",), every_minutes=60, phase_minute=17)
    assert lp.job_is_due(job, _at(1), None, None) is True
    assert lp.job_is_due(job, _at(1), None, None, stagger=False) is True


def test_on_waits_for_phase_then_runs():
    job = lp.ScheduledJob("j", 0, 0, ("x",), every_minutes=60, phase_minute=17)
    assert lp.job_is_due(job, _at(1), None, None, stagger=True) is False
    assert lp.job_is_due(job, _at(17), None, None, stagger=True) is True
    # still honours the interval: started 10 min ago -> not due even in phase
    assert lp.job_is_due(job, _at(20), None, _at(10).isoformat(), stagger=True) is False


def test_phase_zero_jobs_unaffected():
    job = lp.ScheduledJob("j", 0, 0, ("x",), every_minutes=15)
    assert lp.job_is_due(job, _at(0), None, None, stagger=True) is True


def test_flag_reader():
    assert lp.job_stagger_on({}) is False
    assert lp.job_stagger_on({"SYNDICATE_JOB_STAGGER": "on"}) is True
