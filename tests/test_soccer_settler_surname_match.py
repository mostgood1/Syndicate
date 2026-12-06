"""Soccer settler: the default-off fourth tier, a surname unique in the match (`SYNDICATE_SOCCER_SETTLER_SURNAME_MATCH`)."""
from __future__ import annotations

import pytest

from syndicate.features.shared import population_outcomes_soccer as S


def _box(*names):
    half = len(names) // 2 or 1
    side = lambda ns: {"players": [{"player_name": n, "appeared": True} for n in ns]}  # noqa: E731
    return {"players": {"home": side(names[:half]), "away": side(names[half:])}}


BOX = _box("Nico O'Reilly", "Giorgi Tsitaishvili", "Pierre Ganiou", "Erling Haaland")


@pytest.mark.parametrize("value,on", [(None, False), ("", False), ("off", False), ("on", True), ("1", True)])
def test_switch(monkeypatch, value, on):
    if value is None:
        monkeypatch.delenv(S.SURNAME_MATCH_ENV, raising=False)
    else:
        monkeypatch.setenv(S.SURNAME_MATCH_ENV, value)
    assert S.surname_match_on() is on


@pytest.mark.parametrize("feed,espn", [("NIKO OREILLY", "Nico O'Reilly"),
                                       ("HEORHII TSITAISHVILI", "Giorgi Tsitaishvili"),
                                       ("ISMAELO GANIOU", "Pierre Ganiou")])
def test_the_12_05_misses_settle_only_with_the_switch_on(monkeypatch, feed, espn):
    monkeypatch.delenv(S.SURNAME_MATCH_ENV, raising=False)
    assert S.find_player(BOX, feed) == (None, S.REASON_PLAYER_NOT_IN_BOX)            # off == before
    monkeypatch.setenv(S.SURNAME_MATCH_ENV, "on")
    player, why = S.find_player(BOX, feed)
    assert why is None and player["player_name"] == espn                                # off != on


def test_a_shared_surname_refuses(monkeypatch):
    monkeypatch.setenv(S.SURNAME_MATCH_ENV, "on")
    box = _box("Nico O'Reilly", "Sean O'Reilly")
    assert S.find_player(box, "NIKO OREILLY") == (None, S.REASON_PLAYER_AMBIGUOUS)


def test_short_surname_and_one_token_names_stay_unmatched(monkeypatch):
    monkeypatch.setenv(S.SURNAME_MATCH_ENV, "on")
    box = _box("Pedro Gil", "Erling Haaland")
    assert S.find_player(box, "PABLO GIL") == (None, S.REASON_PLAYER_NOT_IN_BOX)      # 3 characters
    assert S.find_player(box, "Haaland")[1] is None                                    # tier 2 already did this
    assert S.find_player(box, "Kevin Smith") == (None, S.REASON_PLAYER_NOT_IN_BOX)


def test_earlier_tiers_still_win(monkeypatch):
    monkeypatch.setenv(S.SURNAME_MATCH_ENV, "on")
    assert S.find_player(BOX, "Nico O'Reilly")[0]["player_name"] == "Nico O'Reilly"
