"""NBA live spreads and totals priced from ONE projected margin / total per game (lane nba-live-projection, 2026-12-04).

WHY. User 2026-12-04: "Accurate projections that create the lean to a side or over/under." A read of every priced NBA
live state 11-17..12-02 (263k sampled states, 117 games, ESPN finals; `.syndicate/findings_2026-12-04_nba_live_projection.md`)
found the served live probability worse than the book's no-vig fair in almost every cell, for three reasons:

  1. The #780 prob scale k (`live_gameline_join.full_game_prob_scale`) shrinks a probability toward 50%. It was fitted on
     MAIN lines, where the fair sits near 50%. On ALT lines it turns a 10% longshot into ~24-28% and manufactures an
     edge on the long side: served log loss minus fair +0.10..+0.18 on alt rows, the unscaled sim only +0.01..+0.03.
  2. The sim projects 4-7% more REMAINING points than games score (after #834's total anchor), so totals lean over.
  3. The sim's own mean carries little information beyond the market before the fourth quarter: the slope of
     (final - line) on (sim mean - line) is ~0 before 70% of regulation.

THE RULE. Per game and family (margin, total):
    market mean  m = main line + sd(t) * Phi^-1(fair over/home-cover at the main line)
    projection  mu = m + w(family, phase) * (sim mean - m)
    P(over / home covers line L) = 1 - Phi((L - mu) / sd(t))
for EVERY line of that family, main and alt, so the alt ladder is one consistent distribution instead of each rung
tempered toward 50% on its own. `sd(t)` is the measured sd of (final - main line) by twelfth of regulation; `w` is the
fitted weight on the sim's disagreement. Both tables were fitted on 11-17..11-26 and scored on 11-27..12-02 (log loss
minus fair: alts from +0.10 to -0.01..-0.08; mains at or better than fair in every phase).

WHERE w IS 0 THE PROJECTION IS THE MARKET'S OWN NUMBER, so a gap at that line is the alt ladder disagreeing with the
main line, not the sim. That is not a model lean, so the row is withheld by name (`REASON_MARKET_ONLY`) and the rail
shows nothing there. Totals before the last 10% of regulation are such cells today, by measurement.

SWITCH. `SYNDICATE_NBA_LIVE_PROJECTION`: absent / anything else = OFF (the join is byte-identical to before), `on` = the
rule above replaces the NBA full-game spreads/totals probability. A betting change: loads only in a betting-change
window on the user's yes.
"""
from __future__ import annotations

import math
import os
from statistics import NormalDist
from typing import Any, Mapping, Optional

ENV = "SYNDICATE_NBA_LIVE_PROJECTION"
REASON_MARKET_ONLY = "nba_projection_market_only"
# live_gameline_join.REASON_NOT_PRICEABLE, repeated (that module imports this one); a test pins the two equal.
REASON_NOT_PRICEABLE = "prob_interval_swamps_edge"
FIT_STAMP = "nba-live-projection fit 2026-11-17..11-26, test 11-27..12-02"

_N = NormalDist()
_PERIODS, _PERIOD_SECONDS = 4, 720.0

# sd of (final - main line) by twelfth of regulation elapsed, points (fit dates only).
SD_TABLE: dict[str, tuple[float, ...]] = {
    "margin": (11.8, 11.9, 11.4, 11.4, 10.3, 10.6, 9.5, 8.8, 9.0, 7.4, 5.2, 3.2),
    "total": (18.3, 17.1, 16.5, 16.3, 14.7, 12.9, 12.3, 11.2, 9.8, 9.3, 8.8, 5.9),
}
# Weight on the sim's disagreement with the market mean, by phase of regulation elapsed (<.35, <.70, <.90, rest).
W_TABLE: dict[str, tuple[float, float, float, float]] = {
    "margin": (0.05, 0.25, 0.20, 0.30),
    "total": (0.0, 0.0, 0.0, 0.20),
}
_PHASE_EDGES = (0.35, 0.70, 0.90)

MAIN_MARKETS = {"spreads": "margin", "totals": "total"}
_FAMILY = {"spreads": "margin", "spreads_alt": "margin", "alternate_spreads": "margin",
           "totals": "total", "totals_alt": "total", "alternate_totals": "total"}


def enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    raw = str((env if env is not None else os.environ).get(ENV, "") or "").strip().lower()
    return raw == "on"


def family_of(market: Any) -> Optional[str]:
    return _FAMILY.get(str(market or "").strip().lower())


