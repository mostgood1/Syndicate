"""One shared per-cell grade (lane `product-optimization-program`, evaluation owner; design
`docs/ai_context/unified_cell_grade_design.md`; user 2026-12-08 05:35Z "Yes do it").

SHADOW (step 1). A read-only aggregator: it reads what each grading system already PUBLISHED and applies one status
rule to all of them. It re-grades nothing, and nothing reads its output yet. Betting change: no.

Sources (each optional; a missing one is listed in `sources`, never guessed):
  scorecard   reports/model_scorecard/model_scorecard_latest.json  28d `cells` (Brier) + `price_cells` (return)
  calibration reports/model_scorecard/model_cell_calibration.json  k per cell (a metric, never a status)
  registry    measured_market_skill.MEASURED_MARKET_SKILL         the table `skill_reliability` stakes by
  tournament  reports/intelligence/cell_tournament/scoreboard_<latest>.json  rule x cell, forward CLV
  sheets      cheatsheets/scorecard/latest.json  section x sport x rules version, ROI + close
  slip        reports/intelligence/bet_slip/record.json  rule at the slip's books
  prop badge  `/api/intelligence/prop-price-edges` (surfaces) is the scorecard's own prop `price_cells` filtered to
              `edge_holds`; its rows are already the scorecard rows above, so it is graded as a CONSUMER (badge today
              vs the shared status), not read twice.

THE ONE RULE (`status_for`). Metric order CLV, then ROI, then Brier (agreed by the decision engine 12-08):
  PROVEN_BEATS  >= 100 bets and >= 30 games, the leading metric's CI lower bound > 0, ROI upper bound > 0 when ROI
                exists (the brake), the source's family test passed, and no conflict.
  PROVEN_LOSES  >= 30 games and the CLV OR the ROI upper bound < 0 with its family test passed.
  PARITY        full sample, the leading CI spans 0.
  UNPROVEN      past or near a bound but short of a bar (family test, LODO, the brake, or a conflict).
  INSUFFICIENT  below the floor, or CLV close coverage < 80% with no other metric.

LIVE NEEDS THE STRICT READ (coordinator 12-08 06:10Z, from the NHL owner). Part of a measured live edge is quote
staleness: the model saw a goal before the quote moved (`live_state_as_of` > `quote_updated_at`), which no bettor can
take. NHL live h2h >= 10 pp first sighting went from -0.0291 to -0.0102 [-0.0302, +0.0075] once those rows were dropped
(`scripts/nhl_live_cell_grade.py --strict`). So a LIVE row reaches PROVEN_BEATS only when a strict read of the same
cell passes (`apply_strict`, evidence keyed by cell_key or rail rule id). Without one it is UNPROVEN +
`strict_unverified`; with a failing one, UNPROVEN + `strict_fails`. The scorecard's population records carry no state
time today, so every live scorecard cell is unverified until a strict producer covers it.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping

VERSION = 1
MIN_BETS = 100
MIN_GAMES = 30
MIN_CLOSE_COVERAGE = 0.80
EXPIRY_HOURS = 72

PROVEN_BEATS = "PROVEN_BEATS"
PROVEN_LOSES = "PROVEN_LOSES"
PARITY = "PARITY"
UNPROVEN = "UNPROVEN"
INSUFFICIENT = "INSUFFICIENT"
STATUSES = (PROVEN_BEATS, PROVEN_LOSES, PARITY, UNPROVEN, INSUFFICIENT)


def _f(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def _ci(x: Any) -> tuple[float, float] | None:
    if isinstance(x, (list, tuple)) and len(x) == 2:
        lo, hi = _f(x[0]), _f(x[1])
        if lo is not None and hi is not None:
            return (lo, hi)
    return None


def metric(value: Any, ci: Any, **extra: Any) -> dict[str, Any] | None:
    v, c = _f(value), _ci(ci)
    if v is None and c is None:
        return None
    out: dict[str, Any] = {"value": v, "ci95": list(c) if c else None}
    out.update({k: val for k, val in extra.items() if val is not None})
    return out


def status_for(metrics: Mapping[str, Any], *, bets: int | None, games: int | None,
               family_pass: bool | None = None, lodo_stable: bool | None = None,
               conflict: bool = False) -> tuple[str, str]:
    """(status, basis). `family_pass` None = the source ran no family test (then PROVEN is not reachable)."""
    clv, roi, brier = metrics.get("clv_pct"), metrics.get("roi_pct"), metrics.get("brier_skill")
    if clv and _f(clv.get("coverage")) is not None and _f(clv.get("coverage")) < MIN_CLOSE_COVERAGE:
        clv = None
    lead_name, lead = next(((n, m) for n, m in (("clv", clv), ("roi", roi), ("brier", brier))
                            if m and _ci(m.get("ci95"))), (None, None))
    if lead is None:
        return INSUFFICIENT, "no metric with an interval"
    g = int(_f(lead.get("games")) or games or 0)  # each metric counts its own games (sim vs priced rows differ)
    if g < MIN_GAMES:
        return INSUFFICIENT, f"{lead_name}: {g} games < {MIN_GAMES}"
    lo, hi = _ci(lead["ci95"])  # type: ignore[misc]
    roi_ci = _ci(roi.get("ci95")) if roi else None
    clv_ci = _ci(clv.get("ci95")) if clv else None
    passed = family_pass is True and lodo_stable is not False
    # Losing: either money metric's upper bound below zero (the decision engine's drop rule).
    loses_by = [n for n, c in (("clv", clv_ci), ("roi", roi_ci)) if c and c[1] < 0]
    if lead_name == "brier" and hi < 0:
        loses_by.append("brier")
    if loses_by:
        return (PROVEN_LOSES if passed else UNPROVEN), f"{'+'.join(loses_by)} upper95 < 0" + ("" if passed else
                                                                                             ", family/LODO not passed")
    if bets is not None and int(bets) < MIN_BETS:
        return INSUFFICIENT, f"{lead_name}: {bets} bets < {MIN_BETS}"
    if lo > 0:
        if conflict:
            return UNPROVEN, f"{lead_name} lower95 > 0 but conflict"
        if roi_ci and roi_ci[1] <= 0:
            return UNPROVEN, f"{lead_name} lower95 > 0 but roi upper95 <= 0 (brake)"
        return (PROVEN_BEATS if passed else UNPROVEN), f"{lead_name} lower95 > 0" + ("" if passed else
                                                                                   ", family/LODO not passed")
    if lo <= 0 <= hi:
        return PARITY, f"{lead_name} CI spans 0"
    return UNPROVEN, f"{lead_name} short of a bar"


def _row(*, cell_key: str, rule: str, venue: str, window: str, bets: int | None, games: int | None,
         dates: Any, metrics: Mapping[str, Any], source: str, artifact: str, as_of: str | None,
         family_pass: bool | None = None, lodo_stable: bool | None = None, flags: Iterable[str] = (),
         source_verdict: Any = None, dims: Mapping[str, Any] | None = None, conflict: bool = False) -> dict[str, Any]:
    m = {k: v for k, v in metrics.items() if v}
    status, basis = status_for(m, bets=bets, games=games, family_pass=family_pass, lodo_stable=lodo_stable,
                               conflict=conflict)
    fl = sorted(set(flags) | ({"conflict"} if conflict else set()))
    return {"cell_key": cell_key, "rule": rule, "venue": venue, "window": window,
            "sample": {"bets": bets, "games": games, "dates": dates}, "metrics": m, "status": status,
            "status_basis": basis, "flags": fl, "source": {"system": source, "artifact": artifact, "as_of": as_of,
                                                            "verdict": source_verdict},
            **({"dims": dict(dims)} if dims else {})}


# ---- sources ----------------------------------------------------------------------------------------------------

def _key(sport: Any, market: Any, segment: Any, phase: Any) -> str:
    return "|".join(str(x or "").strip().lower() or "*" for x in (sport, market, segment or "full", phase))


def rows_from_scorecard(sc: Mapping[str, Any], calib: Mapping[str, Any] | None, artifact: str,
                        window: str = "28d") -> list[dict[str, Any]]:
    w = ((sc.get("windows") or {}).get(window) or {})
    as_of = sc.get("generated_at")
    kcells = ((calib or {}).get("cells") or {}) if isinstance(calib, Mapping) else {}
    price = {}
    for p in w.get("price_cells") or []:
        price[_key(p.get("sport"), p.get("market"), p.get("segment"), p.get("phase"))] = p
    one_sided = _one_sided_share(w.get("price_by_fair_method") or [])
    out = []
    seen = set()
    for c in w.get("cells") or []:
        key = _key(c.get("sport"), c.get("market"), c.get("segment"), c.get("phase"))
        seen.add(key)
        p = price.get(key)
        bd, ci = _f(c.get("brier_diff")), _ci(c.get("ci95"))
        mets: dict[str, Any] = {"brier_skill": metric(-bd if bd is not None else None,
                                                     [-ci[1], -ci[0]] if ci else None,
                                                     model=c.get("model_brier"), market=c.get("market_brier"),
                                                     games=c.get("games"))}
        flags = []
        if c.get("coverage_limited"):
            flags.append("coverage_limited")
        sim_v = c.get("verdict")
        price_v = None
        bets = None
        fam = sim_v in ("beats_market", "loses_to_market")
        lodo = c.get("lodo_stable")
        if p:
            price_v = p.get("verdict")
            mets["roi_pct"] = metric(_pct(p.get("realised_roi")), _pct_ci(p.get("roi_ci95")),
                                     games=p.get("games"))
            mets["ev_claimed_pct"] = metric(_pct(p.get("predicted_ev")), None)
            mets["ev_gap_pct"] = metric(_pct(p.get("ev_gap_per_game")), _pct_ci(p.get("ev_gap_ci95")))
            bets = _int(p.get("priced_rows"))
            if p.get("ev_overstated"):
                flags.append("overstated")
            # The price family (BH) decides the money side when it has a verdict.
            if price_v in ("edge_holds", "edge_fails"):
                fam, lodo = True, p.get("lodo_stable")
            elif price_v in ("unproven",):
                fam = False
        kc = kcells.get(key)
        if isinstance(kc, Mapping):
            mets["k"] = metric(kc.get("k"), None)
        # Without a price cell, the model side's own realised ROI (`roi_model_side`) is the money check: a Brier win
        # while betting the model's side loses beyond noise is a conflict (soccer player_shots pregame 12-09: Brier
        # skill +0.005, model-side ROI -22% [-38, -4]).
        side_roi = None if mets.get("roi_pct") else metric(_pct(c.get("roi_model_side")), _pct_ci(c.get("roi_ci95")),
                                                          games=c.get("roi_games"))
        conflict = _conflict(sim_v, mets.get("roi_pct") or side_roi)
        if side_roi and side_roi.get("value") is not None:
            mets["roi_model_side_pct"] = side_roi
        share = one_sided.get(key)
        if share is None and (str(c.get("sport") or "").lower(), str(c.get("market") or "").lower()) in ONE_SIDED_MARKETS:
            share = 1.0
        if share is not None and share >= ONE_SIDED_SHARE and not p:
            # The market baseline here is the one-sided de-vig, which leaves the long-shot margin in (real/fair
            # 0.5-0.9, findings_2026-12-08_onesided_fair_vs_outcomes.md; soccer 2026-12-07). Beating it on Brier is
            # not beating the market, so accuracy alone cannot make this cell PROVEN_BEATS.
            flags.append("one_sided_baseline")
            fam = False if sim_v == "beats_market" else fam
        out.append(_row(cell_key=key, rule="model", venue="consensus", window=window, bets=bets,
                        games=max(_int(c.get("games")) or 0, _int((p or {}).get("games")) or 0), dates=c.get("dates"), metrics=mets, source="scorecard",
                        artifact=artifact, as_of=as_of, family_pass=fam, lodo_stable=lodo, flags=flags,
                        source_verdict={"sim": sim_v, "price": price_v}, conflict=conflict))
    for key, p in price.items():  # price-only cells (one-sided markets with no Brier)
        if key in seen:
            continue
        mets = {"roi_pct": metric(_pct(p.get("realised_roi")), _pct_ci(p.get("roi_ci95")), games=p.get("games")),
                "ev_claimed_pct": metric(_pct(p.get("predicted_ev")), None),
                "ev_gap_pct": metric(_pct(p.get("ev_gap_per_game")), _pct_ci(p.get("ev_gap_ci95")))}
        pv = p.get("verdict")
        out.append(_row(cell_key=key, rule="model", venue="consensus", window=window,
                        bets=_int(p.get("priced_rows")), games=_int(p.get("games")), dates=p.get("dates"),
                        metrics=mets, source="scorecard", artifact=artifact, as_of=as_of,
                        family_pass=pv in ("edge_holds", "edge_fails"), lodo_stable=p.get("lodo_stable"),
                        flags=["overstated"] if p.get("ev_overstated") else [],
                        source_verdict={"sim": None, "price": pv}))
    return out


ONE_SIDED_SHARE = 0.5
# Markets whose pregame rows are priced almost only one-sided (`fm=book_margin_model`) in the opportunity population
# (inventory 11-09..12-08: soccer 429,009 of 429,162 pregame prop rows; NFL/NCAAF anytime TD, NBA double/triple
# double). The scorecard's `price_by_fair_method` lists a cell only once it has priced rows, so this backs it up.
ONE_SIDED_MARKETS = frozenset({
    ("soccer", "player_shots"), ("soccer", "player_shots_on_target"), ("soccer", "player_assists"),
    ("soccer", "player_goal_scorer_anytime"), ("soccer", "player_first_goal_scorer"),
    ("soccer", "player_last_goal_scorer"), ("nfl", "anytime td"), ("ncaaf", "anytime td"),
    ("nba", "player_double_double"), ("nba", "player_triple_double"),
})


def _one_sided_share(rows: Iterable[Mapping[str, Any]]) -> dict[str, float]:
    """Per cell key, the share of priced rows whose fair is the one-sided `book_margin_model`."""
    tot: dict[str, list[float]] = {}
    for r in rows:
        k = _key(r.get("sport"), r.get("market"), r.get("segment"), r.get("phase"))
        n = _f(r.get("priced_rows")) or 0.0
        t = tot.setdefault(k, [0.0, 0.0])
        t[0] += n
        if r.get("fair_method") == "book_margin_model":
            t[1] += n
    return {k: t[1] / t[0] for k, t in tot.items() if t[0] > 0}


def _conflict(sim_verdict: Any, roi: Mapping[str, Any] | None) -> bool:
    """The sim beats the market on accuracy while the realised return at the price is below zero beyond noise."""
    c = _ci((roi or {}).get("ci95"))
    return sim_verdict == "beats_market" and c is not None and c[1] < 0


def rows_from_registry(table: Mapping[Any, Mapping[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for k, e in table.items():
        if not (isinstance(k, tuple) and len(k) == 4 and isinstance(e, Mapping)):
            continue
        vc = e.get("verdict_class")
        status = {"beats_market": PROVEN_BEATS, "loses_to_market": PROVEN_LOSES, "parity": PARITY}.get(vc, UNPROVEN)
        loss = _f(e.get("established_loss_rel"))
        if loss is None:
            try:
                from syndicate.features.shared.measured_market_skill import established_loss_rel
                loss = established_loss_rel(e)
            except Exception:  # noqa: BLE001
                loss = None
        out.append({"stake_multiplier": stake_multiplier(loss),"cell_key": _key(*k), "rule": "registry", "venue": "consensus", "window": str(e.get("seasons")),
                    "sample": {"bets": None, "games": _int(e.get("sample_games")), "dates": None},
                    "metrics": {}, "status": status, "status_basis": "registry verdict_class (static table)",
                    "flags": ["static"], "source": {"system": "registry", "artifact": "measured_market_skill.py",
                                                     "as_of": None, "verdict": vc}})
    return out


# `measured_market_skill.skill_reliability`'s curve (SKILL_GAIN 5.0, SKILL_FLOOR 0.5): 1.0 unless a loss is
# ESTABLISHED by the CI, then 1 - 5 x the relative loss, floored at 0.5. Mirrored here so the shadow can say what the
# stake multiplier WOULD be if it read the shared grade; a test pins the two together.
# SHADOW rule (step 2, display only): the shared multiplier is the MINIMUM across sources (`shared_stake_multiplier`),
# so a PROVEN_LOSES anywhere brakes and the shared value can never exceed today's registry multiplier.
SKILL_GAIN = 5.0
SKILL_FLOOR = 0.5


def stake_multiplier(established_loss_rel: float | None) -> float:
    if established_loss_rel is None or established_loss_rel <= 0:
        return 1.0
    return round(max(SKILL_FLOOR, 1.0 - SKILL_GAIN * established_loss_rel), 4)


def shared_stake_multiplier(registry_row: Mapping[str, Any] | None, model_row: Mapping[str, Any] | None) -> float:
    """Min across sources: the registry's `stake_multiplier` (default 1.0) against the scorecard-implied one
    (`stake_multiplier(shared_loss_rel(row))` when the scorecard row is PROVEN_LOSES, else 1.0). An absent or
    INSUFFICIENT scorecard row keeps today's registry value (a thin window must not erase a measured loss; unknown
    must not default permissive). Never exceeds the registry's value."""
    today = _f((registry_row or {}).get("stake_multiplier"))
    today = 1.0 if today is None else today
    if not model_row or model_row.get("status") == INSUFFICIENT:
        return today
    implied = stake_multiplier(shared_loss_rel(model_row)) if model_row.get("status") == PROVEN_LOSES else 1.0
    return min(today, implied)


