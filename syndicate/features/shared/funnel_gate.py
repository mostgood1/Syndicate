"""The funnel gate: which stage a prop reaches because of a reason that tested well. DEFAULT OFF, display and funnel only.

Amyn's card answer 2026-12-31 ("Only reasons that tested well"). Registry entry: `funnel_gate` in signal_rules_registry.json (one registry; no
second set of thresholds). NOTHING that places, sizes or gates an order reads this module, and a reason never changes a stake.

Stages: all -> watch -> opportunity -> place.
  watch        a fitted reason fires for the play's side (NBA line-jump under with steady minutes, NHL role on goals/assists/points, NFL
               line-jump under with steady snaps: "early lead", capped at Watch).
  opportunity  watch + our SHRUNK chance (`p_posterior`) clears the price at Fanatics, else DraftKings, else the best book, in a market the
               sheet does not grade worse than the books.
  place        only when the reason's forward test is marked `passed` in the registry. None is.
All ten reasons stay on every play as context, for and against, each with how it has tested (`context_tracks`).

Fields written on a row (for the board): funnel_stage, funnel_reason {id, sport, kind, label, text, track, early_lead, forward_test},
funnel_blocked (why it did not go higher, or None), funnel_context [{kind, stance, label, value, track}]."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Mapping, Sequence

REGISTRY_PATH = Path(__file__).with_name("signal_rules_registry.json")
ENV_SWITCH = "SYNDICATE_FUNNEL_GATE"
STAGES = ("all", "watch", "opportunity", "place")
BOOK_ORDER = ("fanatics", "draftkings")
GRADED_WORSE = ("worse than the sportsbooks", "worse than the books", "loses to the book in this market")
STEADY_MINUTES = 1.0
STEADY_SNAP = 0.03


SWITCH_FILE = Path("scenario") / "funnel_gate.json"


def enabled(root: str | os.PathLike[str] | None = None) -> bool:
    """With a data root: the file `<root>/scenario/funnel_gate.json` (`{"on": true}`), read at each build; missing or unreadable means off.
    Without one: the environment switch (tests, scripts)."""
    if root is not None:
        try:
            return json.loads((Path(root) / SWITCH_FILE).read_text(encoding="utf-8")).get("on") is True
        except (OSError, ValueError, AttributeError):
            return False
    return str(os.environ.get(ENV_SWITCH) or "").strip().lower() in {"1", "on", "true", "yes"}


def _registry() -> dict[str, Any]:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))["definitions"]["funnel_gate"]


def _num(v: Any) -> float | None:
    try:
        return None if v in (None, "") else float(v)
    except (TypeError, ValueError):
        return None


def needed_chance(price: float) -> float:
    return (-price / (-price + 100.0)) if price < 0 else (100.0 / (price + 100.0))


def graded_worse(check: Mapping[str, Any]) -> bool:
    return any(any(t in str(r) for t in GRADED_WORSE) for r in (check.get("reasons") or []))


def price_clear(row: Mapping[str, Any]) -> dict[str, Any]:
    """Does our shrunk chance clear the price at Fanatics, else DraftKings, else the best book? `book_prices` are the play's own side."""
    ck = row.get("check") if isinstance(row.get("check"), Mapping) else {}
    chance = _num(ck.get("p_posterior"))
    prices = row.get("book_prices") if isinstance(row.get("book_prices"), Mapping) else {}
    for b in BOOK_ORDER:
        p = _num(prices.get(b))
        if p is not None:
            book, price = b, p
            break
    else:
        book, price = ck.get("book"), _num(ck.get("price"))
    if chance is None or price is None:
        return {"clears": None, "book": book, "price": price, "chance": chance, "needed": None}
    need = needed_chance(price)
    return {"clears": chance >= need, "book": book, "price": price, "chance": chance, "needed": round(need, 4)}


def steady_nba(row: Mapping[str, Any]) -> bool:
    adv = row.get("adv") if isinstance(row.get("adv"), Mapping) else {}
    em = (adv.get("exp_min") or {}).get("value") if isinstance(adv.get("exp_min"), Mapping) else None
    l20 = ((((adv.get("history") or {}).get("windows") or {}).get("L20")) or {}).get("average_usage")
    a, b = _num(em), _num(l20)
    return a is not None and b is not None and abs(a - b) <= STEADY_MINUTES


def _fact(facts: Sequence[Mapping[str, Any]], kind: str) -> Mapping[str, Any] | None:
    return next((f for f in facts if f.get("kind") == kind and f.get("label") not in ("Teammates out",)), None)


