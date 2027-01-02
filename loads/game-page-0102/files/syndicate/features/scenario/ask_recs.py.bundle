"""Every ticket Ask SHOWS is written down once, so we can grade the recommendations (not only the bets a person says they placed).

Lane `scenario-engine`, 2026-12-28 (Amyn: "so we can grade recos"). RECORD ONLY, its own file, nothing reads it to place, size or hold a bet. It never touches
`prediction_ledger.json` or `ask_ledger.json`: <data root>/ask_recs/recs_<UTC day>.jsonl, one line per DISTINCT ticket per game (the chat state carries `recs_logged`).

Each line: when, the game (teams, event id, game date), the ticket signature, our joint chance, how many legs rest on the book's own number, and per leg: who/stat/side/line,
OUR number, the BOOK's number, the price and book and how old the price was, the reason shown, how strong the test is, and `origin`: `recommended` (Ask opened or suggested it)
or `typed` (the person typed it). A person's own legs are theirs, never counted as recommendations.

Off unless the bet-saving switch is on (`ask_bets.enabled`), the same one-line switch as placed bets. Never raises.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

KEEP = 20


def _nk(s: Any) -> str:
    return re.sub(r"[^a-z]", "", str(s or "").lower())


def ticket_sig(game: dict, legs: list[dict]) -> str:
    keys = sorted(f"{_nk(l.get('player') or l.get('team'))}|{l.get('stat')}|{l.get('side')}|{l.get('line')}" for l in legs)
    return hashlib.sha1((_nk(game.get("home")) + "@" + _nk(game.get("away")) + "|" + "|".join(keys)).encode()).hexdigest()[:16]


def rec_row(state: dict, blocks: list[dict], p_joint: float | None, book_n: int, now: datetime | None = None, extra: dict | None = None) -> dict | None:
    """The record for the ticket the answer shows, or None when no ticket card is in it."""
    items = next((b.get("items") for b in blocks if b.get("type") == "legs"), None)
    game = state.get("game") or {}
    legs = state.get("legs") or []
    if not items or not legs or not game:
        return None
    by_id = {str(i.get("id")): i for i in items}
    at = (now or datetime.now(timezone.utc))
    out_legs = []
    for l in legs:
        it = by_id.get(str(l.get("id")))
        if it is None:
            return None                                   # the card and the state disagree: write nothing rather than guess
        out_legs.append({"label": it.get("text"), "kind": l.get("kind"), "player": l.get("player"), "team": l.get("team"), "stat": l.get("stat"), "side": l.get("side"), "line": l.get("line"),
                         "p_ours": it.get("p_ours"), "p_book": it.get("p_market"), "p_main": it.get("p_main"), "main": it.get("main"), "price": it.get("price"), "book": it.get("book"), "price_age_min": it.get("pulled_min"),
                         "reason": it.get("lead"), "strength": it.get("strength"),
                         "origin": "typed" if l.get("source") == "named" else "recommended"})
    origins = {x["origin"] for x in out_legs}
    return {"v": 1, "kind": "ask_rec", "at": at.isoformat(timespec="seconds"), "game_date": at.astimezone().strftime("%Y-%m-%d"), "sport": "nfl",
            "event_id": game.get("event_id"), "home": game.get("home"), "away": game.get("away"), "sig": ticket_sig(game, legs), "p_joint": p_joint, "book_n": book_n, **{k: v for k, v in (extra or {}).items() if k in ("p_joint_ours", "p_joint_book", "main")},
            "ticket_origin": "typed" if origins == {"typed"} else "recommended" if origins == {"recommended"} else "mixed", "legs": out_legs}


def record(root: Any, state: dict, blocks: list[dict], p_joint: float | None, book_n: int, now: datetime | None = None, extra: dict | None = None) -> None:
    """Append the record once per distinct ticket (marks `state['recs_logged']`). Off unless the switch is on. Never raises."""
    try:
        from syndicate.features.shared import ask_bets as AB
        if not AB.enabled(root):
            return
        row = rec_row(state, blocks, p_joint, book_n, now, extra)
        if row is None:
            return
        seen = list(state.get("recs_logged") or [])
        if row["sig"] in seen:
            return
        d = Path(root) / "ask_recs"
        d.mkdir(parents=True, exist_ok=True)
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        with open(d / f"recs_{day}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, default=str, separators=(",", ":")) + "\n")
        state["recs_logged"] = (seen + [row["sig"]])[-KEEP:]
    except Exception as exc:  # noqa: BLE001 -- the record must never break an answer
        print(f"ASK_REC_LOG_FAILED {type(exc).__name__}: {exc}", flush=True)


def load(root: Any) -> list[dict]:
    rows: list[dict] = []
    for f in sorted((Path(root) / "ask_recs").glob("recs_*.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("kind") == "ask_rec":
                rows.append(r)
    return rows


def grade(root: Any, games: dict) -> dict[str, Any]:
    """Per leg and per ticket results against the final box scores, kept apart by origin, with our number, the book's number and what happened.
    A ticket shown many times is counted once (the first time it was shown). Pure over `games` (`ask_leg_grade.final_games`)."""
    from syndicate.features.scenario import ask_leg_grade as G

    first: dict[str, dict] = {}
    for r in load(root):
        first.setdefault(r["sig"] + "|" + str(r.get("event_id")), r)
    tickets = []
    for r in first.values():
        res = []
        for l in r["legs"]:
            leg = {**l, "event_id": r.get("event_id"), "home": r.get("home"), "away": r.get("away")}
            res.append({**l, "result": G.resolve_leg(leg, games)})
        done = [x["result"] for x in res]
        if any(x == "lost" for x in done):
            tr = "lost"
        elif all(x in ("won", "push") for x in done):
            tr = "won" if any(x == "won" for x in done) else "push"
        else:
            tr = "open"
        tickets.append({"sig": r["sig"], "at": r["at"], "game": f"{r.get('away')} @ {r.get('home')}", "origin": r["ticket_origin"], "p_joint": r.get("p_joint"), "book_n": r.get("book_n"),
                        "result": tr, "legs": res})
    def table(origin: str) -> dict[str, Any]:
        legs = [x for t in tickets for x in t["legs"] if x["origin"] == origin and x["result"] in ("won", "lost")]
        def brier(key: str):
            v = [(float(x[key]) - (1.0 if x["result"] == "won" else 0.0)) ** 2 for x in legs if x.get(key) is not None]
            return round(sum(v) / len(v), 4) if v else None
        return {"legs_decided": len(legs), "legs_won": sum(1 for x in legs if x["result"] == "won"), "brier_ours": brier("p_ours"), "brier_book": brier("p_book"),
                "avg_ours": round(sum(x["p_ours"] for x in legs if x.get("p_ours") is not None) / max(1, sum(1 for x in legs if x.get("p_ours") is not None)), 3) if legs else None,
                "avg_book": round(sum(x["p_book"] for x in legs if x.get("p_book") is not None) / max(1, sum(1 for x in legs if x.get("p_book") is not None)), 3) if legs else None}
    return {"tickets": tickets, "recommended": table("recommended"), "typed": table("typed"),
            "ticket_results": {k: sum(1 for t in tickets if t["result"] == k) for k in ("won", "lost", "push", "open")}}
