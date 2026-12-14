"""Soccer settler tier 5: `SYNDICATE_SOCCER_SETTLER_FUZZY_NAME`, a near spelling of one roster player (default-off)."""
from __future__ import annotations

import pytest

from syndicate.features.shared import population_outcomes_soccer as S

SQUAD = ["Erling Haaland", "Pedro Porro", "Jarrod Bowen", "Bukayo Saka", "Declan Rice", "Martin Odegaard"]


def _box(*names):
    half = len(names) // 2 or 1
    side = lambda ns: {"players": [{"player_name": n, "appeared": True} for n in ns]}  # noqa: E731
    return {"players": {"home": side(names[:half]), "away": side(names[half:])}}


@pytest.fixture(autouse=True)
def _other_tiers_off(monkeypatch):
    monkeypatch.delenv(S.SURNAME_MATCH_ENV, raising=False)


# Pairs from the 12-02..12-08 replay that no earlier tier settles (feed spelling, ESPN spelling).
NEAR = [("emanuel emegha", "Emmanuel Emegha"), ("joseph willock", "Joe Willock"),
        ("carlos alcaraz", "Charly Alcaraz"), ("bilal el khannous", "Bilal El Khannouss"),
        ("pedro dias", "Pedro Díaz"), ("valentino livramento", "Tino Livramento"),
        ("maurits kjaegaard", "Maurits Kjærgaard"), ("johan vazquez", "Johan Vásquez")]


@pytest.mark.parametrize("value,on", [(None, False), ("", False), ("off", False), ("on", True), ("1", True),
                                      ("yes", True), ("strict", False)])
def test_switch(monkeypatch, value, on):
    if value is None:
        monkeypatch.delenv(S.FUZZY_NAME_ENV, raising=False)
    else:
        monkeypatch.setenv(S.FUZZY_NAME_ENV, value)
    assert S.fuzzy_name_on() is on


@pytest.mark.parametrize("feed,espn", NEAR)
def test_near_spelling_settles_only_when_on(monkeypatch, feed, espn):
    box = _box(espn, *SQUAD)
    monkeypatch.delenv(S.FUZZY_NAME_ENV, raising=False)
    off = S.find_player(box, feed)
    assert off == (None, S.REASON_PLAYER_NOT_IN_BOX)          # off: today's answer
    monkeypatch.setenv(S.FUZZY_NAME_ENV, "on")
    on = S.find_player(box, feed)
    assert on[0]["player_name"] == espn                        # off != on
    assert on != off


def test_a_player_outside_the_squad_still_voids(monkeypatch):
    # 84% of the replay's misses: the feed's player is in no roster of the match. No roster player is near enough.
    monkeypatch.setenv(S.FUZZY_NAME_ENV, "on")
    assert S.find_player(_box(*SQUAD), "james maddison") == (None, S.REASON_PLAYER_NOT_IN_BOX)
    assert S.find_player(_box(*SQUAD), "jack fletcher") == (None, S.REASON_PLAYER_NOT_IN_BOX)


def test_two_near_players_refuse_as_ambiguous(monkeypatch):
    monkeypatch.setenv(S.FUZZY_NAME_ENV, "on")
    box = _box("Pedro Díaz", "Pedro Dias", *SQUAD)
    # Exact tier settles "pedro dias"; a third spelling near both refuses.
    assert S.find_player(box, "pedro diaz")[0]["player_name"] == "Pedro Díaz"
    assert S.find_player(box, "pedro diass") == (None, S.REASON_PLAYER_AMBIGUOUS)


def test_earlier_tiers_still_win(monkeypatch):
    monkeypatch.setenv(S.FUZZY_NAME_ENV, "on")
    box = _box("Bukayo Saka", *SQUAD[:3])
    assert S.find_player(box, "bukayo saka")[0]["player_name"] == "Bukayo Saka"
