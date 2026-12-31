"""game_time.py: one Central slate rule, one start label, one status vocabulary (display only), and a ratchet so no new "today" helper appears."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from syndicate.features.shared import game_time as gt

ROOT = Path(__file__).resolve().parents[1]


def test_late_west_coast_game_stays_on_its_own_central_day():
    # 07-04 23:05 CT is 07-05 04:05Z: Central 07-04, Eastern and UTC 07-05.
    assert gt.slate_date_of("2026-07-05T04:05:00Z").isoformat() == "2026-07-04"
    assert gt.venue_date_of("2026-07-05T04:05:00Z").isoformat() == "2026-07-05"


@pytest.mark.parametrize("hour_utc,rollback,expected", [(6, 0, "2026-12-31"), (6, 6, "2026-12-30"), (12, 6, "2026-12-31"), (11, 6, "2026-12-30")])
def test_slate_today_rollback_is_a_display_rule(hour_utc, rollback, expected):
    # 06:30 UTC on 12-31 is 00:30 CT; 12:00 UTC is 06:00 CT.
    now = datetime(2026, 12, 31, hour_utc, 30 if hour_utc == 6 else 0, tzinfo=timezone.utc)
    assert gt.slate_today(now, rollback_hour=rollback).isoformat() == expected


def test_format_start_is_always_ct():
    assert gt.format_start("2026-12-31T18:00:00Z") == "12:00 PM CT"
    assert gt.format_start("2026-07-25T00:30:00Z") == "7:30 PM CT"          # summer: still "CT", never CDT
    assert gt.format_start("2026-07-25T00:30:00Z", "long") == "Fri Jul 24 · 7:30 PM CT"
    assert gt.format_start("") == "" and gt.format_start("not a time") == ""


STATUS_TABLE = [
    ("", "pregame"), ("Scheduled", "pregame"), ("STATUS_SCHEDULED", "pregame"), ("pre", "pregame"), ("Pre-Game", "pregame"), ("FUT", "pregame"), ("7:30 PM CT", "pregame"),
    ("Warmup", "starting"), ("Delayed Start", "starting"), ("Delayed", "starting"),
    ("live", "live"), ("in_progress", "live"), ("inprogress", "live"), ("In Progress", "live"), ("in_play", "live"), ("STATUS_IN_PROGRESS", "live"),
    ("Q1 10:06", "live"), ("P1 9:08", "live"), ("Top 3rd", "live"), ("Halftime", "live"), ("CRIT", "live"), ("OT", "live"), ("45'+2", "live"),
    ("Final", "final"), ("Final/OT", "final"), ("F/OT", "final"), ("post", "final"), ("OFF", "final"), ("Game Over", "final"), ("Completed", "final"),
    ("Postponed", "not_played"), ("Postponed D", "not_played"), ("Cancelled", "not_played"), ("Canceled", "not_played"), ("Suspended", "not_played"),
]


@pytest.mark.parametrize("text,expected", STATUS_TABLE)
def test_status_vocabulary_one_answer(text, expected):
    assert gt.classify_status(text)[0] == expected


def test_delayed_with_a_score_is_a_rain_delay_not_a_late_start():
    assert gt.classify_status("Delayed", has_score=True)[0] == "live"


def test_clock_never_decides_unless_asked_and_says_so():
    row = {"status": "scheduled", "commence_time": "2026-12-31T18:00:00Z"}
    now = datetime(2026, 12, 31, 18, 7, tzinfo=timezone.utc)
    plain = gt.classify_game(row, now=now)
    assert plain["state"] == "pregame" and plain["past_start"] is True and plain["started_by"] == "none"
    clocked = gt.classify_game(row, now=now, use_clock=True)
    assert clocked["state"] == "live" and clocked["started_by"] == "clock"
    assert gt.classify_game({"status": "Postponed", "commence_time": "2026-12-31T18:00:00Z"}, now=now, use_clock=True)["state"] == "not_played"


def test_unknown_words_stay_pregame_and_say_so_even_with_the_clock():
    got = gt.classify_game({"status": "zzz", "commence_time": "2026-12-31T18:00:00Z"}, now=datetime(2026, 12, 31, 19, tzinfo=timezone.utc), use_clock=True)
    assert got["state"] == "pregame" and got["reason"].startswith("unknown")


def test_slate_counts_games_not_rows_and_labels_every_state():
    rows = [
        {"game_id": "a", "status": "live", "commence_time": "2026-12-31T18:00:00Z"},
        {"game_id": "a", "status": "live", "commence_time": "2026-12-31T18:00:00Z"},   # a second bet row on the same game
        {"game_id": "b", "status": "final", "commence_time": "2026-12-31T16:00:00Z"},
        {"game_id": "c", "status": "postponed", "commence_time": "2026-12-31T20:00:00Z"},
        {"game_id": "d", "status": "scheduled", "commence_time": "2026-12-31T23:00:00Z"},
        {"game_id": "e", "status": "scheduled", "commence_time": "2027-01-01T01:00:00Z"},  # 7 PM CT 12-31
        {"game_id": "f", "status": "scheduled", "commence_time": "2027-01-01T07:00:00Z"},  # 1 AM CT 01-01: next slate
    ]
    from datetime import date
    out = gt.slate_counts(rows, slate_date=date(2026, 12, 31))
    assert out == {"games": 5, "live": 1, "pregame": 2, "starting": 0, "final": 1, "not_played": 1}


def test_ratchet_no_new_utc_or_server_local_day_helpers():
    """A new place must not make its own "today": naive date.today() and UTC-date keys may only shrink. Allowlist is today's count."""
    pat = re.compile(r"date\.today\(\)|datetime\.now\(\)\.date\(\)|now\(timezone\.utc\)\.date\(\)|utcnow\(\)\.date\(\)|now\(UTC\)\.date\(\)")
    hits = 0
    for base in ("syndicate", "pipeline"):
        for path in (ROOT / base).rglob("*.py"):
            if "native" in path.parts or path.name == "game_time.py":
                continue
            hits += len(pat.findall(path.read_text(encoding="utf-8", errors="ignore")))
    assert hits <= ALLOWED_NAIVE_DAY_KEYS, f"{hits} naive/UTC day keys now; the audit counted {ALLOWED_NAIVE_DAY_KEYS}. Use game_time.slate_today / slate_date_of."


ALLOWED_NAIVE_DAY_KEYS = 34  # measured 2026-12-31; may shrink, must never grow
