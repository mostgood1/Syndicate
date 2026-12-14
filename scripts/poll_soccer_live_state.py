"""Poll ESPN for in-progress matches and write a soccer live-lens snapshot.

For every league fixture ESPN currently reports as ``in`` progress, rebuilds
the current match state (score, cards, corners, shots-so-far per player --
via ``espn_live_state.build_live_state``) and projects it forward with the
resumed-match live lens (``features/soccer/features/live_lens.py``):
updated three-way/total/BTTS/corners, goal-in-the-next-10-minutes
probability, and live shot-prop projections for the players who have
appeared. Writes one artifact per league/date:

    data/soccer_source/{league}/api/live_state/live_state_{date}.json

``syndicate/features/soccer/live_lens.py`` (the UI feature module) reads
this directly -- no engine work happens in the request path.

Usage:
    python scripts/poll_soccer_live_state.py --league epl
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import date as date_cls
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from scripts.build_soccer_artifacts import _fill_promoted
from scripts.build_soccer_artifacts import _load_player_rows
from scripts.build_soccer_artifacts import _load_team_ratings
from syndicate.features.soccer.ingestion.fotmob_momentum import fotmob_momentum_block
from syndicate.features.soccer.ingestion.fotmob_match_id import resolve_fotmob_match_id
from syndicate.features.soccer.ingestion.fotmob_shots import matches_for_date
from syndicate.features.soccer.features.live_lens import goal_window_probabilities
from syndicate.features.soccer.features.live_lens import project_live_match
from syndicate.features.soccer.features.live_lens import project_live_player_props
from syndicate.features.soccer.sim_engine.soccersim.league_profiles import get_league_profile
from syndicate.features.soccer.features.live_lens import simulate_live_paths
from syndicate.features.soccer.features.live_corners import apply_live_corners
from syndicate.features.soccer.features.live_projection_history import HISTORY_KEY
from syndicate.features.soccer.features.live_projection_history import history_from_payload
from syndicate.features.soccer.features.live_projection_history import merge_history
from syndicate.features.soccer.features.live_corners import load_pregame_payload
from syndicate.features.soccer.features.live_corners import pregame_corners_from_payload
from syndicate.features.soccer.features.live_side_anchor import apply_side_shift
from syndicate.features.soccer.features.live_side_anchor import enabled as side_anchor_enabled
from syndicate.features.soccer.features.live_side_anchor import frozen_side_shift
from syndicate.features.soccer.features import live_scorer_race
from syndicate.features.soccer.features.team_names import match_team_name
from syndicate.features.soccer.ingestion.espn_lineups import LEAGUE_ESPN_SLUGS
from syndicate.features.soccer.ingestion.espn_lineups import fetch_events
from syndicate.features.soccer.ingestion.espn_lineups import record_is_unplayed
from syndicate.features.soccer.ingestion.espn_lineups import fetch_match_summary
from syndicate.features.soccer.ingestion.espn_live_state import build_live_state
from syndicate.features.soccer.ingestion.espn_match_box import build_match_box
from syndicate.features.soccer.sources import active_leagues_for_date
from syndicate.features.soccer.sources import league_has_sim
from syndicate.features.soccer import uefa_projections

_GOAL_WINDOWS_SECONDS = {"next_10_min": 600.0, "next_5_min": 300.0}


def _as_of_seconds(event: dict[str, Any]) -> float | None:
    """ESPN's live match clock in seconds, or None if it did not report one."""
    value = event.get("status_clock_seconds")
    if value is None or isinstance(value, bool):
        return None
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return seconds if seconds >= 0.0 else None


def _team_player_rows(player_rows: list[dict[str, Any]], team_name: str) -> list[dict[str, Any]]:
    rows = []
    for row in player_rows:
        matched = match_team_name(str(row.get("team") or ""), [team_name])
        if matched is not None:
            rows.append(row)
    return rows


# Rows published per match. With the lineup known (`lineup_basis == "on_pitch"`) every matchday-squad
# player is published -- the remainder is already limited to who can still play, and a 12-row cap
# left most anytime-scorer lines with no live price (`miss_player`, lane soccer-live-anytime-scorer).
# Without it the whole season squad shares the remainder, so the old top-12-by-shots cap stays.
_SQUAD_FALLBACK_PROP_ROWS = 12


def _published_live_props(live_props) -> list[dict[str, Any]]:
    # Per row, not per match: one side can fall back to the squad while the other has its lineup.
    ordered = sorted(live_props, key=lambda r: r.projected_final_shots, reverse=True)
    lineup = [r for r in ordered if getattr(r, "lineup_basis", "squad") == "on_pitch"]
    squad = [r for r in ordered if getattr(r, "lineup_basis", "squad") != "on_pitch"]
    keep = {id(r) for r in lineup + squad[:_SQUAD_FALLBACK_PROP_ROWS]}
    return [row.to_dict() for row in ordered if id(row) in keep]


def _attach_live_scorer_race(game: dict[str, Any], summary: Any, event_id: str, live_state: dict[str, Any],
                             paths: Any, projection: Any) -> None:
    """First/last scorer on the published prop rows (`live_scorer_race`). Never fatal to the tick: a failure
    publishes no scorer prices and says why on the game."""
    from syndicate.features.soccer.features.lineups import _norm_player_name
    from syndicate.features.soccer.ingestion.espn_match_events import counts_toward_score
    from syndicate.features.soccer.ingestion.espn_match_events import extract_key_events
    from syndicate.features.soccer.ingestion.espn_shot_events import extract_shot_events

    try:
        summary = summary if isinstance(summary, dict) else {}
        goals = live_scorer_race.goal_state(extract_key_events(summary),
                                            extract_shot_events(summary, event_id=str(event_id)),
                                            counts_toward_score=counts_toward_score)
        game[live_scorer_race.GAME_FIELD] = live_scorer_race.attach_scorer_race(
            game["live_player_props"], live_state=live_state,
            lambda_remaining=live_scorer_race.remaining_goal_mean(paths, live_state, projection),
            goals=goals, norm_name=_norm_player_name)
    except Exception as exc:  # pricing a side market must never cost the match's live lens
        print(f"[poll_soccer_live_state] SCORER_RACE_FAILED event_id={event_id} {type(exc).__name__}: {exc}", flush=True)
        game[live_scorer_race.GAME_FIELD] = {"method": live_scorer_race.METHOD, "error": type(exc).__name__}


