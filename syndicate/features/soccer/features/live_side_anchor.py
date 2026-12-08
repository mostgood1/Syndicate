"""Soccer live lens: SIDE strength from the pregame market (lane soccer-live-side-anchor, 2026-12-04).

WHY. The fleet optimizer (12-04 11:30Z, `findings_2026-12-04_soccer_props_vs_live_lines.md`):
- The sim's pregame side strength carries no information beyond the market (h2h w* 0.06, spreads -0.13).
- The live lens resumes from those same history ratings and adds only score, clock, stoppage and red cards.
- So live h2h leans exactly where the side prior is wrong, and it loses most (w* -0.24).
The sim's TOTAL does carry signal (pregame totals w* 0.55), so only the side moves here.

WHAT.
- PREGAME (`build_soccer_artifacts`). For every priced match, solve one symmetric attack shift (home
  +s, away -s) with `market_anchoring.solve_market_rating_shift`. With it, the live lens's own
  kickoff state (0-0, full clock, ratings only: the same inputs the live lens simulates) reproduces
  the de-vigged pregame 3-way home win. It goes on the match as `live_side_anchor`.
  - The pre-kickoff freeze keeps the last build before kickoff.
  - So the shift was solved against a PREGAME price, never a live one.
- LIVE (`poll_soccer_live_state`). The game-line projection is simulated from the shifted ratings.
  - Player props and goal windows keep the unshifted paths: props are the cells that beat the
    market, and this must not move them.

SWITCH `SYNDICATE_SOCCER_LIVE_SIDE_ANCHOR`: absent = off. Off, nothing is solved, published or
simulated differently, and every output is byte-identical. Read per call. Soccer is paper-only, so
this is not a betting change.
"""

from __future__ import annotations

import os
from typing import Any
from typing import Mapping

from syndicate.features.soccer.features.market_anchoring import solve_market_rating_shift
from syndicate.features.soccer.features.team_names import match_team_name
from syndicate.features.soccer.sim_engine.soccersim.calibration_profile import CalibrationProfile
from syndicate.features.soccer.sim_engine.soccersim.calibration_profile import SOCCER_CALIBRATION_PROFILE

SWITCH = "SYNDICATE_SOCCER_LIVE_SIDE_ANCHOR"
FIELD = "live_side_anchor"
METHOD = "symmetric_attack_shift_v1"
_RATING_CAP = 0.35  # the engine's rating clamp (market_anchoring, live_lens)
# The poller's fallback for a club with no rating (`poll_soccer_live_state._rating_for`). Solving against
# the same fallback keeps the shift consistent with the ratings the live lens will actually simulate.
_UNRATED = {"attack_rating": -0.18, "defense_rating": -0.18}
# Solver batch: 5 bisection steps x 60 seeded runs = 300 simulated matches per priced fixture, once per
# pregame build. Same order as one pregame distribution (300 runs), so it at most doubles that stage's cost.
SOLVE_SIMULATIONS = 60
SOLVE_ITERATIONS = 5


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((os.environ if env is None else env).get(SWITCH) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def rating_for(ratings: Mapping[str, Mapping[str, float]], team_name: Any) -> dict[str, float]:
    """The poller's lookup (`poll_soccer_live_state._rating_for`), duplicated so the solve sees the same ratings."""
    matched = match_team_name(str(team_name or ""), list(ratings))
    return dict(_UNRATED) if matched is None else dict(ratings[matched])


def _clamp(value: float) -> float:
    return max(-_RATING_CAP, min(_RATING_CAP, value))


def apply_side_shift(home_rating: Mapping[str, float], away_rating: Mapping[str, float],
                     shift: float) -> tuple[dict[str, float], dict[str, float]]:
    """Home attack +shift, away attack -shift, each clamped to the engine's cap. Defense is untouched."""
    home, away = dict(home_rating), dict(away_rating)
    home["attack_rating"] = round(_clamp(float(home.get("attack_rating", 0.0)) + shift), 4)
    away["attack_rating"] = round(_clamp(float(away.get("attack_rating", 0.0)) - shift), 4)
    return home, away


def solve_side_anchor(home_rating: Mapping[str, float], away_rating: Mapping[str, float],
                      market_home_win_probability: float, *,
                      profile: CalibrationProfile = SOCCER_CALIBRATION_PROFILE,
                      simulations: int = SOLVE_SIMULATIONS, seed: int = 1) -> dict[str, Any]:
    shift = solve_market_rating_shift(
        home_rating=dict(home_rating), away_rating=dict(away_rating),
        market_home_win_probability=float(market_home_win_probability),
        profile=profile, simulations=simulations, seed=seed, max_iterations=SOLVE_ITERATIONS,
    )
    return {
        "market_home_win_probability": round(float(market_home_win_probability), 4),
        "shift": round(shift, 4),
        "simulations": int(simulations),
        "method": METHOD,
    }


def attach_side_anchors(matches: list[dict[str, Any]], fixtures: list[Mapping[str, Any]],
                        ratings: Mapping[str, Mapping[str, float]], *,
                        profile: CalibrationProfile = SOCCER_CALIBRATION_PROFILE) -> dict[str, Any]:
    """Pregame: put `live_side_anchor` on every PRE match whose fixture carries `market_odds`. Returns the audit.

    Counted, not silent: `priced` / `anchored` / `no_market` / `not_pre`, so an inert anchor (no odds joined)
    is visible on the artifact rather than looking like a working one.
    """
    market_by_match = {
        str(fixture.get("match_id")): (fixture.get("market_odds") or {}).get("home_win_probability")
        for fixture in fixtures
    }
    audit = {"matches": len(matches), "anchored": 0, "no_market": 0, "not_pre": 0, "method": METHOD}
    for match in matches:
        if str(match.get("status_state") or "pre") != "pre":
            audit["not_pre"] += 1
            continue
        p = market_by_match.get(str(match.get("match_id")))
        if p is None or not 0.0 < float(p) < 1.0:
            audit["no_market"] += 1
            continue
        matchup = match.get("matchup") or {}
        match[FIELD] = solve_side_anchor(
            rating_for(ratings, matchup.get("home_team")), rating_for(ratings, matchup.get("away_team")),
            float(p), profile=profile,
        )
        audit["anchored"] += 1
    return audit


def frozen_side_shift(pregame_payload: Mapping[str, Any], event_id: Any) -> float | None:
    """The shift from the PRE-KICKOFF FREEZE entry for this match, or None.

    Freeze entries only (`{match_id: {frozen_at, match}}`): the live `recommendations_<date>.json` is rebuilt
    after kickoff, when the odds file may hold in-play prices, and a shift solved against a live price would
    echo the market back instead of setting a pregame prior.
    """
    matches = pregame_payload.get("matches") if isinstance(pregame_payload, Mapping) else None
    if not isinstance(matches, Mapping):
        return None
    entry = matches.get(str(event_id))
    if not isinstance(entry, Mapping) or not entry.get("frozen_at"):
        return None
    match = entry.get("match") if isinstance(entry.get("match"), Mapping) else {}
    anchor = match.get(FIELD) if isinstance(match.get(FIELD), Mapping) else {}
    try:
        shift = float(anchor.get("shift"))
    except (TypeError, ValueError):
        return None
    return shift if abs(shift) <= _RATING_CAP * 2 else None


__all__ = ["SWITCH", "FIELD", "enabled", "rating_for", "apply_side_shift", "solve_side_anchor",
           "attach_side_anchors", "frozen_side_shift"]
