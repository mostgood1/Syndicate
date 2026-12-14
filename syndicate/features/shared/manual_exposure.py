"""Manual sportsbook bets as held exposure (lane portfolio-monitor, 2026-12-08). ABSENT = OFF.

WHY. Amyn places some bets by hand at DraftKings and Fanatics and records them with the decision engine's "I placed
this" log. Automation could not see them, so it could add a Kalshi or Polymarket leg on the same game and outcome.

HOW. Each OPEN manual bet becomes one more held leg in `event_concentration`'s held book (pooled by board `event_id`),
so the live rules already in force apply unchanged:
  R1 one leg per game axis -- a manual bet on the margin/total/team total/player stat of a game blocks an automated
     leg on that axis (`axis_held_live`, same tiny-leg line);
  R2 per-game dollars -- the manual stake counts toward `SYNDICATE_LIVE_EVENT_MAX_DOLLARS`, so automation adds at
     most the room left (`event_exposure_cap` / trim).
Nothing is placed, cancelled or resized at a sportsbook; this only reads. It acts only where event concentration is
itself on (LIVE money, `SYNDICATE_LIVE_EVENT_CONCENTRATION`).

SWITCH `SYNDICATE_EVENT_CONCENTRATION_MANUAL_EXPOSURE`: off (absent) | shadow (log what the manual legs would change, change
nothing) | on. Any other value is off and says so.

SOURCE. The decision engine owns the log. This module reads it through ONE function,
`syndicate.features.shared.decision_manual_bets.open_manual_bets()`, which returns the open manual bets as mappings
(contract in `.syndicate/findings_2026-12-08_manual_bet_exposure.md`). Until that module exists the reader returns
nothing and says so once.
"""
from __future__ import annotations

import os
from typing import Any, Iterable, Mapping

MODE_ENV = "SYNDICATE_EVENT_CONCENTRATION_MANUAL_EXPOSURE"
_MODES = ("off", "shadow", "on")
SOURCE_MODULE = "syndicate.features.shared.decision_manual_bets"
SOURCE_FUNCTION = "open_manual_bets"
MANUAL_VENUE_PREFIX = "manual_"
_OPEN = {"", "open", "placed", "pending", "live"}
_WARNED: set[str] = set()


def mode() -> str:
    raw = str(os.environ.get(MODE_ENV) or "").strip().lower()
    return raw if raw in _MODES else "off"


def mode_invalid() -> str | None:
    raw = str(os.environ.get(MODE_ENV) or "").strip().lower()
    return raw if raw and raw not in _MODES else None


def _warn_once(key: str, text: str) -> None:
    if key not in _WARNED:
        _WARNED.add(key)
        print(f"[manual_exposure] {text}", flush=True)


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def as_held_leg(bet: Mapping[str, Any]) -> dict[str, Any] | None:
    """One OPEN manual bet in the held-order shape `event_concentration.verdict_for` reads, or None.

    Refused (None) when it cannot be placed on a game axis: no board `event_id`, no market, no positive stake, or a
    status that is not open (settled, void, cashed out). A refusal is never a guess at the game.
    """
    if not isinstance(bet, Mapping):
        return None
    status = str(bet.get("status") or "").strip().lower()
    if status not in _OPEN:
        return None
    event_id = str(bet.get("event_id") or "").strip()
    market = str(bet.get("market") or "").strip().lower()
    stake = _num(bet.get("stake_dollars"))
    if not event_id or not market or stake is None or stake <= 0:
        return None
    book = str(bet.get("book") or "sportsbook").strip().lower()
    bet_id = str(bet.get("id") or "").strip() or f"{event_id}|{market}|{bet.get('side')}|{bet.get('line')}"
    return {
        "mode": "live", "venue": MANUAL_VENUE_PREFIX + book, "source": "manual", "event_id": event_id,
        "market": market, "segment": str(bet.get("segment") or "full").strip().lower(),
        "side": str(bet.get("side") or "").strip().lower(), "line": _num(bet.get("line")),
        "player_name": bet.get("player_name"), "requested_stake_dollars": round(stake, 2),
        "position_key": f"manual:{bet_id}", "american": bet.get("american_price"),
    }


def _source_bets() -> list[Mapping[str, Any]]:
    try:
        import importlib

        module = importlib.import_module(SOURCE_MODULE)
        fn = getattr(module, SOURCE_FUNCTION)
    except Exception as exc:  # noqa: BLE001
        _warn_once("source", f"MANUAL_EXPOSURE_NO_SOURCE {SOURCE_MODULE}.{SOURCE_FUNCTION} unavailable "
                             f"({type(exc).__name__}) -- no manual legs counted")
        return []
    try:
        return [b for b in (fn() or []) if isinstance(b, Mapping)]
    except Exception as exc:  # noqa: BLE001
        print(f"[manual_exposure] MANUAL_EXPOSURE_READ_FAILED {type(exc).__name__}: {exc} -- no manual legs counted",
              flush=True)
        return []


def manual_held_legs(event_id: str, bets: Iterable[Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Open manual bets on this board event as held legs. `bets` = the source rows (None reads the source)."""
    wanted = str(event_id or "").strip()
    if not wanted:
        return []
    rows = _source_bets() if bets is None else bets
    legs = [as_held_leg(b) for b in rows]
    return [leg for leg in legs if leg is not None and leg["event_id"] == wanted]