def _num(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def progress(period: Any, clock_seconds_left: Any) -> Optional[float]:
    """Share of regulation elapsed, from the re-sim's period and clock; None in overtime or without a state."""
    p, c = _num(period), _num(clock_seconds_left)
    if p is None or c is None or p < 1 or p > _PERIODS:
        return None
    elapsed = (p - 1) * _PERIOD_SECONDS + max(0.0, _PERIOD_SECONDS - c)
    return max(0.0, min(1.0, elapsed / (_PERIODS * _PERIOD_SECONDS)))


def sd_for(family: str, prog: float) -> float:
    table = SD_TABLE[family]
    return table[min(int(prog * len(table)), len(table) - 1)]


def weight_for(family: str, prog: float) -> float:
    idx = sum(1 for edge in _PHASE_EDGES if prog >= edge)
    return W_TABLE[family][idx]


def project(family: str, *, main_line: Any, main_fair: Any, sim_mean: Any, prog: Any) -> Optional[dict[str, float]]:
    """The projected mean and width for one game and family, or None when an input is missing."""
    if family not in SD_TABLE:
        return None
    line, fair, mean, t = _num(main_line), _num(main_fair), _num(sim_mean), _num(prog)
    if line is None or fair is None or mean is None or t is None or not (0.0 < fair < 1.0):
        return None
    sd = sd_for(family, t)
    market_mean = line + sd * _N.inv_cdf(fair)
    w = weight_for(family, t)
    return {"mu": market_mean + w * (mean - market_mean), "sd": sd, "w": w,
            "market_mean": market_mean, "sim_mean": mean, "progress": t}


def prob_over(line: Any, proj: Mapping[str, float]) -> Optional[float]:
    """P(total > line) or P(home margin > line), the ledger's frame for both."""
    value = _num(line)
    if value is None:
        return None
    return 1.0 - _N.cdf((value - proj["mu"]) / proj["sd"])


def main_lines_from_grid(grid: Any, team_key: Any) -> dict[tuple[Any, str], tuple[float, float]]:
    """(team key, family) -> (main line, fair over/home-cover) from the grid's live full-game main rows."""
    out: dict[tuple[Any, str], tuple[float, float]] = {}
    if not isinstance(grid, (list, tuple)):
        return out
    for row in grid:
        if not isinstance(row, Mapping) or str(row.get("kind") or "") != "game":
            continue
        family = MAIN_MARKETS.get(str(row.get("market") or "").strip().lower())
        if family is None or str(row.get("segment") or "").strip().lower() not in {"full", "full_game", "game"}:
            continue
        proj = row.get("projection") if isinstance(row.get("projection"), Mapping) else {}
        line, fair = _num(row.get("line")), _num(proj.get("market_fair_prob_over"))
        if line is None or fair is None or not (0.0 < fair < 1.0):
            continue
        out.setdefault((team_key(row), family), (line, fair))
    return out


def apply(verdict: Mapping[str, Any], *, market: Any, line: Any, hit: Mapping[str, Any],
          main: Optional[tuple[float, float]], sigma: float) -> dict[str, Any]:
    """The verdict with its probability replaced by the projection's. Unchanged (stamped with why) when an input is
    missing, so a game without a main line or a state keeps exactly the engine's number."""
    out = dict(verdict)
    family = family_of(market)
    if family is None:
        return out
    # Only a row the engine PRICED (or withheld for precision alone) is re-priced; every other refusal -- no market
    # price, no distribution, a stale quote -- stands exactly as the engine named it.
    if out.get("model_prob") is None or out.get("withheld_reason") not in (None, REASON_NOT_PRICEABLE):
        return out
    if main is None:
        out["nba_projection"] = {"applied": False, "why": "no_main_line"}
        return out
    sim_mean = hit.get("total_mean") if family == "total" else hit.get("home_margin")
    proj = project(family, main_line=main[0], main_fair=main[1], sim_mean=sim_mean,
                   prog=progress(hit.get("state_period"), hit.get("state_clock_seconds")))
    p = None if proj is None else prob_over(line, proj)
    market_p = _num(out.get("market_prob"))
    if p is None or market_p is None:
        out["nba_projection"] = {"applied": False, "why": "no_state_or_mean" if proj is None else "no_line_or_market"}
        return out
    stamp = {"applied": True, "fit": FIT_STAMP, **{k: round(v, 4) for k, v in proj.items()}}
    out["nba_projection"] = stamp
    out["model_prob_engine"] = out.get("model_prob")
    out["model_prob"] = p
    edge = (p - market_p) * 100.0
    out["edge_pp"] = round(edge, 2)
    # The sim's noise reaches the projection only through w; the precision gate judges the edge against that share.
    engine_se = _num(out.get("prob_std_err"))
    se = None if engine_se is None else proj["w"] * engine_se
    out["prob_std_err"] = se
    if proj["w"] <= 0.0:
        out["priceable"] = False
        out["withheld_reason"] = REASON_MARKET_ONLY
        return out
    if se is not None and abs(edge) < float(sigma) * se * 100.0:
        out["priceable"] = False
        out["withheld_reason"] = REASON_NOT_PRICEABLE
        return out
    out["priceable"] = True
    out["withheld_reason"] = None
    return out
