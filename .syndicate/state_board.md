# state — board

Split out of `state.md` by `scripts/split_state.py`. Bodies are verbatim.
The INDEX of every subject, across every part, is in `state.md`; the
one-subject-one-section rule is global and spans these files.
Same rules as state.md: when a fact changes, EDIT THE LINE.

## [board-freshness] BOARD FRESHNESS AND STALENESS

- **FAR-DATED SOCCER BUILDS COST THE BOARD LITTLE, AND `nice` CANNOT BUY IT BACK** `[verified on the fleet 2026-11-18 7:16-7:55 PM CST, lane board-build-priority, todo #849 CLOSED]`:
  - refresh-worker's soccer weekly autorun units (one league-date each, 387 of 391 dated today+2 or later) cost the evening board ~6 s per build and ~19 s of a 371 s mean publication gap;
  - the extra is board CPU-seconds, not waiting: run-delay share 0.005-0.007 with or without a unit, on 12 vCPUs;
  - each co-running busy core costs ~13% [+5.6, +20.2] of a board build, whatever its nice value;
  - findings `.syndicate/findings_2026-11-18_board_build_priority.md`.
- **STALENESS IS NOW JUDGED AGAINST THE BOOK'S OWN CAPTURE, NOT THE MARKET'S FRESHEST BOOK** `[verified on the fleet 2026-10-16 23:34Z, 7d4cce94, lane book-grid-own-capture-staleness]`. A cell is stale only when (a) it is > 15 min older than that book's freshest quote on the same event (the book stopped quoting the line) or (b) the book's freshest quote on the event is > 2 h behind the event's freshest (pregame; 10 min once started, read off the LATEST start time on the line). The 10-06 rule (15 min behind the market's most recently SEEN book) collapsed `books_quoting` to the last-captured venue: Martinez K 2.5 read 1 of 10 books (Kalshi polled every few minutes vs hourly MLB sportsbook props) -> now **9 of 10**; MLB sides with 1 fresh book while >= 2 quote **59/484 -> 7/483**. NFL 405/2,411 still read that way and are CORRECT (369 = moved lines, 36 = pulled Anytime TDs). `SYNDICATE_BOOK_GRID_STALE_BASIS=market_seen` restores the old rule. **Board: no suggested pick when the fair rests on one venue** (`single_book_fair`): 0 such picks on any date at 23:35Z (was 19-23 of ~66). Findings: `findings_2026-10-16_one_book_staleness.md`.
**THE BOARD HAS TWO INDEPENDENT CAUSES, and fixing one is not enough.**

- **Cause 1 — refusal rate.** 96.7% of board cycles were refused before any work:
  146 `MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint` against 5 completed
  builds. **The guard doing the refusing protects a stage Layer 2 never runs**
  (`_MIN_SAFE_MEMORY_HEADROOM_BYTES`, sized for `build_intelligence_overview`).
  Production's own proof they are independent: on 3 of 5 builds
  `CANDIDATE_POOL_READY count=0` while `LAYER2_SHORTLIST` returned `rows=256` on
  the SAME cycle. `[measured 08-14 14:39Z]`
- **`#387`'s Layer 2 fix is CLOSED-VERIFIED on a full 3h clean window** —
  37 refreshes = 11.9/hour vs 1.7 baseline, longest gap 11.8 min vs 104.7,
  96 `MEMORY_GUARD_ABORT` (so not a boot-confounded quiet period),
  `LAYER2_GUARD_SKIP` 0, zero OOM. All five criteria met. Residual confound
  stated: abort rate 30.8/h vs 48.7/h baseline. `[measured 08-14 19:24Z]`
- **Cause 2 — THE QUOTE INPUT IS NOT MOVING *IN THE PREGAME REGIME ONLY*.** A
  shortlist rebuilt every 5 minutes off a 2-hour-old quote shard is a board that
  LOOKS fresh and is not — **strictly worse than one that is visibly stale,
  because nothing on it says so.** `[measured 08-14 15:1xZ]` **SCOPED 08-15
  02:5xZ: this holds for the empty-slate pregame regime. During a live slate the
  quote input moves every ~1 min and the BOARD REBUILD becomes the binding
  constraint instead — the arrow reverses.** See ODDS CADENCE.
- **QUOTE CHANGE → SERVED UI, END TO END, MEASURED. `[measured 08-15
  02:38–02:58Z, live MLB slate]`** Method:
  `end_to_end = row age_seconds + (server_time − generated_at)`, validated
  against an absolute book timestamp to a 22 s residual — which is what proves
  `age_seconds` is stamped at BUILD time, not at serve time.
  - **Layer 1** (`/api/board/book-grid?sport=mlb`), 15 samples at 60 s over 4
    builds: **min 143 s / p50 451 s / max 698 s** = **2.4 / 7.5 / 11.6 min**.
    Build gaps 10.8 / 5.1 / 4.2 min. Network is not a term (client−server −0.3
    to −0.7 s). **The floor is the board rebuild interval, not the 60 s fetch —
    capture is 6–10× faster than the board can consume it.**
  - **Layer 2** (`/api/board/layer2-shortlist`, which carries its own
    `written_at`): `written_at` **01:53:44Z unchanged for 64+ min**; end-to-end
    3660 → 4022 s (**61 → 67 min**), monotonic, **no rebuild observed**, so this
    is a LOWER BOUND, not a sawtooth. **CONFOUNDED — do not use as a baseline:**
    refresh-worker took three deploys in the preceding 31 min (`ae7318a2`,
    `934b3b81`, `548ded38`, all `#435`). `LAYER2_FAST_REFRESH` since 01:30Z =
    **0** and `MEMORY_GUARD_ABORT` = **0**, so it is NOT the known guard
    refusal — it simply was not running; worker alive and healthy at 02:51Z.
  - **Still unmeasured: a pregame-window end-to-end, and a deploy-free Layer 2
    window.** Both numbers above are live-slate, one sport.
    Full read: `.syndicate/tier5_quote_to_ui_2026-08-14.md`.
- **Layer 1 is NOT dark. `[re-measured 2026-08-16 16:26–16:37Z, lane
  `layer1-board-coverage`]`** The earlier "`count=0` on ~3 of 5 builds" reading
  did NOT reproduce: **4 distinct consecutive MLB builds, all non-zero**, and
  WNBA and soccer non-zero on every one. Same-instant sweep at 16:19:52Z —
  mlb 2,843 rows / 1,941 projected (68.3%), soccer 6,453 / 1,704 (26.4%),
  wnba 872 / 305 (35.0%); nba/nhl/ncaab correctly `no_precomputed_grid_artifact`.
  **Projection coverage does move build to build** (mlb 2,107 → 1,935 projected
  across 16:33:49 → 16:35:06 with `rows` flat at 3,006), so an availability
  claim needs the build stamp, not one read. Program Tier 4.
- **The candidate-pool path serves NEITHER board** and is the real deletion
  candidate. Layer 1 and Layer 2 are **siblings off the shared grid**, not
  sequential — which is the mechanism by which L1 can fail without L2 noticing.

---

## [board-intelligence-engine] BOARD / INTELLIGENCE ENGINE — structural facts, archived — **ARCHIVED 2026-08-19 to `state_archive_2026-08-19.md`, verbatim.**

## [locked-cards-retuned-no-autorun] `locked_cards_retuned` HAS NO AUTOMATIC TRIGGER, ANYWHERE `[measured 2026-08-18]`

- The only builder, `build_season_betting_cards_manifest.py`, is invoked two
  ways and **neither runs on Render**: the routine season-wide path only
  exists inside `daily_update.py` (GHA-only, `scripts/daily_update.ps1`,
  Render never calls it); the single-date backfill inside
  `run_refresh_worker.py` is manually env-var-gated
  (`MLB_BETTING_DAY_BACKFILL_DATE`).
- **The GHA cron itself defaults to backup-only**, not the full pipeline —
  `run_full_pipeline` defaults `false`; its own text calls the full-pipeline
  path a "manual fallback for backfills/recovery."
- Consequence, measured: the pregame odds freeze (`#265`/`#440` Phase 7) is
  fixed and improving (1→11→15 games captured, 08-16→08-18), but
  `season_betting_day_2026_08_17.json` still has exactly 2 games / `ml=1`,
  because nothing ever rebuilds it against the improved freeze. Full trace:
  `docs/ai_context/todo.md` under `#265`.
- **NOT FIXED.** Next step if picked up: decide whether to add a routine,
  feature-flagged autorun (generalizing the existing single-date backfill) or
  fix the GHA default — either is a real, scoped change, neither attempted.

## [board-overview-skipped-for-memory] — VERIFIED 2026-08-27, refresh-worker `277062cd`

**The 8-sport overview was skipped ENTIRELY on every board build in steady
state.** 13:50-14:52Z: 18 consecutive `BOARD_OVERVIEW_READY sports=0`, both
dates. Each preceded by `OVERVIEW_STOPPED_FOR_MEMORY next_sport=mlb
floor=expensive floor_mb=3000 sports_done=0 sports_total=8`.

**`BUILD_SPAN_EXIT stage=build_intelligence_overview elapsed_s=0.0` DOES NOT
MEAN FAST.** It means the guard refused at sport 0 and the loop `break`ed. Read
it together with the `sports=` count or it inverts the diagnosis — a skipped
build looks like a cheap one.

**The expensive floor is unreachable at rest.** headroom = `max - anon`
(4096 - 1297 = 2799, confirmed against the emitted snapshot). Steady-state anon
is 1300-1550MB, so headroom is 2550-2800MB and never reaches the 3000MB floor.
Only 5 of ~40 iterations over 3h08m produced `sports=8`.

**Board cycle period** (`CALLING_COMPUTE` -> `RETURNED_FROM_COMPUTE`):
**~214s** when the overview is skipped, **674-783s** when it runs. Layer 2 is
NOT the cost — `LAYER2_SHORTLIST` publishes every iteration regardless (rows
1323-1330 today) and its tail runs in ~1s. The 460s is
`build_intelligence_overview` (305-366s) + `candidate_collection_with_fallback`
(155-176s).

FIX `6421bf7f` (`break` -> `continue`, plus today+1 throttle default 300 ->
1800s) IS ON MAIN AND **NOT DEPLOYED** — refresh-worker live on `600a753a`.
Production effect is UNOBSERVED. Lane `board-cycle-overview-throughput`.

## [board-overview-fix-verified] — VERIFIED 2026-08-27, refresh-worker

**A memory refusal now skips MLB alone instead of discarding all eight sports.**
`6421bf7f`, live since `b8163ef0` 17:02:59Z, still in on `fb9261b8`. Four paired
readings 18:01-18:58Z: guard fires `OVERVIEW_STOPPED_FOR_MEMORY next_sport=mlb
sports_done=0` at headroom 2775-3020MB and the build returns `sports=7` with MLB
ABSENT and the other seven present. Pre-fix the identical guard line returned
`sports=0` EIGHTEEN times running. Control: the four non-firing iterations read
`sports=8` with `mlb:g=7` present, so the gate in front of MLB is not relaxed.

Today's board went from rebuilt every ~7 min at `sports=0` — never actually
built — to every ~25 min at `sports=7`/`sports=8`. Slower and real.

