"""Feature / IO contracts for the ``hockeysim`` engine (the ingestion <-> engine boundary).

Mirrors ``soccersim.contracts`` / football ``contracts.py``: frozen dataclasses that decouple the
data-loaders (Phase 2 ``features/loaders.py``, fed by ``syndicate.local_nhl_odds``) from the
engine internals, and that carry exactly the fields the existing NHL artifact CSVs need so the
adapter can emit a byte-compatible ``predictions_{date}.csv`` / ``props_recommendations_{date}.csv``
and the UI (``syndicate/features/nhl/cards.py``) needs no change.

These are pure data holders — no simulation logic lives here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class HockeyTeamFeatures:
    """Pregame team-strength inputs for one side."""
    name: str
    abbrev: Optional[str] = None
    # Per-60 rates consumed by the boxscore engine (models.TeamRates).
    shots_per_60: float = 30.0
    goals_per_60: float = 2.9
    faceoff_win_pct: float = 0.5
    # `blocks_per_60` / `penalties_per_60` were REMOVED here (`docs/ai_context/
    # hockeysim_engine_reference.md` §2j/§2l) -- confirmed dead code, not merely
    # unfed: `engine.py` never read `TeamRates.blocks_per_60`/`.penalties_per_60`
    # anywhere (proven by a byte-identical-output test before deletion, not
    # assumed). Block volume is already fully governed by the truth-calibrated
    # per-shot `block_rate_ev`/`pk`/`pp_def` + `block_rate_index` mechanism;
    # penalty rate already drives PP/PK segment generation via `special_teams`'s
    # `committed_per_game` (`engine.py:718-719`). A second, flat per-game-rate
    # input for either would have been a pure duplicate of already-live real
    # data, not a fix -- so the fields were deleted rather than wired.
    # Expected-goals rates (5v5+all-situations blend) consumed by the projection layer
    # (``projection.project_game``). Optional: when absent the projection falls back to
    # ``goals_per_60`` for offense and the league baseline for defense.
    xgf_per_60: Optional[float] = None
    xga_per_60: Optional[float] = None
    # Optional Elo rating (used to blend a rating-based win prob into the projection seed).
    elo_rating: Optional[float] = None
    # Per-period expected goals [P1, P2, P3] consumed by the fast game-market sim.
    period_goal_lambdas: Tuple[float, float, float] = (0.9, 0.95, 1.05)
    # Special-teams context (pp/pk pct + committed/drawn per game).
    special_teams: Dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class HockeyPlayerFeatures:
    """One skater/goalie's usage + propensity inputs for the boxscore engine."""
    player_id: int
    full_name: str
    position: str  # F / D / G
    proj_toi: float = 0.0
    # even-strength minutes per game (total minus real PP/SH); weights EV line rotation when present
    proj_ev_toi: Optional[float] = None
    # power-play minutes per game (real PP TOI over the window); drives PP on-ice selection under pp_usage="minutes"
    proj_pp_toi: Optional[float] = None
    # shorthanded minutes per game (real SH TOI over the window); drives PK on-ice selection under pk_usage="minutes"
    proj_sh_toi: Optional[float] = None
    # assists per teammate goal while on ice, as of the slate date (lineups CSV); see state.ASSIST_SHARE_PRIOR
    assist_share: Optional[float] = None
    shot_weight: Optional[float] = None
    goal_weight: Optional[float] = None
    block_weight: Optional[float] = None
    # NOTE, §2zz: a player-level `faceoff_weight` (TRUE season win/total draws, playbyplay-sourced
    # -- `historical_truth/player_game_rates.py`) exists in `player_rates_map`, but is deliberately
    # NOT a field on THIS dataclass. Unlike `shot_weight`/`goal_weight`/`block_weight` (read
    # directly by `_weighted_choice` for per-event attribution), the faceoff signal is consumed at
    # the TEAM level (`features/loaders.py::compute_lineup_faceoff_pct`, folded into
    # `HockeyTeamFeatures.faceoff_win_pct` before this dataclass is even built) -- adding it here
    # too would be a second, unreachable copy of the same data with no reader, exactly the
    # "presence is not reachability" trap this package's own standard warns against.
    line_slot: Optional[str] = None  # L1..L4 / D1..D3
    pp_unit: Optional[int] = None
    pk_unit: Optional[int] = None
    is_starting_goalie: bool = False

    def roster_row(self) -> Dict:
        """Convert to the list[dict] roster row shape the engine consumes."""
        return {
            "player_id": int(self.player_id),
            "full_name": self.full_name,
            "position": self.position,
            "proj_toi": float(self.proj_toi or 0.0),
            "proj_ev_toi": self.proj_ev_toi,
            "proj_pp_toi": self.proj_pp_toi,
            "proj_sh_toi": self.proj_sh_toi,
            "assist_share": self.assist_share,
            "shot_weight": self.shot_weight,
            "goal_weight": self.goal_weight,
            "block_weight": self.block_weight,
        }

    def lineup_row(self) -> Dict:
        """Convert to the list[dict] lineup row shape (line/PP/PK slots)."""
        return {
            "player_id": int(self.player_id),
            "line_slot": self.line_slot,
            "pp_unit": self.pp_unit,
            "pk_unit": self.pk_unit,
        }


