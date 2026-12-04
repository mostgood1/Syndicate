"""Per-event QUARTER/HALF odds capture, shared by every football fetcher.

WHY THIS EXISTS, and why it is one module rather than a copy per sport.

    Measured 2026-09-05 on production `ncaaf_source/tracking/book_quotes`:
    **153,723 of 153,723 rows carried `segment == "full"`** across 61 events and
    25+ books. NCAAF has never captured a single half or quarter price.

The two masks over the same defect:

  * **NCAAF never asks.** `fetch_ncaaf_oddsapi_game_lines.py` requests
    `full_game_market_keys(("h2h","spreads","totals"))` and nothing else.
  * **NFL asks in a `market_map` that only ever TAGS.**
    `_nfl_segment_market_map()` in `fetch_nfl_team_odds_local.py` builds all 36
    segment keys and its docstring claims they are used *"both to REQUEST the
    keys and to TAG the returned quotes so the two cannot drift"*. They are not.
    `main()` calls `fetch_odds(api_key=..., region=...)` and never passes
    `markets=`, so the literal default `"h2h,spreads,totals"` goes out. The map
    reaches `quote_rows_from_oddsapi_events` only, where a key that never
    arrived can never be tagged. **Dead code that reads as alive, with a
    docstring asserting the opposite of the behaviour.**

THE BULK ENDPOINT DOES NOT SERVE THESE MARKETS. This is not a guess and it is
not new: `fetch_soccer_oddsapi_odds_local.py:199-222` records the live failure
verbatim -- merging segment keys into `markets=` on `/sports/{key}/odds`
returned `HTTP 422 INVALID_MARKET` for every league and every call, killing all
soccer capture for nine days in August. `fetch_ncaaf_oddsapi_props_local.py:294`
records the same thing for NCAAF props. So copying NFL's pattern would ship
nothing; the request has to move to `/sports/{key}/events/{id}/odds`.

**AND THE PER-EVENT ROUTE DEMONSTRABLY WORKS FOR FOOTBALL.** The one football
fetcher that ever used it -- `fetch_nfl_preseason_odds.py`, per-event, 36
segment keys -- captured, on production NFL shards:

    2026-08-23   14,502 rows   6,603 NONFULL (45.53%)   10 books   4 events
                 h1 1,281 | h2 2,721 | q1 290 | q2 522 | q3 1,201 | q4 588
    2026-08-16    6,681 rows   1,340 NONFULL (20.06%)    5 books   2 events

That is the falsification test for this whole design, and it came back
negative: the books price football halves and quarters, richly, and the
per-event route delivers them.

---

BILLING, which is what shapes every default here.

OddsAPI bills a per-event odds call at **markets x regions**. The repo already
encodes the consequence and it is easy to get wrong:
`shared/odds_regions.py` exists precisely to keep the widened
`SYNDICATE_LIVE_ODDS_GAME_LINE_REGIONS` (`eu,us_ex`) on the CHEAP side of the
split -- *"the one costing ~1M rather than ~30K"*. MLB obeys this: its bulk
slate call is widened, and `_fetch_live_event_odds` is handed the RAW `regions`
(`fetch_mlb_oddsapi_local.py:1302`), i.e. `us` alone.

**So this module takes its regions from its OWN key and defaults to `us`.** It
deliberately does NOT call `game_line_regions()`. Reading the shared knob here
would silently triple the bill of the most expensive call on the platform,
which is the exact mistake `odds_regions.py` was written to prevent.

Cost of the shipped NCAAF default, measured inputs throughout:

    unit          3 markets (h2h/spreads/totals, NO alternates) x 1 region
                  = 3 credits per event per sweep
    concurrency   NCAAF kickoffs are CLUSTERED, so the live tier is priced by
                  peak concurrency, not slate size. Production
                  `/ncaaf/api/cards`, US-slate 2026-09-05 (42 kickoffs):
                      in_play (3h30)  PEAK 14   mean 10.49
                      h1_live (1h45)  PEAK 12   mean  5.99
                  A blanket "every event every 2 min" would be 42 x 3 x 30 =
                  3,780 credits/hr; scoping to the h1 window is 5.99 x 3 x 24 =
                  ~431 credits/hr. **A 8.8x reduction at the mean, and it is
                  the scoping that buys it, not the market count.**

WHY THE LIVE WINDOW IS 1h45 AND NOT "WHILE THE GAME IS ON". A first-half line
only exists between kickoff and halftime -- after that the market is settled and
delisted, and every further call buys nothing. Scoping the h1 tier to the h1
market's own life is therefore not a compromise on coverage; a longer window is
strictly wasted credits. The window is a knob so a quarters tier (which does
live the whole game) can widen it without a code change.

ALTERNATES ARE EXCLUDED, on purpose. They were ~60% of the NFL preseason
segment rows above (`h2/spreads_alt` 1,058 of 6,603 on 08-23), they triple the
per-call bill, and `period_lines.py:92-100` filters them straight back out.

---

DEFAULT OFF, and stating that plainly because `CLAUDE.md` requires it:
**absent means OFF here.** `segment_markets_for()` returns `{}` when
`SYNDICATE_<SPORT>_SEGMENT_MARKETS` is unset, so deploying this module changes
no behaviour and spends no credit until someone sets the key. That is
deliberate: a segment quote becomes a board row, and a board row can become a
stakeable order, and the settlement key had no segment dimension until
`bet_status.segment_refusal` -- a segment order inherited the WHOLE-GAME actual.
Capture must not outrun grading.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Sequence

from syndicate.features.shared.market_segments import segment_market_keys

#: The bases requested per segment. NOT `alternate_*` -- see the module
#: docstring for the measurement that settles it.
DEFAULT_BASES: tuple[str, ...] = ("h2h", "spreads", "totals")
#: Per-sport bases, used only when `SYNDICATE_<SPORT>_SEGMENT_BASES` is unset. NHL adds the 3-way period
#: moneyline: a period ends level far more often than a game does, so a period's 2-way h2h prices a different
#: bet (push / tie rules) than the 3-way one (lane `nhl-period-lines`, user "Approved on all" 2026-12-04).
DEFAULT_BASES_BY_SPORT: dict[str, tuple[str, ...]] = {"nhl": ("h2h", "h2h_3_way", "spreads", "totals")}

#: `kickoff - now <= this` puts an event in the pregame tier. 6h.
DEFAULT_PREGAME_WINDOW_SECONDS = 6 * 3600

#: `now - kickoff <= this` keeps an event in the live tier. 1h45 -- the life of
#: a first-half market, not the life of the game.
DEFAULT_LIVE_WINDOW_SECONDS = 105 * 60

#: PER-SPORT CODE DEFAULTS, used only when the sport's env key is unset (user 2026-10-22, NFL option E: "go with E and
#: deploy" -- every segment, the pregame tier every 30 min, the live tier for the whole game; the live tier was then
#: gated to 10 min by `DEFAULT_LIVE_INTERVAL_SECONDS`, and is every run again since 2026-11-17, todo #823). Code, not
#: env, so it ships with a fast-forward: the local fleet
#: derives role env only at `up`. Estimated from week 7's real pull times and kickoffs (14 games): ~8k credits a week
#: with both gates (upper bound: every requested market billed). `SYNDICATE_NFL_SEGMENT_MARKETS=off` turns NFL off.
#: Every other sport keeps "absent means OFF".
DEFAULT_SEGMENT_MARKETS: dict[str, str] = {"nfl": "all"}
#: 3h30: a quarter / second-half market lives the whole game, not the first half's 1h45.
#: NHL 2h45: three periods plus two intermissions, so a P3 line lives to the horn.
DEFAULT_LIVE_WINDOW_BY_SPORT: dict[str, int] = {"nfl": 210 * 60, "nhl": 165 * 60}
#: Pregame quarter / half lines move slowly; the bulk of the bill was re-buying them every 2-3 minutes for 6 hours.
#: NHL the same (lane `nhl-period-lines`): 12 period markets x ~12 games x one pull per 30 min over the 6 h
#: pregame window is ~1,700 credits a night, inside the 1,500-3,000 the user approved for capture. NHL is still
#: OFF until `SYNDICATE_NHL_SEGMENT_MARKETS` is set: it is not in `DEFAULT_SEGMENT_MARKETS`.
DEFAULT_PREGAME_INTERVAL_BY_SPORT: dict[str, int] = {"nfl": 1800, "nhl": 1800}
_OFF_VALUES = frozenset({"off", "none", "0", "false", "no"})

#: A circuit breaker, not a tuning knob. The cost of this tier is linear in
#: events and the slate is supplied by a vendor; a bad slate response must not
#: be able to spend an unbounded number of credits. Trips loudly.
DEFAULT_MAX_EVENTS = 40


def _env_get(name: str, env: Mapping[str, str] | None = None) -> str:
    source = os.environ if env is None else env
    return str(source.get(name) or "").strip()


def _env_int(name: str, default: int, env: Mapping[str, str] | None = None) -> int:
    raw = _env_get(name, env)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value >= 0 else default


def env_prefix(sport: str) -> str:
    return f"SYNDICATE_{str(sport or '').strip().upper()}_SEGMENT"


def configured_segments(sport: str, *, env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Which segments this sport is configured to capture. **Empty = OFF.**

    `SYNDICATE_NCAAF_SEGMENT_MARKETS`:
        unset / ""   -> ()            capture disabled, no call, no credit
        "h1"         -> ("h1",)
        "h1,h2"      -> ("h1", "h2")
        "all"        -> every segment the sport declares in `SPORT_SEGMENTS`

    An unknown token is DROPPED rather than guessed, matching
    `market_segments.segment_market_keys`, and dropping every token leaves the
    tier off rather than falling back to something expensive.
    """
    raw = _env_get(f"{env_prefix(sport)}_MARKETS", env).lower()
    if not raw:
        raw = DEFAULT_SEGMENT_MARKETS.get(str(sport or "").strip().lower(), "")
    if not raw or raw in _OFF_VALUES:
        return ()
    declared = tuple(
        seg for seg, _ in
        {spec[0]: None for spec in segment_market_keys(sport).values()}.items()
    )
    if raw == "all":
        return declared
    wanted = [token.strip() for token in raw.split(",") if token.strip()]
    return tuple(token for token in wanted if token in declared)