**THE THROTTLE HALF DID NOT "BUY NOTHING" — IT COST BOARD FRESHNESS, AND I
MISSED IT FOR NINE HOURS `[CORRECTED 2026-08-28 21:4xZ]`.** Raising the code
default 300 -> 1800s starved the THIRD date in a 3-day window. Measured from
the user's own board screenshot and confirmed per date:
```
date         last build     age     candidates
2026-08-28   21:20:24        19m      278
2026-08-29   21:37:15         3m       68
2026-08-30   17:15:20       264m       42   <- sets computed_at
```
`17:15:20Z` is 12:15 PM Central — EXACTLY the "as of" the board displayed at
4:33 PM. `combined_board_window` reports `computed_at` as the OLDEST
contributor's stamp by design, so one starved date drags the whole board's
shown vintage down by 4h24m while today and tomorrow were 19m and 3m fresh.
**MITIGATED:** `SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS=600`
set on refresh-worker (env overrides the 1800 code default; inert until that
service next deploys). `SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS=2` is the
alternative — it drops 08-30 so the board stops claiming a date it is not
maintaining — but that changes coverage and is a user decision.
**THE ERROR:** I optimised a metric I chose (today's SHARE of cycles) and
never checked the metric the user SEES (`computed_at`). Recording it as
"bought nothing" was incomplete — it bought nothing AND cost this. Same
family as the share-of-the-whole rule: measuring the wrong quantity
confidently. ORIGINAL ENTRY FOLLOWS.
~~THE THROTTLE HALF BOUGHT NOTHING and is recorded as such.~~ Default 300 ->
1800s does throttle (future-date builds ~7min -> ~30min) but today's SHARE of
iterations did not move (5/4/1 over 127 min vs a 9/9 baseline — 50% both ways).
The `>=4:1` bar I wrote was unreachable: the board window is THREE dates, and
the overview fix slowed each build 150s -> 534s, so there are fewer builds to
redistribute. The two changes interact; I did not predict it.

**REMAINING LEVER, no lane:** the 534s overview itself — MLB's
`build_cards_page_context` running hydrated on the worker — not the throttle.
### CFBD IS OUT OF QUOTA UNTIL 1 SEPTEMBER — A MONTH, NOT A WINDOW

Measured 2026-08-27 from the 429 itself: `X-CallLimit-Remaining: 0`,
`{"message":"Monthly call quota exceeded."}`. **Monthly cap, so it resets
2026-09-01 — AFTER the 08-29 openers.** Retrying cannot shorten it; polling
sustains it. NCAAF projections therefore CANNOT be regenerated before the
season starts, and the board will serve the 08-19 artifact through opening
weekend.

Consequence for provenance: `profile_source`/`profile_version` are stamped only
by a SUCCESSFUL run, so the live CSV reads `unknown` until September. Until
then the refresh-worker log line below is the only evidence that exists.

Not blocked by this: OddsAPI props/lines (different provider, own budget), the
team and pace snapshots (already built), and the board itself.

### THE PROMOTED NCAAF CALIBRATION ARTIFACT LOADS IN PRODUCTION — CONFIRMED

Read from the Render logs API on refresh-worker, 2026-08-27 21:21:37Z:

    [calibration] ncaaf profile source=artifact version=ncaaf-goal-line-refit-1
                  goal_line_touchdown=True drive_yardage_multiplier=0.95

`source=artifact`, not `default`, with three discriminating fields agreeing —
`goal_line_touchdown` defaults False, `drive_yardage_multiplier` defaults 1.15.
This discharges the confirmation owed since the promotion.

**Those four runs then CRASHED on the 429 and wrote nothing.** They failed
safely: board intact at 51 cards, 0 missing projection values. A ratings-less
artifact written over the good one would have looked exactly like success.

### `header_stats` NOW RENDERS ON THE SHARED RANK BOARD — 21 of 21 ROUTES

`header_stats` is a REQUIRED argument of `build_rank_page_context` (31 call
sites, 23 files) that `shared/rank_board.html` read NOWHERE; it rendered the
optional `summary_panel.summary_stats` instead. Production sweep 2026-08-27
found **14 routes with a full board of cards rendering no slate stats**, and 1
rendering them. It survived because 11 sport-specific templates DO loop over
`header_stats` — load-bearing there, inert on the shared board.

Fixed at the template (`12928720`, live 22:03:52Z) as an `elif`, so a builder
supplying its own `summary_panel` is untouched. After: **21 of 21 rank_board
routes render slate stats.** Verify by counting `feature-summary-pill`, NOT by
grepping panel prose — "on the board" is body text that only appears on a
populated slate and reads as a false negative on most routes out of season.

## [board-compute-attribution] — VERIFIED 2026-08-28, refresh-worker `4805abe5`

**UPDATE `[2026-10-01, lane candidate-trace-scoped-bound, session 0bafeeeb]`, local production fleet: `candidate_scoring` was 440-673 s of every build, ~100% of it NCAAF `week_calendar._ncaaf_week_windows` re-parsing ~300k schedule rows per scored candidate (11-15 s each). It is cached on the schedule files' signature (`d2d38f81`). First build after: `candidate_scoring` 10.5 s for the same 620 candidates, `BOARD_BUILD_TIMING wall_s=214.0` (was 1100-1300). `deploys.md` 2026-10-01 17:06Z.**

**THE BOARD BUILD'S COST IS NAMED. 84% attributed, and every venue/IO
hypothesis is DEAD.** One complete build, `BOARD_BUILD_TIMING wall_s=678.8
cpu_s=664.1 off_cpu_pct=2.2`:

```
build_intelligence_overview          331.09s   49%
candidate_collection_with_fallback   168.40s   25%
layer2_shortlist_build                51.00s    8%
kalshi_odds_refresh                   12.84s
portfolio_commit                       5.38s
pull_hot_artifacts                     1.15s
kalshi_board_join                      0.91s
manifest_odds_history_join             0.31s
candidate_building                     0.01s
                                    --------
named                                571.1s   84%
unattributed                         107.7s   16%
```

**`off_cpu_pct=2.2` — THIS BUILD DID ESSENTIALLY NO WAITING. There is no I/O
win available.** Confirmed twice, independently: the ratio itself, and
`pull_hot_artifacts=1.15s` measured directly.

### THREE HYPOTHESES RETIRED, ALL MINE, ALL WRONG

1. **"The artifact_publisher HTTP pulls are a large part of it."** They are
   **1.15s, ~0.2%**. I had measured ~37s of pull lines by GAP-BETWEEN-LOG-LINES
   earlier and treated that as cost; the span says otherwise.
2. **"The Polymarket join is a credible largest-single-item."** It is
   **0.25s** (`POLYMARKET_BOARD_JOIN elapsed_s=0.25 markets=15303 indexed=7717
   board_rows=1008`). Wrong by three orders of magnitude. Instrumenting it was
   still correct — it was the largest UNMEASURED block and is now RULED OUT
   rather than suspected.
3. **"Compute doubled; suspect venue-loop contention."** The series is 480.6,
   650.9, 778.8, 593.1, 735.5, 865.2, 1058.9, 855.6, 678.8 — and the 865.2s
   build at 00:24Z PREDATES the venue loop. I read two points as a trend.

### WHAT IS ACTUALLY LEFT, and it is where the first measurement pointed

`build_intelligence_overview` (331s) + `candidate_collection_with_fallback`
(168s) = **499s of 679s (73%)**. The overview is MLB's
`build_cards_page_context` running HYDRATED on the worker — named as "the real
work... untouched" by a code comment since 2026-08-07 and still true. **The
next lever is an OPTIMISATION task, not an instrumentation one.** The
measurement work is finished; do not spend more on spans.

The residual 107.7s (16%) is spread across gaps individually too small to
chase.

## [board-window-staleness] — **CAUSE FOUND AND VERIFIED 2026-08-29. It is neither the queue NOR build cost — see `[week-scoped-board-window]`.**

**SYMPTOM, from the user's own board:** `combined_board_window · as of Aug 28,
12:15 PM · 1746 candidates` displayed at 4:33 PM. `computed_at` is the OLDEST
contributing date's stamp BY DESIGN (`read_combined_intelligence_response`), and
that anchoring is load-bearing: `_apply_freshness_recompute` would otherwise
recompute the age to ~0 and hand back `is_fresh: True`. **The number on the board
is TRUE. There is no display bug and no display fix.**

### SUPERSEDED CAUSE — kept visible because it is actionable and WRONG

Recorded 2026-08-28 in `b1f791fd`: *"`_ensure_default_board_window_watched`
re-queues TODAY every loop iteration, UNTHROTTLED, while future dates are
throttled ... ELIGIBILITY WAS NEVER THE CONSTRAINT; SLOT ALLOCATION IS,"* with
"round-robin the pending queue" named as the real fix.

**REFUTED 2026-08-29.** The starvation mechanism is really in the code; it is not
what was happening. `BUILD_SPAN_ENTER stage=pull_hot_artifacts`, refresh-worker,
00:28-03:55Z, `days=2` + `SLOW_REFRESH=600`:

```
00:28  08-28    01:35  08-28    02:31  08-28    03:54  08-28
00:49  08-28    02:07  08-29    03:16  08-29
01:20  08-29
```

The dates ALTERNATE. Allocation is roughly fair. **Do not build the round-robin.**

### ACTUAL CAUSE — build duration

| stage | range (s) |
|---|---|
| `build_intelligence_overview` | 257 – **1158** |
| `candidate_collection_with_fallback` | 119 – **656** |
| layer2 + kalshi + portfolio | ~100 – 400 |

**900–2000s per build.** Two dates alternating fairly => each date rebuilt every
30–66 min => the older one sets `computed_at`. That is the whole symptom.

**WHY THE THREE CONFIG ATTEMPTS COULD NOT HAVE WORKED.** All three moved slot
ALLOCATION, which was never binding. A knob that redistributes a fixed amount of
work between two dates cannot reduce the age of the older one -- it can only
choose WHICH date is stale. That is why `SLOW_REFRESH=600` made `08-29` worse
(3m -> 84m) and why `days=2` was absorbed by today (36 min post-boot, two builds,
both `08-28`). Three spellings of the same non-fix.

1. `SLOW_REFRESH_SECONDS` code default 300 -> 1800 (mine). Starved the third date
   to 264m. Recorded as "bought nothing" having measured only today's SHARE of
   cycles, never `computed_at`.
2. `SLOW_REFRESH_SECONDS=600` env override. **Made it WORSE.**
3. `BOARD_WINDOW_DAYS=2`. Dropped `08-30` correctly; today absorbed the slot.

### CHECKED AND EXONERATED

The hydrated-overview rate limit (`SYNDICATE_HYDRATED_OVERVIEW_MIN_REBUILD_SEC=900`)
reads `cache_entries=0` on every pass and fired ZERO times in 4 hours -- but
retention is `max(10, 900)` = 900s and the per-date gap is 1220–1307s, so the
cache is CORRECTLY empty. `#336`'s own comment already predicted this. Raising the
interval would make it bind only by serving an overview older than the gap:
trading a measured number for a hidden one. **NOT DONE, deliberately.**

### CURRENT ENV ON refresh-worker (all set by me, all live)

`SYNDICATE_INTELLIGENCE_BOARD_WINDOW_DAYS=2`,
`SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS=600`. Code default for
the latter is 1800 and is ALSO mine — env currently wins. `DAYS=1` remains
available and is NOT set: it makes `computed_at` current by NARROWING WHAT THE
BOARD CLAIMS, which is not what was asked for.

### THE FIX — and BOTH earlier answers in this section are superseded

**MEASURED on the served payload, 2026-08-29 18:13:02Z:**

```
computed_at 2026-08-28T23:03:31Z   age 68,971 s (19.2 h)   newest_age 300 s
by_date  2026-08-29  153 candidates, 12 sports
         2026-08-30   42 candidates, ["serie a"]   <- 19.2h old, REAL ROWS
         2026-08-31    0 candidates                <- ignored (#603)
```

`2026-08-30` has ONLY soccer fixtures (`SCHEDULE_RECONCILE_CHECK
scheduled_games=0`). `_supported_intelligence_dates()` covers FIVE DAILY SPORTS
ONLY, so that date is never eligible to BUILD, while the read side correctly
shows its 42 real rows — whose 19.2h stamp then sets `computed_at`.

**BUILD SPEED CANNOT MOVE THIS**, which is why nothing did: three config changes
AND two verified performance fixes (`lstat` 7,955 -> absent; soccer bracket
363s -> 80.5s, full board build 1005s vs a 900-2000s baseline) all left it at 19.2h.

`#603` (landed `a1d7ad4e`, verified firing) removed EMPTY dates from the age —
08-31 no longer counts. 08-30 is not empty, so it still does, correctly.

**The remaining fix is scoped, not built: `[week-scoped-board-window]` below.**
### KNOWN, NOT ACTIONED — USER DECISION

`#385` records that refilling the legacy pool costs **~580s per build and
contributes 0 rows** when Layer 2 owns the board, gated on
`board_l2a_fallback_enabled()` (`SYNDICATE_BOARD_L2A_ENABLED`, default OFF).
Turning it on is a PRODUCT decision: the board template reads 70 fields per row
and ~40 have no source on an L2-A row, so cards render leaner. Surfaced, not flipped.

### SEPARATELY MEASURED — worth someone's lane

Soccer generates 151 candidates per build and loses ALL of them at
`CANDIDATE_SLATE_FILTER` (`SPORT_LOST_ALL_CANDIDATES sport=soccer no_match=28
chips=351 -- alias gap, NOT a date exclusion`), while Polymarket reports
`no_candidates|soccer|alternate_totals_corners: 222` and `no_match|soccer|h2h: 93`.
Soccer is currently the most expensive sport in the build AND contributes zero
board rows.

## [week-scoped-board-window] SCOPED, NOT BUILT `[2026-08-29]`

**THE REMAINING CAUSE OF BOARD STALENESS, after everything else today was fixed
and did not fix it.**

### Evidence, served payload 18:13:02Z

```
state_meta: computed_at 2026-08-28T23:03:31Z   age 68,971 s (19.2 h)
            newest_age 300 s   artifacts_dated 4   status stale
            source combined_board_window+layer2_fallback
by_date:    2026-08-29  153 candidates, 12 sports
            2026-08-30   42 candidates, ["serie a"]   <- 19.2h old, REAL ROWS
            2026-08-31    0 candidates                <- correctly ignored (#603)
```

### The chain

1. `2026-08-30` has ONLY soccer fixtures. `SCHEDULE_RECONCILE_CHECK date=2026-08-30
   scheduled_games=0` for MLB; `BETTING_PAYLOAD_READ exists=False`.
2. `_supported_intelligence_dates()` unions FIVE DAILY LOADERS ONLY --
   `mlb_available_daily_summary_dates`, `nba_/wnba_/ncaab_/nhl_available_dates`.
   **No soccer, no NFL, no NCAAF.**
3. `_default_board_window_dates()` = today UNION (window INTERSECT supported), so a
   soccer-only date is NEVER ELIGIBLE TO BUILD.
4. The read side deliberately does not filter, so it still shows tomorrow's 42
   Serie A rows -- which are real, so `#603`'s row-gate correctly passes them.
5. Their 19.2h stamp sets `computed_at`. **No build-speed work can ever move this.**

The code already names the gap: *"soccer's available-date probe is per-league --
conflating either into this rolling day-window would be the wrong shape for them.
Tracked as a separate follow-up (`_default_week_scoped_dates`, not yet implemented)."*

### The primitives ALREADY EXIST -- this is not new plumbing

- `soccer.sources.available_dates(league)` -> reads `display_prediction_dates.json`
  under `_api_root(league)`. One JSON per league, 10 leagues in `LEAGUE_DISPLAY_NAMES`.
- `soccer.sources.active_leagues_for_date(date)` -> `league_active_for_date` per league.
- Path resolution for those reads is no longer a cost: the `source_roots` cache
  landed today (`lstat` 7,955 -> absent).

### Proposed change (v1, SOCCER ONLY)

```
_week_scoped_supported_dates()  -> union of available_dates(league) over leagues
_default_board_window_dates()   -> today UNION (window INTERSECT (daily UNION week_scoped))
```

**NFL/NCAAF DELIBERATELY OUT OF v1.** They are week-scoped, not date-scoped; mapping
week -> dates is a different transform and the existing comment is right that
bolting it on here is the wrong shape. Soccer is date-indexed already, so it fits
the rolling window as-is.

### THE PART THAT MUST NOT BE SKIPPED: this makes today WORSE unless throttled

Each eligible date costs a FULL BOARD BUILD. Measured 2026-08-29 17:32-17:49,
post-fix: **1005 s wall** (24.72 pull + 177.34 overview + 282.67 collect + 137.04
layer2 + 106.34 kalshi + 122.62 portfolio). Today is currently the ONLY eligible
date and rebuilds every ~21 min. Add tomorrow and they alternate: **~42 min each.**

So the naive widening trades a 19.2h displayed age for a 42-min one AND HALVES
TODAY'S REFRESH RATE. `SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS`
exists precisely for this and already applies to non-today dates -- **verify it
BINDS before widening**, because this lane has already shipped three tuning changes
to that knob that did nothing (see `[board-window-staleness]`).

> **PARTLY SUPERSEDED 2026-09-03 — "IT BINDS" IS WRONG (see the correction
> below the block). The COST-MODEL half stands and was measured again.**
> `[lane board-window-throttle-binds]` Measured per-date `BUILD_SPAN_ENTER`
> intervals, 744-minute window on refresh-worker:
>
>     2026-09-02  today, unthrottled   39 builds   median gap 15.8 min
>     2026-09-03  tomorrow, throttled   7 builds   median gap 38.8 min
>
> Tomorrow sits ABOVE the 30-min floor; today runs free. **"They alternate at
> ~42 min each" did NOT happen — today is 15.8 min, not 42.** The throttle SHEDS
> the extra date's turns instead of alternating, so **widening does not halve
> today's refresh rate.** The paragraph above is kept because its CAUTION was
> right and produced this measurement; only its arithmetic is superseded.
>
> Method note: a first pass read a 12-line log tail and concluded tomorrow
> out-built today 3:1. Over the full span it is 39 to 7 the other way — a tail
> read as a population, which is the standing "a rate, not a count" rule.

> **CORRECTION 2026-09-03 — THE THROTTLE DOES NOT BIND, AND THE FLOOR IT WAS
> JUDGED AGAINST WAS NEVER IN EFFECT.** `[lane board-throttle-600s-remeasure]`
>
> The block above reasons against a 30-minute floor. The code is
> `max(30, _env_int(SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS, 1800))`
> and the LIVE value on refresh-worker is **`600`**, read from the Render API.
>
> Re-measured from `BUILD_SPAN_ENTER stage=pull_hot_artifacts`, refresh-worker,
> covered window **2026-09-02T12:42:56Z → 2026-09-03T02:16:34Z (13.6 h)**,
> 341 matching lines over 5 pages:
>
>     date        n   min      p25      median    max        (gap seconds)
>     2026-09-02  46  128.1    806.9     940.8    3,484.7    <- today, no floor
>     2026-09-03   5  1,331.2  2,329.3   3,854.1  28,518.5   <- non-today
>
> **THE FLOOR NEVER CLIPS.** Of the non-today gaps: **0 below 600 s, and 0 in
> [600, 750) s** — no pile at the floor. The smallest gap tomorrow ever achieved
> is **1,331.2 s = 2.2x the floor**. A constraint that is never the binding one
> is not "binding"; a gap sitting ABOVE a floor is not evidence the floor caused
> it.
>
> **AND THE 1800 s FLOOR WAS DEMONSTRABLY NOT IN EFFECT**, which removes the
> objection that the env value is only confirmed for the process that booted at
> 01:10Z: a **1,331.2 s (22.2 min) gap CANNOT EXIST under an 1800 s floor**. So
> the effective floor across the whole measured window was <= 1,331 s,
> independently corroborating the API's `600`.
>
> **WHAT ACTUALLY SPACES THE BUILDS IS SERIALISATION.** Today's median gap
> 940.8 s against the ~1005 s measured full-board-build cost is a ratio of
> **0.94** — the worker builds today essentially BACK-TO-BACK, and non-today
> dates get whatever turns are left (median 64 min, worst 7.9 h).
>
> **WHAT STILL STANDS:** the cost model *"add tomorrow and they alternate at
> ~42 min each"* is still wrong. Today measured **15.7 min median here**, against
> 15.8 min in the superseded block — two independent windows agreeing. Widening
> did not halve today's refresh rate.
>
> Sample caveat, stated rather than buried: non-today n=5 gaps. The post-deploy
> window where `600` is directly confirmed holds **n=0** non-today builds (1.1 h),
> so this rests on the full window plus the <=1,331 s inference above, not on the
> post-deploy segment.

### Risks

1. **Today regresses** if the throttle does not bind. Measured earlier today with 2
   eligible dates: per-date period 30-66 min.

   > **STILL LIVE 2026-09-03 — the throttle does NOT bind, so this risk is NOT
   > discharged.** `[lane board-throttle-600s-remeasure]` Today is currently
   > protected only because the window holds TWO dates on a saturated worker, not
   > because anything sheds load. The soccer index offers **8 forward days** (see
   > risk 2), and with the floor at `600` they would compete freely.
   > **The mechanism exists and is simply set too low to fire** — raise
   > `SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS` above the
   > serialisation period as part of any widening, and re-measure that it clips.

   > **RAISED AND INJECTED 2026-09-03.** `[lane board-window-floor-raise]` Env
   > `600` -> `1800` (single-key endpoint; absent from `render.yaml`), injected by
   > a SAME-SHA redeploy of `f84eb21b` (live 03:08:48Z) so no code shipped with
   > it. Then `33b181ee` (live 04:20:45Z) made the floor OBSERVABLE for the first
   > time: `BOARD_WINDOW_QUEUE_GATED` / `BOARD_WINDOW_QUEUED`, both branches, so
   > the gate has a denominator.
   >
   > **The mechanism is demonstrated; the RATE is not measured yet.** A non-today
   > enqueue was GATED at `elapsed_s=725` against `floor_s=1800` — under the old
   > `600` floor that same enqueue would have been ADMITTED. n=2, twelve minutes
   > after a cold start: that is a mechanism, NOT a clip rate.
   >
   > Owed: `py -3 scripts/measure_board_window_clip_rate.py` (committed, carries
   > its own baseline). **A clip rate of 0 is a LEGITIMATE RESULT** meaning the
   > queue coalesces and the floor is the wrong lever — not a failed measurement.
2. **`display_prediction_dates.json` staleness** -- if that artifact lags, the same
   class of bug recurs one level down. WHO WRITES IT AND HOW OFTEN IS UNVERIFIED.

   > **DISCHARGED 2026-09-02 — THE INDEX IS NOT STALE. IT LEADS.**
   > `[lane soccer-date-index-staleness]` Read live off production disk,
   > `/api/ops/artifacts/export?pattern=soccer_source/*/api/display_prediction_dates.json`,
   > `count=10 truncated=False` — all ten leagues, nothing elided.
   >
   > **WHO WRITES IT:** `build_soccer_artifacts.py:696` calls `_update_date_index`
   > at the END of a league+date build, right after the recommendations file.
   > ACCUMULATE-ONLY — read `dates`, add `iso_date`, write sorted + `latest`.
   > Nothing ever removes a date.
   >
   > **HOW OFTEN:** the soccer weekly autorun, live on refresh-worker —
   > `SYNDICATE_ENABLE_SOCCER_WEEKLY_REFRESH_AUTORUN=true`,
   > `SYNDICATE_SOCCER_WEEKLY_REFRESH_INTERVAL_SECONDS=14400` (4 h),
   > `SYNDICATE_SOCCER_SIM_HORIZON_DAYS=7`. So every 4 hours across a SEVEN-DAY
   > forward horizon, which is exactly why the index leads rather than lags.
   >
   > **MY HYPOTHESIS WAS REFUTED.** I predicted the index records dates that were
   > BUILT and so could never hold tomorrow, making the widening INERT. Wrong:
   > 9 of 10 leagues carry a future date, out to **+7 days**, and NO league's max
   > is before today. The builder runs a horizon, not just today.
   >
   > Per-day league counts, measured (central dates):
   >
   >     today +0  2026-09-02   2 leagues    +3  2026-09-05   7 leagues
   >           +1  2026-09-03   3 leagues    +4  2026-09-06   7 leagues
   >           +2  2026-09-04   7 leagues    +5..+7           3,1,3 leagues
   >
   > **The widening has real input:** a 2-day window yields both `2026-09-02` and
   > `2026-09-03`; 8 forward days carry at least one league. Note TODAY IS THE
   > THIN DAY (2 leagues) while +2..+4 carry 7 each — an argument FOR widening,
   > since most soccer activity sits two to four days out.
   >
   > Residual, NOT a blocker: the index is accumulate-only and never pruned
   > (MLS reaches back to 2026-07-22), so anything intersecting it must be
   > window-bounded. `#631`'s formula already intersects the board window.

   > **CAUTION RAISED ON RISK 1 BY THE SAME READ.** The live
   > `SYNDICATE_INTELLIGENCE_BOARD_WINDOW_SLOW_REFRESH_SECONDS` on refresh-worker
   > is **`600`**, not the code default `1800` the throttle analysis above reasons
   > against (`max(30, _env_int(KEY, 1800))`). Read from the Render API
   > 2026-09-03T02:2xZ; the running process booted 01:10:00Z (`f84eb21b`), so
   > `600` is what it holds. **"Tomorrow's 38.8-min median sits above the 30-min
   > floor" is therefore not evidence the throttle binds** — against a 10-minute
   > floor a 38.8-minute gap means the floor is NOT the constraint, and something
   > else is spacing those builds.
   >
   > What SURVIVES that correction, because it was measured directly rather than
   > inferred from the floor: **with two eligible dates, today still built at a
   > 15.8-minute median** — so widening did not halve today's refresh rate. The
   > practical conclusion stands; the MECHANISM story ("the throttle binds") does
   > not, and re-measuring it needs its own pass.
3. Memory: builds are serial, and the OOM history is on `build_intelligence_overview`
   per build, not across concurrent dates -- likely fine, not verified.

### Verification predicate, to be written down BEFORE deploying

- `BUILD_SPAN_ENTER stage=pull_hot_artifacts date=<tomorrow>` appears at all.
- Served `state_meta.computed_at` age drops below the slow-refresh interval.
- Today's own per-date period does not exceed ~30 min.
- REFUTED IF today's period doubles without tomorrow's age improving.

### THE ALTERNATIVE, and why it is worse

Gate `computed_at` on "is this date in the BUILD window" rather than "does it have
rows". Cheap, no extra builds -- but the board would then read FRESH while showing
19.2h-old Serie A rows. That is a display that lies, and `#334`/`#563` exist because
this repo has already been burned by asserted freshness. **Not recommended.**

### Effort

~30 lines plus tests for the eligibility change. The real work is the cost
verification, not the code.

---

## [board-model-edge-coverage] 2026-08-30 — 82% of the board is UNSIZABLE, and every `_alt` market is 0%

**MEASURED on the full board**, `/api/board/layer2-shortlist?date=2026-08-30&limit=2000`,
1198 rows -- the same `rows_in` `PLAN_WRITTEN` reports. My count of rows carrying
`model_edge_pct` is 218/1198 = 18.2%, which reproduces production's own
`no_model_edge_pct=980` exactly, so this is the same population the sizer sees.

`no_model_edge_pct` is not a threshold. Without a model view `model_probability`
== `fair`, so Kelly is exactly ZERO and the row cannot be SIZED at all
(`portfolio_commit.py:259`). Those rows can rank; they can never be bet.

    market              rows   w/ view   coverage
    totals               344        34      9.9%
    h2h                  142        65     45.8%
    spreads_alt          131         0      0.0%
    totals_alt           128         0      0.0%
    spreads               63         2      3.2%
    batter_hits           45        23     51.1%
    batter_hits_runs_rbis 40        21     52.5%
    batter_total_bases    32        19     59.4%
    strikeouts            10         0      0.0%
    TOTAL               1198       218     18.2%

**EVERY `_alt` MARKET IS EXACTLY ZERO** -- `spreads_alt` 0/131, `totals_alt`
0/128, and the other zero rows are small prop families. That is 259 rows, 22% of
the board, that can never produce a bet no matter what the venues quote.

**The whole plan funnel, arithmetic closing exactly:**
1198 rows -> 980 no model view -> 218 -> 213 below min EV -> 5 -> 2 below min
stake -> 3 sized -> 2 zero Kelly -> **1 position**.

**This is why "the ranker only picks one spread".** 63 spread rows existed, TWO
were sizable, and one survived EV and Kelly. The ranker did about as well as its
inputs allowed. The constraint is MODEL COVERAGE, not selection, and not any
part of the venue join / tick logic / order path -- none of which refuse spreads.

**AND NCAAF IS SEPARATELY BROKEN, not only gated.** Of its 373 rows ~193 carry
the gate's named refusals; **~180 carry "no projection object at all"** — no
reason, no projection dict. That is a generator that never ran, and it has a
cause: see `[cfbd-monthly-quota-exhausted]`. Deliberate suppression and a failed
generator were being counted as one thing.

**WHY totals is 9.9%: NCAAF dominates an opener-weekend board and its model is
DELIBERATELY WITHHELD.** 281 of the 344 totals rows are NCAAF, and NCAAF carries
a named, measured refusal:

    totals   "totals are 1.67x over-dispersed against the market and were
              never scored against the close"                        139 rows
    spreads  "margin model loses to the closing line by 3.563 points
    /h2h      of MAE over 2233 [games]"                               54 rows

That is a model that was BACKTESTED, FOUND WORSE THAN THE CLOSE, and suppressed.
Correct behaviour. NCAAF is 373 rows, ZERO covered, across every market.

**EXCLUDING NCAAF, totals coverage is 34/63 = 54%.** The 9.9% is composition.

Coverage by sport, whole board:
    soccer   103 rows   87 covered   84.5%
    mlb      332 rows  117 covered   35.2%
    wnba     390 rows   14 covered    3.6%
    ncaaf    373 rows    0 covered    0.0%

MLB + soccer = 435 rows, 47% covered -- the sports with a working model.
NCAAF + WNBA = 763 rows (64% OF THE BOARD), 1.8% covered.

WNBA's near-zero is a DIFFERENT cause: its board is mostly alternate lines
(`spreads_alt` 126, `totals_alt` 115) and the reason given is
`analytic_probability_is_only_valid_at_its_own_line` -- the analytic model
cannot price away from the line it was computed at. That is also why every
`_alt` market is 0% board-wide.

So "the board outgrew the model" is too vague. Precisely: the board added two
sports, one whose model is gated because it MEASURED WORSE THAN THE CLOSE, and
one whose board is mostly alt lines its model structurally cannot price.

The code's own baseline comment records 65 of 108 rows carrying `model_edge_pct`
on 2026-08-16 (60%). Coverage is now 18%, but the board grew ~11x (108 -> 1198)
while covered rows grew ~3x (65 -> 218). That is the board outgrowing the model,
which is a different problem from the model breaking -- do NOT read it as a
regression without checking per-market coverage against that date.

Venue-scoped coverage is much better than board-wide: the Polymarket line
reports `sim_view_on=14/29` (48%). The unprojected mass is mostly rows the
venues do not quote anyway.

## [live-edge-basis-label] `edge_basis` WAS WRONG ON EVERY LIVE MONEYLINE ROW, AND THE MEASUREMENT THAT CERTIFIED IT COULD NOT HAVE SEEN THEM — fixed and landed `[2026-09-05, lane edge-basis-moneyline, commits 5ce75195 + fda5c28a, NO DEPLOY]`

`projection.edge_basis` says WHICH probability `edge_vs_market_pct` was paired
against. `_apply_verdict` derived it from `live_projected` — the parameter that
decides whether to PUBLISH the live probability — not from the probability the
edge was priced from. The MONEYLINE branch of `attach_live_gamelines` passes no
`live_projected`, deliberately, so **every live h2h row was labelled `pregame`
while its edge came from `hit["home_win_prob"]`, the live number.** Present from
the key's first commit (`28b03fef`, 2026-08-16); not a regression.

MEASURED 2026-09-05 with the real functions, decided NCAAF game, `sims=200`:

    verdict   model_prob 1.0   market_prob 0.310   edge_pp 69.0   priceable true
    published edge_vs_market_pct 69.0 == (1.0 - 0.310) * 100      <- the LIVE pair
    the pregame pair (0.977 - 0.310) = 66.7, and is NOT what came out
    published edge_basis "pregame"

**THE FIX IS THE LABEL ONLY**: it is now read off `verdict["model_prob"]`, which
is what `edge_pp` is computed from in all three pricers, and `_apply_verdict` has
no caller but `attach_live_gamelines` — so every verdict reaching it was priced
from a live `hit` and `"pregame"` was never a reachable correct answer.

**THE OBVIOUS WIDENING IS FORBIDDEN AND THE REASON IS IN THIS FILE'S DOMAIN.**
Passing `live_projected=hit["home_win_prob"]` on the moneyline branch would also
write `live_model_prob_over`, which `layer2_board._live_projection_columns`
(~:2214) maps onto `live_model_probability` **with no side awareness**. On an h2h
row that value is the HOME win probability, so an AWAY moneyline row would render
the home team's number in the Live column — the defect `_model_prob_for_side`
exists to fix, on the same field, one column over. Also unguarded on that path:
`refuse_published_certainty` checks only `model_prob_over`, so a
`live_model_prob_over` of 1.0 would publish a certainty. **If h2h ever needs to
serve that column, it needs a side-aware source, not the raw key.**

**WHO READS `edge_basis`: ONE CONSUMER, AND IT NEVER SEES THESE ROWS.**
`football/pick_gate.filter_pick_rows` (default `basis_key="edge_basis"`); its only
caller `ncaaf/picks.py:70` feeds it recommendation-artifact rows, and its
vocabulary is `{"model","market"}` — disjoint from `{"live","pregame"}`. A latent
name collision, no current overlap. NOT `layer2_board._model_edge_for` (reads
`edge_vs_market_pct`), NOT `live_gameline_ledger.build_records` (reads
`lg["model_prob"]` off the gameline block), NOT `live_edge_policy`, and it appears
in no template, JS or TS. **So the change is label-only on the served payload.**

**POPULATION.** Served board, substrate `render` 2026-09-05T21:26Z: 54 live rows
across all sports, `rows_live_gameline_edged: 0` on mlb AND soccer,
`supported: false` on ncaaf — ZERO rows carried the label at that instant, which
is an instant and not a population. The historical population, substrate `render`
21:53Z: soccer h2h ledger 411 records / **191 priceable with a final**;
`history.jsonl` (substrate `checkout`, 36 captures 08-20..09-05) adds mlb **110**
and wnba **14**. All labelled `pregame` by construction.

**`_MODEL_EDGE_MAX_POINTS = 15.0` IS NOT RELAXED**, and this does not license
relaxing it — see `[board-model-edge-coverage]`. The bound is still the guard that
drops the worst live rows; `edge_basis` being correct is a precondition for
revisiting it, not a reason to.

**TWO CORRECTIONS 2026-09-05 ~23:1xZ, both raised by lane `ncaaf-live-resim-wire`
and both verified here before being accepted.**

1. **`"no live re-sim wired for ncaaf"` IS REFRESH-WORKER'S COMMIT, NOT WEB'S,
   and I attributed it to the wrong service twice.** `build_book_grid_artifact`
   calls `attach_live_gamelines_for_sport` (`book_grid_artifact.py:318`) and
   writes the `live_gamelines` block at `:425`; its only caller is
   `run_refresh_worker.py:5371`. The route `board_book_grid_api`
   (`intelligence.py:2676`) PREFERS `read_book_grid_artifact` and falls through to
   a serve-time pivot only when the artifact is absent — so on mlb/soccer/ncaaf I
   read a worker-built artifact, and on wnba (`live_gamelines: null`, a different
   payload shape) I read the fallback. **What misled me was an accurate docstring
   about the OTHER path**, on `board_layer2_shortlist_api`: "unlike
   `/api/board/book-grid` above — which is a serve-time pivot and computes its own
   grid". True of the fallback, false of what production served.
   **The reading itself stands; only the service does not.** It decides which
   deploy discharges it, so it is not a detail.
2. **PROVEN BY THE STRING FLIPPING WHEN REFRESH-WORKER DEPLOYED, which is
   stronger than either attribution argument — and my first attempt at this
   proof was itself a stale-artifact reading.** At 23:09:37Z I read
   `{"supported": false, "reason": "no live re-sim wired for ncaaf"}` and was
   about to record "still inert". That artifact's `generated_at` was 23:06:54Z
   and refresh-worker deployed `ffe8714b` at **23:07:14Z — 20 seconds later**, so
   the reading described the OLD code. `[gate verification on artifact mtime]`
   caught in the act. Re-read at 23:13:53Z against an artifact 3 seconds old:
   **`supported: true`, the string GONE.** `262fd2cf` is inside `ffe8714b`. A
   string that flips exactly when refresh-worker deploys, while web sat live and
   unchanged throughout, settles the service.

3. **THE REFUSAL MOVED ONE STAGE DOWN, AND THE FIX IS STILL INERT ON NCAAF —
   for a different reason than either lane expected.** 23:13:50Z artifact:
   `supported: true`, `reason: "no published live-lens snapshot"`,
   `rows_live_gameline_edged: 0`, 97 live NCAAF rows, **0 carrying a
   `live_gameline` block and 0 carrying `edge_basis`**. The sport is registered;
   the producer is deployed; the snapshot is not being written.
   `/api/ops/live-lens/snapshot-index?sport=ncaaf` → `snapshot_present: false`,
   `no_snapshot_at_path`, `/opt/render/project/data/live/ncaaf_live_lens.json`.
   **CONTROL RUN, and it is what makes that a finding rather than a null:** the
   same endpoint on the same web service reports `snapshot_present: true` for
   **mlb, wnba AND soccer** in the same directory. So the path resolves, the
   web/worker transport is not the confound, and the absence is NCAAF-specific.
   Owed by `ncaaf-live-resim-wire`, NOT `ncaaf-live-resim` as written above.

4. **CORRECTION TO (3), AND IT IS THE SAME ERROR AS (2) COMMITTED TWICE INSIDE
   ONE HOUR.** "The producer is deployed and not writing" was a STALE READ. The
   first tick wrote at **23:15:29Z**; my window was 23:13–23:15Z. I read the
   consumer before the producer had run once, having caught myself doing exactly
   that ninety seconds earlier. At 23:28Z: `snapshot_present: true`,
   `snapshot_generated_at 2026-09-05T18:26:33-05:00`, 51 games,
   `sources_seen {live_resim: 6, pregame: 45}`.
   **AND MY CONTROL WAS SOUND BUT NOT A DISCRIMINATOR.** mlb/wnba/soccer being
   present did eliminate the disk split — and I then treated "the confound I
   thought of is eliminated" as "my hypothesis is confirmed", while a third
   explanation was live the whole time: the tick had not run. Both produce
   `no_snapshot_at_path`. **The discriminator existed and was the PRODUCER'S OWN
   SIGNAL** — refresh-worker's `NCAAF_LIVE_RESIM {... "written": true ...}` line
   at 23:15:51Z. Asking "did the producer run" from the consumer's absence is the
   standing error `[absent signal is about the emitter]`; a null on the consumer
   needs the producer's emission and an elapsed-time denominator before it means
   anything.
   **THE REAL DEFECT WAS ONE HOP FURTHER ON, AND IT WAS BIGGER:** 257 of 257 rows
   missed at 23:17:39Z with a PERFECT index (`index_size 8`,
   `skipped_no_team_names 0`) — the lens keyed from the CFBD projections artifact
   and the grid from the odds source spell teams differently,
   `('baylor','auburn')` vs `('baylor bears','auburn tigers')`. Fixed by that lane
   as `933e9beb`. **So live NCAAF h2h rows were WITHHELD before the join, never
   mislabelled**, and this lane's `edge_basis` fix gets its first NCAAF population
   when `933e9beb` deploys. The fixture shape that hid it is now pinned by
   `test_a_naming_convention_mismatch_is_VISIBLE_and_never_a_silent_zero`.

   **SCOPE OF THAT SENTENCE, because it is the last line of a long section and a
   skimmer will take it as the summary — it is NOT.** "Never mislabelled" is true
   of NCAAF GAME-LINE rows ONLY, and NCAAF is the sport where the population
   ARRIVES, not the sport where the bug lived. `_apply_verdict`'s moneyline branch
   is SHARED, and mlb, wnba **and soccer** have had a live re-sim joining for
   weeks: **every one of their priceable live h2h rows carried `pregame` on an
   edge computed from the live probability, for the whole life of the key.** The
   measured floor is in POPULATION above — soccer **191**, mlb **110**, wnba
   **14** priceable h2h ledger records with a final. **Soccer is the largest and
   is easy to drop from this list**: the framing this defect arrived under said
   "MLB and WNBA", and soccer was found only by measuring. Read (4) as "NCAAF adds
   a new population", never as "the label was never wrong".

## [coverage-report-artifact] THE DATA-COVERAGE PAGE IS ARTIFACT-BACKED — worker publishes, web reads, and the cross-service read is PROVEN `[verified 2026-09-09 on production, both services `44499cb0`]`

`/intelligence/status` renders `intelligence_status.html` again. It 302'd to
`/api/intelligence/status` from 2026-06-10 (`5aeb8075`) until 2026-09-09 — and
that target serves the **board state, not coverage**, so the board's "Data
coverage" pill answered a different question in unrendered JSON while the
template sat orphaned with no caller.

**IT WAS NOT RESTORED BY REVERTING, AND MUST NOT BE.** The old body called
`build_intelligence_status()`, recorded at `pipeline/intelligence_state.py` as
**"confirmed live to single-handedly exceed the refresh-worker's 2GB memory
limit"** (2026-07-24) *with* `skip_game_hydration=True`. Web is also 2GB, its
gunicorn workers measured 527 MB / 491 MB resident. That call must never sit on
a request path.

Instead: `syndicate/features/shared/coverage_report_artifact.py` projects the
status to exactly the fields the template renders, and the intelligence-state
loop publishes it **at the one call site that already holds a built status** —
so it costs a projection and a write, no computation. Web reads it; absent,
stale or wrong-date renders a degraded state that SAYS so.

**The cross-service read is proven, not assumed.** A local end-to-end test
proves nothing here: locally `_state_backend_kind()` is `filesystem`, one
process on one disk. Production is two services that cannot share a disk.
Checked from the live env-vars API before deploying — both carry
`SYNDICATE_REFRESH_STATE_BACKEND=keyvalue` and the same store URL; web sets
`SYNDICATE_REFRESH_STATE_NAMESPACE=syndicate` and refresh-worker omits it, which
resolves to the **same** prefix because `_state_namespace()` defaults to
`"syndicate"`. `coverage_report.json` hits no `_KEYVALUE_EXCLUDED_PATH_MARKERS`
entry. Then verified on the served page: **"Published 13:50:39"**, a timestamp
the worker wrote and web read.

**Still a miss, and separate:** `STATUS_CACHE_PATH`
(`reports/intelligence/status_response_cache.json`) has **zero writers**
repo-wide — read at `intelligence_state.py:5173`, written nowhere — so
`_load_cached_status_payload` never hits and the worker pays the expensive
build every tick. Untouched by this lane; see `leads.md`.

**UNVERIFIED:** the staleness branch (`DEFAULT_MAX_AGE_SECONDS`, 6 h). Unit
tested, never seen in production.

## [combined-board-state-rows-lost] THE COMBINED BOARD DROPS EVERY PERSISTED STATE ROW; ITS AGE IS TOMORROW'S SHORTLIST — FIXED, LIVE ON WEB `b6a0e346` 2026-09-15

Lane `combined-board-state-rows-lost` (CLOSED; full readings there). Diagnosed read-only,
then fixed and deployed to web `b6a0e346` 2026-09-15 on the user's decisions.

**1. The board's `computed_at` is the 09-15 Layer 2 shortlist's `written_at`.**
Served 03:56:31Z: `computed_at 02:59:43Z` = `/api/board/layer2-shortlist?date=2026-09-15`
`written_at`; 09-14's was `03:44:50Z`. The earlier `00:49:16Z` was the same
artifact, written by `LAYER2_FAST_REFRESH date=2026-09-15` (logged 00:50:06Z).
Tomorrow is rebuilt only in its own board-build slots: 5 in 4 h, one of them
aborted at `post_collect_candidates_with_fallback_merge` before the shortlist
stage, so it sat 2h10m. The age is TRUE — 1,869 of 2,538 served rows came from
that shortlist — and the 900 s SLA makes the board read `stale` almost always.

**2. Every per-date state row is dropped by the reader, not missed by key.**
Web read the worker's exact payloads (stamps equal `CANDIDATE_POOL_READY`, e.g.
09-14 `01:54:49Z` for 374 candidates) and logged `VINTAGE_IGNORED reason=no_rows`.
`_read_single_date_response_for_combining` (`pipeline/intelligence_state.py:9075`)
reads through `_read_state_payload` and never calls `_expand_persisted_state`;
the writer stores `by_sport` MEMBER-ALIASED, and the combine loop's
`isinstance(items, list)` skips every entry while scalar `candidate_count` keeps
the gate open. Reproduced with the real writer and reader: 40 and 1,500 rows ->
0; expand-on-read -> 40 and 1,500; a 3-row plain control reads 3 either way
(`tests/test_combined_board_persisted_state_rows.py`).
**FIX LIVE ON WEB `b6a0e346` (14:10:07Z 2026-09-15), VERIFIED:** `by_date` 09-15
106 (was 0), `legacy_candidate_count` 106, 0 `VINTAGE_IGNORED`; served 1,217
L2-A + 106 state rows. Web below `b6a0e346` still drops every row.
`read_intelligence_state` (:4248) already expands; :9075 is the only caller that does not.

