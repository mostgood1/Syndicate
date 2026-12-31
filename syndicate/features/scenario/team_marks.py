"""Team logo and short name for the slate and board rows, from the SAME source the rail's game chips use: `shared/team_logos.logo_url` (the committed ESPN branding
snapshots, read once per process, no network) and the abbreviation column of those same snapshots (the chip's own label). Unknown -> None, never a guess.
Web-safe: no file IO after the first call per sport."""
from __future__ import annotations

from functools import lru_cache

from syndicate.features.shared import team_logos as TL
from syndicate.features.shared.team_branding import read_team_branding_snapshot

SPORT_OF = {"ncaamb": "ncaab", "ncaaw": "wncaab", "nbalive": "nba", "nhllive": "nhl", "ncaaflive": "ncaaf", "nfllive": "nfl",
            "nba": "nba", "nhl": "nhl", "ncaaf": "ncaaf", "nfl": "nfl", "soccer": "soccer"}


@lru_cache(maxsize=16)
def _abbr_index(sport: str) -> dict[str, str]:
    out: dict[str, str] = {}
    try:
        for path in TL._branding_files(sport):
            for row in read_team_branding_snapshot(path):
                abbr = str(getattr(row, "abbreviation", "") or "").strip()
                if not abbr:
                    continue
                for key in (row.display_name, row.location, row.abbreviation):
                    k = TL._norm(key)
                    if k:
                        out.setdefault(k, abbr)
    except Exception:  # noqa: BLE001 -- a label must never break a row
        return {}
    return out


def short_name(sport: str, name) -> str | None:
    idx = _abbr_index(sport)
    return idx.get(TL._norm(name)) if idx else None


def stamp(row: dict, league: str) -> dict:
    """Add away_logo / home_logo / away_short / home_short to a slate or board row in place (additive keys; None when unknown)."""
    sport = SPORT_OF.get(league)
    for side in ("away", "home"):
        name = row.get(side)
        try:
            row[f"{side}_logo"] = TL.logo_url(sport, name) if sport else None
            row[f"{side}_short"] = short_name(sport, name) if sport else None
        except Exception:  # noqa: BLE001
            row[f"{side}_logo"] = row[f"{side}_short"] = None
    return row