@dataclass(frozen=True)
class HockeyMarketLines:
    """Captured book lines/odds for a game (American odds), used for EV + line-anchored sims."""
    total_line: Optional[float] = None
    puck_line: float = -1.5
    home_ml_odds: Optional[int] = None
    away_ml_odds: Optional[int] = None
    over_odds: Optional[int] = None
    under_odds: Optional[int] = None
    home_pl_odds: Optional[int] = None
    away_pl_odds: Optional[int] = None
    # Optional market-implied home win probability (devigged) for Phase-4 anchoring.
    home_win_probability: Optional[float] = None


@dataclass(frozen=True)
class HockeyGameFeatures:
    """Full pregame feature bundle for a single game."""
    game_pk: str
    date: str
    home: HockeyTeamFeatures
    away: HockeyTeamFeatures
    home_players: Tuple[HockeyPlayerFeatures, ...] = ()
    away_players: Tuple[HockeyPlayerFeatures, ...] = ()
    market: HockeyMarketLines = field(default_factory=HockeyMarketLines)


@dataclass(frozen=True)
class HockeyGamePrediction:
    """Aggregated game-market output — maps 1:1 onto ``predictions_{date}.csv`` columns."""
    home: str
    away: str
    date: str
    game_pk: str
    proj_home_goals: float
    proj_away_goals: float
    model_total: float
    model_spread: float
    period_home_proj: Tuple[float, float, float]
    period_away_proj: Tuple[float, float, float]
    p_home_ml: float
    p_away_ml: float
    p_over: float
    p_under: float
    p_push_total: float
    p_home_pl_minus_1_5: float
    p_away_pl_plus_1_5: float
    p_f10_yes: float
    p_f10_no: float
    totals_line_used: Optional[float] = None
    # EV fields (filled when market odds are present).
    ev: Dict[str, float] = field(default_factory=dict)
    # Market-anchoring provenance (pricing plane v1, P4). The producer anchors period lambdas toward
    # the moneyline BEFORE the sim, so `p_home_ml` / `p_home_pl_minus_1_5` above are a blend when
    # `anchor_state == "anchored"`. The `_raw` twins are the same estimator run on the UN-anchored
    # lambdas -- the pure model, kept beside the served number. `None` on predictions built outside
    # the producer (tests, ad-hoc adapter calls) and on legacy artifacts.
    anchor_weight: Optional[float] = None
    anchor_state: Optional[str] = None  # anchored | no_market | disabled
    p_home_ml_raw: Optional[float] = None
    p_home_pl_minus_1_5_raw: Optional[float] = None
    # Any-line pricing (todo #751): the SETTLED total-goals and home-margin distributions of the same
    # (served, anchored) run as `p_over` / `p_home_pl_minus_1_5`, {goals: probability}. `None` on the
    # legacy calibration and on artifacts written before 2026-12-02.
    settled_total_pmf: Optional[Dict[int, float]] = None
    settled_margin_pmf: Optional[Dict[int, float]] = None
    # Period lines (lane `nhl-period-lines`): {"p1": {"total": pmf, "margin": pmf}, "p2": ..., "p3": ...}
    # from the same served run; margin is home - away within the period. `None` unless
    # `SYNDICATE_NHL_PERIOD_PMFS` is on (absent = off), and on the legacy calibration.
    period_pmfs: Optional[Dict[str, Dict[str, Dict[int, float]]]] = None
    # Team totals (lane `nhl-period-lines`, 2026-12-06): {"home": pmf, "away": pmf, "reg": {"home", "tie", "away"}},
    # each club's SETTLED goals and the regulation three-way, from the same served run. `None` unless
    # `SYNDICATE_NHL_TEAM_GOAL_PMFS` is on (absent = off), and on the legacy calibration.
    team_goal_pmfs: Optional[Dict[str, Dict]] = None


@dataclass(frozen=True)
class HockeyPropProjection:
    """One player-market projection — maps onto ``props_recommendations_{date}.csv`` rows."""
    date: str
    player_id: int
    player: str
    team: str
    opp: str
    market: str  # SOG / GOALS / ASSISTS / POINTS / SAVES / BLOCKS
    proj_lambda: float
    proj: float
    line: Optional[float] = None
    p_over: Optional[float] = None
    p_under: Optional[float] = None


@dataclass(frozen=True)
class HockeyEvaluationRecord:
    """Settled-outcome record for the evaluation/calibration lanes (Phase 3/9)."""
    date: str
    game_pk: str
    market: str
    selection: str
    model_probability: float
    result: Optional[str] = None  # win / loss / push
    closing_line: Optional[float] = None
    pnl: Optional[float] = None
