"""Amyn's manual DraftKings / Fanatics bets, as the portfolio's exposure reader wants them (lane `bet-slip`).

THE CONTRACT (`.syndicate/findings_2026-12-08_manual_bet_exposure.md`, lane portfolio-monitor): ONE function,
`open_manual_bets() -> list[dict]`, read by `manual_exposure.py` behind its own switch
(`SYNDICATE_EVENT_CONCENTRATION_MANUAL_EXPOSURE`, a betting change when on). Fields per bet: `id`, `book`, `event_id` (the
board's id), `sport`, `market`, `segment`, `side`, `line`, `player_name`, `stake_dollars`, `american_price`, `status`
(`open` | `settled`).

THE SOURCE is the Bet slip's "I placed this" (`bet_slip.record_placed`, behind `SYNDICATE_BET_SLIP_PLACED`): one record
per placed pick, `slip:<pick_id>`, in the manual-portfolio ledger (`prediction_ledger.json`, which the keyvalue state
store shares across web and the workers). With nothing placed this returns []. Never raises: a reader that cannot read
counts nothing and says why on its own line.

Status: `settled` once the pick has a result (the worker's grid final, the nightly box-score grader, or a result on
the ledger record), or once the game started more than 8 hours ago (a game that long ago is over even if no grader
reached it, and a stale "open" would block automation on nothing). Otherwise `open`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

STALE_AFTER_HOURS = 8.0


def _results_for(sport: str, day: str, cache: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    from syndicate.features.shared import bet_slip as bs

    key = (sport, day)
    if key not in cache:
        merged: dict[str, Any] = {}
        for path in (bs.track_path(sport, day), bs.slip_dir() / f"box_{sport}_{day}.json"):
            doc = bs._read_json(path)
            if isinstance(doc, dict):
                for pid, val in doc.items():
                    if isinstance(val, dict) and val.get("result") in ("won", "lost", "push"):
                        merged[pid] = val
        cache[key] = merged
    return cache[key]


def all_manual_bets(*, now: datetime | None = None, ledger_path: Any = None) -> list[dict[str, Any]]:
    """Every placed slip bet in the contract's shape, open and settled."""
    from syndicate.features.shared import bet_slip as bs

    now = now or datetime.now(timezone.utc)
    cache: dict[tuple[str, str], dict[str, Any]] = {}
    out: list[dict[str, Any]] = []
    for pick_id, rec in bs.placed_by_pick(ledger_path=ledger_path).items():
        snap = rec.get("features_snapshot") if isinstance(rec.get("features_snapshot"), dict) else {}
        sport = bs._norm(rec.get("sport"))
        day = str(snap.get("game_date") or pick_id.split("|")[0])
        settled = bool(rec.get("result")) or pick_id in _results_for(sport, day, cache)
        start = bs._parse_iso(snap.get("commence_time"))
        if start is not None and (now - start).total_seconds() > STALE_AFTER_HOURS * 3600:
            settled = True
        out.append({
            "id": str(rec.get("id") or bs.PLACED_ID_PREFIX + pick_id),
            "book": snap.get("book"),
            "event_id": snap.get("event_id") or None,
            "sport": sport,
            "market": rec.get("market"),
            "segment": snap.get("segment") or "full",
            "side": snap.get("pick"),
            "line": snap.get("line"),
            "player_name": snap.get("player_name"),
            "stake_dollars": rec.get("stake"),
            "american_price": rec.get("odds"),
            "status": "settled" if settled else "open",
            "placed_at": snap.get("placed_at"),
            "commence_time": snap.get("commence_time"),
            "pick_id": pick_id,
        })
    return out


def open_manual_bets() -> list[dict[str, Any]]:
    """THE CONTRACT FUNCTION: the open manual bets. Never raises."""
    try:
        return [b for b in all_manual_bets() if b["status"] == "open"]
    except Exception as exc:  # the reader counts nothing rather than fail an order path
        print(f"[decision_manual_bets] OPEN_MANUAL_BETS_READ_FAILED {type(exc).__name__}: {str(exc)[:200]}", flush=True)
        return []
