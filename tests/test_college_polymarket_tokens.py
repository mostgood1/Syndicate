"""Polymarket college slug tokens (lane college-polymarket-tokens): absent = off; on, the measured tokens resolve."""
from __future__ import annotations

import pytest

from syndicate.features.shared import ncaab_team_registry as reg
from syndicate.features.shared import team_aliases as ta


def _clear():
    ta._ncaab_alias_to_name.cache_clear()
    ta._wncaab_alias_to_name.cache_clear()
    ta._DERIVED_MAPS.clear()
    for name in dir(ta):
        fn = getattr(ta, name)
        if hasattr(fn, "cache_clear") and name not in {"normalize"}:
            fn.cache_clear()


@pytest.fixture
def mode(monkeypatch):
    def set_(value):
        if value is None:
            monkeypatch.delenv(reg.POLYMARKET_TOKENS_ENV, raising=False)
        else:
            monkeypatch.setenv(reg.POLYMARKET_TOKENS_ENV, value)
        _clear()
    yield set_
    monkeypatch.delenv(reg.POLYMARKET_TOKENS_ENV, raising=False)
    _clear()


CASES = [("ncaab", "longwd", "Longwood Lancers"), ("ncaab", "ohiost", "Ohio State Buckeyes"),
         ("ncaab", "jmad", "James Madison Dukes"), ("wncaab", "ncst", "NC State Wolfpack"),
         ("ncaab", "umkc", "Kansas City Roos"), ("ncaab", "stjohn", "St. John's Red Storm"),
         ("ncaab", "morgst", "Morgan State Bears"), ("ncaab", "gmsn", "George Mason Patriots")]


@pytest.mark.parametrize("league, token, team", CASES)
def test_absent_is_today(mode, league, token, team):
    mode(None)
    assert ta.teams_match(league, token, team) is False


@pytest.mark.parametrize("league, token, team", CASES)
def test_on_resolves_the_measured_tokens(mode, league, token, team):
    mode("on")
    assert ta.teams_match(league, token, team) is True


def test_on_never_names_the_wrong_school(mode):
    mode("on")
    assert ta.teams_match("ncaab", "ohiost", "Ohio Bobcats") is False
    assert ta.teams_match("ncaab", "longwd", "Lindenwood Lions") is False


def test_every_table_school_is_a_registry_school():
    for league, table in reg._POLYMARKET_SLUG_TOKENS.items():
        schools = {row["school"] for row in reg.registry_rows(league)}
        assert set(table.values()) <= schools, league
