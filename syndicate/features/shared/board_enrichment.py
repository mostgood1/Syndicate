"""Board enrichment: the three steps that turn a raw grid into a usable board.

MOVED HERE FROM `blueprints/intelligence.py`, where they were private helpers on
the SERVE-TIME path only. That placement was the defect: `pipeline/layer2_shortlist.py`
built its grid with `read_book_quotes` -> `build_book_grid` and called none of
them, so every row the worker persisted for Layer 2 was missing all three.

Measured consequences on the L2-A artifact (2026-08-08):

  no projections  -> `model_edge_pct` NULL on every row. This is #263. It was
                     filed as "projections don't exist"; they DO exist for MLB
                     (100% of h2h/spreads/totals carried `edge_vs_market_pct`
                     on 2026-08-07) -- they were simply never attached on the
                     worker path. With no model edge, `blended_score` falls back
                     to EV alone, and under proportional devig EV against fair
                     is `1/overround - 1`, IDENTICAL for every side of a market.
                     So the board ranked markets by hold and picked a side by
                     tie-break.
  no game state   -> `opportunity_gate` reads `game_state`/`is_live`; absent,
                     every row looks pregame and a SETTLED MARKET CAN RANK.
  no margin model -> one-sided rows carry no fair value at all.

One rule, one place: both the endpoint and the worker now call these, so the
board a user reads and the board that gets persisted cannot drift apart.
"""

from __future__ import annotations

import time
import inspect
import json
import os
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)

# How many EXTRA dates beyond the artifact's own to ask the scoreboard about.
# 7 covers NFL's Thu-Mon slate and soccer's week with room to spare, while
# keeping the worst case at 8 scoreboard calls per sport per build rather than
# one per distinct fixture date in a shard that may hold a month of futures.
_MAX_GAME_STATE_DATES = 7

# NCAAF NEUTRAL SITES: THE BOOK AND ESPN CAN NAME OPPOSITE HOME TEAMS. Army-Navy
# 2026-12-12 (Baltimore, neutral) was "Army @ Navy" on OddsAPI and "Navy at Army"
# on ESPN, so every row of the only game that day stayed unmatched
# (`unmatched_teams: [Army Black Knights, Navy Midshipmen]`), carried no `game`
# block, never reached `state=live`, and the live game-line join considered 0 rows:
# the NCAAF live ledger and nightly accuracy went dark for the day. Bowls are all
# neutral-site. With this switch on, an NCAAF row that matches no chip as listed is
# retried with the chip's sides swapped, and the attached block is re-oriented to the
# ROW (its home_score is the row's home team's score). Default OFF: a game block is
# what lets live game lines attach, so turning it on can change live bets (a
# betting change, window only).
NCAAF_GAME_STATE_SWAP_ENV = "SYNDICATE_NCAAF_GAME_STATE_SWAP"


