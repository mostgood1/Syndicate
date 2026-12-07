"""Fast period-lambda Poisson game-market simulator (Syndicate-owned ``hockeysim``).

Absorbed verbatim from the user's ``nhl_betting`` engine (``models/simulator.py``). This is the
FAST game-market path (win / total / puckline probabilities from per-period expected goals), run
at high sim counts (~20k) — distinct from the detailed boxscore event engine in ``engine.py``
that powers player props. The adapter (``adapters.py``) uses this for ``predictions_*`` game
markets and the event engine for ``props_*``.

NOTE: this module defines its own ``SimConfig`` (Monte-Carlo controls: n_sims, overdispersion,
shared pace, empty-net) which is DISTINCT from ``engine.SimConfig`` (the boxscore calibration
profile). Import it qualified — e.g. ``from .game_market_sim import SimConfig as GameMarketSimConfig``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np


@dataclass
class SimConfig:
    n_sims: int = 20000
    max_goals_period: int = 10  # cap for safety when using matrix methods
    random_state: Optional[int] = 42
    # Overdispersion control (Gamma-Poisson mixture). When set, simulates
    # Negative Binomial-like goals by sampling team-specific lambda from Gamma(k, scale=mean/k).
    # Larger k -> lower dispersion; k=None or k<=0 -> standard Poisson.
    overdispersion_k: Optional[float] = None
    # Shared pace correlation: when set (>0), apply a game-level Gamma(shared_k, scale=1/shared_k)
    # multiplier (mean=1) to both team lambdas to induce positive correlation in scoring.
    shared_k: Optional[float] = None
    # Empty-net behavior: probability that a team leading by exactly 1 goal scores an additional
    # late empty-net goal, converting a 1-goal win into 2+. Applied post-simulation.
    empty_net_p: Optional[float] = None
    # Optional scaling to allow a smaller empty-net probability when leading by 2.
    # If set (>0), apply empty_net_p * empty_net_two_goal_scale when diff==2.
    empty_net_two_goal_scale: Optional[float] = None
    # --- full-game settlement + tie mass (lane `nhl-game-lines-model`, 2026-10-03). Defaults reproduce
    # the legacy behaviour exactly (asserted seed-for-seed in tests/test_nhl_game_market_calibration.py).
    # Regulation ties re-weighted by (1 + tie_weight): independent per-period Poisson under-produces them
    # (measured 2025-26: 0.160 modelled vs 0.2465 actual). 0 = no re-weighting.
    tie_weight: float = 0.0
    # True: a regulation tie goes to OT/SO -- home wins it w.p. ot_home_win_prob, and the SETTLED total
    # gets +1 (the OT goal or the shootout credit), as books settle NHL totals. False: legacy -- ties split
    # 50/50 for the moneyline and totals priced on regulation goals.
    full_game_settlement: bool = False
    ot_home_win_prob: float = 0.5
    # --- any-line pricing (todo #751, lane nhl-any-line-pricing, 2026-12-02). True adds the SETTLED
    # total and margin distributions this run already drew (`settled_total_pmf`, `settled_margin_pmf`,
    # {goals: weighted probability}) to the CALIBRATED path's output, so a total or puck line at ANY
    # number can be priced from the same draws as the anchored one. Additive only: no other key and no
    # RNG draw changes. Ignored on the legacy path, which has no settled-total semantics.
    emit_pmfs: bool = False
    # --- period lines (lane `nhl-period-lines`, 2026-12-04). True adds `period_pmfs`: for each of P1-P3,
    # that period's total-goals and home-margin distributions, {goals: weighted probability}, read off the
    # SAME draws (no RNG draw added, no other key changes). A period settles on its own goals, so there is
    # no OT step; a late empty-net goal is a P3 goal. Weights are the run's tie weights, so each period is a
    # marginal of the same served joint draw. Ignored on the legacy path, like `emit_pmfs`.
    emit_period_pmfs: bool = False
    # --- team totals (lane `nhl-period-lines`, 2026-12-06; venues list 172 NHL team totals a night). True adds
    # `team_goal_pmfs`: {"home": pmf, "away": pmf, "reg": {"home", "tie", "away"}}. Each club's SETTLED goals off the
    # SAME draws: a regulation tie credits the OT / shootout goal to home w.p. ot_home_win_prob, as the official final
    # score does, and "reg" is the regulation three-way. No RNG draw added, no other key changes. Calibrated path only.
    emit_team_pmfs: bool = False


def _rng(seed: Optional[int]) -> np.random.Generator:
    if seed is None:
        return np.random.default_rng()
    # Use PCG64 for speed and reproducibility
    return np.random.default_rng(seed)


def derive_team_lambdas(total_mean: float, diff_mean: float) -> Tuple[float, float]:
    """Derive team goal means (per game) from total and differential.

    lambda_home = (total_mean + diff_mean) / 2
    lambda_away = (total_mean - diff_mean) / 2
    Clamps to [0.05, 8.0] to avoid extreme/unphysical values.
    """
    lh = float((total_mean + diff_mean) * 0.5)
    la = float((total_mean - diff_mean) * 0.5)
    lh = max(0.05, min(8.0, lh))
    la = max(0.05, min(8.0, la))
    return lh, la


def simulate_from_period_lambdas(
    home_periods: List[float],
    away_periods: List[float],
    total_line: Optional[float] = None,
    puck_line: float = -1.5,
    cfg: SimConfig = SimConfig(),
) -> Dict[str, float]:
    """Monte Carlo simulate outcomes from per-period expected goals for each team.

    Args:
        home_periods: [P1, P2, P3] expected home goals
        away_periods: [P1, P2, P3] expected away goals
        total_line: Optional totals line (e.g., 6.0) for over/under
        puck_line: Spread for home side (typically -1.5)
        cfg: Simulation config

    Returns:
        Probabilities dict including home_ml, away_ml, over, under,
        and puckline cover for home -1.5 / away +1.5.
    """
    g = _rng(cfg.random_state)
    n = int(cfg.n_sims)

    # Sample goals per period as independent Poisson
    hp = np.array(home_periods, dtype=np.float64)
    ap = np.array(away_periods, dtype=np.float64)
    hp = np.maximum(hp, 0.0)
    ap = np.maximum(ap, 0.0)

    # Draw goals per period; optionally apply shared pace (correlation) and overdispersion
    # Shared multiplier per simulation (mean=1) induces positive correlation in team scoring.
    if cfg.shared_k is not None and float(cfg.shared_k) > 0.0:
        shared = g.gamma(shape=float(cfg.shared_k), scale=1.0 / float(cfg.shared_k), size=n)
    else:
        shared = np.ones(n, dtype=np.float64)

    if cfg.overdispersion_k is not None and float(cfg.overdispersion_k) > 0.0:
        k = float(cfg.overdispersion_k)
        h_samples = np.empty((n, 3), dtype=np.int64)
        a_samples = np.empty((n, 3), dtype=np.int64)
        for i in range(3):
            lam_h = max(0.0, float(hp[i])) * shared
            lam_a = max(0.0, float(ap[i])) * shared
            # Vectorized Gamma-Poisson mixture; zeros where lambda <= 0
            gamma_h = g.gamma(shape=k, scale=np.clip(lam_h, 0.0, None) / k, size=n)
            h_samples[:, i] = g.poisson(lam=np.clip(gamma_h, 0.0, None))
            gamma_a = g.gamma(shape=k, scale=np.clip(lam_a, 0.0, None) / k, size=n)
            a_samples[:, i] = g.poisson(lam=np.clip(gamma_a, 0.0, None))
    else:
        # Standard Poisson per period with optional shared multiplier
        h_samples = np.column_stack([
            g.poisson(lam=np.clip(max(0.0, float(hp[i])) * shared, 0.0, None), size=n) for i in range(3)
        ])
        a_samples = np.column_stack([
            g.poisson(lam=np.clip(max(0.0, float(ap[i])) * shared, 0.0, None), size=n) for i in range(3)
        ])

    home_goals = h_samples.sum(axis=1)
    away_goals = a_samples.sum(axis=1)
    # Optional empty-net adjustment: if leading by exactly 1, add 1 goal with probability empty_net_p
    try:
        if cfg.empty_net_p is not None and float(cfg.empty_net_p) > 0.0:
            p_en = float(cfg.empty_net_p)
            # Home leads by 1
            mask_h = (home_goals - away_goals) == 1
            if np.any(mask_h):
                add_h = g.binomial(n=1, p=p_en, size=int(mask_h.sum()))
                idx_h = np.where(mask_h)[0]
                home_goals[idx_h] += add_h
            # Away leads by 1
            mask_a = (away_goals - home_goals) == 1
            if np.any(mask_a):
                add_a = g.binomial(n=1, p=p_en, size=int(mask_a.sum()))
                idx_a = np.where(mask_a)[0]
                away_goals[idx_a] += add_a
            # Optional: chance of a second empty-net goal when leading by 2
            if cfg.empty_net_two_goal_scale is not None and float(cfg.empty_net_two_goal_scale) > 0.0:
                p_en2 = float(p_en * float(cfg.empty_net_two_goal_scale))
                mask_h2 = (home_goals - away_goals) == 2
                if np.any(mask_h2) and p_en2 > 0.0:
                    add_h2 = g.binomial(n=1, p=p_en2, size=int(mask_h2.sum()))
                    idx_h2 = np.where(mask_h2)[0]
                    home_goals[idx_h2] += add_h2
                mask_a2 = (away_goals - home_goals) == 2
                if np.any(mask_a2) and p_en2 > 0.0:
                    add_a2 = g.binomial(n=1, p=p_en2, size=int(mask_a2.sum()))
                    idx_a2 = np.where(mask_a2)[0]
                    away_goals[idx_a2] += add_a2
    except Exception:
        pass
    diff = home_goals - away_goals
    total = home_goals + away_goals

    calibrated = float(cfg.tie_weight or 0.0) > 0.0 or bool(cfg.full_game_settlement)
    if not calibrated:
        # LEGACY path, byte-for-byte: moneyline assigns half of draws to each side (OT/SO resolution
        # proxy); totals on regulation goals.
        wins_h = (diff > 0).sum()
        wins_a = (diff < 0).sum()
        draws = (diff == 0).sum()
        p_home_ml = (wins_h + 0.5 * draws) / n
        p_away_ml = (wins_a + 0.5 * draws) / n
        if total_line is not None:
            tl = float(total_line)
            over = (total > tl).sum() / n
            under = (total < tl).sum() / n
        else:
            over = np.nan
            under = np.nan
        # Puck line: home -1.5 cover probability. For a half-line, strict inequality is correct.
        ph_pl = (diff > abs(puck_line)).sum() / n
        pa_pl = 1.0 - ph_pl
        return {
            "home_ml": float(p_home_ml),
            "away_ml": float(p_away_ml),
            "over": float(over),
            "under": float(under),
            "home_puckline_-1.5": float(ph_pl),
            "away_puckline_+1.5": float(pa_pl),
        }

    # CALIBRATED path: tie re-weighting + full-game settlement. Every probability is a weighted mean.
    tie = diff == 0
    w = np.where(tie, 1.0 + float(cfg.tie_weight or 0.0), 1.0)
    W = float(w.sum())

    def _m(mask) -> float:
        return float((w * mask).sum() / W)

    q = float(cfg.ot_home_win_prob) if cfg.full_game_settlement else 0.5
    p_tie = _m(tie)
    p_home_ml = _m(diff > 0) + q * p_tie
    p_away_ml = _m(diff < 0) + (1.0 - q) * p_tie
    # settled total: an OT goal or the shootout credit adds exactly one goal to a regulation tie
    settled = total + (tie.astype(np.int64) if cfg.full_game_settlement else 0)
    out = {
        "home_ml": p_home_ml,
        "away_ml": p_away_ml,
        # an OT/SO win is by exactly one goal, so the regulation margin settles the puck line
        "home_puckline_-1.5": _m(diff > abs(puck_line)),
        "away_puckline_+1.5": 1.0 - _m(diff > abs(puck_line)),
        "p_reg_home": _m(diff > 0),
        "p_reg_tie": p_tie,
        "p_reg_away": _m(diff < 0),
        "expected_home_goals": float((w * (home_goals + (tie * q if cfg.full_game_settlement else 0))).sum() / W),
        "expected_away_goals": float((w * (away_goals + (tie * (1.0 - q) if cfg.full_game_settlement else 0))).sum() / W),
    }
    if total_line is not None:
        tl = float(total_line)
        out["over"] = _m(settled > tl)
        out["under"] = _m(settled < tl)
        out["push"] = _m(settled == tl)
    else:
        out["over"] = np.nan
        out["under"] = np.nan
    if cfg.emit_pmfs:
        # The settled margin: a regulation tie is decided by one goal in OT/SO, home w.p. q. So
        # P(margin > L) at any half line equals what the puck line above computes from `diff`, and
        # the moneyline equals P(margin > 0).
        out["settled_total_pmf"] = _weighted_pmf(settled, w, W)
        margin_pmf = _weighted_pmf(diff[~tie], w[~tie], W)
        if p_tie > 0.0:
            margin_pmf[1] = margin_pmf.get(1, 0.0) + q * p_tie
            margin_pmf[-1] = margin_pmf.get(-1, 0.0) + (1.0 - q) * p_tie
        out["settled_margin_pmf"] = dict(sorted(margin_pmf.items()))
    if cfg.emit_period_pmfs:
        out["period_pmfs"] = _period_pmfs(h_samples, a_samples, home_goals, away_goals, w, W)
    if cfg.emit_team_pmfs:
        out["team_goal_pmfs"] = _team_goal_pmfs(home_goals, away_goals, tie, w, W,
                                                q if cfg.full_game_settlement else None, out)
    return out


def _team_goal_pmfs(home_goals, away_goals, tie, w, W: float, q, out) -> Dict[str, Dict]:
    """Each club's settled goals pmf plus the regulation three-way, from the served draws.

    `q` None (no full-game settlement) leaves a regulation tie's goals as drawn: no OT goal is credited.
    """
    hg = np.asarray(home_goals, dtype=np.int64)
    ag = np.asarray(away_goals, dtype=np.int64)
    w = np.asarray(w, dtype=np.float64)

    def club(goals, win_q):
        pmf = _weighted_pmf(goals[~tie], w[~tie], W)
        if tie.any():
            parts = ([(goals[tie], w[tie])] if win_q is None
                     else [(goals[tie] + 1, w[tie] * win_q), (goals[tie], w[tie] * (1.0 - win_q))])
            for values, weights in parts:
                for k, v in _weighted_pmf(values, weights, W).items():
                    pmf[k] = pmf.get(k, 0.0) + v
        return dict(sorted(pmf.items()))

    return {
        "home": club(hg, q),
        "away": club(ag, None if q is None else 1.0 - q),
        "reg": {"home": float(out["p_reg_home"]), "tie": float(out["p_reg_tie"]), "away": float(out["p_reg_away"])},
    }


def _period_pmfs(h_samples, a_samples, home_goals, away_goals, w, W: float) -> Dict[str, Dict[str, Dict[int, float]]]:
    """{"p1": {"total": pmf, "margin": pmf}, ...} from the per-period draws.

    The empty-net goals the full game added after the draw (`home_goals - row sum`) belong to P3.
    """
    h = np.array(h_samples, dtype=np.int64, copy=True)
    a = np.array(a_samples, dtype=np.int64, copy=True)
    h[:, 2] += np.asarray(home_goals, dtype=np.int64) - h.sum(axis=1)
    a[:, 2] += np.asarray(away_goals, dtype=np.int64) - a.sum(axis=1)
    out: Dict[str, Dict[str, Dict[int, float]]] = {}
    for i in range(3):
        out[f"p{i + 1}"] = {
            "total": dict(sorted(_weighted_pmf(h[:, i] + a[:, i], w, W).items())),
            "margin": dict(sorted(_weighted_pmf(h[:, i] - a[:, i], w, W).items())),
        }
    return out


def _weighted_pmf(values, weights, total_weight: float) -> Dict[int, float]:
    """{value: summed weight / total_weight} over integer outcomes."""
    keys, inv = np.unique(np.asarray(values, dtype=np.int64), return_inverse=True)
    sums = np.bincount(inv, weights=np.asarray(weights, dtype=np.float64), minlength=len(keys))
    return {int(k): float(s / total_weight) for k, s in zip(keys, sums)}


def simulate_from_totals_diff(
    total_mean: float,
    diff_mean: float,
    total_line: Optional[float] = None,
    puck_line: float = -1.5,
    cfg: SimConfig = SimConfig(),
) -> Dict[str, float]:
    """Monte Carlo simulate outcomes from overall total and differential means.

    Uses independent team-level Poisson with lambdas derived from total/diff.
    """
    lh, la = derive_team_lambdas(total_mean, diff_mean)
    g = _rng(cfg.random_state)
    n = int(cfg.n_sims)

    # Optional shared multiplier (correlated pace)
    if cfg.shared_k is not None and float(cfg.shared_k) > 0.0:
        shared = g.gamma(shape=float(cfg.shared_k), scale=1.0 / float(cfg.shared_k), size=n)
    else:
        shared = np.ones(n, dtype=np.float64)

    # Optionally apply overdispersion via Gamma-Poisson mixture
    if cfg.overdispersion_k is not None and float(cfg.overdispersion_k) > 0.0:
        k = float(cfg.overdispersion_k)
        if lh > 0:
            gamma_h = g.gamma(shape=k, scale=(lh * shared) / k, size=n)
            home_goals = g.poisson(lam=np.clip(gamma_h, 0.0, None))
        else:
            home_goals = np.zeros(n, dtype=np.int64)
        if la > 0:
            gamma_a = g.gamma(shape=k, scale=(la * shared) / k, size=n)
            away_goals = g.poisson(lam=np.clip(gamma_a, 0.0, None))
        else:
            away_goals = np.zeros(n, dtype=np.int64)
    else:
        home_goals = g.poisson(lam=np.clip(lh * shared, 0.0, None), size=n)
        away_goals = g.poisson(lam=np.clip(la * shared, 0.0, None), size=n)

    # Optional empty-net adjustment
    try:
        if cfg.empty_net_p is not None and float(cfg.empty_net_p) > 0.0:
            p_en = float(cfg.empty_net_p)
            mask_h = (home_goals - away_goals) == 1
            if np.any(mask_h):
                add_h = g.binomial(n=1, p=p_en, size=int(mask_h.sum()))
                idx_h = np.where(mask_h)[0]
                home_goals[idx_h] += add_h
            mask_a = (away_goals - home_goals) == 1
            if np.any(mask_a):
                add_a = g.binomial(n=1, p=p_en, size=int(mask_a.sum()))
                idx_a = np.where(mask_a)[0]
                away_goals[idx_a] += add_a
            # Optional second empty-net chance when leading by 2
            if cfg.empty_net_two_goal_scale is not None and float(cfg.empty_net_two_goal_scale) > 0.0:
                p_en2 = float(p_en * float(cfg.empty_net_two_goal_scale))
                mask_h2 = (home_goals - away_goals) == 2
                if np.any(mask_h2) and p_en2 > 0.0:
                    add_h2 = g.binomial(n=1, p=p_en2, size=int(mask_h2.sum()))
                    idx_h2 = np.where(mask_h2)[0]
                    home_goals[idx_h2] += add_h2
                mask_a2 = (away_goals - home_goals) == 2
                if np.any(mask_a2) and p_en2 > 0.0:
                    add_a2 = g.binomial(n=1, p=p_en2, size=int(mask_a2.sum()))
                    idx_a2 = np.where(mask_a2)[0]
                    away_goals[idx_a2] += add_a2
    except Exception:
        pass
    diff = home_goals - away_goals
    total = home_goals + away_goals

    wins_h = (diff > 0).sum()
    wins_a = (diff < 0).sum()
    draws = (diff == 0).sum()
    p_home_ml = (wins_h + 0.5 * draws) / n
    p_away_ml = (wins_a + 0.5 * draws) / n

    if total_line is not None:
        tl = float(total_line)
        over = (total > tl).sum() / n
        under = (total < tl).sum() / n
    else:
        over = np.nan
        under = np.nan

    ph_pl = (diff > abs(puck_line)).sum() / n
    pa_pl = 1.0 - ph_pl

    return {
        "home_ml": float(p_home_ml),
        "away_ml": float(p_away_ml),
        "over": float(over),
        "under": float(under),
        "home_puckline_-1.5": float(ph_pl),
        "away_puckline_+1.5": float(pa_pl),
    }