def shared_loss_rel(row: Mapping[str, Any]) -> float | None:
    """The relative loss the shared row's CI establishes: ROI upper bound below 0 (per unit staked), else the Brier
    skill's upper bound below 0 over the market's Brier -- the registry's own definition, on current data."""
    m = row.get("metrics") or {}
    roi = _ci((m.get("roi_pct") or {}).get("ci95"))
    if roi is not None:
        return round(max(0.0, -roi[1]) / 100.0, 5)
    b = m.get("brier_skill") or {}
    ci, mkt = _ci(b.get("ci95")), _f(b.get("market"))
    if ci is not None and mkt and mkt > 0:
        return round(max(0.0, -ci[1]) / mkt, 5)
    return None


_CELL_RE = re.compile(r"([a-z_]+)=([^|]+)")


def rows_from_tournament(sb: Mapping[str, Any], artifact: str) -> list[dict[str, Any]]:
    out = []
    as_of = sb.get("run_date")
    tracked = sb.get("tracked") or {}
    for t in (tracked.values() if isinstance(tracked, Mapping) else tracked):
        dims = dict(_CELL_RE.findall(str(t.get("cell") or "")))
        fwd = t.get("forward") or {}
        mean, se = _f(fwd.get("mean")), _f(fwd.get("se"))
        ci = [mean - 1.96 * se, mean + 1.96 * se] if mean is not None and se is not None else None
        st = t.get("status")
        rule = str(t.get("rule"))
        mets = {"clv_pct": metric(mean, ci, z=fwd.get("z"))}
        n, ev = _int(fwd.get("n")), _int(fwd.get("events"))
        row = _row(cell_key=_key(dims.get("sport"), dims.get("market"), dims.get("segment"), dims.get("phase")),
                   rule=f"tournament:{rule}", venue="placed_book" if rule.startswith("LIVE") else "paper",
                   window=f"forward_since:{t.get('survived_on')}", bets=n, games=ev, dates=None, metrics=mets,
                   source="tournament", artifact=artifact, as_of=as_of, family_pass=st == "CONFIRMED",
                   flags=["retired"] if st == "DROPPED" else [], source_verdict=f"{st} {t.get('direction')}",
                   dims={k: v for k, v in dims.items() if k not in ("sport", "phase")})
        out.append(row)
    return out


