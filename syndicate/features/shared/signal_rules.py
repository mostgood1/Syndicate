"""One registry of signal rules (display side): definitions once, every rule once, one stage function, one dedupe function. DEFAULT OFF, display only.

Lane `signal-scoring` (Bet scoring owner), 2026-12-31. Data: `signal_rules_registry.json` beside this file. NOTHING that places, sizes or gates an order reads this module.
Rules marked `mirror` are DEFINED elsewhere (`mirror_of` names the code) and the registry only copies them; `tests/test_signal_rules.py` fails when a copy drifts from
`bet_slip.RULES`. Moving an order-path rule (`order_path: reads`) to read this file would be a betting change and is NOT done here.

STAGE (the one function, `stage_of`): none (status not live) | watch | opportunity | place.
  * no `sport_reason` -> never above Watch (Amyn's standing rule: price is never the reason for a pick);
  * Opportunity needs a record on a price someone can take (`basis == price_you_can_take`) whose interval lower bound is above 0 (per group when a rule has groups);
  * Place needs the rule's registered forward test to have passed and no stop rule.
COLOURS: Place and Opportunity are green, Watch yellow, none no colour. `combine_stages` makes ONE stage win when a cell's colour and a rule's stage clash: the stricter one.
DEDUPE (`dedupe`): one entry per game, market, segment and side with every rule that fired inside it (ids canonical, so G1/L_ncaab_totals_first and B1/Y women's merge),
the best current line inside, and a conflict (opposite sides on the same game, market and segment) held at Watch."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

REGISTRY_PATH = Path(__file__).with_name("signal_rules_registry.json")
ORDER = {"none": 0, "watch": 1, "opportunity": 2, "place": 3}
COLOUR = {"place": "green", "opportunity": "green", "watch": "yellow", "none": "none"}
OPPOSITE = {"over": "under", "under": "over", "home": "away", "away": "home", "yes": "no", "no": "yes"}
# For totals the best line for the bettor: an over wants the LOWEST line, an under the HIGHEST. For a team spread (stated for that team) a HIGHER number is better.
_BEST_HIGH = {"under", "home", "away", "yes"}


@lru_cache(maxsize=1)
def load(path: str | None = None) -> dict[str, Any]:
    return json.loads(Path(path or REGISTRY_PATH).read_text(encoding="utf-8"))


def rules() -> list[dict[str, Any]]:
    return list(load()["rules"])


@lru_cache(maxsize=1)
def _aliases() -> dict[str, str]:
    out: dict[str, str] = {}
    for r in load()["rules"]:
        out[r["id"]] = r["id"]
        for a in r.get("aliases") or ():
            out[a] = r["id"]
    return out


def canonical_id(rule_id: str) -> str | None:
    """The one id for a rule whatever the page, the Bet slip or a switch calls it (G1's page and L_* names, B1 and the Y women's rule). None when unknown."""
    return _aliases().get(str(rule_id))


def get(rule_id: str) -> dict[str, Any] | None:
    cid = canonical_id(rule_id)
    return next((r for r in load()["rules"] if r["id"] == cid), None)


def validate(reg: Mapping[str, Any] | None = None) -> list[str]:
    """Every problem in the registry as a sentence; empty when sound. Checks ids, one-id-per-alias, fresh definitions, and the sport-reason rule."""
    reg = reg or load()
    problems: list[str] = []
    seen: dict[str, str] = {}
    fresh = (reg.get("definitions") or {}).get("fresh") or {}
    for r in reg["rules"]:
        for name in [r["id"], *(r.get("aliases") or ())]:
            if name in seen and seen[name] != r["id"]:
                problems.append(f"name {name} belongs to both {seen[name]} and {r['id']}")
            seen[name] = r["id"]
        f = (r.get("trigger") or {}).get("fresh")
        if f and f not in fresh:
            problems.append(f"{r['id']}: trigger.fresh {f} is not a defined freshness rule")
        if r.get("mirror") and not r.get("mirror_of"):
            problems.append(f"{r['id']}: mirror without mirror_of")
        if r.get("order_path") == "reads" and not r.get("mirror"):
            problems.append(f"{r['id']}: an order-path rule must be a mirror")
        if stage_of(r) in ("opportunity", "place") and not r.get("sport_reason"):
            problems.append(f"{r['id']}: above Watch without a sport reason")
    return problems


def _low_bound(rule: Mapping[str, Any], group: str | None) -> float | None:
    if group and group in (rule.get("groups") or {}):
        return rule["groups"][group].get("low")
    rec = rule.get("record") or {}
    return rec.get("low")


def stage_of(rule: Mapping[str, Any] | str, group: str | None = None, *, forward_passed: bool = False, stopped: bool = False) -> str:
    """The stage a rule earns when it has FIRED (every trigger condition on now). `group` picks a record group (e.g. men_fanatics_30)."""
    r = get(rule) if isinstance(rule, str) else rule
    if not r:
        return "watch"     # a bet with no registry row can never show above Watch
    if r.get("status", "live") != "live" or r.get("kind", "signal") != "signal":
        return "none"      # gates, grades, labels and readouts colour nothing
    stage = _record_stage(r, group, forward_passed, stopped)
    cap = r.get("max_stage")
    if cap in ORDER and ORDER[stage] > ORDER[cap]:
        stage = cap        # a rule that failed its test is held at Watch whatever else is true
    return stage


def _record_stage(r: Mapping[str, Any], group: str | None, forward_passed: bool, stopped: bool) -> str:
    if not r.get("sport_reason"):
        return "watch"
    rec = r.get("record") or {}
    low = _low_bound(r, group)
    if rec.get("basis") != "price_you_can_take" or low is None or low <= 0 or stopped:
        return "watch"
    return "place" if forward_passed else "opportunity"


def combine_stages(rule_stage: str, cell_tier: str | None) -> dict[str, Any]:
    """A group colour (the rail's cell tier: green | yellow | red | None) and a rule stage can clash on one line. The stricter wins; a red cell holds a fired rule at Watch
    and says so. Returns {"stage", "colour", "conflict"}."""
    tier_stage = {"green": "opportunity", "yellow": "watch", "red": "none", None: None}.get(cell_tier)
    if rule_stage == "none" or tier_stage is None:
        stage, conflict = rule_stage, None
    else:
        stage = min(rule_stage, tier_stage, key=lambda s: ORDER[s])
        conflict = None
        if cell_tier == "red":
            stage, conflict = ("watch" if ORDER[rule_stage] >= 1 else "none"), "cell_red"
        elif ORDER[rule_stage] > ORDER[tier_stage]:
            conflict = "cell_weaker_than_rule"
    return {"stage": stage, "colour": COLOUR[stage], "conflict": conflict}


def _better(side: str, a: float, b: float) -> bool:
    return a > b if side in _BEST_HIGH else a < b


def dedupe(hits: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Hits are {rule_id, game_key, market, segment, side, line?, price?, book?, stage?}. One entry per (game, market, segment, side): `rules` lists each canonical
    rule once, `lines` every distinct number flagged, `best` the best current line, `stage` the highest of its rules (each hit's `stage`, else `stage_of` its rule).
    Opposite sides on the same (game, market, segment) mark BOTH entries `conflict` and hold them at Watch. Unknown rule ids are kept, as their own id, at Watch."""
    entries: dict[tuple, dict[str, Any]] = {}
    for h in hits:
        key = (h.get("game_key"), h.get("market"), h.get("segment"), h.get("side"))
        rid = canonical_id(h.get("rule_id")) or str(h.get("rule_id"))
        st = h.get("stage") or (stage_of(rid) if canonical_id(rid) else "watch")
        e = entries.setdefault(key, {"game_key": key[0], "market": key[1], "segment": key[2], "side": key[3], "rules": [], "lines": [], "best": None, "stage": "none",
                                     "conflict": None, "bet_key": f"{key[0]}|{key[1]}|{key[2]}|{key[3]}"})
        if rid not in e["rules"]:
            e["rules"].append(rid)
        if ORDER.get(st, 1) > ORDER[e["stage"]]:
            e["stage"] = st
        line = h.get("line")
        if line is not None:
            if line not in e["lines"]:
                e["lines"].append(line)
            if e["best"] is None or _better(str(key[3]), float(line), float(e["best"]["line"])):
                e["best"] = {"line": line, "price": h.get("price"), "book": h.get("book")}
    by_market: dict[tuple, list[dict[str, Any]]] = {}
    for key, e in entries.items():
        by_market.setdefault(key[:3], []).append(e)
    for group in by_market.values():
        sides = {e["side"] for e in group}
        if any(OPPOSITE.get(s) in sides for s in sides):
            for e in group:
                e["conflict"] = {"kind": "opposite_sides", "sides": sorted(str(s) for s in sides)}
                if ORDER[e["stage"]] > ORDER["watch"]:
                    e["stage"] = "watch"
    out = list(entries.values())
    for e in out:
        e["colour"] = COLOUR[e["stage"]]
        e["lines"].sort()
    out.sort(key=lambda e: (-ORDER[e["stage"]], str(e["game_key"]), str(e["market"])))
    return out


# --- What "Suggested" means (2026-12-31, Amyn's card "Only plays with a reason") --------------------------------
# Display only. Suggested = the board's flag (a price test) AND a reason of ours (model edge in this side's favour
# today; a sport reason when the prop/game reasons are wired in). A flagged play with no reason is "Better price":
# a separate list, never called Suggested. The flag itself, its stamp, ranking, stakes and every order or plan
# path are unchanged and keep reading `row["suggested"]`.
SUGGESTED = "Suggested"
BETTER_PRICE = "Better price"


def suggested_label(row: Mapping[str, Any]) -> str | None:
    """`"Suggested"`, `"Better price"` or None, for a board row. The one place a surface asks what to call a flagged play."""
    if row.get("suggested") is not True:
        return None
    basis = row.get("suggested_basis")
    if basis is None:
        try:
            edge = float(row.get("model_edge_pct"))
        except (TypeError, ValueError):
            edge = None
        basis = "price_plus_reason" if edge is not None and edge > 0 else "price_only"
    if basis == "price_only" and not row.get("sport_reason_real"):
        return BETTER_PRICE
    return SUGGESTED
