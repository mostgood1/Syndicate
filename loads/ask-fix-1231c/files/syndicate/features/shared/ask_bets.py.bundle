"""Ask's logged bets in the ONE manual ledger (`prediction_ledger`), ids `ask:<ref>`, `features_snapshot.source == "ask"`.

Lane `scenario-engine`, 2026-12-26 (decision settled with the question-engine and signal-scoring threads: one bet log, joined to a scored line on
`features_snapshot.line_key`; graded read-only by `ask_parlay_grade`). RECORD ONLY: it writes a row the person asked to keep and nothing reads it to place,
size, hold or exit a bet.

READER AUDIT (2026-12-26, every importer of the ledger; none acts on an `ask:` row):
- `portfolio_summary` (/portfolio totals): counts a row with a stake as a user bet, so a logged Ask bet appears in the portfolio's record, as a Bet slip bet does.
- `decision_manual_bets.open_manual_bets` reads ONLY `slip:` ids, so Ask bets do NOT count toward exposure, limits or the bankroll. Counting them is a betting
  change, left for its window.
- `prediction_reconciliation` / `ledger_bridge` / `backfill_portfolio_settlement`: settle open rows from results (straight bets by id then identity; parlays by
  legs). An `ask:` row that cannot be matched stays open for `ask_parlay_grade`.
- `performance_aggregator`, `intelligence*`, `portfolio_books`, `clv_*`, `order_clv`, `live_book_edge_readout`, `min_ev_tuner`: display, scoring or arithmetic on
  a price; none selects bets off the ledger.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

ASK_ID_PREFIX = "ask:"
BOOKS = frozenset({"draftkings", "fanatics", "fanduel", "betmgm", "other"})
ENV = "SYNDICATE_ASK_LOG_BETS"
# a leg carries what the grader needs to settle it from the final box score: who/what/which side/which line, and the game
LEG_KEYS = ("pick_id", "sport", "game_date", "american_price", "line_key", "label", "result",
            "kind", "player", "team", "stat", "side", "line", "home", "away", "event_id")


def enabled(root: Path | str | None = None) -> bool:
    if str(os.environ.get(ENV) or "").strip().lower() in {"1", "on", "true", "yes"}:
        return True
    if root is None:
        return False
    try:
        return bool(json.loads((Path(root) / "scenario" / "ask_log_bets.json").read_text(encoding="utf-8")).get("on"))
    except Exception:  # noqa: BLE001 -- absent or unreadable is off
        return False


def _num(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def ask_ledger_path(explicit: Any = None) -> Any:
    """Where Ask's rows live: its OWN file, `<data root>/ask_ledger.json`, never `prediction_ledger.json` (2026-12-28: that file is read by the portfolio totals, the performance
    aggregates and the settle jobs for the live-money bets; a separate file means no report or tuner of those bets can ever count an Ask row). An explicit path (tests) wins."""
    if explicit:
        return explicit
    from syndicate.features.shared.refresh_state_store import data_root
    return Path(data_root()) / "ask_ledger.json"


def ticket_ref(game: Any, legs: Any, price: Any) -> str:
    """One id for one ticket, whichever chat wrote it (pregame or live) and however many times it is typed: the two teams, the legs in any order and the price. The same ticket
    typed pregame and again after kickoff is ONE row (2026-12-28: two refs would have written two $100 rows)."""
    keys = sorted(f"{re.sub('[^a-z]', '', str(l.get('player') or l.get('team') or l.get('team_name') or '').lower())}|{l.get('stat')}|{l.get('side')}|{float(l['line']):g}"
                  if l.get("line") is not None else f"{l.get('player') or l.get('team')}|{l.get('stat')}|{l.get('side')}" for l in (legs or []))
    g = game if isinstance(game, Mapping) else {}
    gk = re.sub("[^a-z]", "", str(g.get("home") or "").lower()) + "@" + re.sub("[^a-z]", "", str(g.get("away") or "").lower())     # the two chats name a game by different ids; its two teams are the same in both
    return hashlib.sha1(("|".join(keys) + "@" + gk + "@" + str(price)).encode()).hexdigest()[:16]


def bet_ref(*parts: Any) -> str:
    """A stable reference so saving the same bet twice is one row."""
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def record_placed_ask(*, sport: str, market: str, selection: str, price: Any, stake: Any, book: Any = "other", ref: str | None = None,
                      line_key: str | None = None, game_key: str | None = None, game_date: str | None = None, stage: str | None = None, score: Any = None,
                      boosted: bool = False, p_use: Any = None, legs: list[Mapping[str, Any]] | None = None, joint_p: Any = None,
                      extra: Mapping[str, Any] | None = None, now: datetime | None = None, ledger_path: Any = None) -> dict[str, Any]:
    """Write one bet the person says they placed. Singles when `legs` is empty, a parlay ticket otherwise (each leg: pick_id, sport, game_date, american_price)."""
    from syndicate.features.shared.bet_slip import american_to_decimal   # the one converter Bet slip and the grader use

    dec = american_to_decimal(price)
    st = _num(stake)
    if dec is None or st is None or st <= 0 or st > 10000:
        raise ValueError("a price (American, |price| >= 100) and a stake between 0 and 10000 dollars are required")
    book = re.sub(r"[^a-z0-9]", "", str(book or "other").lower()) or "other"
    if book not in BOOKS:
        raise ValueError("book must be one of: " + ", ".join(sorted(BOOKS)))
    from syndicate.features import prediction_ledger as pl

    ledger_path = ask_ledger_path(ledger_path)
    pid = ASK_ID_PREFIX + (ref or str(uuid.uuid4()))
    pl.delete_prediction(pid, ledger_path=ledger_path)
    placed_at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    clean_legs = [{k: leg.get(k) for k in LEG_KEYS if leg.get(k) is not None} for leg in (legs or [])]
    snapshot = {"source": "ask", "line_key": line_key, "game_key": game_key, "game_date": game_date, "stage": stage, "score": score, "boosted": bool(boosted),
                "book": book, "placed_at": placed_at, "joint_p": joint_p, **({"legs": clean_legs} if clean_legs else {}),
                **{k: v for k, v in dict(extra or {}).items() if k not in ("source", "legs")}}
    p = _num(p_use) if not clean_legs else _num(joint_p)
    return pl.record_prediction(
        sport=sport, market=market, selection=selection, odds=int(float(price)), stake=round(st, 2), model_probability=p,
        implied_probability=round(1.0 / dec, 4), edge=round((p * dec - 1.0) * 100.0, 2) if p else None,
        bet_type="parlay" if clean_legs else "straight", legs=clean_legs or None, prediction_id=pid, features_snapshot=snapshot,
        timestamp=placed_at, ledger_path=ledger_path)


def _find(pid: str, ledger_path: Any = None) -> dict[str, Any] | None:
    from syndicate.features import prediction_ledger as pl

    ledger_path = ask_ledger_path(ledger_path)
    return next((r for r in pl.load_all_predictions(ledger_path=ledger_path) if r.get("id") == pid), None)


def record_cashout(*, ref: str, amount: Any, now: datetime | None = None, ledger_path: Any = None) -> dict[str, Any]:
    """The person cashed the logged bet out for `amount` dollars (stake included). Writes the true result: pnl = amount - stake, win if above 0, loss if below, push at 0.
    The row's snapshot keeps `exit` so the record says it was a cash-out, not a graded result."""
    from syndicate.features import prediction_ledger as pl

    ledger_path = ask_ledger_path(ledger_path)
    pid = ASK_ID_PREFIX + ref
    row = _find(pid, ledger_path)
    amt = _num(amount)
    if row is None:
        raise ValueError("I have no logged bet to cash out")
    if amt is None or amt < 0 or amt > 100000:
        raise ValueError("an amount between 0 and 100000 dollars is required")
    stake = float(row.get("stake") or 0)
    pnl = round(amt - stake, 2)
    snap = dict(row.get("features_snapshot") or {})
    at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    snap["exit"] = {"kind": "cashout", "amount": round(amt, 2), "at": at}
    pl.delete_prediction(pid, ledger_path=ledger_path)
    pl.record_prediction(sport=row.get("sport"), market=row.get("market"), selection=row.get("selection"), odds=row.get("odds"), stake=row.get("stake"),
                         model_probability=row.get("model_probability"), implied_probability=row.get("implied_probability"), edge=row.get("edge"),
                         bet_type=row.get("bet_type"), legs=row.get("legs"), prediction_id=pid, features_snapshot=snap, timestamp=row.get("timestamp"), ledger_path=ledger_path)
    return pl.record_result(prediction_id=pid, outcome="win" if pnl > 0 else "loss" if pnl < 0 else "push", pnl=pnl, ledger_path=ledger_path)


