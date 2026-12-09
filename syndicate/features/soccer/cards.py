from __future__ import annotations

import copy
import os
import threading
import time
from datetime import datetime
from datetime import timezone
from typing import Any

from syndicate.features.shared.timezone import CENTRAL_TIMEZONE
from syndicate.features.shared.timezone import central_today_iso
from syndicate.features.soccer.ingestion.espn_lineups import UNPLAYED_STATE
from syndicate.features.soccer.ingestion.espn_lineups import record_is_unplayed
from syndicate.features.soccer.sources import available_weeks
from syndicate.features.soccer.sources import build_module_links
from syndicate.features.soccer.sources import default_season
from syndicate.features.soccer.sources import default_week
from syndicate.features.soccer.sources import LEAGUE_DISPLAY_NAMES
from syndicate.features.soccer.sources import league_display_name
from syndicate.features.soccer.sources import league_has_sim
from syndicate.features.soccer.sources import league_select_control
from syndicate.features.soccer.sources import game_markets_rows
from syndicate.features.soccer.sources import board_live_state_payload
from syndicate.features.soccer.sources import normalize_league
from syndicate.features.soccer.sources import picks_rows
from syndicate.features.soccer.sources import recommendations_payload
from syndicate.features.soccer.sources import schedule_path
from syndicate.features.soccer.sources import team_by_name
from syndicate.features.soccer.sources import week_date_list
from syndicate.features.soccer.sources import week_label
from syndicate.features.soccer.sources import week_matches
from syndicate.features.soccer.sources import soccer_read_scope
from syndicate.features.shared.game_board_contract import apply_game_board_contract
from syndicate.features.soccer.props import _normalize_player_name
from syndicate.features.soccer.props import _prop_picks_by_player
from syndicate.features.soccer import uefa_projections


def _safe_float(value: Any) -> float | None:
    try:
        if value is None or str(value).strip() == "":
            return None
        return float(value)
    except Exception:
        return None


def _implied_prob_from_american(american: Any) -> float | None:
    """American price -> implied probability. None for anything that is not one.

    LIFTED to module level 2026-09-09 from inside `_game_event_market_data`; it
    closed over nothing but `_safe_float`, which is already module-level, so the
    lift is behaviour-neutral. Nested, it was invisible to
    `scripts/probability_differential.py` -- the tripwire anchored its regex at
    column 0 -- so this implementation was neither registered nor differentially
    tested against the 40 others. It is both now.
    """
    price = _safe_float(american)
    if price is None or price == 0:
        return None
    return (100.0 / (price + 100.0)) if price > 0 else ((-price) / ((-price) + 100.0))


def _fmt_pct(value: Any) -> str:
    number = _safe_float(value)
    return f"{number * 100:.1f}%" if number is not None else "-"


def _fmt_num(value: Any, digits: int = 2) -> str:
    number = _safe_float(value)
    return f"{number:.{digits}f}" if number is not None else "-"


def _team_roster_href(team: str, league: str) -> str | None:
    directory_team = team_by_name(league, team)
    team_id = str((directory_team or {}).get("team_id") or "").strip()
    return f"/soccer/{league}/team/{team_id}/roster" if team_id else None


_ABBR_MISSES_LOGGED: set[tuple[str, str]] = set()


def _abbr(team: str, league: str) -> str:
    """The club's directory tri-code, or a readable label that is NOT one.

    The old fallback built an all-caps initialism from the club name, which is
    indistinguishable from a directory-sourced tri-code -- and soccer tri-codes
    already collide across leagues, which `game_chip_scoreboard._side_name`
    documents ("`STL` is both Standard Liege and St. Louis CITY SC"). Measured
    2026-08-11: `_abbr('Leeds', 'mls')` returned `LEE`, and `LEE` appears in
    exactly one file in the repo -- `epl_team_branding.csv`, as Leeds United.
    Nothing downstream could tell an invented `LEE` from the real one, and
    `abbr` is the chip join's documented last-resort key.

    So a directory miss now yields a Title-Case short name. It cannot be
    mistaken for a tri-code by a reader or by a join, and the miss is logged
    once per club so the branding-CSV gap is findable rather than papered over.
    `_team_key_variants` (`#355`) removed the common cause of a miss -- accent
    and club-prefix spellings -- leaving this path for clubs genuinely absent
    from the league's branding snapshot.
    """
    directory_team = team_by_name(league, team)
    if directory_team and str(directory_team.get("abbreviation") or "").strip():
        return str(directory_team["abbreviation"]).strip().upper()
    tokens = [token for token in str(team or "").replace("&", " ").split() if token]
    if not tokens:
        return "TBD"
    key = (str(league or ""), " ".join(tokens))
    if key not in _ABBR_MISSES_LOGGED:
        _ABBR_MISSES_LOGGED.add(key)
        print(f"[soccer_cards] TEAM_NOT_IN_BRANDING league={league} team={' '.join(tokens)}", flush=True)
    longest = max(tokens, key=len)
    return longest[:8].title()


def _team_logo_url(team: str, league: str) -> str | None:
    directory_team = team_by_name(league, team)
    return str(directory_team.get("logo_url") or "").strip() or None if directory_team else None


def _team_primary_color(team: str, league: str) -> str | None:
    directory_team = team_by_name(league, team)
    value = str((directory_team or {}).get("color") or "").strip()
    return f"#{value}" if value else None


def _team_secondary_color(team: str, league: str) -> str | None:
    directory_team = team_by_name(league, team)
    value = str((directory_team or {}).get("alternate_color") or "").strip()
    return f"#{value}" if value else None


def _format_kickoff_display(kickoff: str | None) -> str:
    # Mirrors mlb/cards.py and wnba/cards.py's _format_start_time_local: the
    # raw value here is ESPN's ISO-8601 UTC event date, and without this it
    # renders straight through as e.g. "2026-07-22T23:30Z" -- confirmed live
    # on the MLS compact cards. Includes the day/date (unlike the MLB/WNBA
    # versions) since soccer's cards span a whole week, not one day.
    text = str(kickoff or "").strip()
    if not text:
        return "Scheduled"
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=CENTRAL_TIMEZONE)
        local_stamp = stamp.astimezone(CENTRAL_TIMEZONE)
        time_text = f"{local_stamp.strftime('%I').lstrip('0') or '12'}:{local_stamp.strftime('%M')} {local_stamp.strftime('%p')} CT"
        return f"{local_stamp.strftime('%a')}, {local_stamp.strftime('%b')} {local_stamp.strftime('%d').lstrip('0')} · {time_text}"
    except Exception:
        return "Scheduled"


# A match cannot have started before its own kickoff. Tolerance is generous on
# purpose: the cost of the two errors is NOT symmetric. Suppressing a genuinely
# live match for a few minutes costs a stale badge; trusting a bogus `post`
# costs a settled-looking card and a withheld edge on a game nobody has played.
# 30 minutes covers listed-kickoff drift and clock skew and is still three
# orders of magnitude short of the five-day error this was built for.
_KICKOFF_GRACE_SECONDS = 1800.0


def _effective_status_state(status_state: str, kickoff: Any) -> str:
    """`status_state`, refused where the kickoff cannot support it.

    THE DEFECT, measured on production 2026-08-17 19:3xZ: the chip for
    `eredivisie EXC @ NEC` read `state: "final"`, token `FINAL`, score 0-0 --
    on a fixture kicking off `2026-08-22T18:00:00Z`, FIVE DAYS LATER. Traced
    end to end: `/soccer/eredivisie/api/cards` served that game with
    `live_state: {"final": true}` while all seven sibling fixtures in the same
    league and week read `false`, so this is one corrupt `status_state: "post"`
    in the schedule artifact, not a rendering bug. The git mirror of the same
    event (`401875636`, generated 2026-07-20) still reads `"pre"`.

    NOTHING ANYWHERE CHECKED THIS. `_live_state_block` and `_status_label` both
    trusted `status_state` outright, and every downstream reader trusts them:
    `_game_flags` sets the chip's state from `live_state`, and `live_edge_policy`
    keys on it to decide whether to withhold an edge. A `post` that arrives five
    days early therefore presents an unplayed match as settled.

    Deliberately a REFUSAL, never an inference. This only ever downgrades a
    started/finished claim to `pre`; it cannot promote anything, so it cannot
    reintroduce the "stuck at pregame" failure `_live_state_block` was built to
    fix. An unparseable or absent kickoff leaves the source's own state alone --
    with no clock to check against there is no contradiction to act on, and
    inventing one would be the permissive-on-unknown mistake in reverse.
    """
    state = str(status_state or "pre").strip().lower()
    if state not in {"in", "post"}:
        return state
    kickoff_dt = _parse_kickoff(kickoff)
    if kickoff_dt is None:
        return state
    now = datetime.now(timezone.utc)
    if (kickoff_dt - now).total_seconds() <= _KICKOFF_GRACE_SECONDS:
        return state
    # Counted where it happens, in the same commit as the rule: a filter that
    # trims silently is indistinguishable from a source that got it right.
    print(
        f"[soccer_cards] IMPOSSIBLE_STATUS_STATE_REFUSED state={state} "
        f"kickoff={kickoff_dt.isoformat()} now={now.isoformat()}",
        flush=True,
    )
    return "pre"


def _parse_kickoff(value: Any) -> datetime | None:
    # Naive stamps are read as CENTRAL, matching _format_kickoff_display above.
    # Not a detail: if the guard and the badge disagreed about what a naive
    # kickoff means, a card could read "Final" beside a time that says it has
    # not started, which is the exact contradiction this is here to remove.
    text = str(value or "").strip()
    if not text or "T" not in text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except Exception:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=CENTRAL_TIMEZONE)
    return parsed.astimezone(timezone.utc)


def _status_label(status_state: str, kickoff: str | None) -> str:
    state = _effective_status_state(status_state, kickoff)
    if state == "post":
        return "Final"
    if state == "in":
        return "Live"
    return _format_kickoff_display(kickoff)


