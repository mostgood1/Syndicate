"""One key for a player, a team, a sport (the "one brain" audit, step 3; pure, display and matching only, no bet reads it yet).

WHY (audit `onebrain/02_identity_and_people.md`, 2026-12-31): ~45 player-name normalizers give 7+ different outputs for one name (accent kept, folded or EATEN:
`nba/cards.py:1406` turns "Luka Doncic" with the accent into `LUKA DON I`), ~97 team-name normalizers, and sport aliases (cfb, cbb, wcbb, ncaaw) spread over three
modules. This module is the one place a NEW caller asks. Old callers move over one page at a time; `tests/test_identity.py` has a ratchet so no new `_norm*name`
function appears.

BUILDS ON, DOES NOT REPLACE:
  * team MATCHING: `team_aliases.canonical_team` (the existing map) -> `team_key`.
  * team DISPLAY label: `syndicate.features.scenario.team_marks` (PR 618: college = ESPN's abbreviation, pro = the league's own code) -> `team_label`,
    imported lazily so this module works before that PR lands; until then `team_label` returns None and the caller keeps what it had.
No third team map is made here.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

_SUFFIX = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})
_QUOTES = dict.fromkeys(map(ord, "\u2019\u2018\u02bc`\u00b4"), "'")

SPORT_ALIASES = {
    "cfb": "ncaaf", "college_football": "ncaaf", "ncaa_football": "ncaaf",
    "cbb": "ncaab", "college_basketball": "ncaab", "mens_college_basketball": "ncaab", "ncaam": "ncaab",
    "wcbb": "wncaab", "ncaaw": "wncaab", "womens_college_basketball": "wncaab",
    "football": "nfl", "basketball": "nba", "hockey": "nhl", "baseball": "mlb", "football_soccer": "soccer",
}
SPORTS = ("mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "soccer")


def sport_slug(value: Any) -> str | None:
    """One sport slug (`ncaab` men's, `wncaab` women's) from any alias, or None when it is not one of ours."""
    text = re.sub(r"[\s\-]+", "_", str(value or "").strip().lower())
    text = SPORT_ALIASES.get(text, text)
    return text if text in SPORTS else None


def _fold(value: Any) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").translate(_QUOTES))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def player_key(name: Any) -> str:
    """Lower case, accents FOLDED (never eaten), apostrophes/periods/hyphens removed, Jr/Sr/II-V dropped, one space. "Luka Doncic" -> "luka doncic"."""
    text = _fold(name).lower()
    if "," in text:                                   # "Last, First"
        last, _, first = text.partition(",")
        text = f"{first.strip()} {last.strip()}"
    text = re.sub(r"[.'\-]", "", text)
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    words = [w for w in text.split() if w not in _SUFFIX]
    return " ".join(words)


def player_initial_key(name: Any) -> str:
    """First initial + the rest: "Brad Marchand" and "B. Marchand" both give "b marchand". Only safe INSIDE one team's roster."""
    words = player_key(name).split()
    if len(words) < 2:
        return " ".join(words)
    return f"{words[0][0]} {' '.join(words[1:])}"


def same_player(a: Any, b: Any, *, same_team: bool = False) -> bool:
    """Full keys equal, or (only when the caller says both are on the same team) first initial + surname equal."""
    ka, kb = player_key(a), player_key(b)
    if ka and ka == kb:
        return True
    return bool(same_team and ka and kb and player_initial_key(a) == player_initial_key(b))


def team_key(sport: Any, value: Any) -> str | None:
    """The canonical team for matching (`team_aliases.canonical_team`), or None. Accepts a code, a nickname or a full name."""
    slug = sport_slug(sport) or str(sport or "").strip().lower()
    from syndicate.features.shared.team_aliases import canonical_team

    try:
        return canonical_team(slug, value)
    except Exception:                                  # an alias-map import failure must read as "unknown", never raise into a page
        return None


def team_label(sport: Any, value: Any) -> str | None:
    """The short label users see (PR 618's `team_marks`), or None until that module exists or when it has no answer."""
    try:
        from syndicate.features.scenario import team_marks
    except Exception:
        return None
    for fn in ("team_label", "label", "abbr_display", "mark"):
        func = getattr(team_marks, fn, None)
        if callable(func):
            try:
                return func(sport_slug(sport) or sport, value)
            except Exception:
                return None
    return None
