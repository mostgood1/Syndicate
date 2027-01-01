"""The funnel page's own counts, from the gate's stamped rows: one play, one stage, counted once.

DEFAULT OFF (switch file `<data root>/scenario/funnel_gate.json` {"on": true}, the same one the gate reads). Display only, never a betting input.
Writes `<data root>/signal_score/funnel.json` atomically. It reads files only: `cheatsheets/<sport>/<date>.json` (rows stamped by
`funnel_gate_wiring.stamp_sheet`) and `signal_score/rules.json` (the live blowout unders). It never recomputes a reason.

Stages shown, in order: looked_at (bets looked at), has_reason (one measured fact argues for the side), watch, opportunity, place.
"Has our number" is NOT a stage: it is `with_number` beside each stage (how many of those bets carry our sim chance). A Watch bet may lack it; Opportunity requires it. "eligible" is not a stage here. A bet is one (game, player, market, side): the books sit inside the row, and a row that
is the same bet at another line (`funnel_same_bet_of`) is not counted again. Sports or markets with no reasons built yet are counted apart, by sport:
a row with no `funnel_stage` (the gate is off for it or the sport has no reasons yet) lands in `no_reasons_built`, never in a stage."""
from __future__ import annotations

import json
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from . import funnel_gate as fg

SCHEMA = 1
FILENAME = "funnel.json"
SUBDIR = "signal_score"
STAGES = ("looked_at", "has_reason", "watch", "opportunity", "place")
RANK = {"all": 0, "watch": 1, "opportunity": 2, "place": 3}


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _empty() -> dict[str, Any]:
    """`at` = how many bets are AT each stage now (storage). `reached` = how many got that far in the chain, so it only ever shrinks.
    `with_number` = of the bets that reached each stage, how many carry our sim chance (shown beside the stage, not a stage).
    `off_chain` = bets at Watch or above with no reason, or at Opportunity or above with no number: should be 0, and the file warns if not."""
    return {"at": {s: 0 for s in STAGES}, "reached": {s: 0 for s in STAGES}, "with_number": {s: 0 for s in STAGES}, "off_chain": 0}


def _add(bucket: dict[str, Any], *, number: bool, reason: bool, stage: str) -> None:
    at, reached, wn = bucket["at"], bucket["reached"], bucket["with_number"]
    at["looked_at"] += 1
    at["has_reason"] += int(reason)
    r = RANK.get(stage, 0)
    for name, need in (("watch", 1), ("opportunity", 2), ("place", 3)):
        at[name] += int(r == need)              # the stage a bet is AT, not a running total
    chain = True
    for name, ok in (("looked_at", True), ("has_reason", reason), ("watch", r >= 1), ("opportunity", r >= 2), ("place", r >= 3)):
        chain = chain and ok
        reached[name] += int(chain)
        wn[name] += int(chain and number)
    if (r >= 1 and not reason) or (r >= 2 and not number):
        bucket["off_chain"] += 1


def _sheet_bets(rows: list[Mapping[str, Any]]) -> tuple[dict[tuple, dict[str, Any]], dict[str, int]]:
    """One entry per bet (highest stage wins); rows without a stage are counted by market as `no reasons built yet`."""
    bets: dict[tuple, dict[str, Any]] = {}
    unbuilt: dict[str, int] = defaultdict(int)
    for r in rows:
        if str(r.get("side") or "").lower() not in ("over", "under") or r.get("funnel_same_bet_of"):
            continue
        key = (r.get("event_id"), r.get("player"), r.get("market"), str(r.get("side")).lower())
        if r.get("funnel_stage") is None:
            unbuilt[str(r.get("market") or "?")] += 1
            continue
        number = (r.get("check") or {}).get("p_model") is not None
        reason = any(f.get("stance") == "for" for f in (r.get("funnel_context") or []))
        cur = bets.get(key)
        if cur is None or RANK.get(r["funnel_stage"], 0) > RANK.get(cur["stage"], 0):
            bets[key] = {"stage": r["funnel_stage"], "number": number or bool(cur and cur["number"]), "reason": reason or bool(cur and cur["reason"])}
    return bets, dict(unbuilt)


def build(root: str | os.PathLike[str], date: str, now: datetime | None = None) -> dict[str, Any]:
    root = Path(root)
    sports: dict[str, dict[str, int]] = {}
    no_reasons: dict[str, dict[str, Any]] = {}
    base = root / "cheatsheets"
    for folder in sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []:
        sheet = _read(folder / f"{date}.json")
        if not isinstance(sheet, Mapping):
            continue
        bets, unbuilt = _sheet_bets(sheet.get("rows") or [])
        if bets:
            b = sports.setdefault(folder.name, _empty())
            for v in bets.values():
                _add(b, number=v["number"], reason=v["reason"], stage=v["stage"])
        if unbuilt:
            no_reasons[folder.name] = {"bets": sum(unbuilt.values()), "by_market": dict(sorted(unbuilt.items()))}
    rules = _read(root / SUBDIR / "rules.json")
    seen = set()
    for row in (rules or {}).get("rows") or [] if isinstance(rules, Mapping) else []:
        bk = row.get("bet_key")
        if not bk or bk in seen:
            continue
        seen.add(bk)
        _add(sports.setdefault(str(row.get("sport") or "rules"), _empty()), number=True, reason=True, stage=str(row.get("stage") or "watch"))
    total = _empty()
    for b in sports.values():
        for s in STAGES:
            total["at"][s] += b["at"][s]
            total["reached"][s] += b["reached"][s]
            total["with_number"][s] += b["with_number"][s]
        total["off_chain"] += b["off_chain"]
    now = now or datetime.now(timezone.utc)
    return {"schema": SCHEMA, "date": date, "updated_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "stages": list(STAGES), "sports": sports, "totals": total,
            "no_reasons_built": no_reasons, "warnings": (["%d bet(s) at Watch or above without a reason, or at Opportunity without our number" % total["off_chain"]] if total["off_chain"] else []), "note": "A bet is counted once. `reached` is the page's row (looked at, has a number, has a reason, Watch, Opportunity, Place; each needs the ones before it, so it only shrinks). `at` is the stage each bet is at now. Place stays 0 until a forward test passes."}


def write(root: str | os.PathLike[str], doc: Mapping[str, Any]) -> Path:
    from .signal_score_lists import write_json
    path = Path(root) / SUBDIR / FILENAME
    write_json(path, doc)
    return path


def refresh(root: str | os.PathLike[str], date: str, now: datetime | None = None) -> dict[str, Any]:
    """The lists job's one call. OFF unless the gate's switch file says on; never raises."""
    if not fg.enabled(root):
        return {"status": "off"}
    try:
        doc = build(root, date, now)
        return {"status": "written", "path": str(write(root, doc)), **doc["totals"]["reached"]}
    except Exception as exc:  # noqa: BLE001  a count never stops the lists job
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