def _live_state_block(
    status_state: str,
    kickoff: Any = None,
    live_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The STRUCTURED liveness signal, which soccer knew and never published.

    THE DEFECT THIS FIXES, measured on production 2026-08-16 18:03Z: the soccer
    board reported `live: 0` while **14 matches were past kickoff and 12 carried
    a real score**, and 45 rows served a bettable edge on a game in play or
    already over -- including a `totals 2.5` on GRO @ ADO, which finished 4-1
    almost eight hours earlier. `live_edge_policy` keys on `game.state`, and
    `pregame` is its PERMISSIVE branch, so a match stuck there never has its
    edge withheld.

    WHY IT WAS STUCK. Both readers of liveness want a structured signal and
    soccer published none:

        game_board_contract._infer_live_state  -> sets `shared_is_live`
        game_chip_scoreboard._game_flags       -> sets the chip's `state`

    Both read `status`/`live_state` as DICTS. Soccer's `status` is a display
    STRING (`"Sat, Aug 15 - 7:30 PM CT"`), and `live_state`, `gameState` and
    `status_badge` were all absent. Dumped from the real provider on
    2026-08-16: `_game_flags` returned `(False, False)` for all 90 soccer
    chips while MLB returned 9 live of 15. With no structured signal both
    readers fall back to a token search over `detail`/`summary` prose -- and
    `_infer_live_state`'s `final_tokens` contains **"scheduled"**, so soccer's
    own placeholder wording actively forced a not-live verdict.

    `status_state` was RIGHT THERE the whole time. `_match_to_game` already
    branches on it to decide whether to fetch live stats. It simply never put
    it on the game dict in a shape anything downstream could read.

    Deliberately sport-local: emitting this dict fixes both readers with no
    change to any shared eight-sport predicate. Widening `_game_flags` to infer
    liveness from kickoff+score was the alternative and is strictly more
    dangerous -- a wrong `live` costs exactly as much as a wrong `pregame`, and
    it would have moved MLB, WNBA, NFL and NCAAF to chase a soccer bug.

    NO TEXT STATUS IS EMITTED HERE ON PURPOSE. `_game_flags` folds
    `live_state.get("status")` into a substring haystack; putting a display
    string in it would reintroduce exactly the prose-matching this replaces.
    The booleans are read first by both consumers, so they are all that is
    needed and all that is offered.

    `kickoff` is optional so the one caller that has no timestamp to offer keeps
    working unchanged; see `_effective_status_state` for what it buys when
    present. It defaults to None rather than being required because a missing
    kickoff and a future one are different facts and only the second is a
    contradiction.
    """
    state = _effective_status_state(status_state, kickoff)
    block: dict[str, Any] = {
        # `final` wins over `in_progress` in both readers anyway, but stating
        # both explicitly keeps this readable as a state machine rather than as
        # two independent flags that could contradict each other.
        "in_progress": state == "in",
        "final": state == "post",
    }
    # AN UNPLAYED MATCH SAYS SO, structurally. `void` is neither `in` nor
    # `post`, so without this the games-rail chip read it as `pregame` with
    # its old kickoff time -- measured 2026-10-13 on la_liga ATH @ RAY
    # `401882849` (10-10, `status_state: void`), still "Sat Oct 10 7:00A CT"
    # three days later. `codedGameState: "D"` is the code
    # `game_chip_scoreboard._not_played_token` already maps to POSTPONED.
    if str(status_state or "").strip().lower() == UNPLAYED_STATE:
        block["codedGameState"] = "D"
    # THE CLOCK AND PERIOD, which nothing published and every reader wanted.
    #
    # `publication_adapter._shared_game_state` builds `shared_game_state` by
    # reading `live_state["period"]` and `live_state["clock"]`, and
    # `game_board_contract._actual_score_section` renders them as
    # "Live score -- {period} {clock}". Soccer emitted neither, so a match
    # genuinely in progress served `clock: ""` and `period: null` and the card
    # captioned a live score with nothing at all. Verified on fixture
    # 401882908 while `live_state.in_progress` was true.
    #
    # `clock` carries ESPN's OWN display string ("83'", "90'+7'") rather than
    # a minute re-derived from `half`/`clock_remaining`, which would disagree
    # with every scoreboard about stoppage time. `period` stays the raw half
    # number because `_shared_game_state` runs it through `_first_number` and
    # drops anything non-numeric.
    #
    # NOTE the docstring above: no `status` key is added here, on purpose.
    # `game_chip_scoreboard._game_flags` folds `live_state["status"]` into a
    # substring haystack, and a display string in it would reintroduce exactly
    # the prose-matching this block replaced. `clock`/`period` are NOT read by
    # that haystack -- checked, it reads only `status` -- so they are safe.
    if state == "in" and isinstance(live_state, dict):
        clock = live_state.get("status_display_clock") or live_state.get("status_detail")
        clock_text = str(clock).strip() if clock is not None else ""
        if clock_text:
            block["clock"] = clock_text
        # NO `period` KEY FOR SOCCER, deliberately. `_shared_game_state` feeds
        # both into `game_board_contract._actual_score_section`, which renders
        # them as "{period} {clock}" -- and soccer's minute ALREADY encodes the
        # half ("83'" cannot be in the first). Emitting both produced the
        # redundant "Live score -- 2 83'". Every other sport's clock restarts
        # each period and genuinely needs the number; soccer's does not.
    return block


def _box_score_line(
    *,
    away_abbr: str,
    home_abbr: str,
    periods: dict[str, Any],
    team_projection: dict[str, Any],
) -> str:
    h1 = periods.get("h1") if isinstance(periods.get("h1"), dict) else {}
    h2 = periods.get("h2") if isinstance(periods.get("h2"), dict) else {}
    if not h1 and not h2:
        return ""

    def _leg(entry: dict[str, Any]) -> str:
        return f"{_fmt_num(entry.get('away_mean'), 1)}-{_fmt_num(entry.get('home_mean'), 1)}"

    ft = f"{_fmt_num(team_projection.get('away_mean'), 1)}-{_fmt_num(team_projection.get('home_mean'), 1)}"
    return f"Proj {away_abbr}-{home_abbr} · 1H {_leg(h1)} · 2H {_leg(h2)} · FT {ft}"


def _prop_line(row: dict[str, Any], pick: dict[str, Any] | None = None) -> str:
    name = str(row.get("player_name") or "Player").strip()
    team = str(row.get("team") or "").strip()
    scorer_prob = _fmt_pct(row.get("anytime_scorer_probability"))
    shots = _fmt_num(row.get("expected_shots"), 1)
    base = f"{name} ({team}) | Anytime scorer {scorer_prob} | xShots {shots}"
    if not pick:
        return base
    # The price and edge were ALREADY being computed -- by
    # `build_soccer_picks.py::build_prop_picks`, and rendered on
    # `/soccer/<league>/props` as "Odds +150 | Model probability 25.4% |
    # Edge -14.6%". The CARD showed only the simulated probability, so the
    # one number that says whether a prop is worth betting was one page away
    # from the prop itself. Same join key, same source rows.
    odds = _fmt_odds(pick.get("price"))
    edge = _safe_float(pick.get("edge"))
    parts = [base]
    if odds:
        parts.append(f"Odds {odds}")
    if edge is not None:
        parts.append(f"Edge {edge * 100.0:+.1f}%")
    return " | ".join(parts)


def _prop_rows_with_market(top_props: list, prop_picks: dict) -> list:
    """Prop rows joined to their captured market price, newest-first by edge.

    Rows are returned WITHOUT `is_synthesized`, which matters: the shared
    contract's `_build_prop_status_rows` drops every synthesized row, so
    soccer's props-status table rendered empty on every card. A row carrying
    its own price and edge has something of its own to say, which is exactly
    the bar that filter documents.
    """
    candidates = []
    for row in top_props:
        if not isinstance(row, dict):
            continue
        pick = prop_picks.get(_normalize_player_name(row.get("player_name")))
        candidates.append((row, pick))
    # If NOTHING in this match has a captured price, saying so once beats
    # saying it on every row. Measured 2026-08-20 after the first cut of this
    # function: "No market price captured" rendered 10 times on one card --
    # a per-row note that is really a per-match fact, which is the same
    # wasted-space shape as the matchup string repeated across four tiles.
    # When SOME rows are priced the marker earns its place, because then it
    # discriminates between rows instead of restating the section.
    any_priced = any(pick and _safe_float(pick.get("price")) is not None for _, pick in candidates)
    rows = []
    for row, pick in candidates:
        model_p = _safe_float(row.get("anytime_scorer_probability"))
        edge = _safe_float((pick or {}).get("edge"))
        odds = _fmt_odds((pick or {}).get("price"))
        detail_parts = []
        if odds:
            detail_parts.append(f"Odds {odds}")
        if edge is not None:
            detail_parts.append(f"Edge {edge * 100.0:+.1f}%")
        if not detail_parts and any_priced:
            detail_parts.append("No price")
        rows.append(
            {
                "heading": "Anytime goalscorer" if any_priced else "Anytime goalscorer (model only)",
                "name": f"{str(row.get('player_name') or 'Player').strip()} ({row.get('team') or '-'})",
                "value": _fmt_pct(model_p),
                "detail": " | ".join(detail_parts),
                "_edge": edge if edge is not None else float("-inf"),
            }
        )
    rows.sort(key=lambda item: item["_edge"], reverse=True)
    for row in rows:
        row.pop("_edge", None)
    return rows


def _result_text(away_team: str, home_team: str, away_score: Any, home_score: Any) -> str | None:
    away_goals = _safe_float(away_score)
    home_goals = _safe_float(home_score)
    if away_goals is None or home_goals is None:
        return None
    return f"{away_team} {away_goals:.0f} - {home_team} {home_goals:.0f}"


def _placeholder_summary(*, away_team, home_team, week, status_state, away_score, home_score, league="") -> str:
    if status_state == "post":
        result = _result_text(away_team, home_team, away_score, home_score)
        if result:
            return f"Final: {result}. This match was not simulated, so there is no model comparison for it."
        return f"{away_team} at {home_team} has finished. No final score was published for it."
    if status_state == "in":
        result = _result_text(away_team, home_team, away_score, home_score)
        if result:
            return f"In progress: {result}. This match was not simulated, so there is no live model line for it."
    if league and not league_has_sim(league):
        return (f"{away_team} at {home_team}, Week {week}. {league_display_name(league)} has no model yet, "
                "so this match shows market odds only.")
    return f"{away_team} at {home_team} is on the schedule for Week {week} but has not been simulated yet."


def _placeholder_panels(*, away_team, home_team, league, date_str, status_state, away_score, home_score) -> list:
    """What to show for a match with no sim output.

    Three genuinely different cases were collapsed into one before: a FINISHED
    match, a LIVE match, and a fixture nobody has simulated. Only the third
    wants the operator instruction, and printing it on the other two put a
    build command where a reader was looking for a result.
    """
    result = _result_text(away_team, home_team, away_score, home_score)
    if status_state == "post" and result:
        return [
            {
                "eyebrow": "Final result",
                "title": f"{away_team} @ {home_team}",
                "body": "The match as played. No simulation was run for this fixture, so no model comparison is available.",
                "items": [f"Final score: {result}"],
                "table_groups": [
                    {
                        "heading": "Final",
                        "rows": [
                            {"name": _abbr(away_team, league), "detail": away_team, "value": _fmt_num(_safe_float(away_score), 0)},
                            {"name": _abbr(home_team, league), "detail": home_team, "value": _fmt_num(_safe_float(home_score), 0)},
                        ],
                    }
                ],
            }
        ]
    if status_state == "in" and result:
        return [
            {
                "eyebrow": "Live score",
                "title": f"{away_team} @ {home_team}",
                "body": "The score as it stands. No simulation was run for this fixture, so no live model line is available.",
                "items": [f"Current score: {result}"],
            }
        ]
    if not league_has_sim(league):
        # NOT the operator instruction below: building artifacts for a competition
        # with no cross-league ratings would rate every club at league average
        # (`sources.UEFA_COMPETITIONS`), and `build_soccer_artifacts.py` refuses it.
        return [
            {
                "eyebrow": "No model for this competition",
                "title": f"{away_team} @ {home_team}",
                "body": (f"{league_display_name(league)} fixtures are carried for odds and venue prices only. "
                         "Team ratings are fit per domestic league, and comparing clubs across leagues "
                         "needs its own measured model before a projection is shown."),
                "items": [],
            }
        ]
    return [
        {
            "eyebrow": "Not yet simulated",
            "title": f"{away_team} @ {home_team}",
            "body": f"This fixture is on the real {league_display_name(league)} schedule for {date_str}, but SoccerSim has not simulated it yet.",
            "items": [
                f"Run scripts/build_soccer_artifacts.py --league {league} --date {date_str} to populate this match.",
            ],
        }
    ]


def _projection_panel(projection: dict[str, Any], *, away_team: str, home_team: str, league: str) -> dict[str, Any]:
    """The display-only UEFA projection (lane uefa-display-sims). Numbers only: no price, no edge, no pick."""
    wp = projection.get("win_probability") or {}
    xg = projection.get("expected_goals") or {}
    totals = projection.get("totals") or {}
    scores = ", ".join(f"{row.get('score')} ({_fmt_pct(row.get('probability'))})"
                       for row in (projection.get("top_scores") or [])[:3])
    return {
        "eyebrow": "Model projection (display only)",
        "title": f"{away_team} @ {home_team}",
        "body": uefa_projections.DISPLAY_NOTE,
        "items": [
            f"Win: {home_team} {_fmt_pct(wp.get('home'))}, draw {_fmt_pct(wp.get('draw'))}, {away_team} {_fmt_pct(wp.get('away'))}",
            f"Expected goals: {home_team} {_fmt_num(xg.get('home'), 2)}, {away_team} {_fmt_num(xg.get('away'), 2)}",
            f"Over 2.5 goals {_fmt_pct(totals.get('over_2.5'))}, both teams score {_fmt_pct(projection.get('btts_yes'))}",
            *([f"Most likely scores: {scores}"] if scores else []),
        ],
        "table_groups": [
            {
                "heading": "Projected goals",
                "rows": [
                    {"name": _abbr(away_team, league), "detail": away_team, "value": _fmt_num(xg.get("away"), 2)},
                    {"name": _abbr(home_team, league), "detail": home_team, "value": _fmt_num(xg.get("home"), 2)},
                ],
            }
        ],
    }


def _apply_uefa_projection(game: dict[str, Any], fixture: dict[str, Any], *, league: str) -> None:
    """Show the display-only UEFA projection on an unsimulated UEFA card, when the switch is on and a file has it.

    The card stays `is_unsimulated_placeholder: True` and its `market_tiles` stay empty ON PURPOSE: that marker is
    what keeps the card off the Layer 2 board and every candidate path (`home.py`, `layer2_board.py`), so the
    projection is shown without ever becoming a priced row. Off (the default) = this returns before reading."""
    if league_has_sim(league) or not uefa_projections.uefa_projections_enabled():
        return
    projection = uefa_projections.card_projection(league, fixture.get("date"), str(fixture.get("event_id") or ""))
    if not projection:
        return
    wp = projection.get("win_probability") or {}
    xg = projection.get("expected_goals") or {}
    totals = projection.get("totals") or {}
    away_team, home_team = game["away"]["name"], game["home"]["name"]
    game["metrics"] = [
        {"label": "Home win", "value": _fmt_pct(wp.get("home"))},
        {"label": "Draw", "value": _fmt_pct(wp.get("draw"))},
        {"label": "Away win", "value": _fmt_pct(wp.get("away"))},
        {"label": "Total goals", "value": _fmt_num(xg.get("total"), 2)},
        {"label": "BTTS", "value": _fmt_pct(projection.get("btts_yes"))},
        {"label": "Over 2.5", "value": _fmt_pct(totals.get("over_2.5"))},
    ]
    panel = _projection_panel(projection, away_team=away_team, home_team=home_team, league=league)
    panels = [p for p in game.get("panels") or [] if p.get("eyebrow") != "No model for this competition"]
    game["panels"] = [*panels, panel]
    game["display_projection"] = {
        "source": uefa_projections.SOURCE_LABEL,
        "display_only": True,
        "priced": False,
        "edge": "withheld",
        "win_probability": dict(wp),
        "expected_goals": dict(xg),
    }
    if str(game.get("summary") or "").endswith("so this match shows market odds only."):
        game["summary"] = (f"{away_team} at {home_team}. Display-only projection: {home_team} "
                           f"{_fmt_pct(wp.get('home'))}, draw {_fmt_pct(wp.get('draw'))}, {away_team} "
                           f"{_fmt_pct(wp.get('away'))}. Not priced or bet.")


UNSIMULATED_MATCH_BOX_ENV = "SYNDICATE_SOCCER_UNSIMULATED_MATCH_BOX"


def _unsimulated_match_box_enabled() -> bool:
    """Off unless set. When on, a fixture with no recommendations (UCL/UEL/UECL) takes
    its live/final state and score from the poller's `match_box`, as simulated ones do."""
    return os.environ.get(UNSIMULATED_MATCH_BOX_ENV, "").strip().lower() in {"1", "true", "yes", "on"}


def _unsimulated_game(fixture: dict[str, Any], *, league: str, week: int, season: int) -> dict[str, Any]:
    home_team = str(fixture.get("home_team") or "Home").strip() or "Home"
    away_team = str(fixture.get("away_team") or "Away").strip() or "Away"
    event_id = str(fixture.get("event_id") or "").strip()
    # The same refusal `_effective_state_with_box` makes, on the OTHER card path: a
    # fixture absent from recommendations is carded here from the schedule, and a
    # match ESPN says was not played must not read as FINAL on either path
    # (2026-09-17, postponed ATH @ LEV; `deploys.md` 01:25Z). `void` already maps
    # to not-final below; this also refuses a row that carries ESPN's unplayed
    # signals under `post`.
    date_str = str(fixture.get("date") or "")[:10]
    away_score, home_score = fixture.get("away_score"), fixture.get("home_score")
    if record_is_unplayed(fixture):
        status_state = UNPLAYED_STATE
    elif _unsimulated_match_box_enabled():
        # The SIMULATED path's state rule, on this path too (lane board-memory-owner,
        # 2026-12-09). UCL fixtures have no recommendations, so they are carded here,
        # and this used to read only the schedule artifact's `status_state`. On 12-09
        # Como @ Betis and Shakhtar @ Benfica were 31' in on ESPN while every chip
        # publish from 17:45Z to 18:15Z read `pregame` with no score: the poller's
        # `match_box` for them was on disk and nothing here asked for it.
        # `_effective_state_with_box` keeps every guard (unplayed, kickoff refusal,
        # final is terminal), and the score follows the same gate.
        match_box = _match_box_state(league, date_str, event_id)
        status_state = _effective_state_with_box(fixture.get("status_state") or "pre", fixture.get("date"), match_box)
        if status_state in {"in", "post"}:
            box_home, box_away = _real_live_score(match_box, "home"), _real_live_score(match_box, "away")
            if box_home is not None and box_away is not None:
                home_score, away_score = box_home, box_away
    else:
        status_state = _effective_status_state(fixture.get("status_state") or "pre", fixture.get("date"))
    return {
        "gamePk": event_id or f"{league}_{date_str}_{home_team}_{away_team}".replace(" ", "_"),
        "event_id": event_id,
        "league": league,
        "league_display": league_display_name(league),
        "away": {
            "abbr": _abbr(away_team, league),
            "name": away_team,
            "score": away_score,
            "href": _team_roster_href(away_team, league),
            "logo_url": _team_logo_url(away_team, league),
            "primary_color": _team_primary_color(away_team, league),
            "secondary_color": _team_secondary_color(away_team, league),
        },
        "home": {
            "abbr": _abbr(home_team, league),
            "name": home_team,
            "score": home_score,
            "href": _team_roster_href(home_team, league),
            "logo_url": _team_logo_url(home_team, league),
            "primary_color": _team_primary_color(home_team, league),
            "secondary_color": _team_secondary_color(home_team, league),
        },
        "card_variant": "soccer_main",
        # #77. Explicit marker so the intelligence layer can exclude these
        # without pattern-matching the prose below. Confirmed in production
        # 2026-07-26: every one of these placeholders was being promoted onto
        # the Layer 2 board as a LIVE pick whose `pick`/`selection` text was
        # the "Run scripts/build_soccer_artifacts.py ..." operator instruction
        # from `items` -- with null odds/line/edge and "-" for team, player and
        # projection. This is a page-level empty state, never a bettable row.
        "is_unsimulated_placeholder": True,
        "status": _status_label(status_state, fixture.get("date")),
        "market_tiles": _market_tiles(
            away_abbr=_abbr(away_team, league),
            home_abbr=_abbr(home_team, league),
            win_prob={},
            total_distribution={},
            team_projection={},
            betting={},
            top_props=[],
            live_state_block=_live_state_block(status_state, fixture.get("date")),
            away_score=away_score,
            home_score=home_score,
        ),
        # THE PLACEHOLDER NEEDS THIS TOO, and it is the more dangerous of the
        # two producers to leave out. Its `summary` ends "...has not been
        # simulated yet" and its panel body says "on the real schedule for
        # <date>" -- prose that `_infer_live_state` scans, where `final_tokens`
        # contains "scheduled". So an unsimulated fixture that has actually
        # kicked off was being pinned not-live by its own placeholder wording.
        # An unsimulated match is still a real match that can start and finish.
        "live_state": _live_state_block(status_state, fixture.get("date")),
        "detail": date_str or league_display_name(league),
        "scheduled_start_utc": fixture.get("date"),
        "summary": _placeholder_summary(
            away_team=away_team,
            home_team=home_team,
            league=league,
            week=week,
            status_state=status_state,
            away_score=away_score,
            home_score=home_score,
        ),
        "compact_box_line": "",
        "href": f"/soccer/{league}/game/{event_id or 'unknown'}?week={week}&season={season}",
        "href_label": "Open match card",
        "metrics": [
            {"label": "Home win", "value": "-"},
            {"label": "Draw", "value": "-"},
            {"label": "Away win", "value": "-"},
            {"label": "Total goals", "value": "-"},
            {"label": "BTTS", "value": "-"},
            {"label": "Over 2.5", "value": "-"},
        ],
        "panels": _placeholder_panels(
            away_team=away_team,
            home_team=home_team,
            league=league,
            date_str=date_str,
            status_state=status_state,
            away_score=away_score,
            home_score=home_score,
        ),
    }


def _real_live_score(live_state: dict[str, Any] | None, side: str) -> Any:
    """A live score ONLY when the live poller actually reported one.

    `score_{side}` FIRST, because that is the key the poller actually writes.
    `poll_soccer_live_state.poll_league` copies `build_live_state`'s
    `score_home`/`score_away` straight through into the per-event entry, and
    this function looked only for `{side}_score`, `{side}_goals` and `{side}`
    -- none of which that payload has ever carried. So it returned None while
    the real, event-derived score sat in the file it had just read. MEASURED
    2026-08-20 against the live La Liga fixture 401882908: `build_live_state`
    returns `score_home: 1, score_away: 0`; this returned None for both sides.

    The other three keys stay as tolerated aliases, not as a description of
    the real shape -- `score_{side}` is the one in use today.
    """
    if not isinstance(live_state, dict):
        return None
    for key in (f"score_{side}", f"{side}_score", f"{side}_goals", side):
        value = live_state.get(key)
        if isinstance(value, dict):
            value = value.get("score", value.get("goals"))
        if value is None or isinstance(value, bool):
            continue
        text = str(value).strip()
        if text and text.lstrip("-").isdigit():
            # An int, not the artifact's stringly-typed "0": the caller puts
            # this straight into `away.score`/`home.score`, and the template
            # guards on `is not none`, so a real 0 must stay a real 0.
            return int(text)
    return None


def _artifact_score(match: dict[str, Any], side: str, effective_state: str) -> Any:
    """The recommendations artifact's own score, ONLY once the match is real.

    `live_home_score`/`live_away_score` were written off as "a placeholder the
    artifact builder writes, not a reading". THAT DIAGNOSIS WAS WRONG, and the
    correction is the difference between soccer having a final score and not
    having one at all.

    Traced to the source: `build_soccer_artifacts.py:289` sets these from
    `fetch_events`'s `home_score`/`away_score`, which is ESPN's own
    `competitors[].score` off the scoreboard endpoint. That is a real reading
    at every point in a match's life. It reads "0" before kickoff because
    "0" is what the scoreboard says before kickoff.

    The evidence behind the "placeholder" verdict was 12 sampled matches all
    reading "0" -- but a census of EVERY git-tracked recommendations artifact
    (2026-08-20, 57 matches across 10 leagues) finds `status_state == "pre"`
    on **all 57**. The sample contained no started match at all, so it could
    not distinguish "always 0" from "0 until kickoff". Measured directly
    against ESPN the same day, through this exact field: the in-progress
    fixture 401882908 reads '1'/'0', and completed Atletico Madrid v Malaga
    reads '2'/'0'.

    So the defect was never the value -- it was that the card published it
    UNGATED. `d9a23a38` gated the score STRING on `effective_state` and
    assigned `home_score`/`away_score` above it unconditionally; the card head
    reads the latter, so a `pre` fixture rendered 0-0.

    Gated here instead, once, on the same `effective_state` every other
    state-dependent branch already uses -- so `_effective_status_state`
    refusing an impossible `post` drops the score along with the badge,
    rather than leaving a score on a match the card just decided has not
    kicked off.

    This is the ONLY score path that covers a FINAL match: the live poller
    fetches `statuses={"in"}` and writes nothing for a finished one.
    """
    if effective_state not in {"in", "post"}:
        return None
    value = match.get(f"live_{side}_score")
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text or not text.lstrip("-").isdigit():
        return None
    # int, not the artifact's stringly-typed "0": the caller assigns this to
    # `away.score`/`home.score` and the template guards on `is not none`, so a
    # real 0-0 draw must survive as a real 0.
    return int(text)


def _live_match_state(league: str, date_str: str, event_id: str) -> dict[str, Any] | None:
    return _live_state_entry(league, date_str, event_id, "games")


def _match_box_state(league: str, date_str: str, event_id: str) -> dict[str, Any] | None:
    """The per-match box record, which spans LIVE and FINAL.

    A different key from `games` on purpose -- see the writer in
    `poll_soccer_live_state._build_match_boxes`. `games` holds only matches in
    play, so it is empty for every finished fixture; `match_box` is the only
    per-match reading a completed match has.
    """
    return _live_state_entry(league, date_str, event_id, "match_box")


def _live_state_entry(league: str, date_str: str, event_id: str, key: str) -> dict[str, Any] | None:
    if not date_str or not event_id:
        return None
    # THE BOARD READ, not the plain per-league one. On refresh-worker the
    # per-league file arrives only through the hot-artifact pull inside the
    # heavy build; the aggregate crosses services through the keyvalue store
    # with no hop at all. `board_live_state_payload` is `live_state_payload`
    # wherever the disk copy is the fresher of the two.
    payload = board_live_state_payload(league, date_str)
    section = payload.get(key) if isinstance(payload, dict) else None
    if not isinstance(section, dict):
        return None
    entry = section.get(event_id)
    return entry if isinstance(entry, dict) else None


def _game_event_market_data(league: str, date_str: str, home_team: str, away_team: str) -> dict[str, Any]:
    """`p_btts_yes` and `corners_total` from the per-event capture.

    These do NOT come through `picks_{date}.csv` -- the picks pipeline never
    graded them -- so they are read from the capture directly. Matched on team
    name for the same reason `_market_data_for_match` is: the Odds API's event
    id is a different id space than ESPN's, and the names are the only field
    both sources share.

    BTTS IS DE-VIGGED. Raw implied yes+no sums to ~1.05-1.08, and the card
    compares this against a MODEL probability that sums to 1 by construction --
    handing it the vigged number would show an edge that is really the book's
    margin. Proportional de-vig, the same method `_no_vig_over_probability`
    uses for three-way h2h.

    CORNERS TAKES THE MOST-QUOTED LINE, not the first or the longest. An
    alternate ladder carries 15 lines; the one with the most books is the main
    market, and ties break toward the most balanced pricing (the two sides
    closest together), which is what "main line" means when book counts tie.
    """
    if not date_str or not home_team or not away_team:
        return {}
    rows = [
        row
        for row in game_markets_rows(league, date_str)
        if str(row.get("home_team") or "").strip() == home_team
        and str(row.get("away_team") or "").strip() == away_team
    ]
    if not rows:
        return {}

    out: dict[str, Any] = {}

    # --- BTTS: best price per side, then de-vig the pair together.
    best: dict[str, float] = {}
    for row in rows:
        if str(row.get("market_key") or "") != "btts":
            continue
        side = str(row.get("side") or "").strip().lower()
        price = _safe_float(row.get("price"))
        if side in {"yes", "no"} and price is not None:
            if side not in best or price > best[side]:
                best[side] = price
    p_yes = _implied_prob_from_american(best.get("yes"))
    p_no = _implied_prob_from_american(best.get("no"))
    if p_yes is not None and p_no is not None and (p_yes + p_no) > 0:
        out["p_btts_yes"] = round(p_yes / (p_yes + p_no), 4)
        out["btts_yes_price"] = best.get("yes")
    elif p_yes is not None:
        # One-sided: publish the price but NOT a probability. A vigged
        # single-side implied would be compared against a de-vigged model
        # number and manufacture an edge from the hold alone.
        out["btts_yes_price"] = best.get("yes")

    # --- Corners: the most-quoted line.
    by_line: dict[float, dict[str, list[float]]] = {}
    for row in rows:
        if str(row.get("market_key") or "") != "alternate_totals_corners":
            continue
        line = _safe_float(row.get("line"))
        price = _safe_float(row.get("price"))
        side = str(row.get("side") or "").strip().lower()
        if line is None or price is None or side not in {"over", "under"}:
            continue
        by_line.setdefault(line, {"over": [], "under": []})[side].append(price)
    two_sided = {
        line: sides for line, sides in by_line.items() if sides["over"] and sides["under"]
    }
    if two_sided:
        def _rank(item):
            line, sides = item
            books = len(sides["over"]) + len(sides["under"])
            balance = abs(max(sides["over"]) - max(sides["under"]))
            return (-books, balance, line)

        line, sides = sorted(two_sided.items(), key=_rank)[0]
        out["corners_total"] = line
        out["corners_over_price"] = max(sides["over"])
        out["corners_under_price"] = max(sides["under"])
    return out


def _market_data_for_match(league: str, date_str: str, home_team: str, away_team: str) -> dict[str, Any]:
    # game_board_contract.py's _build_period_rows/_build_box_sections already
    # know how to compare a sim projection against game["betting"] (every
    # other sport populates it from a real book line) -- soccer never set
    # this key at all, so its market/edge columns always rendered "-" even
    # though build_soccer_picks.py now computes exactly this comparison.
    # Reads the same graded picks_{date}.csv the picks pipeline writes,
    # rather than re-deriving devig/probability math here.
    #
    # Matched by team name, not event_id: build_soccer_picks.py's picks CSV
    # carries the Odds API's own event id (a different id space than ESPN's,
    # which is what the sim payload's event_id/match_id actually is), so
    # team-name matching is the only field both sources share -- same join
    # key build_soccer_picks.py itself already uses internally.
    #
    # #150 follow-up. This originally only captured p_home_win/p_away_win/
    # total/home_spread -- enough for game_board_contract.py's own sim-vs-
    # line display, but not enough for home.py's cross-sport
    # _game_bet_candidates_from_game, which reads this same dict to build
    # the board's "game" candidates. That function needs real price/edge
    # (home_ml/away_ml/*_ev) to show anything but blank odds, and gates
    # Spread-candidate creation on home_puck_line/away_puck_line specifically
    # (not home_spread, which this function set instead) -- so soccer's real,
    # already-graded picks never produced a single Spread candidate on the
    # cross-sport opportunities board even once the game itself was hydrated.
    # Adds those fields from the same picks rows, without changing the
    # existing p_home_win/p_away_win/total/home_spread keys anything else
    # already reads.
    if not date_str or not home_team or not away_team:
        return {}
    rows = [
        row
        for row in picks_rows(league, date_str)
        if str(row.get("home") or "").strip() == home_team and str(row.get("away") or "").strip() == away_team
    ]
    if not rows:
        return {}
    betting: dict[str, Any] = {}
    for row in rows:
        market = str(row.get("market") or "").strip().upper()
        side = str(row.get("side") or "").strip().lower()
        line_text = row.get("line")
        price = _safe_float(row.get("price"))
        ev = _safe_float(row.get("ev"))
        prob = _safe_float(row.get("market_probability"))
        if market == "ML":
            if side == "home":
                if prob is not None:
                    betting["p_home_win"] = prob
                if price is not None:
                    betting["home_ml"] = price
                if ev is not None:
                    betting["home_ml_ev"] = ev
            elif side == "away":
                if prob is not None:
                    betting["p_away_win"] = prob
                if price is not None:
                    betting["away_ml"] = price
                if ev is not None:
                    betting["away_ml_ev"] = ev
        elif market == "TOTAL":
            line = _safe_float(line_text)
            if line is not None and "total" not in betting:
                betting["total"] = line
            if side == "over":
                if price is not None:
                    betting.setdefault("odds", price)
                if prob is not None:
                    betting["p_total_over"] = prob
                if ev is not None:
                    betting["over_ev"] = ev
            elif side == "under":
                if prob is not None:
                    betting["p_total_under"] = prob
                if ev is not None:
                    betting["under_ev"] = ev
        elif market == "SPREAD":
            line = _safe_float(line_text)
            if line is None:
                continue
            # Multiple books quote different Asian-handicap lines; the one
            # closest to pick'em is the most representative single line to
            # show, same convention a real odds board defaults to.
            if side == "home":
                current = betting.get("home_spread")
                if current is None or abs(line) < abs(current):
                    betting["home_spread"] = line
                    betting["home_puck_line"] = line
                if prob is not None:
                    betting["p_home_cover"] = prob
                if ev is not None:
                    betting["home_spread_ev"] = ev
            elif side == "away":
                current = betting.get("away_puck_line")
                if current is None or abs(line) < abs(current):
                    betting["away_puck_line"] = line
                if prob is not None:
                    betting["p_away_cover"] = prob
                if ev is not None:
                    betting["away_spread_ev"] = ev
    return betting


def _box_score_panel(
    *,
    away_team: str,
    home_team: str,
    away_abbr: str,
    home_abbr: str,
    volume: dict[str, Any],
    live_state: dict[str, Any] | None,
) -> dict[str, Any]:
    # Same volume-stat lane either way (shots / SOT / corners); live_state
    # (poll_soccer_live_state.py's live_state_{date}.json, so-far counts from
    # ESPN's live feed) takes over from the pregame sim projection once a
    # match goes live, rather than showing both -- once the actual count is
    # known, the projection of it is no longer the useful number.
    # Eyebrow deliberately avoids "sim"/"box"/"player outcome" -- those are
    # game_board_contract.py's _build_box_sections keyword match for the Box
    # Score tab, and team-level volume isn't a box score (a box score is
    # player stat lines -- see _player_box_score_panel below, which owns that
    # tab now). This panel's items/table_groups still flow into the Game
    # tab's top-plays lane via _build_top_play_rows, same as any panel.
    if live_state is not None:
        return {
            "eyebrow": "Live match volume",
            "title": "Shots / SOT / corners / red cards -- so far",
            "body": "Actual match state from ESPN's live feed, refreshed on each live poll.",
            "table_groups": [
                {
                    "heading": "Live",
                    "rows": [
                        {
                            "name": away_abbr,
                            "detail": f"{away_team} shots / SOT / corners / red",
                            "value": f"{_fmt_num(live_state.get('away_shots_so_far'), 0)} / {_fmt_num(live_state.get('away_shots_on_target_so_far'), 0)} / {_fmt_num(live_state.get('away_corners_so_far'), 0)} / {_fmt_num(live_state.get('away_red_cards'), 0)}",
                        },
                        {
                            "name": home_abbr,
                            "detail": f"{home_team} shots / SOT / corners / red",
                            "value": f"{_fmt_num(live_state.get('home_shots_so_far'), 0)} / {_fmt_num(live_state.get('home_shots_on_target_so_far'), 0)} / {_fmt_num(live_state.get('home_corners_so_far'), 0)} / {_fmt_num(live_state.get('home_red_cards'), 0)}",
                        },
                    ],
                }
            ],
            "items": [
                f"Shots: {away_team} {_fmt_num(live_state.get('away_shots_so_far'), 0)} | {home_team} {_fmt_num(live_state.get('home_shots_so_far'), 0)}",
                f"On target: {away_team} {_fmt_num(live_state.get('away_shots_on_target_so_far'), 0)} | {home_team} {_fmt_num(live_state.get('home_shots_on_target_so_far'), 0)}",
                f"Corners: {away_team} {_fmt_num(live_state.get('away_corners_so_far'), 0)} | {home_team} {_fmt_num(live_state.get('home_corners_so_far'), 0)}",
                f"Red cards: {away_team} {_fmt_num(live_state.get('away_red_cards'), 0)} | {home_team} {_fmt_num(live_state.get('home_red_cards'), 0)}",
            ],
        }
    return {
        "eyebrow": "Projected match volume",
        "title": "Shots / SOT / corners",
        "body": "Projected volume markets for live shot props and corner totals.",
        "table_groups": [
            {
                "heading": "Projected",
                "rows": [
                    {
                        "name": away_abbr,
                        "detail": f"{away_team} shots / SOT / corners",
                        "value": f"{_fmt_num(volume.get('away_shots'), 1)} / {_fmt_num(volume.get('away_shots_on_target'), 1)} / {_fmt_num(volume.get('away_corners'), 1)}",
                    },
                    {
                        "name": home_abbr,
                        "detail": f"{home_team} shots / SOT / corners",
                        "value": f"{_fmt_num(volume.get('home_shots'), 1)} / {_fmt_num(volume.get('home_shots_on_target'), 1)} / {_fmt_num(volume.get('home_corners'), 1)}",
                    },
                ],
            }
        ],
        "items": [
            f"Shots: {away_team} {_fmt_num(volume.get('away_shots'), 1)} | {home_team} {_fmt_num(volume.get('home_shots'), 1)}",
            f"On target: {away_team} {_fmt_num(volume.get('away_shots_on_target'), 1)} | {home_team} {_fmt_num(volume.get('home_shots_on_target'), 1)}",
            f"Corners: {away_team} {_fmt_num(volume.get('away_corners'), 1)} | {home_team} {_fmt_num(volume.get('home_corners'), 1)}",
        ],
    }


def _player_box_score_panel(
    *,
    away_team: str,
    home_team: str,
    top_props: list[dict[str, Any]],
    live_state: dict[str, Any] | None,
) -> dict[str, Any]:
    # The actual box score (player stat lines), separate from the team-level
    # volume panel above. "box"/"sim" in the eyebrow is what
    # game_board_contract.py's _build_box_sections keys off of to route this
    # into the Box Score tab.
    if live_state is not None:
        live_props = live_state.get("live_player_props") if isinstance(live_state.get("live_player_props"), list) else []
        rows = [
            {
                "name": str(row.get("player_name") or "Player"),
                "detail": f"{away_team if row.get('side') == 'away' else home_team} · live",
                "value": f"{_fmt_num(row.get('shots_so_far'), 0)} sh so far → proj {_fmt_num(row.get('projected_final_shots'), 1)}",
            }
            for row in live_props[:8]
            if isinstance(row, dict)
        ]
        return {
            "eyebrow": "Live box score",
            "title": "Player stat lines",
            "body": "Shots so far and projected final shots for players who have appeared, from ESPN's live feed.",
            "table_groups": [{"heading": "Live", "rows": rows}] if rows else [],
            "items": [f"{row['name']} ({row['detail']}): {row['value']}" for row in rows] or ["No players have recorded a shot yet."],
        }
    rows = [
        {
            "name": str(row.get("player_name") or "Player"),
            "detail": f"{row.get('team') or (away_team if row.get('side') == 'away' else home_team)} · {row.get('position') or '-'}",
            "value": f"{_fmt_num(row.get('expected_shots'), 1)} xSh · {_fmt_num(row.get('expected_shots_on_target'), 1)} xSOT · {_fmt_pct(row.get('anytime_scorer_probability'))} scorer",
        }
        for row in top_props[:8]
    ]
    return {
        "eyebrow": "Sim box score",
        "title": "Player stat lines",
        "body": "Projected shots, shots on target, and anytime-scorer probability from the simulated player-props pass.",
        "table_groups": [{"heading": "Projected", "rows": rows}] if rows else [],
        "items": [f"{row['name']} ({row['detail']}): {row['value']}" for row in rows] or ["No player-prop rows were available for this match."],
    }


def _fmt_odds(price):
    number = _safe_float(price)
    if number is None:
        return ""
    return f"+{number:.0f}" if number > 0 else f"{number:.0f}"


def _fmt_line(value):
    number = _safe_float(value)
    if number is None:
        return ""
    return f"+{number:g}" if number > 0 else f"{number:g}"


def _edge_points(model_prob: Any, market_prob: Any) -> float | None:
    """Model probability minus the market's devigged implied probability.

    Deliberately NOT the picks pipeline's `ev` column, even though
    `_market_data_for_match` already carries it. `build_soccer_picks.py:131`
    computes `ev = model_prob * decimal - 1`, where its `model_prob` comes from
    the picks run -- a DIFFERENT vintage than the sim payload this card
    renders. Measured 2026-08-20 on COV@ARS: the card's own sim says away win
    7.0%, while `away_ml_ev` of 0.575 at +1400 implies about 10.5%. Printing
    the card's probability beside that EV would put two models' numbers under
    one heading and invite the reader to treat them as one calculation. Both
    fields stay on `betting` for anything that wants the pipeline's number;
    the TILE compares like with like.
    """
    model = _safe_float(model_prob)
    market = _safe_float(market_prob)
    if model is None or market is None:
        return None
    return (model - market) * 100.0


def _fmt_edge(points: float | None) -> str:
    if points is None:
        return "-"
    return f"{points:+.1f} pts"


def _top_play_rows(
    *,
    away_abbr: str,
    home_abbr: str,
    away_team: str,
    home_team: str,
    team_projection: dict,
    betting: dict,
    win_prob: dict,
    volume: dict,
) -> list:
    """Structured top-play rows: `name` is the thing, `value` is its number.

    The generic `_build_top_play_rows` scrapes display panels, and on soccer it
    emitted `{"name": "Projected score", "value": "Coventry City @ Arsenal",
    "detail": "Coventry City 0.8 - Arsenal 2.7"}` -- the matchup in the value
    column, the actual number demoted to detail, and the same matchup string
    repeated as every row's `heading`. Measured 2026-08-20: three of the six
    rows had the matchup as their value.
    """
    rows = []
    away_mean = _safe_float(team_projection.get("away_mean"))
    home_mean = _safe_float(team_projection.get("home_mean"))
    if away_mean is not None and home_mean is not None:
        rows.append(
            {
                "heading": "Projection",
                "name": "Projected score",
                "value": f"{away_abbr} {away_mean:.1f} - {home_abbr} {home_mean:.1f}",
                "detail": f"{away_team} at {home_team}",
            }
        )
    margin = _safe_float(team_projection.get("margin_mean"))
    if margin is not None:
        rows.append(
            {
                "heading": "Projection",
                "name": "Projected margin",
                "value": _fmt_num(margin, 2),
                "detail": "Home perspective",
            }
        )
    total_mean = _safe_float(team_projection.get("total_mean"))
    if total_mean is not None:
        line = _safe_float(betting.get("total"))
        rows.append(
            {
                "heading": "Total goals",
                "name": "Model total",
                "value": _fmt_num(total_mean, 2),
                "detail": f"Market line {line:g}" if line is not None else "No market total captured",
            }
        )
    for side, abbr, team, ml_key, prob_key in (
        ("home", home_abbr, home_team, "home_ml", "p_home_win"),
        ("away", away_abbr, away_team, "away_ml", "p_away_win"),
    ):
        model_p = _safe_float(win_prob.get(side))
        market_p = _safe_float(betting.get(prob_key))
        price = betting.get(ml_key)
        if model_p is None:
            continue
        if market_p is not None:
            detail = f"Market {_fmt_pct(market_p)} | Edge {_fmt_edge(_edge_points(model_p, market_p))}"
        else:
            detail = "No market price captured"
        odds = _fmt_odds(price)
        rows.append(
            {
                "heading": "Moneyline",
                "name": f"{abbr} win{f' ({odds})' if odds else ''}",
                "value": _fmt_pct(model_p),
                "detail": detail,
            }
        )
    draw_p = _safe_float(win_prob.get("draw"))
    if draw_p is not None:
        rows.append({"heading": "Moneyline", "name": "Draw", "value": _fmt_pct(draw_p), "detail": "Three-way market"})
    for side, abbr, team in (("away", away_abbr, away_team), ("home", home_abbr, home_team)):
        shots = _safe_float(volume.get(f"{side}_shots"))
        sot = _safe_float(volume.get(f"{side}_shots_on_target"))
        corners = _safe_float(volume.get(f"{side}_corners"))
        if shots is None and sot is None and corners is None:
            continue
        rows.append(
            {
                "heading": "Projected volume",
                "name": f"{abbr} shots / SOT / corners",
                "value": f"{_fmt_num(shots, 1)} / {_fmt_num(sot, 1)} / {_fmt_num(corners, 1)}",
                "detail": team,
            }
        )
    return rows


def _market_tiles(
    *,
    away_abbr: str,
    home_abbr: str,
    win_prob: dict,
    total_distribution: dict,
    team_projection: dict,
    betting: dict,
    top_props: list,
    live_state_block: dict,
    volume_projection: dict | None = None,
    prop_picks: dict | None = None,
    away_score: Any,
    home_score: Any,
) -> list:
    """Four BET tiles, mirroring `mlb/cards.py::_market_tiles`.

    Replaces the generic fallback in `game_board_contract.py` (`metrics[:4]`),
    which rendered a bare probability per tile with the matchup string as all
    four sub-labels -- four tiles carrying one fact and three repetitions of
    the card's own title. Measured 2026-08-20 on production: soccer's payload
    already held `home_ml -590`, `away_ml +1400`, `total 2.5`, `spread -1.5`
    and both sides' devigged market probabilities, and not one reached a tile.
    That fallback also truncated `metrics` to 4, silently dropping BTTS and
    Over 2.5.

    Every tile states its own provenance in the sub-line, because soccer's
    market coverage is genuinely uneven -- MLS carried `betting = {}` on the
    same sweep EPL carried a full book. A tile with no market says so, rather
    than showing a model number under a market-shaped heading.
    """
    final = bool(live_state_block.get("final"))
    in_progress = bool(live_state_block.get("in_progress"))

    def tile(label, title, sub):
        return {"label": label, "title": title, "sub": sub}

    if final:
        # A finished match has a result, not a projection. The old path sent
        # these through the unsimulated placeholder and rendered "-" in all
        # four tiles -- 25 of 31 MLS cards on the 2026-08-20 board.
        away_goals = _safe_float(away_score)
        home_goals = _safe_float(home_score)
        if away_goals is not None and home_goals is not None:
            if home_goals > away_goals:
                result = f"{home_abbr} win"
            elif away_goals > home_goals:
                result = f"{away_abbr} win"
            else:
                result = "Draw"
            return [
                tile("Final", f"{away_abbr} {away_goals:.0f} - {home_abbr} {home_goals:.0f}", result),
                tile("Total goals", f"{away_goals + home_goals:.0f}", "Actual"),
                tile("Result", result, "Full time"),
                tile("Status", "Final", "Match complete"),
            ]

    model_home = _safe_float(win_prob.get("home"))
    model_draw = _safe_float(win_prob.get("draw"))
    model_away = _safe_float(win_prob.get("away"))

    # --- Tile 1: the 1X2 side the model likes most, versus the market ---
    sides = [
        (home_abbr, model_home, _safe_float(betting.get("p_home_win")), betting.get("home_ml")),
        (away_abbr, model_away, _safe_float(betting.get("p_away_win")), betting.get("away_ml")),
    ]
    priced = [row for row in sides if row[1] is not None and row[2] is not None]
    if priced:
        abbr, model_p, market_p, price = max(priced, key=lambda row: (row[1] or 0.0) - (row[2] or 0.0))
        ml_title = " ".join(part for part in (f"{abbr} ML", _fmt_odds(price)) if part)
        ml_sub = f"Model {_fmt_pct(model_p)} | Market {_fmt_pct(market_p)} | Edge {_fmt_edge(_edge_points(model_p, market_p))}"
        ml_label = "Best 1X2 edge"
    elif model_home is not None:
        best_abbr, best_p = home_abbr, model_home
        if model_away is not None and model_away > best_p:
            best_abbr, best_p = away_abbr, model_away
        if model_draw is not None and model_draw > best_p:
            best_abbr, best_p = "Draw", model_draw
        ml_title = f"{best_abbr} {_fmt_pct(best_p)}"
        ml_sub = "Model only -- no market price captured"
        ml_label = "1X2 lean"
    else:
        ml_title = "No 1X2 read"
        ml_sub = "Not simulated"
        ml_label = "1X2"

    # --- Tile 2: total goals ---
    total_line = _safe_float(betting.get("total"))
    over_price = betting.get("odds")
    model_total = _safe_float(team_projection.get("total_mean"))
    model_over_25 = _safe_float(total_distribution.get("over_2_5_probability"))
    if total_line is not None:
        selection = "OVER" if (model_total is not None and model_total > total_line) else "UNDER"
        market_p = _safe_float(betting.get("p_total_over" if selection == "OVER" else "p_total_under"))
        total_title = " ".join(part for part in (selection, f"{total_line:g}", _fmt_odds(over_price)) if part)
        if model_total is not None and market_p is not None:
            total_sub = f"Model {_fmt_num(model_total, 2)} | Line {total_line:g} | Market {_fmt_pct(market_p)}"
        elif model_total is not None:
            total_sub = f"Model {_fmt_num(model_total, 2)} | Line {total_line:g}"
        else:
            total_sub = f"Line {total_line:g}"
        total_label = "Total goals"
    elif model_total is not None:
        total_title = _fmt_num(model_total, 2)
        total_sub = f"Over 2.5 {_fmt_pct(model_over_25)} model" if model_over_25 is not None else "Model only -- no market total"
        total_label = "Projected total"
    else:
        total_title = "No total"
        total_sub = "Not simulated"
        total_label = "Total goals"

    # --- Tile 3: the handicap. NO model cover probability is published, so
    # this shows the projected MARGIN against the line rather than inventing a
    # cover number. Lane F's rule: an absent probability renders as absent.
    home_line = _safe_float(betting.get("home_spread"))
    margin = _safe_float(team_projection.get("margin_mean"))
    if home_line is not None:
        favourite = home_abbr if home_line < 0 else away_abbr
        shown_line = home_line if home_line < 0 else -home_line
        spread_title = f"{favourite} {_fmt_line(shown_line)}"
        if margin is not None:
            cushion = margin + home_line
            spread_sub = f"Proj margin {_fmt_num(margin, 2)} | vs line {_fmt_num(cushion, 2)}"
        else:
            spread_sub = "No projected margin"
        spread_label = "Handicap"
    elif margin is not None:
        spread_title = f"{_fmt_num(margin, 2)} margin"
        spread_sub = "Model only -- no handicap captured"
        spread_label = "Projected margin"
    else:
        spread_title = "No handicap"
        spread_sub = "Not simulated"
        spread_label = "Handicap"

    # --- Tile 4: the leading player prop ---
    picks = prop_picks or {}
    priced = [
        (row, picks.get(_normalize_player_name(row.get("player_name"))))
        for row in top_props
        if isinstance(row, dict)
    ]
    with_edge = [(row, pick) for row, pick in priced if pick and _safe_float(pick.get("edge")) is not None]
    if with_edge:
        # The best EDGE, not the highest probability: a 40% scorer at a price
        # that implies 50% is not the play on the card, and showing it as the
        # headline prop is how a model number gets read as a recommendation.
        lead, pick = max(with_edge, key=lambda item: _safe_float(item[1].get("edge")) or 0.0)
        edge = _safe_float(pick.get("edge")) or 0.0
        odds = _fmt_odds(pick.get("price"))
        prop_title = " ".join(
            part for part in (f"{str(lead.get('player_name') or 'Player').strip()} anytime", odds) if part
        )
        prop_sub = f"Model {_fmt_pct(lead.get('anytime_scorer_probability'))} | Edge {edge * 100.0:+.1f}%"
        prop_label = "Best prop edge"
    elif priced:
        lead = priced[0][0]
        prop_title = f"{str(lead.get('player_name') or 'Player').strip()} anytime"
        prop_sub = f"Model {_fmt_pct(lead.get('anytime_scorer_probability'))} | {_fmt_num(lead.get('expected_shots'), 1)} xSh"
        prop_label = "Top prop"
    else:
        prop_title = "No prop rows"
        prop_sub = "Player props not simulated"
        prop_label = "Top prop"

    if in_progress:
        ml_label = f"LIVE {ml_label}"

    # BTTS AND CORNERS. Both are MODELLED on every build and neither reached a
    # tile: `both_teams_scored_probability` sits on `total_distribution` and the
    # corner means on `volume_projection`, and the pre-`_market_tiles` fallback
    # truncated `metrics` to four, which is what dropped BTTS (this function's
    # own docstring records that).
    #
    # NEITHER IS CAPTURED FROM A BOOK YET -- `DEFAULT_GAME_MARKETS` is
    # ["h2h","totals","spreads"] -- so both tiles say "model only" in the
    # sub-line rather than presenting a model number under a market-shaped
    # heading. That is this function's stated rule and the reason MLS's empty
    # book does not render as a price. When the market IS captured, the price
    # replaces the label and the edge becomes real.
    btts_p = _safe_float((total_distribution or {}).get("both_teams_scored_probability"))
    btts_market = _safe_float((betting or {}).get("p_btts_yes"))
    if btts_p is not None:
        btts_title = f"BTTS YES {_fmt_pct(btts_p)}"
        if btts_market is not None:
            btts_sub = (f"Model {_fmt_pct(btts_p)} | Market {_fmt_pct(btts_market)} | "
                        f"Edge {_fmt_edge(_edge_points(btts_p, btts_market))}")
        else:
            btts_sub = f"Model {_fmt_pct(btts_p)} | no market captured"
        tiles_extra = [tile("Both teams to score", btts_title, btts_sub)]
    else:
        tiles_extra = []

    # CORNERS LIVE ON `volume_projection`, NOT `team_projection`.
    # The first version of this tile read `team_projection` -- which is a real
    # dict on the payload, just not the one carrying corners -- so the tile
    # silently never rendered. Verified on production 2026-08-22 pregame cards:
    # BTTS appeared, corners did not, because `_safe_float(None)` is None and
    # the branch is skipped. A tile that reads the wrong dict fails exactly like
    # a tile whose data is missing.
    vp = volume_projection or {}
    home_c, away_c = _safe_float(vp.get("home_corners")), _safe_float(vp.get("away_corners"))
    if home_c is not None and away_c is not None:
        total_c = home_c + away_c
        corners_market = _safe_float((betting or {}).get("corners_total"))
        if corners_market is not None:
            side = "OVER" if total_c > corners_market else "UNDER"
            corners_sub = f"Proj {total_c:.1f} | Line {corners_market:g} | {side}"
        else:
            # A MEAN, and labelled as one. There is no corner DISTRIBUTION
            # published, so this cannot answer "over 9.5?" and must not look
            # like it does.
            corners_sub = f"{home_abbr} {home_c:.1f} | {away_abbr} {away_c:.1f} | model mean, no market"
        tiles_extra.append(tile("Corners", f"{total_c:.1f} total", corners_sub))

    # #861 step 1d: every tile here is the raw sim's read ("Model x% | Market y%"), and "Best 1X2 edge" read as a
    # recommendation while the board suggested none of them. The web routes put the board's own pick first
    # (`board_game_picks.attach_board_picks`); these say whose they are.
    return [
        {**t, "label": _sim_tile_label(t["label"])}
        for t in (
            tile(ml_label, ml_title, ml_sub),
            tile(total_label, total_title, total_sub),
            tile(spread_label, spread_title, spread_sub),
            tile(prop_label, prop_title, prop_sub),
            *tiles_extra,
        )
    ]


def _sim_tile_label(label: Any) -> str:
    """"Best 1X2 edge" -> "Sim · Best 1X2 edge"; "LIVE Best 1X2 edge" -> "LIVE sim · Best 1X2 edge"."""
    text = str(label or "").strip()
    if text.startswith("LIVE "):
        return f"LIVE sim · {text[5:]}"
    return f"Sim · {text}" if text else "Sim"


def _compact_pregame_facts(
    *,
    away_abbr: str,
    home_abbr: str,
    team_projection: dict,
    total_distribution: dict,
    volume_projection: dict | None,
    betting: dict,
    scoreline_probabilities: Any,
) -> dict[str, Any] | None:
    """The four facts the PREGAME compact strip card shows below the team
    rows: BTTS, the goals line, the corners line, and the top simulated
    scoreline. All four are already computed for the full card's tiles
    (`_market_tiles`) and headline section (`_scoreline_section`) -- this is
    a SHORTER read of the same fields, not a second computation, so the
    compact card can never disagree with the full one it links to.

    Returns None (not a dict of dashes) when nothing is simulated yet, so the
    template can omit the whole block rather than render four empty facts.
    """
    away_total = _safe_float(team_projection.get("away_mean"))
    home_total = _safe_float(team_projection.get("home_mean"))
    if away_total is None and home_total is None:
        return None

    # --- BTTS: market price if captured, else the model's own read. Same
    # preference order as the tile, so the compact card and the full card
    # never show opposite answers for the same match. ---
    btts_p = _safe_float((betting or {}).get("p_btts_yes"))
    if btts_p is None:
        btts_p = _safe_float((total_distribution or {}).get("both_teams_scored_probability"))
    btts_text = ("Yes" if btts_p >= 0.5 else "No") if btts_p is not None else None

    # --- Goals: the market's own total line, sided by whichever way the
    # model leans. Mirrors tile 2's selection exactly. No market line means
    # no "o"/"u" -- a line this card did not capture must not look captured.
    total_line = _safe_float(betting.get("total"))
    model_total = _safe_float(team_projection.get("total_mean"))
    if total_line is not None:
        side = "o" if (model_total is not None and model_total > total_line) else "u"
        goals_text = f"{side}{total_line:g}"
    elif model_total is not None:
        goals_text = f"{_fmt_num(model_total, 1)} proj"
    else:
        goals_text = None

    # --- Corners: same pattern, reading `volume_projection` (NOT
    # `team_projection` -- see `_market_tiles`'s corners tile for the bug this
    # avoided: corners silently never rendered when read from the wrong dict). ---
    vp = volume_projection or {}
    vp_home, vp_away = _safe_float(vp.get("home_corners")), _safe_float(vp.get("away_corners"))
    corners_total = (vp_home + vp_away) if (vp_home is not None and vp_away is not None) else None
    corners_line = _safe_float((betting or {}).get("corners_total"))
    if corners_line is not None:
        side = "o" if (corners_total is not None and corners_total > corners_line) else "u"
        corners_text = f"{side}{corners_line:g}"
    elif corners_total is not None:
        corners_text = f"{_fmt_num(corners_total, 1)} proj"
    else:
        corners_text = None

    # --- Top sim score: the single most likely exact scoreline, away-first
    # to match the card's own header order (see `_scoreline_section`). ---
    top_score = None
    if isinstance(scoreline_probabilities, dict) and scoreline_probabilities:
        ranked = sorted(
            ((str(k), _safe_float(v)) for k, v in scoreline_probabilities.items()),
            key=lambda item: item[1] or 0.0,
            reverse=True,
        )
        for key, prob in ranked:
            if prob is None or "-" not in key:
                continue
            home_goals, _, away_goals = key.partition("-")
            home_goals, away_goals = home_goals.strip(), away_goals.strip()
            # Both sides must actually be goal counts. `key.partition("-")`
            # splits on the FIRST hyphen, so a key with more than one (never
            # produced by the sim, but this reads whatever the payload sends)
            # silently parsed as a scoreline instead of being rejected --
            # caught by a test using a deliberately adversarial key.
            if not (home_goals.isdigit() and away_goals.isdigit()):
                continue
            top_score = {
                "text": f"{away_abbr} {away_goals} - {home_abbr} {home_goals}",
                "pct": _fmt_pct(prob),
                # Ints alongside the display string, read by
                # `_compact_final_reconciliation` -- re-parsing "AWY 1 - HME 1"
                # back into numbers would be more fragile than keeping the
                # values that built it in the first place.
                "home_goals": int(home_goals),
                "away_goals": int(away_goals),
            }
            break

    if btts_text is None and goals_text is None and corners_text is None and top_score is None:
        return None

    return {
        "away_total": _fmt_num(away_total, 1) if away_total is not None else None,
        "home_total": _fmt_num(home_total, 1) if home_total is not None else None,
        "btts": btts_text,
        "goals": goals_text,
        "corners": corners_text,
        "top_score": top_score,
        # RAW values alongside the display text, read by
        # `_compact_final_reconciliation` once the match is over to grade
        # against the ACTUAL result. The pregame template reads only the
        # text fields above; these are private to this pair of functions.
        "_goals_line": total_line,
        "_corners_line": corners_line,
    }


def _actual_corners_total(match_box: dict | None) -> float | None:
    """Total corners from the real box score, or None if ESPN never reported
    it. Reads the SAME `"Corners"` stat label `_squad_box_sections` renders
    from `wonCorners` -- see `ingestion/espn_match_box.py::_TEAM_STATS`."""
    teams = (match_box or {}).get("teams") or {}
    home = _safe_float(((teams.get("home") or {}).get("stats") or {}).get("Corners"))
    away = _safe_float(((teams.get("away") or {}).get("stats") or {}).get("Corners"))
    if home is None or away is None:
        return None
    return home + away


def _compact_final_reconciliation(
    *,
    away_abbr: str,
    home_abbr: str,
    away_score: Any,
    home_score: Any,
    match_box: dict | None,
    pregame_facts: dict | None,
) -> dict[str, Any] | None:
    """How the pregame read (BTTS / goals / corners / top score) actually
    played out, for the FINAL compact card.

    Every fact GRADES against a real market line where one was captured
    (`_goals_line`/`_corners_line` on `pregame_facts`), never against a
    fabricated one -- a "proj" fact with no market line is shown as
    projected-vs-actual with no hit/miss verdict, because there was no line
    to have hit or missed. Same rule `_compact_pregame_facts` and
    `_market_tiles` already follow for an uncaptured market.
    """
    if not pregame_facts:
        return None
    away_goals, home_goals = _safe_float(away_score), _safe_float(home_score)
    if away_goals is None or home_goals is None:
        return None
    total_goals = away_goals + home_goals

    facts: list[dict[str, Any]] = []

    # --- BTTS ---
    if pregame_facts.get("btts") is not None:
        actual_btts = "Yes" if (away_goals > 0 and home_goals > 0) else "No"
        facts.append({
            "label": "BTTS", "projected": pregame_facts["btts"], "actual": actual_btts,
            "hit": actual_btts == pregame_facts["btts"],
        })

    # --- Goals ---
    goals_line = pregame_facts.get("_goals_line")
    if goals_line is not None:
        side = pregame_facts["goals"][:1]  # "o" or "u"
        went_over = total_goals > goals_line
        facts.append({
            "label": "Goals", "projected": pregame_facts["goals"],
            "actual": f"{total_goals:.0f} total",
            "hit": went_over if side == "o" else not went_over,
        })
    elif pregame_facts.get("goals") is not None:
        # Model-only projection, no market line -- report, do not grade.
        facts.append({
            "label": "Goals", "projected": pregame_facts["goals"],
            "actual": f"{total_goals:.0f} total", "hit": None,
        })

    # --- Corners ---
    actual_corners = _actual_corners_total(match_box)
    corners_line = pregame_facts.get("_corners_line")
    if corners_line is not None and actual_corners is not None:
        side = pregame_facts["corners"][:1]
        went_over = actual_corners > corners_line
        facts.append({
            "label": "Corners", "projected": pregame_facts["corners"],
            "actual": f"{actual_corners:.0f} total",
            "hit": went_over if side == "o" else not went_over,
        })
    elif pregame_facts.get("corners") is not None and actual_corners is not None:
        facts.append({
            "label": "Corners", "projected": pregame_facts["corners"],
            "actual": f"{actual_corners:.0f} total", "hit": None,
        })

    # --- Top sim score ---
    top = pregame_facts.get("top_score")
    if top is not None:
        hit = top.get("home_goals") == int(home_goals) and top.get("away_goals") == int(away_goals)
        facts.append({
            "label": "Top sim score",
            "projected": f"{top['text']} ({top['pct']})",
            "actual": f"{away_abbr} {away_goals:.0f} - {home_abbr} {home_goals:.0f}",
            "hit": hit,
        })

    if not facts:
        return None
    graded = [f for f in facts if f["hit"] is not None]
    return {
        "facts": facts,
        "hits": sum(1 for f in graded if f["hit"]),
        "graded": len(graded),
    }


def _squad_box_sections(
    *,
    squad_props: list,
    prop_picks: dict,
    away_team: str,
    home_team: str,
    away_abbr: str,
    home_abbr: str,
    live_state: dict | None,
) -> list:
    """One stat table per side, every player the sim published.

    THE DATA WAS ALREADY THERE AND ON THE WRONG SIDE OF A TRUNCATION.
    `cards.py` read `match["top_props"]`, which the artifact builder caps at
    EIGHT. The full roster lives at the payload's TOP level as
    `player_props` -- 28 players for COV@ARS on 2026-08-21, each with 13
    fields including the `_if_playing` variants and `expected_minutes_share`.
    `/soccer/<league>/props` has been reading that key all along; the card
    never did. Measured 2026-08-20: MLB's box tab carries 566 leaf values
    (full batting and pitching lines, real and simulated) against soccer's
    30.

    Columns mirror what MLB's box actually shows -- identity, then a row of
    numbers -- rather than the name/detail/value list, which could only ever
    surface three of thirteen fields.

    `Odds`/`Edge` come from the same `build_soccer_picks` join the props page
    and the prop tiles use, so a player's edge reads identically wherever it
    appears on the card.
    """
    if not squad_props:
        return []
    columns = ["Player", "Pos", "Min%", "xSh", "xSOT", "Scorer%", "Odds", "Edge"]
    sections = []
    for side, team_name, abbr in (("away", away_team, away_abbr), ("home", home_team, home_abbr)):
        rows = [row for row in squad_props if isinstance(row, dict) and str(row.get("side") or "") == side]
        if not rows:
            # Stated, not hidden. Soccer's player coverage is genuinely
            # one-sided for some fixtures -- all 28 rows for COV@ARS are
            # Arsenal players, none Coventry. An empty column that says
            # nothing is indistinguishable from a rendering bug.
            sections.append(
                {
                    "chip": "Sim",
                    "kind": "projection",
                    "title": f"{abbr} squad projections",
                    "body": f"No player projections were published for {team_name} in this match.",
                    "rows": [],
                }
            )
            continue
        rows.sort(key=lambda row: _safe_float(row.get("anytime_scorer_probability")) or 0.0, reverse=True)
        table_rows = []
        for row in rows:
            pick = prop_picks.get(_normalize_player_name(row.get("player_name"))) or {}
            edge = _safe_float(pick.get("edge"))
            table_rows.append(
                [
                    str(row.get("player_name") or "Player").strip(),
                    str(row.get("position") or "-").strip() or "-",
                    _fmt_pct(row.get("expected_minutes_share")),
                    _fmt_num(row.get("expected_shots"), 2),
                    _fmt_num(row.get("expected_shots_on_target"), 2),
                    _fmt_pct(row.get("anytime_scorer_probability")),
                    _fmt_odds(pick.get("price")) or "-",
                    f"{edge * 100.0:+.1f}%" if edge is not None else "-",
                ]
            )
        sections.append(
            {
                # ALWAYS "Sim", including while a match is in play. The chip
                # used to be derived from whether a live-state object existed,
                # so a live match labelled this projection panel "Live" -- a
                # simulated number wearing an actuals label.
                "chip": "Sim",
                "kind": "projection",
                "title": f"{abbr} squad projections",
                "body": (
                    f"{len(table_rows)} {team_name} players. Expected minutes share, shots, shots on "
                    "target and anytime-scorer probability from the sim, against the captured price."
                ),
                "columns": columns,
                "table_rows": table_rows,
                "rows": [],
            }
        )
    return sections


def _scoreline_section(scoreline_probabilities: Any, *, away_abbr: str, home_abbr: str) -> dict | None:
    """The most likely exact scorelines.

    `scoreline_probabilities` is published on every simulated match (25
    entries for COV@ARS) and was read by NOTHING on the card. For a sport
    whose correct-score market is a headline market, that is the single
    highest-signal artifact field going unused.

    The keys are `"home-away"` -- confirmed against the payload, where the
    3.24-total Arsenal-favourite match peaks at "3-0" 14.0% and "2-0" 12.7%,
    which is a home-heavy distribution as it must be. Rendered
    away-first to match the card's `AWAY @ HOME` header, so the same match
    never reads in two orders on one card.
    """
    if not isinstance(scoreline_probabilities, dict) or not scoreline_probabilities:
        return None
    ranked = sorted(
        ((str(k), _safe_float(v)) for k, v in scoreline_probabilities.items()),
        key=lambda item: item[1] or 0.0,
        reverse=True,
    )
    table_rows = []
    for key, prob in ranked[:10]:
        if prob is None or "-" not in key:
            continue
        home_goals, _, away_goals = key.partition("-")
        home_goals, away_goals = home_goals.strip(), away_goals.strip()
        # Both sides must be goal counts -- see the identical guard in
        # `_compact_pregame_facts`, added the same session after a test with
        # a deliberately adversarial key exposed the unguarded version
        # silently "parsing" the first hyphen of an unrelated string.
        if not (home_goals.isdigit() and away_goals.isdigit()):
            continue
        table_rows.append(
            [
                f"{away_abbr} {away_goals} - {home_abbr} {home_goals}",
                _fmt_pct(prob),
            ]
        )
    if not table_rows:
        return None
    covered = sum(prob or 0.0 for _, prob in ranked[:10])
    return {
        "kicker": "Correct score",
        "title": "Most likely scorelines",
        "body": f"Top {len(table_rows)} exact scores from the sim, {_fmt_pct(covered)} of all simulated outcomes.",
        "columns": ["Scoreline", "Prob"],
        "table_rows": table_rows,
        "rows": [],
    }


def _momentum_chart(
    momentum: dict[str, Any] | None,
    *,
    away_abbr: str,
    home_abbr: str,
    match_box: dict[str, Any] | None = None,
    home_team: str = "",
) -> dict[str, Any] | None:
    """Momentum as CHART DATA, not a pre-rendered string.

    The first version emitted a Unicode block sparkline inside a label/value
    table row, which rendered as text in the box grid far down the card. That
    is the wrong shape twice over: momentum is a SHAPE (the whole reason it is
    readable at a glance on FotMob/AiScore), and a table row cannot carry one.

    Emits normalised points so the template draws an inline SVG area -- home
    above the axis, away below, matching the panel the user reads manually.
    `y` is already scaled to [-1, 1] against the match's own peak, so the
    template does no arithmetic and the curve is comparable within a match
    rather than against an arbitrary absolute scale.
    """
    if not isinstance(momentum, dict) or momentum.get("supported") is not True:
        return None
    series = momentum.get("series")
    current = momentum.get("current")
    if not isinstance(series, list) or not series or current is None:
        return None

    pts = [
        (float(p.get("t") or 0.0), float(p.get("v") or 0.0))
        for p in series
        if isinstance(p, dict)
    ]
    if not pts:
        return None
    peak = max(1e-6, max(abs(v) for _, v in pts))
    # FIXED 0-90 AXIS, not "stretch to the last sample".
    #
    # `span = pts[-1][0]` normalised x to whatever the latest sample was, so a
    # chart at the 15th minute filled the full width exactly like one at the
    # 85th. The trace was readable and told you NOTHING about where in the
    # match you were -- which is half of what the panel is for. 5400s is
    # nominal full time; stoppage runs past 100 and is clamped so a 90+7 sample
    # sits at the right edge rather than off the canvas.
    _FULL_MATCH_SECONDS = 5400.0

    # GOAL MARKS. `clock_seconds` is on every goal record, so these sit on the
    # same axis as the trace rather than being evenly spaced decoration. A goal
    # is the event the momentum build-up is supposed to precede, so showing
    # both together is what makes the panel checkable by eye.
    goal_marks: list[dict[str, Any]] = []
    box = match_box if isinstance(match_box, dict) else {}
    for goal in (box.get("goals") if isinstance(box.get("goals"), list) else []):
        if not isinstance(goal, dict):
            continue
        secs = _safe_float(goal.get("clock_seconds"))
        if secs is None:
            continue
        scored_by_home = str(goal.get("team") or "").strip() == str(home_team).strip()
        goal_marks.append({
            "x": round(min(100.0, 100.0 * secs / 5400.0), 2),
            "home": scored_by_home,
            "clock": str(goal.get("clock") or "").strip(),
            "scorer": str(goal.get("scorer") or "").strip(),
            "own_goal": bool(goal.get("own_goal")),
        })

    side = home_abbr if float(current) > 0 else (away_abbr if float(current) < 0 else None)
    strength = abs(float(current))
    # Thresholds are FotMob's OWN 0-100 momentum scale, not tuned by eye. The
    # 2026-08-22 deep dive measured goal-rate lift by band on this exact scale
    # (holdout, 5,552 matches): <40 carries no lift at all (0.93-0.99x of
    # clock-expected), 40-60 is weak (1.07x), 60-80 real (1.19x), 80+ strong
    # (1.23x). Below 40 this reads "Balanced" even when `current` is nonzero,
    # because a confident-sounding label on a band with no measured lift would
    # be a stronger claim than the data supports. `momentum.py`'s ESPN proxy
    # is NOT the source feeding `current` any more -- see `fotmob_momentum.py`
    # and `docs/ai_context/todo.md` #518; these bands are meaningless against
    # that proxy's unbounded scale and must not be reused if it ever is.
    if strength < 40.0:
        label = "Balanced"
    elif strength < 60.0:
        label = f"{side} shading it"
    elif strength < 80.0:
        label = f"{side} on top"
    else:
        label = f"{side} pressing hard"

    return {
        "label": label,
        # Booleans, not a string the template has to compare against an abbr.
        # The head colours a dot by side, and re-deriving "is this the home
        # team" from `label` would mean parsing a sentence.
        "side_is_home": side == home_abbr,
        "side_is_away": side == away_abbr,
        "home_abbr": home_abbr,
        "away_abbr": away_abbr,
        "events": momentum.get("events") or 0,
        # x in [0,100], y in [-1,1] (positive = home). The template maps y to
        # pixels; keeping the sign here means the template never has to know
        # which way is up.
        "points": [
            {"x": round(min(100.0, 100.0 * t / _FULL_MATCH_SECONDS), 2), "y": round(v / peak, 4)}
            for t, v in pts
        ],
        # Where "now" is on that axis, so the trace ending mid-canvas reads as
        # a match in progress rather than as truncated data.
        "now_x": round(min(100.0, 100.0 * (pts[-1][0] or 0.0) / _FULL_MATCH_SECONDS), 2),
        # Half-time, as a tick the eye can anchor on.
        "half_x": 50.0,
        "goals": goal_marks,
    }


def _momentum_section(
    momentum: dict[str, Any] | None,
    *,
    away_abbr: str,
    home_abbr: str,
) -> list[dict[str, Any]]:
    """Attack momentum as a card section -- the live-lens read of who is on top.

    The panel the user tracks manually on FotMob/AiScore, computed from OUR OWN
    ESPN commentary (`features/momentum.py`). Signed home-positive, so the
    label has to name a TEAM rather than print a number nobody can orient: a
    bare "+2.4" is unreadable without knowing which way is up.

    A SPARKLINE, not a chart. The board renders text rows, so the series is
    drawn with block characters -- enough to see a sustained excursion, which
    is the thing that matters, without inventing a plotting layer.

    Returns [] when there is no reading. An absent series and a flat one are
    different states and must not render identically -- the reason
    `poll_soccer_live_state._momentum_block` carries a stated `reason`.
    """
    if not isinstance(momentum, dict) or momentum.get("supported") is not True:
        return []
    series = momentum.get("series")
    current = momentum.get("current")
    if not isinstance(series, list) or not series or current is None:
        return []

    values = [float(p.get("v") or 0.0) for p in series if isinstance(p, dict)]
    if not values:
        return []
    peak = max(1e-6, max(abs(v) for v in values))
    # Eight levels, mid-band = neutral. Home above, away below.
    blocks = "▁▂▃▄▅▆▇█"
    spark = "".join(
        blocks[min(len(blocks) - 1, int((v / peak + 1.0) / 2.0 * (len(blocks) - 1)))]
        for v in values[-45:]
    )

    side = home_abbr if float(current) > 0 else (away_abbr if float(current) < 0 else "level")
    strength = abs(float(current))
    # Bands, not a raw number: the scale is arbitrary (weighted events under
    # exponential decay), so an unlabelled magnitude invites false precision.
    if strength < 1.0:
        label = "balanced"
    elif strength < 2.5:
        label = f"{side} edging it"
    elif strength < 5.0:
        label = f"{side} on top"
    else:
        label = f"{side} pressing hard"

    return [{
        "chip": "Live lens",
        "kind": "actual",
        "title": "Attack momentum",
        "rows": [
            {"label": "Now", "value": label},
            {"label": f"{away_abbr} ← last 45m → {home_abbr}", "value": spark},
            {"label": "Pressure events", "value": str(momentum.get("events") or 0)},
        ],
    }]



def _player_box_sections(
    match_box: dict[str, Any],
    *,
    away_abbr: str,
    home_abbr: str,
    final: bool,
    state_key: str,
) -> list[dict[str, Any]]:
    """The REAL per-player lines -- one table per side.

    Every number in these tables was RECORDED by the match feed. The sim's
    per-player numbers are a different section (`_squad_box_sections`), with a
    different title, a different chip and `kind: "projection"`. They are never
    merged into one grid and never share a column: a projected value sitting in
    a column a reader takes for actuals is the failure mode this platform has
    already paid for.

    One table per side rather than one combined table, matching
    `_squad_box_sections` and MLB's box tab -- a combined grid is ~44 rows and
    reads as an undifferentiated list.

    Empty states are STATED and say WHICH state they are. Pre-match, in-play
    with no rosters yet, and finished-but-the-feed-published-nothing are three
    different facts and must not render identically (or as a blank grid).
    """
    players = match_box.get("players") if isinstance(match_box.get("players"), dict) else {}
    kicker = "Final" if final else "Live"
    chip = "Final box" if final else "Live box"
    any_rows = any(
        (players.get(side) or {}).get("players") for side in ("home", "away") if isinstance(players.get(side), dict)
    )
    if not any_rows:
        # The summary exists (we have team stats or goals) but carries no
        # `rosters` block. Name the reason rather than printing an empty grid.
        if state_key == "in":
            body = (
                "The match feed has not published lineups for this match yet, so there is no "
                "per-player line. Nothing below it is a substitute: the squad projections are "
                "the simulation's, not results."
            )
        else:
            body = (
                "The match feed published no per-player rows for this match, so no actual "
                "player line exists for it. The squad projections below are the simulation's."
            )
        return [
            {
                "kicker": kicker,
                "chip": chip,
                "kind": "actual",
                "title": "Player box",
                "body": body,
                "rows": [],
            }
        ]

    clock_seconds = _safe_float(match_box.get("clock_seconds"))
    as_of = ""
    if not final and clock_seconds:
        as_of = f" As of {int(clock_seconds // 60)}'."

    columns = ["Player", "Pos", "Role", "Min", "G", "A", "Sh", "SOT"]
    sections: list[dict[str, Any]] = []
    for side, abbr in (("away", away_abbr), ("home", home_abbr)):
        bucket = players.get(side) if isinstance(players.get(side), dict) else {}
        team_name = str(bucket.get("team") or abbr)
        roster = [row for row in (bucket.get("players") or []) if isinstance(row, dict)]
        appeared = [row for row in roster if row.get("appeared")]
        if not appeared:
            sections.append(
                {
                    "kicker": kicker,
                    "chip": chip,
                    "kind": "actual",
                    "title": f"{abbr} player box",
                    "body": (
                        f"The match feed lists {len(roster)} {team_name} players but records none of "
                        "them as having entered the match yet."
                    ),
                    "rows": [],
                }
            )
            continue
        # Starters first, then by minutes played -- the order a box score is
        # read in. `minutes` is never None here (`appeared` guarantees it).
        appeared.sort(key=lambda row: (0 if row.get("starter") else 1, -(_safe_float(row.get("minutes")) or 0.0)))
        table_rows = []
        for row in appeared:
            table_rows.append(
                [
                    str(row.get("player_name") or "Player").strip(),
                    str(row.get("position") or "-").strip() or "-",
                    "XI" if row.get("starter") else "Sub",
                    _fmt_num(row.get("minutes"), 0),
                    _fmt_num(row.get("goals"), 0),
                    _fmt_num(row.get("assists"), 0),
                    _fmt_num(row.get("shots"), 0),
                    _fmt_num(row.get("shots_on_target"), 0),
                ]
            )
        unused = len(roster) - len(appeared)
        bench_note = f" {unused} named substitute{'s' if unused != 1 else ''} did not appear." if unused > 0 else ""
        sections.append(
            {
                "kicker": kicker,
                "chip": chip,
                "kind": "actual",
                "title": f"{abbr} player box",
                "body": (
                    f"{len(table_rows)} {team_name} players who appeared. Minutes, goals, assists, "
                    "shots and shots on target as recorded by the match feed -- not projected."
                    f"{bench_note}{as_of}"
                ),
                "columns": columns,
                "table_rows": table_rows,
                "rows": [],
            }
        )
    return sections


def _match_box_sections(
    match_box: dict[str, Any] | None,
    *,
    away_abbr: str,
    home_abbr: str,
    final: bool,
    state: str | None = None,
) -> list[dict[str, Any]]:
    """The REAL box score -- what happened -- as card sections.

    MLB's box tab renders both a "Live / final box" (real batting and pitching
    lines) and a "Sim box" (means). Soccer rendered only the sim's squad
    projection, so a finished match's card could not tell you the score, the
    scorers, or a single thing either team actually did. The ESPN numbers
    existed the whole time; nothing shaped them for a card. See
    `ingestion/espn_match_box.py`.

    Returns [] rather than a placeholder when there is no reading AND no state
    to name, so the card falls through to its own empty state instead of
    rendering an authoritative-looking table of dashes.

    `state` is the card's effective status state (`pre`/`in`/`post`). It is
    what separates the four honest cases:

    * `pre`  -- no actuals exist yet. NO actuals section at all; the card shows
      the sim's projections, correctly labelled as projections.
    * `in`   -- partial actuals; minutes are cut at the live clock.
    * `post` -- complete actuals.
    * `in`/`post` with NO summary -- the feed failed or has not answered. A
      STATED empty section, because a finished match with no box is a fact
      worth showing, and silence there is indistinguishable from a bug.
    """
    state_key = str(state or "").strip().lower()
    if state_key == "pre":
        # Nothing has happened yet. An "actuals" panel here could only ever be
        # empty, and an empty actuals panel beside a populated projection panel
        # invites reading the projection as the result.
        return []
    if not isinstance(match_box, dict) or not match_box:
        if state_key in {"in", "post"}:
            return [
                {
                    "kicker": "Final" if final else "Live",
                    "chip": "Final box" if final else "Live box",
                    "kind": "actual",
                    "title": "Player box",
                    "body": (
                        "No match-feed summary has been returned for this match, so there is no "
                        "actual box score to show"
                        + (" for this finished match." if state_key == "post" else " yet.")
                        + " Anything below this point is the simulation's projection."
                    ),
                    "rows": [],
                }
            ]
        return []
    sections: list[dict[str, Any]] = []
    kicker = "Final" if final else "Live"
    chip = "Final box" if final else "Live box"

    goals = match_box.get("goals") if isinstance(match_box.get("goals"), list) else []
    goal_rows = []
    for goal in goals:
        if not isinstance(goal, dict):
            continue
        scorer = str(goal.get("scorer") or "").strip()
        if not scorer:
            continue
        if goal.get("own_goal"):
            scorer = f"{scorer} (OG)"
        clock = str(goal.get("clock") or "").strip()
        goal_rows.append([clock or "-", scorer, str(goal.get("team") or "").strip() or "-"])
    if goal_rows:
        sections.append(
            {
                "kicker": kicker,
                "chip": chip,
                "kind": "actual",
                "title": "Goals",
                "body": f"{len(goal_rows)} goal{'s' if len(goal_rows) != 1 else ''} as played, in order.",
                "columns": ["Min", "Scorer", "Team"],
                "table_rows": goal_rows,
                "rows": [],
            }
        )

    teams = match_box.get("teams") if isinstance(match_box.get("teams"), dict) else {}
    away_stats = (teams.get("away") or {}).get("stats") if isinstance(teams.get("away"), dict) else None
    home_stats = (teams.get("home") or {}).get("stats") if isinstance(teams.get("home"), dict) else None
    if isinstance(away_stats, dict) and isinstance(home_stats, dict):
        # Ordered by the WRITER's list, not by dict iteration over one side --
        # a stat ESPN reported for only one team would otherwise silently
        # reorder the table or drop out of it.
        labels = [label for label in away_stats if label in home_stats]
        stat_rows = [[label, str(away_stats[label]), str(home_stats[label])] for label in labels]
        if stat_rows:
            sections.append(
                {
                    "kicker": kicker,
                    "chip": chip,
                    "kind": "actual",
                    "title": "Match stats",
                    "body": "Team totals from the match feed, not the simulation.",
                    "columns": ["Stat", away_abbr, home_abbr],
                    "table_rows": stat_rows,
                    "rows": [],
                }
            )
    sections.extend(
        _player_box_sections(
            match_box,
            away_abbr=away_abbr,
            home_abbr=home_abbr,
            final=final,
            state_key=state_key,
        )
    )
    return sections


def _effective_state_with_box(status_state: Any, kickoff: Any, match_box: dict[str, Any] | None) -> str:
    """`_effective_status_state`, but a FRESH per-match reading may correct it.

    THE FAILURE THIS FIXES, measured on production 2026-08-20 21:45Z, minutes
    after the card fix went live. `/soccer/api/cards?date=2026-08-20` served
    Alaves @ Rayo Vallecano with NO score, three hours after it finished 1-1 --
    while `match_box` in the same request's own `live_state_2026-08-20.json`
    carried `final: true`, `detail: 'FT'`, `1-1`, both goals and full team
    stats, written 90 seconds earlier.

    THE CAUSE IS NOT THE SCORE PATH, IT IS THE STATE PATH. The state came from
    `recommendations_2026-08-20.json`, and web was reading the GIT-TRACKED
    MIRROR of that file -- `generated_at 2026-07-20T21:33:36`, a month stale,
    `status_state: "pre"`, `live_home_score: "0"`. Every score source is gated
    on `effective_state`, correctly, so a stale `"pre"` locked out a reading
    that was sitting on the same disk and was current. `CLAUDE.md` says the
    git-tracked trees are "a cold-start safety net ... not a snapshot of what
    production computed"; this is that, deciding a live surface.

    So the freshest, most specific reading is allowed to say the match has
    started. `match_box.status_state` is ESPN's own scoreboard state for that
    exact event id, written by `poll_soccer_live_state` on its last tick.

    NEVER PAST THE SAME GUARDS -- but there is now ONE of them, not two.
    This said "ONLY EVER AN UPGRADE ... it cannot downgrade a started match
    (`in`/`post` returns immediately)" until `28e55d86` narrowed the early
    return to `post` alone, and the old wording survived the change. It was
    false for two weeks and it is what made a since-corrected test look
    load-bearing. **`post` is terminal and never returns to `in`; `in` ->
    `post` is the match ENDING, not a downgrade** -- the reasoning, and the
    production measurement behind it, are on that branch below.

    The chosen value is put back through `_effective_status_state`, so the
    kickoff refusal still applies -- a `post` whose kickoff is days away is
    still refused, whichever source claimed it. A fixture that has not kicked
    off has no `match_box` entry at all (the poller writes only `in` and
    `post`), so this cannot invent a state for one.

    The `STATE_UPGRADED_FROM_MATCH_BOX` log token keeps the older word on
    purpose: it is a production string, and every correction it reports is
    still a stale artifact being overtaken by a fresher reading.
    """
    # A MATCH ESPN SAYS WAS NOT PLAYED IS NEVER FINAL, whichever source claimed
    # it. Checked before the terminal rule below on purpose: ESPN files a
    # postponement under `post`, so the artifact and a box written before
    # `espn_lineups.UNPLAYED_STATE` existed both say `post` for it. Measured
    # 2026-09-16: ATH @ LEV `401882870` served as `0-0 FINAL` on the chip after
    # ESPN moved it to STATUS_POSTPONED. This is a refusal, not a new result --
    # `"void"` is neither `in` nor `post`, so no score or final head renders.
    if str(status_state or "").strip().lower() == UNPLAYED_STATE or record_is_unplayed(match_box):
        return UNPLAYED_STATE
    state = _effective_status_state(status_state, kickoff)
    # FINAL IS TERMINAL. A match the artifact already calls finished is never
    # moved back to live, whatever any other source says -- the same rule
    # `board_enrichment.attach_live_game_state` states for MLB. Final only ever
    # becomes wrong in one direction.
    if state == "post":
        return state
    if not isinstance(match_box, dict):
        return state
    box_state = str(match_box.get("status_state") or "").strip().lower()
    if box_state not in {"in", "post"}:
        return state
    # `in` -> `post` IS ALLOWED, and its absence was a real defect.
    #
    # This used to return immediately for BOTH `in` and `post`, so a match the
    # artifact still called live could never be corrected once it ended.
    # Measured on production 2026-08-22 16:5xZ: **8 of 15 cards showing a LIVE
    # head were finished matches** -- WAT@WXM, CHA@WHU, SHU@SWA, STK@SOU and
    # others, each carrying `match_box.final: true`, `status_state: "post"`,
    # clock frozen at `90'+7'`. The poller was right (it had already moved them
    # out of `games[]`); the card was stale and rendered a live scoreline and a
    # running clock on a match that had ended.
    #
    # `in` -> `post` is the match ENDING, not a downgrade. The guard that
    # matters is the one above: `post` never goes back to `in`.
    if state == "in" and box_state != "post":
        return state
    upgraded = _effective_status_state(box_state, kickoff)
    if upgraded != state:
        # Counted where it happens: an upgrade means the artifact was stale,
        # and a silent correction hides that from whoever owns the artifact.
        print(
            f"[soccer_cards] STATE_UPGRADED_FROM_MATCH_BOX artifact={state} "
            f"box={box_state} -> {upgraded} event={match_box.get('event_id')}",
            flush=True,
        )
    return upgraded


def _match_to_game(
    match: dict[str, Any],
    *,
    league: str,
    week: int,
    season: int,
    squad_props: list | None = None,
) -> dict[str, Any]:
    matchup = match.get("matchup") if isinstance(match.get("matchup"), dict) else {}
    home_team = str(matchup.get("home_team") or "Home").strip() or "Home"
    away_team = str(matchup.get("away_team") or "Away").strip() or "Away"
    win_prob = match.get("win_probability") if isinstance(match.get("win_probability"), dict) else {}
    team_projection = match.get("team_projection") if isinstance(match.get("team_projection"), dict) else {}
    total_distribution = match.get("total_distribution") if isinstance(match.get("total_distribution"), dict) else {}
    volume = match.get("volume_projection") if isinstance(match.get("volume_projection"), dict) else {}
    periods = match.get("periods") if isinstance(match.get("periods"), dict) else {}
    top_props = match.get("top_props") if isinstance(match.get("top_props"), list) else []
    event_id = str(match.get("event_id") or match.get("match_id") or "").strip()
    status_state = str(match.get("status_state") or "pre")
    # Resolved ONCE and used for every state-dependent branch below. The live
    # fetch, the score line and the badge previously each re-read the raw
    # `status_state`, so a guard applied to one of them would have left the
    # others still presenting a match its own kickoff says has not started.
    # `match_box` FIRST, and fetched UNCONDITIONALLY, because it is allowed to
    # decide the state -- see `_effective_state_with_box`. It is a dict lookup
    # in a payload `live_state_payload` has already loaded, so asking for it on
    # every match costs nothing.
    match_box = _match_box_state(league, str(match.get("date") or "")[:10], event_id)
    # `games` holds only matches IN PLAY (`poll_soccer_live_state` keeps that
    # separate from `match_box` on purpose, so a finished match cannot present
    # a settled result as live). So this is None for pregame and final
    # fixtures, and the momentum section correctly renders on neither.
    live_game = _live_state_entry(league, str(match.get("date") or "")[:10], event_id, "games")
    effective_state = _effective_state_with_box(status_state, match.get("kickoff"), match_box)
    live_state = _live_match_state(league, str(match.get("date") or "")[:10], event_id) if effective_state == "in" else None

    betting = _market_data_for_match(league, str(match.get("date") or "")[:10], home_team, away_team)
    # Additive: BTTS/corners come from a DIFFERENT capture than picks, so they
    # are merged rather than replacing anything `_market_data_for_match` set.
    betting.update(
        _game_event_market_data(league, str(match.get("date") or "")[:10], home_team, away_team)
    )
    prop_picks = _prop_picks_by_player(league, week, season)
    # TWO SOURCES, most-trusted first, and BOTH are real readings.
    #
    # 1. The live poller's `live_state` (`score_home`/`score_away`), rebuilt
    #    from ESPN's own keyEvents feed. Freshest, and the only one that moves
    #    between artifact rebuilds -- but it exists ONLY while a match is `in`
    #    progress, because `poll_soccer_live_state` fetches `statuses={"in"}`.
    # 2. The recommendations artifact's `live_{side}_score`, which is ESPN's
    #    scoreboard score and is the ONLY source that covers a FINAL match.
    #    See `_artifact_score` for why the earlier "it's a placeholder"
    #    reading was wrong, and what the real defect was.
    #
    # Both are gated on `effective_state`, so a `pre` fixture publishes NO
    # score and the card renders its empty state rather than a fabricated
    # 0-0 -- the failure Lane F removed from seven other sites in
    # `game_board_contract.py`, and the one `d9a23a38` reintroduced here by
    # gating the score STRING while leaving the score FIELDS ungated.
    home_score = _real_live_score(live_state, "home")
    away_score = _real_live_score(live_state, "away")
    if home_score is None and away_score is None:
        # `match_box` carries `score_home`/`score_away` in the same shape, so
        # `_real_live_score` reads it unchanged -- including coercing ESPN's
        # stringly-typed '1' to a real int.
        home_score = _real_live_score(match_box, "home")
        away_score = _real_live_score(match_box, "away")
    if home_score is None and away_score is None:
        home_score = _artifact_score(match, "home", effective_state)
        away_score = _artifact_score(match, "away", effective_state)

    summary = (
        f"Projected {away_team} {_fmt_num(team_projection.get('away_mean'), 1)} @ {home_team} "
        f"{_fmt_num(team_projection.get('home_mean'), 1)} (total {_fmt_num(team_projection.get('total_mean'), 1)}). "
        f"Win prob: {home_team} {_fmt_pct(win_prob.get('home'))} / Draw {_fmt_pct(win_prob.get('draw'))} / "
        f"{away_team} {_fmt_pct(win_prob.get('away'))}."
    )

    # Computed once, as a local, so the FINAL card's reconciliation
    # (`_compact_final_reconciliation` below) can grade against the exact
    # same pregame facts the PREGAME card showed -- not a second read of
    # `team_projection`/`betting` that could drift from what was displayed
    # before kickoff.
    compact_pregame_facts = _compact_pregame_facts(
        away_abbr=_abbr(away_team, league),
        home_abbr=_abbr(home_team, league),
        team_projection=team_projection,
        total_distribution=total_distribution,
        volume_projection=volume,
        betting=betting,
        scoreline_probabilities=match.get("scoreline_probabilities"),
    )

    return {
        "gamePk": event_id or f"{league}_{match.get('date')}_{home_team}_{away_team}".replace(" ", "_"),
        "event_id": event_id,
        "league": league,
        "league_display": league_display_name(league),
        "away": {
            "abbr": _abbr(away_team, league),
            "name": away_team,
            "score": away_score,
            "href": _team_roster_href(away_team, league),
            "logo_url": _team_logo_url(away_team, league),
            "primary_color": _team_primary_color(away_team, league),
            "secondary_color": _team_secondary_color(away_team, league),
        },
        "home": {
            "abbr": _abbr(home_team, league),
            "name": home_team,
            "score": home_score,
            "href": _team_roster_href(home_team, league),
            "logo_url": _team_logo_url(home_team, league),
            "primary_color": _team_primary_color(home_team, league),
            "secondary_color": _team_secondary_color(home_team, league),
        },
        "card_variant": "soccer_main",
        # `effective_state`, not `status_state`: already guarded above, so these
        # two re-derive nothing and the refusal is logged once per match rather
        # than once per reader.
        "status": _status_label(effective_state, match.get("kickoff")),
        # Structured liveness alongside the display string above. See
        # `_live_state_block`: `status` is prose and every downstream reader
        # wants a dict, which is why soccer sat at 100% `pregame`.
        "live_state": _live_state_block(effective_state, match.get("kickoff"), live_state or match_box),
        # `detail` is the card's "Slate context" slot and every non-live
        # state puts the competition name in it. It used to be overwritten
        # with the score for live/final matches, which both lost the league
        # label and captioned the score with "Slate context". The head now
        # renders `away.score`/`home.score` directly, so this stays constant
        # across states -- one field, one meaning.
        "detail": league_display_name(league),
        # Raw ISO kickoff, distinct from "detail" above (which carries a
        # score/league string, not a timestamp) -- the shared game-chip and
        # home-rail scheduled-status helpers read this key to render a
        # time/date badge; without it soccer's pregame chips render no time
        # or date at all (see game_chip_scoreboard.py's _scheduled_status_token).
        "scheduled_start_utc": match.get("kickoff"),
        "summary": summary,
        "href": f"/soccer/{league}/game/{event_id or 'unknown'}?week={week}&season={season}",
        "href_label": "Open match card",
        "compact_box_line": _box_score_line(
            away_abbr=_abbr(away_team, league),
            home_abbr=_abbr(home_team, league),
            periods=periods,
            team_projection=team_projection,
        ),
        "sim": {
            "score": {"away_mean": team_projection.get("away_mean"), "home_mean": team_projection.get("home_mean")},
            "periods": periods,
            # The same three-way split the tiles below render. Published here
            # so game_board_contract's probability bar reads the SIM rather
            # than falling through to betting.p_home_win, which is the
            # market's implied number -- the UI audit measured the card
            # showing both, ~250px apart, both labelled "home win"
            # (HOME WIN 77.3% in the tiles vs Home win 81.1% in the bar).
            # Carrying the draw is what stops the bar renormalising a
            # three-way market into a two-way one.
            "win_probability": {
                "home": win_prob.get("home"),
                "draw": win_prob.get("draw"),
                "away": win_prob.get("away"),
            },
        },
        "betting": betting,
        "market_tiles": _market_tiles(
            away_abbr=_abbr(away_team, league),
            home_abbr=_abbr(home_team, league),
            win_prob=win_prob,
            total_distribution=total_distribution,
            team_projection=team_projection,
            volume_projection=volume,
            betting=betting,
            top_props=top_props,
            prop_picks=prop_picks,
            live_state_block=_live_state_block(effective_state, match.get("kickoff"), live_state or match_box),
            away_score=away_score,
            home_score=home_score,
        ),
        # Supplied rather than left to `_build_top_play_rows`, whose generic
        # panel-scrape produced rows whose `value` was the MATCHUP STRING and
        # whose real content sat in `name`/`detail` -- so the card rendered
        # "Coventry City @ Arsenal" three times down the value column.
        # `game_board_contract` preserves a non-empty incoming list.
        "shared_headline_section": _scoreline_section(
            match.get("scoreline_probabilities"),
            away_abbr=_abbr(away_team, league),
            home_abbr=_abbr(home_team, league),
        ),
        # PREGAME COMPACT CARD facts (BTTS / goals / corners / top score).
        # Read by `_scoreboard_strip_soccer.html`'s non-live branch only --
        # `shared_momentum` above is the live branch's equivalent slot.
        "shared_compact_pregame": compact_pregame_facts,
        # FINAL COMPACT CARD reconciliation: how each of those four facts
        # actually played out. Grades against the pregame facts computed
        # above, so the two can never disagree about what was projected.
        "shared_final_reconciliation": _compact_final_reconciliation(
            away_abbr=_abbr(away_team, league),
            home_abbr=_abbr(home_team, league),
            away_score=away_score,
            home_score=home_score,
            match_box=match_box,
            pregame_facts=compact_pregame_facts,
        ),
        # CHART DATA for the live panel. Kept separate from the box sections
        # below: those are tables, and a shape rendered as a table row is what
        # made this invisible in the first place.
        "shared_momentum": _momentum_chart(
            live_game.get("momentum") if isinstance(live_game, dict) else None,
            away_abbr=_abbr(away_team, league),
            home_abbr=_abbr(home_team, league),
            # Goals ride the same axis as the trace. `home_team` is the FULL
            # name because that is what the goal record carries -- the abbr
            # would never match and every goal would silently render as away.
            match_box=match_box,
            home_team=home_team,
        ),
        "shared_box_sections": [
            section
            for section in (
                # REAL box first, sim box after -- the same order MLB's box tab
                # uses, and the order that matters: on a finished match what
                # happened outranks what was projected.
                # LIVE-LENS FIRST while a match is in play: who is on top RIGHT
                # NOW outranks both what has happened and what was projected.
                *_momentum_section(
                    live_game.get("momentum") if isinstance(live_game, dict) else None,
                    away_abbr=_abbr(away_team, league),
                    home_abbr=_abbr(home_team, league),
                ),
                *_match_box_sections(
                    match_box,
                    away_abbr=_abbr(away_team, league),
                    home_abbr=_abbr(home_team, league),
                    final=effective_state == "post",
                    state=effective_state,
                ),
                *_squad_box_sections(
                    squad_props=squad_props or [],
                    prop_picks=prop_picks,
                    away_team=away_team,
                    home_team=home_team,
                    away_abbr=_abbr(away_team, league),
                    home_abbr=_abbr(home_team, league),
                    live_state=live_state,
                )
            )
            if section
        ],
        "shared_prop_rows": _prop_rows_with_market(squad_props or top_props, prop_picks),
        "shared_top_play_rows": _top_play_rows(
            away_abbr=_abbr(away_team, league),
            home_abbr=_abbr(home_team, league),
            away_team=away_team,
            home_team=home_team,
            team_projection=team_projection,
            betting=betting,
            win_prob=win_prob,
            volume=volume,
        ),
        "metrics": [
            {"label": "Home win", "value": _fmt_pct(win_prob.get("home"))},
            {"label": "Draw", "value": _fmt_pct(win_prob.get("draw"))},
            {"label": "Away win", "value": _fmt_pct(win_prob.get("away"))},
            {"label": "Total goals", "value": _fmt_num(team_projection.get("total_mean"), 2)},
            {"label": "BTTS", "value": _fmt_pct(total_distribution.get("both_teams_scored_probability"))},
            {"label": "Over 2.5", "value": _fmt_pct(total_distribution.get("over_2_5_probability"))},
        ],
        "panels": [
            {
                "eyebrow": "Match projection",
                "title": f"{away_team} @ {home_team}",
                "body": summary,
                "items": [
                    f"Projected score: {away_team} {_fmt_num(team_projection.get('away_mean'), 1)} - {home_team} {_fmt_num(team_projection.get('home_mean'), 1)}",
                    f"Margin: {_fmt_num(team_projection.get('margin_mean'), 2)} (home perspective)",
                    f"Simulations: {match.get('simulations') or '-'}",
                ],
            },
            _box_score_panel(
                away_team=away_team,
                home_team=home_team,
                away_abbr=_abbr(away_team, league),
                home_abbr=_abbr(home_team, league),
                volume=volume,
                live_state=live_state,
            ),
            _player_box_score_panel(
                away_team=away_team,
                home_team=home_team,
                top_props=top_props,
                live_state=live_state,
            ),
            {
                "eyebrow": "Top prop signals",
                "title": "Anytime scorer / shots leaders",
                "body": "Anytime-goalscorer probability against the captured market price, best edge first.",
                "items": [
                    _prop_line(row, prop_picks.get(_normalize_player_name(row.get("player_name"))))
                    for row in top_props[:5]
                ] or ["No player-prop rows were available for this match."],
            },
        ],
    }


def _week_games_inner(league: str, week: int, season: int) -> list[dict[str, Any]]:
    """The real fixture list for a week (from the schedule artifact),
    enriched with SoccerSim's simulated output where it exists -- a fixture
    on the schedule that hasn't been simulated yet still shows up, as a
    lightweight "not yet simulated" card, instead of silently disappearing.
    """
    fixtures = week_matches(league, season, week)
    if not fixtures:
        return []
    simulated_by_event_id: dict[str, dict[str, Any]] = {}
    # `player_props` is a TOP-LEVEL key, not a per-match one, and it carries
    # the full squad where `match["top_props"]` is capped at eight by the
    # artifact builder. Indexed by match_id here so the card can show what
    # `/soccer/<league>/props` has always shown.
    squad_by_match: dict[str, list[dict[str, Any]]] = {}
    # DATE COUNT AND PAYLOAD COST PER LEAGUE `[2026-08-28]`.
    #
    # `week_games` is 95-99.9% of the cards-context cost (measured 20:24Z:
    # `week_games_s` 23.73 of 25.01 total for belgian_pro_league, 1.24 of 1.30
    # for mls). But the per-GAME cost is wildly uneven -- belgian 23.73s for 12
    # games against mls 1.24s for 15, i.e. ~19x per game for FEWER fixtures --
    # so fixture volume is not the driver.
    #
    # This loop is the candidate: it does one `recommendations_payload` read
    # per date in the league's week, and leagues do not have equal-length
    # weeks. If belgian resolves to many more dates than mls, that is the 19x
    # and it also sizes the request-scoped memo -- the repeats
    # `_SoccerDataProvider.games()` makes are of THESE reads.
    #
    # Counted, not assumed: `week_date_list` is the one input nobody has read.
    _dates = list(week_date_list(league, season, week))
    _wg_t0 = time.monotonic()
    _payload_seconds = 0.0
    _payloads_present = 0
    for date_str in _dates:
        _p_t0 = time.monotonic()
        payload = recommendations_payload(league, date_str) or {}
        _payload_seconds += time.monotonic() - _p_t0
        if payload:
            _payloads_present += 1
        for match in payload.get("matches") if isinstance(payload.get("matches"), list) else []:
            event_id = str(match.get("event_id") or match.get("match_id") or "").strip()
            if event_id:
                simulated_by_event_id[event_id] = match
        for row in payload.get("player_props") if isinstance(payload.get("player_props"), list) else []:
            if not isinstance(row, dict):
                continue
            match_id = str(row.get("match_id") or "").strip()
            if match_id:
                squad_by_match.setdefault(match_id, []).append(row)

    games: list[dict[str, Any]] = []
    for fixture in fixtures:
        event_id = str(fixture.get("event_id") or "").strip()
        simulated = simulated_by_event_id.get(event_id)
        if simulated is not None:
            match_id = str(simulated.get("match_id") or simulated.get("event_id") or "").strip()
            games.append(
                _match_to_game(
                    simulated,
                    league=league,
                    week=week,
                    season=season,
                    squad_props=squad_by_match.get(match_id) or squad_by_match.get(event_id) or [],
                )
            )
        else:
            game = _unsimulated_game(fixture, league=league, week=week, season=season)
            _apply_uefa_projection(game, fixture, league=league)
            games.append(game)
    try:
        _wg_total = time.monotonic() - _wg_t0
        if _wg_total >= _cards_phase_log_threshold_sec():
            print(
                f"[soccer_cards] WEEK_GAMES_DATES league={league} "
                f"total_s={round(_wg_total, 2)} dates={len(_dates)} "
                f"payloads_present={_payloads_present} "
                f"payload_s={round(_payload_seconds, 2)} "
                f"assemble_s={round(_wg_total - _payload_seconds, 2)} "
                f"fixtures={len(fixtures)} games={len(games)} "
                f"week={week} season={season}",
                flush=True,
            )
    except Exception:
        pass
    return games


def week_games(league: str, week: int, season: int) -> list[dict[str, Any]]:
    """`_week_games_inner` under a call-scoped read memo. `[2026-08-29]`

    THE MEMO IS THE POINT, AND ITS LIFETIME IS THIS CALL. `_match_to_game` runs
    once per fixture and each run re-reads the SAME `(league, date)` artifacts:
    measured 2.0 `live_state_payload` + 1.0 `picks_rows` + 1.0
    `game_markets_rows` + 1.0 `_prop_picks_by_player` PER FIXTURE, all with
    identical arguments. On refresh-worker `live_state_payload` resolves through
    the keyvalue store, so those are round trips.

    That is the `assemble_s` block -- 19.49 of a 20.78s call. It is NOT the
    `recommendations_payload` memo this lane tried and retracted; that one was
    `payload_s`, under 7%.

    Nothing is retained past this return, so the 2026-07-24 freeze bug (an
    `@lru_cache` that pinned matches at `status_state="pre"` 0-0 for days)
    cannot recur -- see the CALL-SCOPED READ MEMO block in `sources.py`.
    """
    with soccer_read_scope():
        return _week_games_inner(league, week, season)


# `#565`. THE SOCCER FORWARD-SLATE FAN-OUT, and the ONE key that makes memoising
# it safe.
#
# THE COST, measured on refresh-worker `-fzb6v` 2026-08-26. In one 60-second
# window soccer emitted five `board_contract_begin` lines **12-14 seconds apart**
# with `game_count` 8-11, so **~12.5 s per league-week**.
# `_SoccerDataProvider.games()` (`home.py:6478`) runs `10 leagues x 2 matchdays =
# 20` of these PER DATE, and the candidate pool asks for each board-window date --
# and adjacent dates resolve to the SAME weeks, so it is largely the same 20
# builds repeated. That was 13m25s of a 19m43s board build.
#
# WHY THE OBVIOUS CACHE IS A TRAP, and this comment exists because I built that
# cache first and had to back it out. These payloads carry `live_state`, and
# `game_chip_scoreboard._game_flags` reads it to set each chip's live/final
# state. A plain TTL memo on `(league, week, season)` FREEZES LIVE SOCCER SCORES
# for the TTL -- re-creating the exact staleness `#564` was opened to fix, on the
# same surface, in the same week. Two existing tests caught the symptom; this is
# the cause.
#
# THE KEY INCLUDES THE THING THAT WOULD GO STALE. `scope_2026-08-21_home_request
# _path_compute.md` states the rule outright: *"Any cache here needs a vintage
# key (artifact `generated_at`), not just `game_pk`."* The vintage here is the
# LIVE POLLER'S OWN ARTIFACT: if any match's state moved, the fingerprint moves,
# the key misses, and the context is rebuilt. A cached entry can therefore only
# ever be served while nothing live has changed -- which is precisely when it is
# indistinguishable from a fresh build.
#
# `live_state_payload` is deliberately uncached upstream ("overwritten by the
# poller every cycle") and is ONE `read_json_file` per league, against the 12.5 s
# it guards. That asymmetry is what makes this viable at all.
#
# THE TTL IS A BACKSTOP, NOT THE MECHANISM. It bounds the OTHER inputs --
# `recommendations_payload`, which turns over on a once-per-date cadence, not a
# live one. 600 s sits inside the board's own 5-20 minute publish cadence.
# `SYNDICATE_SOCCER_CARDS_CONTEXT_TTL_SECONDS=0` disables the whole thing without
# a deploy.
_CARDS_CONTEXT_CACHE: dict[tuple, tuple[float, dict[str, Any]]] = {}
_CARDS_CONTEXT_STATS = {"hits": 0, "misses": 0, "seconds_saved": 0.0}
_CARDS_CONTEXT_LOCK = threading.Lock()


def _cards_context_ttl_seconds() -> float:
    import os

    raw = str(os.environ.get("SYNDICATE_SOCCER_CARDS_CONTEXT_TTL_SECONDS") or "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            pass
    return 600.0


def _live_vintage(league: str) -> str:
    """A fingerprint of this league's LIVE state right now. `#565`.

    Changes the moment any match's status or clock moves, which is what makes it
    safe to key a cache on. Cheap by construction: one `read_json_file` for
    today's payload, and only the fields that decide a chip's state are read --
    not the whole document.

    RETURNS A DISTINCT MARKER ON FAILURE, never a constant that could collide
    with a real reading. An unreadable live payload must not look like "the same
    live state as last time" -- that is the freeze this key exists to prevent --
    so `error` is its own vintage and `absent` is another, and neither equals a
    healthy fingerprint.
    """
    try:
        # The SAME read the entries below it use. A vintage taken from the
        # per-league file while the entries came from the aggregate would
        # hold this 600s cache closed over data that had already moved --
        # the freeze this key exists to prevent, reintroduced one layer up.
        payload = board_live_state_payload(league, central_today_iso())
    except Exception:
        return "error"
    if not isinstance(payload, dict):
        return "absent"
    parts: list[str] = []
    for section in ("games", "match_box"):
        block = payload.get(section)
        if not isinstance(block, dict):
            continue
        for event_id in sorted(block):
            entry = block.get(event_id)
            if not isinstance(entry, dict):
                continue
            parts.append(
                "|".join(
                    (
                        str(event_id),
                        str(entry.get("status") or ""),
                        str(entry.get("status_state") or ""),
                        str(entry.get("status_display_clock") or entry.get("status_detail") or ""),
                        # `score_home`/`score_away`, the only names a real
                        # entry carries. `build_live_state`
                        # writes `score_home` (espn_live_state.py:180) and the
                        # poller copies ESPN's `home_score` INTO it
                        # (poll_soccer_live_state.py:178) -- so reading
                        # `home_score` here read a key nothing on this path
                        # writes, and the SCORE was absent from a fingerprint
                        # whose whole job is to notice that the score moved.
                        # It still moved on the clock, so this was bounded by
                        # one displayed minute rather than the 600s TTL --
                        # which is exactly why it never showed up as a freeze.
                        str(entry.get("score_home") if entry.get("score_home") is not None else ""),
                        str(entry.get("score_away") if entry.get("score_away") is not None else ""),
                    )
                )
            )
    if not parts:
        return "quiet"
    import hashlib

    return hashlib.sha1("\n".join(parts).encode("utf-8")).hexdigest()[:16]


def soccer_cards_context_cache_stats() -> dict[str, Any]:
    with _CARDS_CONTEXT_LOCK:
        return dict(_CARDS_CONTEXT_STATS)


def reset_soccer_cards_context_cache_stats() -> None:
    with _CARDS_CONTEXT_LOCK:
        _CARDS_CONTEXT_STATS.update({"hits": 0, "misses": 0, "seconds_saved": 0.0})


def clear_soccer_cards_context_cache() -> None:
    """Drop every entry. For tests, and for a caller that knows it must not reuse."""
    with _CARDS_CONTEXT_LOCK:
        _CARDS_CONTEXT_CACHE.clear()


def build_cards_page_context(league: str, week: int | None = None, season: int | None = None) -> dict[str, Any]:
    ttl = _cards_context_ttl_seconds()
    if ttl <= 0:
        return _build_cards_page_context_uncached(league, week, season)

    key = (normalize_league(league), week, season, _live_vintage(normalize_league(league)))
    now = time.monotonic()
    with _CARDS_CONTEXT_LOCK:
        hit = _CARDS_CONTEXT_CACHE.get(key)
        if hit is not None and (now - hit[0]) < ttl:
            _CARDS_CONTEXT_STATS["hits"] += 1
            _CARDS_CONTEXT_STATS["seconds_saved"] += hit[2]
            return copy.deepcopy(hit[1])

    started = time.monotonic()
    built = _build_cards_page_context_uncached(league, week, season)
    elapsed = time.monotonic() - started

    with _CARDS_CONTEXT_LOCK:
        _CARDS_CONTEXT_STATS["misses"] += 1
        _CARDS_CONTEXT_CACHE[key] = (time.monotonic(), built, elapsed)
        # Bounded: 10 leagues x 2 matchdays x a few live vintages. The cap stops
        # a long-lived worker accumulating an entry per poller cycle.
        if len(_CARDS_CONTEXT_CACHE) > 96:
            oldest = min(_CARDS_CONTEXT_CACHE, key=lambda k: _CARDS_CONTEXT_CACHE[k][0])
            _CARDS_CONTEXT_CACHE.pop(oldest, None)
    return copy.deepcopy(built)


def _cards_phase_log_threshold_sec() -> float:
    """Only leagues SLOWER than this print. One warm league is ~0.01s.

    `import os` LOCALLY, matching `_cards_context_ttl_seconds` right above --
    this module has no module-level `os` and adding one for a log threshold is
    a wider change than the threshold deserves.
    """
    import os

    raw = str(os.environ.get("SYNDICATE_SOCCER_CARDS_PHASE_LOG_SEC") or "").strip()
    if raw:
        try:
            return max(0.0, float(raw))
        except (TypeError, ValueError):
            pass
    return 1.0


def _build_cards_page_context_uncached(league: str, week: int | None = None, season: int | None = None) -> dict[str, Any]:
    # TWO SUB-MARKS `[2026-08-28]`. THE LAST UNMEASURED FUNCTION ON THE OVERVIEW
    # PATH -- deliberately not a seventh hypothesis about soccer. Six mechanisms
    # I proposed today were each refuted by the reading that followed, so this
    # times the only box that has never been opened.
    #
    # WHY. `games()` reads **0.10s and 51.60s for the SAME 10 leagues and 20
    # calls** (19:10-19:24Z, settled worker). Soccer is not slow, it is COLD --
    # and cold on every build during live windows, because this function's cache
    # wrapper keys on `_live_vintage`, which by design "changes the moment any
    # match's status or clock moves".
    #
    # THE QUESTION THESE MARKS ANSWER: is the ~50s rebuild work a clock tick
    # could actually have invalidated?
    #     week_games      -- fixtures, projections, artifacts
    #     board_contract  -- the contract/enrichment pass
    # If the cost sits in work live state does NOT change, the key is too COARSE
    # and the fix is to split it: cache the stable part WITHOUT the vintage and
    # overlay live state, so a clock tick costs the overlay, not the rebuild.
    # If the cost IS live work, that split buys nothing and the answer is
    # elsewhere. Either reading is decisive, which is the point.
    _cards_t0 = time.monotonic()
    league = normalize_league(league)
    resolved_season = int(season) if season else default_season(league)
    weeks = available_weeks(league, resolved_season)
    resolved_week = int(week) if week else default_week(league, resolved_season)
    _cards_t_setup = time.monotonic()

    games = week_games(league, resolved_week, resolved_season)
    _cards_t_games = time.monotonic()
    simulated_count = sum(1 for game in games if game.get("panels", [{}])[0].get("eyebrow") == "Match projection")

    query = f"?week={resolved_week}&season={resolved_season}"
    prev_week = max([w for w in weeks if w < resolved_week], default=resolved_week)
    next_week = min([w for w in weeks if w > resolved_week], default=resolved_week)
    source_path = str(schedule_path(league, resolved_season))
    league_label = league_display_name(league)

    _built = apply_game_board_contract(
        {
            "date": week_label(league, resolved_season, resolved_week),
            "requested_date": query,
            "prev_date": str(prev_week),
            "next_date": str(next_week),
            "control_action": f"/soccer/{league}/cards",
            "controls_prev_href": f"/soccer/{league}/cards?week={prev_week}&season={resolved_season}",
            "controls_next_href": f"/soccer/{league}/cards?week={next_week}&season={resolved_season}",
            "control_value": str(resolved_week),
            "control_label": "Week",
            "control_type": "number",
            "control_name": "week",
            "hidden_fields": [{"name": "season", "value": str(resolved_season)}],
            # No query_suffix: switching leagues should land on that league's
            # own default week/season, not carry the current league's ?week=
            # over (e.g. MLS's week 17 landing EPL on ITS week 17, when EPL's
            # own current week is 1) -- build_cards_page_context already
            # resolves default_week()/default_season() for a bare URL.
            "extra_controls": [league_select_control(league, page_path="/cards")],
            "module_links": build_module_links(league, resolved_week, resolved_season, "Cards"),
            "games": games,
            "scoreboard_items": [
                {
                    "target_id": f"game-{game['gamePk']}",
                    "label": f"{game['away']['abbr']} @ {game['home']['abbr']}",
                    "status": game["detail"],
                }
                for game in games
            ],
            "source_path": source_path,
            "source_title": f"{league_label} SoccerSim schedule + artifacts" if games else f"{league_label} schedule unavailable",
            "empty_state": {
                "eyebrow": f"{league_label} cards",
                "title": "No scheduled matches were available for this week",
                "body": "The cards board reads the SoccerSim-generated schedule artifact for this league/season, and none was available.",
                "list_items": [
                    f"Requested week: {resolved_week} (season {resolved_season})",
                    f"Run scripts/build_soccer_schedule.py --league {league} --season {resolved_season} to populate the season schedule.",
                ],
            } if not games else None,
            "using_sample_data": False,
            "route_path": f"/soccer/{league}/cards",
            "intro_title": f"{league_label} Cards",
            "intro_body": f"{league_label} cards show the full real schedule for the selected week, with SoccerSim's simulated match and player-prop outputs layered on top where available.",
            "cards_control_links": [
                {"label": "Props", "href": f"/soccer/{league}/props{query}"},
                {"label": "Live Lens", "href": f"/soccer/{league}/live-lens{query}"},
            ],
            "header_stats": [
                {"label": "Matches this week", "value": str(len(games))},
                {"label": "Simulated", "value": str(simulated_count)},
                {"label": "Weeks available", "value": str(len(weeks) or "-")},
                {"label": "League", "value": league_label},
            ],
            "cards_stylesheet": None,
            "cards_grid_class": "cards-grid",
            "show_source_summary": True,
            "show_intro": True,
            "active_sport_name": "Soccer",
        },
        sport="soccer",
        module="cards",
        source_kind="artifact_backed",
        live_lens_integrated=True,
    )
    try:
        _total = time.monotonic() - _cards_t0
        if _total >= _cards_phase_log_threshold_sec():
            print(
                f"[soccer_cards] CARDS_CONTEXT_PHASES league={league} "
                f"total_s={round(_total, 2)} "
                f"setup_s={round(_cards_t_setup - _cards_t0, 2)} "
                f"week_games_s={round(_cards_t_games - _cards_t_setup, 2)} "
                f"board_contract_s={round(time.monotonic() - _cards_t_games, 2)} "
                f"games={len(games)} week={resolved_week} season={resolved_season}",
                flush=True,
            )
    except Exception:
        pass
    return _built


# ---------------------------------------------------------------------------
# Cross-league, DATE-scoped board (`soccer-board-mlb-parity`, 2026-08-20).
#
# Every other sport's card board is keyed by DATE. Soccer's was keyed by
# (league, matchweek), and each league runs its own matchweek calendar, so the
# ten leagues resolved to ten different date windows. Measured on production
# 2026-08-20, the "current" week per league covered: EPL Aug 21 only, MLS
# Aug 16-22, Bundesliga Aug 28 only, Serie A Aug 22-28, Belgian Aug 15-21.
# `/soccer` redirected to EPL, so the landing page showed 1 match -- kicking
# off the FOLLOWING day -- out of 92 across the ten leagues, with no surface
# anywhere that answered "what is on today".
#
# This does not replace the per-league week board; that view is the right one
# for planning a matchweek. It adds the view MLB has had all along.
# ---------------------------------------------------------------------------


def _central_slate_date(kickoff: Any) -> str | None:
    """The CENTRAL calendar date a kickoff belongs to.

    Was `str(scheduled_start_utc)[:10]`, and that was wrong in production for
    most of an evening slate. Reported by the user 2026-08-20 and confirmed:
    the board for 2026-08-20 carried EIGHT MLS matches that were played on
    2026-08-19 Central. Their UTC kickoffs are 00:00Z-02:30Z on the 20th --
    a 7:00-9:30 PM Central start on the 19th -- so a UTC date slice files a
    whole evening of North American football onto the following day, and the
    cards arrive already Final.

    `CLAUDE.md` documents this exact trap for NCAAF ("28 of 157 real 2026
    kickoffs were previously filed under their UTC day... the platform's
    display timezone is Central everywhere; `central_today_iso()` is the
    slate clock"), and this function was written against UTC anyway. It is
    also why the fix is a CENTRAL conversion rather than a fixed offset:
    the offset changes with DST and the slate clock does not.

    Reuses `_parse_kickoff`, which already owns the naive-stamp convention
    for this file, rather than adding a second parse that could disagree
    with the status badge about what a kickoff means.
    """
    parsed = _parse_kickoff(kickoff)
    if parsed is None:
        return None
    return parsed.astimezone(CENTRAL_TIMEZONE).date().isoformat()


def _kickoff_sort_key(game: dict[str, Any]) -> tuple:
    """Kickoff order, with live matches first and finals last.

    A soccer date board spans time zones far more than a domestic-sport one --
    a European kickoff and an MLS kickoff on the same date are ~8 hours apart
    -- so plain chronological order buries whatever is actually happening now.
    """
    live_state = game.get("live_state") if isinstance(game.get("live_state"), dict) else {}
    if live_state.get("in_progress"):
        bucket = 0
    elif live_state.get("final"):
        bucket = 2
    else:
        bucket = 1
    return (bucket, str(game.get("scheduled_start_utc") or "~"), str(game.get("gamePk") or ""))


def date_games(date_str: str) -> list[dict[str, Any]]:
    """Every league's matches on one calendar date.

    Resolves each league's own matchweek for the date via `default_week(...,
    reference_date=)` -- the same primitive the per-league board already uses,
    rather than a second week-resolution rule that could disagree with it.
    """
    games: list[dict[str, Any]] = []
    for league in LEAGUE_DISPLAY_NAMES:
        try:
            season = default_season(league)
            week = default_week(league, season, reference_date=date_str)
            for game in week_games(league, week, season):
                if _central_slate_date(game.get("scheduled_start_utc")) != date_str:
                    continue
                games.append(game)
        except Exception as exc:  # noqa: BLE001
            # One league's missing/!malformed schedule artifact must not blank
            # the whole board -- that is the failure shape `learnings.md`
            # records for `poll_active_leagues_for_tick`, where a per-league
            # exception was swallowed into a dict nothing could read. Printed,
            # not swallowed: `print(..., flush=True)` is the only thing that
            # reaches Render's collector (`logger.info` does not).
            print(f"[soccer_date_board] LEAGUE_FAILED league={league} date={date_str} err={exc}", flush=True)
    return sorted(games, key=_kickoff_sort_key)


def build_date_cards_page_context(date_str: str) -> dict[str, Any]:
    from datetime import date as _date
    from datetime import timedelta as _timedelta

    selected = str(date_str or "")[:10]
    try:
        anchor = _date.fromisoformat(selected)
    except ValueError:
        anchor = _date.fromisoformat(central_today_iso())
        selected = anchor.isoformat()
    prev_date = (anchor - _timedelta(days=1)).isoformat()
    next_date = (anchor + _timedelta(days=1)).isoformat()

    games = date_games(selected)
    leagues_present = sorted({str(game.get("league_display") or "") for game in games if game.get("league_display")})
    live_count = sum(
        1 for game in games if isinstance(game.get("live_state"), dict) and game["live_state"].get("in_progress")
    )
    final_count = sum(
        1 for game in games if isinstance(game.get("live_state"), dict) and game["live_state"].get("final")
    )
    simulated_count = sum(1 for game in games if not game.get("is_unsimulated_placeholder"))

    return apply_game_board_contract(
        {
            "date": selected,
            "requested_date": selected,
            "prev_date": prev_date,
            "next_date": next_date,
            "control_action": "/soccer/cards",
            "controls_prev_href": f"/soccer/cards?date={prev_date}",
            "controls_next_href": f"/soccer/cards?date={next_date}",
            "control_value": selected,
            "control_label": "Date",
            "control_type": "date",
            "control_name": "date",
            "hidden_fields": [],
            "module_links": [
                {"label": "All leagues", "href": f"/soccer/cards?date={selected}", "active": True},
                {"label": "Betting board", "href": "/soccer/market-board", "active": False},
                {"label": "Hub", "href": "/soccer/hub", "active": False},
            ],
            "games": games,
            "scoreboard_items": [
                {
                    "target_id": f"game-{game['gamePk']}",
                    "label": f"{game['away']['abbr']} @ {game['home']['abbr']}",
                    "status": str(game.get("league_display") or game.get("detail") or ""),
                }
                for game in games
            ],
            "source_path": "data/soccer_source/<league>/api/schedule + recommendations",
            "source_title": "SoccerSim schedules + artifacts, all leagues",
            "empty_state": {
                "eyebrow": "Soccer cards",
                "title": f"No matches are scheduled on {selected} in any tracked league",
                "body": "This board reads every league's stored SoccerSim schedule and shows the fixtures whose kickoff falls on the selected date.",
                "list_items": [
                    f"Leagues checked: {len(LEAGUE_DISPLAY_NAMES)}",
                    "Use the date control to move to a date with fixtures, or open the Hub for each league's own matchweek.",
                ],
            } if not games else None,
            "using_sample_data": False,
            "route_path": "/soccer/cards",
            "intro_title": "Soccer Cards",
            "intro_body": (
                "Every tracked league's matches for the selected date, in kickoff order with live matches first. "
                "Each league's own matchweek is resolved for this date, so a card appears here on the day it is played."
            ),
            "cards_control_links": [
                {"label": "Betting board", "href": "/soccer/market-board"},
                {"label": "Hub", "href": "/soccer/hub"},
            ],
            "header_stats": [
                {"label": "Matches", "value": str(len(games))},
                {"label": "Live", "value": str(live_count)},
                {"label": "Final", "value": str(final_count)},
                {"label": "Simulated", "value": f"{simulated_count}/{len(games)}" if games else "-"},
                {"label": "Leagues", "value": str(len(leagues_present) or "-")},
            ],
            "cards_stylesheet": None,
            "cards_grid_class": "cards-grid",
            "show_source_summary": True,
            "show_intro": True,
            "active_sport_name": "Soccer",
        },
        sport="soccer",
        module="cards",
        source_kind="artifact_backed",
        live_lens_integrated=True,
    )
