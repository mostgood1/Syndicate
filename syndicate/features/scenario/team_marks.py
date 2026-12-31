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


_NFL_LEAGUE_CODE = {"WSH": "WAS"}


def league_code(sport: str, abbr: str | None) -> str | None:
    """The label rule for the whole app: ESPN's abbreviation for college teams (FLA, MISS, MIZ), the league's OWN code for pro teams (SAS, NYK, NOP, TBL, not SA, NY, NO, TB), which is what
    the NBA and NHL cards show. NBA goes through the NBA cards' own tri-code map, NHL through the alias map's ESPN supplement."""
    if not abbr:
        return None
    a = str(abbr).strip().upper()
    if sport == "nba":
        try:
            from syndicate.features.nba.cards import _canonical_nba_tri
            return _canonical_nba_tri(a)
        except Exception:  # noqa: BLE001
            return {"SA": "SAS", "NY": "NYK", "NO": "NOP", "GS": "GSW", "PHO": "PHX", "WSH": "WAS", "UTAH": "UTA"}.get(a, a)
    if sport == "nhl":
        try:
            from syndicate.features.shared.team_aliases import _NHL_ESPN_ABBR_SUPPLEMENT as sup
        except Exception:  # noqa: BLE001
            sup = {"la": "LAK", "nj": "NJD", "sj": "SJS", "tb": "TBL"}
        return sup.get(a.lower(), a)
    if sport == "nfl":
        return _NFL_LEAGUE_CODE.get(a, a)
    return a


def short_name(sport: str, name) -> str | None:
    idx = _abbr_index(sport)
    return league_code(sport, idx.get(TL._norm(name))) if idx else None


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