def rows_from_sheets(sc: Mapping[str, Any], artifact: str) -> list[dict[str, Any]]:
    """One row per section x sport x rules version at the sheet's best price (cheat sheets' answer 12-08)."""
    as_of = sc.get("generated_at")
    close = {(r.get("section"), r.get("sport"), r.get("rules")): r for r in sc.get("close_by_sport") or []}
    out = []
    for r in sc.get("by_sport") or []:
        c = close.get((r.get("section"), r.get("sport"), r.get("rules"))) or {}
        cov = _f(c.get("coverage_pct"))
        mets = {"roi_pct": metric(r.get("roi_pct"), r.get("roi_ci")),
                "excess_pts": metric(r.get("excess_pts"), r.get("excess_ci")),
                "clv_pct": metric(c.get("ev_close_pct"), c.get("ev_close_ci"),
                                  coverage=(cov / 100.0) if cov is not None else None, n=c.get("with_close"))}
        mets = {k: v for k, v in mets.items() if v}
        roi_ci, clv_ci = _ci((mets.get("roi_pct") or {}).get("ci95")), _ci((mets.get("clv_pct") or {}).get("ci95"))
        conflict = bool(roi_ci and clv_ci and ((clv_ci[0] > 0 and roi_ci[1] < 0) or (clv_ci[1] < 0 and roi_ci[0] > 0)))
        roi_v = _f((mets.get("roi_pct") or {}).get("value"))
        # Weaker than a conflict: the close is proven one way and the money's point estimate points the other way
        # (cheat sheets 12-08: NBA Value +3.45% CLV, ROI -1.4% on 798 bets). Shown, never a status change.
        diverge = bool(clv_ci and roi_v is not None and ((clv_ci[0] > 0 and roi_v < 0) or (clv_ci[1] < 0 and roi_v > 0)))
        # The sheets run no family test across sections; a CI excluding 0 on its own is UNPROVEN, not PROVEN.
        out.append(_row(cell_key=_key(r.get("sport"), "sheet", "full", "pregame"),
                        rule=f"sheet:{r.get('section')}@v{r.get('rules')}", venue="best_price", window="season",
                        bets=_int(r.get("n")), games=_int(r.get("games")), dates=r.get("dates"), metrics=mets,
                        source="sheets", artifact=artifact, as_of=as_of, family_pass=None,
                        source_verdict={"roi": r.get("verdict"), "close": c.get("verdict")}, conflict=conflict,
                        flags=["clv_roi_diverge"] if diverge and not conflict else []))
    return out


