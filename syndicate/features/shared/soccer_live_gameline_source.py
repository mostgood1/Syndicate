"""Soccer's live re-sim, in the shape the live-board joins expect.

WHERE THE DATA ACTUALLY IS, and this was got wrong once already.
`scripts/poll_soccer_live_state.py` writes a per-league file to
`soccer_source/<league>/api/live_state/live_state_<date>.json` with a DIRECT
`out_path.write_text()` -- a filesystem write on **live-odds-worker**. The board
is built on **refresh-worker**, a different service with a different disk, so
enumerating that tree from the board build finds NOTHING. Measured 2026-08-21
17:05Z: gate 1 reported `no published live-state artifact for any league` while
all ten files existed and were seconds old, because the enumeration was
`Path.iterdir()` and the files are not on that box.

WHAT DOES CROSS SERVICES: `live/soccer_live_lens.json`, written by
`live_lens_loop.py` through `refresh_state_store.write_json_file`, i.e. through
the KEYVALUE backend, whose key is the absolute path and whose store is shared
by all three services. `soccer/live_lens.py`'s docstring calls that path a
"bookkeeping/validation snapshot only" -- **that describes intent, not
behaviour**. The loop writes `poll_active_leagues_for_tick`'s FULL return there,
which carries every in-play match with its `projection` and
`live_player_props`. Trusting the comment over the code is what produced the
inert first version.

So this reads the aggregate snapshot FIRST and falls back to the per-league
files, which are the real thing wherever they happen to be local (live-odds-worker,
a dev box, the tests).

SOCCER IS PRICED, NOT MERELY PUBLISHED: it carries a real `simulations` count
(400 on the 2026-08-21 artifacts), which is what `prob_std_err` needs. WNBA has
none and is correctly withheld by `REASON_UNUSABLE_SIMS`. No n is invented here
for any sport.
"""


from __future__ import annotations

from typing import Any, Mapping

# The one line soccer's LIVE projection can answer as a probability. The pregame
# artifact carries `scoreline_probabilities` and can price any line; the live
# one does NOT, so this is the WNBA-shaped single-analytic-line case. Applying
# the pregame distribution here would answer "from kickoff" to a question asked
# "from the current score".
SOCCER_LIVE_TOTALS_LINE = 2.5


def _norm(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())