def record_hedge(*, ref: str, n: int, side: str, line: Any, player: str | None, stake: Any, price: Any, book: Any = "other", now: datetime | None = None,
                 ledger_path: Any = None) -> dict[str, Any]:
    """A hedge the person placed against the logged ticket: its own straight row `ask:<ref>:h<n>`, so it settles on its own and the two rows add up to the true result."""
    parent = _find(ASK_ID_PREFIX + ref, ledger_path)
    if parent is None:
        raise ValueError("I have no logged bet to hedge")
    ps = parent.get("features_snapshot") or {}
    label = f"{player + ' ' if player else ''}{side} {line:g}" if isinstance(line, (int, float)) else f"{side} {line}"
    return record_placed_ask(sport=parent.get("sport") or "", market="player_prop_hedge", selection=f"Hedge: {label}", price=price, stake=stake, book=book, ref=f"{ref}:h{n}",
                             game_key=ps.get("game_key"), game_date=ps.get("game_date"), now=now, ledger_path=ledger_path) and _tag_hedge(f"{ASK_ID_PREFIX}{ref}:h{n}", ref, ledger_path)


def _tag_hedge(pid: str, parent_ref: str, ledger_path: Any) -> dict[str, Any]:
    from syndicate.features import prediction_ledger as pl

    ledger_path = ask_ledger_path(ledger_path)
    row = _find(pid, ledger_path)
    snap = dict(row.get("features_snapshot") or {})
    snap["hedge_of"] = ASK_ID_PREFIX + parent_ref
    pl.delete_prediction(pid, ledger_path=ledger_path)
    return pl.record_prediction(sport=row.get("sport"), market=row.get("market"), selection=row.get("selection"), odds=row.get("odds"), stake=row.get("stake"),
                                implied_probability=row.get("implied_probability"), bet_type="straight", prediction_id=pid, features_snapshot=snap, timestamp=row.get("timestamp"),
                                ledger_path=ledger_path)