def rows_from_slip(record: Mapping[str, Any], artifact: str) -> list[dict[str, Any]]:
    # `bet_slip.summarize` writes each rule as roi_pct / roi_lo95 / roi_hi95 (already PERCENT) and clv_pct, and no
    # sport / market / phase: those come from the rule's own definition. Read as fractions under "roi" (the shape this
    # reader was first written against), the 12-10 row was ROI None with a CI of [-1525, +3742] on key "*|*|full|*"
    # (lane product-optimization-program, 2026-12-11). The old shape still reads as before.
    try:
        from syndicate.features.shared.bet_slip import RULES as _SLIP_RULES
        rule_defs = {r.id: r for r in _SLIP_RULES}
    except Exception:  # noqa: BLE001 - the grades still publish without the slip's definitions
        rule_defs = {}
    out = []
    for rid, rec in ((record or {}).get("rules") or {}).items():
        if not isinstance(rec, Mapping):
            continue
        if "roi_pct" in rec:
            ci = _ci([rec.get("roi_lo95"), rec.get("roi_hi95")])
            mets = {"roi_pct": metric(_f(rec.get("roi_pct")), list(ci) if ci else None, games=_int(rec.get("games")))}
            if _f(rec.get("clv_pct")) is not None:
                mets["clv_pct"] = metric(_f(rec.get("clv_pct")), None)
        else:
            mets = {"roi_pct": metric(_pct(rec.get("roi")), _pct_ci([rec.get("roi_lo95"), rec.get("roi_hi95")]))}
            clv = rec.get("clv")
            if isinstance(clv, Mapping):
                mets["clv_pct"] = metric(clv.get("mean"), clv.get("ci95"), coverage=clv.get("coverage"))
        grade_key = None
        try:
            from syndicate.features.shared.bet_slip import GRADE_KEYS as _SLIP_GRADE_KEYS
            grade_key = (_SLIP_GRADE_KEYS.get(str(rid)) or (None,))[0]
        except Exception:  # noqa: BLE001
            pass
        rd = rule_defs.get(str(rid))
        sport = rec.get("sport") or (rd.sport if rd else None)
        market = rec.get("market") or (rd.markets[0] if rd and len(rd.markets) == 1 else None)
        phase = rec.get("phase") or (rd.phase if rd else None)
        out.append(_row(cell_key=grade_key or _key(sport, market, None, phase),
                        rule=f"slip:{rid}", venue=str(rec.get("venue") or "slip_books"), window="forward",
                        bets=_int(rec.get("graded")), games=_int(rec.get("games")), dates=None, metrics=mets,
                        source="slip", artifact=artifact, as_of=record.get("generated_at"), family_pass=None))
    return out