def segment_markets_for(sport: str, *, env: Mapping[str, str] | None = None) -> dict[str, tuple[str, str]]:
    """market key -> (segment, canonical market) for the configured segments.

    Returns `{}` when disabled. Built from the SHARED vocabulary
    (`market_segments`), never a local literal list -- `learnings.md`
    2026-08-23 makes a module holding its own market names FORBIDDEN, because
    it will drift from `market_keys` silently.
    """
    segments = configured_segments(sport, env=env)
    if not segments:
        return {}
    bases = _env_get(f"{env_prefix(sport)}_BASES", env)
    default_bases = DEFAULT_BASES_BY_SPORT.get(str(sport or "").strip().lower(), DEFAULT_BASES)
    base_tuple = tuple(b.strip() for b in bases.split(",") if b.strip()) if bases else default_bases
    return segment_market_keys(sport, segments=segments, bases=base_tuple)


def segment_regions(sport: str, *, env: Mapping[str, str] | None = None) -> str:
    """Regions for the PER-EVENT call. Defaults to `us`, and is deliberately
    NOT `game_line_regions()`.

    See the module docstring: the shared game-line knob widens to `eu,us_ex`,
    and applying it here would multiply the bill of the most expensive call on
    the platform by 3 with no line of code saying so.
    """
    return _env_get(f"{env_prefix(sport)}_REGIONS", env) or "us"