**So `by_date.candidate_count == 0` is NOT evidence that production has no state
rows.** A standing learning (2026-09-15 OVERTURNED, nfl-live-props) read it that way.

**The fix DID move the age, correcting what this section said before the deploy.**
"The state stamps it adds are newer than the 09-15 shortlist" held at 03:56Z and
was false when the deploy landed: at 14:10:27Z heavy builds had been refused since
13:41Z, the 09-15 state (13:39:43Z) was the oldest input, and `computed_at` went
from 13:48:51Z `fresh` to 13:39:43Z `stale`. **Whenever the heavy build is refused,
the board's age is now the age of its state rows.** That is true, and the user
decided 2026-09-15 to keep the `stale` label. Content: state rows merge ahead of
L2-A cards under first-wins dedupe; how many L2-A cards they displaced was NOT
measured (no pre-deploy served count; at most 106).

**Expansion now lives inside `_read_state_payload`** (`da013b77`, no behaviour
change; `tests/test_state_read_choke_point.py`), so no caller of it can skip it.

**The board-SNAPSHOT readers deliberately stay keyvalue-only — user decision
2026-09-15, on measurement.** `read_latest_intelligence_board_snapshot_response`
and `_latest_non_empty_intelligence_board_snapshot_response` read via
`read_json_file` and expand; they do NOT go through `_read_state_payload`.
Routing them there was proposed and REJECTED, because alone it gains nothing on web
and adds risk:
- `board_snapshot*.json` is excluded from the artifact allowlist
  (`artifact_publisher.py:1072-1095`), so a fresh snapshot can never reach web's
  disk. That comment makes the allowlist entry and a disk-consulting read ONE
  change — neither half is useful alone.