def rows_from_rail_rules(strict: Mapping[str, Any] | None, artifact: str = "strict_live_cells") -> list[dict[str, Any]]:
    """One row per certified rail / Bet slip live rule, from the STRICT read itself (`strict_live_cells.rail_rules`).

    A rule is a sub-cell the per-cell grade cannot see (10+ points, a quote age, a sighting), and its registered bar
    (CI upper < 0, every LODO < 0, >= 60 games, >= 5 dates) is its family test, so `family_pass` is that pass. Brier
    model-minus-market is turned into a skill (positive = the sim beat the market) for `status_for`. Strict by
    construction: `apply_strict` leaves these rows alone (`rail:` rule)."""
    out = []
    for rid, ev in (((strict or {}).get("rail_rules") or {}) if isinstance(strict, Mapping) else {}).items():
        if not isinstance(ev, Mapping) or not ev.get("cell_key"):
            continue
        diff, ci = _f(ev.get("brier_diff")), _ci(ev.get("ci95"))
        skill = metric(-diff if diff is not None else None, [-ci[1], -ci[0]] if ci else None, games=_int(ev.get("games")))
        passed = ev.get("pass")
        out.append(_row(cell_key=str(ev["cell_key"]), rule=f"rail:{rid}", venue="consensus", window="strict",
                        bets=_int(ev.get("rows")), games=_int(ev.get("games")), dates=ev.get("dates"),
                        metrics={"brier_skill": skill}, source="strict_live", artifact=artifact,
                        as_of=ev.get("as_of"), family_pass=bool(passed) if passed is not None else None,
                        lodo_stable=(_f(ev.get("lodo")) is not None and _f(ev.get("lodo")) < 0),
                        flags=("strict_ok",) if passed else ()))
    return out


def _int(x: Any) -> int | None:
    v = _f(x)
    return int(v) if v is not None else None


def _pct(x: Any) -> float | None:
    v = _f(x)
    return round(v * 100.0, 3) if v is not None else None


def _pct_ci(x: Any) -> list[float] | None:
    c = _ci(x)
    return [round(c[0] * 100.0, 3), round(c[1] * 100.0, 3)] if c else None


# ---- rail tier today vs the shared status ------------------------------------------------------------------------

def rail_tier_today(source_verdict: Mapping[str, Any] | None, roi: Mapping[str, Any] | None) -> str:
    """The rail's rule as written in intelligence.html (12-04): green = beats_market OR edge_holds; yellow = parity or
    price return positive but unproven; red = anything else."""
    sv = source_verdict or {}
    if sv.get("sim") == "beats_market" or sv.get("price") == "edge_holds":
        return "green"
    if sv.get("sim") == "parity" or (sv.get("price") == "unproven" and (_f((roi or {}).get("value")) or 0) > 0):
        return "yellow"
    return "red"


RAIL_STABLE_DAYS = 7


def stable_rail_tier(today_tier: str, history: list[str | None], rail_today: str | None = None) -> tuple[str, int]:
    """Rail colour hysteresis. `today_tier` is the shared (unified) tier today; `history` is the same cell's shared
    tier on the previous daily files, newest first (None = missing day or cell, which breaks the run).

    Returns `(tier, run)`. `run` counts consecutive days, today included, the shared tier has held. `tier` is
    `today_tier` only when run >= RAIL_STABLE_DAYS (today plus the 6 previous files all agree); otherwise it is the
    colour to keep, `rail_today` when given, else `today_tier`."""
    run = 1
    for t in history or []:
        if t is None or t != today_tier:
            break
        run += 1
    if run >= RAIL_STABLE_DAYS:
        return today_tier, run
    return (today_tier if rail_today is None else rail_today), run


def unified_tier(row: Mapping[str, Any]) -> str:
    st = row.get("status")
    if st == PROVEN_BEATS:
        return "green"
    if st == PARITY or (st == UNPROVEN and (_f(((row.get("metrics") or {}).get("roi_pct") or {}).get("value")) or 0) > 0):
        return "yellow"
    return "red"


# Spread reads from `scripts/nhl_live_cell_grade.py` before this date scored H - A + L > 0 on an AWAY-frame line (the
# flipped outcome; fixed 2026-12-08, findings §22a). Strict evidence on a spreads cell must be dated on or after it.
SPREAD_GRADER_FIXED_ON = "2026-12-08"


def _evidence_void(cell_key: str, ev: Mapping[str, Any]) -> bool:
    market = cell_key.split("|")[1] if cell_key.count("|") >= 3 else ""
    return market.startswith("spreads") and str(ev.get("as_of") or "")[:10] < SPREAD_GRADER_FIXED_ON


