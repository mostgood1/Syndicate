"""Question -> structured scenario, by code. No model is called.

A scenario names (any subset of): teams, a market, a period, a side, a line, a price, and a stated game
state. Anything missing is returned in `missing` so the page can ask with tappable choices rather than
guess. Guesses that ARE made are listed in `assumed`, so the answer can say what it assumed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from typing import Any

PERIODS = [
    ("h1", r"1st half|first half|1h\b|h1\b|first-half|1st-half|half time total|halftime total"),
    ("h2", r"2nd half|second half|2h\b|h2\b|second-half|2nd-half"),
    ("q1", r"1st quarter|first quarter|q1\b|1q\b|1st qtr"),
    ("q2", r"2nd quarter|second quarter|q2\b|2q\b|2nd qtr"),
    ("q3", r"3rd quarter|third quarter|q3\b|3q\b|3rd qtr"),
    ("q4", r"4th quarter|fourth quarter|q4\b|4q\b|4th qtr"),
    ("full", r"full game|whole game|game total|entire game|for the game|full-game|regulation"),
]
PERIOD_LABEL = {"full": "full game", "h1": "1st half", "h2": "2nd half",
                "q1": "1st quarter", "q2": "2nd quarter", "q3": "3rd quarter", "q4": "4th quarter"}
PERIOD_WINDOW_NFL = {"full": (0, 3600), "h1": (0, 1800), "h2": (1800, 3600),
                     "q1": (0, 900), "q2": (900, 1800), "q3": (1800, 2700), "q4": (2700, 3600)}
PERIOD_WINDOW_NBA = {"full": (0, 2880), "h1": (0, 1440), "h2": (1440, 2880),
                     "q1": (0, 720), "q2": (720, 1440), "q3": (1440, 2160), "q4": (2160, 2880)}


def windows(length: int) -> dict:
    """Period windows in elapsed regulation seconds for a game of `length` seconds (3600 football, 2880 basketball)."""
    return PERIOD_WINDOW_NBA if int(length) == 2880 else PERIOD_WINDOW_NFL


@dataclass
class Parsed:
    question: str
    teams: list[str] = field(default_factory=list)       # full names, in order mentioned
    market: str | None = None                            # total | team_total | spread | moneyline | prop
    period: str | None = None
    side: str | None = None                              # over | under | (team for spread/ML)
    side_team: str | None = None
    line: float | None = None
    price: int | None = None                             # American, typed by the user
    live: bool | None = None
    stated: dict[str, Any] = field(default_factory=dict)  # scores / quarter / clock the user typed
    missing: list[str] = field(default_factory=list)
    assumed: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


_NUM = r"(\d{1,3}(?:\.\d)?)"


def _find_price(q: str) -> int | None:
    # "at -115", "@ +120", "(-110)", or any signed 3-digit number that is not a line
    m = re.search(r"(?:at|@|price|odds|for)\s*\(?\s*([+-]\s?\d{3,4})\b", q)
    if not m:
        m = re.search(r"(?<![\d.])([+-]\d{3,4})(?![\d.])", q)
    if not m:
        return None
    v = int(m.group(1).replace(" ", ""))
    return v if abs(v) >= 100 else None


def _find_line_and_side(q: str) -> tuple[float | None, str | None, str | None]:
    """-> (line, side, hint) where hint 'signed' means the number carried a +/- (spread-like)."""
    m = re.search(r"\bo\s*/\s*u\s*" + _NUM, q) or re.search(r"\bover\s*/\s*under\s*" + _NUM, q)
    if m:
        return float(m.group(1)), None, None
    m = re.search(r"\b(o|over|u|under)\s*/?\s*" + _NUM + r"(?![\d])", q)
    if m:
        return float(m.group(2)), ("over" if m.group(1).startswith("o") else "under"), None
    m = re.search(r"(?<![\w.])([+-])\s?(\d{1,2}(?:\.5|\.0)?)(?![\d])(?!\s?\d)", q)
    if m and float(m.group(2)) < 60:
        v = float(m.group(2)) * (-1 if m.group(1) == "-" else 1)
        return v, None, "signed"
    m = re.search(r"(?<![\w.:])(\d{1,3}\.5)(?![\d:])", q)
    if m:
        return float(m.group(1)), None, None
    return None, None, None


def _find_state(question: str, q: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    m = re.search(r"\b(?:q|quarter\s*)([1-4])\b[^0-9]{0,6}(\d{1,2}):(\d{2})", q) or \
        re.search(r"\b(\d{1,2}):(\d{2})\s*(?:left\s*)?(?:in|of)\s*(?:the\s*)?(?:q|quarter\s*)?([1-4])", q)
    if m:
        if m.re.pattern.startswith(r"\b(?:q"):
            out.update(period=int(m.group(1)), clock=int(m.group(2)) * 60 + int(m.group(3)))
        else:
            out.update(period=int(m.group(3)), clock=int(m.group(1)) * 60 + int(m.group(2)))
    else:
        m = re.search(r"\b(?:end of|halftime|half time)\b", q)
        if m and "half" in m.group(0):
            out.update(period=2, clock=0)
    return out


def parse(question: str, team_names: list[str], find_teams, sport: str) -> Parsed:
    q = " ".join(str(question or "").split())
    ql = q.lower()
    p = Parsed(question=q)
    hits = find_teams(q, team_names, sport)
    p.teams = [h[0] for h in hits]

    for key, pat in PERIODS:
        if re.search(pat, ql):
            p.period = key
            break
    line, side, hint = _find_line_and_side(ql)
    p.line = line
    if side:
        p.side = side
    elif re.search(r"\bover\b|\boverr?s?\b", ql):
        p.side = "over"
    elif re.search(r"\bunder\b|\bunders\b", ql):
        p.side = "under"
    p.price = _find_price(ql)
    if p.price is not None and p.line is not None and abs(p.line) == abs(p.price):
        p.price = None

    if re.search(r"team total|\btt\b|(?:team|team's) points", ql) or re.search(r"\b\w+(?:'s)? (?:team )?total\b", ql) and len(p.teams) == 1 and "game total" not in ql:
        p.market = "team_total"
    elif re.search(r"\b(spread|cover|covers|ats|points? line|handicap)\b", ql) or hint == "signed":
        p.market = "spread"
    elif re.search(r"\b(moneyline|money line|ml|to win|win outright|straight up|will .* win)\b", ql):
        p.market = "moneyline"
    elif re.search(r"\b(passing|rushing|receiving|yards|touchdowns?|tds?|receptions|props?|interceptions?)\b", ql) and not re.search(r"\btotal\b", ql):
        p.market = "prop"
    elif p.side in ("over", "under") or re.search(r"\b(total|o/u|over/under|points)\b", ql):
        p.market = "total"
    elif p.line is not None:
        p.market = "total" if (p.line >= 3 and p.line == int(p.line) + 0.5 and hint != "signed") else None

    if re.search(r"\b(live|right now|in[- ]game|in play|so far|currently|rest of)\b", ql):
        p.live = True
    elif re.search(r"\b(pregame|pre-game|tonight|tomorrow|before kick)\b", ql):
        p.live = False
    p.stated = _find_state(q, ql)
    # "HOU 7 PHI 0" style scores
    sc = re.findall(r"([A-Za-z][A-Za-z .]{1,18}?)\s+(\d{1,2})\b(?!\s*[:.\d]|\s*(?:yards|yds|points?|pts))", q)
    if len(sc) >= 2 and p.live is not False:
        scores = []
        for name, val in sc[:2]:
            ts = find_teams(name, team_names, sport)
            if ts:
                scores.append((ts[0][0], int(val)))
        if len(scores) == 2 and scores[0][0] != scores[1][0]:
            p.stated["scores"] = {scores[0][0]: scores[0][1], scores[1][0]: scores[1][1]}
    return p