- 0 `STATE_TOO_LARGE_FOR_KEYVALUE` / `STATE_PUBLISHED_AS_ARTIFACT` /
  `STATE_ARTIFACT_FALLBACK_REFUSED` on refresh-worker or web over the 24 h to
  14:41Z 2026-09-15. Snapshots fit keyvalue since compression (`/api/ops/board-snapshot/inspect`
  14:40:39Z: 09-15, 98 recommendations, generated 14:37:55Z).
- **Web's disk HELD a stale state file, now renamed out of the read path.**
  - `reports/intelligence/intelligence_state.json`, 25,784,744 bytes, stamped
    2026-08-10T01:38:16Z (for 08-09); last read via `/api/ops/artifacts/export`
    17:18:50Z 2026-09-15.
  - Nothing read it (`read_intelligence_state()` has no callers; 0 disk-copy state
    reads on web 12:00-17:18Z). But `_read_state_payload` returns a disk copy
    whenever keyvalue has none, and the snapshot fallback loop globs disk, so
    routing the snapshot readers would have let a month-old file be served.
  - **The user renamed it in the Render web Shell to
    `intelligence_state.json.stale-2026-08-10`** (a rename, not a delete, so it can
    be put back).
  - Verified 17:23:13Z: the export reads the original path as absent (count 0). The
    renamed name is not exportable (HTTP 403), so its presence rests on the
    user's `mv`.