def apply_strict(rows: list[dict[str, Any]], strict: Mapping[str, Any] | None) -> None:
    """Demote every LIVE PROVEN_BEATS that no passing strict read backs (in place)."""
    cells = ((strict or {}).get("cells") or {}) if isinstance(strict, Mapping) else {}
    for r in rows:
        if not str(r.get("cell_key", "")).endswith("|live") or str(r.get("rule", "")).startswith("rail:"):
            continue
        ev = cells.get(r["cell_key"])
        if isinstance(ev, Mapping) and _evidence_void(r["cell_key"], ev):
            r["flags"] = sorted(set(r["flags"]) | {"strict_evidence_void"})
            ev = None
        if isinstance(ev, Mapping):
            r["strict"] = {k: ev.get(k) for k in ("pass", "brier_diff", "ci95", "games", "as_of", "source")}
        if r.get("status") != PROVEN_BEATS:
            continue
        if isinstance(ev, Mapping) and ev.get("pass") is True:
            r["flags"] = sorted(set(r["flags"]) | {"strict_ok"})
            continue
        why = "strict_fails" if isinstance(ev, Mapping) else "strict_unverified"
        r["status"] = UNPROVEN
        r["status_basis"] = f"{r['status_basis']}; {why.replace('_', ' ')} (live needs the strict read)"
        r["flags"] = sorted(set(r["flags"]) | {why})


def disagreements(rows: list[dict[str, Any]], strict: Mapping[str, Any] | None = None,
                  tier_history: Mapping[str, list[str | None]] | None = None) -> dict[str, list[dict[str, Any]]]:
    """The shadow disagreement lists. `tier_history` maps cell_key to that cell's shared tier on the previous daily
    files, newest first (see `stable_rail_tier`). `rail_tier_changes` lists only cells whose STABLE shared tier (held
    RAIL_STABLE_DAYS days) differs from the rail's colour today; `rail_tier_pending` lists cells whose raw shared tier
    differs but is not yet stable. WITHOUT history (None) nothing is stable yet: `rail_tier_changes` is empty and
    every differing cell is pending.
    The stake section uses `shared_stake_multiplier` (min across sources, never above today's)."""
    model = {r["cell_key"]: r for r in rows if r["rule"] == "model"}
    reg = {r["cell_key"]: r for r in rows if r["rule"] == "registry"}
    game_markets = {"totals", "totals_alt", "spreads", "spreads_alt", "h2h", "h2h_3_way"}
    rail = []
    pending = []
    for k, r in sorted(model.items()):
        if k.split("|")[1] not in game_markets:  # the rail keeps only game lines
            continue
        today = rail_tier_today(r["source"].get("verdict"), r["metrics"].get("roi_pct"))
        shared = unified_tier(r)
        if today != shared:
            stable, run = stable_rail_tier(shared, list((tier_history or {}).get(k) or []), today)
            if tier_history is not None and stable != today:
                rail.append({"cell_key": k, "rail_today": today, "shared": stable, "status": r["status"],
                             "basis": r["status_basis"], "flags": r["flags"]})
            else:
                pending.append({"cell_key": k, "rail_today": today, "shared": shared, "days_stable": run,
                                "needed": RAIL_STABLE_DAYS})
    badge = []
    for k, r in sorted(model.items()):
        sport, market, segment, phase = k.split("|")
        if market in game_markets or phase not in ("live", "pregame"):
            continue
        ci = _ci((r["metrics"].get("roi_pct") or {}).get("ci95"))
        today = (r["source"].get("verdict") or {}).get("price") == "edge_holds" and bool(ci and ci[0] > 0)
        shared = r["status"] == PROVEN_BEATS
        if today != shared:
            badge.append({"cell_key": k, "badge_today": today, "shared": r["status"], "basis": r["status_basis"],
                          "games": r["sample"]["games"], "bets": r["sample"]["bets"]})
    direction = {PROVEN_BEATS: 1, PROVEN_LOSES: -1}
    registry = []
    for k, g in sorted(reg.items()):
        m = model.get(k)
        if not m:
            continue
        a, b = direction.get(g["status"], 0), direction.get(m["status"], 0)
        if a != b:
            registry.append({"cell_key": k, "registry": g["status"], "scorecard": m["status"],
                             "registry_games": g["sample"]["games"], "scorecard_games": m["sample"]["games"]})
    stake = []
    for k, g in sorted(reg.items()):
        m = model.get(k)
        if not m:
            continue
        today = g.get("stake_multiplier", 1.0)
        # INSUFFICIENT keeps today's multiplier: a thin 28-day window must not erase a season's measured loss
        # (unknown must not default permissive).
        if m["status"] == INSUFFICIENT:
            continue
        shared = shared_stake_multiplier(g, m)
        if abs(today - shared) >= 0.01:
            stake.append({"cell_key": k, "today": today, "shared": shared, "registry": g["status"],
                          "scorecard": m["status"], "scorecard_games": m["sample"]["games"]})
    conflicts = [{"cell_key": r["cell_key"], "rule": r["rule"], "status": r["status"], "basis": r["status_basis"],
                  "metrics": {k: (v or {}).get("value") for k, v in r["metrics"].items()}}
                 for r in rows if "conflict" in r.get("flags", [])]
    diverge = [{"cell_key": r["cell_key"], "rule": r["rule"], "bets": r["sample"]["bets"],
                "metrics": {k: (v or {}).get("value") for k, v in r["metrics"].items()}}
               for r in rows if "clv_roi_diverge" in r.get("flags", [])]
    overstated = [{"cell_key": r["cell_key"], "rule": r["rule"], "ev_claimed": (r["metrics"].get("ev_claimed_pct") or
                                                                                 {}).get("value"),
                   "roi": (r["metrics"].get("roi_pct") or {}).get("value")}
                  for r in rows if "overstated" in r.get("flags", [])]
    # Every LIVE cell the rail or the prop badge paints green today, against the strict read (scorecard cells), plus
    # the rail's own band rules (G1/G5..., `LIVE_RAIL_SIM_RULES`) which the strict evidence names by rule id.
    live_green = []
    for k, r in sorted(model.items()):
        if not k.endswith("|live"):
            continue
        v = r["source"].get("verdict") or {}
        if v.get("sim") == "beats_market" or v.get("price") == "edge_holds":
            ev = r.get("strict") or {}
            live_green.append({"cell_key": k, "green_by": "sim" if v.get("sim") == "beats_market" else "price",
                               "strict": ("pass" if ev.get("pass") is True else "fail" if ev.get("pass") is False
                                          else "unverified"), "strict_read": ev or None})
    for rid, ev in sorted((((strict or {}).get("rail_rules") or {}) if isinstance(strict, Mapping) else {}).items()):
        if isinstance(ev, Mapping) and _evidence_void(str(ev.get("cell_key") or ""), ev):
            ev = {"cell_key": ev.get("cell_key"), "void": "spread read predates the 2026-12-08 outcome fix"}
        if isinstance(ev, Mapping):
            live_green.append({"cell_key": ev.get("cell_key"), "green_by": f"rail_rule:{rid}",
                               "strict": "pass" if ev.get("pass") is True else "fail" if ev.get("pass") is False
                               else "unverified", "strict_read": dict(ev)})
    return {"rail_tier_changes": rail, "rail_tier_pending": pending, "prop_badge_changes": badge, "registry_vs_scorecard": registry,
            "conflicts": conflicts, "clv_roi_diverge": diverge, "overstated": overstated,
            "live_greens_vs_strict": live_green,
            "stake_multiplier_changes": stake}


