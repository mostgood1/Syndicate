"""Display-only label for NBA LIVE player-prop edges (area nba-props, 2026-12-23).

WHY. The live prop re-sim loses to the books' de-vigged price (`.syndicate/findings_2026-12-23_nba_live_props_window.md`,
`..._shrink.md`: 11-18..12-20, 214 games, 139,400 first-sighting rows; Brier(re-sim) - Brier(books) +0.036 to +0.049
[CI above 0] in every market group and quote-age cell). On held-out dates the best shrink toward the book is ~0 and a fitted
shrink is no better than the book, so the live model adds nothing to the price. Threes is the one market with a hint of
signal (k* ~0.15), so it reads "Not proven yet", not "Not a bet". A likely input bug (starter flags) is being fixed by the
NBA games owner; this label stays until a fixed sim passes its own held-out grade.

WHAT IT DOES. Words only, on every page row that carries a live NBA prop edge. No row, EV, stake, pick, rank or order
changes, and nothing here reads or writes the board. A book's price against the other books' price does not depend on
our model, so the Price and Book fields stay on the card.

Absent key = ON (a web reload carries code, not a new env key); `SYNDICATE_NBA_LIVE_PROP_LABEL=off` turns it off.
"""
from __future__ import annotations

import os
from typing import Any

LABEL_ENV = "SYNDICATE_NBA_LIVE_PROP_LABEL"
NOT_A_BET = "Not a bet"
NOT_PROVEN = "Not proven yet"
NOT_A_BET_NOTE = ("Not a bet. Our live numbers for this market have been worse than the books' price "
                  "(NBA live props, 11-18 to 12-20, 214 games). The book prices stay shown.")
NOT_PROVEN_NOTE = "Not proven yet. Don't bet this on our live number alone."

_CODES = {"pts": "points", "reb": "rebounds", "ast": "assists", "pr": "points rebounds", "pa": "points assists",
          "ra": "rebounds assists", "pra": "points rebounds assists", "stl": "steals", "blk": "blocks",
          "tov": "turnovers", "3pm": "threes", "fg3m": "threes"}
_PROP_WORDS = frozenset({"points", "rebounds", "assists", "threes", "steals", "blocks", "turnovers", "points rebounds",
                         "points assists", "rebounds assists", "points rebounds assists"})


def label_enabled() -> bool:
    return str(os.environ.get(LABEL_ENV) or "").strip().lower() not in {"0", "off", "false", "no"}


def _market_word(market: Any) -> str:
    text = str(market or "").strip().casefold().replace("player_", "").replace("_", " ").replace("+", " ")
    text = " ".join(text.split())
    return _CODES.get(text, text)


def live_prop_label(market: Any) -> tuple[str, str] | None:
    """(badge, note) for a live NBA prop in this market, or None (off, or not a lined player prop)."""
    if not label_enabled():
        return None
    word = _market_word(market)
    if word not in _PROP_WORDS:
        return None
    if word == "threes":
        return NOT_PROVEN, NOT_PROVEN_NOTE
    return NOT_A_BET, NOT_A_BET_NOTE
