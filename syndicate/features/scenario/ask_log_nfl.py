"""Write what the person says they placed in the NFL Ask chats (live and pregame) to the ONE manual ledger, ids `ask:<ref>`.

Lane `scenario-engine`, 2026-12-27 (coordinator: "build the ticket logging for NFL live and pregame chat, since it's how Ask learns from Amyn's bets";
one bet log with the decision engine, graded after the final, default off, separate from anything that places or sizes bets).

RECORD ONLY. This module writes a row the person asked to keep (through `ask_bets`, whose reader audit says nothing places, sizes, holds or exits a bet off
an `ask:` row). It is off unless `scenario/ask_log_bets.json {"on": true}` (or SYNDICATE_ASK_LOG_BETS), the same switch as the NBA chat. It never raises.

What is written, once each (the chat state carries `logged_key`, so a repeated turn is not a second row):
- a live or pregame ticket: `st["placed"]` = {legs, price, stake, boosted, ref, joint} -> one straight row or one parlay row; every leg carries who / stat / side /
  line / game, which is what `ask_leg_grade` needs to settle it from the final box score;
- a live total: `st["tbet"]` = {kind h1|game, side, line, price, stake, ref} -> one straight row with `kind`, `side`, `line`, `event_id`.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

STAT_NAMES = {"rec": "receptions", "rec_yds": "receiving yards", "car": "carries", "rush_yds": "rushing yards", "att": "pass attempts",
              "pass_yds": "passing yards", "pass_td": "passing TDs", "comp": "completions", "ints": "interceptions", "rush_td": "rushing TDs", "rec_td": "receiving TDs"}


def logging_on() -> bool:
    """Whether bet logging is switched on right now (unreadable counts as off)."""
    try:
        from syndicate.features.shared import ask_bets as AB
        from syndicate.features.shared.refresh_state_store import data_root

        return bool(AB.enabled(data_root()))
    except Exception:  # noqa: BLE001 -- unreadable is off
        return False


def saved_line() -> str:
    """One plain sentence on whether a placed ticket is written down: true to the switch at the moment of the answer."""
    return "Saved: it will be graded leg by leg after the final." if logging_on() else "Not saved: bet logging is off, so nothing is written down and it will not be graded."


def graded_clause() -> str:
    """The sentence on a built (not yet placed) ticket: what happens to it, true to the switch."""
    return "A ticket you tell me you placed is saved and graded after the final." if logging_on() else "Bet logging is off, so nothing here is saved or graded."


def _today() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%Y-%m-%d")


def leg_label(l: dict) -> str:
    kind = l.get("kind") or "player"
    if kind == "total":
        return f"game total {l.get('side')} {float(l['line']):g}"
    if kind == "spread":
        return f"{l.get('team_name') or l.get('team')} {float(l['line']):+g}"
    if kind == "side":
        return f"{l.get('team_name') or l.get('team')} to win"
    return f"{l.get('player')} {l.get('side')} {float(l['line']):g} {STAT_NAMES.get(l.get('stat'), l.get('stat'))}"


def leg_record(l: dict, game: dict | None, date: str) -> dict[str, Any]:
    """One leg as the grader needs it. `game` is the chat's game ({event_id, home, away, ...})."""
    g = game or {}
    kind = l.get("kind") or "player"
    out: dict[str, Any] = {"label": leg_label(l), "sport": "nfl", "game_date": date, "kind": kind, "side": l.get("side"), "line": l.get("line"),
                           "event_id": str(g.get("event_id") or "") or None, "home": g.get("home"), "away": g.get("away")}
    if kind == "player":
        out.update(player=l.get("player"), stat=l.get("stat"), team=l.get("team"))
    elif kind in ("spread", "side"):
        out.update(team=l.get("team_name") or l.get("team"))
    if l.get("price") is not None:
        out["american_price"] = l["price"]
    return {k: v for k, v in out.items() if v is not None}


def sync(st: dict, root: Any, now: datetime | None = None) -> None:
    """Log the ticket and the total bet in `st`, once each. Mutates `st` (the `logged_key` markers). Never raises."""
    try:
        from syndicate.features.shared import ask_bets as AB
        if not AB.enabled(root):
            return
        game = st.get("game") or {}
        date = _today()
        pl = st.get("placed")
        if pl and pl.get("stake") and pl.get("dec") and pl.get("ref") and pl.get("legs"):
            key = [pl.get("price"), pl.get("stake"), bool(pl.get("boosted"))]
            if pl.get("logged_key") != key:
                legs = [leg_record(l, game, date) for l in pl["legs"]]
                sel = " + ".join(x["label"] for x in legs)
                multi = len(legs) > 1
                AB.record_placed_ask(sport="nfl", market="parlay" if multi else "straight", selection=sel, price=pl["price"], stake=pl["stake"], book="other", ref=pl["ref"],
                                     game_key=str(game.get("event_id") or "") or None, game_date=date, boosted=bool(pl.get("boosted")), joint_p=pl.get("joint"),
                                     p_use=pl.get("joint") if not multi else None, legs=legs if multi else None,
                                     extra=({"pre": pl["pre"]} if pl.get("pre") else None) if multi else {"leg": legs[0], "event_id": legs[0].get("event_id"), "home": game.get("home"), "away": game.get("away"), **({"pre": pl["pre"]} if pl.get("pre") else {})}, now=now)
                pl["logged_key"] = key
        bet = st.get("tbet")
        if bet and bet.get("price") is not None and bet.get("stake") and bet.get("ref") and bet.get("kind") and bet.get("line") is not None:
            key = [bet.get("price"), bet.get("stake")]
            if bet.get("logged_key") != key:
                side = bet.get("side") or "under"
                half = bet["kind"] == "h1"
                AB.record_placed_ask(sport="nfl", market="first_half_total" if half else "game_total",
                                     selection=f"{'first-half' if half else 'full-game'} total {side} {float(bet['line']):g}", price=bet["price"], stake=bet["stake"],
                                     book="other", ref=bet["ref"], game_key=str(game.get("event_id") or "") or None, game_date=date,
                                     extra={"total": {"kind": bet["kind"], "side": side, "line": float(bet["line"])}, "event_id": str(game.get("event_id") or "") or None,
                                            "home": game.get("home"), "away": game.get("away")}, now=now)
                bet["logged_key"] = key
    except Exception as exc:  # noqa: BLE001 -- the record must never break an answer
        print(f"ASK_NFL_TICKET_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)