def build(rows: list[dict[str, Any]], sources: Mapping[str, Any], now: datetime | None = None,
          strict: Mapping[str, Any] | None = None,
          tier_history: Mapping[str, list[str | None]] | None = None) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    apply_strict(rows, strict)
    counts: dict[str, dict[str, int]] = {}
    for r in rows:
        c = counts.setdefault(r["source"]["system"], {s: 0 for s in STATUSES})
        c[r["status"]] = c.get(r["status"], 0) + 1
    return {"version": VERSION, "mode": "shadow", "generated_at": now.isoformat(timespec="seconds"),
            "expires_at": (now + timedelta(hours=EXPIRY_HOURS)).isoformat(timespec="seconds"),
            "rule": {"min_bets": MIN_BETS, "min_games": MIN_GAMES, "min_close_coverage": MIN_CLOSE_COVERAGE,
                     "metric_order": ["clv", "roi", "brier"],
                     "live_requires_strict": True, "rail_stable_days": RAIL_STABLE_DAYS, "design": "unified_cell_grade_design"},
            "sources": dict(sources), "counts": counts, "disagreements": disagreements(rows, strict, tier_history), "rows": rows}


# ---- readers (Amyn 2026-12-08 "yes to both", docs/ai_context/unify_greens_design.md Part 2) -------------------------
#
# Every surface asks the shared grade through `grade_for`, never its own frozen proof text. A grade past `expires_at`
# reads as "no grade": the surface shows the cell as unproven and NEVER falls back to the frozen text.

READERS_ENV = "SYNDICATE_CELL_GRADE_READERS"
READER_SURFACES = ("bet_slip", "rail", "cheat_sheets", "decision_engine")
_LATEST_RELPATH = ("evaluation", "cell_grades", "cell_grades_latest.json")
_LATEST_CACHE: dict[str, Any] = {}
_STATUS_RANK = {PROVEN_LOSES: 0, UNPROVEN: 1, INSUFFICIENT: 2, PARITY: 3, PROVEN_BEATS: 4}


def reader_mode(surface: str, env: Mapping[str, str] | None = None) -> str:
    """`off` (absent), `shadow` or `on` for one surface, from e.g. "bet_slip=shadow,rail=on". An unrecognised value
    reads as `shadow`: a typo neither changes a surface nor silently skips the comparison."""
    raw = str((os.environ if env is None else env).get(READERS_ENV) or "")
    for part in raw.split(","):
        name, _, value = part.partition("=")
        if name.strip().lower() == surface:
            v = value.strip().lower()
            if v in ("", "off", "0", "false", "no"):
                return "off"
            return "on" if v in ("on", "1", "true", "yes") else "shadow"
    return "off"


def load_latest(now: datetime | None = None, path: Path | None = None) -> dict[str, Any] | None:
    """The newest published grade, or None when absent, unreadable or past `expires_at`. Cached by file mtime."""
    if path is None:
        from syndicate.features.shared.refresh_state_store import data_root

        path = Path(data_root()).joinpath(*_LATEST_RELPATH)
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    cached = _LATEST_CACHE.get(str(path))
    if cached is None or cached[0] != mtime:
        doc = load_json(path)
        cached = (mtime, doc if isinstance(doc, dict) else None)
        _LATEST_CACHE[str(path)] = cached
    doc = cached[1]
    if doc is None:
        return None
    try:
        expires = datetime.fromisoformat(str(doc.get("expires_at")).replace("Z", "+00:00"))
    except ValueError:
        return None
    if (now or datetime.now(timezone.utc)) >= expires:
        return None
    return doc


def reason_line(row: Mapping[str, Any]) -> str:
    """One plain line a surface shows beside the grade: status, its basis, the lead metric and sample, as of when."""
    words = {PROVEN_BEATS: "Proven to beat the market", PROVEN_LOSES: "Proven to lose", PARITY: "Even with the market",
             UNPROVEN: "Not proven", INSUFFICIENT: "Too few graded bets"}
    mets = row.get("metrics") or {}
    lead = next(((n, mets[k]) for n, k in (("CLV", "clv_pct"), ("ROI", "roi_pct"), ("Brier skill", "brier_skill"))
                 if isinstance(mets.get(k), Mapping) and isinstance(mets[k].get("value"), (int, float))), None)
    sample = row.get("sample") or {}
    bits = [words.get(str(row.get("status")), str(row.get("status")))]
    if lead:
        ci = _ci(lead[1].get("ci95"))
        bits.append(f"{lead[0]} {lead[1].get('value'):+.3g}" + (f" [{ci[0]:+.3g}, {ci[1]:+.3g}]" if ci else ""))
    if sample.get("games"):
        bits.append(f"{sample['games']} games")
    as_of = str((row.get("source") or {}).get("as_of") or "")[:10]
    return ", ".join(bits) + (f" (graded {as_of})" if as_of else "")