- **If an oversized snapshot ever returns, the fix is allowlist + disk-aware read +
  a max-age refusal on disk copies, TOGETHER**, and it needs a web + refresh-worker
  deploy. Not before.

**`by_date[date].stored_candidate_count` IS LIVE (web `da268e07`, 15:36:46Z
2026-09-15)** beside `candidate_count`, with the log line
`COMBINED_BOARD_STATE_ROWS_UNREADABLE` when rows are 0 and stored is above 0. **Read
the two numbers correctly:**
- `stored` is the writer's full pool.
- `candidate_count` is the rows in `by_sport`, which the writer caps at 60 PER SPORT
  (`SYNDICATE_INTELLIGENCE_DEFAULT_BY_SPORT_CAP`, unset on refresh-worker and web).
- So `stored >= rows` is normal. First reading: 09-15 stored 113, rows 111, with La
  Liga served at exactly 60.
- Only `rows 0 / stored > 0` is the unreadable-payload defect.
- `stored None` means no payload was read for that date.
- 0 unreadable lines since go-live. The firing branch is proven by
  `tests/test_combined_board_rows_unreadable.py`, not yet by production.

## [board-per-date-freshness] THE COMBINED BOARD DATES EACH WINDOW DATE ON ITS OWN; THE CHIP SHOWS TODAY APART FROM TOMORROW — LIVE ON WEB `efd24273` 2026-09-17