def _matches(rid: str, r: Mapping[str, Any], row: Mapping[str, Any], facts: Sequence[Mapping[str, Any]], steady: bool | None) -> bool:
    side = str(row.get("side") or "").lower()
    if rid == "nba_line_jump_under":
        f = _fact(facts, "line_history")
        return side == "under" and bool(f and f["stance"] == "for") and bool(steady)
    if rid == "nhl_role":
        f = _fact(facts, "role")
        return str(row.get("market") or "").upper() in r["markets"] and bool(f and f["stance"] == "for")
    if rid == "nfl_line_jump_under":
        f = _fact(facts, "line_history")
        return side == "under" and bool(f and f["stance"] == "for") and bool(steady)
    return False


def _reason_text(rid: str, r: Mapping[str, Any], facts: Sequence[Mapping[str, Any]]) -> str:
    kind = r["kind"]
    f = _fact(facts, kind)
    return f"{r['label']}. {f['value']}" if f and f.get("value") else str(r["label"])


def context_for(sport: str, facts: Sequence[Mapping[str, Any]], reg: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    reg = reg or _registry()
    tracks = (reg.get("context_tracks") or {}).get(sport, {})
    out = []
    for f in facts:
        k = f.get("weight_kind") or f.get("kind")
        out.append({"kind": k, "stance": f.get("stance"), "label": f.get("label"), "value": f.get("value"), "track": tracks.get(k) or tracks.get(f.get("kind"))})
    return out


def stage_for(row: Mapping[str, Any], sport: str, facts: Sequence[Mapping[str, Any]], *, steady: bool | None = None, reg: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Pure: the funnel fields for one play. Does not read the switch (the caller decides whether to stamp)."""
    reg = reg or _registry()
    ck = row.get("check") if isinstance(row.get("check"), Mapping) else {}
    res: dict[str, Any] = {"funnel_stage": "all", "funnel_reason": None, "funnel_blocked": None, "funnel_context": context_for(sport, facts, reg)}
    hit = next(((rid, r) for rid, r in (reg.get("reasons") or {}).items() if r["sport"] == sport and r.get("lifts", True) and _matches(rid, r, row, facts, steady)), None)
    if not hit:
        return res
    rid, r = hit
    res["funnel_stage"] = "watch"
    res["funnel_reason"] = {"id": rid, "sport": sport, "kind": r["kind"], "label": r["label"], "text": _reason_text(rid, r, facts), "track": r["track"],
                            "early_lead": bool(r.get("early_lead")), "forward_test": r.get("forward_test")}
    pc = price_clear(row)
    res["funnel_price_check"] = pc
    if (ck or {}).get("p_model") is None:
        proj = row.get("projected")
        if isinstance(proj, (int, float)) and not isinstance(proj, bool):
            res["funnel_projection"] = {"value": float(proj), "line": row.get("line")}
            res["funnel_number_note"] = "Our projection here hasn't beaten the book, so it doesn't count toward the pick"
        else:
            res["funnel_number_note"] = "No number from us yet"
    if r.get("stage_cap") == "watch":
        res["funnel_blocked"] = "early lead: capped at Watch until it is confirmed"
    elif graded_worse(ck):
        res["funnel_blocked"] = "our number has graded worse than the books in this market"
    elif (ck or {}).get("p_model") is None:
        res["funnel_blocked"] = res["funnel_number_note"]               # Opportunity needs our sim chance; a Watch does not
    elif pc["clears"] is None:
        res["funnel_blocked"] = "no shrunk chance or price to compare"
    elif not pc["clears"]:
        res["funnel_blocked"] = f"our shrunk chance {pc['chance']:.1%} does not clear {pc['price']:+.0f} at {pc['book']} (needs {pc['needed']:.1%})"
    else:
        res["funnel_stage"] = "opportunity"
        if (r.get("forward_test") or {}).get("status") == "passed":
            res["funnel_stage"] = "place"
        else:
            res["funnel_blocked"] = "Place needs a passed forward test; this one has not passed"
    return res


def stamp_rows(rows: Sequence[dict[str, Any]], sport: str, facts_for, steady_for=None) -> dict[str, int]:
    """Set the funnel fields on rows when the switch is on (absent = off, touches nothing). `facts_for(row)` returns the facts list."""
    if not enabled():
        return {}
    reg = _registry()
    counts = {s: 0 for s in STAGES}
    for row in rows:
        if str(row.get("side") or "").lower() not in ("over", "under"):
            continue
        out = stage_for(row, sport, facts_for(row), steady=(steady_for(row) if steady_for else None), reg=reg)
        row.update(out)
        counts[out["funnel_stage"]] += 1
    return counts