_DECIDED = (PROVEN_BEATS, PARITY, PROVEN_LOSES)


def _static_rows_yield(rows: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """How an undated static row (the registry table, flag `static`) takes part in the most-cautious merge.

    1. It meets the same floor as every dated row: under MIN_GAMES games it reads INSUFFICIENT, so a 15-game study
       never vetoes anything.
    2. A dated row that reached a decided status on current data (PROVEN_BEATS, PARITY or PROVEN_LOSES) supersedes
       it (but see 3). A dated row that is merely UNPROVEN or INSUFFICIENT does not: a thin fresh record cannot re-arm a cell a
       large study says loses.
    Decided 2026-12-08 (evaluation owner, for the decision engine's reader, PR 227)."""
    out: list[Mapping[str, Any]] = []
    for r in rows:
        if "static" in (r.get("flags") or []) and (_int((r.get("sample") or {}).get("games")) or 0) < MIN_GAMES                 and r.get("status") in _DECIDED:
            r = {**r, "status": INSUFFICIENT,
                 "status_basis": f"{r.get('status_basis')}; {(r.get('sample') or {}).get('games')} games < {MIN_GAMES}"}
        out.append(r)
    static_decided = [r for r in out if "static" in (r.get("flags") or []) and r.get("status") in _DECIDED]
    if static_decided and any("static" not in (r.get("flags") or []) and r.get("status") in _DECIDED for r in out):
        out = [r for r in out if "static" not in (r.get("flags") or [])]
        # 3. Lifting a static grade to PROVEN_BEATS takes PRICE evidence (a ROI or CLV row); accuracy alone (a Brier
        #    win against a price with no realised return) lifts it only as far as PARITY.
        if not any(r.get("status") == PROVEN_BEATS and _price_evidence(r) for r in out):
            out = [{**r, "status": PARITY, "status_basis": f"{r.get('status_basis')}; capped at PARITY over the "
                    f"static {static_decided[0].get('status')} (no price evidence)"}
                   if r.get("status") == PROVEN_BEATS else r for r in out]
    return out


def _price_evidence(row: Mapping[str, Any]) -> bool:
    m = row.get("metrics") or {}
    return bool(m.get("roi_pct") or m.get("clv_pct"))


# ONE CELL, ONE KEY (lane product-optimization-program, 2026-12-11; found checking board PR 278's keys). The sources
# spell the same market differently: the scorecard writes NFL/NCAAF props with spaces ("passing yards"), the static
# registry with underscores ("passing_yards"); NHL props reach the scorecard both as the model's code ("goals") and as
# the OddsAPI key ("player_goals"). Matched by raw string, a reader of "nfl|passing yards|full|pregame" never saw the
# registry's PROVEN_LOSES row, and the most-cautious merge could not see across them. `canonical_cell_key` is the
# comparison form only: rows keep the key they were written with.
_CANON_STRIP_PLAYER_PREFIX = frozenset({"nhl"})


def canonical_cell_key(cell_key: Any) -> str:
    parts = str(cell_key or "").strip().lower().split("|")
    if len(parts) >= 2:
        market = "_".join(parts[1].split())
        if parts[0] in _CANON_STRIP_PLAYER_PREFIX and market.startswith("player_"):
            market = market[len("player_"):]
        parts[1] = market
    return "|".join(parts)


def grade_for(cell_key: str, rule: str | None = None, *, dims: Mapping[str, Any] | None = None,
              doc: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
    """The shared grade for one cell, or None when there is no current grade for it.

    With `rule` (e.g. "rail:G1_ncaab_totals_first", "sheet:value@v9"), that rule's row; a `rule` ending in "@" takes
    the highest version of that rule family. Without, every row of the cell, and the MOST CAUTIOUS status wins
    (PROVEN_LOSES over everything; PROVEN_BEATS only when nothing disagrees). `dims` must match a row's own dims."""
    doc = doc if doc is not None else load_latest()
    if not doc:
        return None
    want = canonical_cell_key(cell_key)
    rows = [r for r in doc.get("rows") or [] if canonical_cell_key(r.get("cell_key")) == want
            and (dims is None or (r.get("dims") or {}) == dict(dims))]
    if rule is not None:
        if rule.endswith("@"):
            fam = [r for r in rows if str(r.get("rule", "")).startswith(rule)]

            def _ver(r: Mapping[str, Any]) -> int:
                try:
                    return int(str(r.get("rule", "")).rsplit("@v", 1)[1])
                except (IndexError, ValueError):
                    return -1
            rows = sorted(fam, key=_ver)[-1:]
        else:
            rows = [r for r in rows if r.get("rule") == rule]
    if not rows:
        return None
    rows = _static_rows_yield(rows)
    # An INSUFFICIENT row carries no verdict, so it does not out-vote a decided one (2026-12-11, with the key
    # canonicalisation above: NHL "points" PARITY on 200 games read INSUFFICIENT once a thin "player_points" row of
    # the same stat joined it). It still stands when nothing is decided.
    if any(str(r.get("status")) in _DECIDED for r in rows):
        rows = [r for r in rows if str(r.get("status")) != INSUFFICIENT] or rows
    row = min(rows, key=lambda r: _STATUS_RANK.get(str(r.get("status")), 1))
    return {"cell_key": cell_key, "rule": row.get("rule"), "status": row.get("status"),
            "basis": row.get("status_basis"), "flags": row.get("flags") or [], "line": reason_line(row),
            "graded_at": doc.get("generated_at"), "rows": len(rows)}


def load_json(path: Path) -> Any:
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return None