def _parse_commence(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def events_in_window(
    events: Sequence[Mapping[str, Any]],
    *,
    sport: str,
    now: datetime | None = None,
    env: Mapping[str, str] | None = None,
    include_pregame: bool = True,
    include_live: bool = True,
) -> tuple[list[Mapping[str, Any]], dict[str, Any]]:
    """The events worth a per-event segment call right now, plus the counters.

    `include_pregame=False` drops the pregame tier and counts it as
    `pregame_deferred` (the tier's own cadence is not due -- see
    `pregame_interval_seconds`); `include_live=False` does the same for the
    live tier (`live_deferred`, `live_interval_seconds`).

    An event is in scope when it sits inside EITHER tier:

        pregame :  0 <= (kickoff - now) <= pregame_window
        live    :  0 <  (now - kickoff) <= live_window

    Both counters are returned separately because they are priced differently
    and the report has to be able to say which tier spent the credits.

    An event with no parsable `commence_time` is EXCLUDED and counted. It
    cannot be placed in either tier, and including it would mean paying for a
    call whose scoping is unknown -- `learnings.md`: an unknown must not
    default to the permissive branch.
    """
    moment = now or datetime.now(tz=timezone.utc)
    pregame_window = _env_int(f"{env_prefix(sport)}_PREGAME_WINDOW_SECONDS", DEFAULT_PREGAME_WINDOW_SECONDS, env)
    live_window = _env_int(f"{env_prefix(sport)}_LIVE_WINDOW_SECONDS",
                           DEFAULT_LIVE_WINDOW_BY_SPORT.get(str(sport or "").strip().lower(), DEFAULT_LIVE_WINDOW_SECONDS), env)
    max_events = _env_int(f"{env_prefix(sport)}_MAX_EVENTS", DEFAULT_MAX_EVENTS, env)

    scoped: list[tuple[float, Mapping[str, Any], str]] = []
    stats = {
        "considered": len(events),
        "pregame": 0,
        "live": 0,
        "out_of_window": 0,
        "no_commence_time": 0,
        "capped": 0,
        "pregame_deferred": 0,
        "live_deferred": 0,
        "pregame_window_seconds": pregame_window,
        "live_window_seconds": live_window,
        "max_events": max_events,
    }
    for event in events:
        kickoff = _parse_commence(event.get("commence_time"))
        if kickoff is None:
            stats["no_commence_time"] += 1
            continue
        until = (kickoff - moment).total_seconds()
        if 0 <= until <= pregame_window:
            tier = "pregame"
        elif -live_window <= until < 0:
            tier = "live"
        else:
            stats["out_of_window"] += 1
            continue
        stats[tier] += 1
        if tier == "pregame" and not include_pregame:
            stats["pregame_deferred"] += 1
            continue
        if tier == "live" and not include_live:
            stats["live_deferred"] += 1
            continue
        # Sorted by |until| so that if the cap trips, the events kept are the
        # ones closest to kickoff -- the ones whose prices are moving.
        scoped.append((abs(until), event, tier))

    scoped.sort(key=lambda item: item[0])
    if len(scoped) > max_events:
        stats["capped"] = len(scoped) - max_events
        scoped = scoped[:max_events]
    return [event for _, event, _ in scoped], stats


def pregame_interval_seconds(sport: str, *, env: Mapping[str, str] | None = None) -> int:
    """How often the PREGAME tier is fetched, in seconds. 0 (the default) = every run.

    THE CREDIT CAP for a faster in-play cadence (lane `live-inplay-board-cadence`,
    measured 2026-09-19): an NCAAF run with every interval cost ~2,100 credits
    (MEASURED, quota by_sport delta over one run), across up to 80 events x 36
    segment markets. At most ~16 games were in play at once (the grid's live
    index), so most of that is the pregame tier -- INFERRED, no log line splits
    it; `SEGMENT_PLAN`'s `pregame=`/`live=` counts are what will. A pregame
    interval line moves slowly, so fetching that tier on its own slower cadence
    is what lets the in-play tier run every ~150 s at about today's spend.
    """
    default = DEFAULT_PREGAME_INTERVAL_BY_SPORT.get(str(sport or "").strip().lower(), 0)
    return _env_int(f"{env_prefix(sport)}_PREGAME_INTERVAL_SECONDS", default, env)


#: Per-sport default for `live_interval_seconds`. NCAAF by user decision
#: 2026-10-03 (lane `ncaaf-props-credit-cut`): "set live segments to 10 minutes";
#: NFL the same day, before its Sunday window (lane `nfl-live-segment-interval`,
#: "yes, do #1 for NFL") -- same fleet shape: MARKETS=all, 3h30 live window, lines
#: autorun every 150 s. NCAAF measured 12,664 -> 2,761 credits/h on this change.
#: A CODE default, not env, so it ships with a fast-forward rather than a fleet
#: restart; `SYNDICATE_<SPORT>_SEGMENT_LIVE_INTERVAL_SECONDS` still overrides it.
#:
#: NFL BACK TO EVERY RUN (user 2026-11-17, "A: every lines run"; todo #823, lane
#: `nfl-live-segment-every-run`). The 600 s gate collided with the in-play overlay,
#: which keeps only rows seen within 300 s (`book_grid_artifact.
#: inplay_overlay_max_price_age_seconds`) and is REPLACED by every build. Measured on
#: MNF 2026-11-16 (`findings_2026-11-17_nfl_rail_segment_cadence.md`): quarter/half
#: lines were captured 610-660 s apart, 67 of 136 NFL overlay builds and 52% of the
#: game's minutes had no fresh quarter/half row, and those builds made 0-6 game cards
#: instead of 13-30, so the Games Rail lost NFL game lines about half the time.
#: Cost, estimated: 6 segments x 3 bases = 18 markets per live event per call, ~30
#: NFL lines runs an hour in play -> ~+430 credits per live game-hour over the gate
#: (upper bound: every requested market billed). `..._LIVE_INTERVAL_SECONDS=600`
#: restores the gate. NCAAF keeps 600 s: not measured there yet.
#: NHL 600 s (lane `nhl-period-lines`): the approved budget covered the pregame tier; a 10-minute live tier
#: is ~16 pulls x 12 markets per live game (~190 credits a game, estimate, every market billed). Set
#: `SYNDICATE_NHL_SEGMENT_LIVE_WINDOW_SECONDS=0` for pregame-only capture.
DEFAULT_LIVE_INTERVAL_SECONDS: dict[str, int] = {"ncaaf": 600, "nhl": 600}


def live_interval_seconds(sport: str, *, env: Mapping[str, str] | None = None) -> int:
    """How often the LIVE tier is fetched, in seconds. 0 = every run.

    MEASURED 2026-10-03 on the fleet: with `SYNDICATE_NCAAF_SEGMENT_MARKETS=all`
    (36 markets), a 3h45 live window and the NCAAF lines autorun every 150 s, the
    live tier re-bought every quarter/half line of every game in progress every
    2.5 minutes -- the `segment` family was 670 of NCAAF's 865 credits in a
    10-minute window (~4,000/h). Full-game lines are NOT behind this gate: they
    come from the bulk call and keep the autorun's cadence; only segment lines
    are refreshed on this slower clock, so in-play quarter/half prices are up to
    this old. Anything above the in-play overlay's 300 s row limit takes those rows
    off the overlay for part of every cycle (NFL, todo #823: now 0 = every run).
    """
    default = DEFAULT_LIVE_INTERVAL_SECONDS.get(str(sport or "").strip().lower(), 0)
    return _env_int(f"{env_prefix(sport)}_LIVE_INTERVAL_SECONDS", default, env)


def live_state_path(sport: str) -> Any:
    """When this sport's live tier was last fetched (same reason as the pregame file)."""
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / f"{str(sport or '').strip().lower()}_source" / "tracking" / "segment_live_fetch.json"


def pregame_state_path(sport: str) -> Any:
    """When this sport's pregame tier was last fetched: a disk file, because every
    fetch runs in its own subprocess."""
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root() / f"{str(sport or '').strip().lower()}_source" / "tracking" / "segment_pregame_fetch.json"


def _read_pregame_epoch(path: Any) -> float:
    import json

    try:
        with open(path, "r", encoding="utf-8") as handle:
            return float((json.load(handle) or {}).get("epoch") or 0.0)
    except Exception:  # noqa: BLE001 -- unreadable means "never fetched": fetch it
        return 0.0


def _write_pregame_epoch(path: Any, epoch: float) -> None:
    import json

    try:
        os.makedirs(os.path.dirname(str(path)), exist_ok=True)
        tmp = f"{path}.tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump({"epoch": epoch}, handle)
        os.replace(tmp, str(path))
    except Exception as exc:  # noqa: BLE001 -- a lost stamp costs one extra pregame fetch
        print(f"[segment_odds_fetch] PREGAME_STAMP_WRITE_FAILED {type(exc).__name__}: {exc}", flush=True)


def estimated_credits(n_events: int, n_markets: int, regions: str) -> int:
    """OddsAPI bills a per-event odds call at markets x regions.

    Reported BEFORE the calls go out so a misconfiguration is visible in the
    log as a number rather than as a quota reading three hours later.
    """
    region_count = len([r for r in str(regions or "").split(",") if r.strip()]) or 1
    return int(n_events) * int(n_markets) * region_count


def fetch_event_segments(
    *,
    api_key: str,
    sport: str,
    sport_key: str,
    base_url: str,
    events: Sequence[Mapping[str, Any]],
    session: Any = None,
    now: datetime | None = None,
    env: Mapping[str, str] | None = None,
    timeout: int = 20,
    log_prefix: str | None = None,
    pregame_state: Any = None,
    live_state: Any = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Per-event segment odds for the in-window events. Never raises.

    Returns `(payloads, stats)`. `payloads` is the same
    list-of-events-carrying-bookmakers shape the bulk endpoint returns, so a
    caller hands it straight to `quote_rows_from_oddsapi_events` with the
    segment market map -- no second parser.

    A per-event failure is per-event: one 422 or timeout must not cost the
    other events on the slate, which is how
    `fetch_nfl_preseason_odds.py:336-341` already handles it.
    """
    import requests

    prefix = log_prefix or f"[{sport}_odds]"
    market_map = segment_markets_for(sport, env=env)
    stats: dict[str, Any] = {
        "enabled": bool(market_map),
        "segments": list(configured_segments(sport, env=env)),
        "markets": len(market_map),
        "requested_events": 0,
        "ok_events": 0,
        "failed_events": 0,
        "estimated_credits": 0,
    }
    if not market_map:
        # Absent means OFF, and it says so rather than returning a silent [].
        print(f"{prefix} SEGMENT_CAPTURE disabled ({env_prefix(sport)}_MARKETS unset)", flush=True)
        return [], stats

    moment = now or datetime.now(tz=timezone.utc)
    pregame_every = pregame_interval_seconds(sport, env=env)
    state_path = None
    include_pregame = True
    if pregame_every > 0:
        state_path = pregame_state if pregame_state is not None else pregame_state_path(sport)
        last_pregame = _read_pregame_epoch(state_path)
        include_pregame = last_pregame <= 0.0 or (moment.timestamp() - last_pregame) >= pregame_every
    live_every = live_interval_seconds(sport, env=env)
    live_path = None
    include_live = True
    if live_every > 0:
        if live_state is not None:
            live_path = live_state
        elif pregame_state is not None:
            # A caller that relocated the pregame stamp relocates this one with it.
            live_path = os.path.join(os.path.dirname(str(pregame_state)), "segment_live_fetch.json")
        else:
            live_path = live_state_path(sport)
        last_live = _read_pregame_epoch(live_path)
        include_live = last_live <= 0.0 or (moment.timestamp() - last_live) >= live_every
    scoped, window_stats = events_in_window(
        events, sport=sport, now=moment, env=env, include_pregame=include_pregame, include_live=include_live
    )
    stats.update(window_stats)
    stats["pregame_interval_seconds"] = pregame_every
    stats["pregame_included"] = include_pregame
    stats["live_interval_seconds"] = live_every
    stats["live_included"] = include_live
    regions = segment_regions(sport, env=env)
    markets_csv = ",".join(sorted(market_map.keys()))
    stats["requested_events"] = len(scoped)
    stats["regions"] = regions
    stats["estimated_credits"] = estimated_credits(len(scoped), len(market_map), regions)

    print(
        f"{prefix} SEGMENT_PLAN segments={','.join(stats['segments'])} "
        f"markets={len(market_map)} regions={regions} considered={window_stats['considered']} "
        f"pregame={window_stats['pregame']} live={window_stats['live']} "
        f"out_of_window={window_stats['out_of_window']} no_commence={window_stats['no_commence_time']} "
        f"capped={window_stats['capped']} pregame_every_s={pregame_every} "
        f"pregame_deferred={window_stats['pregame_deferred']} live_every_s={live_every} "
        f"live_deferred={window_stats['live_deferred']} events={len(scoped)} "
        f"est_credits={stats['estimated_credits']}",
        flush=True,
    )
    if not scoped:
        return [], stats

    from syndicate.features.shared.oddsapi_quota import record_oddsapi_quota

    http = session or requests
    payloads: list[dict[str, Any]] = []
    for event in scoped:
        event_id = str(event.get("id") or "").strip()
        if not event_id:
            stats["failed_events"] += 1
            continue
        try:
            response = http.get(
                f"{str(base_url).rstrip('/')}/sports/{sport_key}/events/{event_id}/odds",
                params={
                    "apiKey": api_key,
                    "regions": regions,
                    "markets": markets_csv,
                    "oddsFormat": "american",
                },
                timeout=timeout,
            )
            # Recorded BEFORE the status check: a 4xx still carries the quota
            # headers, and an unattributed spend is how an unreadable cost
            # model is born. `response.url` so the recorder sees the markets
            # that actually went out; it redacts apiKey itself.
            record_oddsapi_quota(response.headers, sport=sport, endpoint=response.url)
            if getattr(response, "status_code", 200) >= 400:
                stats["failed_events"] += 1
                stats.setdefault("last_error", f"HTTP {response.status_code}: {str(response.text)[:200]}")
                continue
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            stats["failed_events"] += 1
            stats.setdefault("last_error", f"{type(exc).__name__}: {exc}")
            continue
        if isinstance(payload, dict) and payload.get("id"):
            payloads.append(payload)
            stats["ok_events"] += 1
        else:
            stats["failed_events"] += 1

    if state_path is not None and include_pregame and stats["ok_events"] > 0:
        _write_pregame_epoch(state_path, moment.timestamp())
    # Stamped only when a live-tier event was actually fetched, so a run whose
    # live tier was empty never pushes the next live fetch 10 minutes out.
    if live_path is not None and include_live and window_stats.get("live", 0) > 0 and stats["ok_events"] > 0:
        _write_pregame_epoch(live_path, moment.timestamp())
    print(
        f"{prefix} SEGMENT_FETCH ok={stats['ok_events']} failed={stats['failed_events']} "
        f"of={len(scoped)} est_credits={stats['estimated_credits']}"
        + (f" last_error={stats['last_error']!r}" if stats.get("last_error") else ""),
        flush=True,
    )
    return payloads, stats


def merged_market_map(
    full_map: Mapping[str, tuple[str, str]],
    sport: str,
    *,
    env: Mapping[str, str] | None = None,
) -> dict[str, tuple[str, str]]:
    """Full-game keys plus the configured segment keys, for ONE tagging pass.

    `quote_rows_from_oddsapi_events` DROPS any market key absent from the map,
    so the union is what lets a caller concatenate bulk payloads and per-event
    payloads and run a single pass over both. `_KEY_FIELDS` in
    `odds_book_quotes` carries `segment`, so a full-game row and an `h1` row on
    the same event/book/market are distinct keys and neither displaces the
    other.
    """
    return {**dict(full_map), **segment_markets_for(sport, env=env)}