Lane `board-today-freshness` (CLOSED; readings in `deploys.md` 2026-09-17 18:00:10Z).

- `state_meta.computed_at` is still the WINDOW's oldest input. Beside it, `state_meta.dates{<date>: {written_at, written_at_source, sources{state?, layer2_shortlist?}}}` and `window_oldest_date`. A date's `written_at` is the oldest source that put rows on the board, so `computed_at == dates[window_oldest_date].written_at`. Verified same-instant on web 17:48:46Z and 18:00:10Z: `sources.layer2_shortlist` == `/api/board/layer2-shortlist?date=` `written_at` for today and tomorrow.
- **No `today_*` key, on purpose:** the combined response is cached, so "which date is today" and any age would be frozen in it. The chip (`boardDateFreshnessParts` in `intelligence.html`) takes today from the browser's Central clock. Served 17:56:47Z: "Today as of Sep 17, 12:25 PM · Fri as of Sep 17, 12:39 PM".
- **Web's combined cache is 180 s, not the code's 15 s default** (`SYNDICATE_INTELLIGENCE_COMBINED_BOARD_CACHE_SECONDS=180`, read 2026-09-17 ~17:59Z), and stale entries serve up to 10x that during a rebuild. The board's stamps therefore trail the shortlist route by up to 180 s (up to 1,800 s in the worst case). Measured 17:57:42Z: route 17:56:42Z vs board 17:25:57Z, from an entry built at 17:56:37Z.
- **The combined-board cache is PER WORKER** (`_COMBINED_INTELLIGENCE_RESPONSE_CACHE` is a module-level dict, so one per gunicorn process; web runs `WEB_CONCURRENCY=2`). Two same-instant reads of `/api/intelligence/query` can therefore hit entries of different ages, and every worker recycle guarantees the replacement worker rebuilds cold. Confirmed by process evidence 2026-09-17: pids 40/41 (booted 17:53:39Z) served all three reads, and the 17:59:53Z rebuild was the 180 s TTL, not a new process (first recycles 18:01:54Z/18:04:08Z).
- A date's `written_at` can come from the legacy STATE payload even with Layer 2 primary, because non-prop/game legacy rows (`steam`) stay on the board. 18:00:10Z: 78 of them dated 09-17, so today read 17:31:25Z (`state`) while its shortlist was 17:56:42Z.

## [inplay-overlay-board-cadence] THE BOARD'S IN-PLAY ROWS COME FROM THE BOOK GRID EVERY TICK, NOT THE SHORTLIST — LIVE ON ALL THREE SERVICES `[2026-09-19/20, lane live-inplay-board-cadence]`

- **What is live:** web `c55644af` (merge) 2026-09-19 17:20:58Z, refresh-worker `aebc040d` (writes `book_grid_inplay_<date>.json` every grid write) 18:26:24Z, web `bdc45c11` (a newer overlay expires the combined-board cache, 45 s floor) 18:58:36Z, live-odds-worker `bad3b94e` (in-play capture on a 30 s clock) 2026-09-20 03:36:09Z, `76a6f4a2` (the NFL twin + `--mode` passthrough) 16:06:32Z.
- **MEASURED, served board** (`/api/intelligence/query`, quote age at serve time = (now - `price_grid_generated_at`) + `book_age_seconds`): median-of-medians **310 s** (n=34, 09-19 18:21-19:11Z) and **316 s** (n=46, 19:13-20:13Z), against a **733 s** baseline at 18:20:07Z that was still rising (1,251 s by 18:28:51Z). Overlay present in 65% then 85% of samples; peak 409 overlay cards.
- **MEASURED, intervals reach the board:** 09-19 20:13:10Z, 256 overlay cards = full 101, h1 43, q1 28, q2 28, q4 25, q3 19, h2 12. Worker write -> web merge 17-80 s.
- **MEASURED, capture cadence:** the NCAAF/NFL launchers ran once per main-loop pass (2.1-10.4 min) until the capture thread; the interval knob was INERT (launch-gap median **535 s at 300 s**, **532 s at 150 s**). After the thread: NCAAF **152 s** median (n=18), NFL **154 s** (n=15, 152-156).
- **MEASURED, the credit cap** (`SYNDICATE_<SPORT>_SEGMENT_PREGAME_INTERVAL_SECONDS=1800`): an NCAAF run with every interval cost **~2,100 credits**; after the cap, per-run NCAAF **229/220/115/107/213/104/205/205**. NFL pregame-window deltas per 10 min **+243, +12, +12, +246** — the tier firing on its 1800 s interval.
- **The remaining limit is pricing, not capture:** refresh-worker `LIVE_GAMELINE_JOIN sport=ncaaf` 09-19 18:08:19Z considered 612, **priceable 3**, withheld 609 (409 `segment_is_not_full_game`, 132 no live distribution, 62 quote too old). Every in-play interval card is therefore `gate.fair_method=consensus`, `sim_view=none`, `model_edge_pct=null` — line shopping, not the sim.
- **VERIFIED 2026-09-20, NFL intervals reach the served board:** peak per segment post-kickoff — nfl q2 50, h1 50, q1 33, h2 31, q3 23, q4 21 — plus WNBA and MLB inning segments; overlay cards peaked at 1,091, and the web merge logged 1,428 cards with 0 stale serves.
- **VERIFIED, capture cadence on the 30 s thread for all three sports:** NCAAF 152 s (n=18), NFL 154 s (n=38), WNBA 248 s (n=63), 0 failures; NFL spent 3,726 credits over a 100-minute window at that cadence.
- **NFL LIVE QUARTER/HALF ON EVERY LINES RUN AGAIN `[verified loaded 2026-11-17 17:32:25Z, lane nfl-live-segment-every-run, todo #823]`:** the 2026-10-03 credit cut had put NFL's live quarter/half lines on a 600 s gate (`segment_odds_fetch.DEFAULT_LIVE_INTERVAL_SECONDS`), which collides with the overlay's 300 s row limit. MEASURED on MNF 11-16: capture instants 610-660 s apart, so 67 of 136 NFL overlay builds (52% of in-play time) had no fresh quarter/half row and NFL game cards dropped off the Games Rail (`.syndicate/findings_2026-11-17_nfl_rail_segment_cadence.md`). `c70674e3b` drops NFL from the gate; the fleet reads nfl 0 / ncaaf 600. `SYNDICATE_NFL_SEGMENT_LIVE_INTERVAL_SECONDS=600` restores it. NOT YET MEASURED on a live game: the TNF 11-19 reading is scheduled. NCAAF keeps the 600 s gate (not measured).
- **NHL LIVE PROPS HAVE THEIR OWN IN-PLAY CAPTURE SINCE 2026-11-18; BEFORE IT THEY LEFT THE OVERLAY TOGETHER `[measured 2026-11-17 and 2026-11-18, lane nhl-inplay-props-drop CLOSED 2026-11-19, todo #837 closed]`:** Before: NHL's live player-prop quotes were written only by `refresh_nhl_oddsapi.py` inside the shared live sweep, and NHL was the only live sport without a lane on the live-odds-worker's capture thread. 11-17: oddsapi prop captures had a median gap of 335 s and a max of 1,869 s, against this 300 s row limit; 76 of 76 NHL overlay builds 00:07-02:41Z split at 300 s of the newest capture's age (43 with 464-956 rows at <= 298.3 s, 33 with 0-99 rows at >= 327.8 s); no fresh live props for 53% of the in-play window. A game line survives on Kalshi / Polymarket (row age = freshest cell); a prop has no second clock. Fix: an NHL in-play props pull (`9f911cb98`), **ON on the fleet since 2026-11-18 14:05:39Z** (`LIVE_ODDS_WORKER__SYNDICATE_ENABLE_NHL_INPLAY_PROPS_AUTORUN=1`, BC-047; code default absent = OFF): every 120 s while a game is live, one OddsAPI call per live game, one `[nhl_inplay_props] PULL` line each in live-odds-worker.log. First NHL night (11-18, 3 games, read 11-19 06:30Z): 173 of 173 pulls clean, live-pull gap median 125 s / max 154 s (n=156), 1,166 credits, 0 of 19,605 s of in-play time without fresh props, 2 of 315 builds empty (`a24c7c7b2`). Those 2 emptied the WHOLE NHL overlay with props < 60 s old, at game transitions: an untraced lead in leads.md, not a capture lapse. A lapsed line still DROPS, by user decision 2026-11-18 ("Drop it (today)"): nothing carries the last price. The quote shard holds a row only when a price moved, so count PULL lines, not shard rows, as captures. `.syndicate/findings_2026-11-17_nhl_inplay_props_drop.md`.
- **METRIC CAVEAT, load-bearing:** every "served quote age" above is (now - `price_grid_generated_at`) + `book_age_seconds`, and `book_age` is time since the price MOVED (`layer2_board.py:2820-2825`). It charges market quiescence to the board. The pipeline clock (`quote_seen_age_seconds`) read **~362 s look-to-serve** on 09-20 17:22Z — the number to beat, against a ~180 s goal. The full-slate `book_age` figure was **297-298 s**, 6 of 63 samples inside target.
- **NOT claimed:** that in-play consensus edge is real (lane `inplay-skill-scoreboard`).
- **THE OVERLAY INHERITS THE BOARD'S VALUE FLOOR `[verified 2026-11-16 ~4:25 PM CST, lane wncaab-overlay-zero-cards]`:** `_build_inplay_overlay` runs the board's own `select_shortlist` on its in-play opportunities.
  - A read-only fleet replay of the WNCAAB 11-16 grid chose 0 of 5, all refused as `rows_below_value_floor`: market EV -6..-10% against the -2% floor. The live join had withheld the model price for quote age, so the rows carried only the hold.
  - A wide-hold in-play game can publish `cards=0` on every build and reach `/api/board/live-rail` with no live lines: 68 of 71 WNCAAB builds 21:04-21:58Z. It is not total: at 4:08 PM CST, 6 of 21 builds carried cards.
  - `INPLAY_OVERLAY ... refused={...}` (the overlay's `shortlist_refused`) is on main `146f956cb`. **NOT on the fleet** (fleet `db463b5be`, read 22:20Z). **User 11-16 ~4:35 PM CST: "Keep the floor"** (answering whether the Games Rail should show live lines below the board's value floor): the gate stays, and a wide-hold game with no overlay lines is decided behaviour, not a defect.
