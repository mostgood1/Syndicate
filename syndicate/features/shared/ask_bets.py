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


def bet_ref(*parts: Any) -> str:
    """A stable reference so saving the same bet twice is one row."""
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:16]


def record_placed_ask(*, sport: str, market: str, selection: str, price: Any, stake: Any, book: Any = "other", ref: str | None = None,
                      line_key: str | None = None, game_key: str | None = None, game_date: str | None = None, stage: str | None = None, score: Any = None,
                      boosted: bool = False, p_use: Any = None, legs: list[Mapping[str, Any]] | None = None, joint_p: Any = None,
                      now: datetime | None = None, ledger_path: Any = None) -> dict[str, Any]:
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

    pid = ASK_ID_PREFIX + (ref or str(uuid.uuid4()))
    pl.delete_prediction(pid, ledger_path=ledger_path)
    placed_at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    clean_legs = [{k: leg.get(k) for k in ("pick_id", "sport", "game_date", "american_price", "line_key", "label", "result") if leg.get(k) is not None} for leg in (legs or [])]
    snapshot = {"source": "ask", "line_key": line_key, "game_key": game_key, "game_date": game_date, "stage": stage, "score": score, "boosted": bool(boosted),
                "book": book, "placed_at": placed_at, "joint_p": joint_p, **({"legs": clean_legs} if clean_legs else {})}
    p = _num(p_use) if not clean_legs else _num(joint_p)
    return pl.record_prediction(
        sport=sport, market=market, selection=selection, odds=int(float(price)), stake=round(st, 2), model_probability=p,
        implied_probability=round(1.0 / dec, 4), edge=round((p * dec - 1.0) * 100.0, 2) if p else None,
        bet_type="parlay" if clean_legs else "straight", legs=clean_legs or None, prediction_id=pid, features_snapshot=snapshot,
        timestamp=placed_at, ledger_path=ledger_path)
