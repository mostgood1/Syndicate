"""TTL prewarm for the combined board (lane `board-memory-owner`, 2026-12-08).

Default-off: with `SYNDICATE_COMBINED_BOARD_TTL_PREWARM_SECONDS` absent the warmer
must rebuild nothing the overlay rule did not already rebuild.
"""

from __future__ import annotations

import pytest

from pipeline import intelligence_state as st

KEY = (("2026-12-07",), "all", None)
FLAG = "SYNDICATE_COMBINED_BOARD_TTL_PREWARM_SECONDS"


@pytest.fixture()
def board(monkeypatch):
    monkeypatch.setenv("SYNDICATE_INTELLIGENCE_COMBINED_BOARD_CACHE_SECONDS", "180")
    monkeypatch.setenv("SYNDICATE_INPLAY_OVERLAY_CACHE_EXPIRY", "off")
    monkeypatch.setenv("SYNDICATE_COMBINED_BOARD_SHARED_COPY", "off")
    monkeypatch.delenv(FLAG, raising=False)
    monkeypatch.setattr(st, "_ensure_combined_board_overlay_warmer", lambda: None)
    st._COMBINED_INTELLIGENCE_RESPONSE_CACHE.clear()
    st._COMBINED_OVERLAY_MTIME_BY_KEY.clear()
    st._COMBINED_BOARD_ACTIVE_KEYS.clear()
    builds: list[str] = []
    monkeypatch.setattr(st, "read_layer2_shortlist", lambda d: None)
    monkeypatch.setattr(st, "_read_single_date_response_for_combining", lambda d: builds.append(d))
    monkeypatch.setattr(st, "board_l2a_fallback_enabled", lambda: True)

    def read():
        st.read_combined_intelligence_response(dates=list(KEY[0]))
        return len(builds)

    def age_entry(seconds):
        built_at, payload = st._COMBINED_INTELLIGENCE_RESPONSE_CACHE[KEY]
        st._COMBINED_INTELLIGENCE_RESPONSE_CACHE[KEY] = (built_at - seconds, payload)

    yield read, age_entry, builds
    st._COMBINED_INTELLIGENCE_RESPONSE_CACHE.clear()
    st._COMBINED_BOARD_ACTIVE_KEYS.clear()


def test_off_by_default_the_warmer_leaves_a_near_expiry_board_alone(board):
    read, age_entry, builds = board
    assert read() == 1
    age_entry(170)
    assert st._warm_combined_board_overlays_once() == []
    assert len(builds) == 1
    assert read() == 1  # still inside the 180 s TTL


def test_on_rebuilds_ahead_of_the_ttl_so_the_next_poll_is_warm(board, monkeypatch, capsys):
    read, age_entry, builds = board
    monkeypatch.setenv(FLAG, "30")
    assert read() == 1
    age_entry(100)
    assert st._warm_combined_board_overlays_once() == []  # not yet inside the lead
    age_entry(60)  # 160 s old: inside the last 30 s
    warmed = st._warm_combined_board_overlays_once()
    assert [w["reason"] for w in warmed] == ["ttl"] and warmed[0]["rebuilt"] is True
    assert len(builds) == 2
    assert "COMBINED_BOARD_TTL_PREWARMED" in capsys.readouterr().out
    age_entry(40)  # the poll that would have been 200 s old is now 40 s old
    assert read() == 2


def test_reachability_off_vs_on(board, monkeypatch):
    read, age_entry, builds = board
    read()
    age_entry(170)
    st._warm_combined_board_overlays_once()
    off = len(builds)
    monkeypatch.setenv(FLAG, "30")
    st._warm_combined_board_overlays_once()
    assert len(builds) == off + 1


def test_a_board_nobody_watches_is_not_prewarmed(board, monkeypatch):
    read, age_entry, builds = board
    monkeypatch.setenv(FLAG, "30")
    read()
    st._COMBINED_BOARD_ACTIVE_KEYS[KEY] -= st._COMBINED_BOARD_ACTIVE_WINDOW_SECONDS + 1
    age_entry(170)
    assert st._warm_combined_board_overlays_once() == []
    assert len(builds) == 1


@pytest.mark.parametrize("raw,expected", [("", 0.0), ("0", 0.0), ("-5", 0.0), ("lots", 0.0), ("nan", 0.0),
                                          ("30", 30.0), ("500", 90.0)])
def test_lead_parsing_and_clamp_to_half_the_ttl(board, monkeypatch, raw, expected):
    monkeypatch.setenv(FLAG, raw)
    assert st._combined_board_ttl_prewarm_lead_seconds() == expected


def test_a_request_still_serves_the_cache_inside_the_ttl_with_the_flag_on(board, monkeypatch):
    read, age_entry, builds = board
    monkeypatch.setenv(FLAG, "30")
    read()
    age_entry(170)
    assert read() == 1  # only the warmer forces; a request inside the TTL never rebuilds
