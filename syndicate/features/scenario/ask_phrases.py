"""Phrase readers shared by the Ask conversation engines (pregame NFL, live NBA, live NFL). Text in, a small label out; no numbers and no state.

These come BEFORE the engines' own number-and-price readings, because a price or a name in the message must not decide what the message is
(the question bank measured "get me a +500 ticket" being read as a price already on the slip, and "they offered +300 to cash out" as a ticket price).
"""
from __future__ import annotations

import re

CASHOUT = re.compile(r"cash ?-?out|cashing out|\bhedg(?:e|ing)\b|lock (?:it |in |a )?(?:in|profit)|lock in|\bhold or\b.*\bcash|take (?:it|the offer)\b.*\boffer|\boffered\b.*\bcash")
WATCH = re.compile(r"\b(follow|keep track|track (?:this|my|it)|let me know|ping me|alert me|notify|watch (?:this|it|my)|update me|tell me when|keep an eye|monitor)\b")
NEEDS = re.compile(r"\b(what (?:does|do) (?:it|we|this|the ticket) need|what has to happen|what.?s left|what is left|how far (?:are|is)|one leg left|\d legs? left|legs? left|anything to do|what do (?:we|i) need|still need)\b|\bleg \d (?:lost|died|hit|missed)\b")
REPLACE = re.compile(r"\b(swap|replace|better (?:\w+ )?leg|(?:3rd|third) leg|find (?:me )?a better|instead|something (?:else|different)|different (?:leg|one)|another (?:leg|one)|worse leg|drop (?:the|a))\b")
BUILD_WORDS = re.compile(r"\b(need|needs|build|make|create|give|get|find|want|wanna|put together|show|set up|cook up|can you)\b")
BUILD_THINGS = re.compile(r"\b(parlays?|sgps?|same game parlays?|tickets?|legs?|slips?|bets?|something|anything|longshot|long shot)\b")
TARGET = re.compile(r"\b(pays? (?:around|about|at least)|get (?:this|it|me)(?: a)?|longshot|long shot|or better|around [+-]\d{3,4}|build a [+-]\d{3,4})\b")
LOOKING = re.compile(r"\bhow.?s (?:my|the|our|this) (?:ticket|parlay|sgp|slip)|\b(?:ticket|parlay|sgp) looking|\bhow (?:are|r) we\b|\bhow we looking")
RANK = re.compile(r"\b(best|strongest|safest|weakest|worst|riskiest)\b.*\bleg\b|\bwhich leg\b|\bleg\b.*\b(drop|cut|ditch|worry)\b|dragging it down|riskiest part|weakest part")
SCORE = re.compile(r"\bwhat.?s the score\b|\bscore now\b|\bis it (?:half ?time|over)\b|\bwhat quarter\b|\bhow much time\b|\bwhat.?s the clock\b|\bwho has the ball\b")
# Markets our odds feed does not collect (measured on odds_events and the NFL player-props file, Oct-Dec 2026; docs/ai_context/ask_question_bank.md): say so, never price them.
UNPRICED = [
    (r"\bcompletions?\b", "NFL completions"), (r"\blongest (?:reception|rush|completion|play|td|touchdown)\b", "longest-play props"),
    (r"\bfirst (?:td|touchdown)(?: scorer)?\b(?!.*soccer)", "first touchdown scorer"), (r"\b(?:2\+|two or more) (?:td|touchdowns)\b", "2+ touchdowns"),
    (r"\b(?:1st|first|2nd|second) (?:half|quarter) (?:receiving|rushing|passing|yards|receptions|catches|props?)\b", "half and quarter player props"),
    (r"\b(?:btts|both teams to score)\b", "both teams to score"), (r"\bcorners?\b", "corners"), (r"\bdouble chance\b", "double chance"), (r"\bcorrect score\b", "correct score"),
    (r"\b(?:first 5|f5|first five)\b", "first five innings"), (r"\b(?:nrfi|yrfi)\b", "no-run-first-inning"),
    (r"\b(?:first period|1st period|period total|first goal)\b", "NHL period and first-goal lines"),
    (r"\b(?:sgp|same game parlay) (?:price|odds|boost|promo)s?\b", "a book's same-game-parlay price"),
]


def unpriced(tl: str) -> str | None:
    for pat, label in UNPRICED:
        if re.search(pat, tl):
            return label
    return None


NO_PRICE_TEXT = ("We don't collect prices for {m}, so I can't say whether a price on it is good, and I won't make one up. "
                 "If you type the price you see I'll compare it with our chance where we have one; otherwise I can build the rest of the ticket from markets we do price.")


SEEN_WORDS = re.compile(r"\b(got|paid|shows?|showing|seeing|saw|stake|staked|placed|played|i bet|i took)\b")
WORD_N = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}


def wants_ticket(tl: str) -> bool:
    """A request to build ('build me a parlay', 'need a Bears Packers SGP', 'get me a +500 ticket', 'something that pays around +250'), not a report of a price."""
    if SEEN_WORDS.search(tl):
        return False
    return bool((BUILD_WORDS.search(tl) and BUILD_THINGS.search(tl)) or TARGET.search(tl) or re.search(r"^(?:a |an )?(?:parlay|sgp|same game parlay)\b", tl))


def asks_of(tl: str) -> dict:
    out: dict = {}
    m = re.search(r"\b(\d|one|two|three|four|five|six)\s*[- ]?\s*(?:legs?|picks)\b", tl)
    if m:
        out["n_legs"] = WORD_N.get(m.group(1)) or int(m.group(1))
    pm = re.search(r"(?<![\w.])\+\s?(\d{3,4})(?![\d.])", tl)
    if pm:
        out["target"] = int(pm.group(1))
    return out


def first(tl: str) -> str | None:
    """The most specific reading of a message among: cashout, watch, needs, replace, build. None when none fits."""
    if unpriced(tl):
        return "noprice"
    if CASHOUT.search(tl):
        return "cashout"
    if WATCH.search(tl):
        return "watch"
    if RANK.search(tl):
        return "rank"
    if NEEDS.search(tl) or LOOKING.search(tl) or SCORE.search(tl):
        return "needs"
    if REPLACE.search(tl) and not wants_ticket(tl):
        return "replace"
    if wants_ticket(tl):
        return "build"
    return None