def _f(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out


def soccer_live_games(
    selected_date: str, *, data_root: Any = None, diagnostics: dict | None = None,
    stamp_snapshot_time: bool = False,
) -> list[dict[str, Any]]:
    """Every soccer match IN PLAY, from whichever store this service can reach.

    `stamp_snapshot_time` (lane soccer-live-lane-age-ceiling, 2026-11-27): copy the snapshot's top-level
    `generated_at` onto each match that has none of its own, so the gameline index's `as_of` is the lens time and
    the join's soccer lane-age ceiling has something to judge. The poller writes `generated_at` only at the top
    level, so without it every soccer lane carried no time. False (the default) returns exactly what it always did;
    only `soccer_live_gameline_index` passes it, and only while `SYNDICATE_LIVE_GAMELINE_SOCCER_LANE_AGE` is not off.

    Returns the per-match dicts the poller builds (`projection`,
    `live_player_props`, teams, score, clock), each carrying `league` and
    `event_id`.

    AGGREGATE FIRST, because it is the only one that crosses services. The
    per-league files are a filesystem write on live-odds-worker; the aggregate
    goes through the keyvalue store and is therefore readable from
    refresh-worker, where the board is actually built.

    The fallback is not dead code: on live-odds-worker and on a dev box the
    per-league files ARE local, and the tests exercise that path.

    `diagnostics`, when given, is filled with WHICH store answered `[2026-09-30,
    lane soccer-live-gameline-index-diag]`. An empty return used to mean both "a
    readable artifact says nothing is in play" and "no artifact could be read at
    all", and the board labelled both "no soccer match in play". Only the first
    is that. `artifact` is `aggregate` / `per_league` when something readable
    answered and `none` when nothing did; `aggregate` says why the aggregate did
    or did not answer (`ok`, `empty`, `stale_date`, `malformed`, `absent`).
    """
    from syndicate.features.shared.refresh_state_store import (
        data_root as default_root,
        read_json_file,
    )

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    root = data_root or default_root()

    snapshot = read_json_file(root / "live" / "soccer_live_lens.json")
    if not isinstance(snapshot, Mapping):
        diag["aggregate"] = "absent"
    # Only this date's snapshot may answer for this date. A stale one would
    # price today's board off yesterday's match state.
    elif str(snapshot.get("date") or "") != str(selected_date):
        diag["aggregate"] = "stale_date"
    else:
        games = snapshot.get("games")
        if not isinstance(games, list):
            diag["aggregate"] = "malformed"
        else:
            out = [g for g in games if isinstance(g, Mapping)]
            if out:
                diag["aggregate"] = "ok"
                diag["artifact"] = "aggregate"
                if stamp_snapshot_time:
                    return [_with_snapshot_time(g, snapshot.get("generated_at")) for g in out]
                return [dict(g) for g in out]
            # Readable, this date, and in play: nothing. That is a real answer,
            # but it must not shadow a per-league tree that has games.
            diag["aggregate"] = "empty"

    def _finish(out: list[dict[str, Any]], files_read: int) -> list[dict[str, Any]]:
        diag["per_league_files"] = files_read
        if files_read > 0:
            diag["artifact"] = "per_league"
        elif diag.get("aggregate") == "empty":
            diag["artifact"] = "aggregate"
        else:
            diag["artifact"] = "none"
        return out

    # Per-league fallback.
    source = root / "soccer_source"
    try:
        if not source.exists():
            return _finish([], 0)
        league_dirs = sorted(source.iterdir())
    except OSError:
        return _finish([], 0)

    out: list[dict[str, Any]] = []
    files_read = 0
    for league_dir in league_dirs:
        if not league_dir.is_dir():
            continue
        payload = read_json_file(
            league_dir / "api" / "live_state" / f"live_state_{selected_date}.json"
        )
        if not isinstance(payload, Mapping):
            continue
        games = payload.get("games")
        if not isinstance(games, Mapping):
            continue
        files_read += 1
        for event_id, game in games.items():
            if isinstance(game, Mapping):
                entry = {"league": payload.get("league"), "event_id": event_id, **dict(game)}
                if stamp_snapshot_time:
                    entry = _with_snapshot_time(entry, payload.get("generated_at"))
                out.append(entry)
    return _finish(out, files_read)


def _with_snapshot_time(game: Mapping[str, Any], snapshot_generated_at: Any) -> dict[str, Any]:
    """A copy of `game` whose `generated_at` is its own, else the snapshot's (None when neither has one: an untimed
    lane, which the soccer lane-age gate refuses while it is on)."""
    out = dict(game)
    if not out.get("generated_at") and snapshot_generated_at:
        out["generated_at"] = snapshot_generated_at
    return out


def _soccer_lane_time_wanted() -> bool:
    """Is the join's soccer lane-age switch on or in shadow? Imported here, not at module top, so this module keeps no
    import-time dependency on the join. Any failure reads as off: the stamp only ever ADDS a time."""
    try:
        from syndicate.features.shared.live_gameline_join import soccer_lane_age_mode
    except Exception:
        return False
    return soccer_lane_age_mode() != "off"


def _histograms_from_scorelines(scorelines: Any) -> tuple[dict[float, float], dict[float, float]]:
    """(total-goals histogram, home-margin histogram) from a scoreline dict.

    THE LIVE TOTALS LENS. `price_distribution_market` prices ANY line off a
    histogram keyed by NUMBER, while the sim publishes exact scorelines keyed
    "H-A" -- so this is the one transformation between them. Without it the live
    board could answer 2.5 and nothing else, via the single analytic
    probability, which is least useful exactly when the live tier matters most:
    a 2-0 at 60' is quoted at 3.5 and 4.5, not 2.5.

    `margin_dist` is HOME-POSITIVE (`home - away`), matching `run_margin_dist`'s
    frame, because `price_distribution_market` documents that the pregame spread
    rule transfers unchanged only under that frame -- getting it backwards
    produced measured 19-28 point phantom edges on 2026-08-08.

    Summing rather than sampling: two scorelines can share a total (2-1 and 3-0
    are both 3) and a margin (2-1 and 3-2 are both +1), so the mass must be
    accumulated, not overwritten.
    """
    totals: dict[float, float] = {}
    margins: dict[float, float] = {}
    if not isinstance(scorelines, Mapping):
        return totals, margins
    for key, raw in scorelines.items():
        prob = _f(raw)
        if prob is None:
            continue
        parts = str(key).replace(":", "-").split("-")
        if len(parts) != 2:
            continue
        try:
            home, away = int(parts[0]), int(parts[1])
        except (TypeError, ValueError):
            continue
        totals[float(home + away)] = totals.get(float(home + away), 0.0) + prob
        margins[float(home - away)] = margins.get(float(home - away), 0.0) + prob
    # A distribution that does not sum to ~1 cannot be priced against; returning
    # empty makes the caller refuse by name rather than price against missing
    # mass.
    if not 0.99 <= sum(totals.values()) <= 1.01:
        return {}, {}
    return totals, margins


# PRICER-ONLY NAME TABLE: canonical OddsAPI form -> canonical ESPN form, for
# clubs `canonical_team_name` leaves apart. Every entry was MEASURED, not
# guessed: this weekend's 92 fixtures (2026-09-19/20, all ten leagues) paired
# odds events to ESPN fixtures by league and kickoff, and these are the pairs
# still unequal after canonicalisation (plus Gent and Zwolle, read on the live
# board 2026-09-18). USER DECISION 2026-09-18: keep it HERE, not in
# `team_names._ALIASES`, because that module also feeds the pregame corners
# estimator, whose published numbers are under forward tests (H27, W1r) until
# 2026-11-15. Fold these into `team_names.py` after those grades, and delete
# this table then.
#
# Applied to BOTH sides after canonicalisation, so either spelling of a club
# reaches the same key. Keys and values are written in canonical form, and no
# value is itself a key (tests hold both).
_PRICER_NAME_ALIASES: dict[str, str] = {
    # belgian_pro_league
    "leuven": "oh leuven",
    "charleroi": "royal charleroi",
    "union saint gilloise": "union st gilloise",
    "royal antwerp": "antwerp",
    "westerlo": "kvc westerlo",
    "sint truiden": "sint truidense",
    "genk": "racing genk",
    "sk beveren": "waasland beveren",
    "gent": "kaa gent",
    # bundesliga
    "fsv mainz 05": "mainz",
    # Read on the live board 2026-09-19 (1. FC Koln @ Hamburger SV, 13:30Z): the audit could not pair this fixture
    # (four events shared its kickoff). "Hamburger SV" / "Hamburg SV" already canonicalise alike; only Koln differed.
    "1 koln": "cologne",
    # eredivisie
    "ajax": "ajax amsterdam",
    "feyenoord": "feyenoord rotterdam",
    "twente enschede": "twente",
    "zwolle": "pec zwolle",
    # la_liga
    "ca osasuna": "osasuna",
    "athletic bilbao": "athletic",
    "real racing santander": "racing santander",
    # primeira_liga
    "nacional": "c d nacional",
    "cs maritimo": "maritimo",
    "sporting lisbon": "sporting cp",
    "vitoria": "vitoria guimaraes",
    # serie_a
    "atalanta bc": "atalanta",
}


def _canonical_pair(away: Any, home: Any) -> tuple[str, str]:
    # Imported here, like this module's other imports: the soccer features
    # package costs ~2 s to import and most callers of this module never join.
    from syndicate.features.soccer.features.team_names import canonical_team_name

    def key(name: Any) -> str:
        canonical = canonical_team_name(str(name or ""))
        return _PRICER_NAME_ALIASES.get(canonical, canonical)

    return (key(away), key(home))


class _CanonicalMatchIndex(dict):
    """Stored under canonical team names, and ANSWERS BY THEM, whatever key it is asked with.

    The shared join (`live_gameline_join.attach_live_gamelines`) looks a board
    row up with its own `_norm_team` key -- case and spacing only -- and calls
    nothing on the index except `get` and `len`. Canonicalising the question
    here changes the soccer join without touching that file, which every sport
    shares.

    A canonical key two in-play matches collapse to answers NOTHING: a wrong
    fixture priced is worse than a match left unpriced.
    """

    def __init__(self) -> None:
        super().__init__()
        self.ambiguous: set[tuple[str, str]] = set()

    def _answer_key(self, key: Any) -> tuple[str, str] | None:
        try:
            away, home = key
        except (TypeError, ValueError):
            return None
        pair = _canonical_pair(away, home)
        return None if pair in self.ambiguous else pair

    def get(self, key: Any, default: Any = None) -> Any:
        pair = self._answer_key(key)
        return default if pair is None else super().get(pair, default)

    def __getitem__(self, key: Any) -> Any:
        pair = self._answer_key(key)
        if pair is None:
            raise KeyError(key)
        return super().__getitem__(pair)

    def __contains__(self, key: object) -> bool:
        pair = self._answer_key(key)
        return pair is not None and super().__contains__(pair)


def soccer_live_gameline_index(
    selected_date: str, *, data_root: Any = None, diagnostics: dict | None = None
) -> dict[tuple[str, str], dict[str, Any]]:
    """(away_team, home_team) -> live moneyline projection, for in-play matches.

    KEYED AND ANSWERED ON CANONICAL TEAM NAMES (`team_names.canonical_team_name`),
    on both sides. It used to be keyed on full names with no alias table, on
    Gate 1's measurement that the ESPN names in the live-state artifact matched
    the OddsAPI grid on 286 rows -- of ONE La Liga fixture (2026-08-20). Read on
    the served soccer book grid of 2026-09-18 (8 matches in play), that key
    joined 3 of 8: Union Berlin / 1. FC Union Berlin, Elche CF / Elche, RC Lens /
    Lens, Gent / KAA Gent and FC Zwolle / PEC Zwolle had no live line at all.
    Canonical names join the first three. Across the next weekend's 92 fixtures
    the old key joined 52 and canonical names 74; the 18 left, plus Gent and
    Zwolle, are club-name forms measured across every league, and
    `_PRICER_NAME_ALIASES` joins them. Anything still unjoined shows up as
    `no_live_gameline_projection` in the join's coverage.

    `team_names.py` is used as it is, not extended: it also feeds the pregame
    corners estimator, whose published numbers are under forward tests.

    In-play only, by the producer's contract: a finished match leaves `games`
    and lives in `match_box`, so a settled market can never be priced from here.

    `diagnostics`, when given, counts every in-play match into exactly one of
    `indexed` or a `skipped_*` bucket, so they always sum to `games_in_snapshot`.
    A match dropped here used to vanish: when every match in play was dropped,
    the empty index read downstream as "no soccer match in play".
    """
    from pathlib import Path

    from syndicate.features.soccer.ledger_match_state import index_fields as ledger_match_state_fields

    _pregame_cache: dict = {}
    try:
        from syndicate.features.shared.refresh_state_store import data_root as _default_root

        _match_state_root = Path(data_root or _default_root()) / "soccer_source"
    except Exception:  # noqa: BLE001 -- record only; a missing root leaves the pregame number None
        _match_state_root = None

    diag = diagnostics if isinstance(diagnostics, dict) else {}
    games = soccer_live_games(selected_date, data_root=data_root, diagnostics=diag,
                              stamp_snapshot_time=_soccer_lane_time_wanted())
    skips = {"skipped_no_projection": 0, "skipped_no_probability": 0,
             "skipped_no_team_names": 0, "skipped_ambiguous": 0, "skipped_key_player_out": 0}
    index = _CanonicalMatchIndex()
    for game in games:
        if game.get("liveRefusal"):
            # A KEY PLAYER the sim does not model has left (lane live-player-exit-gate,
            # `soccer/live_player_exits.py`): the starting keeper. Refused, never priced.
            skips["skipped_key_player_out"] += 1
            continue
        projection = game.get("projection")
        if not isinstance(projection, Mapping):
            skips["skipped_no_projection"] += 1
            continue
        home_p = _f(projection.get("home_win_probability"))
        if home_p is None or not (0.0 <= home_p <= 1.0):
            skips["skipped_no_probability"] += 1
            continue
        key = _canonical_pair(game.get("away_team"), game.get("home_team"))
        if not key[0] or not key[1]:
            skips["skipped_no_team_names"] += 1
            continue
        if dict.__contains__(index, key):
            index.ambiguous.add(key)
            skips["skipped_ambiguous"] += 1
            print(
                f"[soccer_live_gameline] AMBIGUOUS_CANONICAL_KEY away={key[0]!r} home={key[1]!r} "
                f"league={game.get('league')} event={game.get('event_id')} -- neither match is priced",
                flush=True,
            )
            continue

        home_goals = _f(projection.get("projected_final_home_goals"))
        away_goals = _f(projection.get("projected_final_away_goals"))
        over = _f(projection.get("over_2_5_probability"))
        _live_totals, _live_margins = _histograms_from_scorelines(
            projection.get("scoreline_probabilities")
        )

        index[key] = {
            "home_win_prob": home_p,
            # THE FULL THREE-WAY VECTOR, published alongside the home-framed
            # probability the shared pricer reads.
            "side_probabilities": {
                "home": home_p,
                "draw": _f(projection.get("draw_probability")),
                "away": _f(projection.get("away_win_probability")),
            },
            "sims_run": projection.get("simulations"),
            "total_mean": _f(projection.get("projected_final_total")),
            "home_margin": (
                round(home_goals - away_goals, 4)
                if home_goals is not None and away_goals is not None
                else None
            ),
            # THE LIVE SHAPES. Derived from the resumed sim's own scoreline
            # distribution, so totals and spreads price at ANY line instead of
            # only at the one analytic threshold below. Empty on a snapshot
            # written before the producer carried `scoreline_probabilities`,
            # and `{}` reads as "no distribution" everywhere downstream -- so an
            # older lens degrades to the previous behaviour rather than to a
            # wrong number.
            "total_runs_dist": _live_totals,
            "margin_dist": _live_margins,
            # ONE analytic line, WNBA-shaped (`price_analytic_line_market`).
            "analytic_markets": (
                {"totals": {"line": SOCCER_LIVE_TOTALS_LINE, "prob_over": over}}
                if over is not None
                else {}
            ),
            "as_of": game.get("generated_at"),
            # The poller rewrites every tick and never carries a stale
            # projection forward, unlike MLB's lens.
            "carried_forward": False,
            "lane": "soccer_live_state",
            "game_pk": game.get("event_id"),
            "league": game.get("league"),
            "live_score": {"home": game.get("score_home"), "away": game.get("score_away")},
            "clock": game.get("status_display_clock"),
            # The match state the re-sim started from, for the ledger (#824's fields; lane soccer-ledger-match-state).
            # Record only; see `soccer/ledger_match_state.py` for why nothing on the soccer path reads it.
            **ledger_match_state_fields(game, source_root=_match_state_root, iso_date=selected_date,
                                        cache=_pregame_cache),  # {} unless SYNDICATE_SOCCER_LEDGER_MATCH_STATE is on
            "red_cards_applied": {
                "home": bool(projection.get("home_red_card_applied")),
                "away": bool(projection.get("away_red_card_applied")),
            },
        }
    # An ambiguous pair's FIRST match stays in the dict but answers nothing
    # (`_answer_key`), so it is a skip too, not an indexed game.
    skips["skipped_ambiguous"] += len(index.ambiguous)
    diag["games_in_snapshot"] = len(games)
    diag["indexed"] = len(index) - len(index.ambiguous)
    diag.update(skips)
    return index


# Market key the grid uses for soccer shot props. `shots_over_probabilities` is
# a shots distribution and prices this market and no other -- deliberately NOT
# mapped onto `player_shots_on_target`, which is a different statistic with its
# own pregame field.
# Board market -> (probability dict on the live prop row, banked-count field).
# Live now mirrors PREGAME, which prices all three per line. Before this, a
# board pricing three prop markets pre-kickoff silently dropped to one the
# moment a match went in play.
SOCCER_LIVE_PROP_MARKET = "player_shots"
SOCCER_LIVE_PROP_MARKETS: dict[str, tuple[str, str]] = {
    "player_shots": ("shots_over_probabilities", "projected_final_shots"),
    "player_shots_on_target": ("shots_on_target_over_probabilities", "projected_final_shots_on_target"),
    "player_assists": ("assists_over_probabilities", "projected_final_assists"),
    # Anytime goalscorer, keyed (player, "player_goals", 0.5) -- `live_projection_join`
    # maps a line-less `player_goal_scorer_anytime` row onto this key (lane
    # `soccer-live-anytime-scorer`, 2026-10-12).
    "player_goals": ("goals_over_probabilities", "projected_final_goals"),
}

# Lane `soccer-live-scorer-race`: the prop-row field each scorer race publishes (`live_scorer_race`), by market.
SOCCER_LIVE_SCORER_RACE_MARKETS: dict[str, str] = {
    "player_first_goal_scorer": "first_scorer_probability",
    "player_last_goal_scorer": "last_scorer_probability",
}


def soccer_live_prop_index(
    selected_date: str, *, data_root: Any = None
) -> dict[str, Any]:
    """(player, market, line) -> live prop projection, in gate 2's contract.

    Soccer's live re-sim publishes `shots_over_probabilities` -- a real P(over)
    per line from the RESUMED Monte Carlo, keyed by `live_lens._SHOT_LINES`
    (0.5..4.5). That is what MLB's `liveModelProbOver` is, under another name,
    so it maps onto the gate-2 contract without inventing anything.

    THE PRODUCER CAPS AT 12 PLAYERS PER MATCH
    (`poll_soccer_live_state.py`: `sorted(...)[:12]`). Downstream a capped-out
    player is indistinguishable from one the re-sim never projected, so the cap
    is REPORTED rather than inherited silently.
    """
    from syndicate.features.shared.live_projection_join import _norm_name

    index: dict[tuple[str, str, float], dict[str, Any]] = {}
    # `#531`. THE MISS ATTRIBUTION IS OFF FOR SOCCER UNLESS THESE TWO ARE HERE.
    #
    # `live_projection_join._has_attribution` tests for the PRESENCE of
    # `players_seen` and `lines_by_player_market` on this payload
    # (`live_projection_join.py:435`) and, absent them, routes every miss to the
    # `miss_no_market_alias` catch-all while leaving `miss_player` and
    # `miss_line_match` structurally zero. It also makes the diagnostic sample's
    # `player_in_lens` always False and `lens_lines_available` always empty --
    # they read those same two structures.
    #
    # Measured 2026-08-23 16:41-16:49Z: soccer reported `miss_player=0
    # miss_market=620 miss_line_match=0` with all eight sample rows showing
    # `player_in_lens: False, lens_lines_available: []`. Those look like findings
    # and are constants. `miss_market=620` reads as "620 markets we cannot name"
    # and actually means "620 misses we could not attribute" -- which would send
    # the next reader to the alias map for a cause that may be entirely
    # elsewhere.
    #
    # MLB's builder (`live_projection_join.py:400`) has always emitted both,
    # which is why the split works there and was inert here. The fallback branch
    # is correct and deliberate -- it refuses to invent a cause on a legacy
    # payload -- so nothing failed; the counters just stopped meaning anything.
    players_seen: set[str] = set()
    lines_by_player_market: dict[tuple[str, str], set[float]] = {}
    report: dict[str, Any] = {
        "index": index,
        "players_seen": players_seen,
        "lines_by_player_market": lines_by_player_market,
        "games_seen": 0,
        "live_games": 0,
        "rows_seen": 0,
        "rows_indexed": 0,
        "skipped_no_live_projection": 0,
        "skipped_no_key": 0,
        "skipped_player_out": 0,
        "players_at_producer_cap": 0,
        "producer_player_cap": 12,
    }

    for game in soccer_live_games(selected_date, data_root=data_root):
        report["games_seen"] += 1
        # Everything in `games` is in play by the producer's contract.
        report["live_games"] += 1
        props = game.get("live_player_props")
        if not isinstance(props, list):
            continue
        if len(props) >= report["producer_player_cap"]:
            report["players_at_producer_cap"] += 1
        for prop in props:
            if not isinstance(prop, Mapping):
                continue
            player = _norm_name(prop.get("player_name"))
            if not player:
                report["skipped_no_key"] += 1
                continue
            if prop.get("notPricedReason"):
                # An out player the prop sim still gave a remainder (lane live-player-exit-gate).
                players_seen.add(player)
                report["skipped_player_out"] += 1
                continue
            # BEFORE the market loop: presence in the lens is a fact about the
            # PLAYER, and recording it only on a successful index write would
            # make "the re-sim never saw this player" and "it saw them and
            # priced no market" the same observation -- the exact conflation the
            # split exists to undo.
            players_seen.add(player)
            banked_by_market = {
                "player_shots": prop.get("shots_so_far"),
                "player_shots_on_target": prop.get("shots_on_target_so_far"),
                "player_assists": prop.get("assists_so_far"),
                "player_goals": prop.get("goals_so_far"),
            }
            indexed_any = False
            for market, (prob_field, mean_field) in SOCCER_LIVE_PROP_MARKETS.items():
                over = prop.get(prob_field)
                projected = _f(prop.get(mean_field))
                if not isinstance(over, Mapping) or not over:
                    # A market this row does not carry. Not a key failure --
                    # an older snapshot has shots only, and must degrade to
                    # shots rather than to nothing.
                    continue
                if projected is None:
                    # The live projection IS the live-awareness evidence, the
                    # same rule gate 2 applies to MLB.
                    report["skipped_no_live_projection"] += 1
                    continue
                for raw_line, raw_prob in over.items():
                    line = _f(raw_line)
                    prob = _f(raw_prob)
                    report["rows_seen"] += 1
                    if line is None or prob is None:
                        report["skipped_no_key"] += 1
                        continue
                    index[(player, market, line)] = {
                        "live_projection": projected,
                        # Soccer publishes no PREGAME probability on this row,
                        # and `model_prob_over` is the pregame slot. Leaving it
                        # None keeps the live number from being read as one.
                        "model_prob_over": None,
                        "live_prob_over": prob,
                        "actual_so_far": banked_by_market.get(market),
                        "live_edge_hint": None,
                        "side": "over",
                    }
                    lines_by_player_market.setdefault((player, market), set()).add(line)
                    report["rows_indexed"] += 1
                    indexed_any = True
            # FIRST / LAST GOAL SCORER (lane `soccer-live-scorer-race`). Races, not a goal count, so they key under
            # their OWN families at the yes/no 0.5, never under `player_goals`. Present only when the producer's
            # switch was on; a None is a state the race refused to price (first after a goal, last with an
            # unattributed goal), so it is not indexed.
            for market, prob_field in SOCCER_LIVE_SCORER_RACE_MARKETS.items():
                prob = _f(prop.get(prob_field)) if prob_field in prop else None
                if prob is None:
                    continue
                report["rows_seen"] += 1
                index[(player, market, 0.5)] = {
                    "live_projection": prob,
                    "model_prob_over": None,
                    "live_prob_over": prob,
                    "actual_so_far": None,
                    "live_edge_hint": None,
                    "side": "over",
                }
                lines_by_player_market.setdefault((player, market), set()).add(0.5)
                report["rows_indexed"] += 1
                indexed_any = True
            if not indexed_any:
                report["skipped_no_key"] += 1
    return report
