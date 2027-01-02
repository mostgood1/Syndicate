"""Front router for the Ask the Syndicate page: which engine answers a question. Pure code, no network, no model call.

Routes: "engine" (a game or prop question on a sport the scenario engine covers and a game that is on the board),
"parlay" (the question names a parlay/ticket), "ask" (everything else: today's Ask the Syndicate answers, unchanged).
Rule: when unsure, "ask". A question that carries a per-card context (selection/candidate id/event id) is always "ask":
those are about one pre-computed pick and keep today's path.
"""
from __future__ import annotations

import re
from typing import Callable, Iterable

from syndicate.features.scenario.parse import parse
from syndicate.features.scenario.teams import find_teams

ENGINE_SPORTS = ("nfl", "nba")
CONTEXT_KEYS = ("selection", "candidate_id", "event_id", "market_id", "pick_id", "row_id")

_PARLAY = re.compile(r"\b(parlays?|sgps?|same[- ]game|tickets?|\d+[- ]legs?|legs?|round robin|teaser)\b", re.I)
# board-wide asks and Ask's own other intents stay with Ask
_BOARD = re.compile(
    r"\b(best bets?|top edges?|summar\w+|across the board|what to watch|the board|slate|overview|rundown|compare|"
    r"which is better|side by side|what should i (?:bet|play|back)|any good|worth|biggest edges?|rank|performance|"
    r"accuracy|roi|clv|calibration|how (?:is|are) the model)\b", re.I)
_GAME_ASK = re.compile(
    r"\b(over|under|o/u|total|spread|cover|covers|moneyline|ml|line|first half|1st half|second half|halftime|"
    r"quarter|prop|props|passing|rushing|receiving|rebounds?|assists?|points|yards|touchdowns?|win|wins|"
    r"score|script|so far|live|right now)\b", re.I)
# only a LIVE-moment question is declared "no game" here; a pregame question about a team not found still goes to Ask
_LIVE_ASK = re.compile(r"\b(live|right now|so far|halftime|first half|1st half|second half|quarter|in[- ]game|in play)\b", re.I)
_SPORT_WORD = {"nfl": re.compile(r"\bnfl\b|\bfootball\b", re.I), "nba": re.compile(r"\bnba\b|\bbasketball\b", re.I)}


def _teams(question: str, names: Iterable[str], sport: str) -> list[str]:
    return [h[0] for h in find_teams(question, list(names), sport)]


def classify(question: str, context: dict | None = None,
             game_names: Callable[[str], list[str]] | None = None) -> dict:
    """-> {route, sport, teams, reason}. game_names(sport) returns the team names of games currently on the board."""
    q = " ".join(str(question or "").split())
    ctx = context or {}
    if any(ctx.get(k) not in (None, "", [], {}) for k in CONTEXT_KEYS):
        return {"route": "ask", "sport": None, "teams": [], "reason": "pick context"}
    if not q:
        return {"route": "ask", "sport": None, "teams": [], "reason": "empty"}
    parlay = bool(_PARLAY.search(q))
    found: dict[str, list[str]] = {}
    for sport in ENGINE_SPORTS:
        names = game_names(sport) if game_names else []
        t = _teams(q, names, sport) if names else []
        if t:
            found[sport] = t
    sport = next(iter(found), None)
    if sport is None:
        for s, pat in _SPORT_WORD.items():
            if pat.search(q):
                sport = s
                break
    if parlay:
        return {"route": "parlay", "sport": sport, "teams": found.get(sport or "", []), "reason": "names a parlay"}
    if _BOARD.search(q) and not found:
        return {"route": "ask", "sport": sport, "teams": [], "reason": "board-wide question"}
    if found and _GAME_ASK.search(q):
        return {"route": "engine", "sport": sport, "teams": found[sport], "reason": "game on the board + a game market"}
    if sport and not found and _GAME_ASK.search(q) and parse(q, [], find_teams, sport).market == "prop":
        return {"route": "engine", "sport": sport, "teams": [], "reason": "prop question"}
    if sport and not found and _LIVE_ASK.search(q) and not _BOARD.search(q):
        return {"route": "nomatch", "sport": sport, "teams": [], "reason": "names a sport and a game market but no game on the board"}
    return {"route": "ask", "sport": sport, "teams": found.get(sport or "", []), "reason": "not a game question we cover"}