def ncaaf_game_state_swap_enabled(env: Any = None) -> bool:
    raw = str((os.environ if env is None else env).get(NCAAF_GAME_STATE_SWAP_ENV) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _swapped_chip(chip: dict) -> dict:
    """The chip seen from the other side: home/away, scores and line score swapped."""
    out = dict(chip)
    out["home"], out["away"] = chip.get("away"), chip.get("home")
    box = chip.get("linescore")
    if isinstance(box, dict):
        box = dict(box)
        box["home"], box["away"] = (chip.get("linescore") or {}).get("away"), (chip.get("linescore") or {}).get("home")
        out["linescore"] = box
    out["orientation"] = "swapped"
    return out


def _swapped_capture(game: dict) -> dict:
    out = dict(game)
    for a, b in (("home_team", "away_team"), ("home_abbr", "away_abbr"), ("home_score", "away_score")):
        out[a], out[b] = game.get(b), game.get(a)
    return out


# A CAPTURED "LIVE" IS TRUSTED ONLY THIS FRESH. The fallback below reads the
# NCAAF scoreboard capture the poller persists; a record written mid-game and
# never refreshed would otherwise keep a finished game "live" on the board, and
# `live_edge_policy` would then price a settled market. Pregame and final are
# safe to read at any age (final is terminal, pregame cannot price a live edge).
_NCAAF_CAPTURE_LIVE_MAX_AGE_SECONDS = 900


def _read_ncaaf_capture(iso_date: str) -> tuple[list, float | None]:
    """`(games, fetched_at)` from the persisted NCAAF scoreboard capture, READ ONLY.

    Never fetches: this runs inside the board cycle on a worker with an OOM
    history (`#241`), so a missing capture is a miss, not a network call. The
    capture is written by `scripts.poll_ncaaf_live_state` (settlement's lazy
    capture and the live ticks), through the same keyvalue store read here.
    """
    try:
        from scripts.poll_ncaaf_live_state import live_state_path
        from syndicate.features.shared.refresh_state_store import read_json_file

        record = read_json_file(live_state_path(iso_date))
    except Exception:
        return [], None
    if not isinstance(record, dict):
        return [], None
    games = [g for g in (record.get("games") or []) if isinstance(g, dict)]
    try:
        fetched_at = float(record.get("fetched_at"))
    except (TypeError, ValueError):
        fetched_at = None
    return games, fetched_at


def _read_nfl_capture(iso_date: str) -> tuple[list, float | None]:
    """`(games, fetched_at)` from the persisted NFL scoreboard capture, READ ONLY.

    The exact sibling of `_read_ncaaf_capture`, and deliberately so: the two
    pollers parse the same ESPN scoreboard into the same record shape
    (`home_team`/`away_team`, `home_abbr`/`away_abbr`, `status`, `home_score`/
    `away_score`, `in_progress`, `final`), verified against a live capture on
    2026-09-28 (PHI @ CHI, `period=2`, `status="2:24 - 2nd"`, `in_progress=True`).

    NEVER FETCHES, for the same reason ncaaf's does not: this runs inside the
    board cycle on a worker with an OOM history (`#241`), so a missing capture is
    a miss, not a network call. The freshness of the record is somebody else's
    job -- see `live_lens_loop`'s NFL live-state tick, which exists BECAUSE
    settlement's lazy capture cannot keep one fresh: `bet_status_nfl` fetches
    only when the record is ABSENT or has no games, never when it is merely
    stale, so a capture written pregame would sit unrefreshed for the whole game.
    """
    try:
        from scripts.poll_nfl_live_state import live_state_path
        from syndicate.features.shared.refresh_state_store import read_json_file

        record = read_json_file(live_state_path(iso_date))
    except Exception:
        return [], None
    if not isinstance(record, dict):
        return [], None
    games = [g for g in (record.get("games") or []) if isinstance(g, dict)]
    try:
        fetched_at = float(record.get("fetched_at"))
    except (TypeError, ValueError):
        fetched_at = None
    return games, fetched_at


def _game_block_from_capture(game: dict, *, fetched_at: float | None, now: float) -> dict | None:
    """The same `row["game"]` shape a chip produces, from one captured game.

    None when the captured state cannot be trusted: a "live" game read from a
    capture older than `_NCAAF_CAPTURE_LIVE_MAX_AGE_SECONDS`, or with no stamp.
    """
    final = bool(game.get("final"))
    live = bool(game.get("in_progress")) and not final
    if live and (fetched_at is None or now - fetched_at > _NCAAF_CAPTURE_LIVE_MAX_AGE_SECONDS):
        return None
    state = "final" if final else ("live" if live else "pregame")
    away = str(game.get("away_abbr") or game.get("away_team") or "")
    home = str(game.get("home_abbr") or game.get("home_team") or "")
    return {
        "state": state,
        "start_time_utc": game.get("start_time"),
        "status_token": "FINAL" if final else (game.get("status") or None),
        "matchup": f"{away} @ {home}",
        "home_score": game.get("home_score"),
        "away_score": game.get("away_score"),
        "source": "ncaaf_live_state_capture",
    }


def _segment_score_for_row(sport: str, row: dict, chip: dict) -> dict | None:
    """The row's OWN interval score so far -- q2 for a q2 total, never the game's.

    Lane `layer2-live-segment-actuals` (2026-10-13). A live q2 or h1 total rendered a
    dash in the board's Actual column and the only score on the card was the
    full-game chip score -- so an interval line could not be read against its own
    interval. The chip already carries per-period scores on live and final games
    (`game_chip_scoreboard._attach_linescore`), and `segment_actuals` owns what each
    segment means per sport (football `h2` includes overtime; soccer halves), so
    nothing is fetched or re-derived here.

    Stamped on the row's own `game` block because that block is built per row, and
    `build_layer2_rows` copies it onto the candidate. None -- never the full-game
    score -- when the segment is full, unsupported for the sport (`segment_periods`
    covers nfl/ncaaf/soccer), not started, or the line score is missing.
    """
    try:
        from syndicate.features.shared.market_segments import normalize_segment
        from syndicate.features.shared.segment_actuals import segment_actuals

        segment = normalize_segment(row.get("segment"))
        state = str(chip.get("state") or "").strip().lower()
        box = chip.get("linescore")
        if segment == "full" or state not in ("live", "final") or not isinstance(box, dict):
            return None
        if box.get("kind") != "periods":
            return None
        home, away = box.get("home") or [], box.get("away") or []
        got = segment_actuals(sport, segment, {
            "home_linescores": home,
            "away_linescores": away,
            "final": state == "final",
            "in_progress": state == "live",
            "period": max(len(home), len(away)) or None,
        })
        if got.get("unavailable_reason") or not got.get("started"):
            return None
        return {
            "segment": segment,
            "home": got.get("home_score"),
            "away": got.get("away_score"),
            "is_final": bool(got.get("is_final")),
        }
    except Exception:  # noqa: BLE001 -- display only; must never break the join
        return None


def attach_game_state(grid: list, *, sport: str, selected_date: str) -> dict:
    """Stamp start time (pregame) or live status (in-progress) onto grid rows.

    Joined on the TEAM PAIR through `team_aliases`, not on string equality:
    quote rows carry full club names ("Baltimore Orioles") while the scoreboard
    carries tri-codes ("BAL"). `#218` established that a pure string heuristic
    cannot do this -- "chc" is neither a prefix of "chicago" nor the initials of
    "chicago cubs" -- and that single gap is why 0 of 108 board candidates
    carried a quote on 2026-08-06.

    Each side is tried against the chip's full club NAME and its abbr, first
    hit wins. Name first because it is the unambiguous key: soccer tri-codes
    collide across leagues, so `team_aliases` deliberately refuses to resolve
    them and an abbr-only join cannot match those rows at all. Abbr is kept as
    the fallback for providers that carry no name.

    `unmatched_teams` is returned on purpose. The failure mode this join has is
    a club whose two feeds spell it differently, and with no sample the symptom
    is an empty column with nothing to act on -- which is how soccer sat at 0
    matched rows through nine hypotheses.
    """
    matched = 0
    unmatched: dict[str, int] = {}
    try:
        from syndicate.features.shared.game_chip_scoreboard import build_game_chips
        from syndicate.features.shared.team_aliases import teams_match

        try:
            from syndicate.features.shared.game_chip_scoreboard import book_grid_lean_chips_enabled

            # LEAN CHIPS (todo #790 lever (ii)): this join reads a chip's teams, game_key, matchup, state, start,
            # status_token, scores and line score -- the lean build keeps all of them and skips the bonus summary
            # fetches, situation, trend, plays and intervals. Off: SYNDICATE_BOOK_GRID_LEAN_CHIPS=off.
            # PROBED, like `game_chip_scoreboard._games_accepts_include_upcoming`: a builder without the keyword
            # (an older blob, or a test's two-argument stub) gets the plain call, never a TypeError that would
            # cost every date its chips.
            lean_chips = bool(book_grid_lean_chips_enabled()) and "lean" in inspect.signature(build_game_chips).parameters
        except Exception:  # pragma: no cover - deploy-skew guard; full chips as before
            lean_chips = False

        try:
            from syndicate.features.shared.ncaaf_team_registry import resolve_ncaaf_team_id
        except Exception:  # pragma: no cover - deploy-skew guard; the name match still runs
            resolve_ncaaf_team_id = None

        # FOOTBALL CHIPS LIVE ON ESPN'S DATE, NOT THE UTC DATE. A night kickoff
        # has a UTC `commence_time` on the NEXT day while ESPN files the game
        # under the Eastern one: FAMU @ MIA is 2026-09-11T00:00Z and sits on
        # ESPN's 20260910 scoreboard. Measured 2026-09-10 on the served 09-11
        # NCAAF book grid: its 13 FAMU @ MIA rows carried NO `game` block and
        # `unmatched_teams` named BOTH teams (Miami matches by name, so the chip
        # was simply never fetched). So football also queries the ESPN date of
        # each kickoff, through the same helper the grader uses (Eastern date,
        # plus the previous day for a small-hours kickoff). Football teams do not
        # play on consecutive days, so an extra date cannot join a row to another
        # game the way it could on an MLB series; other sports are unchanged.
        kickoff_capture_dates = None
        if sport in ("nfl", "ncaaf"):
            try:
                from syndicate.features.shared.bet_status_nfl import kickoff_capture_dates
            except Exception:  # pragma: no cover - deploy-skew guard; UTC dates still run
                kickoff_capture_dates = None

        # CHIPS FOR THE DATES THE ROWS ACTUALLY SPAN, not just this artifact's
        # date (`#348`).
        #
        # The shard is keyed by CAPTURE date, so a Thursday fixture quoted on
        # Tuesday lands in Tuesday's artifact -- and asking the scoreboard for
        # Tuesday can never resolve it. Measured 2026-08-11: all 16 NFL preseason
        # fixtures (kickoffs 08-13/08-14, quoted on 08-11) reported
        # `chips: 0, reason: no_chips_for_date` and every one rendered `unknown`.
        #
        # `#329` made the BOARD span multiple days and left this join
        # single-date, so the two disagreed by construction. It bites hardest on
        # NFL and NCAAF, whose slates always span days, and never on MLB, whose
        # fixtures are quoted and played the same day -- which is why it went
        # unnoticed on the reference sport.
        #
        # Dates come from the rows themselves rather than a window parameter, so
        # this cannot drift from whatever scope the caller actually holds.
        row_dates: set[str] = set()
        for row in grid:
            raw = str((row.get("commence_time") or "")).strip()
            if len(raw) >= 10:
                row_dates.add(raw[:10])
                if kickoff_capture_dates is not None:
                    row_dates.update(kickoff_capture_dates(raw))
        # BOUNDED, and the bound is stated rather than implicit: each date is a
        # scoreboard call, and an artifact can carry weeks of forward fixtures
        # (1,246 NFL rows across many dates, measured the same day). Nearest
        # dates first -- a board is read forward from today, and the far ones are
        # the least likely to be looked at.
        ordered = sorted(row_dates)
        if selected_date in ordered:
            ordered.remove(selected_date)
        query_dates = [selected_date] + ordered[:_MAX_GAME_STATE_DATES]

        chips = []
        for query_date in query_dates:
            try:
                chips.extend((build_game_chips(query_date, [sport], lean=True) if lean_chips
                              else build_game_chips(query_date, [sport])) or [])
            except Exception:
                # One bad date must not cost the others their state.
                _LOGGER.exception("BOOK_GRID_GAME_STATE_DATE_FAILURE sport=%s date=%s", sport, query_date)
    except Exception:
        _LOGGER.exception("BOOK_GRID_GAME_STATE_FAILURE sport=%s date=%s", sport, selected_date)
        return {"chips": 0, "rows_matched": 0}

    def _side_matches(row_team: str, chip_side: dict) -> bool:
        """`teams_match` IS ARGUMENT-ORDER SENSITIVE, and this called it backwards.

        Signature is `teams_match(sport, token, row_team)`. This passed the
        GRID's long name (`"TCU Horned Frogs"`) as `token` and the CHIP's short
        code (`"TCU"`) as `row_team` -- exactly inverted. The final heuristic
        (`team_aliases.py:660`) is
        `len(token_norm) >= 3 and any(word.startswith(token_norm) for word in words)`,
        where `words` comes from `row_team`, so it only answers when `token` is
        the SHORT side. Measured over 8 real pairs from the 2026-08-29 slate:
        **0/8 as called, 8/8 reversed** -- not even `USC` against `USC Trojans`.

        WHY THIS HID FOR SO LONG. With an alias map, BOTH sides resolve
        canonically and `teams_match` returns at `team_aliases.py:644`, which is
        order-INDEPENDENT -- so mlb/nba/wnba/nfl/soccer never noticed. Only the
        sports whose `_alias_map` is EMPTY reach the order-sensitive branch:
        **ncaaf, nhl and ncaab**. NCAAF was the one with a live slate, reporting
        `chips: 8, rows_matched: 0` with all 14 teams in `unmatched_teams`.

        BLAST RADIUS MEASURED BEFORE CHANGING IT, on production payloads,
        because this touches every sport:

            sport   rows chips | as-called amb | reversed amb | delta
            mlb      300    17 |       300  35 |      300  35 | +0
            wnba     300     2 |       300   0 |      300   0 | +0
            nfl      300    16 |       115   0 |      115   0 | +0
            soccer   300   231 |       285   0 |      290   0 | +5
            ncaaf     43     8 |         0   0 |       43   0 | +43

        No sport loses a match, none gains an ambiguous row, and no pair flips
        True->False. MLB's 35 ambiguous rows are identical in both orders and
        are pre-existing. nba/nhl/ncaab had no slate that day; on representative
        pairs nhl goes 0/5 -> 5/5 and ncaab 0/5 -> 2/5, its three misses being
        alias gaps (`UNC`) that neither order can derive.
        """
        for key in ("name", "abbr"):
            token = (chip_side or {}).get(key)
            if token and teams_match(sport, token, row_team):
                return True
        if sport == "ncaaf" and resolve_ncaaf_team_id is not None:
            # NCAAF FALLS BACK TO THE REGISTRY ID when the name match fails.
            # `team_aliases`' NCAAF vocabulary does not reach every school the
            # books list: measured 2026-09-10, `teams_match("ncaaf", "Florida
            # A&M", "Florida A&M Rattlers")` is False (`canonical_team` is None
            # for both) while `ncaaf_team_registry` resolves both to id 50. So
            # every row of FAMU @ MIA -- 27 on production's board -- carried no
            # `game_state`, and any game with such a school would do the same.
            # The registry DROPS ambiguous names, so this can join a row to
            # its own team or to nothing, never to a "Michigan State" guess.
            row_id = resolve_ncaaf_team_id(row_team)
            if row_id:
                for key in ("name", "abbr"):
                    token = (chip_side or {}).get(key)
                    if token and resolve_ncaaf_team_id(token) == row_id:
                        return True
        return False

    # A TEAM PAIR IS NOT A GAME. This loop used to `break` on the first chip
    # whose teams matched, so both halves of a doubleheader took game 1's chip
    # -- measured 2026-09-22, TB @ NYY game 2 (commence 23:06Z) served
    # `12:05P CT` / `start_time_utc 17:05Z` -- and a series pair on a
    # multi-date board took whichever date's chip was fetched first. Every
    # matching chip is collected now and `pick_by_start_time` keeps the one
    # nearest the row's own `commence_time`; a pair it cannot separate gets NO
    # game block (counted as `ambiguous_game`), never the other game's.
    from syndicate.features.shared.doubleheader import (
        BEYOND_MAX_GAP,
        MAX_SAME_GAME_GAP_SECONDS,
        pick_by_start_time,
    )

    # MLB's two clocks are both precise (StatsAPI `gameDate`, OddsAPI
    # `commence_time`), so there a lone pair hit a day away is refused too: it
    # is the same pair's game from another date of the series.
    max_gap = MAX_SAME_GAME_GAP_SECONDS if sport == "mlb" else None
    ambiguous_game = 0
    other_day_game = 0
    doubleheader_resolved = 0
    # ONE CHIP SCAN PER DISTINCT TEAM PAIR, not per row -- lane `web-restart-healthz`
    # `[2026-10-07]`. Every market of one game carries the same (home, away), and the
    # scan below depends only on that pair and on `chips`, which is fixed for this
    # call. py-spy on the fleet refresh-worker 2026-10-07 13:17 CT: the today
    # shortlist (5,359 rows) 15+ minutes in this loop, `teams_match` per row x chip.
    # The per-row logic after the scan (start-time pick, counters) is unchanged.
    pair_scan_memo: dict[tuple[str, str], list] = {}
    swap_on = sport == "ncaaf" and ncaaf_game_state_swap_enabled()
    swapped_pairs = 0
    for row in grid:
        home = row.get("home_team")
        away = row.get("away_team")
        if not home or not away:
            continue
        pair_key = (str(home), str(away))
        cached_hits = pair_scan_memo.get(pair_key)
        if cached_hits is not None:
            pair_hits = list(cached_hits)
        else:
            pair_hits = []
            for chip in chips:
                chip_home = (chip.get("home") or {}) if isinstance(chip.get("home"), dict) else {}
                chip_away = (chip.get("away") or {}) if isinstance(chip.get("away"), dict) else {}
                try:
                    if _side_matches(home, chip_home) and _side_matches(away, chip_away):
                        pair_hits.append(chip)
                except Exception:
                    continue
            if not pair_hits and swap_on:
                for chip in chips:
                    chip_home = (chip.get("home") or {}) if isinstance(chip.get("home"), dict) else {}
                    chip_away = (chip.get("away") or {}) if isinstance(chip.get("away"), dict) else {}
                    try:
                        if _side_matches(home, chip_away) and _side_matches(away, chip_home):
                            pair_hits.append(_swapped_chip(chip))
                    except Exception:
                        continue
                if pair_hits:
                    swapped_pairs += 1
            pair_scan_memo[pair_key] = list(pair_hits)
        if not pair_hits:
            for team in (home, away):
                unmatched[str(team)] = unmatched.get(str(team), 0) + 1
            continue
        # ONE GAME FETCHED FOR TWO DATES IS STILL ONE GAME. Football queries a
        # kickoff's ESPN date and its UTC date, so the same chip can arrive
        # twice; only DISTINCT games (id + start) are candidates. A
        # doubleheader's halves differ in both (`game_key` is the gamePk).
        seen_games: set[tuple[str, str, str]] = set()
        distinct_hits = []
        for hit in pair_hits:
            identity = (str(hit.get("game_key") or ""), str(hit.get("start_time_utc") or ""), str(hit.get("matchup") or ""))
            if identity not in seen_games:
                seen_games.add(identity)
                distinct_hits.append(hit)
        pair_hits = distinct_hits
        chip, pick_reason = pick_by_start_time(
            pair_hits,
            row.get("commence_time"),
            start_of=lambda c: c.get("start_time_utc"),
            max_gap_seconds=max_gap,
        )
        if chip is None:
            if pick_reason == BEYOND_MAX_GAP:
                other_day_game += 1
            else:
                ambiguous_game += 1
            continue
        if pick_reason != "single":
            doubleheader_resolved += 1
        row["game"] = {
            "state": chip.get("state"),
            "start_time_utc": chip.get("start_time_utc"),
            "status_token": chip.get("status_token"),
            "matchup": chip.get("matchup"),
            "home_score": (chip.get("home") or {}).get("score"),
            "away_score": (chip.get("away") or {}).get("score"),
            # THE GAME'S OWN ID (MLB: the gamePk), resolved above on start time.
            # Downstream joins that would otherwise key on the team pair -- the
            # sim projections (`prop_projections._row_game_pk`) -- read it to
            # tell a doubleheader's halves apart.
            "game_key": chip.get("game_key") or None,
        }
        if chip.get("orientation") == "swapped":
            row["game"]["matchup"] = chip.get("matchup")
            row["game"]["orientation"] = "swapped"
        segment_score = _segment_score_for_row(sport, row, chip)
        if segment_score is not None:
            row["game"]["segment_score"] = segment_score
        matched += 1

    # NCAAF ROWS THE CHIPS MISSED FALL BACK TO THE ESPN CAPTURE. The NCAAF chip
    # builder keeps a game only if it has a CARD, so an FBS-vs-FCS game (no card)
    # gets no chip, and a card whose key is spelled differently from the
    # schedule's gets none either. Measured 2026-09-10 on production: ESPN lists
    # 80 FBS games for 09-12 and the chips carry 76; the four missing (NMSU @
    # Hawai'i, Cal Poly @ San Jose State, Southern Miss @ Auburn, Mercyhurst @
    # New Mexico) left their board rows with no `game` block, so no live line
    # could attach on Saturday. The poller's capture lists every ESPN FBS game,
    # and the join is by registry id (or name), so spelling stops mattering.
    capture_matched = 0
    if sport == "ncaaf" and unmatched:
        now_epoch = time.time()
        captures: dict = {}
        for row in grid:
            if not isinstance(row, dict) or row.get("game"):
                continue
            home, away = row.get("home_team"), row.get("away_team")
            if not home or not away:
                continue
            raw = str(row.get("commence_time") or "").strip()
            dates = list(kickoff_capture_dates(raw)) if kickoff_capture_dates is not None and raw else []
            if not dates and len(raw) >= 10:
                dates = [raw[:10]]
            for capture_date in dates:
                if capture_date not in captures:
                    captures[capture_date] = _read_ncaaf_capture(capture_date)
                games, fetched_at = captures[capture_date]
                hit = next(
                    (g for g in games
                     if _side_matches(home, {"name": g.get("home_team"), "abbr": g.get("home_abbr")})
                     and _side_matches(away, {"name": g.get("away_team"), "abbr": g.get("away_abbr")})),
                    None,
                )
                if hit is None and swap_on:
                    hit = next(
                        (_swapped_capture(g) for g in games
                         if _side_matches(home, {"name": g.get("away_team"), "abbr": g.get("away_abbr")})
                         and _side_matches(away, {"name": g.get("home_team"), "abbr": g.get("home_abbr")})),
                        None,
                    )
                    if hit is not None:
                        swapped_pairs += 1
                if hit is None:
                    continue
                block = _game_block_from_capture(hit, fetched_at=fetched_at, now=now_epoch)
                if block is not None:
                    row["game"] = block
                    capture_matched += 1
                break
        if capture_matched:
            matched += capture_matched
            still = {}
            for row in grid:
                if isinstance(row, dict) and not row.get("game") and row.get("home_team") and row.get("away_team"):
                    for team in (row.get("home_team"), row.get("away_team")):
                        still[str(team)] = still.get(str(team), 0) + 1
            unmatched = still

    coverage = {"chips": len(chips), "rows_matched": matched}
    # Reported even at zero so "no doubleheader / no series collision today"
    # and "the resolution never ran" stay distinguishable in the payload.
    coverage["rows_resolved_by_start_time"] = doubleheader_resolved
    coverage["rows_ambiguous_game"] = ambiguous_game
    coverage["rows_refused_other_day_game"] = other_day_game
    if capture_matched:
        coverage["rows_matched_by_capture"] = capture_matched
    if swap_on:
        coverage["pairs_matched_swapped"] = swapped_pairs
    # NO CHIPS IS NOT A JOIN FAILURE, and reporting it as one is the exact
    # confusion this field was added to remove. Measured 2026-08-08: NFL
    # returned `chips: 0, unmatched_teams: [20 clubs]`, which reads as a broken
    # alias map -- but NFL's earliest board row was 2026-08-13, so there was
    # simply no slate to match against. A sport out of season would report the
    # same shape, every hour, forever.
    #
    # `unmatched_teams` answers "which clubs did the join fail to resolve",
    # which is only a meaningful question when there was something to resolve
    # against. With zero chips the honest answer is `no_chips_for_date`, and
    # the two states must not be spelled the same way -- that is the
    # degraded-looks-legitimate trap in miniature.
    if not chips:
        coverage["reason"] = "no_chips_for_date"
    elif unmatched:
        # Club names, not row counts, are the actionable unit: one unresolved
        # club fails every market on its game.
        coverage["unmatched_teams"] = sorted(unmatched, key=lambda name: (-unmatched[name], name))[:20]
    return coverage


_LENS_STATE_MAX_AGE_SECONDS = 15 * 60

_LENS_ABSTRACT_TO_STATE = {"live": "live", "final": "final", "preview": "pregame"}

# Sports with a real live STATUS source behind `attach_live_game_state_from_lens`.
# Adding a sport here without a source that actually carries finished matches
# turns a stated "unsupported" into a silent "supported, corrected 0" -- the
# reading this module exists to keep distinguishable.
# `ncaaf` JOINED 2026-09-10. Measured that night: FAMU @ MIA was in progress on
# ESPN from 00:03Z while its NCAAF chip still read `pregame`, `7:00P CT`, no
# clock, no score (chip artifact republished every ~90 s, state never moving),
# so all its board rows stayed pregame and no live game line could attach even
# though the live re-sim had indexed the game. NCAAF's source is the poller's
# persisted ESPN capture, read with the same staleness bound as the others.
# `nfl` JOINED 2026-09-28, and ONLY together with the tick that keeps its capture
# fresh -- the warning above is precisely the trap here. Measured that evening:
# `LIVE_GAME_STATE_JOIN sport=nfl supported=False reason="no live status source
# wired for nfl"` while PHI @ CHI was in Q2, so every NFL board row stayed
# pregame and no live projection or actual could attach. The source itself was
# never the problem: `poll_nfl_live_state` parsed that game correctly on demand.
# What was missing was a WRITER -- settlement's lazy capture fetches only when the
# record is absent or empty (`bet_status_nfl`), never when it is stale, so nothing
# refreshed a capture during play. The arm below degrades to a NAMED reason when
# the capture is missing or stale, exactly as ncaaf's does, so this cannot become
# the silent "supported, corrected 0" the warning describes.
_LIVE_GAME_STATE_SPORTS = frozenset({"mlb", "soccer", "ncaaf", "nfl"})


def _lens_generated_age_seconds(snapshot: dict) -> float | None:
    from datetime import datetime, timezone

    raw = str(snapshot.get("generatedAt") or snapshot.get("generated_at") or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except Exception:
        return None
    now = datetime.now(parsed.tzinfo) if parsed.tzinfo is not None else datetime.now()
    return max(0.0, (now - parsed).total_seconds())


def _coerce_score(value: Any) -> Any:
    """An int score where one is recoverable, else the value untouched.

    Deliberately NOT `int(value or 0)`: a missing score becoming 0-0 would read
    as a real goalless scoreline, and the caller already treats None as "leave
    the chip's score alone".
    """
    if value is None or isinstance(value, int):
        return value
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return value


def _soccer_live_state_games(selected_date: str) -> tuple[list[dict], float | None] | None:
    """Soccer's equivalent of MLB's lens `games`, for the chip-state correction.

    TWO SOURCES, AND THE ORDER IS THE POINT.

    `live/soccer_live_lens.json` is written through `refresh_state_store`, i.e.
    the KEYVALUE backend, so it is the only soccer live data a DIFFERENT service
    can read. The board is built on refresh-worker; the per-league
    `soccer_source/<league>/api/live_state/` files are a filesystem write on
    live-odds-worker. Measured 2026-08-21 17:05Z: reading only the per-league
    tree from the board build reported "no published live-state artifact for any
    league" while all ten files existed and were seconds old.

    The aggregate carries `games` -- matches IN PLAY -- and NOT `match_box`. So
    the per-league read stays, and is the only thing that can move a chip to
    `final`: `match_box` spans `in` AND `post` while `games` is in-play only,
    which is the asymmetry the poller's own comment insists on. Where both are
    readable, both are used.
    """
    from syndicate.features.shared.refresh_state_store import data_root, read_json_file
    from syndicate.features.shared.soccer_live_gameline_source import soccer_live_games

    root = data_root()
    lens_games: list[dict] = []
    oldest_age: float | None = None
    saw_source = False

    # ESPN's status vocabulary, carried through verbatim by the poller. Kept
    # distinct from MLB's `_LENS_ABSTRACT_TO_STATE` rather than shared: one
    # mapping for two vocabularies would silently admit whichever drifted first.
    state_by_token = {"in": "live", "post": "final", "pre": "pregame"}

    def _add(record, state):
        lens_games.append({
            "state": state,
            # The grid joins on team NAME; soccer publishes no abbr here, and
            # `_side_matches` skips falsy tokens rather than matching on them.
            "home": {"name": record.get("home_team")},
            "away": {"name": record.get("away_team")},
            "detailed": record.get("status_detail") or record.get("status_display_clock"),
            # ESPN ships scores as STRINGS ("1"); the MLB path this shares
            # publishes ints, and a string compares wrong downstream without
            # ever raising.
            "home_score": _coerce_score(record.get("score_home")),
            "away_score": _coerce_score(record.get("score_away")),
        })

    # 1. IN-PLAY, from the cross-service aggregate.
    try:
        for game in soccer_live_games(selected_date):
            saw_source = True
            _add(game, "live")
    except Exception:
        _LOGGER.exception("SOCCER_LIVE_AGGREGATE_READ_FAILED date=%s", selected_date)

    snapshot = read_json_file(root / "live" / "soccer_live_lens.json")
    if isinstance(snapshot, dict):
        age = _lens_generated_age_seconds(snapshot)
        if age is not None:
            oldest_age = age
        # 1b. FINISHED, from the aggregate (`#547`). The block above this
        # function says the aggregate "carries `games` -- matches IN PLAY --
        # and NOT `match_box`", and that was true: only the per-league read
        # below could move a chip to `final`, and that tree is a filesystem
        # write on live-odds-worker. Every consumer that runs on refresh-worker
        # -- the board build, and `settle_orders` -- therefore could not see a
        # finished soccer match at all.
        #
        # `poll_active_leagues_for_tick` now publishes a trimmed `finals` list
        # into this same aggregate, which crosses services through the keyvalue
        # backend. Read here so the chip correction and the settlement resolver
        # share ONE view of what has ended, rather than the second one growing
        # its own reader.
        #
        # Absent on a snapshot written before that change, and an absent key
        # reads as "no finals published" -- which degrades to exactly the
        # previous behaviour rather than to a wrong answer.
        finals = snapshot.get("finals")
        if str(snapshot.get("date") or "") == str(selected_date) and isinstance(finals, list):
            for record in finals:
                if isinstance(record, dict):
                    saw_source = True
                    _add(record, "final")

    # 2. FINISHED (and in-play) from the per-league `match_box`.
    #
    # DISCOVERY WAS FILESYSTEM WHILE THE READ IS KEYVALUE, AND THAT GAP IS WHY
    # SOCCER HAD SETTLED ZERO ORDERS ALL-TIME.
    #
    # The block above says these files are "a filesystem write on
    # live-odds-worker" and therefore unreachable from refresh-worker. THAT IS
    # FALSE under the keyvalue backend: `_keyvalue_backed` excludes exactly one
    # marker (`migration_runs/`), so
    # `soccer_source/<league>/api/live_state/live_state_<date>.json` crosses
    # services like everything else. Verified 2026-08-26.
    #
    # What actually failed is that the league names came from
    # `source.iterdir()` -- a real directory listing. On refresh-worker, where
    # `settle_orders` runs, that directory does not exist, so `league_dirs` was
    # EMPTY and this entire branch was skipped. `read_json_file` can fetch any
    # path it can NAME; it just had no names. The reader was never the problem.
    #
    # WHY IT MATTERS MORE THAN THE AGGREGATE: `match_box` spans `in` AND `post`,
    # while the aggregate's `games` is in-play only and its `finals` list is
    # published on a single rolling date. MEASURED 2026-08-26 -- la_liga logged
    # `BOX_REUSED ... final_cached=1` for 2026-08-25 at 04:5xZ while settlement
    # for that same date reported `no_soccer_live_state_for_date`. The final
    # existed, in a file this service could have read by name, and nothing
    # looked for it.
    #
    # UNION, NOT REPLACEMENT. The filesystem listing stays first: on
    # live-odds-worker and on a dev box those directories are real, and a league
    # present on disk but absent from the catalogue must not stop being read.
    # The catalogue is 10 names, read once per resolver, and a name with no
    # artifact costs one absent-key lookup.
    source = root / "soccer_source"
    try:
        league_names = [d.name for d in sorted(source.iterdir()) if d.is_dir()] if source.exists() else []
    except OSError:
        league_names = []
    try:
        from syndicate.features.soccer.sources import LEAGUE_DISPLAY_NAMES

        for name in LEAGUE_DISPLAY_NAMES:
            if name not in league_names:
                league_names.append(name)
    except Exception:  # pragma: no cover - deploy-skew guard
        # A catalogue we cannot import degrades to the old filesystem-only
        # behaviour rather than to an exception on the board build.
        pass

    seen = {(g["home"].get("name"), g["away"].get("name")) for g in lens_games}
    for league_name in league_names:
        league_dir = source / league_name
        payload = read_json_file(
            league_dir / "api" / "live_state" / f"live_state_{selected_date}.json"
        )
        if not isinstance(payload, dict):
            continue
        saw_source = True
        age = _lens_generated_age_seconds(payload)
        if age is not None:
            oldest_age = age if oldest_age is None else max(oldest_age, age)
        match_box = payload.get("match_box")
        if not isinstance(match_box, dict):
            continue
        for record in match_box.values():
            if not isinstance(record, dict):
                continue
            state = state_by_token.get(str(record.get("status_state") or "").strip().lower())
            # `final` is also asserted by its own boolean. Trust either: a match
            # that has ended must not keep pricing as live because one of the
            # two fields is absent.
            if state != "final" and bool(record.get("final")):
                state = "final"
            if not state:
                continue
            key = (record.get("home_team"), record.get("away_team"))
            if key in seen and state == "live":
                # Already carried by the aggregate; do not double-count.
                continue
            _add(record, state)

    if not saw_source:
        return None
    return lens_games, oldest_age


def _lens_fingerprint(lens_games: list, age_seconds: float | None) -> dict:
    """A stable identity for the live-lens input that actually drove a correction.

    Hashes the NORMALISED games rather than the raw snapshot on purpose. The raw
    payload carries timestamps and render metadata that churn between ticks
    without changing a single game state, so hashing it would produce a
    fingerprint that always differs and therefore says nothing. The normalised
    list is exactly what the join reads, so two boards with the same digest were
    corrected from the same effective input.

    Cheap by construction -- a digest and three counts, on the order of a
    hundred bytes -- because the alternative (archiving the snapshot itself) was
    measured at ~5.76 GB/day against a 256 MB store. See the note at the return
    site.
    """
    import hashlib

    digest = hashlib.sha256()
    for game in lens_games:
        if not isinstance(game, dict):
            continue
        home = (game.get("home") or {}).get("name") or (game.get("home") or {}).get("abbr") or ""
        away = (game.get("away") or {}).get("name") or (game.get("away") or {}).get("abbr") or ""
        digest.update(
            "|".join(
                [
                    str(away),
                    str(home),
                    str(game.get("state") or ""),
                    str(game.get("home_score")),
                    str(game.get("away_score")),
                ]
            ).encode("utf-8")
        )
        digest.update(bytes([10]))
    states: dict[str, int] = {}
    for game in lens_games:
        if isinstance(game, dict):
            key = str(game.get("state") or "unknown")
            states[key] = states.get(key, 0) + 1
    return {
        "sha256_12": digest.hexdigest()[:12],
        "games": len(lens_games),
        "states": states,
        # The snapshot's own age at read time. Two boards can share a digest and
        # differ in age -- that means the lens stopped moving, not that the
        # board changed.
        "age_seconds": round(age_seconds, 1) if age_seconds is not None else None,
    }


def attach_live_game_state_from_lens(grid: list, *, sport: str, selected_date: str) -> dict:
    """Correct a FROZEN chip game state from the live lens (`#413`).

    REPORTED FROM THE BOARD: "we need live state to update, we had the MIL SD
    game still showing and its final now."

    NOT ARTIFACT LAG, which is what it looks like. Measured 2026-08-13 against a
    board artifact **5 minutes old**: MIL @ SD read `live / TOP 9` while the live
    lens read `Final`, and CLE @ DET read `BOT 1` two hours after first pitch.
    The artifact was fresh; its input was frozen.

    THE MECHANISM is `_mlb_feed_live_payload` (blueprints/home.py): it reads the
    cached `raw_feed_live_path` file and returns it if it EXISTS, consulting the
    live API only when the file is absent. So whenever a game's feed was first
    captured becomes that game's permanent state for the rest of the day -- one
    captured in the 1st inning reads `BOT 1` forever, one captured in the 9th
    reads `TOP 9` through the final out. Presence is being used where freshness
    was meant, the same defect `#128` documented for mtime in this same feature.

    WHY OVERLAY RATHER THAN FIX THE READER. Two consumers on the same box
    disagree: the live lens does a real status fetch and is right, the chip reads
    the frozen file and is wrong. The lens snapshot is already read here for the
    prop join, so this is one more join over a payload in hand -- no extra fetch,
    no compute in a request path. Fixing the cache reader is the deeper fix and
    is worth doing, but it re-introduces per-game network I/O into a path that
    already has an 8s wall-clock budget for 15 games, so it does not belong in
    the same change as an urgent board correction.

    MLB ONLY, because the live lens' status is MLB StatsAPI-derived. Other sports
    keep the chip and get a stated reason rather than a silent no-op.

    THREE GUARDS, all of which matter:

    - A STALE SNAPSHOT MAY NOT OVERRIDE A FRESH CHIP. The snapshot carries its
      own `generatedAt`; past `_LENS_STATE_MAX_AGE_SECONDS` this refuses to touch
      anything and says why. Without it, a wedged live lens would freeze the
      board harder than the bug being fixed.
    - FINAL IS TERMINAL. A game the board already calls final is never moved back
      to live, whatever the snapshot says. Final only ever becomes wrong in one
      direction, and an un-finaled game re-opens edges on a settled market --
      exactly what `live_edge_policy` refuses.
    - A LENS FOR ANOTHER SLATE MAY NOT CORRECT THIS ONE. There is one snapshot
      per sport, always for `central_today_iso()`, and the join is by team pair
      only -- so on a past date it applied TOMORROW's states to yesterday's
      rows, and MLB series make that match rather than no-op. See the block at
      the gate itself for the 2026-09-03 measurement (2 of 9 finals lost).
      FINAL IS TERMINAL does not cover it: a row still reading `live` from a
      frozen chip is unprotected, which is exactly the row that got moved.
    """
    if sport not in _LIVE_GAME_STATE_SPORTS:
        return {"supported": False, "reason": f"no live status source wired for {sport}", "rows_corrected": 0}
    from syndicate.features.shared.doubleheader import (
        BEYOND_MAX_GAP,
        MAX_SAME_GAME_GAP_SECONDS,
        central_clock_start_epoch,
        pick_by_start_time,
        start_epoch,
    )

    try:
        from syndicate.features.shared.refresh_state_store import data_root, read_json_file
        from syndicate.features.shared.team_aliases import teams_match

        if sport == "soccer":
            resolved = _soccer_live_state_games(selected_date)
            if resolved is None:
                return {
                    "supported": True,
                    "reason": "no published live-state artifact for any league",
                    "rows_corrected": 0,
                }
            lens_games, age_seconds = resolved
            if not lens_games:
                return {
                    "supported": True,
                    "reason": "live-state artifacts carry no in-play or finished matches",
                    "snapshot_age_seconds": round(age_seconds, 1) if age_seconds is not None else None,
                    "rows_corrected": 0,
                }
            # Same bound as MLB's, and for the same reason: a wedged poller must
            # not freeze the board harder than the bug this fixes.
            if age_seconds is not None and age_seconds > _LENS_STATE_MAX_AGE_SECONDS:
                return {
                    "supported": True,
                    "reason": "live-state artifact is staler than the chip it would correct",
                    "snapshot_age_seconds": round(age_seconds, 1),
                    "rows_corrected": 0,
                }
        elif sport in ("ncaaf", "nfl"):
            # ONE ARM FOR BOTH FOOTBALL CODES. They were never different: the two
            # pollers parse the SAME ESPN scoreboard into the same record shape and
            # both key their capture by kickoff date, so duplicating this block for
            # `nfl` would have been fifty lines that can drift apart. The only
            # sport-specific part is which reader to call, below.
            #
            # THE POLLER'S ESPN CAPTURE, per ESPN date, for the dates this grid's
            # kickoffs fall on (the same Eastern-date helper settlement uses).
            # Only in-play and finished games are offered: a pregame capture
            # has nothing to correct. A capture older than the bound is skipped
            # rather than trusted -- a mid-game record never refreshed must not
            # set a state -- and FINAL IS TERMINAL is enforced below as for
            # every sport. Football teams play weekly, so a team pair cannot
            # match a different game across these adjacent dates.
            try:
                from syndicate.features.shared.bet_status_nfl import kickoff_capture_dates
            except Exception:  # pragma: no cover - deploy-skew guard
                kickoff_capture_dates = None
            capture_dates: set[str] = {str(selected_date)}
            for row in grid:
                raw_kickoff = str((row or {}).get("commence_time") or "").strip() if isinstance(row, dict) else ""
                if kickoff_capture_dates is not None and raw_kickoff:
                    capture_dates.update(kickoff_capture_dates(raw_kickoff))
            now_epoch = time.time()
            lens_games = []
            ages: list[float] = []
            stale_dates = 0
            for capture_date in sorted(capture_dates):
                _read_capture = _read_ncaaf_capture if sport == "ncaaf" else _read_nfl_capture
                captured, fetched_at = _read_capture(capture_date)
                if not captured:
                    continue
                if fetched_at is None or now_epoch - fetched_at > _LENS_STATE_MAX_AGE_SECONDS:
                    stale_dates += 1
                    continue
                ages.append(now_epoch - fetched_at)
                for captured_game in captured:
                    if captured_game.get("final"):
                        state = "final"
                    elif captured_game.get("in_progress"):
                        state = "live"
                    else:
                        continue
                    lens_games.append(
                        {
                            "state": state,
                            "home": {"name": captured_game.get("home_team"), "abbr": captured_game.get("home_abbr")},
                            "away": {"name": captured_game.get("away_team"), "abbr": captured_game.get("away_abbr")},
                            "detailed": captured_game.get("status"),
                            "home_score": captured_game.get("home_score"),
                            "away_score": captured_game.get("away_score"),
                        }
                    )
            age_seconds = min(ages) if ages else None
            if not lens_games:
                return {
                    "supported": True,
                    # NAMES THE SPORT IT DESCRIBES. Hardcoding "ncaaf" here once the
                    # arm serves both would report an nfl miss as an ncaaf one --
                    # a reason string that misattributes is worse than none.
                    "reason": (f"{sport} capture is staler than the chip it would correct"
                               if stale_dates and not ages
                               else f"{sport} capture carries no in-play or finished games"),
                    "capture_dates": sorted(capture_dates),
                    "rows_corrected": 0,
                }
        else:
            snapshot = read_json_file(data_root() / "live" / f"{sport}_live_lens.json")
            if not isinstance(snapshot, dict):
                return {"supported": True, "reason": "no published live-lens snapshot", "rows_corrected": 0}
            page = snapshot.get("page_context") if isinstance(snapshot.get("page_context"), dict) else snapshot

            # THIRD GUARD: A LENS FOR ANOTHER SLATE MAY NOT CORRECT THIS ONE.
            #
            # There is exactly ONE snapshot key per sport -- `live/<sport>_
            # live_lens.json`, rewritten every 60s for `central_today_iso()`
            # -- and the join below is by TEAM PAIR only. So serving a PAST
            # date used to apply TODAY's states to yesterday's rows. It could
            # not no-op, because MLB series repeat a matchup on consecutive
            # days, which is the case that matches.
            #
            # MEASURED 2026-09-03, and it cost real outcomes. The slate was 9
            # games and StatsAPI says all 9 went Final; the board scored 7.
            # `lens_games: 16` (the 09-04 slate), `rows_corrected: 187`,
            # `transitions: {"live->pregame": 187}` -- and 187 is exactly the
            # ATH @ SEA row count, the one 09-03 matchup that plays again on
            # 09-04. Its Final 7-4 was driven back to `pregame` by tomorrow's
            # lens, so `live_gameline_score` never saw it. (The other loss,
            # STL @ LAD, is the mirror image: it does NOT repeat, so it went
            # unmatched and kept its frozen `live 2-1` chip. Both games were
            # final ~25 min BEFORE the artifact was built -- 05:05Z/05:09Z vs
            # a 05:33:14Z build -- so neither is late-game lag.)
            #
            # `selected_date` was already a parameter of this function. It
            # reached only the log line in the `except` below, which is the
            # worst place for it: the argument LOOKS honoured at the call site.
            #
            # DATING THE SNAPSHOT IS THE WRONG FIX and is explicitly out of
            # scope -- `learnings.md:3722` prices it at ~5.76 GB/day for MLB
            # alone into a 256 MB keyvalue store already at 86.8%, and a dated
            # path silently takes a TTL under `volatile-lru`, so the archive
            # would be the first thing evicted. The snapshot already CARRIES
            # its slate date (`mlb/live_lens.py`, inside `page_context`, and
            # `apply_game_board_contract` preserves it), so the gate is a pure
            # read-side comparison at zero storage cost.
            #
            # ABSENT IS REFUSED, NOT WAVED THROUGH. An undated snapshot cannot
            # be shown to describe this slate, and the permissive branch is the
            # one that just lost two finals. It gets its OWN reason so the two
            # refusals never read as one: "no date" is a snapshot-shape defect
            # worth chasing, "wrong date" is this guard working as intended.
            lens_date = str(page.get("date") or snapshot.get("date") or "").strip()
            if not lens_date:
                return {
                    "supported": True,
                    "reason": "live-lens snapshot carries no slate date to check against",
                    "requested_date": selected_date,
                    "rows_corrected": 0,
                }
            if lens_date != str(selected_date):
                return {
                    "supported": True,
                    "reason": "live-lens snapshot is for a different slate date",
                    "lens_date": lens_date,
                    "requested_date": selected_date,
                    "rows_corrected": 0,
                }

            games = page.get("games") if isinstance(page.get("games"), list) else []
            if not games:
                return {"supported": True, "reason": "snapshot carries no games", "rows_corrected": 0}

            age_seconds = _lens_generated_age_seconds(page)
            if age_seconds is not None and age_seconds > _LENS_STATE_MAX_AGE_SECONDS:
                return {
                    "supported": True,
                    "reason": "live-lens snapshot is staler than the chip it would correct",
                    "snapshot_age_seconds": round(age_seconds, 1),
                    "rows_corrected": 0,
                }

            lens_games = []
            for game in games:
                if not isinstance(game, dict):
                    continue
                abstract = str((game.get("status") or {}).get("abstract") or "").strip().lower()
                state = _LENS_ABSTRACT_TO_STATE.get(abstract)
                if not state:
                    continue
                score = (game.get("matchup") or {}).get("score") if isinstance(game.get("matchup"), dict) else {}
                lens_games.append(
                    {
                        "state": state,
                        "home": game.get("home") if isinstance(game.get("home"), dict) else {},
                        "away": game.get("away") if isinstance(game.get("away"), dict) else {},
                        "detailed": (game.get("status") or {}).get("detailed"),
                        "home_score": (score or {}).get("home"),
                        "away_score": (score or {}).get("away"),
                        # THE START, so a doubleheader's halves stay apart (see
                        # the join below). The snapshot's games carry no ISO
                        # `gameDate` -- only the Central clock its cards show
                        # (`startTime` "12:05 PM") and the slate date, checked
                        # equal to `selected_date` above.
                        "start": start_epoch(game.get("gameDate"))
                        or central_clock_start_epoch(lens_date, game.get("startTime")),
                    }
                )
    except Exception:
        _LOGGER.exception("BOOK_GRID_LENS_STATE_FAILURE sport=%s date=%s", sport, selected_date)
        return {"supported": True, "error": "live status join failed", "rows_corrected": 0}

    registry_id = None
    if sport == "ncaaf":
        try:
            from syndicate.features.shared.ncaaf_team_registry import resolve_ncaaf_team_id as registry_id
        except Exception:  # pragma: no cover - deploy-skew guard; the name match still runs
            registry_id = None

    def _side_matches(row_team, lens_side) -> bool:
        for key in ("name", "abbr"):
            token = (lens_side or {}).get(key)
            if token and teams_match(sport, row_team, token):
                return True
        if registry_id is not None:
            # NCAAF ONLY, and only after the name match fails: Florida A&M is
            # the school `teams_match` cannot place (canonical_team None) while
            # the registry resolves both spellings to id 50. The registry drops
            # ambiguous names, so this joins a row to its own team or nothing.
            row_id = registry_id(row_team)
            if row_id:
                for key in ("name", "abbr"):
                    token = (lens_side or {}).get(key)
                    if token and registry_id(token) == row_id:
                        return True
        return False

    # The team-pair resolution is memoised: `teams_match` over every row against
    # every game is the one place this could get expensive on a 3,385-row grid.
    # It memoises the pair's HITS, not one game: a pair is not a game.
    resolved: dict[tuple[str, str], list[dict]] = {}
    corrected = 0
    transitions: dict[str, int] = {}
    ambiguous_game = 0
    other_day_game = 0
    doubleheader_resolved = 0

    for row in grid:
        game = row.get("game")
        if not isinstance(game, dict):
            continue
        before = str(game.get("state") or "")
        if before == "final":
            continue
        home, away = row.get("home_team"), row.get("away_team")
        if not home or not away:
            continue
        key = (str(home), str(away))
        if key not in resolved:
            resolved[key] = [
                g for g in lens_games if _side_matches(home, g["home"]) and _side_matches(away, g["away"])
            ]
        pair_hits = resolved[key]
        if sport == "mlb":
            # A DOUBLEHEADER'S HALVES AND A SERIES' DAYS SHARE THIS PAIR. The
            # first hit used to win, so on 2026-09-22 TB @ NYY game 2's pregame
            # rows would have read game 1's `live` and then its `final` -- and a
            # tomorrow row in today's grid (the shard is keyed by capture date)
            # took today's state, which the THIRD GUARD above never covered: it
            # checks the SNAPSHOT's date, not the row's. The lens carries every
            # game of its slate (preview included), so both halves are
            # candidates and the one nearest the row's start wins; a pair it
            # cannot separate, or a lone game a day away, corrects nothing.
            hit, pick_reason = pick_by_start_time(
                pair_hits,
                row.get("commence_time") or game.get("start_time_utc"),
                start_of=lambda g: g.get("start"),
                max_gap_seconds=MAX_SAME_GAME_GAP_SECONDS,
            )
            if hit is None and pair_hits:
                if pick_reason == BEYOND_MAX_GAP:
                    other_day_game += 1
                else:
                    ambiguous_game += 1
            elif hit is not None and pick_reason != "single":
                doubleheader_resolved += 1
        else:
            hit = pair_hits[0] if pair_hits else None
        if hit is None or hit["state"] == before:
            continue
        game["state"] = hit["state"]
        # The frozen status token is wrong in exactly the way the state was --
        # leaving "TOP 9" on a game now marked final would swap one confident
        # wrong reading for another.
        game["status_token"] = "FINAL" if hit["state"] == "final" else (hit.get("detailed") or game.get("status_token"))
        if hit.get("home_score") is not None:
            game["home_score"] = hit["home_score"]
        if hit.get("away_score") is not None:
            game["away_score"] = hit["away_score"]
        game["state_source"] = {"soccer": "soccer_live_state", "ncaaf": "ncaaf_live_state_capture"}.get(sport, "mlb_live_lens")
        corrected += 1
        transitions[f"{before or 'unknown'}->{hit['state']}"] = transitions.get(f"{before or 'unknown'}->{hit['state']}", 0) + 1

    return {
        "supported": True,
        "lens_games": len(lens_games),
        "rows_corrected": corrected,
        # MLB only; reported at zero so "no doubleheader today" and "never ran"
        # stay distinguishable.
        "rows_resolved_by_start_time": doubleheader_resolved,
        "rows_ambiguous_game": ambiguous_game,
        "rows_refused_other_day_game": other_day_game,
        "snapshot_age_seconds": round(age_seconds, 1) if age_seconds is not None else None,
        # Named transitions, not a bare count: `live->final` is the reported bug
        # being fixed, while a flood of `pregame->live` would mean the chip join
        # is degrading and this is quietly carrying the whole board.
        "transitions": transitions,
        # THE SNAPSHOT'S IDENTITY, so a divergence here is ATTRIBUTABLE.
        #
        # The live-lens snapshot lives at ONE undated, MUTABLE key
        # (`data_root()/live/<sport>_live_lens.json`), so there is no historical
        # value of it and this correction cannot be re-derived after the fact.
        # `#625`(5) had to declare five whole blocks of the board artifact
        # UNREPLAYABLE for exactly this reason -- 167 of 167 rows whose
        # projection differed traced back to it.
        #
        # **DATING THE SNAPSHOT WAS MEASURED AND REJECTED** (2026-09-03): it is
        # KEYVALUE-backed, not a file -- `live/mlb_live_lens.json` is a single
        # **4,194,400-byte** key -- so one write per 60s tick is **~5.76 GB/day
        # for MLB alone against a 256 MB store** that is already 86.8% full with
        # 12,203 keys evicted. A dated path also picks up a TTL automatically,
        # and under `volatile-lru` that makes the archive the FIRST thing
        # evicted: ruinous AND unreliable.
        #
        # So this records the snapshot's FINGERPRINT instead -- about a hundred
        # bytes, on an artifact that IS dated, disk-backed and mirrorable. It
        # does not make the correction reproducible. It makes a divergence
        # ATTRIBUTABLE: two boards can be compared, and a replay can say "I had
        # a different lens input" instead of diverging for unstated reasons.
        "lens_fingerprint": _lens_fingerprint(lens_games, age_seconds),
    }


# `#425`. Flag only at or above this many DISTINCT GAMES carrying the same
# single value. Two or three games can tie by coincidence; four independent
# games agreeing to full float precision cannot happen to a working model.
# Deliberately conservative, because a false positive BLANKS a real projection
# and that is worse than the gap it closes.
_MIN_GAMES_FOR_DEGENERACY_VERDICT = 4


def _projection_unit_key(row: dict[str, Any]) -> tuple:
    """The GAME (or player-in-game) a row belongs to.

    Counting ROWS here would be wrong and would manufacture false positives:
    alt lines put many rows on one game, so a 3-game slate with 40
    `spreads_alt` rows would look like 40 agreeing units. The 2026-08-13 NFL
    board carried 117 rows on a single game.
    """
    event_id = str(row.get("event_id") or "").strip()
    game = event_id or (str(row.get("home_team") or ""), str(row.get("away_team") or ""))
    player = str(row.get("player_name") or "").strip()
    return (game, player) if player else (game,)


def _projected_value(projection: dict[str, Any]) -> Any:
    """`projected_raw` where present, else `projected`.

    Raw is the MODEL's output, before calibration. Calibration mapping several
    distinct inputs onto one output is a real but DIFFERENT bug, and reading
    the calibrated value would conflate the two.
    """
    if projection.get("projected_raw") is not None:
        return projection.get("projected_raw")
    return projection.get("projected")


def detect_degenerate_projections(grid: list, *, sport: str) -> dict:
    """`#425`. Report any (kind, market, segment) whose projection is ONE value.

    WHY THIS EXISTS, AND WHY A SKILL NOTE CANNOT REPLACE IT. On 2026-08-13 the
    NFL board served `margin 0.96 / total 44.38 / home_win 0.5267` on ALL 16
    preseason games across FOUR dates, and **nothing anywhere reported it**. It
    was found by a human noticing that every card looked the same. The cause
    was not a bad model: the nflverse play-by-play was absent from the root the
    generator resolved, so every club rated neutral and 300 seeds ran over two
    identical league-average teams.

    That is exactly the case a backtested skill note CANNOT catch. `skill_note`
    asks "did this model predict well historically"; a model with genuine skill
    still emits a constant today if today's input went missing. Skill is a
    property of the MODEL, this is a property of the RUN.

    Covers every sport by construction: it reads the grid after whichever
    per-sport branch ran, so a producer wired later is covered without being
    touched. That is the whole point of `#425` -- `skill_note` is called in
    exactly one of seven builders, and a check covering one of seven producers
    will be absent the next time it matters.

    Returns `{}` when there is nothing to say, so a healthy board adds no keys.
    """
    groups: dict[tuple, dict[str, Any]] = {}
    for row in grid:
        if not isinstance(row, dict):
            continue
        projection = row.get("projection")
        if not isinstance(projection, dict):
            continue
        value = _projected_value(projection)
        if value is None:
            continue
        key = (
            str(row.get("kind") or ""),
            str(row.get("market") or ""),
            str(row.get("segment") or ""),
        )
        bucket = groups.setdefault(key, {"values": set(), "units": set(), "rows": []})
        bucket["values"].add(value)
        bucket["units"].add(_projection_unit_key(row))
        bucket["rows"].append(row)

    findings: list[dict[str, Any]] = []
    for (kind, market, segment), bucket in sorted(groups.items()):
        units = len(bucket["units"])
        if len(bucket["values"]) != 1 or units < _MIN_GAMES_FOR_DEGENERACY_VERDICT:
            continue
        value = next(iter(bucket["values"]))
        findings.append(
            {
                "sport": sport,
                "kind": kind,
                "market": market,
                "segment": segment,
                "value": value,
                "games": units,
                "rows": len(bucket["rows"]),
            }
        )
        for row in bucket["rows"]:
            projection = row.get("projection")
            if isinstance(projection, dict):
                projection["degenerate"] = True
                # Named the same way the existing suppression reason is
                # (`#377`/`#367`), so an empty cell stays attributable rather
                # than mysterious and the board needs no new field to render it.
                projection.setdefault(
                    "projection_unavailable_reason",
                    f"projection is a single constant ({value}) across {units} games "
                    "-- the model had no usable input for this slate",
                )

    if not findings:
        return {}
    for finding in findings:
        _LOGGER.warning(
            "DEGENERATE_PROJECTION sport=%s kind=%s market=%s segment=%s value=%s games=%s rows=%s",
            finding["sport"], finding["kind"], finding["market"],
            finding["segment"], finding["value"], finding["games"], finding["rows"],
        )
    return {
        "degenerate_projection_groups": len(findings),
        "degenerate_projections": findings,
    }


def _enforce_live_edge_policy(grid: list) -> dict:
    """No row keeps an edge the live-edge policy refuses — whatever produced it.

    WHY THIS IS AT THE WRAPPER AND NOT IN A PRODUCER. Every projection producer
    is *supposed* to call `live_edge_unavailable_reason` itself, and each one
    believes it does. Measured on production 2026-08-16 18:38Z, soccer:
    **27 rows carried an edge on a game whose own `game.state` read `final`**,
    plus 9 on live games from a pregame projection. GRO @ ADO, `final`, 4-1,
    served `edge_vs_line: -0.175` on `spreads -0.0` — a settled market with a
    number next to it.

    The producer's refusal was real and unreachable. `soccer_projections`
    `_price_against_market` opens with `if model_prob is None: return`, and
    `_mean_projection` sets `model_prob_over: None` with `edge_vs_line: <x>` —
    so every mean-based row, which is every soccer game spread and total,
    returned before the refusal. The comment attached to that refusal claimed
    it ran "for every row, mean-based and probability-based alike. Checked
    rather than assumed." It did not, and the early return three lines above it
    was why.

    This is the exact argument `attach_projections`'s own docstring makes for
    the degeneracy check: thirteen return sites across seven sports, and
    patching each is how three of four paths get fixed and the fourth stays
    broken. So the policy is enforced once, here, over the finished grid, where
    no producer's control flow can route around it.

    BOTH EDGE CONTRACTS, because a mean-based row's edge lives in the other one.
    Clearing only `edge_vs_market_pct` is precisely how these rows stayed
    bettable while looking suppressed — the same defect WNBA shipped in 2026-08
    and soccer inherited.

    IDEMPOTENT AND CONSERVATIVE. A producer that already refused correctly hits
    no rows here. `live_edge_unavailable_reason` allows a live-aware projection
    (MLB's live re-sim is the signal worth ranking, not the failure) and allows
    unknown state, so this cannot blank the board when the game-state join
    degrades. Verified against production before shipping: MLB's 3 live-aware
    edges survive.
    """
    from syndicate.features.shared.live_edge_policy import live_edge_unavailable_reason

    cleared = 0
    withheld = 0
    kickoff_hits = 0
    kickoff_fallback = _kickoff_fallback_enabled()
    kickoff_extra_sports = _kickoff_fallback_extra_sports() if kickoff_fallback else frozenset()
    now = datetime.now(timezone.utc)
    reasons: dict[str, int] = {}
    for row in grid:
        # `dict`, not `Mapping`: this module does not import `Mapping`, and the
        # rows are the grid's own mutable dicts -- every other join in this file
        # writes back into them directly.
        if not isinstance(row, dict):
            continue
        projection = row.get("projection")
        if not isinstance(projection, dict):
            continue
        has_edge = projection.get("edge_vs_market_pct") is not None or projection.get("edge_vs_line") is not None
        sport_key = str(row.get("sport") or "").strip().lower()
        in_scope = sport_key in LIVE_PROBABILITY_WITHHELD_SPORTS
        # EDGE-ONLY kickoff fallback for sports listed in SYNDICATE_LIVE_EDGE_KICKOFF_FALLBACK_SPORTS (absent = none):
        # same clock check, but the probability is NOT withheld (that stays NFL / NCAAF / NCAAB / WNCAAB's decision).
        edge_only_kickoff = kickoff_fallback and sport_key in kickoff_extra_sports
        if not has_edge and not in_scope:
            continue
        reason = live_edge_unavailable_reason(row)
        if not reason and kickoff_fallback and (in_scope or (edge_only_kickoff and has_edge)):
            reason = _kickoff_passed_reason(row, now=now)
            if reason:
                kickoff_hits += 1
        if not reason:
            continue
        if has_edge:
            projection["edge_vs_market_pct"] = None
            projection["edge_vs_line"] = None
            # Do not overwrite a producer's own, more specific reason if it managed
            # to set one and still left an edge behind -- that would erase the more
            # informative message. In practice a row reaching here has none.
            projection.setdefault("edge_unavailable_reason", reason)
            cleared += 1
            reasons[reason] = reasons.get(reason, 0) + 1
        if in_scope:
            withheld += _withhold_pregame_probability(projection, reason)
    # Reported even when zero: a counter that only appears on failure cannot
    # confirm the sweep ran, which is the rule this repo keeps relearning.
    out = {
        "live_edge_enforced_rows": cleared,
        "live_edge_enforced_reasons": reasons,
        "live_probability_withheld_rows": withheld,
    }
    if kickoff_fallback:
        out["live_edge_kickoff_fallback_rows"] = kickoff_hits
    return out


# KICKOFF FALLBACK (lane board-memory-owner, 2026-12-11; football-owner lead, findings_2026-12-11_nfl_live_props.md).
# `live_edge_unavailable_reason` keys on the row's joined `game.state` only and ALLOWS unknown state. The NFL props
# fetcher keeps started games in scope for 4.5 h and rewrites the week CSV with in-play lines, so a prop row whose
# chip join missed (or whose chip still reads pregame in the first minutes) kept the pregame sim's probability and
# edge against an in-play line. With this switch on, a row in LIVE_PROBABILITY_WITHHELD_SPORTS whose own LATEST
# `commence_time` is past by the grace, and whose projection is not live-aware, is treated as in-play. Default OFF:
# it removes edges, so it is a betting change (risk reduction) and loads only with the user's yes.
KICKOFF_FALLBACK_ENV = "SYNDICATE_LIVE_EDGE_KICKOFF_FALLBACK"
_KICKOFF_FALLBACK_GRACE_SECONDS = 120


def _kickoff_fallback_enabled() -> bool:
    return str(os.environ.get(KICKOFF_FALLBACK_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


KICKOFF_FALLBACK_SPORTS_ENV = "SYNDICATE_LIVE_EDGE_KICKOFF_FALLBACK_SPORTS"


def _kickoff_fallback_extra_sports() -> frozenset:
    """Sports OUTSIDE `LIVE_PROBABILITY_WITHHELD_SPORTS` that also get the kickoff check on their EDGE (lane
    board-memory-owner, 2026-12-23, coordinator ask after the NBA props tip-off read: 11 of 17,289 NBA prop sightings
    on 12-21 read `pregame` after tip-off and kept their edge until the 2 h stale-kickoff backstop). Comma list,
    e.g. `nba`; absent = empty = today's behaviour. Needs `SYNDICATE_LIVE_EDGE_KICKOFF_FALLBACK` on as well. Removes
    edges, so loading it is a betting change (risk reduction). The probability is never withheld for these sports.
    """
    raw = str(os.environ.get(KICKOFF_FALLBACK_SPORTS_ENV) or "")
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def _kickoff_passed_reason(row: dict, *, now: datetime) -> str | None:
    from syndicate.features.shared.live_edge_policy import game_state_of, projection_is_live_aware

    state = game_state_of(row)
    if state in {"live", "in_progress", "final", "completed"} or projection_is_live_aware(row):
        return None
    game = row.get("game") if isinstance(row.get("game"), dict) else {}
    starts = []
    for raw in (row.get("commence_time"), game.get("start_time_utc")):
        try:
            start = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
        except ValueError:
            continue
        starts.append(start if start.tzinfo else start.replace(tzinfo=timezone.utc))
    if not starts:
        return None
    latest = max(starts)
    if (now - latest).total_seconds() < _KICKOFF_FALLBACK_GRACE_SECONDS:
        return None
    return (f"kickoff passed ({latest.strftime('%Y-%m-%dT%H:%MZ')}) while game state reads "
            f"{state or 'unknown'}: a pregame projection cannot be priced against an in-play line")


# THE LIVE WIN% IS WITHHELD TOO, NOT ONLY THE EDGE `[2026-10-15, lane live-winpct-blank]`. User decision in chat,
# "Blank the live Win%": keep the pregame projection, labelled as the pregame sim, but show no probability on an
# in-play line unless a live re-sim priced it. The edge refusal above left `model_prob_over` in place, and
# `layer2_board` served it as Win% and as "Our sim has the over 29.5 at 83.2%": the pregame normal (TEN@HOU
# 41.18 / 12.14) evaluated at a mid-game line. On 10-11/10-12, 11,999 of 12,563 NFL ledger rows first seen live
# carried one, and sims of 0.9-1.0 realised 0.458 (diagnostic H-NFL, lane sim-gap-ev-study). NCAAF: 5,289 of 10,737 on 10-10.
# NFL + NCAAF ONLY: the decision named these two, and MLB is in its postseason, where the board does not change.
# A live re-sim row is untouched -- the policy allows `live_aware` projections, and `live_projection_join` (which
# runs after this sweep in `book_grid_artifact`) gives a row it prices its live number back.
# NCAAB + WNCAAB JOINED 2026-11-03 (lane wncaab-module, user "Yes, blank it"). On the 11-03 grids (23:10Z), 15 live
# men's rows and 1,228 final rows served the pregame sim's probability at an in-play line, e.g. "over 104.5 at 0.985"
# for a women's game that finished 61-45 against a pregame projection of 135.4. Their edges were already withheld;
# the 7 live re-sim rows keep their live probability and edge (the join prices them from `live_model_prob_over`).
LIVE_PROBABILITY_WITHHELD_SPORTS = frozenset({"nfl", "ncaaf", "ncaab", "wncaab"})


def _withhold_pregame_probability(projection: dict, reason: str) -> int:
    """Move a pregame probability off an in-play row, the way `live_projection_join` does. 1 if one moved."""
    projection["pregame_on_live"] = True
    probability = projection.get("model_prob_over")
    if probability is None:
        return 0
    projection.setdefault("sim_model_prob_over", probability)
    projection["model_prob_over"] = None
    projection.setdefault(
        "model_prob_over_unavailable_reason",
        f"pregame sim probability withheld on an in-play line ({reason}); kept as `sim_model_prob_over`",
    )
    return 1


# NFL PREGAME PROP MODEL HOLD (lane board-memory-owner, 2026-12-11). The football owner graded the NFL pregame prop
# model against the de-vigged pregame book, weeks 4-14, 145 games: it LOSES on every yard and count market it graded
# (dBrier receiving yards +0.014, rushing yards +0.022, passing yards +0.055, receptions +0.014; all CIs clear of
# zero). The board still served it: 850 of 1,230 NFL prop rows on the 12-11 01:57Z board carried a positive model
# edge. Per CELL (sport x market x pregame), never the sport: with the switch set to a market list (or `graded`),
# those pregame rows keep their projection and price, but their model probability and model edge are withheld with
# a named reason, like a live row. Default OFF; it removes edges, so it is a betting change (risk reduction).
NFL_PROP_MODEL_HOLD_ENV = "SYNDICATE_NFL_PROP_MODEL_HOLD"
# Cells are STATS, not market labels: the NFL book grid's `market` is the producer's DISPLAY label ("Receiving
# Yards", `nfl/props._NFL_PROP_MARKET_TO_STAT`), while OddsAPI / exchange rows use keys ("player_reception_yds").
# Both normalise to the stat through `_nfl_prop_cell`, so an env list may name either form.
_NFL_PROP_MODEL_HOLD_GRADED = frozenset({"receiving_yards", "rushing_yards", "passing_yards", "receptions"})
_NFL_ODDSAPI_PROP_STATS = {
    "player_reception_yds": "receiving_yards", "player_rush_yds": "rushing_yards", "player_pass_yds": "passing_yards",
    "player_receptions": "receptions", "player_rush_attempts": "rushing_attempts",
    "player_pass_attempts": "passing_attempts", "player_pass_tds": "passing_tds",
    "player_pass_interceptions": "interceptions", "player_anytime_td": "anytime_td",
}


def _nfl_prop_cell(market: Any) -> str:
    raw = str(market or "").strip()
    try:
        from syndicate.features.nfl.props import _NFL_PROP_MARKET_TO_STAT
    except Exception:  # pragma: no cover - deploy-skew guard; keys still map
        _NFL_PROP_MARKET_TO_STAT = {}
    by_label = {str(k).strip().casefold(): v for k, v in _NFL_PROP_MARKET_TO_STAT.items()}
    key = raw.lower()
    if key.endswith("_alternate"):
        key = key[: -len("_alternate")]
    return by_label.get(raw.casefold()) or _NFL_ODDSAPI_PROP_STATS.get(key) or key


def _nfl_prop_model_hold_markets() -> frozenset:
    return _hold_markets_from_env(NFL_PROP_MODEL_HOLD_ENV, _NFL_PROP_MODEL_HOLD_GRADED, cell=_nfl_prop_cell)


def _hold_nfl_prop_model_cells(grid: list) -> dict:
    return _hold_prop_model_cells(grid, sport="nfl", markets=_nfl_prop_model_hold_markets(), cell=_nfl_prop_cell,
                                  evidence="graded below the de-vigged book (weeks 4-14)")


# NHL sibling (lane board-memory-owner, 2026-12-11), its own key so each loads on its own yes. Default OFF.
# NHL owner's grades (findings_2026-12-04_nhl_props_accuracy.md; Brier minus de-vigged book, first pregame
# sightings, game-bootstrap CI95): SOG 11-21..12-09 n 2,870 / 140 games +0.00894 [+0.00375, +0.01371];
# ASSISTS 11-21..12-03 n 1,859 / 101 games +0.0055 [+0.0015, +0.0097]; Polymarket player_assists ROI -10.6%
# [-19.2, -0.0] over 34 games. NOT held: GOALS (Brier ties), SAVES (CI spans 0), and POINTS -- it also trails
# (+0.00442 [+0.00087, +0.00791]) but stays live until its pre-registered 12-31 grade, which needs the recorder's
# model probability. Cells are the NHL market CODES (`nhl/prop_projections.market_code`): the grid stores the code
# ("SOG"), Polymarket rows the OddsAPI key ("player_assists"); both normalise.
NHL_PROP_MODEL_HOLD_ENV = "SYNDICATE_NHL_PROP_MODEL_HOLD"
_NHL_PROP_MODEL_HOLD_GRADED = frozenset({"SOG", "ASSISTS"})


def _nhl_prop_cell(market: Any) -> str:
    try:
        from syndicate.features.nhl.prop_projections import market_code
    except Exception:  # pragma: no cover - deploy-skew guard
        return str(market or "").strip().upper()
    return market_code(market) or str(market or "").strip().upper()


def _nhl_prop_model_hold_markets() -> frozenset:
    return _hold_markets_from_env(NHL_PROP_MODEL_HOLD_ENV, _NHL_PROP_MODEL_HOLD_GRADED, cell=_nhl_prop_cell)


def _hold_nhl_prop_model_cells(grid: list) -> dict:
    return _hold_prop_model_cells(grid, sport="nhl", markets=_nhl_prop_model_hold_markets(), cell=_nhl_prop_cell,
                                  evidence="graded below the de-vigged book (11-21..12-09)")


def _hold_markets_from_env(env: str, graded: frozenset, *, cell) -> frozenset:
    raw = str(os.environ.get(env) or "").strip()
    if raw.lower() in {"", "0", "off", "false", "no"}:
        return frozenset()
    if raw.lower() in {"1", "on", "true", "yes", "graded"}:
        return graded
    return frozenset(cell(part.strip()) for part in raw.split(",") if part.strip())


def _hold_prop_model_cells(grid: list, *, sport: str, markets: frozenset, cell, evidence: str) -> dict:
    from syndicate.features.shared.live_edge_policy import game_state_of

    held: dict[str, int] = {}
    for row in grid:
        if not isinstance(row, dict) or str(row.get("sport") or "").strip().lower() != sport:
            continue
        market = cell(row.get("market"))
        if market not in markets:
            continue
        if game_state_of(row) in {"live", "in_progress", "final", "completed"}:
            continue  # the live sweep owns these
        projection = row.get("projection")
        if not isinstance(projection, dict):
            continue
        reason = f"{sport} pregame {market} model {evidence}: model probability and edge held"
        touched = False
        if projection.get("edge_vs_market_pct") is not None or projection.get("edge_vs_line") is not None:
            projection["edge_vs_market_pct"] = None
            projection["edge_vs_line"] = None
            projection.setdefault("edge_unavailable_reason", reason)
            touched = True
        probability = projection.get("model_prob_over")
        if probability is not None:
            projection.setdefault("sim_model_prob_over", probability)
            projection["model_prob_over"] = None
            projection.setdefault("model_prob_over_unavailable_reason", reason)
            touched = True
        if touched:
            projection["model_cell_held"] = True
            held[market] = held.get(market, 0) + 1
    return {f"{sport}_prop_model_hold_rows": sum(held.values()), f"{sport}_prop_model_hold_by_market": held}


_OUT_PLAYER_FEED_ROOTS = {
    "wnba": ("SYNDICATE_WNBA_SOURCE_ROOT", "wnba_source"),
    "nba": ("SYNDICATE_NBA_SOURCE_ROOT", "nba_source"),
}


def _injury_feed_root(sport: str) -> Path | None:
    from syndicate.features.shared.source_roots import preferred_artifact_roots

    env_var, local_dir = _OUT_PLAYER_FEED_ROOTS[sport]
    for root in preferred_artifact_roots(__file__, env_var=env_var, local_dir_name=local_dir):
        if (Path(root) / "data" / "raw" / "injuries.csv").is_file():
            return Path(root)
    return None


def _flag_out_player_props(grid: list, *, sport: str, selected_date: str) -> dict:
    """Flag basketball prop rows whose player is OUT on the injury feed, and clear their edges.

    The baseline props path refuses these lines at `export_props_edges_local`
    (`basketball_props_availability`, lane wnba-props-out-player-leak), but the
    boards are built from BOOKMAKER QUOTES, so an OUT player's quote still
    reached both: unmatched to any projection, and in Layer 2 ranked on market
    EV alone. Same rule as that path -- the latest snapshot on or before the
    date, confirmed OUT/SUSPENDED/INACTIVE only (questionable and doubtful stay
    priced) -- so the three surfaces cannot disagree about who is out.

    FLAGGED, NOT REMOVED: Layer 1 keeps the quote, marked, with no edge
    (`[2026-10-05]` stop-market-withholding: nothing is kept off the board by a
    market-level verdict; this is a property of the line). Layer 2's selection
    reads `player_availability` to leave the line unseated. Reported even when
    zero, so a silent feed is visible.
    """
    from syndicate.features.shared.basketball_props_availability import REFUSAL_REASON, out_players_for_date, player_key

    root = _injury_feed_root(sport)
    if root is None:
        return {"out_player_props": {"feed_status": "absent", "rows_flagged": 0}}
    feed = out_players_for_date(source_root=root, date_str=selected_date)
    out = feed.get("out") or {}
    # NBA: THE ENGINE'S NAME TOO (lane nba-prop-engine-name-join). `player_key` folds suffixes and periods but
    # not the engine's nicknames, so a feed spelling "HERBERT JONES" (the official report's) never met a book's
    # "Herb Jones". That miss was harmless while such a row had no model edge; the projection join now gives it
    # one, so this flag must see the same resolution or an OUT player's line would carry an edge. Two extra
    # lookups, both ONLY ADD a flag (which clears an edge): the stamped engine spelling, then the engine's
    # canonical key when exactly one OUT player carries it. Measured 11-04..11-10: 0 rows needed it yet.
    by_engine_key: dict[str, list] = {}
    if sport == "nba":
        from syndicate.features.shared.nba_player_identity import engine_key

        for key, value in out.items():
            by_engine_key.setdefault(engine_key(key), []).append(value)
    flagged = 0
    flagged_via_engine_name = 0
    players: set[str] = set()
    for row in grid:
        if not isinstance(row, dict) or str(row.get("kind") or "") != "prop":
            continue
        entry = out.get(player_key(row.get("player_name")))
        if not entry and by_engine_key:
            hits = by_engine_key.get(engine_key(row.get("engine_player_name") or row.get("player_name"))) or []
            entry = out.get(player_key(row.get("engine_player_name"))) if row.get("engine_player_name") else None
            if not entry and len(hits) == 1:
                entry = hits[0]
            flagged_via_engine_name += bool(entry)
        if not entry:
            continue
        row["player_availability"] = {
            "status": entry.get("status") or "OUT",
            "reason": REFUSAL_REASON,
            "feed_date": entry.get("feed_date"),
            "feed_team": entry.get("team"),
        }
        projection = row.get("projection")
        if isinstance(projection, dict):
            projection["edge_vs_market_pct"] = None
            projection["edge_vs_line"] = None
            projection["edge_unavailable_reason"] = REFUSAL_REASON
        flagged += 1
        players.add(str(row.get("player_name") or ""))
    summary = {
        "feed_status": feed.get("feed_status"),
        "snapshot_date": feed.get("snapshot_date"),
        "out_players_on_feed": len(out),
        "rows_flagged": flagged,
        "rows_flagged_via_engine_name": flagged_via_engine_name,
        "players": sorted(players),
    }
    print(
        f"[board_enrichment] OUT_PLAYER_PROPS_FLAGGED sport={sport} date={selected_date} "
        f"snapshot={summary['snapshot_date']} out_on_feed={len(out)} rows={flagged} via_engine_name={flagged_via_engine_name} "
        f"players={','.join(sorted(players)) or '<none>'}",
        flush=True,
    )
    return {"out_player_props": summary}


def attach_projections(grid: list, *, sport: str, selected_date: str) -> dict:
    """Per-sport projection join, plus a cross-sport degeneracy check (`#425`).

    THE CHECK IS APPLIED HERE, NOT IN THE PER-SPORT BODY, AND THAT IS THE
    POINT. `_attach_projections_by_sport` has THIRTEEN return sites across
    seven sports; adding the check at each is precisely the failure `#334`
    records -- three of four call paths patched and the fourth silently still
    broken. Wrapping covers every sport, every return path, and every PREGAME
    producer wired in future, and touches ZERO call sites.

    THERE ARE THREE CALL SITES, with full paths because two other files share
    a basename with one of them `[corrected 2026-10-20, lane
    board-attach-projections-enumeration]`:

        pipeline/layer2_shortlist.py:2656
        syndicate/blueprints/intelligence.py:3360
        syndicate/features/shared/book_grid_artifact.py:444

    It previously said FOUR and listed `attach_live_projections_for_sport`
    below. **That function is not a caller** -- it calls
    `attach_live_projections` and names this one only in prose. The old list
    also wrote `intelligence.py` bare, and there are two files with that
    basename (`syndicate/blueprints/` and `syndicate/features/`); grepping the
    wrong one is what sent a reader looking for a caller that was never there.
    Beware also that THREE functions in this tree are called
    `attach_projections`: this one, `prop_projections.attach_projections`
    (locally imported inside `_attach_projections_by_sport` at the MLB branch),
    and nothing else -- an unanchored grep conflates them.

    **THE `#425` CHECK DOES NOT COVER LIVE PROJECTIONS, AND THE OLD LIST MADE
    IT LOOK AS IF IT DID.** `detect_degenerate_projections` reads
    `_projected_value`, i.e. `projected_raw` else `projected`. The live path
    writes `live_projected`, so the check cannot see it from either caller
    whatever the ordering -- and the orderings differ
    (`book_grid_artifact` attaches live AFTER this wrapper at `:444`/`:461`;
    `layer2_shortlist` attaches it BEFORE at `:1407`/`:2656`), so order is not
    something to rely on either. Extending the check to the live producer is a
    behaviour change and needs its own measurement on a LIVE slate: at the time
    of writing the board carried ZERO rows with `live_projected`, so the gap is
    shown by the field names and not by an observed degenerate live row.

    `tests/test_attach_projections_enumeration.py` pins all of this.
    """
    coverage = _attach_projections_by_sport(grid, sport=sport, selected_date=selected_date)
    if not isinstance(coverage, dict):
        return coverage
    try:
        enforced = _enforce_live_edge_policy(grid)
    except Exception:
        # Same rule as the checks below: an enforcement sweep must never be
        # able to break the join it polices. But note the asymmetry -- if this
        # raises, edges the policy would have refused stay on the board, so the
        # failure is LOUD in the coverage payload rather than only in the log.
        _LOGGER.exception("LIVE_EDGE_ENFORCEMENT_FAILURE sport=%s", sport)
        coverage["live_edge_enforcement"] = "failed"
    else:
        coverage.update(enforced)
    if sport == "nfl" and _nfl_prop_model_hold_markets():
        try:
            coverage.update(_hold_nfl_prop_model_cells(grid))
        except Exception:
            _LOGGER.exception("NFL_PROP_MODEL_HOLD_FAILURE sport=%s", sport)
            coverage["nfl_prop_model_hold"] = "failed"
    if sport == "nhl" and _nhl_prop_model_hold_markets():
        try:
            coverage.update(_hold_nhl_prop_model_cells(grid))
        except Exception:
            _LOGGER.exception("NHL_PROP_MODEL_HOLD_FAILURE sport=%s", sport)
            coverage["nhl_prop_model_hold"] = "failed"
    if sport in _OUT_PLAYER_FEED_ROOTS:
        try:
            coverage.update(_flag_out_player_props(grid, sport=sport, selected_date=selected_date))
        except Exception:
            # Loud in the payload, not just the log: if this fails, OUT players' quotes stay unflagged.
            _LOGGER.exception("OUT_PLAYER_PROPS_FAILURE sport=%s", sport)
            coverage["out_player_props"] = {"feed_status": "failed", "rows_flagged": 0}
    else:
        # NHL / NFL: the same flag from the news collector's ESPN injuries + NHL scratches, matched on team + name
        # (lane `news-availability-gate`). Same failure rule as above.
        from syndicate.features.shared import news_availability

        if sport in news_availability.SPORTS:
            try:
                coverage.update(news_availability.flag_out_player_props(grid, sport=sport))
            except Exception:
                _LOGGER.exception("OUT_PLAYER_PROPS_FAILURE sport=%s source=news", sport)
                coverage["out_player_props"] = {"source": "news", "feed_status": "failed", "rows_flagged": 0}
    try:
        degeneracy = detect_degenerate_projections(grid, sport=sport)
    except Exception:
        # A reporting check must never be able to break the join it reports on.
        _LOGGER.exception("DEGENERATE_PROJECTION_SCAN_FAILURE sport=%s", sport)
        return coverage
    if degeneracy:
        coverage.update(degeneracy)

    # `#425` gap 1, and the two checks are DIFFERENT questions on purpose.
    # Degeneracy asks "did this RUN collapse"; skill asks "has this MODEL ever
    # been evaluated". A model with real historical skill still emits a
    # constant when today's input goes missing, and a model that varies
    # plausibly can still have never been measured -- neither check implies
    # the other, and NFL was the only one of seven producers answering the
    # second.
    try:
        from syndicate.features.shared.projection_skill import attach_projection_skill

        skill = attach_projection_skill(grid, sport=sport)
    except Exception:
        _LOGGER.exception("PROJECTION_SKILL_SCAN_FAILURE sport=%s", sport)
        return coverage
    if skill:
        coverage.update(skill)
    return coverage


def _merge_nfl_coverage(game_coverage: dict, prop_coverage: dict) -> dict:
    """Merge NFL's game-line and player-prop coverage into one payload.

    THE NUMERATOR AND THE DENOMINATOR MOVE TOGETHER, OR NEITHER. This is `#425`
    applied before it can be broken rather than after: WNBA spread its prop
    coverage and then overwrote ONLY `rows_with_projection` with props + games,
    leaving `rows_considered` prop-only, and shipped a payload whose numerator
    counted a population its denominator never saw ("100% projected and 20
    refusals in the same breath is arithmetically impossible for one
    population"). Both totals are summed here and `pct_projected` is recomputed
    over the merged pair rather than inherited from either half.

    Both halves stay reachable under `prop_coverage` / `game_coverage`, so
    "what fraction of NFL PROPS got a model view" remains answerable and is
    never silently diluted by game rows.
    """
    prop_considered = int(prop_coverage.get("rows_considered") or 0)
    game_considered = int(game_coverage.get("rows_considered") or 0)
    prop_projected = int(prop_coverage.get("rows_with_projection") or 0)
    game_projected = int(game_coverage.get("rows_with_projection") or 0)
    merged_considered = prop_considered + game_considered
    merged_projected = prop_projected + game_projected
    merged: dict[str, Any] = {
        **game_coverage,
        "supported": True,
        "rows_considered": merged_considered,
        "rows_with_projection": merged_projected,
        "pct_projected": (
            round(100.0 * merged_projected / merged_considered, 1) if merged_considered else 0.0
        ),
        "prop_rows_considered": prop_considered,
        "prop_rows_with_projection": prop_projected,
        "game_rows_considered": game_considered,
        "game_rows_with_projection": game_projected,
        "prop_coverage": prop_coverage,
        "game_coverage": game_coverage,
    }
    # A `reason` from either half describes only that half once they are merged,
    # so it must not sit at the top level asserting something about both.
    merged.pop("reason", None)
    return merged


def _attach_projections_by_sport(grid: list, *, sport: str, selected_date: str) -> dict:
    """Stamp the sim's projection and edge onto player-prop rows (S3).

    Per-sport, because each sim ships a different shape. An unwired sport
    returns a coverage payload saying so, so a blank column is attributable
    instead of mysterious -- a 2026-08-07 audit found WNBA, NFL and soccer at
    **0.0% projections on every market** while identity/line/odds were 100%,
    and only this reason string made that legible rather than a mystery.

    WNBA is wired to a DIFFERENT contract than MLB on purpose: it emits
    `projected` + `edge_vs_line` and leaves the probability fields null,
    because its model ships means and not a distribution. See
    `wnba_projections` -- inventing P(over) from a mean would put a fabricated
    number into EV and the blended score.
    """
    if sport == "wnba":
        try:
            from syndicate.features.shared.wnba_projections import (
                attach_wnba_projections,
                load_wnba_prop_distributions,
                load_wnba_projections,
            )
            from syndicate.features.wnba.sources import processed_root
            from syndicate.features.shared.source_roots import preferred_artifact_roots

            file_name = f"props_recommendations_{selected_date}.csv"
            # Same resolution the WNBA props board uses: processed_root() prefers
            # a source_artifacts candidate whether or not anything was written
            # there, so fall back to whichever candidate root actually holds the
            # file rather than reporting an empty board.
            source_path = processed_root() / file_name
            if not source_path.exists():
                for root in preferred_artifact_roots(
                    __file__, env_var="SYNDICATE_WNBA_SOURCE_ROOT", local_dir_name="wnba_source"
                ):
                    candidate = root / "data" / "processed" / file_name
                    if candidate.exists():
                        source_path = candidate
                        break
            # GAME LINES FIRST, and independently of the prop join (`#364`).
            # Measured 2026-08-11: WNBA ran at 36.4% coverage with 0.0% of it on
            # game rows -- every projection was a prop, because
            # `attach_wnba_projections` skips anything whose `kind` is not
            # "prop". These are two different artifacts (game_cards vs
            # props_recommendations) and either can be present without the
            # other, so a missing props file must not suppress game lines.
            game_coverage: dict[str, Any] = {"supported": True, "rows_with_projection": 0}
            try:
                from syndicate.features.shared.wnba_game_projections import (
                    attach_wnba_game_projections,
                    load_wnba_game_projections,
                )

                game_index = load_wnba_game_projections(selected_date)
                if game_index.games:
                    game_coverage = attach_wnba_game_projections(grid, game_index)
                else:
                    game_coverage = {
                        "supported": True,
                        "rows_with_projection": 0,
                        "reason": "no WNBA game_cards rows for this date",
                    }
            except Exception:
                _LOGGER.exception("BOOK_GRID_GAME_PROJECTION_FAILURE sport=wnba date=%s", selected_date)
                game_coverage = {"supported": True, "error": "game projection join failed", "rows_with_projection": 0}

            index = load_wnba_projections(source_path)
            if not index.players:
                prop_coverage = {
                    "supported": True,
                    "rows_with_projection": 0,
                    "reason": "no WNBA model rows for this date",
                    "source_artifact": str(source_path),
                }
            else:
                # `#263`. Best-effort and independent of the means-only join
                # above: a missing/unreadable `cards_sim_detail_<date>.json`
                # must not suppress the mean-based projection that already
                # works, only narrow it back to exactly today's behaviour --
                # same "additive, never a new failure mode" contract the game
                # lines join above already follows.
                try:
                    distribution_index = load_wnba_prop_distributions(selected_date)
                except Exception:
                    _LOGGER.exception(
                        "BOOK_GRID_PROP_DISTRIBUTION_FAILURE sport=wnba date=%s", selected_date
                    )
                    distribution_index = None
                prop_coverage = attach_wnba_projections(grid, index, distribution_index)
            # MERGE THE NUMERATOR AND THE DENOMINATOR TOGETHER, OR NEITHER.
            #
            # This used to spread `prop_coverage` and then overwrite ONLY
            # `rows_with_projection` with props + games. `rows_considered` stayed
            # prop-only, so the payload counted a population in its numerator
            # that its denominator never saw. Found by a parallel session;
            # confirmed on production 2026-08-22:
            #
            #   considered=396 projected=375 unmatched_player=3 unsupported=40
            #       -> 375+3+40 = 418, not 396          (+22 game rows)
            #   considered=176 projected=176 unmatched_player=0 unsupported=20
            #       -> 176 projected out of 176 considered, WITH 20 unsupported
            #
            # The second is the clearest tell: 100% projected and 20 refusals in
            # the same breath is arithmetically impossible for one population.
            #
            # Two things went wrong downstream of that. `pct_projected` is
            # computed INSIDE the prop join over prop-only numbers and was then
            # left untouched while its numerator was replaced — three fields in
            # one dict that no longer agreed. And the top-line read as prop
            # coverage: 375/396 looks like "95% of WNBA props projected" when
            # part of the numerator is game lines.
            #
            # Same class as `#364`, which this file's comment above records as
            # WNBA running "36.4% coverage with 0.0% of it on game rows". That
            # fix correctly made the two joins INDEPENDENT; the merge that
            # stitched them back together quietly reintroduced the mismatch.
            #
            # Both populations now contribute to both totals, `pct_projected` is
            # recomputed over the merged pair, and every per-population number
            # stays reachable under `prop_coverage` / `game_coverage`. The
            # invariant a reader can now rely on:
            #
            #   rows_considered == rows_with_projection
            #                      + unmatched_player_rows      (props)
            #                      + unsupported_market_rows    (props)
            #                      + unmatched_game_rows        (games)
            prop_considered = int(prop_coverage.get("rows_considered") or 0)
            game_considered = int(game_coverage.get("rows_considered") or 0)
            prop_projected = int(prop_coverage.get("rows_with_projection") or 0)
            game_projected = int(game_coverage.get("rows_with_projection") or 0)
            merged_considered = prop_considered + game_considered
            merged_projected = prop_projected + game_projected
            return {
                **prop_coverage,
                "rows_considered": merged_considered,
                "rows_with_projection": merged_projected,
                # Recomputed, never inherited. The inherited one described a
                # population this payload no longer reports.
                "pct_projected": (
                    round(100.0 * merged_projected / merged_considered, 1)
                    if merged_considered
                    else 0.0
                ),
                # Carried up so the invariant above can actually be checked from
                # the top level rather than only by opening a sub-dict.
                "unmatched_game_rows": int(game_coverage.get("unmatched_game_rows") or 0),
                # The two halves, unmerged, so "95% of props" stays answerable.
                "prop_rows_considered": prop_considered,
                "prop_rows_with_projection": prop_projected,
                "game_rows_considered": game_considered,
                "game_rows_with_projection": game_projected,
                "prop_coverage": prop_coverage,
                "game_coverage": game_coverage,
            }
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=wnba date=%s", selected_date)
            return {"supported": True, "error": "projection join failed", "rows_with_projection": 0}

    if sport == "soccer":
        try:
            from syndicate.features.shared.soccer_projections import (
                attach_soccer_projections,
                load_soccer_projections,
            )
            from syndicate.features.shared.source_roots import preferred_artifact_roots

            roots = list(
                preferred_artifact_roots(
                    __file__, env_var="SYNDICATE_SOCCER_SOURCE_ROOT", local_dir_name="soccer_source"
                )
            )
            # THE `#379` WIDENING SHIPPED INERT, AND THIS LINE WAS WHY.
            #
            # `load_soccer_projections` grew a `window_dates` parameter -- with a
            # measured cost analysis and the failure numbers in its own docstring
            # -- so the projection read could span the same slate window the
            # QUOTE read already spans. It defaults to `[selected_date]` "so
            # every existing caller behaves exactly as before", and this is the
            # ONLY production caller. It never passed a window, so the merge
            # logic, its tests and its documentation all shipped while
            # production went on reading exactly one date.
            #
            # Soccer shards by KICKOFF date and almost nothing kicks off
            # "today", so that is not a small gap. Measured 2026-08-17: window
            # 08-17..08-23, 8,759 grid rows, `rows_with_projection: 4`,
            # `matches_in_source: 3`, `unmatched_match_rows: 8,755`. The three
            # matches that DID load were today's and IN PLAY, so their pregame
            # projections were correctly withheld -- today was never the
            # problem, the other six dates were never read at all.
            #
            # `resolve_window_dates` is the resolver Layer 2's quote read uses
            # and the one that docstring names for exactly this call. Using the
            # same one is the point: two independent notions of "which dates is
            # this sport's board" would drift, and that drift IS this defect.
            from syndicate.features.shared.layer1_board import resolve_window_dates

            # `window="slate"` IS LOAD-BEARING, NOT A DEFAULT. The resolver
            # defaults to `window="day"`, which returns `[selected_date]` -- so
            # calling it bare would have passed a one-date window and left this
            # fix exactly as inert as the bug it repairs. Caught by reading the
            # returned value rather than trusting the call. `"slate"` resolves
            # via `slate_window_days("soccer")` = 7, giving 08-17..08-23, which
            # is the window `#379` measured and the one the quote read spans.
            try:
                soccer_window = resolve_window_dates("soccer", selected_date, window="slate")
            except Exception:
                # Never let the window resolver take down the join it widens.
                # Falling back to one date restores exactly the old behaviour,
                # which is a degraded read rather than a broken one.
                soccer_window = [selected_date]
            # AND THE DAY BEFORE, because this `selected_date` is a UTC shard date
            # and the sim files a fixture under its LOCAL date. An MLS kickoff at
            # 7:30pm Central is 00:30Z the next day, so its rows sit in the NEXT
            # day's grid while its projections sit in `recommendations_<local
            # date>.json`, one date before this window starts. Measured
            # 2026-09-19: the UTC-09-20 grid read 09-20..09-26, reported
            # `unmatched_by_league: {"mls": 3730}`, and all nine MLS fixtures
            # kicking off after 00:00Z went unprojected. Every one was in the
            # 09-19 file, and it happens every night.
            #
            # The mirror image of `layer1_board.artifact_read_dates`, which fixed
            # the QUOTE side of the same mismatch by reading date+1. It widens
            # the read set only: a projection still attaches only to a row in
            # this grid that matches the fixture. The previous day goes FIRST, so
            # the anchor's own file (a plain write, loaded later) wins any
            # fixture both files carry.
            try:
                from datetime import date as _date
                from datetime import timedelta as _timedelta

                previous_day = (
                    _date.fromisoformat(str(selected_date).strip()) - _timedelta(days=1)
                ).isoformat()
                if previous_day not in soccer_window:
                    soccer_window = [previous_day, *soccer_window]
            except ValueError:
                pass
            index = load_soccer_projections(roots, selected_date, window_dates=soccer_window)
            if not index.matches:
                return {
                    "supported": True,
                    "rows_with_projection": 0,
                    "reason": "no soccer recommendations for this date",
                }
            return attach_soccer_projections(grid, index)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=soccer date=%s", selected_date)
            return {"supported": True, "error": "projection join failed", "rows_with_projection": 0}

    if sport == "nfl":
        # `#365`. The note that stood here said NFL had "NOTHING TO WIRE" -- that
        # production held four NFL artifacts and no predictions of any kind,
        # audited 2026-08-07. That is now out of date: 52 SmartSim2 projection
        # files are git-tracked (15 of them preseason) alongside 5 schedules, and
        # they carry means AND dispersion. Re-measured 2026-08-11, tracked count
        # equals on-disk count, so none of it is untracked mirror output.
        #
        # `load_nfl_game_projections` iterates EVERY source root rather than the
        # first, so it resolves whether a given service serves these from its
        # runtime disk or from the git checkout.
        # GAME LINES AND PLAYER PROPS ARE TWO INDEPENDENT JOINS, exactly as WNBA
        # established in `#364` and merged in `#425`. They read different
        # artifacts (smartsim2 projections vs `nfl_prop_projections_*.json`) and
        # either can be present without the other, so a missing prop artifact
        # must not suppress game lines -- and, the direction that actually bit
        # here, a season with no SmartSim2 projections must not suppress props,
        # which is what the old `if not index.games: return` did.
        #
        # WHY THE PROP JOIN EXISTS, from production's own counter
        # (`PLAN_WRITTEN`, 2026-09-10T00:11:12Z): `no_model_edge_pct` refused
        # **1,872 of 3,029 rows -- 61.8% of the funnel -- and NFL was 1,503 of
        # that**, top market `receiving yards:473`. The model for those rows was
        # already published, allowlisted and current; `attach_nfl_game_projections`
        # simply skips prop rows (`nfl_game_projections.py:361`) and nothing else
        # on the board path had ever read the prop artifact.
        game_coverage: dict[str, Any] = {"supported": True, "rows_with_projection": 0}
        try:
            from syndicate.features.shared.nfl_game_projections import (
                attach_nfl_game_projections,
                load_nfl_game_projections,
            )

            index = load_nfl_game_projections(selected_date)
            if not index.games:
                game_coverage = {
                    "supported": True,
                    "rows_with_projection": 0,
                    "reason": "no NFL SmartSim2 projections for this season",
                }
            else:
                game_coverage = attach_nfl_game_projections(grid, index)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=nfl date=%s", selected_date)
            game_coverage = {
                "supported": True,
                "error": "projection join failed",
                "rows_with_projection": 0,
            }

        # SEGMENTS (user 2026-10-08: NFL h1/h2/q1-q4 rows were 14 of 14 "no sim
        # view" while the sim's segment histograms sat unread). A third join that
        # writes only h1/h2/q1-q4 rows and full-game spreads still lacking a
        # probability, so it cannot contend with the game join above.
        try:
            from syndicate.features.shared.nfl_segment_projections import (
                attach_nfl_segment_projections,
                load_nfl_segment_blocks,
            )

            segment_blocks = load_nfl_segment_blocks()
            if segment_blocks:
                game_coverage = {**game_coverage, **attach_nfl_segment_projections(grid, segment_blocks)}
        except Exception:
            _LOGGER.exception("BOOK_GRID_SEGMENT_PROJECTION_FAILURE sport=nfl date=%s", selected_date)

        # QB-CHANGE EDGE GUARD (lane nfl-qb-change-adj, board-memory-owner OK 2026-12-09). DEFAULT OFF:
        # absent runs nothing and adds no coverage key. After BOTH game joins, so the full-game spread the
        # segment join priced is covered too. A failure logs and leaves the grid as the joins left it
        # (the guard decides the whole slate before it writes any row).
        try:
            from syndicate.features.nfl import qb_change_guard as _qb_guard

            if _qb_guard.guard_enabled() and isinstance(grid, list):
                qb_counts = _qb_guard.apply_qb_change_edge_guard(grid)
                game_coverage = {**game_coverage, **qb_counts}
                print(f"NFL_QB_CHANGE_EDGE_GUARD date={selected_date} {qb_counts}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_QB_CHANGE_GUARD_FAILURE sport=nfl date=%s", selected_date)

        prop_coverage: dict[str, Any] = {"supported": True, "rows_with_projection": 0}
        try:
            from syndicate.features.shared.nfl_prop_projections import (
                attach_nfl_prop_projections,
                load_nfl_prop_projections,
            )

            prop_index = load_nfl_prop_projections(selected_date)
            if not prop_index.entries:
                # NAMED, and carrying the season/week it looked for: an empty
                # join caused by a wrong week and one caused by a genuinely
                # unrated slate are otherwise identical from the outside.
                prop_coverage = {
                    "supported": True,
                    "rows_with_projection": 0,
                    "reason": "no NFL prop projection artifact for this season/week",
                    "artifact_season": prop_index.season,
                    "artifact_week": prop_index.week,
                }
            else:
                prop_coverage = attach_nfl_prop_projections(grid, prop_index)
        except Exception:
            # Independent of the game join above, and never able to break it.
            _LOGGER.exception("BOOK_GRID_PROP_PROJECTION_FAILURE sport=nfl date=%s", selected_date)
            prop_coverage = {
                "supported": True,
                "error": "prop projection join failed",
                "rows_with_projection": 0,
            }

        # MODEL-ONLY VENUE RUNGS (lane football-model-rungs, user 2026-12-06 "yes grab everything"). ABSENT = OFF.
        # Appended AFTER every join above, so none of them sees a rung row; edge withheld on every one.
        try:
            from syndicate.features.shared import football_model_rungs as _rungs

            if _rungs.board_rungs_enabled() and isinstance(grid, list):
                from syndicate.features.shared.nfl_segment_projections import (
                    _season_for, _team_key, load_nfl_segment_blocks,
                )

                _blocks = load_nfl_segment_blocks()

                def _nfl_block(row):
                    season = _season_for(row.get("commence_time"))
                    home, away = _team_key(row.get("home_team")), _team_key(row.get("away_team"))
                    return _blocks.get((season, home, away)) if season and home and away else None

                rung_cov = {"game": _rungs.add_game_rung_rows(grid, _nfl_block)}
                try:
                    from syndicate.features.shared.nfl_prop_projections import load_nfl_prop_projections

                    _prop_index = load_nfl_prop_projections(selected_date)
                    if _prop_index.entries:
                        rung_cov["props"] = _rungs.add_nfl_prop_rung_rows(grid, _prop_index.inputs_for)
                except Exception:
                    _LOGGER.exception("BOOK_GRID_PROP_RUNG_FAILURE sport=nfl date=%s", selected_date)
                if _rungs.pass_completion_rungs_enabled():
                    try:
                        from syndicate.features.nfl.pass_completions import load_table as _cmp_table
                        from syndicate.features.shared.nfl_prop_projections import load_nfl_prop_projections as _lpp

                        _pidx = _lpp(selected_date)
                        rung_cov["pass_completions"] = _rungs.add_nfl_pass_completion_rung_rows(
                            grid, _pidx.inputs_for, _cmp_table(_pidx.season, _pidx.week) or _cmp_table())
                    except Exception:
                        _LOGGER.exception("BOOK_GRID_PASS_COMPLETION_RUNG_FAILURE sport=nfl date=%s", selected_date)
                if _rungs.multi_td_rungs_enabled():
                    try:
                        rung_cov["multi_td"] = _rungs.add_nfl_multi_td_rung_rows(grid)
                    except Exception:
                        _LOGGER.exception("BOOK_GRID_MULTI_TD_RUNG_FAILURE sport=nfl date=%s", selected_date)
                game_coverage = {**game_coverage, "football_rungs": rung_cov}
                print(f"[board_enrichment] FOOTBALL_RUNGS sport=nfl date={selected_date} {rung_cov}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_RUNG_FAILURE sport=nfl date=%s", selected_date)

        return _merge_nfl_coverage(game_coverage, prop_coverage)

    if sport == "ncaaf":
        # `#555`. Layer 1 gained real NCAAF prices with `#552` and then reported
        # `no_projection_source_for_sport`, so the Proj/Edge columns stayed dead
        # -- prices with no model are an odds screen, not a betting board.
        #
        # NOT routed through the NFL module: it hardcodes `source:
        # "nfl_smartsim2"`, and its caveat machinery is gated on
        # `is_preseason_profile`, so an NCAAF profile would fall through it and
        # arrive with NO caveat. That matters more here than for any other
        # sport, because this model is MEASURED as losing to the closing line
        # (margin MAE 15.775 vs 12.212, n=2233, t=+17.20) and its totals are
        # 1.67x over-dispersed. Every projection it emits carries `model_skill`.
        #
        # Displaying is correct despite that: `football/pick_gate.py` suppresses
        # PICKS and says in terms that it "does NOT stop projections being
        # generated, published, or displayed", because a gate that blinds its
        # own exit criterion never opens.
        #
        # GAME LINES AND PLAYER PROPS ARE TWO INDEPENDENT JOINS, exactly as NFL
        # (above) and WNBA (`#364`). They read different artifacts
        # (smartsim2_projections vs `ncaaf_prop_projections_*.json`), and the old
        # `if not index.games: return` would have blanked props on every date
        # with no game projection -- lane `ncaaf-player-data`, 2026-09-18: 430
        # of 938 served NCAAF rows were props and 0 carried a sim view.
        game_coverage: dict[str, Any] = {"supported": True, "rows_with_projection": 0}
        try:
            from syndicate.features.ncaaf.game_projections import (
                attach_ncaaf_game_projections,
                load_ncaaf_game_projections,
            )

            index = load_ncaaf_game_projections(selected_date)
            # THE GATE ASKS WHETHER THERE IS ANYTHING TO JOIN, not whether this
            # date has games of its own (`todo #801`). `index.games` counts games
            # played on this Central date; a Sunday has none, yet Saturday's late
            # games still live past midnight are joined on the Sunday pass
            # (`game_projections.ROW_SCOPE_CARRY`), as they were before the
            # count moved off the UTC date.
            if not (index.by_date_teams or index.undated):
                game_coverage = {
                    "supported": True,
                    "rows_with_projection": 0,
                    "reason": "no NCAAF SmartSim2 projections for this date",
                }
            else:
                game_coverage = attach_ncaaf_game_projections(grid, index, selected_date=selected_date)
                if not index.games:
                    game_coverage.setdefault("reason", "no NCAAF SmartSim2 projections for this date")
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=ncaaf date=%s", selected_date)
            game_coverage = {"supported": True, "error": "projection join failed", "rows_with_projection": 0}

        # READ ONLY. The artifact is built on refresh-worker at the end of the
        # player-stats refresh and published; this evaluates its published
        # distribution at each row's line and nothing else.
        prop_coverage: dict[str, Any] = {"supported": True, "rows_with_projection": 0}
        try:
            from syndicate.features.ncaaf.prop_projections import attach_ncaaf_prop_projections

            prop_coverage = attach_ncaaf_prop_projections(grid, selected_date=selected_date)
        except Exception:
            # Independent of the game join above, and never able to break it.
            _LOGGER.exception("BOOK_GRID_PROP_PROJECTION_FAILURE sport=ncaaf date=%s", selected_date)
            prop_coverage = {"supported": True, "error": "prop projection join failed", "rows_with_projection": 0}

        # SEGMENTS. Measured on the served board 2026-09-26T18:51Z: full-game
        # rows were 686/898 = 76% projected while h1/h2/q1-q4 were 0 of 1,598 --
        # 64% of every NCAAF game row showing a price with no model. The
        # per-segment distributions already existed, published and current
        # (`smartsim2_segment_distributions_<season>_wk<week>.json`, 58 games,
        # regenerated that same afternoon); nothing consumed them.
        #
        # A THIRD INDEPENDENT JOIN, like game and props above, and it can only
        # write rows whose segment is h1/h2/q1-q4 -- exactly the ones
        # `attach_ncaaf_game_projections` skips by design -- so the two can
        # never contend for the same row.
        try:
            from syndicate.features.ncaaf.segment_projections import (
                attach_ncaaf_segment_projections,
                load_ncaaf_segment_inputs,
            )

            blocks, game_ids = load_ncaaf_segment_inputs(selected_date)
            if blocks:
                game_coverage = {
                    **game_coverage,
                    **attach_ncaaf_segment_projections(
                        grid, blocks=blocks, game_id_by_pair=game_ids, selected_date=selected_date
                    ),
                    "supported": True,
                }
        except Exception:
            # Independent of the two joins above and never able to break them.
            _LOGGER.exception("BOOK_GRID_SEGMENT_PROJECTION_FAILURE sport=ncaaf date=%s", selected_date)

        # MODEL-ONLY VENUE RUNGS (lane football-model-rungs). ABSENT = OFF; see the NFL branch above.
        try:
            from syndicate.features.shared import football_model_rungs as _rungs

            if _rungs.board_rungs_enabled() and isinstance(grid, list):
                from syndicate.features.ncaaf.game_projections import _norm
                from syndicate.features.ncaaf.oddsapi_lines import resolve_team
                from syndicate.features.ncaaf.segment_projections import load_ncaaf_segment_inputs

                _blocks, _game_ids = load_ncaaf_segment_inputs(selected_date)

                def _ncaaf_block(row):
                    key = (_norm(resolve_team(row.get("home_team"))), _norm(resolve_team(row.get("away_team"))))
                    game_id = _game_ids.get(key)
                    return _blocks.get(game_id) if game_id is not None else None

                rung_cov = {"game": _rungs.add_game_rung_rows(grid, _ncaaf_block)}
                game_coverage = {**game_coverage, "football_rungs": rung_cov}
                print(f"[board_enrichment] FOOTBALL_RUNGS sport=ncaaf date={selected_date} {rung_cov}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_RUNG_FAILURE sport=ncaaf date=%s", selected_date)

        # POSTSEASON DISPLAY GUARD (lane ncaaf-bowls). DEFAULT OFF: absent or `on` runs nothing here.
        # `display` serves the bowl sims and withholds their model edges on EVERY row of a postseason
        # game (game, segment, prop), after all the joins above, so nothing prices off an unbacktested
        # bowl sim. A failure logs and leaves the grid as the joins left it.
        try:
            from syndicate.features.ncaaf import postseason as _post

            if _post.postseason_mode() == "display" and isinstance(grid, list):
                from syndicate.features.football.sim_engine.smartsim2.historical_truth.ncaaf_historical_loader import (
                    load_games_season as _load_season,
                )
                from syndicate.features.ncaaf.game_projections import _norm as _pnorm
                from syndicate.features.ncaaf.game_projections import _season_for_date
                from syndicate.features.ncaaf.oddsapi_lines import resolve_team as _presolve

                _season = _season_for_date(str(selected_date or "")[:10])
                _pairs = _post.postseason_pairs(_load_season(_season), _pnorm) if _season else set()
                post_counts = _post.apply_postseason_display_guard(
                    grid,
                    _pairs,
                    lambda row: frozenset((_pnorm(_presolve(row.get("home_team"))), _pnorm(_presolve(row.get("away_team"))))),
                )
                game_coverage = {**game_coverage, "postseason_display": post_counts}
                print(f"NCAAF_POSTSEASON_DISPLAY_GUARD date={selected_date} {post_counts}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_POSTSEASON_GUARD_FAILURE sport=ncaaf date=%s", selected_date)

        return _merge_nfl_coverage(game_coverage, prop_coverage)

    if sport == "nhl":
        # NHL Layer 1 reported `no_projection_source_for_sport` while
        # `predictions_<date>.csv` was being written and published the whole
        # time -- 14 games on production for 2026-09-26. The sim was never
        # missing; this branch was.
        #
        # NOT routed through the NCAAF/NFL modules: they stamp their own
        # `source` and their caveats describe a football margin model measured
        # against the close. hockeysim is unmeasured, which is a different
        # claim, and publishing NHL rows under another sport's provenance is
        # the FORBIDDEN rule from 2026-08-21.
        try:
            from syndicate.features.nhl.game_projections import (
                attach_nhl_game_projections,
                load_nhl_game_projections,
            )

            index = load_nhl_game_projections(selected_date)
            if not index.games:
                game_coverage = {
                    "supported": True,
                    "rows_with_projection": 0,
                    "reason": "no NHL hockeysim predictions for this date",
                }
            else:
                game_coverage = attach_nhl_game_projections(grid, index, selected_date=selected_date)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=nhl date=%s", selected_date)
            game_coverage = {"supported": True, "error": "projection join failed", "rows_with_projection": 0}
        # PLAYER PROPS, independently of the game join `[2026-10-02, lane
        # nhl-player-props-projection]`: two artifacts (predictions vs
        # props_recommendations), either can exist without the other. Merged the
        # NFL way, so numerator and denominator move together and the prop half's
        # own coverage REPLACES the game join's "no NHL branch" placeholder.
        try:
            from syndicate.features.nhl.prop_projections import (
                attach_nhl_prop_projections,
                load_nhl_prop_projections,
            )

            prop_coverage = attach_nhl_prop_projections(
                grid, load_nhl_prop_projections(selected_date), selected_date=selected_date
            )
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROP_PROJECTION_FAILURE sport=nhl date=%s", selected_date)
            prop_coverage = {"supported": True, "error": "prop projection join failed", "rows_with_projection": 0}
        # MODEL-ONLY VENUE RUNGS (lane nhl-period-lines, 2026-12-06). ABSENT = OFF. Appended AFTER both joins
        # above, so neither sees a rung row; edge withheld on every one (`nhl/model_rungs.py`).
        try:
            from syndicate.features.nhl import model_rungs as _nhl_rungs

            _rung_segs = _nhl_rungs._rung_segments()
            if _rung_segs and isinstance(grid, list):
                from syndicate.features.nhl.game_projections import load_nhl_game_projections as _load_nhl

                rung_cov = _nhl_rungs.add_nhl_rung_rows(grid, _load_nhl(selected_date), segments=_rung_segs)
                game_coverage = {**game_coverage, "nhl_rungs": rung_cov}
                print(f"[board_enrichment] NHL_RUNGS date={selected_date} {rung_cov}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_RUNG_FAILURE sport=nhl date=%s", selected_date)
        # TEAM TOTALS + REGULATION 3-WAY from hockeysim's per-club goals PMF (lane nhl-period-lines, 2026-12-07).
        # ABSENT = OFF (`SYNDICATE_NHL_TEAM_ROWS`); with no `team_goal_pmfs` column it adds nothing. Edge withheld.
        try:
            from syndicate.features.nhl import model_rungs as _nhl_team_rows

            if _nhl_team_rows.team_rows_enabled() and isinstance(grid, list):
                from syndicate.features.nhl.game_projections import load_nhl_game_projections as _load_nhl_tg

                team_cov = _nhl_team_rows.add_nhl_team_rows(grid, _load_nhl_tg(selected_date))
                game_coverage = {**game_coverage, "nhl_team_rows": team_cov}
                print(f"[board_enrichment] NHL_TEAM_ROWS date={selected_date} {team_cov}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_TEAM_ROWS_FAILURE sport=nhl date=%s", selected_date)
        # MODEL-ONLY PROP RUNGS + CLUB SAVES (lane nhl-period-lines, 2026-12-06). ABSENT = OFF (`nhl/prop_rungs.py`).
        try:
            from syndicate.features.nhl import prop_rungs as _nhl_prop_rungs

            if _nhl_prop_rungs.enabled() and isinstance(grid, list):
                from syndicate.features.nhl.prop_projections import load_nhl_prop_projections as _load_nhl_props

                prop_rung_cov = _nhl_prop_rungs.add_nhl_prop_rung_rows(grid, _load_nhl_props(selected_date))
                prop_coverage = {**prop_coverage, "nhl_prop_rungs": prop_rung_cov}
                print(f"[board_enrichment] NHL_PROP_RUNGS date={selected_date} {prop_rung_cov}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROP_RUNG_FAILURE sport=nhl date=%s", selected_date)
        return _merge_nfl_coverage(game_coverage, prop_coverage)

    if sport in ("ncaab", "wncaab"):
        # `[2026-11-02, lane wncaab-module, LOANED branch, user "Approve both loans"]`. College rows read
        # "no projection source wired". The pregame sim (`college_basketball/pregame_sim.py`, the live
        # tier's engine from the opening tip) publishes score histograms; `college_game_projections` prices
        # each row off them. WNCAAB's producer refuses every game until women's engine inputs exist, which
        # this coverage reports by name.
        try:
            from syndicate.features.shared.college_game_projections import (
                attach_college_game_projections,
                load_college_game_projections,
            )

            index = load_college_game_projections(selected_date, sport)
            if not index.games:
                return {"supported": True, "rows_with_projection": 0, "reason": f"no {sport} pregame sim for this date window"}
            return attach_college_game_projections(grid, index)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=%s date=%s", sport, selected_date)
            return {"supported": True, "error": "projection join failed", "rows_with_projection": 0}

    if sport == "nba":
        # `[2026-10-03, lane nba-layer2-projections, LOANED branch]`. NBA read
        # "no projection source wired for nba" while the SmartSim published every
        # input this needs. Game lines price off each game's smart_sim score
        # histograms; props off cards_sim_detail's per-player ladders. Two
        # independent joins, merged the NFL way, either able to fail alone.
        game_index = None
        try:
            from syndicate.features.shared.nba_game_projections import (
                attach_nba_game_projections,
                load_nba_game_projections,
            )

            game_index = load_nba_game_projections(selected_date)
            if not game_index.games:
                game_coverage = {
                    "supported": True,
                    "rows_with_projection": 0,
                    "reason": "no NBA game_cards rows for this date window",
                }
            else:
                game_coverage = attach_nba_game_projections(grid, game_index)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=nba date=%s", selected_date)
            game_coverage = {"supported": True, "error": "projection join failed", "rows_with_projection": 0}
        _nba_prop_index = None
        try:
            from syndicate.features.shared.nba_projections import (
                attach_nba_prop_projections,
                load_nba_prop_projections,
            )

            _nba_prop_index = load_nba_prop_projections(selected_date, game_index)
            prop_coverage = attach_nba_prop_projections(grid, _nba_prop_index)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROP_PROJECTION_FAILURE sport=nba date=%s", selected_date)
            _nba_prop_index = None
            prop_coverage = {"supported": True, "error": "prop projection join failed", "rows_with_projection": 0}
        merged = _merge_nfl_coverage(game_coverage, prop_coverage)
        # Summed across both halves, like the projection counts, so the top
        # level never reports one half's number as the whole sport's.
        for key in ("rows_with_probability", "rows_with_edge"):
            merged[key] = int(game_coverage.get(key) or 0) + int(prop_coverage.get(key) or 0)
        merged.pop("unprojected_by_reason", None)
        # NBA TEAM-TOTAL ROWS for the Kalshi team-total join (lane portfolio-monitor 2026-12-06). ABSENT = OFF.
        # Appended AFTER both joins above, so neither sees them; no edge on any of them.
        try:
            from syndicate.features.shared import nba_team_total_rows as _tt_rows

            if _tt_rows.rows_enabled() and isinstance(grid, list):
                merged["team_total_rows"] = _tt_rows.add_team_total_rows(grid)
                print(f"[board_enrichment] NBA_TEAM_TOTAL_ROWS date={selected_date} {merged['team_total_rows']}",
                      flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_TEAM_TOTAL_ROWS_FAILURE sport=nba date=%s", selected_date)
        # NBA SECOND-HALF ROWS for Kalshi's KXNBA2H* (lane portfolio-monitor 2026-12-08). ABSENT = OFF. No edge.
        try:
            from syndicate.features.shared import nba_h2_rows as _h2_rows

            if _h2_rows.enabled() and isinstance(grid, list):
                merged["h2_rows"] = _h2_rows.add_h2_rows(grid)
                print(f"[board_enrichment] NBA_H2_ROWS date={selected_date} {merged['h2_rows']}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_H2_ROWS_FAILURE sport=nba date=%s", selected_date)
        # NBA WINNING-MARGIN BUCKET ROWS (basketball owner, module 146086238; hook added by nhl-period-lines on
        # request 12-08). ABSENT = OFF (`SYNDICATE_NBA_WINNING_MARGIN_ROWS`); edge withheld on every row.
        try:
            from syndicate.features.shared import nba_winning_margin_rows as _wm_rows

            if _wm_rows.enabled() and isinstance(grid, list):
                merged["winning_margin_rows"] = _wm_rows.add_winning_margin_rows(grid)
                print(f"[board_enrichment] NBA_WINNING_MARGIN_ROWS date={selected_date} "
                      f"{merged['winning_margin_rows']}", flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_WINNING_MARGIN_ROWS_FAILURE sport=nba date=%s", selected_date)
        # NBA PROP LADDER ROWS (lane basketball-owner, 2026-12-06; hook added by nhl-period-lines on request). ABSENT = OFF.
        try:
            from syndicate.features.shared import nba_prop_rung_rows

            if nba_prop_rung_rows.enabled() and isinstance(grid, list) and _nba_prop_index is not None:
                merged["prop_rung_rows"] = nba_prop_rung_rows.add_nba_prop_rung_rows(grid, _nba_prop_index)
                print(f"[board_enrichment] NBA_PROP_RUNG_ROWS date={selected_date} {merged['prop_rung_rows']}",
                      flush=True)
        except Exception:
            _LOGGER.exception("BOOK_GRID_PROP_RUNG_ROWS_FAILURE sport=nba date=%s", selected_date)
        return merged

    if sport != "mlb":
        return {"supported": False, "reason": f"no projection source wired for {sport}"}
    try:
        from syndicate.features.mlb.sources import daily_artifact_path
        from syndicate.features.shared.prop_projections import (
            attach_projections,
            load_prop_projections,
        )

        summary_path = daily_artifact_path(selected_date)
        snapshot_dir = Path(summary_path).parent / "snapshots" / selected_date
        index = load_prop_projections(summary_path, roster_snapshot_dir=snapshot_dir)
        coverage = attach_projections(grid, index)
        coverage["supported"] = True
        coverage["summary_artifact"] = str(summary_path)
        coverage["games_in_summary"] = index.games
        return coverage
    except Exception:
        _LOGGER.exception("BOOK_GRID_PROJECTION_FAILURE sport=%s date=%s", sport, selected_date)
        return {"supported": True, "error": "projection join failed", "rows_with_projection": 0}


def attach_live_projections_for_sport(grid: list, *, sport: str, selected_date: str) -> dict:
    """Overlay the live re-sim's projections on live rows (`#350`).

    MLB ONLY, and that is a fact about which sport HAS a live re-sim rather than
    a shortcut. The 120-sim-per-live-game Monte Carlo is MLB's; WNBA ships means
    without a distribution and has no live tier at all. An unwired sport returns
    a stated reason, matching `attach_projections` above, so a blank live column
    is attributable rather than mysterious.

    Reads the PUBLISHED `live/<sport>_live_lens.json` snapshot. Never triggers
    the re-sim: that path is `refuse_if_compute_in_request_path` and belongs on
    live-odds-worker's tick.
    """
    # PHASE 4 `[2026-08-21]`: WNBA joins MLB here. Its live tier is not a re-sim
    # -- it is capture -> anchored projection -> a probability from a MEASURED
    # residual (`wnba_live_prop_probability`, n=796 over 5 slates, replay
    # reconciling 100%). The join does not care which produced the number; it
    # cares that `liveModelProbOver` exists and that the interval behind it was
    # measured rather than assumed, which is the bar MLB's 120-sim tier meets
    # too.
    if sport in _LIVE_PLAYER_ACTUAL_SPORTS and sport not in _live_prop_sports():
        return _live_player_actuals_for_sport(grid, sport=sport)
    if sport not in _live_prop_sports():
        return {"supported": False, "reason": f"no live re-sim wired for {sport}", "rows_live_projected": 0}
    try:
        from syndicate.features.shared.live_projection_join import (
            attach_live_projections,
            build_live_prop_index,
        )
        from syndicate.features.shared.refresh_state_store import data_root, read_json_file

        if sport == "soccer":
            # Same path split as the gameline gate: soccer's live props are in
            # the per-league live-state artifact, not on the lens.
            from syndicate.features.shared.soccer_live_gameline_source import (
                soccer_live_prop_index,
            )

            indexed = soccer_live_prop_index(selected_date)
            if not indexed.get("index"):
                # NAMED, and the counters come with it so a zero is readable:
                # `live_games 0` is "no match in play", while `live_games > 0`
                # with `rows_indexed 0` is the producer or this join failing.
                return {
                    "supported": True,
                    "reason": "no soccer live player props in any league's live-state artifact",
                    "rows_live_projected": 0,
                    "live_games": indexed.get("live_games", 0),
                    "rows_seen": indexed.get("rows_seen", 0),
                    "skipped_no_key": indexed.get("skipped_no_key", 0),
                    "skipped_no_live_projection": indexed.get("skipped_no_live_projection", 0),
                }
            coverage = attach_live_projections(grid, indexed)
            coverage["supported"] = True
            # THE PRODUCER'S 12-PLAYER CAP, carried to the reader. A capped-out
            # player has no live row and is indistinguishable from one the
            # re-sim never projected unless the bound travels with the count.
            coverage["players_at_producer_cap"] = indexed.get("players_at_producer_cap", 0)
            coverage["producer_player_cap"] = indexed.get("producer_player_cap")
            return coverage

        snapshot = read_json_file(data_root() / "live" / f"{sport}_live_lens.json")
        if not isinstance(snapshot, dict):
            # An absent snapshot is the normal state outside a live slate. Say
            # which it is rather than reporting zero coverage as if the join
            # ran and found nothing -- those have different fixes.
            return {
                "supported": True,
                "reason": "no published live-lens snapshot",
                "rows_live_projected": 0,
            }
        # OPENING A GATE MUST NOT REPLACE A NAMED REFUSAL WITH A SILENT ZERO.
        # Before this change an unwired sport said "no live re-sim wired"; after
        # it, a snapshot whose games carry no `liveProps` would simply report 0
        # rows, which reads as "the join ran and found nothing worth pricing"
        # and is the permissive-default shape this repo has a standing rule
        # about. So the writer-not-wired case is detected and named.
        if not any(
            isinstance(game, dict) and game.get("liveProps")
            for game in (snapshot.get("games") or [])
        ):
            return {
                "supported": True,
                "reason": f"live-lens snapshot for {sport} carries no liveProps "
                          "(producer not wired)",
                "rows_live_projected": 0,
            }
        return attach_live_projections(grid, build_live_prop_index(snapshot, players_out=_exit_players_out(sport)))
    except Exception:
        _LOGGER.exception("BOOK_GRID_LIVE_PROJECTION_FAILURE sport=%s date=%s", sport, selected_date)
        return {"supported": True, "error": "live projection join failed", "rows_live_projected": 0}


# LIVE ACTUALS, NEVER PRICED (lane `nhl-nfl-live-prop-actuals`, 2026-11-09). NHL and NFL have no live
# PLAYER model, so neither is in `_LIVE_PROP_SPORTS` and neither may be. What each does have is a box
# score its live tick can read, and the player's count so far is a fact, not an estimate. These rows get
# that count in the Actual column and nothing the edge reads (`live_player_actuals` says what it writes).
# A sport is routed here only while it is NOT in `_live_prop_sports()`, so admitting one to the priced
# join later replaces this display-only path instead of running beside it.
_LIVE_PLAYER_ACTUAL_SPORTS = frozenset({"nhl", "nfl"})


def _live_player_actuals_for_sport(grid: list, *, sport: str) -> dict:
    """Read the sport's published live snapshot and write box-score Actuals onto live prop rows.

    A READ: the box was fetched by the sport's live tick on a worker. The same snapshot paths the
    live game-line join reads (`_LIVE_GAMELINE_SNAPSHOT_PATHS`): NFL's re-sim file, NHL's lens."""
    try:
        from syndicate.features.shared.live_player_actuals import attach_live_player_actuals
        from syndicate.features.shared.refresh_state_store import data_root, read_json_file

        name = _LIVE_GAMELINE_SNAPSHOT_PATHS.get(sport, f"{sport}_live_lens.json")
        snapshot = read_json_file(data_root() / "live" / name)
        if not isinstance(snapshot, dict):
            return {"supported": True, "join": "live_player_actuals", "rows_live_projected": 0,
                    "rows_live_display_only": 0, "reason": f"no published live snapshot ({name})"}
        coverage = attach_live_player_actuals(grid, snapshot, sport=sport)
        # print(), not logger.info (CLAUDE.md). The shared LIVE_PROJECTION_JOIN line carries the
        # totals; this one carries the refusal split that line has no fields for.
        print(
            f"[board_enrichment] LIVE_PLAYER_ACTUALS_JOIN sport={sport} snapshot={name} "
            f"considered={coverage.get('rows_live_considered')} actual={coverage.get('rows_live_actual')} "
            f"games_with_box={coverage.get('live_games_in_snapshot')} players={coverage.get('snapshot_rows_indexed')} "
            f"miss_game={coverage.get('miss_no_game')} stale={coverage.get('miss_stale_block')} "
            f"segment={coverage.get('miss_segment')} market={coverage.get('miss_no_market_field')} "
            f"absent={coverage.get('miss_player_absent')} ambiguous={coverage.get('miss_player_ambiguous')} "
            f"stat={coverage.get('miss_stat_unavailable')} sample={coverage.get('unmatched_samples')}",
            flush=True,
        )
        return coverage
    except Exception:
        _LOGGER.exception("BOOK_GRID_LIVE_PLAYER_ACTUALS_FAILURE sport=%s", sport)
        return {"supported": True, "error": "live player actuals join failed", "rows_live_projected": 0}


def attach_margin_model(grid: list) -> dict:
    """Fill fair value on one-sided rows from each book's measured margin (S4).

    The profile is built from THIS slate's two-sided markets rather than carried
    as a constant: holds move with the book, the sport and the day, and a stale
    constant is the defect class this codebase has paid for most often (a 900MB
    floor sized for a 2GB container; a 2.3MB payload figure describing a system
    that had changed underneath it).

    Never displaces a measured two-sided fair value -- it only fills rows that
    have none, and everything it writes is labelled
    `fair_method: "book_margin_model"`.
    """
    try:
        from syndicate.features.shared.book_margin_model import (
            apply_margin_model,
            build_margin_profile,
        )

        profile = build_margin_profile(grid)
        coverage = apply_margin_model(grid, profile)
    except Exception:
        _LOGGER.exception("BOOK_GRID_MARGIN_MODEL_FAILURE")
        return {"rows_modelled": 0, "error": "margin model failed"}
    # THE SECOND HALF OF THE ONE-SIDED CONTRACT, AND THE ONLY HOP THAT CAN RUN IT.
    #
    # See `attach_modelled_fair_edges` for the reasoning. In one line: the
    # fallback is written INSIDE the projection joins, which every production
    # path calls BEFORE this one, so it read a `modelled_fair` that did not
    # exist yet. Here is the only placement downstream of both halves on all
    # three call sites.
    try:
        coverage.update(attach_modelled_fair_edges(grid))
    except Exception:
        # Same rule the projection wrapper states: a sweep must never be able to
        # break the join it extends. The margin model's own coverage stands.
        _LOGGER.exception("MODELLED_FAIR_EDGE_SWEEP_FAILURE")
        coverage["modelled_fair_edge"] = "failed"
    return coverage


# WHICH SIDE TOKENS MEAN "THE THING HAPPENED" AND WHICH MEAN "IT DID NOT".
#
# Used ONLY to decide whether a projection framed on one side describes the
# row's own side or its complement. Deliberately a closed set: an unrecognised
# token refuses rather than defaulting to the affirmative, because defaulting
# would silently price the complement of what the model said, and an inverted
# edge on a board that sorts by edge is worse than a blank one.
_AFFIRMATIVE_SIDES = frozenset({"over", "yes", "home", "1"})
_NEGATIVE_SIDES = frozenset({"under", "no", "away", "2"})

# The refusals `live_edge_policy` raises, matched by SUBSTRING because each join
# phrases its own sentence around the same facts. Keyed on the words the policy
# itself owns rather than on an exact string, so a re-worded reason cannot
# silently start passing this gate.
_LIVE_EDGE_REFUSAL_TOKENS = (
    "game is live",
    "game is final",
    "already decided",
    "market is settled",
)


def _row_side_polarity(token):
    key = str(token or "").strip().lower()
    if key in _AFFIRMATIVE_SIDES:
        return "affirmative"
    if key in _NEGATIVE_SIDES:
        return "negative"
    return None


def _is_live_edge_refusal(projection) -> bool:
    if not isinstance(projection, dict):
        return False
    reason = str(projection.get("edge_unavailable_reason") or "").strip().lower()
    if not reason:
        return False
    return any(token in reason for token in _LIVE_EDGE_REFUSAL_TOKENS)


def attach_modelled_fair_edges(grid: list) -> dict:
    """Price a projection against the MODELLED fair on rows with no market fair.

    WHY THIS EXISTS AS A SEPARATE HOP, which is the whole defect.

    `book_margin_model.modelled_fair_edge` was written for exactly this and is
    called from three projection joins (`prop_projections`, `soccer_projections`,
    `live_projection_join`). It reads `row["modelled_fair"]`, which
    `attach_margin_model` writes -- and on EVERY production path the projection
    join runs FIRST:

        book_grid_artifact.py      attach_projections :222   attach_margin_model :340
        pipeline/layer2_shortlist  attach_projections :1066  attach_margin_model :1069
        blueprints/intelligence    attach_projections :2670  attach_margin_model :2677

    So the field was absent at the only moment it was ever read, on every sport,
    on every path. MEASURED on production 2026-08-30 over
    `/api/board/layer1?window=slate` for mlb/wnba/ncaaf/soccer: 13,262 rows,
    **9,161 carrying a `modelled_fair`**, and `edge_vs_modelled_fair_pct`
    present on **0**. The fallback shipped with a user decision behind it
    (2026-08-17) and had never once run.

    Verified by construction rather than inferred: with `modelled_fair` attached
    first, the same call returns `{'edge_vs_modelled_fair_pct': 3.75, ...}` on
    the same row shape that returns None before it.

    THE SIDE KEY IS THE ROW'S, NOT THE PROJECTION'S, and that is a second
    independent break. `modelled_fair` is keyed by the row's own side vocabulary
    and every row carrying one has exactly ONE side (measured: 9,161 of 9,161,
    key == side in every case). The projection's `side` is its own framing and
    is frequently a different token for the same outcome -- 1,278 soccer
    goal-scorer rows stamp `"over"` against a `("yes",)` row, and 1,939 stamp
    the PLAYER'S NAME. So the KEY comes from the row and only the POLARITY comes
    from the projection:

        same polarity      -> price `model_prob_over` directly
        opposite polarity  -> price its complement (73 rows measured: a model
                              framed `under` against an `over`-only quote)
        side is the row's own player -> affirmative; the market is that
                              player's outcome and carries no other side
        anything else      -> REFUSED and named, never guessed

    Only rows with NO market edge are touched, and `edge_vs_market_pct` is left
    exactly as it was: `#242`'s rule is that a modelled number must not wear a
    measured one's clothes, so this writes its own field and its own basis.

    A LIVE OR SETTLED ROW IS SKIPPED. `live_edge_policy` already refused it and
    said why; filling a modelled edge would route around a suppression the
    projection joins apply deliberately.
    """
    from syndicate.features.shared.book_margin_model import (
        EDGE_FIELD as MODELLED_EDGE_FIELD,
        modelled_fair_edge,
    )

    priced = 0
    flipped = 0
    considered = 0
    refusals: dict[str, int] = {}

    def _refuse(reason: str) -> None:
        refusals[reason] = refusals.get(reason, 0) + 1

    for row in grid:
        if not isinstance(row, dict):
            continue
        projection = row.get("projection")
        if not isinstance(projection, dict):
            continue
        modelled = row.get("modelled_fair")
        if not isinstance(modelled, dict) or not modelled:
            continue
        # A measured two-sided edge already exists -- leave it alone. This is a
        # fallback for rows the market cannot price, not a second opinion on
        # rows it can.
        if projection.get("edge_vs_market_pct") is not None:
            continue
        # Idempotent: this runs on every build, and a producer that one day gets
        # the ordering right must not have its value recomputed underneath it.
        if projection.get(MODELLED_EDGE_FIELD) is not None:
            continue
        considered += 1

        if _is_live_edge_refusal(projection):
            _refuse("live_or_settled_market")
            continue

        sides = [str(s).strip().lower() for s in (row.get("sides") or []) if str(s).strip()]
        keys = {str(k).strip().lower() for k in modelled}
        row_side = next((s for s in sides if s in keys), None)
        if row_side is None:
            # More than one side, or a side the margin model did not fill.
            # Guessing which entry to price would price the wrong leg.
            _refuse("no_modelled_fair_for_any_row_side")
            continue

        raw_prob = projection.get("model_prob_over")
        try:
            model_prob = None if raw_prob is None else float(raw_prob)
        except (TypeError, ValueError):
            model_prob = None
        if model_prob is None:
            _refuse("projection_carries_no_probability")
            continue

        projected_side = str(projection.get("side") or "").strip().lower()
        row_polarity = _row_side_polarity(row_side)
        projected_polarity = _row_side_polarity(projected_side)
        player = str(row.get("player_name") or "").strip().lower()

        if projected_polarity is not None and row_polarity is not None:
            if projected_polarity == row_polarity:
                side_prob = model_prob
            else:
                side_prob = 1.0 - model_prob
                flipped += 1
        elif projected_side and player and projected_side == player:
            side_prob = model_prob
        else:
            _refuse("projection_side_polarity_unknown")
            continue

        edge = modelled_fair_edge(row, model_prob=side_prob, side=row_side)
        if not edge:
            # `modelled_fair_edge`'s own refusals: not a `book_margin_model`
            # fair, or a probability outside (0, 1). Attributed, not silent.
            _refuse("modelled_fair_edge_refused")
            continue
        projection.update(edge)
        # WHICH SIDE THE MODELLED EDGE DESCRIBES, stamped separately from
        # `side`. `side` is the projection's own framing and is demonstrably a
        # different token on 3,217 rows; a consumer that ranks this number needs
        # the side it was actually priced for, not the one the producer framed.
        projection["modelled_fair_side"] = row_side
        # SAY SO ON THE ROW. A reader who sees a blank `edge_vs_market_pct` must
        # be able to tell "nothing could be priced" from "priced against the
        # modelled fair instead" -- the same contradiction `prop_projections`
        # already avoids in its own branch.
        reason = str(projection.get("edge_unavailable_reason") or "").strip()
        marker = "priced against the modelled fair instead (see %s)" % MODELLED_EDGE_FIELD
        if marker not in reason:
            projection["edge_unavailable_reason"] = ("%s; %s" % (reason, marker)) if reason else marker
        priced += 1

    return {
        "modelled_edge_rows_considered": considered,
        "modelled_edge_rows_priced": priced,
        "modelled_edge_rows_complemented": flipped,
        "modelled_edge_refusals": refusals,
    }


# Sports whose published live lens carries a game-line projection this join can
# read. A NAMED SET, not a truthy check: an unlisted sport must fail closed and
# say so, which is what makes a blank live column attributable.
# Sports whose published live lens carries a PROP-tier projection this join can
# read. Named for the same reason as `_LIVE_GAMELINE_SPORTS` below: an unlisted
# sport must fail closed and say so.
_LIVE_PROP_SPORTS = frozenset({"mlb", "wnba", "soccer"})

# `ncaaf` JOINED 2026-09-05. Measured that day at 20:5xZ, mid-slate:
# `/ncaaf/api/live-lens` served 51 games, 7 live, 26 final, 18 pregame, and every
# live card's win probability was still the PREGAME number -- BOIS led ORE 7-0 in
# Q2 beside "Oregon 97.7%". `ncaaf/live_resim.py` restarts smartsim2 from the
# current quarter, clock and score and publishes `ncaaf_live_lens.json`.
#
# ENABLING THE SPORT CHANGES NO EDGE UNTIL THAT PRODUCER RUNS, and it is
# deliberately enabled anyway. With no snapshot this returns `supported: True`
# with `no published live-lens snapshot`, and `live_edge_policy` keeps
# suppressing every live row because no projection is `live_aware` -- the same
# board it serves today, with a reason that names the missing artifact instead
# of naming the sport. The alternative (leave ncaaf out until the worker is
# wired) makes the two failures read identically, which is the confusion
# `build_live_gameline_index`'s `sources_seen` diagnostics exist to end.
# `nhl` JOINED 2026-09-24 (lane `nhl-live-resim`). Its live tier is a genuine
# re-sim: `nhl/live_resim.py` restarts hockeysim from the current period, clock
# and score, and publishes `modelHomeWinProb` + `simsRun` -- exactly what
# `price_moneyline` prices and what `prob_std_err` needs. Before this, NHL had
# no live tier at all: `nhl/live_lens.py` overlays a scoreboard on the PREGAME
# `sim` payload and recomputes nothing, so a team down 1-3 in the third carried
# its puck-drop win probability.
#
# ENABLING THE SPORT CHANGES NO EDGE UNTIL THE PRODUCER RUNS, and it is
# deliberately enabled anyway -- the same reasoning ncaaf's entry above records.
# NHL is out of season until early October 2026, so today this returns
# `supported: True` with `no published live-lens snapshot` and every live row
# stays suppressed, which is the board it already serves. The alternative --
# register it on opening night -- makes "the producer is not wired" and "the
# producer ran and matched nothing" read identically on the one day it matters.
#
# The MEASURED resume behaviour this rests on (n=300 shared seeds, rates fixed):
# resuming at the opening faceoff reproduces the pregame run bit-identically
# (p(home) 0.4867 both ways), while P3 05:00 two goals down reads 0.0233 and two
# goals up reads 0.9867. NOT CLAIMED: that the probability is CALIBRATED --
# hockeysim is an EV/Poisson approximation per period and its market backtest is
# unpowered (n=14-15 games / 12 dates).
# `ncaab` JOINED 2026-10-12 (lane `ncaab-native-live-tier`, P4; this entry and its snapshot path are a
# user-approved LOAN in this lane's block). `ncaab/live_resim.py` resumes P1's possession engine under
# NCAAB rules from P2's live state and publishes `modelHomeWinProb` + `simsRun`; refusals are
# `pregame_only` lanes with no probability. The producer is OFF unless SYNDICATE_NCAAB_LIVE_RESIM is
# set, so -- exactly as ncaaf and nhl above -- enabling the sport changes no edge until it runs, and
# says "no published live-lens snapshot" instead of "no live re-sim wired" until then.
# `wncaab` JOINED 2026-11-03 (lane wncaab-module, user "Build it"): the same producer with `league="wncaab"`,
# its own key (`live/wncaab_live_resim.json`), the same `live_resim` stamp. Its switch follows NCAAB's when absent.
_LIVE_GAMELINE_SPORTS = frozenset({"mlb", "wnba", "soccer", "ncaaf", "nhl", "nfl", "ncaab", "wncaab"})

# `nba` JOINS ONLY WHEN `SYNDICATE_NBA_LIVE_PRICED` IS SET (lane `nba-native-live-resim`, P3; ABSENT = OFF,
# checked not assumed). Unlike ncaaf / nhl / ncaab above, the NBA producer ALREADY RUNS on the fleet in shadow
# (SYNDICATE_NBA_LIVE_RESIM=on since 2026-10-13), so listing the sport would price immediately. The user's
# decision (2026-10-15) is to switch live pricing on together with the Phase 2 pregame config, and only after the
# pre-registered VALID read passes (findings_2026-10-09 §13). An env gate makes that switch -- and its rollback --
# a config change. Game lines read `live/nba_live_resim.json` (the re-sim's own file, `live_resim` lanes); props
# read the page lens, which merges the re-sim's `liveProps` in (`nba/live_lens._attach_native_resim`).
NBA_LIVE_PRICED_ENV = "SYNDICATE_NBA_LIVE_PRICED"
# Sports in the live gates CONDITIONALLY, by env switch. `scripts/live_tier_coverage_check.py` reads this so a
# gated sport counts as wired (its gate exists) instead of tripping R5 "config without gate".
ENV_GATED_LIVE_SPORTS: dict[str, str] = {"nba": NBA_LIVE_PRICED_ENV}


# ON BY DEFAULT SINCE 2026-10-20 -- AN EXPLICIT USER OVERRIDE of the rule above. THE VALID READ failed on 10-16
# (findings_2026-10-09 §13: better than production on margin and win probability, not on totals or against
# score + pregame line), and §14 pre-registered a forward shadow gate from 10-20. The user, told all of that in chat,
# chose "Display + money on everything" ("this live data should feed kalshi/poly live bet decisions"). Default-on
# rather than a new env key because the fleet derives a role's env only at `up`; a refresh-worker respawn loads this.
# SYNDICATE_NBA_LIVE_PRICED=0 turns it off. The §14 forward read still runs on the shadow history and is still owed.
def _nba_live_priced() -> bool:
    return str(os.environ.get(NBA_LIVE_PRICED_ENV) or "").strip().lower() not in ("0", "false", "off", "no")


def _live_gameline_sports() -> frozenset:
    return _LIVE_GAMELINE_SPORTS | {"nba"} if _nba_live_priced() else _LIVE_GAMELINE_SPORTS


def _exit_players_out(sport: str) -> set[str]:
    """Out players from the sport's EXIT snapshot when it is not its prop snapshot (NBA), else empty.

    Lane live-player-exit-gate. The props join already reads `playersOut` on the snapshot it indexes; NBA
    publishes exits on its re-sim file (`nba_live_resim.json`) and props on its page lens, so that file is read
    here too. Never raises: an unreadable exit snapshot prices as before (the hold counts it `unknown`)."""
    try:
        from syndicate.features.shared.live_player_exit_hold import PUBLISHING_SPORTS
        from syndicate.features.shared.live_projection_join import players_out_of_snapshot
        from syndicate.features.shared.refresh_state_store import data_root, read_json_file

        name = PUBLISHING_SPORTS.get(sport)
        if not name or name == f"{sport}_live_lens.json":
            return set()
        return players_out_of_snapshot(read_json_file(data_root() / "live" / name))
    except Exception:
        return set()


def _live_prop_sports() -> frozenset:
    return _LIVE_PROP_SPORTS | {"nba"} if _nba_live_priced() else _LIVE_PROP_SPORTS

# WHERE THE BOARD READS EACH SPORT'S LIVE SNAPSHOT, when it is not the default
# `live/<sport>_live_lens.json`. `nfl` is the one entry and it exists because
# that sport has TWO producers: `nfl/live_lens.py` builds the pregame-carried
# snapshot the live-lens PAGE reads, and `nfl/live_resim.py` re-sims from the
# live quarter/clock/score for the BOARD. They shared one path until
# 2026-09-24 -- one Redis key, two writers, two services, last write wins.
#
# A MAP RATHER THAN AN `if sport == "nfl"`, because this file already carries a
# soccer special case ten lines below and a third would be the point at which
# nobody can answer "where does sport X read from" without reading the function.
# `scripts/live_tier_coverage_check.py` R8 fails any sport whose two producers
# resolve one path, so a future collision is caught rather than discovered.
_LIVE_GAMELINE_SNAPSHOT_PATHS: dict[str, str] = {
    "nfl": "nfl_live_resim.json",
    # NBA: the native re-sim's own file (`nba/live_resim.live_lens_snapshot_path`); the page lens is the other
    # producer (`nba_live_lens.json`). Read only when `SYNDICATE_NBA_LIVE_PRICED` admits the sport.
    "nba": "nba_live_resim.json",
    # Its own key, not `ncaab_live_lens.json`: the NCAAB live-lens PAGE has its own mirrored payloads,
    # and one Redis key with two writers is the nfl collision above (R8).
    "ncaab": "ncaab_live_resim.json",
    "wncaab": "wncaab_live_resim.json",
}


def _attribute_live_gameline_zero(
    coverage: dict[str, Any],
    index_diag: dict[str, Any] | None,
    *,
    sport: str,
) -> None:
    """Give a live-gameline zero a STATED REASON, or leave a real number alone.

    WHY `[2026-09-29, lane live-gameline-zero-attribution]`. The reasoned early
    returns above cover "not wired", "no soccer match in play" and "no published
    snapshot". A sport whose snapshot EXISTS and whose index comes back empty fell
    through all three and returned all-zero counters with NO reason -- so
    `check_e2e_coverage` reported `ncaaf`/`nfl`/`nhl` `live_games` as
    `unattributed_zero`, where a code gap and a Tuesday with no game in play are
    the same number.

    `index_diagnostics` already carried everything needed to tell them apart; it
    was simply never turned into a reason, and the contract reads `reason`.

    THREE DISTINGUISHABLE STATES, because they have three different owners:
      * no game in the snapshot at all -> nothing is in play, nobody is at fault;
      * games in the snapshot, none INDEXED -> the producer or the accepted-source
        list is the gap, and `skipped_*` says which;
      * an index with games but no board row CONSIDERED -> the row/game join is
        the gap, not the producer.

    A JOIN THAT CONSIDERED ROWS AND PRICED NONE ALSO NEEDS A REASON, and the first
    version of this function got that wrong `[corrected 2026-09-30]`. It returned
    early whenever `considered > 0`, reasoning that such a join "already explains
    itself through `withheld_by_reason`". That was right about the DATA and wrong
    about the READER: the coverage contract reads `reason` and cannot see
    `withheld_by_reason`, so NHL shipped `considered: 9, withheld_by_reason:
    {"no_live_gameline_projection": 9}` and still measured as an `unattributed_zero`
    on production. A `reason` set ALONGSIDE `withheld_by_reason` loses no detail, so
    the early return was over-cautious in the wrong direction.

    ONLY A NON-ZERO `projected` returns early now: that is real coverage, and a rate
    with a denominator explains itself.
    """
    try:
        considered = int(coverage.get("rows_live_gameline_considered") or 0)
        projected = int(coverage.get("rows_live_gameline_projected") or 0)
    except (TypeError, ValueError):
        return
    if projected > 0:
        return
    if str(coverage.get("reason") or "").strip():
        return

    if considered > 0:
        # The join LOOKED at rows and priced none. `withheld_by_reason` holds the
        # per-reason breakdown and stays untouched; this only surfaces the top of
        # it into the field the contract reads.
        withheld = coverage.get("withheld_by_reason")
        if isinstance(withheld, dict) and withheld:
            def _n(item):
                try:
                    return int(item[1] or 0)
                except (TypeError, ValueError):
                    return 0
            top = sorted(withheld.items(), key=lambda kv: (-_n(kv), str(kv[0])))
            detail = ", ".join(f"{k}={v}" for k, v in top[:3])
            more = "" if len(top) <= 3 else f", +{len(top) - 3} more"
            coverage["reason"] = (
                f"{considered} {sport} row(s) considered, none priced "
                f"({detail}{more})"
            )
        else:
            # NO BREAKDOWN EITHER IS ITSELF THE FINDING: rows were withheld and
            # nothing recorded why, which is a gap in the join's own accounting
            # and must not read as a plain zero.
            coverage["reason"] = (
                f"{considered} {sport} row(s) considered, none priced, and no "
                "withheld_by_reason was recorded"
            )
        return

    diag = index_diag if isinstance(index_diag, dict) else {}

    def _count(key: str) -> int:
        try:
            return int(diag.get(key) or 0)
        except (TypeError, ValueError):
            return 0

    # ABSENT IS NOT ZERO `[2026-09-30, lane soccer-live-gameline-index-diag]`.
    # Diagnostics nobody filled read 0 through `_count`, and `games <= 0` below
    # would then say "no game in play" -- the permissive answer for a state that
    # is actually unknown. Soccer's live branch never filled them at all, and its
    # zero would have claimed nothing was in play while two matches were indexed.
    # PRESENT-BUT-NULL is the same unknown: no `or 0` here, which would turn
    # None / "" / [] into a counted zero before int() could object.
    raw_games = diag.get("games_in_snapshot")
    try:
        if raw_games is None or (isinstance(raw_games, str) and not raw_games.strip()):
            raise ValueError("games_in_snapshot unset")
        int(raw_games)
    except (TypeError, ValueError):
        coverage["reason"] = (
            f"no {sport} row priced, and index diagnostics unavailable -- "
            "cannot tell 'nothing in play' from a producer or join gap"
        )
        return

    games = _count("games_in_snapshot")
    indexed = _count("indexed")
    index_size = coverage.get("index_size")
    if not isinstance(index_size, int):
        index_size = indexed

    if games <= 0:
        coverage["reason"] = (
            f"no {sport} game in play in the published live snapshot"
        )
        return
    if index_size <= 0:
        # The skip buckets name WHICH gap. Carried into the reason rather than
        # left in a sibling dict, because the reader that decides whether a zero
        # is actionable reads the reason.
        skips = {
            key: _count(key) for key in
            ("skipped_no_accepted_lane", "skipped_no_team_names",
             "skipped_no_probability", "skipped_stale",
             # Soccer's producer buckets (`soccer_live_gameline_index`).
             "skipped_no_projection", "skipped_ambiguous")
            if _count(key) > 0
        }
        detail = ", ".join(f"{k}={v}" for k, v in sorted(skips.items()))
        coverage["reason"] = (
            f"{games} {sport} game(s) in the live snapshot but none indexed"
            + (f" ({detail})" if detail else "")
        )
        return
    coverage["reason"] = (
        f"{index_size} {sport} game(s) indexed from {games} in the snapshot, "
        "but no board row matched them"
    )


def attach_live_gamelines_for_sport(grid: list, *, sport: str, selected_date: str) -> dict:
    """Overlay the live re-sim's GAME-LINE projection on live moneyline rows.

    Sibling of `attach_live_projections_for_sport` above, deliberately separate:
    that one is prop-shaped end to end and its counter is `rows_live_edged`.
    Game-line rows were never in its scope, so a live moneyline carried a
    PREGAME win probability and `live_edge_policy` suppressed it for exactly
    that -- correctly, given what it was being handed.

    MLB AND WNBA. It was MLB-only, on the stated grounds that "the 120-sim
    re-sim is MLB's" and that WNBA "has no live tier at all" -- and that second
    half went stale without anyone noticing.

    MEASURED 2026-08-16 22:2xZ on a real live WNBA slate (CHI @ SEA 58-53,
    IND @ ATL 51-58): the live-lens loop already runs for wnba
    (`/api/ops/live-lens/status` -> `activeSports: ["mlb","wnba","soccer"]`,
    wnba `ok: true`, 60s tick), writing the very path this function reads.
    3 of 3 `gameLens` entries carried `modelHomeWinProb`, and the two live games
    carried `projection {total, homeMargin, homeScore, awayScore}` re-projected
    off the live score -- total 151.17 against a pregame 173.96 at 60-53. The
    board showed **0 of 521 rows** live-aware because of the gate below, not
    because the data was absent.

    WNBA PUBLISHES NO `simsRun`, AND THAT IS NOT PAPERED OVER. `prob_std_err`
    needs n; with none, `price_moneyline` withholds by `REASON_UNUSABLE_SIMS`.
    So wnba gets a live PROJECTION and an explicitly unpriced edge -- the same
    "publish, refuse to price" posture MLB began with. Inventing an n to open
    the gate would be the single worst substitution available here, and the
    module says so where `prob_std_err` returns None rather than 0.0.

    Reads the PUBLISHED snapshot. Never triggers the re-sim.
    """
    if sport not in _live_gameline_sports():
        return {"supported": False, "reason": f"no live re-sim wired for {sport}",
                "rows_live_gameline_edged": 0,
                "rows_live_gameline_projected": 0}
    try:
        from syndicate.features.shared.live_gameline_join import (
            FIRST5_LENS_SOURCE,
            LIVE_DISPLAY_SPORTS,
            analytic_std_err_for_sport,
            attach_live_gamelines,
            build_live_gameline_index,
            college_segment_pricing_enabled,
            lens_sources_for_sport,
        )
        from syndicate.features.shared.refresh_state_store import data_root, read_json_file

        if sport == "soccer":
            # SOCCER'S LIVE RE-SIM IS NOT ON THE LENS PATH. `poll_soccer_live_state.py`
            # writes it per league to `soccer_source/<league>/api/live_state/`;
            # `live/soccer_live_lens.json` is `live_lens_loop.py`'s tick-status
            # snapshot and carries no `gameLens`. Reading it here would parse a
            # real file, index zero matches, and report a clean empty -- the
            # exact failure gate 1 had to avoid on the same path.
            from syndicate.features.shared.soccer_live_gameline_source import (
                soccer_live_gameline_index,
            )

            # THIS BRANCH HAD NO `index_diag`, and the attribution below reads it
            # for every sport: an UnboundLocalError on every tick with a match in
            # play (76 `BOOK_GRID_LIVE_GAMELINE_FAILURE sport=soccer` in one
            # local-production refresh-worker.log, 2026-09-30). The producer now
            # fills it: which store answered, and where every in-play match went.
            index_diag = {"source": "soccer_live_state"}
            index = soccer_live_gameline_index(selected_date, diagnostics=index_diag)
            if not index_diag.get("indexed"):
                # THREE EMPTY STATES, and only one is "nothing in play"
                # `[2026-09-30]`. This used to return that reason for every empty
                # index -- including matches in play that the producer dropped
                # (no projection, no probability, ambiguous pair) and a store
                # nobody could read.
                empty = {
                    "supported": True,
                    "rows_live_gameline_edged": 0,
                    "rows_live_gameline_projected": 0,
                    "rows_live_gameline_considered": 0,
                    "index_size": 0,
                    "index_diagnostics": index_diag,
                }
                games = index_diag.get("games_in_snapshot")
                if games == 0 and index_diag.get("artifact") in ("aggregate", "per_league"):
                    # A readable artifact for this date says nothing is in play.
                    # Outside a live window this is the normal state.
                    empty["reason"] = (
                        "no soccer match in play in any league's live-state artifact")
                elif games == 0:
                    empty["reason"] = (
                        f"no soccer live-state artifact readable for {selected_date} "
                        f"(aggregate={index_diag.get('aggregate', 'unknown')}, "
                        f"per_league_files={index_diag.get('per_league_files', 'unknown')})"
                        " -- cannot tell 'nothing in play' from a missing producer")
                else:
                    # Matches in play, none indexed: the skip buckets name why.
                    # A missing count goes the same way, as "unavailable".
                    _attribute_live_gameline_zero(empty, index_diag, sport=sport)
                return empty
            coverage = attach_live_gamelines(grid, index, sport=sport)
        else:
            # THE GAME-LINE JOIN reads the RE-SIM's snapshot where a sport has
            # one, which for `nfl` is a different file from the lens the live
            # SCORE/CLOCK reader above uses. Patched here and ONLY here: an
            # earlier version of this change hit the first textual match in the
            # file instead, which is `attach_live_game_state_from_lens` -- so the
            # join kept reading the pregame lens (`sources_seen: {}`, 16 games,
            # 0 indexed, measured on live TNF 2026-09-25 01:13Z) while the live
            # game-state reader was silently repointed at a file it cannot parse.
            filename = _LIVE_GAMELINE_SNAPSHOT_PATHS.get(sport, f"{sport}_live_lens.json")
            snapshot = read_json_file(data_root() / "live" / filename)
            if not isinstance(snapshot, dict):
                return {
                    "supported": True,
                    "reason": "no published live-lens snapshot",
                    "rows_live_gameline_edged": 0,
                    "rows_live_gameline_projected": 0,
                }
            # Filled by the index builder; folded into coverage so the shortlist
            # can PRINT why an empty index is empty. `index=0` alone reads as
            # "no producer" and on 2026-08-25 that reading was wrong for WNBA.
            index_diag: dict = {}
            # THE FIRST-FIVE INDEX, built for MLB only and from ONE source.
            #
            # WHY IT IS BUILT EVEN WHEN THE FLAG IS OFF. Its presence is what
            # lets the join say `segment_pricing_disabled` instead of the
            # standing `segment_is_not_full_game` -- "we chose not to price
            # this" and "we cannot price this" are different answers and the
            # ledger has to be able to tell them apart. The cost is one pass
            # over ~11 games; the join, not this, decides whether anything is
            # priced.
            #
            # `sources` is exactly `(FIRST5_LENS_SOURCE,)` and never
            # `lens_sources_for_sport`: the point is to admit the first5 lane
            # WITHOUT admitting `segment_projection`, which also covers every
            # lane on a game where the re-sim bailed. One relaxed source list
            # would price full-game markets against a fallback on exactly the
            # games where the live sim failed.
            segment_index = None
            if sport == "mlb":
                segment_index = build_live_gameline_index(
                    snapshot,
                    sources=(FIRST5_LENS_SOURCE,),
                    analytic_std_err=None,
                    sport=sport,
                    # Needed to turn the lens' Central clock string into an
                    # instant, which is what separates a doubleheader's halves.
                    slate_date=selected_date,
                )
            # COLLEGE HALVES AND QUARTERS (lane wncaab-module, 2026-11-04): one index PER SEGMENT, each built
            # from the re-sim lane's own segment block, so an h1 row can only ever meet an h1 number. Built
            # with pricing off too, so those rows say `segment_pricing_disabled`, not "not a full game".
            # Pricing is OFF by default: `live_gameline_join.COLLEGE_SEGMENT_PRICING_ENV` has the measurement.
            segment_indexes = None
            if sport in ("ncaab", "wncaab"):
                from syndicate.features.college_basketball.league import league_for

                segment_indexes = {
                    seg: build_live_gameline_index(
                        snapshot,
                        sources=lens_sources_for_sport(sport),
                        analytic_std_err=analytic_std_err_for_sport(sport),
                        sport=sport,
                        slate_date=selected_date,
                        segment=seg,
                    )
                    for seg in league_for(sport).segments
                }
            # NBA QUARTERS AND HALVES, DISPLAY ONLY (`#762`, lane nba-live-proj-actuals). The same per-segment
            # indexes, off the re-sim's own segment blocks (`nba/live_resim._segments`), so a q3 row only ever
            # meets a q3 number. Never priced: `college_pricing` below is the COLLEGE switch and is False for
            # every other sport, so a college opt-in cannot price NBA segments by accident.
            elif sport == "nba":
                segment_indexes = {
                    seg: build_live_gameline_index(
                        snapshot,
                        sources=lens_sources_for_sport(sport),
                        analytic_std_err=analytic_std_err_for_sport(sport),
                        sport=sport,
                        slate_date=selected_date,
                        segment=seg,
                    )
                    for seg in ("q1", "q2", "q3", "q4", "h1", "h2")
                }
            # NCAAF HALVES AND QUARTERS, DISPLAY ONLY (todo #785, lane ncaaf-live-segment-display). The re-sim's own
            # segment blocks (`ncaaf/live_resim.live_segment_frames`), one index per segment as above. Never priced:
            # `college_pricing` below is False for football. Off with the producer's switch, so off restores the old
            # `segment_is_not_full_game` label rather than an empty index's `segment_pricing_disabled`.
            elif sport == "ncaaf":
                from syndicate.features.ncaaf.live_resim import LIVE_SEGMENTS as _NCAAF_LIVE_SEGMENTS
                from syndicate.features.ncaaf.live_resim import live_segments_enabled as _ncaaf_live_segments_enabled

                if _ncaaf_live_segments_enabled():
                    segment_indexes = {
                        seg: build_live_gameline_index(
                            snapshot,
                            sources=lens_sources_for_sport(sport),
                            analytic_std_err=analytic_std_err_for_sport(sport),
                            sport=sport,
                            slate_date=selected_date,
                            segment=seg,
                        )
                        for seg in _NCAAF_LIVE_SEGMENTS
                    }
            college_pricing = sport in ("ncaab", "wncaab") and college_segment_pricing_enabled()
            full_index = build_live_gameline_index(
                snapshot,
                diagnostics=index_diag,
                # Same reason as the first5 index above: without the date a
                # lens game's "1:10 PM" cannot be compared to a row's
                # `commence_time`, and the pair stays ambiguous.
                slate_date=selected_date,
                sources=lens_sources_for_sport(sport),
                # None for MLB, so its sims-derived interval stays in charge and
                # its behaviour is unchanged. Set only for a sport whose live
                # probability is ANALYTIC and whose error bar has been measured.
                analytic_std_err=analytic_std_err_for_sport(sport),
                # Carried so the per-MARKET interval lookup cannot fall back
                # to a default sport (`#499`). Without this the index stamps
                # no sport, `hit.get("sport")` is None, and wnba totals
                # refuse as UNCALIBRATED -- the pricing would be INERT while
                # every unit test passed.
                sport=sport,
            )
            # A NEUTRAL-SITE COLLEGE GAME THE TWO VENDORS ORIENT DIFFERENTLY (lane college-neutral-site-live-join): the
            # re-sim lane is in ESPN's home/away, the rows in the odds feed's. With SYNDICATE_COLLEGE_LIVE_JOIN_ORIENTATION
            # on, every index also answers the reversed pair with the lane restated in the row's frame (exact pair
            # first); absent = shadow, which files nothing and only counts. NCAAB / WNCAAB only.
            from syndicate.features.shared import live_gameline_orientation as orientation

            orientation_state = orientation.prepare(full_index, segment_indexes, sport=sport)
            coverage = attach_live_gamelines(
                grid,
                full_index,
                segment_index=segment_index,
                # SPORT-SCOPED PUBLISH SWITCH, same value the index already
                # carries. Threaded so disabling one sport cannot silence another.
                sport=sport,
                segment_indexes=segment_indexes,
                segment_pricing_enabled=college_pricing,
                # DISPLAY, NEVER PRICE: one table decides which sports' segment rows carry a Live number (NBA, and
                # since 2026-11-09 college; `live_gameline_join.LIVE_DISPLAY_SPORTS`). With college pricing ON its
                # segment rows are priced instead and never reach the display branch.
                segment_display_only=sport in LIVE_DISPLAY_SPORTS,
            )
            orientation.finish(orientation_state, grid, coverage, index_diag)
            if segment_index is not None:
                coverage["segment_index_size"] = len(segment_index)
            if segment_indexes is not None:
                coverage["segment_index_sizes"] = {seg: len(ix) for seg, ix in segment_indexes.items()}
                coverage["segment_pricing_enabled"] = college_pricing
        coverage["supported"] = True
        coverage["index_diagnostics"] = index_diag
        _attribute_live_gameline_zero(coverage, index_diag, sport=sport)
        return coverage
    except Exception:
        _LOGGER.exception("BOOK_GRID_LIVE_GAMELINE_FAILURE sport=%s date=%s", sport, selected_date)
        return {"supported": True, "error": "live gameline join failed",
                "rows_live_gameline_edged": 0,
                "rows_live_gameline_projected": 0}
