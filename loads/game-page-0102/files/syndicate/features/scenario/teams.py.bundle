"""Team aliases. NFL is static (abbreviations the live feeds use); other sports are learned from the
games on today's price board, so a new sport needs no table here."""
from __future__ import annotations

import re
from typing import Iterable

# abbr: (city, nickname, extra aliases)
NFL = {
    "ARI": ("Arizona", "Cardinals", ["cards"]), "ATL": ("Atlanta", "Falcons", []),
    "BAL": ("Baltimore", "Ravens", []), "BUF": ("Buffalo", "Bills", []),
    "CAR": ("Carolina", "Panthers", []), "CHI": ("Chicago", "Bears", []),
    "CIN": ("Cincinnati", "Bengals", []), "CLE": ("Cleveland", "Browns", []),
    "DAL": ("Dallas", "Cowboys", []), "DEN": ("Denver", "Broncos", []),
    "DET": ("Detroit", "Lions", []), "GB": ("Green Bay", "Packers", ["gb"]),
    "HOU": ("Houston", "Texans", []), "IND": ("Indianapolis", "Colts", []),
    "JAX": ("Jacksonville", "Jaguars", ["jags", "jac"]), "KC": ("Kansas City", "Chiefs", []),
    "LV": ("Las Vegas", "Raiders", ["oak"]), "LAC": ("Los Angeles", "Chargers", ["bolts"]),
    "LAR": ("Los Angeles", "Rams", ["la"]), "MIA": ("Miami", "Dolphins", ["fins"]),
    "MIN": ("Minnesota", "Vikings", []), "NE": ("New England", "Patriots", ["pats"]),
    "NO": ("New Orleans", "Saints", []), "NYG": ("New York", "Giants", []),
    "NYJ": ("New York", "Jets", []), "PHI": ("Philadelphia", "Eagles", ["philly"]),
    "PIT": ("Pittsburgh", "Steelers", []), "SF": ("San Francisco", "49ers", ["niners"]),
    "SEA": ("Seattle", "Seahawks", ["hawks"]), "TB": ("Tampa Bay", "Buccaneers", ["bucs", "tampa"]),
    "TEN": ("Tennessee", "Titans", []), "WSH": ("Washington", "Commanders", ["was", "wsh"]),
}
# Abbreviations that are also ordinary words are only read as teams when written in capitals.
_AMBIGUOUS_ABBR = {"NO", "GB", "LA", "SF", "KC", "NE", "TB", "LV"}


def nfl_abbr_for(full_name: str) -> str | None:
    name = (full_name or "").lower()
    for abbr, (city, nick, _x) in NFL.items():
        if nick.lower() in name and (city.lower() in name or abbr == "LAR" and "rams" in name):
            return abbr
    for abbr, (city, nick, _x) in NFL.items():
        if nick.lower() in name:
            return abbr
    return None


def aliases_for(full_name: str, sport: str) -> set[str]:
    """Lowercase aliases that mean this team in a question."""
    full = (full_name or "").strip().lower()
    out = {full}
    parts = full.split()
    if len(parts) >= 2:
        out.add(parts[-1])
        out.add(" ".join(parts[-2:]))
        out.add(" ".join(parts[:-1]))
    if sport == "nfl":
        abbr = nfl_abbr_for(full_name)
        if abbr:
            city, nick, extra = NFL[abbr]
            out.update({abbr.lower(), nick.lower(), city.lower(), *[e.lower() for e in extra]})
            if abbr == "LAR":
                out.discard("los angeles")
            if abbr == "LAC":
                out.discard("los angeles")
            if abbr in ("NYG", "NYJ"):
                out.discard("new york")
    return {a for a in out if a}


def find_teams(question: str, names: Iterable[str], sport: str) -> list[tuple[str, int]]:
    """(full_name, position) of every named team mentioned, in order of appearance."""
    q = " " + re.sub(r"[^\w\s@.'-]", " ", question) + " "
    ql = q.lower()
    hits: list[tuple[str, int]] = []
    for name in names:
        best = None
        for a in aliases_for(name, sport):
            # short abbreviations: need a word boundary and, if ambiguous, capitals in the original text
            m = re.search(r"(?<![\w])" + re.escape(a) + r"(?![\w])", ql)
            if not m:
                continue
            if len(a) <= 3 and a.upper() in _AMBIGUOUS_ABBR and not re.search(r"(?<![\w])" + a.upper() + r"(?![\w])", q):
                continue
            if a in ("la", "was", "no", "oak", "tampa") and not re.search(r"(?<![\w])" + a.upper() + r"(?![\w])", q) and a in ("la", "was", "no"):
                continue
            best = m.start() if best is None else min(best, m.start())
        if best is not None:
            hits.append((name, best))
    hits.sort(key=lambda x: x[1])
    return hits