- **LEVER 1 LIVE ON WEB `[2026-09-21, lane live-inplay-board-cadence, web `00cc059b` live 19:25:27Z]`:** a per-gunicorn-process warmer (`8bd59f95`) rebuilds a combined board requested in the last 10 min as soon as a newer in-play overlay lands, instead of on the next request. The decision is the unchanged expiry (45 s floor, single-flight). VERIFIED at deploy: `COMBINED_BOARD_OVERLAY_WARMER_STARTED pid=62` and `pid=63`, `armed_by=hosted:RENDER`; 0 `server_failed` by 19:26Z. INERT on refresh-worker (`edb32b45` carries it; no worker calls `read_combined_intelligence_response`). Kill switch `SYNDICATE_COMBINED_BOARD_OVERLAY_WARMER=off`. Its effect on look-to-serve is NOT yet measured: nothing was live at deploy. Readings: `inplay-warmer-live-reading-0921` (MNF, 20:15 CDT) and `ncaaf-inplay-board-remeasure-0924` (the goal reading).
- **LEVER 2b LIVE ON REFRESH-WORKER `[2026-09-21, lane live-inplay-board-cadence, `3072ab01`, via another lane's deploy `dd43fd49` live 21:49:21Z]`:** on the live cadence the grid tick skips today's grid for sports with nothing live (rebuilt at 600 s), and a kickoff within 900 s switches the tick to the live cadence. VERIFIED: first tick 21:52:05Z carries `live_cadence`/`live_sports`/`starting_soon`/`skipped_not_live`, 0 grid errors. Kill switch `SYNDICATE_BOOK_GRID_SKIP_NONLIVE_SPORTS=off`. GRID TICK MEASURED before it (Sunday 09-20 live windows, 44 ticks): inline in the main loop, one sport after another; duration median 82 / 74 s (p90 156 / 120); gap median 148-150 s = the 120 s live interval (from tick START, no knob set) + ~30 s loop wait. Effect of 2b on a live window: NOT yet measured (task `lever-2b-live-reading-0922`).

## [intelligence-season-evidence] INTELLIGENCE EXPLANATIONS NAMED METRICS THEY NEVER READ, AND THE READINESS GATE COULD NOT SEE THE DATA ROOT -- fixed on main `ced2618f`, LOADED; player-prop recency / matchup / multi-season history now on served Layer 2 cards `[verified 2026-10-08 ~18:15Z, lane intelligence-evidence-coverage, substrate local fleet]`

- **Before (fleet `/api/intelligence/status`, computed 16:33Z 10-07):** `advanced_signals` empty and `advanced_signal_score` 0 on 77/77 recommendations; the rationale's "Advanced drivers in play: <label>: <metric names>" listed files whether or not they existed and read no value from any. `_advanced_readiness_summary` counted only `inside_repo` rows, so on the fleet (data under `SYNDICATE_DATA_ROOT`) the gate was vacuous: NCAAF `ready` 9/9 with 0/27 inputs present. 2/77 recs carried `confidence: "+700"` -> `model_probability` 700.0, `price_edge_pct` 687.5.
- **`_advanced_score_adjustment` has no caller (dead).** `advanced_ready` LEADS `_candidate_betting_rank_key`, so flipping a sport's gate re-orders all its recommendations -- that is why only a MISSING season table flips it; a prior-season table is ready and listed in `stale_inputs`.
- **On main `ced2618f` (`intelligence_season_evidence.py`):** per-sport season tables on the data root -> values + league rank + sample + season status. Run under the fleet env over the 77 served recs: signals NBA 3/3, WNBA 9/9, NHL 31/31, NCAAF 9/9, MLB 20/25 (MLB game lines have no team table); gate ready everywhere but NCAAB (no ratings table exists); NHL's four tables flagged prior_season; 0 recs with model_probability > 100. `season_signals` feed NO score term (phase 2 is a separate pre-registered backtest).
- **Fleet season-table facts (10-07):** WNBA plain `team_advanced_stats_2026.csv` under source_artifacts is a stale seed (5-8 games; the `_asof_20261007` file has 43-47) -- read the newest SEASON then newest asof; NBA `team_advanced_stats_2025_asof_2026-06-03.csv` has identical rows for every team; NHL `team_*_latest.csv` built 2026-08-19 (2025-26; NHL opened 10-07 -- lane nhl-season-inputs-in-season); NFL wk5 ratings omit bye teams; SP+ keys abbreviate State; SP+ 2026 fetched 09-30T23:40Z; NCAAB has 12 manifest files and no data.
- **LOADED (2026-10-08):** ced2618f has been on the fleet since the 10-08 02:44Z full up. Prop sentences served on Layer 2 cards (`read_layer2_shortlist`, 18:15Z): NHL Recent form 1,101/1,107 props, full last-10 1,067, vs-opponent hit rate 1,045; NFL 900/1,035, vs-position on ~half; MLB splits + "History vs this team" 70/116; NCAAF vs-opponent hit rate 61/185; soccer Recent form 603/891. Player history on the fleet (0 fetch failures): MLB StatsAPI 2023-26 + hand splits, NHL 2023-24..2025-26, NFL usage 2023-26, NBA/WNBA 3 seasons, NCAAF 2023-26 (separate history file -- the snapshot is NOT extended), soccer match logs 2024-26. deploys.md 0ee47701, 331803c6, b0458b82. Since then (verified 2026-10-08): 16 SCHEDULED_JOBS loaded by the 20:22:35Z supervisor up (deploys.md 5f2d9b0f) -- the 10 history / defense-vs-position / NCAAF-summary producers run daily 10:45-11:35Z (first scheduled runs 2026-10-09 all rc=0: soccer-player-match-log ~35 s, mlb-player-game-logs past seasons 0 re-fetch, current season re-fetches all 1,530 by design -- lead filed); soccer match-log reader indexed + soccer recent-matchup budget 45 s (c3ca295d): NHL 99.6%, soccer 912/912 of props with history on the warm shortlist (deploys.md 20:55:18Z entry).
- **Scoring:** H3 (player-prop history term in the Layer 2 score) INCONCLUSIVE under its pre-registered rule -- no score change; the sentences are explanation only. `.syndicate/findings_2026-10-08_h3_prop_history_score_term.md`.
- **Readers that do NOT cut at the slate date** (harmless live, a leak in any backtest): basketball `_box_games`, NFL `_nfl_usage`, NCAAF `_ncaaf_box`, NHL `_game_log` (same-day games), soccer (cut at match date, not sighting). The H3 harness cut each one.

## [live-winpct-blank] LIVE NFL/NCAAF ROWS SHOW NO PREGAME SIM PROBABILITY -- the Win%, the "Our sim has..." sentence and the direction tag are withheld on an in-play line; the pregame projection stays `[verified 2026-10-15 23:43Z NCAAF / 2026-10-16 00:22Z NFL, lane live-winpct-blank, session 9e18a0e7]`

