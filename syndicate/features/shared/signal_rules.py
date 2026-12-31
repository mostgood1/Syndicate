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


# The test below is the cheat sheets' `sim_backs_pick` moved here, so every surface asks one place (Amyn 2026-10-15,
# "1-point floor"; "price plays until graded"). `tests/test_signal_rules.py` pins it equal to the cheat-sheet copy.
SIM_AGAINST = frozenset({"disagrees", "live_disagrees", "contradicts", "live_contradicts", "neutral"})
SIM_BACKING_FLOOR = 0.01
UNGRADED_SIM_MARKETS = frozenset({("nhl", "spreads")})


def _num(value: Any) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def sim_backs(sim_view: Any, sport: Any, market: Any, p_model: Any, p_market: Any) -> bool:
    """Our sim clears the market's price by a full point, does not disagree, and the market is graded."""
    if str(sim_view or "").strip().lower() in SIM_AGAINST:
        return False
    m = str(market or "").strip().lower()
    if (str(sport or "").strip().lower(), m.removeprefix("alternate_")) in UNGRADED_SIM_MARKETS:
        return False
    pm, pk = _num(p_model), _num(p_market)
    return pm is not None and pk is not None and pm - pk >= SIM_BACKING_FLOOR - 1e-9


def _row_probs(row: Mapping[str, Any]) -> tuple[float | None, float | None]:
    p_model = _num(row.get("model_probability"))
    if p_model is None:
        try:
            from syndicate.features.shared.layer2_board import _model_prob_for_side

            p_model = _num(_model_prob_for_side(row))
        except Exception:
            p_model = None
    quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
    p_market = _num(quote.get("fair_probability"))
    if p_market is None:
        p_market = _num(row.get("fair_probability"))
    return p_model, p_market


def cell_beats_market(row: Mapping[str, Any]) -> bool:
    """Our number counts as a reason only where the graded cell says it BEAT the market (verdict_class beats_market).

    `loses_to_market`, `parity`, unmeasured and absent all fail: a number that tied or lost to the book on graded
    games, or was never graded, adds nothing the price does not already say (Amyn's rule: price is never the reason).
    """
    proj = row.get("projection") if isinstance(row.get("projection"), Mapping) else {}
    skill = proj.get("model_skill") if isinstance(proj.get("model_skill"), Mapping) else {}
    return str(skill.get("verdict_class") or "").strip().lower() == "beats_market"


def has_reason_of_ours(row: Mapping[str, Any]) -> bool:
    """The one test for "a reason of ours" on a board row. Display only.

    The sim backs the side (`sim_backs`) in a cell it has graded as beating the market (`cell_beats_market`), OR a real sport reason is on the row and our number is not on the other
    side. An edge of 0.1 is not a reason; a missing probability is not one either (unknown is never a reason).
    """
    p_model, p_market = _row_probs(row)
    view = row.get("sim_view")
    if cell_beats_market(row) and sim_backs(view, row.get("sport"), row.get("market"), p_model, p_market):
        return True
    if row.get("sport_reason_real"):
        against = str(view or "").strip().lower() in SIM_AGAINST or (p_model is not None and p_market is not None and p_model < p_market)
        return not against
    return False


PROVEN_TEXT = "Proven market"
BACKED_TEXT = "Backed by our data, not proven yet"


def _has_price(row: Mapping[str, Any]) -> bool:
    quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
    check = row.get("check") if isinstance(row.get("check"), Mapping) else {}
    return any(_num(x) is not None for x in (quote.get("price"), check.get("price"), row.get("price")))


def suggested_label(row: Mapping[str, Any]) -> str | None:
    """`"Suggested"`, `"Better price"` or None, for a board or sheet row. The one place a surface asks what to call a play.

    Suggested = a reason of ours (`has_reason_of_ours`) on a play that has a price at a book. The board's price flag is
    no longer required: a play whose `sport_reason_real` is true and that carries a price is Suggested even if the price
    test did not flag it. A flagged play with no reason is Better price. Display only: the flag, ranking, stakes and every
    order or plan path still read `row["suggested"]` and never this label. Suggested never means Place this bet.
    """
    flagged = row.get("suggested") is True
    if not flagged and not (row.get("sport_reason_real") and _has_price(row)):
        return None
    return SUGGESTED if has_reason_of_ours(row) else (BETTER_PRICE if flagged else None)


def suggested_tier(row: Mapping[str, Any]) -> str | None:
    """The sub-label for a Suggested play: "Proven market" only where the cell graded as beating the market, else "Backed by our data, not proven yet"."""
    if suggested_label(row) != SUGGESTED:
        return None
    return PROVEN_TEXT if cell_beats_market(row) else BACKED_TEXT


def suggested_grade_note(row: Mapping[str, Any]) -> str | None:
    """Plain words on how our number has graded in this market, for any Suggested play whose market did not beat the book."""
    proj = row.get("projection") if isinstance(row.get("projection"), Mapping) else {}
    skill = proj.get("model_skill") if isinstance(proj.get("model_skill"), Mapping) else {}
    v = str(skill.get("verdict_class") or "").strip().lower()
    return {"loses_to_market": "In this market our number has graded worse than the books.",
            "parity": "In this market our number has only tied the books.",
            "beats_market": None}.get(v, "This market has not been graded yet.")
