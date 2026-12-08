"""Soccer live lens: FIRST and LAST goal scorer, priced in play (lane soccer-live-scorer-race, 2026-12-05).

WHY. The fleet optimizer (12-04 11:30Z) has 6,118 live first-scorer and 5,727 live last-scorer priced bets
(242 and 215 games) with NO model view, while the pregame race on the same sim beats the market (w* 0.75 and
0.73). The sim's edge in props is player SHARE, and the live lens already prices each player's remaining goals
(`project_live_player_props`: anytime scorer from the remainder). This runs the pregame race
(`soccer_scorer_markets`) on that remainder.

THE RACE ON THE REMAINDER. Each player's remaining goal rate is lambda_p = projected_final_goals - goals_so_far
(on the published prop row; a player off the pitch has 0). Lambda is the match's remaining goal mean from the
SAME resumed paths the props used, never the sum of the listed players (the rows are capped, and the pregame
module explains why the match total is the honest denominator). Then
    race_p      = (lambda_p / Lambda) * (1 - exp(-Lambda))
    FIRST       = race_p, only while no qualifying goal has been scored (afterwards the market is settled);
    LAST        = race_p + exp(-Lambda) if p scored the last qualifying goal so far, else race_p.
Own goals score for nobody (the settler's rule, `population_outcomes_soccer`), so "qualifying" excludes them.
LAST after a goal needs that goal's scorer. It is read from the commentary's goal shots, and only trusted when
their count equals the qualifying goals in the key events: a commentary lagging the scoreboard would bank the
wrong player, so a mismatch publishes None rather than a guess.

SWITCH `SYNDICATE_SOCCER_LIVE_SCORER_RACE`: absent = off. Off, nothing is computed and no key is added to any
prop row or game, so the snapshot, the live prop index and the join are byte-identical. Read per call. Soccer is
paper-only, so this is not a betting change.
"""

from __future__ import annotations

import math
import os
from statistics import mean
from typing import Any
from typing import Iterable
from typing import Mapping

SWITCH = "SYNDICATE_SOCCER_LIVE_SCORER_RACE"
FIRST_FIELD = "first_scorer_probability"
LAST_FIELD = "last_scorer_probability"
GAME_FIELD = "scorer_race"
METHOD = "live_poisson_race_v1"


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((os.environ if env is None else env).get(SWITCH) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def remaining_goal_mean(paths: Any, live_state: Mapping[str, Any], projection: Any = None) -> float | None:
    """Mean goals still to come, from the resumed paths (the props' own); the projection only as a fallback."""
    score_now = int(live_state.get("score_home") or 0) + int(live_state.get("score_away") or 0)
    outputs = getattr(paths, "outputs", None) if paths is not None else None
    if outputs:
        return mean(max(0.0, float(int(o.final_score["home"]) + int(o.final_score["away"]) - score_now))
                    for o in outputs)
    total = getattr(projection, "projected_final_total", None) if projection is not None else None
    try:
        return max(0.0, float(total) - score_now) if total is not None else None
    except (TypeError, ValueError):
        return None


def _is_qualifying_key_goal(event: Mapping[str, Any]) -> bool:
    type_key = str(event.get("type") or "").lower()
    return type_key.startswith("goal") or type_key.startswith("penalty---scored")


def goal_state(key_events: Iterable[Mapping[str, Any]], shot_events: Iterable[Mapping[str, Any]],
               *, counts_toward_score) -> dict[str, Any]:
    """Qualifying goals so far, and the scorer of the last one when the commentary agrees with the key events.

    `last_scorer` is `{"player_name", "team"}` or None; `last_known` says whether a None means "no goal yet" (True)
    or "cannot tell" (False)."""
    qualifying = sum(1 for e in key_events if counts_toward_score(e) and _is_qualifying_key_goal(e))
    goal_shots = sorted((s for s in shot_events if s.get("outcome") == "goal"),
                        key=lambda s: (int(s.get("period") or 0), float(s.get("clock_seconds") or 0.0)))
    if qualifying == 0:
        return {"qualifying_goals": 0, "last_scorer": None, "last_known": True}
    if len(goal_shots) != qualifying or not goal_shots[-1].get("player_name"):
        return {"qualifying_goals": qualifying, "last_scorer": None, "last_known": False}
    last = goal_shots[-1]
    return {"qualifying_goals": qualifying, "last_scorer": {"player_name": last.get("player_name"), "team": last.get("team")},
            "last_known": True}


def attach_scorer_race(props: list[dict[str, Any]], *, live_state: Mapping[str, Any], lambda_remaining: float | None,
                       goals: Mapping[str, Any], norm_name) -> dict[str, Any]:
    """Put FIRST_FIELD / LAST_FIELD on every published prop row (None where unpriceable). Returns the game audit."""
    audit: dict[str, Any] = {"method": METHOD, "lambda_remaining": None, "qualifying_goals": goals.get("qualifying_goals"),
                             "last_known": bool(goals.get("last_known")), "priced_first": 0, "priced_last": 0}
    if lambda_remaining is None:
        for row in props:
            row[FIRST_FIELD] = None
            row[LAST_FIELD] = None
        audit["reason"] = "no_remaining_goal_mean"
        return audit
    rates = {id(row): max(0.0, float(row.get("projected_final_goals") or 0.0) - float(row.get("goals_so_far") or 0))
             for row in props}
    big_lambda = max(float(lambda_remaining), sum(rates.values()))
    audit["lambda_remaining"] = round(big_lambda, 4)
    any_goal = 1.0 - math.exp(-big_lambda)
    none_more = math.exp(-big_lambda)
    first_open = int(goals.get("qualifying_goals") or 0) == 0
    last = goals.get("last_scorer") if isinstance(goals.get("last_scorer"), Mapping) else None
    home_team = live_state.get("home_team")
    last_key = None
    if last is not None:
        last_key = ("home" if last.get("team") == home_team else "away", norm_name(last.get("player_name") or ""))
    for row in props:
        race = (rates[id(row)] / big_lambda) * any_goal if big_lambda > 0 else 0.0
        row[FIRST_FIELD] = round(race, 6) if first_open else None
        if not goals.get("last_known"):
            row[LAST_FIELD] = None
            continue
        banked = none_more if last_key == (row.get("side"), norm_name(row.get("player_name") or "")) else 0.0
        row[LAST_FIELD] = round(race + banked, 6)
    audit["priced_first"] = sum(1 for row in props if row.get(FIRST_FIELD) is not None)
    audit["priced_last"] = sum(1 for row in props if row.get(LAST_FIELD) is not None)
    return audit


__all__ = ["SWITCH", "FIRST_FIELD", "LAST_FIELD", "GAME_FIELD", "enabled", "remaining_goal_mean", "goal_state",
           "attach_scorer_race"]
