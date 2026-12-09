"""Soccer settler: `SYNDICATE_SOCCER_SETTLER_SURNAME_MATCH=strict`, the tier-4 tighten (first names must agree)."""
from __future__ import annotations

import pytest

from syndicate.features.shared import population_outcomes_soccer as S


def _box(*names):
    half = len(names) // 2 or 1
    side = lambda ns: {"players": [{"player_name": n, "appeared": True} for n in ns]}  # noqa: E731
    return {"players": {"home": side(names[:half]), "away": side(names[half:])}}


@pytest.mark.parametrize("value,mode", [(None, "off"), ("", "off"), ("off", "off"), ("on", "on"), ("1", "on"),
                                        ("strict", "strict"), (" STRICT ", "strict"), ("strictly", "off")])
def test_mode(monkeypatch, value, mode):
    if value is None:
        monkeypatch.delenv(S.SURNAME_MATCH_ENV, raising=False)
    else:
        monkeypatch.setenv(S.SURNAME_MATCH_ENV, value)
    assert S.surname_match_mode() == mode
    assert S.surname_match_on() is (mode != "off")


# The replay's three wrong matches (11-13..12-08 sheets): the feed's player was not in the squad, a teammate was.
WRONG = [("BRAIAN OJEDA", "Martín Ojeda"), ("FELIPE DE ANDRADE VIEIRA", "Ronaldo Vieira"),
         ("CRISTIAN ROMERO", "Zaid Romero")]
# The right ones, including the variants that share no first letter (FIRST_NAME_ALIASES).
RIGHT = [("NIKO OREILLY", "Nico O'Reilly"), ("HEORHII TSITAISHVILI", "Giorgi Tsitaishvili"),
         ("ISMAELO GANIOU", "Pierre Ganiou"), ("KONSTANTINOS TSIMIKAS", "Kostas Tsimikas"),
         ("CARLOS ALCARAZ", "Charly Alcaraz"), ("KIKE GARCIA", "Enrique García"), ("BOTE BAKU", "Ridle Baku")]


@pytest.mark.parametrize("feed,espn", WRONG)
def test_wrong_player_settles_on_but_not_strict(monkeypatch, feed, espn):
    box = _box(espn, "Erling Haaland", "Pedro Porro", "Jarrod Bowen")
    monkeypatch.setenv(S.SURNAME_MATCH_ENV, "on")
    assert S.find_player(box, feed)[0]["player_name"] == espn                         # the 12-08 behaviour
    monkeypatch.setenv(S.SURNAME_MATCH_ENV, "strict")
    assert S.find_player(box, feed) == (None, S.REASON_PLAYER_NOT_IN_BOX)             # on != strict


@pytest.mark.parametrize("feed,espn", RIGHT)
def test_right_player_settles_on_and_strict(monkeypatch, feed, espn):
    box = _box(espn, "Erling Haaland", "Pedro Porro", "Jarrod Bowen")
    for value in ("on", "strict"):
        monkeypatch.setenv(S.SURNAME_MATCH_ENV, value)
        player, why = S.find_player(box, feed)
        assert why is None and player["player_name"] == espn, value


def test_strict_keeps_ambiguity_a_refusal(monkeypatch):
    monkeypatch.setenv(S.SURNAME_MATCH_ENV, "strict")
    box = _box("Nico O'Reilly", "Sean O'Reilly")
    assert S.find_player(box, "NIKO OREILLY") == (None, S.REASON_PLAYER_AMBIGUOUS)


def test_off_is_unchanged(monkeypatch):
    monkeypatch.delenv(S.SURNAME_MATCH_ENV, raising=False)
    box = _box("Martín Ojeda", "Erling Haaland")
    assert S.find_player(box, "BRAIAN OJEDA") == (None, S.REASON_PLAYER_NOT_IN_BOX)
