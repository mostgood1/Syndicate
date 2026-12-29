"""Grade Ask's logged bets, singles and parlay tickets, from the manual ledger. READ-ONLY; records only.

Lane `signal-scoring`, 2026-12-26. One bet log (settled with the question engine thread): Ask writes its bets to the
manual ledger (`prediction_ledger`), ids starting `ask:`, `features_snapshot.source == "ask"`, joined to a scored line on
`features_snapshot.line_key`. Singles grade like Bet slip bets. A parlay has `bet_type == "parlay"` and its legs in
`features_snapshot.legs`; nothing graded them leg by leg before this.

THE LEG SHAPE this reads (each leg a mapping; the question engine writes it): `pick_id` (the slip pick id, the key the
box-score grader and the worker's grid results use), `sport`, `game_date`, and optionally `american_price` (the leg's
price as received) and `result` (`won|lost|push|void`, which wins over a lookup). A leg with neither a `result` nor a
lookup hit is OPEN.

RULES
- A TICKET COUNTS ONCE: records are de-duplicated on id (the latest wins), never on legs, so a ticket sharing a leg with
  another ticket is two tickets and a re-saved ticket is one.
- ANY LOST LEG LOSES THE TICKET, even if other legs are open or void.
- A VOID (or push) LEG DROPS OUT; the payout is recomputed from the remaining legs' prices. If every leg is void the ticket
  is a push (stake back). If a leg voided and a remaining leg has no price, the ticket is UNGRADABLE and is counted
  apart from the ROI, never guessed.
- BOOSTS: the ticket's `odds` is the price actually received (the boost included). The boost factor is
  `received decimal / product of the leg decimals`, and it is applied again to the recomputed (void-dropped) payout only
  when the snapshot says `boosted`. ROI is on the price received; boosted tickets are also reported apart.
- Stakes are PRIVATE: only counts, hit rates and ROI leave this module (`summarize`); the per-ticket rows stay in memory.
Not a betting change: nothing places, sizes or holds a bet off this.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Mapping
from typing import Any

ASK_ID_PREFIX = "ask:"
_VOID = frozenset({"void", "voided", "cancelled", "canceled", "push", "no_action"})
_WON = frozenset({"won", "win"})
_LOST = frozenset({"lost", "loss"})

Resolver = Callable[[Mapping[str, Any]], "str | None"]


def _num(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _dec(american: Any) -> float | None:
    from syndicate.features.shared.bet_slip import american_to_decimal

    return american_to_decimal(american)


def _leg_outcome(leg: Mapping[str, Any], resolver: Resolver | None) -> str:
    """won | lost | void | open for one leg."""
    raw = str(leg.get("result") or "").strip().lower()
    if not raw and resolver is not None:
        try:
            raw = str(resolver(leg) or "").strip().lower()
        except Exception:
            raw = ""
    if raw in _WON:
        return "won"
    if raw in _LOST:
        return "lost"
    if raw in _VOID:
        return "void"
    return "open"


def grade_parlay(rec: Mapping[str, Any], resolver: Resolver | None = None) -> dict[str, Any]:
    """One ticket -> `{result, pnl, stake, decimal, legs, ...}`. `result` is won|lost|push|open|ungradable."""
    snap = rec.get("features_snapshot") if isinstance(rec.get("features_snapshot"), Mapping) else {}
    legs = [l for l in (snap.get("legs") or []) if isinstance(l, Mapping)]
    stake = _num(rec.get("stake")) or 0.0
    received = _dec(rec.get("odds"))
    outcomes = [_leg_outcome(l, resolver) for l in legs]
    row: dict[str, Any] = {
        "id": str(rec.get("id") or rec.get("prediction_id") or ""),
        "stake": stake, "boosted": bool(snap.get("boosted")), "joint_p": _num(snap.get("joint_p")),
        "legs": len(legs), "legs_won": outcomes.count("won"), "legs_lost": outcomes.count("lost"),
        "legs_void": outcomes.count("void"), "legs_open": outcomes.count("open"), "pnl": None,
    }
    if not legs or received is None or stake <= 0:
        return {**row, "result": "ungradable", "why": "no legs, no price or no stake"}
    if "lost" in outcomes:
        return {**row, "result": "lost", "pnl": -stake}
    if "open" in outcomes:
        return {**row, "result": "open"}
    live = [i for i, o in enumerate(outcomes) if o != "void"]
    if not live:
        return {**row, "result": "push", "pnl": 0.0}
    if len(live) == len(legs):
        return {**row, "result": "won", "pnl": stake * (received - 1.0)}
    # at least one void leg: recompute from the remaining legs' prices
    decs = [_dec(l.get("american_price")) for l in legs]
    if any(d is None for d in decs):
        return {**row, "result": "ungradable", "why": "a leg voided and a leg has no price"}
    full = 1.0
    for d in decs:
        full *= d  # type: ignore[operator]
    remaining = 1.0
    for i in live:
        remaining *= decs[i]  # type: ignore[operator]
    boost = (received / full) if row["boosted"] and full > 0 else 1.0
    return {**row, "result": "won", "pnl": stake * (remaining * boost - 1.0), "recomputed": True}


def grade_single(rec: Mapping[str, Any], resolver: Resolver | None = None) -> dict[str, Any]:
    snap = rec.get("features_snapshot") if isinstance(rec.get("features_snapshot"), Mapping) else {}
    stake = _num(rec.get("stake")) or 0.0
    dec = _dec(rec.get("odds"))
    row = {"id": str(rec.get("id") or ""), "stake": stake, "boosted": bool(snap.get("boosted")), "pnl": None}
    if dec is None or stake <= 0:
        return {**row, "result": "ungradable"}
    outcome = _leg_outcome({"result": rec.get("result"), "pick_id": snap.get("pick_id") or snap.get("line_key"),
                            "sport": rec.get("sport"), "game_date": snap.get("game_date")}, resolver)
    if outcome == "won":
        return {**row, "result": "won", "pnl": stake * (dec - 1.0)}
    if outcome == "lost":
        return {**row, "result": "lost", "pnl": -stake}
    if outcome == "void":
        return {**row, "result": "push", "pnl": 0.0}
    return {**row, "result": "open"}


def ask_records(*, ledger_path: Any = None) -> list[dict[str, Any]]:
    """Every Ask bet in the manual ledger, newest record per id. Never raises (an unreadable ledger is an empty list)."""
    try:
        from syndicate.features import prediction_ledger as pl

        from syndicate.features.shared.ask_bets import ask_ledger_path
        records = pl.load_all_predictions(ledger_path=ask_ledger_path(ledger_path))
    except Exception:
        return []
    return select_ask(records)


def select_ask(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for rec in records or ():
        if not isinstance(rec, Mapping):
            continue
        rid = str(rec.get("id") or rec.get("prediction_id") or "")
        snap = rec.get("features_snapshot") if isinstance(rec.get("features_snapshot"), Mapping) else {}
        if rid.startswith(ASK_ID_PREFIX) and snap.get("source", "ask") == "ask":
            by_id[rid] = dict(rec)  # the latest record per id wins: a ticket counts once
    return list(by_id.values())


def slip_resolver(*, sport_key: str = "sport", date_key: str = "game_date", pick_key: str = "pick_id") -> Resolver:
    """Resolve a leg from the stores the Bet slip already grades into (worker grid finals and the box-score grader)."""
    from syndicate.features.shared import bet_slip as bs
    from syndicate.features.shared.decision_manual_bets import _results_for

    cache: dict[tuple[str, str], dict[str, Any]] = {}

    def resolve(leg: Mapping[str, Any]) -> str | None:
        pid = str(leg.get(pick_key) or "")
        sport = bs._norm(leg.get(sport_key))
        day = str(leg.get(date_key) or (pid.split("|")[0] if pid else ""))
        if not pid or not sport or not day:
            return None
        hit = _results_for(sport, day, cache).get(pid)
        return hit.get("result") if isinstance(hit, Mapping) else None

    return resolve


def _roi_ci(rows: list[dict[str, Any]], B: int = 2000, seed: int = 3) -> list[float] | None:
    if len(rows) < 30:
        return None
    rnd = random.Random(seed)
    vals = []
    for _ in range(B):
        s = [rows[rnd.randrange(len(rows))] for _ in rows]
        stake = sum(r["stake"] for r in s)
        vals.append(100.0 * sum(r["pnl"] for r in s) / stake if stake else 0.0)
    vals.sort()
    return [round(vals[int(0.025 * B)], 2), round(vals[int(0.975 * B) - 1], 2)]


def _summ(rows: list[dict[str, Any]]) -> dict[str, Any]:
    graded = [r for r in rows if r["result"] in ("won", "lost", "push")]
    stake = sum(r["stake"] for r in graded)
    pnl = sum(r["pnl"] for r in graded)
    boosted = [r for r in graded if r["boosted"]]
    return {
        "n": len(rows), "graded": len(graded), "won": sum(r["result"] == "won" for r in rows),
        "lost": sum(r["result"] == "lost" for r in rows), "push": sum(r["result"] == "push" for r in rows),
        "open": sum(r["result"] == "open" for r in rows), "ungradable": sum(r["result"] == "ungradable" for r in rows),
        "roi_pct": round(100.0 * pnl / stake, 2) if stake else None, "ci_95": _roi_ci(graded),
        "boosted": {"n": len(boosted), "roi_pct": round(100.0 * sum(r["pnl"] for r in boosted) / sum(r["stake"] for r in boosted), 2) if boosted and sum(r["stake"] for r in boosted) else None},
    }


def summarize(records: Iterable[Mapping[str, Any]], resolver: Resolver | None = None) -> dict[str, Any]:
    """The only thing that leaves this module: counts, hit rates and ROI. No stakes, ids or prices."""
    recs = select_ask(records)
    singles, parlays = [], []
    for rec in recs:
        (parlays if str(rec.get("bet_type") or "").lower() == "parlay" else singles).append(rec)
    s_rows = [grade_single(r, resolver) for r in singles]
    p_rows = [grade_parlay(r, resolver) for r in parlays]
    legs_graded = sum(r["legs_won"] + r["legs_lost"] for r in p_rows)
    legs_hit = sum(r["legs_won"] for r in p_rows)
    joint = [(r["joint_p"], 1.0 if r["result"] == "won" else 0.0) for r in p_rows if r["joint_p"] is not None and r["result"] in ("won", "lost")]
    return {
        "logged": _summ(s_rows),
        "logged_parlay": {**_summ(p_rows), "legs_graded": legs_graded, "leg_hit_rate": round(legs_hit / legs_graded, 4) if legs_graded else None,
                          "legs_void": sum(r["legs_void"] for r in p_rows),
                          "mean_joint_p": round(sum(p for p, _ in joint) / len(joint), 4) if joint else None,
                          "joint_hit_rate": round(sum(y for _, y in joint) / len(joint), 4) if joint else None},
    }
