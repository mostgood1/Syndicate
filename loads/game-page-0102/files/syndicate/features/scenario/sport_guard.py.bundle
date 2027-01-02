"""A question about one sport never gets another sport's ticket (2026-12-28: "build me a 3 leg parlay for Cavaliers at Celtics" was answered with the Lions-Giants NFL ticket,
because the NFL path opened the only NFL game whenever the text named no game). Pure code, no network.

`other_sport(text, extra_names)` -> the sport the text is about when it is not NFL, else None. `extra_names` maps a sport to team names for today's games (read by the caller from
small files). `generic_request(text)` is True when every word is an ordinary request word, so the NFL path may open the day's only NFL game for it."""
from __future__ import annotations

import re

SPORT_WORDS = {
    "nba": r"\bnba\b",
    "wnba": r"\bwnba\b",
    "college basketball": r"\b(ncaab|cbb|college basketball|march madness|hoops|men'?s college|college hoops)\b",
    "women's college basketball": r"\b(wncaab|wcbb|women'?s college|women'?s basketball|women'?s hoops)\b",
    "basketball": r"\bbasketball\b",
    "college football": r"\b(ncaaf|college football|cfp|bowl game)\b",
    "mlb": r"\b(mlb|baseball)\b",
    "nhl": r"\b(nhl|hockey)\b",
    "soccer": r"\b(soccer|mls|premier league|epl|la liga|champions league|bundesliga|serie a)\b",
}
NBA_NICKS = ("hawks", "celtics", "nets", "hornets", "bulls", "cavaliers", "cavs", "mavericks", "mavs", "nuggets", "pistons", "warriors", "dubs", "rockets", "pacers", "clippers", "lakers",
             "grizzlies", "heat", "bucks", "timberwolves", "wolves", "pelicans", "knicks", "thunder", "magic", "76ers", "sixers", "suns", "blazers", "kings", "spurs", "raptors", "jazz", "wizards")
NFL_WORDS = r"\b(nfl|football|nfc|afc|super bowl)\b"
GENERIC = set("""a an the me my us we i you it is are was be to for of on in at tonight today now this that one game games build make give show open create need want please
leg legs parlay parlays ticket tickets bet bets pick picks best good sgp same 2 3 4 5 six three four two five what whats how about with and or any some nfl football""".split())


def _clean(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9' ]", " ", str(text or "").lower()) + " "


def generic_request(text: str) -> bool:
    return all(w in GENERIC or w.isdigit() for w in _clean(text).split())


def other_sport(text: str, extra_names: dict[str, list[str]] | None = None, nfl_named: bool = False) -> str | None:
    """The non-NFL sport this text is about, or None. A text that names an NFL game/team/player (`nfl_named`) or says NFL/football is NFL, unless it also says another sport word."""
    t = _clean(text)
    for sport, rx in SPORT_WORDS.items():
        if re.search(rx, t):
            return sport
    if nfl_named or re.search(NFL_WORDS, t):
        return None
    for sport, names in (extra_names or {}).items():
        for n in names:
            toks = [w for w in re.findall(r"[a-z0-9']{4,}", str(n).lower()) if w not in {"state", "university", "college"}]
            if any(f" {w} " in t for w in toks):
                return sport
    if any(f" {n} " in t for n in NBA_NICKS):
        return "nba"
    return None


def names_nfl(text: str) -> bool:
    """The text names an NFL team by nickname or city + nickname."""
    from syndicate.features.scenario.teams import NFL
    t = _clean(text)
    return any(f" {nick.lower()} " in t for _c, nick, _alts in NFL.values()) or any(f" {a.lower()} " in t for _c, _n, alts in NFL.values() for a in alts if len(a) > 3)