def _rating_for(ratings: dict[str, dict[str, float]], team_name: str) -> dict[str, float]:
    matched = match_team_name(team_name, list(ratings))
    if matched is None:
        return {"attack_rating": -0.18, "defense_rating": -0.18}
    return ratings[matched]


def _build_match_boxes(
    league: str,
    iso_date: str,
    *,
    out_path: Path,
    summaries: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Per-match box scores for every `in` and `post` fixture on this date.

    Soccer's box tab rendered only sim squad projections -- no counterpart to
    MLB's real "Live / final box" -- while the numbers for one sat unused in
    the match summary this poller was already fetching. See
    `ingestion/espn_match_box.py`.

    A FINISHED MATCH IS FETCHED ONCE, EVER. `live_lens_loop` ticks this
    roughly every 60s across ten leagues, so re-deriving every completed
    fixture's box on every tick would add an ESPN summary call per finished
    match per minute, all day, to recompute a value that cannot change --
    exactly the "worker periodic work is never free" failure that caused a
    production restart loop under `#241`. A `post` box already carrying
    `final: true` in the artifact on disk is carried forward untouched.

    An in-progress match IS re-derived every tick, because its box is the
    thing that is moving.

    Failures are per-event and non-fatal: a box score is a display nicety and
    must never take down the live-lens projection, which is the product.
    """
    # ONE DATE, never `{compact}-{compact}` -- see `poll_league` for the measurement.
    window = iso_date.replace("-", "")
    try:
        events = fetch_events(league, date_windows=[window], statuses={"in", "post"})
    except Exception as error:
        print(
            f"[soccer_live_state] BOX_EVENTS_FAILED league={league} date={iso_date} "
            f"error={type(error).__name__}: {error}",
            flush=True,
        )
        return {}

    prior: dict[str, Any] = {}
    if out_path.exists():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            candidate = existing.get("match_box") if isinstance(existing, dict) else None
            if isinstance(candidate, dict):
                prior = candidate
        except Exception:
            prior = {}

    boxes: dict[str, Any] = {}
    reused = 0
    for event in events:
        event_id = str(event.get("event_id") or "")
        if not event_id:
            continue
        is_final = str(event.get("status_state") or "") == "post"
        cached = prior.get(event_id)
        # `players` is the per-player box added 2026-09-09. A final box cached
        # BEFORE that has no such key and, being final, would never be rebuilt
        # -- so every already-finished match would permanently show the stated
        # "no per-player rows" empty state. `is not None` (not truthiness):
        # a rebuilt box whose summary genuinely carries no rosters writes `{}`,
        # which must then cache like any other final rather than refetching on
        # every tick (`#241`, worker periodic work is never free).
        if is_final and isinstance(cached, dict) and cached.get("final") and cached.get("players") is not None:
            boxes[event_id] = cached
            reused += 1
            continue
        summary = summaries.get(event_id)
        if summary is None:
            try:
                summary = fetch_match_summary(league, event_id)
            except Exception as error:
                print(
                    f"[soccer_live_state] BOX_SUMMARY_FAILED league={league} "
                    f"event={event_id} error={type(error).__name__}: {error}",
                    flush=True,
                )
                continue
        try:
            record = build_match_box(summary, event_id=event_id)
        except Exception as error:
            print(
                f"[soccer_live_state] BOX_BUILD_FAILED league={league} "
                f"event={event_id} error={type(error).__name__}: {error}",
                flush=True,
            )
            continue
        record["final"] = is_final
        record["status_state"] = event.get("status_state")
        record["status_detail"] = event.get("status_detail")
        record["status_display_clock"] = event.get("status_display_clock")
        record["status_period"] = event.get("status_period")
        # ESPN's scoreboard score, alongside the keyEvents-derived one in
        # `games`. For a FINAL match this is the only score that exists --
        # nothing writes a `games` entry for a finished fixture.
        record["score_home"] = event.get("home_score")
        record["score_away"] = event.get("away_score")
        record["home_team"] = event.get("home_team")
        record["away_team"] = event.get("away_team")
        boxes[event_id] = record
    if reused:
        print(
            f"[soccer_live_state] BOX_REUSED league={league} date={iso_date} "
            f"final_cached={reused} built={len(boxes) - reused}",
            flush=True,
        )
    return boxes


# The ESPN-commentary momentum proxy (`features/momentum.py`, formerly wired
# here as `_momentum_block`) was RETIRED as the production feed 2026-08-22.
# Swept across every half-life 30s-1800s against its own production weighting
# scheme, holdout, 699 matches: dAUC ran -0.0006 to +0.0002, monotonically
# WORSE as half-life grew -- the signature of no effect, not underpowered
# noise (`docs/ai_context/todo.md` #518). It is not reused as a fallback below:
# a confident-looking chart built on a disproven signal is worse than the
# panel simply not appearing, which is what `supported: False` already does
# on the card. The module and its tests remain in the repo -- unused in
# production, still an honest description of what it computes.


def _scoreboard_only_game(event_id: str, event: dict[str, Any], live_state: dict[str, Any],
                          summary: Any) -> dict[str, Any]:
    """An in-play entry for a competition with no model: state, clock and box, no projection.

    Same keys as the simulated entry so readers need no second shape; every reader of
    `projection` / `goal_windows` / `live_player_props` / `live_corners` already tolerates
    None or an empty list (audited 2026-10-15, lane `soccer-uefa-competitions`).
    """
    return {
        "event_id": event_id,
        "live_corners": None,
        "home_team": live_state["home_team"],
        "away_team": live_state["away_team"],
        "half": live_state["half"],
        "clock_remaining": live_state["clock_remaining"],
        "status_display_clock": event.get("status_display_clock"),
        "status_period": event.get("status_period"),
        "status_detail": event.get("status_detail"),
        "score_home": live_state["score_home"],
        "score_away": live_state["score_away"],
        **_linescore_fields(summary),
        "home_red_cards": live_state["home_red_cards"],
        "away_red_cards": live_state["away_red_cards"],
        "home_shots_so_far": live_state["home_shots_so_far"],
        "away_shots_so_far": live_state["away_shots_so_far"],
        "home_shots_on_target_so_far": live_state["home_shots_on_target_so_far"],
        "away_shots_on_target_so_far": live_state["away_shots_on_target_so_far"],
        "home_corners_so_far": live_state["home_corners_so_far"],
        "away_corners_so_far": live_state["away_corners_so_far"],
        "corners_source": live_state.get("corners_source"),
        "projection": None,
        "goal_windows": None,
        "momentum": {"supported": False, "reason": "competition_not_modelled"},
        "live_player_props": [],
    }


def poll_league(league: str, iso_date: str, *, source_root: Path, out_root: Path, simulations: int,
                fixture_cache: dict[str, Any] | None = None) -> dict[str, Any]:
    # ESPN's SINGLE-DATE scoreboard (`dates=YYYYMMDD`), NOT the one-day RANGE
    # (`dates=YYYYMMDD-YYYYMMDD`) this used to send. They are not the same
    # request to ESPN's edge.
    #
    # MEASURED 2026-09-15 20:10:46Z, same instant, both `site.api.espn.com` and
    # `site.web.api.espn.com`: the range form served the Championship at 5' 0-0
    # while the single-date form, the undated scoreboard and the match summary all
    # read 69'-70' (0-1, 2-2); La Liga's range copy still had a finished match in
    # play and a live one not yet kicked off. This read decides state, clock and
    # WHICH matches are live -- and its clock becomes `as_of_seconds` below, which
    # cuts the (live) summary's goals at that minute, so the stale copy also zeroed
    # scores. Every soccer live surface ran ~an hour behind with every timestamp on
    # the way reading fresh, because the file is re-stamped each tick.
    #
    # The range form is also REFUSED: HTTP 400 on 31 of 60 league-dates probed the
    # same hour, some with fixtures on them, against 60 of 60 for the single date,
    # which returned identical event sets wherever both answered. A 400 here raises
    # into `LEAGUE_POLL_FAILED` for the whole league.
    #
    # `iso_date` is the Central date and so is the single-date form's day; the
    # probe's event sets matched across late MLS kickoffs.
    window = iso_date.replace("-", "")
    live_events = fetch_events(league, date_windows=[window], statuses={"in"})
    api_root = out_root / league / "api"
    out_path = api_root / "live_state" / f"live_state_{iso_date}.json"

    games: dict[str, Any] = {}
    # Summaries fetched by the live-lens pass below, reused by the box pass so
    # an in-progress match costs ONE `fetch_match_summary`, not two.
    summaries: dict[str, dict[str, Any]] = {}

    # ONE TICK, THREE FOTMOB FIXTURE FETCHES -- not three per in-play match.
    #
    # `resolve_fotmob_match_id` fetches `matches_for_date` for the date AND both
    # neighbours (a fixture can be listed a day either side), caches nothing, and
    # is called once per in-play match here. Every match on the same date asks
    # for the SAME three date-wide payloads, so a 12-match tick made 36 fetches
    # of 3 distinct bodies on top of its 12 `matchDetails` calls -- and FotMob was
    # 15% of a tick when the loop was profiled (lane `soccer-live-loop-cost`,
    # 2026-09-19).
    #
    # The memo lives for ONE TICK and is shared across leagues when the caller
    # passes one in (`poll_active_leagues_for_tick` does), because the payload is
    # date-wide, not league-wide. It is deliberately NOT process-lifetime: a
    # fixture list that outlives the tick would start answering for a date whose
    # fixtures have moved. The live series (`matchDetails`) is never cached --
    # that is the part that changes minute to minute, and it is what momentum
    # reads.
    fixtures = fixture_cache if fixture_cache is not None else {}

    def _fixtures_for(date_compact: str) -> list[dict[str, Any]]:
        rows = fixtures.get(date_compact)
        if rows is None:
            rows = matches_for_date(date_compact)
            fixtures[date_compact] = rows
        return rows

    def _resolve_match_id(**kwargs: Any) -> int | None:
        return resolve_fotmob_match_id(**kwargs, _fetch=_fixtures_for)
    if live_events:
        # `as_of` is REQUIRED and this call was missing it, which is the whole
        # live-lens outage. `_load_team_ratings(league, source_root, as_of)`
        # (build_soccer_artifacts.py:54) gained the third parameter with the
        # audit §7 #6 as-of work; that change updated its own module's caller
        # (:238) and missed this one.
        #
        # `iso_date`, matching :238's `iso_date`, because `as_of` is documented
        # there as "the date being built for" and live polling builds for the
        # in-progress fixture's own date.
        #
        # MEASURED ON PRODUCTION 2026-08-17 20:1x-20:3xZ (live-odds-worker):
        # this raised `TypeError: _load_team_ratings() missing 1 required
        # positional argument: 'as_of'` for la_liga, primeira_liga and
        # championship -- EXACTLY and only the three leagues with matches in
        # play -- while the other seven wrote `(0 live games)` and looked fine.
        # All three live-lens boards read "Live matches: 0 / Source: No data"
        # with three matches actually being played and scoring.
        #
        # THREE COVERS KEPT THIS HIDDEN, worth naming because only the first is
        # fixed here. (1) The call sits behind `if live_events:`, so it can only
        # fire for a league with a live match -- silent on a quiet slate, total
        # on a busy one. (2) `poll_active_leagues_for_tick`'s handler catches it
        # into an `errors` dict with no log line, and that dict reaches only
        # `data/live/soccer_live_lens.json`, which is not in the publisher
        # allowlist. (3) `tests/test_soccer_team_ratings_as_of.py:117` asserts
        # the literal call-site TEXT in `build_soccer_artifacts` alone, so it
        # stayed green while three other call sites were broken. A signature
        # change needs a caller census, not a spot-check of the caller you just
        # edited -- `validate_soccer_vs_market.py:316` and `:449` are still
        # wrong on the same footing and are NOT fixed here.
        # NO-MODEL COMPETITIONS (the UEFA cups, `sources.UEFA_COMPETITIONS`) have no
        # ratings history at all, and `_load_team_ratings` answers that with
        # `SystemExit` -- a BaseException, which passes `poll_active_leagues_for_tick`'s
        # `except Exception` and would end the shared live-lens thread for every sport.
        # They get the scoreboard fields below and no projection.
        has_sim = league_has_sim(league)
        if has_sim:
            ratings = _load_team_ratings(league, source_root, iso_date)
            team_names = [event["home_team"] for event in live_events] + [event["away_team"] for event in live_events]
            _fill_promoted(ratings, team_names, league)
            player_rows = _load_player_rows(league, source_root)
            # The PRE-KICKOFF corners estimate, read once per league tick. `recommendations_<date>.json` is
            # rewritten as matches go pre -> in -> post, so the freeze is what still holds a pregame number
            # for a match that has already started.
            pregame_payload = load_pregame_payload(source_root, league, iso_date)
        # The UEFA live display projection's switch and ratings, read once per league tick (lane uefa-display-sims).
        uefa_live_on = (not has_sim) and uefa_projections.uefa_live_projections_enabled()
        uefa_table = uefa_projections.RatingsTable.load(source_root) if uefa_live_on else None

        for event in live_events:
            event_id = str(event.get("event_id") or "")
            if not event_id:
                continue
            # THE REAL CLOCK, PASSED. `build_live_state`'s own docstring says
            # `as_of_seconds=None` means "full match" and is "the right default
            # for backtesting against a completed match", and that it is "**not**
            # a substitute for a true live clock" -- live callers "must source
            # the actual current clock from ESPN's live status and pass it
            # explicitly." This caller never did.
            #
            # WHAT THAT COST, measured 2026-08-20: with no `as_of_seconds`, the
            # cutoff is the nominal full-time 5400s, so
            # `_current_half_and_clock_remaining` returns `(2, 0.0)` for EVERY
            # live match -- half 2, nothing left to play. Those are the two
            # fields the card reads for its clock and period, which is why
            # `shared_game_state` carried `clock: ""` and `period: null` on
            # fixture 401882908 while it was genuinely in play. Passing ESPN's
            # `clock` (4200.0 at the 70th minute) returns `(2, 1200.0)`.
            #
            # It is NOT only a display bug. `project_live_match` and
            # `goal_in_window_probability` both project the REMAINDER of the
            # match from this state, so a live lens that believed every match
            # had 0 seconds left was projecting nothing forward at all.
            #
            # `None` when ESPN omits the clock, which restores the previous
            # behaviour for that event alone rather than inventing a position.
            as_of_seconds = _as_of_seconds(event)
            try:
                summary = fetch_match_summary(league, event_id)
                summaries[event_id] = summary
                live_state = build_live_state(
                    summary,
                    event_id=event_id,
                    home_team=event.get("home_team"),
                    away_team=event.get("away_team"),
                    as_of_seconds=as_of_seconds,
                )
            except Exception as error:
                print(f"skip {event_id}: {error}")
                continue

            if not has_sim:
                games[event_id] = _scoreboard_only_game(event_id, event, live_state, summary)
                # UEFA DISPLAY-ONLY LIVE PROJECTION (lane uefa-display-sims, 2026-12-09). Off = no key at all, so
                # the entry is exactly the scoreboard one. On, it goes under its OWN key, never `projection`: that
                # key is priced by the live join, and this model lost to the close (`uefa_projections` says why).
                if uefa_live_on:
                    try:
                        uefa_live = uefa_projections.live_projection_for_game(
                            source_root, league, iso_date, live_state, event_id=event_id, table=uefa_table)
                    except Exception as error:  # noqa: BLE001 -- a display number must never cost the tick
                        uefa_live = None
                        print(f"[soccer_live_state] UEFA_LIVE_PROJECTION_FAILED league={league} event={event_id} "
                              f"{type(error).__name__}: {error}", flush=True)
                    if uefa_live is not None:
                        games[event_id][uefa_projections.LIVE_PAYLOAD_KEY] = uefa_live
                continue

            home_rating = _rating_for(ratings, live_state["home_team"])
            away_rating = _rating_for(ratings, live_state["away_team"])
            # ONE set of simulated paths for the projection AND the player props: both used to run the same
            # `simulations` matches from the same state and seeds, one after the other (25% of a live tick, timed
            # 2026-09-19). Each consumer checks the paths were built from its own inputs, so no number moves.
            # THE LEAGUE'S CALIBRATED PROFILE, as pregame uses. Every league ran SOCCER_CALIBRATION_PROFILE live:
            # over 98 final matches 09-30..10-12 the projected remaining goals sat at 1.52-1.57 in every league
            # against actuals of 1.17-2.52. Replaying the same 588 points with `get_league_profile(league)` cut the
            # weighted |per-league bias| 0.516 -> 0.372 and Brier 0.1278 -> 0.1216, better in all six 15-min
            # buckets (lane soccer-live-anytime-scorer, deploys.md 2026-10-13).
            profile = get_league_profile(league)
            paths = simulate_live_paths(live_state, home_rating=home_rating, away_rating=away_rating,
                                        simulations=simulations, profile=profile)
            # Lane soccer-live-side-anchor (absent switch = this block is the unshifted call, unchanged). On, the
            # GAME-LINE projection runs from ratings shifted to the pregame market's side, using the frozen shift.
            # Props and goal windows keep the unshifted `paths`: they are the cells that beat the market.
            side_shift = frozen_side_shift(pregame_payload, event_id) if side_anchor_enabled() else None
            if side_shift is None:
                projection = project_live_match(live_state, home_rating=home_rating, away_rating=away_rating,
                                                simulations=simulations, profile=profile, paths=paths)
            else:
                line_home, line_away = apply_side_shift(home_rating, away_rating, side_shift)
                projection = project_live_match(live_state, home_rating=line_home, away_rating=line_away,
                                                simulations=simulations, profile=profile)
            # H29 (log/2026-09-17.md ~13:55 CT): the sim's remaining corners carry MAE 1.951 and a +0.46
            # bias on 320 held-out matches against 1.876 and +0.07 for the pregame estimate over the clock.
            # The sim's own values are kept on the returned projection as `sim_*`, and H32 grades the pair.
            projection, corners_audit = apply_live_corners(
                projection, live_state, pregame_corners_from_payload(pregame_payload, event_id))
            # Read off the SAME paths, not simulated again: the two window passes
            # were 22% of a tick (timed 2026-09-19), and truncating the clock to
            # the window also biased them low -- `goal_window_probabilities` has
            # the measurement.
            goal_windows = goal_window_probabilities(paths, live_state, windows=_GOAL_WINDOWS_SECONDS)
            home_players = _team_player_rows(player_rows, live_state["home_team"])
            away_players = _team_player_rows(player_rows, live_state["away_team"])
            live_props = project_live_player_props(
                live_state,
                home_rating=home_rating,
                away_rating=away_rating,
                home_player_rows=home_players,
                away_player_rows=away_players,
                profile=profile,
                simulations=simulations,
                paths=paths,
            )
            games[event_id] = {
                "event_id": event_id,
                "live_corners": corners_audit,
                # Only while the side-anchor switch is on: which shift the game lines ran from (None = no frozen
                # shift for this match, so the lines are the unshifted ones). Off, the key is absent.
                **({"side_anchor_shift": side_shift} if side_anchor_enabled() else {}),
                "home_team": live_state["home_team"],
                "away_team": live_state["away_team"],
                "half": live_state["half"],
                "clock_remaining": live_state["clock_remaining"],
                # ESPN's own rendering of the same instant, carried through
                # verbatim so the card shows "80'" rather than re-deriving a
                # minute from `half`+`clock_remaining` and disagreeing with
                # every scoreboard on the internet about stoppage time
                # (ESPN says "90'+7'"; the arithmetic would say "90'").
                "status_display_clock": event.get("status_display_clock"),
                "status_period": event.get("status_period"),
                "status_detail": event.get("status_detail"),
                "score_home": live_state["score_home"],
                "score_away": live_state["score_away"],
                # PER-HALF GOALS, for first-half settlement. Read off the
                # summary already in hand (`espn_match_box.extract_linescores`
                # -- the scoreboard's own `linescores` is null for soccer), so
                # this costs no fetch. `None` when the summary lacks them.
                **_linescore_fields(summary),
                "home_red_cards": live_state["home_red_cards"],
                "away_red_cards": live_state["away_red_cards"],
                "home_shots_so_far": live_state["home_shots_so_far"],
                "away_shots_so_far": live_state["away_shots_so_far"],
                "home_shots_on_target_so_far": live_state["home_shots_on_target_so_far"],
                "away_shots_on_target_so_far": live_state["away_shots_on_target_so_far"],
                "home_corners_so_far": live_state["home_corners_so_far"],
                "away_corners_so_far": live_state["away_corners_so_far"],
                # Which source filled the two counts above: `commentary`, `box_fallback` (an in-progress
                # match whose commentary has no corner events, e.g. Belgian Pro League) or `commentary_empty`.
                "corners_source": live_state.get("corners_source"),
                "projection": projection.to_dict(),
                "goal_windows": goal_windows,
                # ATTACK MOMENTUM, from FotMob's own per-minute series
                # (`fotmob_momentum.py`), not computed from `summary` -- the
                # ESPN-derived proxy this used to call was retired 2026-08-22,
                # see the note above `poll_league`. One extra HTTP call per
                # live match per tick (FotMob has no bulk momentum endpoint);
                # never fatal, `supported: False` with a reason on any join or
                # fetch failure so the card hides the panel rather than
                # showing a stale or empty one.
                #
                # `as_of_seconds` bounds the series to the live clock, not
                # end-of-feed: reading the whole series would let a card show
                # pressure from after the moment it claims to describe.
                "momentum": fotmob_momentum_block(
                    league=league,
                    home_team=live_state["home_team"],
                    away_team=live_state["away_team"],
                    iso_date=iso_date,
                    as_of_seconds=as_of_seconds,
                    _resolve=_resolve_match_id,
                ),
                "live_player_props": _published_live_props(live_props),
            }
            # Lane soccer-live-scorer-race (absent switch = nothing here runs and no key is added). On, every
            # published prop row gains first/last scorer from the race on its remaining goals, and the game an audit.
            if live_scorer_race.enabled():
                _attach_live_scorer_race(games[event_id], summary, event_id, live_state, paths, projection)

    # A KEY PLAYER GONE (lane live-player-exit-gate): `playersOut` on each in-play match, read off the
    # summary already fetched above; a keeper change refuses the match, a modelled red card does not.
    from syndicate.features.soccer import live_player_exits

    exit_tally = live_player_exits.new_tally()
    for event_id, game in games.items():
        if isinstance(game, dict):
            live_player_exits.apply_player_exits(game, summaries.get(event_id), exit_tally)

    match_box = _build_match_boxes(league, iso_date, out_path=out_path, summaries=summaries)

    # THE PROJECTION HISTORY, carried forward from the file this tick is about to replace.
    # `games` holds only matches in play, so a finished match left no trace of the live numbers it
    # was serving minutes earlier -- measured 2026-09-17 22:01:52Z, `games: []` with two completed
    # matches. H32 grades a LIVE number, so the evidence has to survive the whistle. A read of the
    # existing artifact is cheap (this tick already read it for `match_box` reuse) and a corrupt or
    # missing file simply starts the history again.
    previous_payload: dict[str, Any] | None = None
    if out_path.exists():
        try:
            previous_payload = json.loads(out_path.read_text(encoding="utf-8"))
        except Exception as error:  # noqa: BLE001 -- history is evidence, never a reason to fail a tick
            print(f"[soccer_live_state] HISTORY_READ_FAILED league={league} date={iso_date} "
                  f"error={type(error).__name__}", flush=True)
    generated_at = pd.Timestamp.now("UTC").isoformat()
    projection_history = merge_history(history_from_payload(previous_payload), games, generated_at)

    payload = {
        "league": league,
        "date": iso_date,
        "generated_at": generated_at,
        "count": len(games),
        "games": games,
        # A SEPARATE KEY FROM `games`, deliberately. `games` means "matches in
        # play" -- `syndicate/features/soccer/live_lens.py` reads it directly
        # and a finished match appearing there would present a settled result
        # as live. `match_box` spans `in` AND `post`, because the card needs a
        # box score in both states and the FINAL one is the case soccer has
        # never had at all.
        #
        # Carried inside this artifact rather than a new file because
        # `soccer_source/*/api/live_state/live_state_*.json` is ALREADY in
        # `HOT_ARTIFACT_PATTERNS`; a new path would need an allowlist entry in
        # `artifact_publisher.py`, which is claimed by two other open lanes,
        # and an unallowlisted artifact cannot reach web at all.
        "match_box": match_box,
        "match_box_count": len(match_box),
        # Per-tick rows for every match this date has seen, capped per match. See
        # `features/live_projection_history.py` for why it lives in THIS artifact.
        HISTORY_KEY: projection_history,
        "playerExits": exit_tally,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"wrote {out_path} ({len(games)} live games, {len(match_box)} box scores, "
          f"{sum(len(v) for v in projection_history.values())} history rows across "
          f"{len(projection_history)} matches)", flush=True)
    return payload


def poll_active_leagues_for_tick(
    iso_date: str, *, source_root: Path, out_root: Path, simulations: int
) -> dict[str, Any]:
    # Fast-tick entrypoint for live_lens_loop.py (syndicate/features/shared/
    # live_lens_loop.py), which ticks MLB/NBA/WNBA every ~60s but had no
    # soccer entry at all -- soccer's only "live" refresh used to be this
    # same poll_league(), invoked once per league every 4h by
    # refresh_odds_sources.py's slow SYNDICATE_ENABLE_SOCCER_WEEKLY_REFRESH_
    # AUTORUN cadence. A 90-minute match could go an entire half with no
    # live-state update under that cadence.
    #
    # Unlike MLB/NBA/WNBA (one sport, one snapshot file), soccer is
    # multi-league -- this loops every currently-in-season league
    # (active_leagues_for_date, same month-window heuristic build_soccer_
    # artifacts.py's pregame path already uses) and calls the existing,
    # unmodified poll_league() per league, which writes that league's own
    # real live_state_{date}.json directly (soccer/sources.py's
    # live_state_payload() reads those per-league files already -- this
    # requires zero changes to the read side). The dict this function
    # returns is a flattened cross-league summary for live_lens_loop's own
    # bookkeeping/validation snapshot only, not a replacement for the real
    # per-league artifacts.
    #
    # Explicit loop (not a comprehension) so one league's exception doesn't
    # silently drop every other league's tick this cycle -- same reasoning
    # build_intelligence_overview (intelligence.py) already documents for
    # per-sport iteration.
    games: list[dict[str, Any]] = []
    # Shared for this tick only -- see the note in `poll_league`. FotMob's
    # fixture payload is date-wide, so every league in this tick reads the same
    # three bodies.
    fixture_cache: dict[str, Any] = {}
    leagues_checked: list[str] = []
    leagues_with_games: list[str] = []
    errors: dict[str, str] = {}
    from syndicate.features.soccer import live_player_exits

    exit_tally = live_player_exits.new_tally()
    for league in active_leagues_for_date(iso_date):
        leagues_checked.append(league)
        try:
            payload = poll_league(
                league, iso_date, source_root=source_root, out_root=out_root, simulations=simulations,
                fixture_cache=fixture_cache,
            )
        except Exception as error:
            errors[league] = f"{type(error).__name__}: {error}"
            # A SWALLOWED LEAGUE WAS INDISTINGUISHABLE FROM AN INACTIVE ONE, and
            # on this path those are opposites.
            #
            # This is the handler that hid the 2026-08-17 outage. `poll_league`
            # raised `TypeError: _load_team_ratings() missing 1 required
            # positional argument: 'as_of'` (fixed in `6bdc50de`) and it was
            # caught here, recorded into `errors`, and never seen: that dict
            # reaches only `data/live/soccer_live_lens.json`, which is NOT in
            # `artifact_publisher`'s allowlist, so it is unreadable from web.
            #
            # WHY IT WAS TOTAL AND STILL INVISIBLE: everything expensive in
            # `poll_league` sits behind `if live_events:`, so only a league WITH a
            # match in play can reach the throwing code. Production wrote
            # `(0 live games)` for SEVEN leagues while `active_leagues_for_date`
            # returned TEN, and the three missing were exactly the three with
            # matches in play. The soccer live lens read "Live matches: 0 /
            # Source: No data" for all of them. Nothing in any log said why.
            #
            # The tick still reported `ok: true` throughout, because
            # `validate_live_lens_snapshot` accepts an EMPTY games list. Three
            # instruments read healthy while the feature was dead.
            #
            # print, not logger.info: `logger.info` does not reach Render's
            # collector (CLAUDE.md). flush=True because stdout is block-buffered
            # off a tty and an exception path is exactly where a buffered line is
            # lost. Traceback included because the exception message alone names
            # the callee, not the CALL SITE -- and the call site was the bug.
            print(
                f"[soccer_live_state] LEAGUE_POLL_FAILED league={league} "
                f"date={iso_date} error={type(error).__name__}: {error}",
                flush=True,
            )
            traceback.print_exc(file=sys.stdout)
            sys.stdout.flush()
            continue
        league_exits = payload.get("playerExits") if isinstance(payload, dict) else None
        if isinstance(league_exits, dict):
            for k, v in league_exits.items():
                if isinstance(v, int) and not isinstance(v, bool):
                    exit_tally[k] = exit_tally.get(k, 0) + v
        league_games = payload.get("games") if isinstance(payload, dict) else None
        if isinstance(league_games, dict) and league_games:
            leagues_with_games.append(league)
            for event_id, game in league_games.items():
                if isinstance(game, dict):
                    games.append({"league": league, "event_id": event_id, **game})
    # Off (absent): no key and no work, the return below is unchanged.
    final_pass = {"finalPass": _previous_date_final_pass(
        iso_date, source_root=source_root, out_root=out_root, simulations=simulations,
    )} if final_pass_enabled() else {}
    return {
        **final_pass,
        "date": iso_date,
        "generated_at": pd.Timestamp.now("UTC").isoformat(),
        "leagues_checked": leagues_checked,
        "leagues_with_games": leagues_with_games,
        "count": len(games),
        "games": games,
        # FINISHED MATCHES, CARRIED ACROSS THE SERVICE BOUNDARY (`#547`).
        #
        # `games` is IN-PLAY ONLY -- `board_enrichment._soccer_live_state_games`
        # states the asymmetry: the aggregate "carries `games` -- matches IN
        # PLAY -- and NOT `match_box`", and only the per-league `match_box`
        # spans `in` AND `post`. That per-league tree is a FILESYSTEM write on
        # live-odds-worker, while `settle_orders` runs on refresh-worker
        # (`pipeline/intelligence_state.py`). So a finished match was
        # structurally unreachable from the one process that grades bets, and a
        # soccer resolver reading only `match_box` would have graded nothing in
        # production while passing every test on a dev box.
        #
        # This dict goes to `live/soccer_live_lens.json` through
        # `refresh_state_store`, i.e. the KEYVALUE backend, which is the one
        # soccer path that crosses services.
        #
        # SETTLEMENT FIELDS ONLY, not the whole box. A `match_box` record carries
        # per-player shot/card/corner detail and there are up to ten leagues of
        # them; the aggregate already trips `KEYVALUE_WRITE_LARGE` at 1MB. Six
        # scalars per finished match is what grading needs and nothing here
        # grows with squad size.
        "finals": _finished_matches(leagues_checked, iso_date, source_root=out_root),
        "errors": errors,
        "playerExits": _logged_exit_tally(exit_tally),
    }


#: The previous-date final pass (lane soccer-live-final-pass, 2026-12-03). ABSENT = OFF = this tick polls today's
#: Central date only, exactly as before.
#:
#: Why: `live_lens_loop` ticks `central_today_iso()`, so a match still in play at the midnight-Central roll is
#: never polled again and its box keeps `status_state: in` for good. Measured: MLS Portland v FC Dallas
#: (`401933721`, 11-28) sat at "Penalties 101'" 2-2, `live_state_2026-11-28.json` last written 05:59:39Z 11-29,
#: and its 10 cheat-sheet props voided as `match_not_final` (10-14..12-02). MLB has had the same repair since
#: 2026-09-10 (`live_lens_final_pass`); soccer had none. Late MLS slots, extra time and shoot-outs are the cases.
FINAL_PASS_SWITCH = "SYNDICATE_SOCCER_LIVE_FINAL_PASS"


def final_pass_enabled(env: Any = None) -> bool:
    import os

    raw = str((os.environ if env is None else env).get(FINAL_PASS_SWITCH) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def _stuck_leagues(iso_date: str, *, out_root: Path) -> list[str]:
    """Leagues whose `live_state_<iso_date>.json` holds a match still in play (`in`, not final, not unplayed).

    A file read per league per tick and nothing else: on a day with nothing stuck this pass fetches nothing."""
    stuck: list[str] = []
    for path in sorted(Path(out_root).glob(f"*/api/live_state/live_state_{iso_date}.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 -- a repair pass must never fail the live tick
            continue
        boxes = payload.get("match_box") if isinstance(payload, dict) else None
        if not isinstance(boxes, dict):
            continue
        for record in boxes.values():
            if (isinstance(record, dict) and str(record.get("status_state") or "").strip().lower() == "in"
                    and not record.get("final") and not record_is_unplayed(record)):
                stuck.append(path.parents[2].name)
                break
    return stuck


def _previous_date_final_pass(iso_date: str, *, source_root: Path, out_root: Path, simulations: int) -> dict[str, Any]:
    """Re-poll YESTERDAY (Central) for each league with a match still in play there, until ESPN posts it final.

    `poll_league` on that date rebuilds every non-final box (a final one is carried forward untouched), keeps the
    projection history, and runs the live lens only while the match really is still in play. Bounded to one date
    back: the next roll ends it even for a match ESPN never closes. Never raises."""
    previous = (date_cls.fromisoformat(iso_date) - pd.Timedelta(days=1)).isoformat()
    out: dict[str, Any] = {"date": previous, "leagues": [], "errors": {}}
    try:
        leagues = _stuck_leagues(previous, out_root=out_root)
    except Exception as error:  # noqa: BLE001
        out["errors"]["*"] = f"{type(error).__name__}: {error}"
        return out
    for league in leagues:
        try:
            payload = poll_league(league, previous, source_root=source_root, out_root=out_root,
                                  simulations=simulations)
            boxes = payload.get("match_box") if isinstance(payload, dict) else {}
            still = sum(1 for r in (boxes or {}).values()
                        if isinstance(r, dict) and str(r.get("status_state") or "").lower() == "in")
            out["leagues"].append({"league": league, "still_in_play": still})
            print(f"[soccer_live_state] FINAL_PASS league={league} date={previous} still_in_play={still}",
                  flush=True)
        except Exception as error:  # noqa: BLE001
            out["errors"][league] = f"{type(error).__name__}: {error}"
            print(f"[soccer_live_state] FINAL_PASS_FAILED league={league} date={previous} "
                  f"error={type(error).__name__}: {error}", flush=True)
    return out


def _logged_exit_tally(tally: dict[str, Any]) -> dict[str, Any]:
    from syndicate.features.soccer import live_player_exits

    live_player_exits.log_tick(tally)
    return tally


def _finished_matches(leagues, iso_date, *, source_root) -> list[dict[str, Any]]:
    """Every FINISHED match across the polled leagues, flattened and trimmed.

    Read back off the per-league artifacts this tick just wrote rather than
    accumulated in the loop above: `poll_league` skips rebuilding a box it has
    already marked final (`final_cached`), so a league with nothing live this
    tick contributes no in-memory record while its file still holds this
    morning's completed matches. Reading the files is what makes a finished
    match survive the rest of the day.

    Never raises: a malformed league file must cost that league's finals, not
    the whole tick.
    """
    out: list[dict[str, Any]] = []
    for league in leagues:
        try:
            path = Path(source_root) / league / "api" / "live_state" / f"live_state_{iso_date}.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(payload, dict):
            continue
        match_box = payload.get("match_box")
        if not isinstance(match_box, dict):
            continue
        for event_id, record in match_box.items():
            if not isinstance(record, dict):
                continue
            # BOTH signals, either sufficient. The poller sets `final` from
            # `status_state == "post"` and carries the token through verbatim;
            # a match that has ended must not be dropped because one of the two
            # fields is absent.
            state = str(record.get("status_state") or "").strip().lower()
            if state != "post" and not bool(record.get("final")):
                continue
            # A POSTPONED MATCH IS NOT A RESULT. ESPN files it under `post` and
            # a box written before `espn_lineups.UNPLAYED_STATE` existed carries
            # `final: true` with a placeholder 0-0 -- measured 2026-09-16, ATH @
            # LEV `401882870`, detail "Postponed". This list is what settlement
            # grades from, so that record would have settled as a draw.
            if record_is_unplayed(record):
                continue
            out.append({
                "league": league,
                "event_id": event_id,
                "home_team": record.get("home_team"),
                "away_team": record.get("away_team"),
                "score_home": record.get("score_home"),
                "score_away": record.get("score_away"),
                # Two short lists, not squad-sized: the half-time split is what
                # a `segment="h1"` order grades against (`segment_actuals`).
                # A box cached before this field existed carries `None`, and
                # the resolver refuses that BY NAME rather than guessing.
                "home_linescores": record.get("home_linescores"),
                "away_linescores": record.get("away_linescores"),
                "status_state": record.get("status_state") or "post",
                "final": True,
            })
    return out


def _linescore_fields(summary: Any) -> dict[str, Any]:
    """`home_linescores` / `away_linescores` off a match summary, never raising
    -- a missing header must cost the two fields, not the live-state record."""
    try:
        from syndicate.features.soccer.ingestion.espn_match_box import extract_linescores

        linescores = extract_linescores(summary) if isinstance(summary, dict) else {}
    except Exception:
        linescores = {}
    return {
        "home_linescores": linescores.get("home"),
        "away_linescores": linescores.get("away"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--league", required=True, choices=sorted(LEAGUE_ESPN_SLUGS))
    parser.add_argument("--date", default=None, help="ISO date, default today")
    parser.add_argument("--simulations", type=int, default=300)
    parser.add_argument("--source-root", default=str(REPO_ROOT / "data" / "soccer_source"))
    parser.add_argument("--out-root", default=str(REPO_ROOT / "data" / "soccer_source"))
    args = parser.parse_args()
    iso_date = args.date or date_cls.today().isoformat()
    poll_league(args.league, iso_date, source_root=Path(args.source_root), out_root=Path(args.out_root), simulations=args.simulations)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
