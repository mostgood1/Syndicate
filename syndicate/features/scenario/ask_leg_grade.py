"""Settle Ask's logged NFL bets from the FINAL box score, leg by leg. Record only; a script runs it, never a request.

Lane `scenario-engine`, 2026-12-27. Reads `<data root>/scenario/live_box_nfl.json` (ESPN's public final box scores, written by `scripts/write_live_box_nfl.py`),
finds each open `ask:` row's game, resolves each leg (player prop, game total, spread, moneyline) and, once the whole ticket is decided, writes the result to
the manual ledger exactly once (`record_result`). It never touches a row that already has a result (a cash-out writes its own), never guesses:

- a game that is not final -> the leg stays OPEN;
- a first-half total -> OPEN (the box file has no half score; it is listed as `needs_half_score`, not graded as a loss);
- a player who is not in the final box at all -> VOID (books void a player who did not play), repriced by `ask_parlay_grade`'s rule;
- an exact tie on the line -> push (void leg).
Tickets use `ask_parlay_grade.grade_parlay` (any lost leg loses; void legs drop out and the payout is repriced; boosts kept), singles use the row's own price.
Nothing here places, sizes, holds or exits a bet. betting change: no.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping


def _nk(s: Any) -> str:
    return re.sub(r"[^a-z ]", "", str(s or "").lower()).strip()


def final_games(root: Any) -> dict[str, dict]:
    """Final games from the live NFL box file, by event id. Empty when the file is absent or unreadable."""
    try:
        doc = json.loads((Path(root) / "scenario" / "live_box_nfl.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    return {str(eid): {**g, "event_id": str(eid)} for eid, g in (doc.get("games") or {}).items() if g.get("final")}


def _find_game(leg: Mapping[str, Any], games: Mapping[str, dict]) -> dict | None:
    g = games.get(str(leg.get("event_id") or ""))
    if g is not None:
        return g
    h, a = _nk(leg.get("home")), _nk(leg.get("away"))
    if not (h and a):
        return None
    return next((x for x in games.values() if _nk(x.get("home")) == h and _nk(x.get("away")) == a), None)


def _team_side(g: dict, team: Any) -> str | None:
    t = _nk(team)
    if not t:
        return None
    for side in ("home", "away"):
        name = _nk(g.get(side))
        if name and (t == name or t in name.split() or name.endswith(t)):
            return side
    return None


def _cmp(value: float, line: float, side: str) -> str:
    if value == line:
        return "push"
    over = value > line
    return "won" if over == (side == "over") else "lost"


def resolve_leg(leg: Mapping[str, Any], games: Mapping[str, dict]) -> str | None:
    """won | lost | push | None (open or not gradable). Pure; `games` = `final_games`."""
    g = _find_game(leg, games)
    if g is None:
        return None
    kind = leg.get("kind") or "player"
    try:
        line = float(leg.get("line")) if leg.get("line") is not None else None
    except (TypeError, ValueError):
        return None
    hp, ap = g.get("home_pts"), g.get("away_pts")
    if kind == "player":
        if line is None or not leg.get("stat") or leg.get("side") not in ("over", "under"):
            return None
        who = _nk(leg.get("player"))
        pl = next((p for p in g.get("players") or [] if _nk(p.get("name")) == who), None)
        if pl is None:
            return "push"                       # did not play: void
        return _cmp(float(pl.get(leg["stat"]) or 0.0), line, leg["side"])
    if hp is None or ap is None:
        return None
    if kind == "total":
        if leg.get("period") == "h1" or leg.get("kind_total") == "h1" or line is None or leg.get("side") not in ("over", "under"):
            return None
        return _cmp(float(hp) + float(ap), line, leg["side"])
    side = _team_side(g, leg.get("team"))
    if side is None:
        return None
    mine, theirs = (hp, ap) if side == "home" else (ap, hp)
    if kind == "side":
        return "push" if mine == theirs else ("won" if mine > theirs else "lost")
    if kind == "spread" and line is not None:
        m = float(mine) - float(theirs) + line
        return "push" if m == 0 else ("won" if m > 0 else "lost")
    return None


def _total_leg(snap: Mapping[str, Any]) -> dict[str, Any] | None:
    t = snap.get("total")
    if not isinstance(t, Mapping):
        return None
    return {"kind": "total", "side": t.get("side"), "line": t.get("line"), "event_id": snap.get("event_id"), "home": snap.get("home"), "away": snap.get("away"),
            "period": "h1" if t.get("kind") == "h1" else "game"}


def grade_row(rec: Mapping[str, Any], games: Mapping[str, dict]) -> dict[str, Any]:
    """One open Ask row -> {id, result: won|lost|push|open|ungradable, pnl, needs_half_score}."""
    from syndicate.features.shared import ask_parlay_grade as G

    snap = rec.get("features_snapshot") if isinstance(rec.get("features_snapshot"), Mapping) else {}
    rid = str(rec.get("id") or "")
    if rec.get("bet_type") == "parlay":
        row = G.grade_parlay(rec, lambda leg: resolve_leg(leg, games))
    else:
        leg = snap.get("leg") if isinstance(snap.get("leg"), Mapping) else _total_leg(snap)
        if leg is None:
            return {"id": rid, "result": "open", "pnl": None, "why": "not an NFL leg Ask can grade"}
        outcome = resolve_leg(leg, games)
        row = G.grade_single({**dict(rec), "result": outcome}, None)
        if leg.get("period") == "h1" and outcome is None:
            row["needs_half_score"] = True
    if row.get("result") == "open" and any((l.get("period") == "h1") for l in (snap.get("legs") or []) if isinstance(l, Mapping)):
        row["needs_half_score"] = True
    return {**row, "id": rid}


def settle(root: Any, *, ledger_path: Any = None, write: bool = False) -> list[dict[str, Any]]:
    """Grade every open NFL Ask row against the final games; with `write`, record each decided one once. Returns one report row per open NFL row."""
    from syndicate.features import prediction_ledger as pl
    from syndicate.features.shared import ask_parlay_grade as G

    from syndicate.features.shared.ask_bets import ask_ledger_path
    ledger_path = ask_ledger_path(ledger_path)
    games = final_games(root)
    out: list[dict[str, Any]] = []
    for rec in G.ask_records(ledger_path=ledger_path):
        if str(rec.get("sport") or "").lower() != "nfl" or rec.get("result"):
            continue
        row = grade_row(rec, games)
        row["written"] = False
        if write and row["result"] in ("won", "lost", "push") and row.get("pnl") is not None:
            pl.record_result(prediction_id=rec["id"], outcome={"won": "win", "lost": "loss", "push": "push"}[row["result"]], pnl=round(float(row["pnl"]), 2), ledger_path=ledger_path)
            row["written"] = True
        out.append(row)
    return out
