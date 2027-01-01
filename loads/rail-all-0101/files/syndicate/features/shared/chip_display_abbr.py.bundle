"""Display label for a game chip's team, taken from ESPN's own abbreviation (the committed branding snapshots).

WHY: `chip[side].abbr` is built per sport by the worker, and for college football it is made up from the team name (Florida -> FLO,
Ole Miss -> OM, UCLA -> UCL) while ESPN's play text says FLA, MISS, UCLA. `abbr` is also a MATCHING KEY (live-score join, Ask page),
so it must not change. This adds a SEPARATE `abbr_display` at serve time, web-side, no worker restart, one lookup per name from the
cached snapshot (no file IO after the first call per sport). Unknown team -> no key (the page then falls back to `abbr`), never a guess.
Display only: nothing that picks, prices, stakes or grades reads this."""
from __future__ import annotations

from functools import lru_cache
from typing import Any

from syndicate.features.shared import team_logos as TL
from syndicate.features.shared.team_branding import read_team_branding_snapshot


@lru_cache(maxsize=16)
def _index(sport: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        rows = [row for path in TL._branding_files(sport) for row in read_team_branding_snapshot(path)]
        # Full names first, then locations, then the abbreviation itself, so a short code never shadows another school's name.
        for field in ("display_name", "location", "abbreviation"):
            for row in rows:
                abbr = str(getattr(row, "abbreviation", "") or "").strip()
                k = TL._norm(getattr(row, field, ""))
                if abbr and k:
                    out.setdefault(k, abbr)
    except Exception:  # noqa: BLE001 -- a label must never break the served chips
        return {}
    return out


# Only the sports whose chip label is MADE UP from the team name (initials / first letters). The pro sports' chips already carry the
# league's own code (NBA SAS, NHL TBL), which differs from ESPN's short form (SA, TB): those are left alone, and soccer is per league.
COLLEGE_SPORTS = ("ncaaf", "ncaab", "wncaab")


def display_abbr(sport: Any, name: Any) -> str | None:
    sport = str(sport or "").strip().lower()
    if sport not in COLLEGE_SPORTS:
        return None
    key = TL._norm(name)
    hit = _index(sport).get(key)
    if hit is None and sport == "wncaab":  # ESPN files a school's men's and women's teams together; the men's snapshot holds the school
        hit = _index("ncaab").get(key)
    return hit


def attach_display_abbr(chips: list) -> int:
    """Add `abbr_display` to each side of each chip in place where ESPN's label is known; returns how many sides were set."""
    n = 0
    for chip in chips or []:
        if not isinstance(chip, dict):
            continue
        for side in ("away", "home"):
            team = chip.get(side)
            if not isinstance(team, dict):
                continue
            try:
                label = display_abbr(chip.get("sport"), team.get("name"))
            except Exception:  # noqa: BLE001
                label = None
            if label:
                team["abbr_display"] = label
                n += 1
    return n
