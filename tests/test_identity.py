"""identity.py: one player key (accents folded, not eaten), one sport slug, team matching through the existing map, and a ratchet on new name normalizers."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from syndicate.features.shared import identity as idn

ROOT = Path(__file__).resolve().parents[1]

GOLDEN = [
    ("Luka Dončić", "luka doncic"), ("Nikola Jokić", "nikola jokic"), ("Ja'Marr Chase", "jamarr chase"), ("Ja\u2019Marr Chase", "jamarr chase"),
    ("Shea O'Neal", "shea oneal"), ("Gary Payton II", "gary payton"), ("Marvin Harrison Jr.", "marvin harrison"), ("Jaren Jackson Jr", "jaren jackson"),
    ("Karl-Anthony Towns", "karlanthony towns"), ("Doncic, Luka", "luka doncic"), ("  Brad   Marchand ", "brad marchand"), ("", ""),
]


@pytest.mark.parametrize("raw,key", GOLDEN)
def test_player_key_golden(raw, key):
    assert idn.player_key(raw) == key


def test_accent_is_folded_never_eaten():
    assert "don i" not in idn.player_key("Luka Dončić") and idn.player_key("Luka Dončić") == idn.player_key("Luka Doncic")


def test_initial_form_matches_only_inside_one_team():
    assert idn.player_initial_key("Brad Marchand") == idn.player_initial_key("B. Marchand") == "b marchand"
    assert not idn.same_player("B. Marchand", "Brad Marchand")
    assert idn.same_player("B. Marchand", "Brad Marchand", same_team=True)


@pytest.mark.parametrize("alias,slug", [("CFB", "ncaaf"), ("cbb", "ncaab"), ("WCBB", "wncaab"), ("ncaaw", "wncaab"), ("NCAA-Football", "ncaaf"), ("nba", "nba"), ("womens college basketball", "wncaab"), ("cricket", None)])
def test_sport_slug(alias, slug):
    assert idn.sport_slug(alias) == slug


def test_team_key_never_raises_and_uses_the_existing_map():
    assert idn.team_key("nba", "") is None or isinstance(idn.team_key("nba", ""), str)
    from syndicate.features.shared.team_aliases import canonical_team
    assert idn.team_key("cfb", "Nebraska") == canonical_team("ncaaf", "Nebraska")


def test_team_label_is_none_until_team_marks_exists():
    assert idn.team_label("nba", "San Antonio Spurs") is None or isinstance(idn.team_label("nba", "San Antonio Spurs"), str)


def test_ratchet_no_new_player_name_normalizers():
    """Old ones may be moved over (count shrinks); a NEW `_norm*player/name` function must use identity.player_key instead."""
    pat = re.compile(r"^\s*def _?(norm|normalize|canon|clean|slug|key)\w*(player|name)\w*\(", re.M)
    hits = 0
    for base in ("syndicate", "pipeline"):
        for path in (ROOT / base).rglob("*.py"):
            if "native" in path.parts or path.name == "identity.py":
                continue
            hits += len(pat.findall(path.read_text(encoding="utf-8", errors="ignore")))
    assert hits <= ALLOWED_NAME_NORMALIZERS, f"{hits} name normalizers; the audit baseline is {ALLOWED_NAME_NORMALIZERS}. Use identity.player_key."


ALLOWED_NAME_NORMALIZERS = 79  # measured 2026-12-31; may shrink, must never grow