- **Rule (user decision 10-15, "Blank the live Win%"):** the pregame projection stays, labelled "pregame proj" / "Projected (pregame sim)". No pregame probability is shown on an in-play line unless a live re-sim priced the row. NFL + NCAAF only. MLB was excluded because it is in its postseason. Other sports keep the edge-only rule (#340).
- **Where:** `board_enrichment._enforce_live_edge_policy` / `_withhold_pregame_probability` (`LIVE_PROBABILITY_WITHHELD_SPORTS`). It moves `model_prob_over` to `sim_model_prob_over`, gives the reason, sets `pregame_on_live`, and reports `live_probability_withheld_rows`. It runs BEFORE `live_gameline_join` in `book_grid_artifact`. A live re-sim row then publishes its own number as `live_model_prob_over` (the Live column) and keeps `projected` as the pregame mean. `layer2_board._sim_direction_contradiction` and the `pregame_on_live` card column key on `pregame_on_live` alone. The page's cards carry NO projection dict, and it reads the embedded intelligence payload, not the shortlist API.
- **Measured (e5a87271, refresh-worker 23:36:42Z):**
  - NFL, SEA@DEN live: 114 of 114 rows withheld; 1,217 pregame rows untouched.
  - NCAAF: 6 live rows on the shortlist API at 23:43Z. On the page after the 6:47 PM build: 22 live plays, "Our sim has" 7 -> 0, "sim agrees 0, disagrees 0".
  - Before the change, 11,999 of 12,563 live-first NFL ledger rows on 10-11/10-12 carried the pregame probability; sims of 0.9-1.0 realised 0.458.
- **NOT YET LOADED:** the "pregame proj" label and the tag fix (6cd9eeb9 + 4a660b3e) are on the fleet checkout, but the running refresh-worker (pid 660548, started 23:36:42Z) predates them. They load at its next restart.

## [ncaaf-polymarket-spread-no-fair] 73 NCAAF SPREAD ROWS REACH THE BOARD WITH NO FAIR AND NO REASON, BECAUSE POLYMARKET ALONE QUOTES THEM AND PRICES BOTH SIDES AT ~98% — measured 2026-10-19 21:53Z, served board, cap defeated, 3,944 rows

`calibration_method: skipped_no_fair` on **73 rows**, all `ncaaf spreads|full`, all quoted by **polymarket and nothing else** (`books_quoting: 1`). Polymarket prices BOTH sides at the same deep-negative price — distinct prices **-9900 / -4900 / -3233 / -2400**, implied **0.96..0.99** each, **70 of 73** carrying the identical price on the opposing side from the same book. Implied sums **median 1.9600 (a 96% hold), all 73 above 1.5**. Control: the **344** sibling `ncaaf spreads|full` rows that DO have a fair sum to **1.0238**, and **0 of those 344 are polymarket-only**. **68 of 73 sit at ±0.5** — a moneyline wearing a spread's clothes.

- **The code is RIGHT, and the refusing hop is the DE-VIG BAND** (corrected 2026-10-19 after `fair-price-v2` landed `5410d7e9`; my first write said "no two-sided book", one hop too early). Polymarket DOES quote every side; `opportunity_signals._MIN_OVERROUND = 0.80` / `_MAX_OVERROUND = 1.60` (`:182`) refuse a **1.96** overround, so `consensus_fair_probability` returns nothing, no tier anchors, and the same-book fallback cannot help because the refused pair IS the same book. `fair-price-v2` classifies these `two_sided_devig_refused`.
- **THAT OPEN QUESTION IS NOW ANSWERED, AND MY LEAN WAS WRONG `[2026-10-19 22:5xZ, lane polymarket-side-price-mirroring]`. NOT mirroring.** The venue's own payload carries two distinct outcomes with two independently priced legs: `reports/intelligence/polymarket_us_games.json` (the shape `_polymarket_sides` consumes) holds **4,967 spread-shaped markets, 212 (4.3%) with BOTH legs >= 0.975** — this signature exists in the venue data before the board touches it. Polymarket overall is HEALTHIER than the books (57 complementary pairs, median sum **1.0295**; only 17 above 1.30), and the control is airtight: **854 complementary pairs across five conventional books, max 1.0983, ZERO above 1.30**. The rows are illiquid or far-dated markets with no two-sided book, whose absence the venue publishes as a cap-level ASK on each leg (`yes`/`no` are asks: sum median 1.06-1.08, near 1.0 on only 251 of 5,400; the stale far-dated captures have a MEDIAN sum of 1.9800). The board renders an ask as a price. `identical price on both sides` was never a signal — `fanduel` is identical on 122 of 243 healthy pairs. **The live question is now a PRODUCT one:** should a market with both legs at the cap be surfaced at all? Excluding it at INGEST drops the 73 before ranking instead of refusing them at the fair. Detail: `.syndicate/findings_2026-10-19_polymarket_side_price_mirroring.md`.
- **NOT an exposure.** `ev` is guarded on the same `fair` (`layer2_board.py:3329`) and `portfolio_commit` back-derives its fair FROM `ev_pct`, so `fair_probability` and `ev_pct` are **None on all 73** against a control of **3,871 present**. Unsizable.
- **The DEFECT is the silence:** `fair_method`, `fair_anchor_refusal` and `fair_anchor_refusals` are None/empty on all 73. Those record ANCHOR-TIER refusals only; **nothing emits a reason when consensus finds no two-sided book**, so an unevaluable row is indistinguishable from an unevaluated one. Owned by lane `fair-price-v2` (`_resolve_fair`); handed over 2026-10-19, no edit made from outside it.
- **The real cost is MEASUREMENT, not money:** 73 ranked `board_lane: opportunity` rows carrying up to **±33 points** of `model_edge_pct` inflate every coverage and model-edge census. This is what made NCAAF read as the worst market in the 2026-10-16 large-gap bug list.
- **FIXED AND SERVED 2026-10-20 `[lane board-implausible-book-upper-bound]`.** These rows are no longer RANKED. `select_shortlist` refuses a row carrying a model edge with no market fair and no market EV, counted as `rows_no_market_price` with a `sport|market` breakdown. Served board, cap defeated, read **13:38:43Z** off a build with `written_at` **13:36:24Z > restart 13:17:27Z**: rows matching the predicate and still ranked **20 -> 0**; `rows_no_market_price` **absent -> 20**; `rows_no_market_price_by_family` **absent -> ncaaf|spreads: 20**. **A FILTER ON SELECTION, NEVER ON FETCH** — the price stays in `book_prices` for the CLV join, per `book_shortlist`'s own rule, so a literal ingest drop was NOT made. Attribution is narrower than the row counts: the same restart activated `fair_unresolved_reason` and the next-day horizon anchor, so ranked-row deltas are not this lane's alone; `rows_no_market_price` is emitted nowhere else and is. Measurement: `deploys.md` 2026-10-20T13:17:27Z.
- Benign explanations RULED OUT from fields already on the row: `is_live` False, `game_state` and `market_state` `pregame`, `suspect_stale` False, on all 73. A late-game live -9900 would have been honest; these are pregame. All 32 games holding a no-fair row ALSO hold a with-fair spread row (32 of 32), so it is per-row, never a per-game outage.
- **A sibling finding of mine is WITHDRAWN:** 27 rows platform-wide whose two-sided implied sum exceeds 1.30 while carrying a fair and an `ev_pct` (several positive, max +2.37) are NOT evidence of a bad fair. `other_sides` is best-price-per-side ACROSS books while the fair is built PER book — the cross-book combination `_resolve_fair`'s own comment calls laundering. Detail: `.syndicate/findings_2026-10-19_ncaaf_skipped_no_fair.md`.

## [live-player-exit-gate] LIVE PLAYER-EXIT GATE -- a key player out of a live game refuses its live lines, his props and its in-play bets `[verified 2026-11-17, lane live-player-exit-gate, todo #814]`
- **Built, all nine sports (main):** detector `syndicate/features/shared/live_player_status.py` (ESPN summary; NHL api-web box; MLB statsapi `feed/live` via `exits_from_mlb_feed`). Each producer publishes `playersOut` per game and refuses the game's live lane `key_player_out` for an exit the engine does NOT model; a modelled exit (NBA/college foul-out the engine state carries, a soccer red card the sim applied) stays PRICED (user 11-16, "No, keep pricing").
- **Consumers (main):** board gameline join (MLB accepts only `live_mc` lanes, so a refused MLB game has none and `_carry_forward_live_state_lens` will not restore one); board props join (`live_projection_join` flags `player_out`; NBA's exits are read from `nba_live_resim.json` by `board_enrichment._exit_players_out`); in-play entries (`live_player_exit_hold.ExitHold`, all nine sports); `commit_portfolio` refuses an in-play row `key_player_out` on a failed game (every game line; a prop only for the out player).
- **Switch:** `SYNDICATE_LIVE_PLAYER_EXIT_GATE`; absent = ON.
- **LOADED (verified):** live-odds-worker pid 2925378 booted 23:55:09Z 11-16 -- `PLAYER_EXIT_TICK` read=11/11/5/1 live games for NCAAB/WNCAAB/NBA/NHL at 00:48-00:49Z 11-17, 0 refusals, 0 tracebacks. refresh-worker pid 4027303 booted ~15:47Z 11-17 on a head carrying the props join and the soccer board skip.
- **Portfolio refusal LOADED (verified):** refresh-worker pid 4049350 at 17:26:26Z 11-17 (the #790 TERM, BC-027 / BC-031), reloaded at 18:04:04Z (pid 4060729). Reading 18:44Z: today's plan has 0 `key_player_out` over 105 rows_in, with >= 1 in-play row reaching the loop. That is a null: no unmodelled exit occurred.
- **Real refusals (verified, deploys.md):**
  - **Foul-out flickers:** WNCAAB Talia Kemp (03:12:34Z 11-17), NCAAB Boogie Fland (23:48:50Z 11-18) and NCAAB Silas Demary Jr. (04:30:26Z 11-19) were each refused `key_player_out` for exactly ONE tick, then priced again once the engine state carried the fouls. The box shows the foul-out a tick early. No portfolio plan was built inside any of those windows.
  - **FIRST UNMODELLED exit, end to end (NCAAF):** Central Michigan QB Jadyn Glasser was replaced at 03:25:45Z 11-19 (pbp). The next tick (03:28:18Z) detected it, `NCAAF_LIVE_RESIM` refused the game `key_player_out` on 2 ticks until it went final, and the board's NCAAF live lines went from 5 projected to 0 (03:27:31Z -> 03:30:05Z).
  - **More real exits, end to end (deploys.md):** SOCCER Arsenal keeper Raya (11-21 18:58:38Z: board 6 -> 5, ExitHold fail); NBA BKN Traore (11-21 02:32:26Z, ESPN `injuries` list: board 5 -> 4, ExitHold fail, plan `key_player_out=15`) and UTA Jaxson Hayes (11-23 01:17:33Z: first tick after the stamp, board 5 -> 4, ExitHold fail, plan `key_player_out=4`); NFL MIN QB Kirk Cousins `replaced` (11-23 04:19:56Z, first tick: board index 1 -> 0, ExitHold fail; plan none because NFL live lines priced nothing before the exit -- distribution gate). `[verified 2026-11-23]`
  - **NOT VERIFIED:** NCAAB/WNCAAB (await CHANGE I), NHL (await CHANGE K), MLB, WNBA; the lift outside NCAAF; any player's own live props on a real exit. MLB 183 fleet feeds: 7 games (3.8%) had a starter injury exit (offline replay, not live).
- **Log shape:** NCAAF/NFL's `PLAYER_EXIT_TICK` carries no refused counter; the refusal count is in `NCAAF_LIVE_RESIM ... refusals_by_reason.key_player_out` (NFL: its own tick line). A watcher keyed on `refused_*=N` misses football.
- **NHL is BLIND on LIVE games; CAUSE VERIFIED 2026-11-21: the live api-web box carries `starter: null` for every goalie.** BUF @ WSH 2026020351 (11-20) and PIT @ NSH 2026020362 (11-21 23:26Z, Saros pulled for Annunen): every live `[nhl_live_resim] PLAYER_EXIT_TICK` read `players_out=0` and the games stayed priced. FINAL boxes carry the flag (5 of 5 changes caught in 47 finals 11-14..11-19). The fix (with no flagged starter, two goalies with ice time is a change) catches 11-21's change on the saved live box; rebased `dadf23fac` on branch `hold/nhl-live-goalie-fix`, NOT on main, QUEUED as CHANGE K of the 11-24 window batch (deploys.md 2026-11-21 23:26:13Z, main `e03d98a2c`).
- **Soccer quiet, not blind (2026-11-20):** the 2 MLS matches live 11-20 00-05Z had no red card or keeper change. The detector's scope is red card + starting keeper subbed off only.
- **Basketball injury exits: ESPN pbp carries no cue, but ESPN's NBA `injuries` list CAN stamp an in-game exit (Traore, 11-21 02:25Z, ~15 min after his sub-out; college summaries have no injuries list); an off-floor signal is BUILT, default OFF, QUEUED for the 11-24 window as CHANGE I (verified 2026-11-20/21, main 18293d6e0, 830300af1).** `live_player_status._off_floor`: a starter still off 15 game-min (NBA/WNBA) or 8 min into the 2nd half (all four leagues), not in foul trouble, margin <= 20, before the last 5 min, refuses as `key_player_out` reason `off_floor`. Holdout finals: NBA 98 games precision 0.67, 0.16% false-refused game-minutes; NCAAB 0.76 / 0.39%; WNCAAB 0.74 / 0.39%; WNBA unmeasured. Switch `SYNDICATE_LIVE_EXIT_OFF_FLOOR` (absent = OFF); turning it on is a betting change: queued for the 11-24 window (user "Yes, 11-24 window"). NOT on the fleet yet.

## [live-endgame-freshness] LIVE RE-SIM NUMBERS IN THE LAST 5% OF A GAME: THE STATE IS 1.5-2.5 MIN OLD BY CADENCE, AND AN END-GAME FRESHNESS GATE IS ON MAIN IN SHADOW `[verified 2026-11-18, lane live-resim-endgame-staleness, todo #836]`

- **The age is the producers' loops** (fleet live evidence log 11-09..11-14; new-state gap p50 / p90):
  - NBA 151 / 186 s: a tick, then `nba/live_resim.py` `_interval_seconds` 120 s.
  - NCAAF 154 / 342 s: refresh-worker's main-loop cycle (the 75 s floor does not bind; realised p50 142 s), on a live-state record up to 120 s old (lag p50 40 s).
  - NHL 91 / 128 s: the serial live-lens loop, then a 60 s wait.
  - The live evidence log (30 s poll) caught every tick and adds no age.
- **Who reads a re-sim number late:** no live-money order (Kalshi / Polymarket entries refused after kickoff, `SYNDICATE_EXECUTION_KALSHI_PREGAME_ONLY` unset = ON; the in-play program prices from the book median). The board's live edges, the rail flag, the paper books and the engine experts do.
- **On main, shadow when unset** (`SYNDICATE_LIVE_ENDGAME_FRESHNESS`; `3a04f43b0`, `18d036bef`, `52e68382a`): a full-game NBA / NCAAF / NHL lane in the last 5% or overtime whose state was read > 30 s earlier is withheld (`live_state_stale_in_endgame`) under `on`. Shadow prints `LIVE_ENDGAME_FRESHNESS` per build. NOT loaded on any role as of 2026-11-18 12:55 PM CST; `on` is a betting change (window only, earliest 2026-12-08).
- Findings `.syndicate/findings_2026-11-18_live_resim_endgame_staleness.md`.

## [board-build-clv-cost] THE BOARD BUILD'S ONE SLATE-QUADRATIC IS THE CLV JOIN, ~65 s OF A SATURDAY BUILD p50 `[verified 2026-11-29 on fleet logs 11-23..11-29 + an offline A/B on the fleet data root, lane layer2-board-slate-cost, todo #872]`

- `board_publication` p50, 12:30-6 PM CST: 183 s Mon 11-23 -> 349 s Sat 11-28 (builds 63 -> 23). The shortlist's +54 s is O(rows) at a 1.24x slower host CPU-second; the one quadratic is CLV.
- `clv_join.compute_clv_for_date` runs per sport twice a build in the board child: `pipeline/portfolio_commit.py:2578` (today's orders, via `order_clv.clv_for_orders`) and `paper_settlement.py:1156` (today, yesterday and every straggler date 1-5 days old, the WHOLE date-sport to mark 1-10 orders). The settlement copy sits in the UNSPANNED part of `board_publication`, after the `portfolio_commit` span.
- CLV seconds per build, commit / settlement p50: Mon 5.9 / 3.9, Sat 33.1 / 32.3 (settlement p90 158.8), Sun 11-29 19-21Z 53.4 / 63.9.
- The quadratic: `clv_join.py:1423-1452`, the same-book alternate loop walks every odds-history market per started key-unresolved game-line opening (11-24 soccer: 4,993,380 key parses, 0 matches). An index of (event, market, segment) gives identical rows on 8 fleet date-sports and cuts today's soccer call 18.9 -> 7.1 CPU-s. NOT BUILT; design + pre-registered prediction in `findings_2026-11-29_layer2_board_slate_cost.md` section 7.
- Settlement's straggler-date calls are mostly the quote fallback (every shard from the date to today, 20-40 s a call), which the index does not touch.
