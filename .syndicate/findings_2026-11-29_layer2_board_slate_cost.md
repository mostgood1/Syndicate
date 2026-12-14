# Findings — why the Layer 2 board build doubles on a big slate (todo #872, lane `layer2-board-slate-cost`)

Written 2026-11-29 ~2:25 PM CST (20:25Z). Session 90c0d2fb. Everything here is read-only: fleet
`refresh-worker.log{,.1..5}` (11-23 12:03Z .. now) and offline replays on the fleet's data root at nice 19 /
idle IO, from this lane's worktree code, with every writer refused at its source module and no store address
(learnings 2026-11-28 FORBIDDEN). Nothing was loaded, no env changed, no role touched.

Readers (all under `C:\tmp\l2cost\`, run as `cd /c && MSYS_NO_PATHCONV=1 wsl -- nice -n 19 ...`):
`span_days.py` (span medians per day), `l2_phases.py` (shortlist phase split), `bp_timeline.py` (the whole
`board_publication` window cut at child-only markers), `clv_days.py` + `clv_per_build.py` (every
`[clv_join] CLV` call by phase), `prof/clv_count.py` (loop work counted, no profiler), `prof/clv_ab.py`
(shipped `compute_clv_for_date` vs the same source with ONE loop indexed, full reports compared).

## 0. The premise, re-derived (the 11-21 logs have rotated away)

The brief's numbers were Thu 11-19 / Fri 11-20 / Sat 11-21. Those logs are gone (oldest line 11-23 12:03Z),
so the same clock window, **12:30-6:00 PM CST (18:30-24:00Z)**, was re-read on six later days. Saturday 11-28
is rivalry week (big NCAAF + NCAAB + soccer). Medians, n = full builds:

| day | builds | build wall | build cpu | `board_publication` |
|---|---|---|---|---|
| Mon 11-23 | 63 | 181.3 | 151.0 | 183.2 |
| Tue 11-24 | 65 | 184.2 | 154.6 | 185.0 |
| Wed 11-25 | 58 | 217.9 | 185.3 | 220.8 |
| Thu 11-26 | 61 | 220.3 | 196.6 | 222.5 |
| Fri 11-27 | 35 | 286.7 | 254.1 | 290.4 |
| **Sat 11-28** | **23** | **344.6** | **308.3** | **348.7** |

Same shape as 11-21 (CPU-bound, ~1.9x Mon). **A host clock factor rides on everything:** the shortlist's own
fixed-work counter (`BOOK_QUOTES_LATEST_STATS` miss CPU per raw quote row) is 5.8 us Mon -> 7.2 us Sat
(**1.24x**), so ~24% of any stage's Saturday growth is the slower CPU-second (learnings 2026-11-18 L-d), not code.

## 1. Where the 166 s went — the whole `board_publication` window, Mon 11-23 -> Sat 11-28 (medians, s)

| segment (child-only markers) | Mon | Sat | delta | what it is |
|---|---|---|---|---|
| start -> overview span exit | 8.3 | 22.7 | +14.4 | `build_intelligence_overview` (NCAAF `sport_branch` 5.9 -> 9.7, n 19 / 9) |
| `layer2_shortlist_build` | 78.3 | 132.1 | +53.8 | section 2 |
| `kalshi_odds_refresh` | 41.3 | 46.6 | +5.3 | ~ the clock factor |
| `kalshi_board_join` | 3.9 | 3.7 | 0 | |
| **portfolio_commit start -> `PLAN_WRITTEN`** | **9.8** | **40.2** | **+30.4** | **CLV of today's orders (section 3)** |
| PLAN_WRITTEN -> venue joins -> span exit | 8.6 | 10.9 | +2.3 | |
| paper/live executions (5-7 venues) | 13.5 | 23.3 | +9.8 | `execute_portfolio.run_execution` x venues |
| **SETTLEMENT_STRAGGLERS -> decision_record** | **10.4** | **41.2** | **+30.8** | **CLV of straggler dates (section 3)** |
| decision_record -> end | 4.1 | 7.7 | +3.6 | |

Read: the brief's `portfolio_commit` 20 -> 61 s is almost all ONE thing, and a second copy of the same thing
sits in the UNSPANNED part of `board_publication` after it (settlement), which no stage line names.

## 2. `layer2_shortlist_build` 78 -> 132 s: diffuse, O(rows) at a slower clock — no single lever

Phase split (`l2_phases.py`; markers GAME_CHIPS_PUBLISHED, per-sport LIVE_GAMELINE_JOIN / POPULATION,
VENUE_REPRICE, MARKET_GONE_*, STALE_ROW_CAUSE, SOCCER_CONTEXT_CACHE), medians Mon -> Sat, s:
pre (correlation, row context, chips) 4.2 -> 7.9; per-sport grid read + enrichment: soccer 13.6 -> 25.0
(grid rows 17,050 -> 28,139), NCAAF 2.8 -> 10.9 (1,260 -> 8,503), NCAAB 3.3 -> 5.6, NFL 3.3 -> 4.7;
`build_layer2_rows` all sports ~9 -> ~12; venue fan-in 8.3 -> 11.6; select + market-gone 3.6 -> 5.8;
cards (`layer2_rows_to_board_cards`, `pipeline/layer2_shortlist.py:2141`) 12.8 -> 13.7; writes 2.6 -> 3.8.
Per row the enrichment costs about the same or less on Saturday once the 1.24x clock is taken out (NCAAF 2.2
-> 1.3 ms/row; soccer 0.80 -> 0.89). **H1 (rows) holds here; H2 (quadratic) does not.** Not pursued further.

## 3. THE QUADRATIC: `clv_join.compute_clv_for_date`, run per sport on every build, twice

**Callers in the build** (board child, every full build):
- `pipeline/portfolio_commit.py:2578` -> `order_clv.clv_for_orders(dated_orders, date=today)` ->
  `compute_clv_for_date(today, sport)` for each sport the orders touch (`order_clv.py:400`). Output:
  `plan["order_clv"]` aggregates ("stage C's gate input"), computed AFTER positions are chosen.
- `paper_settlement.settle_orders` (`paper_settlement.py:1156`) -> the same, for TODAY, yesterday and every
  SETTLEMENT_STRAGGLERS date (orders 1-5 days old still unsettled; 11-28 listed 11-23..11-26 with 1-10 orders
  each). Each straggler date recomputes its WHOLE date-sport (5k-17k openings) to mark a handful of orders.

**Per-build CLV seconds** (`clv_per_build.py`, sum of the gaps before each `[clv_join] CLV` line):

| day | commit p50 / p90 | settlement p50 / p90 |
|---|---|---|
| Mon 11-23 | 5.9 / 8.3 | 3.9 / 18.2 |
| Fri 11-27 | 10.9 / 15.0 | 17.0 / 67.4 |
| **Sat 11-28** | **33.1 / 42.5** | **32.3 / 158.8** |
| Sun 11-29 19-21Z (NFL + soccer) | 53.4 / 67.4 | 63.9 / 63.9 (n 3) |

Saturday soccer alone: 19.2 s in the commit phase at 2,264 resolved openings, against 1.3 s at 751 on
Monday (openings 6,869 vs 6,330: **14x the time per opening, H2 SUPPORTED**). One settlement pass today
(20:11:02 -> 20:16:00Z) spent ~5 min on dates 11-24..11-29.

**The code that scales (H2a, written into the lane before this test):**
`syndicate/features/shared/clv_join.py:1423-1452`. For every opening whose game has started, whose own key
has no close in the odds history, that is a game line and carries `book_prices`, the "prefer a genuine
same-book pair" loop walks **every market key of the sport's odds history** (`for market_key, alternate in
markets.items()`) and re-parses each key string, to find the few entries of the same (event, market,
segment). An index of exactly that tuple is built 30 lines above (`by_event_market`) and not used here.
Cost = (started, history-missed game-line openings) x (markets). Both factors grow with the slate and through
the day, which is why it is invisible on a Monday and dominant on a Saturday evening.

Counted on the fleet's files (`clv_count.py`, no profiler): 11-24 soccer (a straggler date, everything
started): **3,780 openings enter the loop, 0 of them ever match, 4,993,380 key parses** (each walks all 1,321
markets) ~ 23 s, against the fleet's own logged 22.0 s for that call on 11-28.

**Two more costs in the same calls, both O(slate):**
- `load_openings` parses the date's WHOLE opening ledger (all sports; 38-71 MB JSONL, 51k-68k records) on
  each per-sport call: 0.3-1.9 CPU-s a call here, x 6-12 calls a build.
- The quote fallback (`_quote_closes_for_openings`) for a straggler date reads every quote shard from the date
  to TODAY (11-24 soccer: shards 11-24..11-29, 1.87 M rows): 20-37 CPU-s a call here, the fleet's
  `CLV_QUOTES_FALLBACK seconds` 25-40 s on today's straggler soccer calls. This is most of settlement's cost.

## 4. The exact fix measured: index the same-book alternate loop (A/B on fleet dates)

`clv_ab.py` runs the shipped function and the same source with only that loop replaced by a per-call, lazily
built `(event_id, market, segment) -> [(bookmaker, state)]` index in `markets` order (same candidates, same
order, same first-match break). CPU-s at nice 19 on a host at load ~21 (12 vCPU), so absolute numbers run ~2x
the board child's; the RATIO is the claim:

| date / sport (now) | base cpu | indexed cpu | reports |
|---|---|---|---|
| 11-29 soccer (now, live) | 18.87 | **7.12** | rows identical (0 changed / missing / reordered); only openings appended to the live ledger between the two runs differ |
| 11-29 ncaab (now) | 3.02 | **1.46** | identical |
| 11-29 nfl (now) | 3.22 | 3.63 | identical (props: player rows skip the loop) |
| 11-28 soccer @ 19:02Z | 9.09 | 7.34 | identical |
| 11-28 ncaab @ 19:02Z | 4.97 | **2.61** | identical |
| 11-28 ncaaf @ 19:02Z | 6.08 | 6.62 | identical |
| 11-24 soccer (straggler) | 27.68 | 25.73 | rows identical; `rows_parsed` +335 = today's live shard grew between runs |
| 11-24 ncaaf (straggler) | 14.32 | 12.61 | identical |

So the index removes the quadratic exactly. On today's live soccer it is ~62% of the call; on straggler dates
the quote fallback dominates and the index saves 2-15 CPU-s of 28-54.

## 5. The bigger exact-candidate lever, not yet proven: scope CLV to the orders' keys

Both build callers need CLV only for their ORDERS (~250 today; 1-10 per straggler date) but compute it for
every opening of the date-sport (5k-17k) and read every quote shard those openings touch.
`clv_for_orders` reads only `rows` / `unresolved_rows` by key (`order_clv.py:421-431`), so restricting
`compute_clv_for_date` to the orders' opening keys should give the same answer per order. One known edge makes
it not exact by construction: in `_quote_closes_for_openings` a quote row with no `commence_time` takes its
GROUP's kickoff from the last opening inserted for that group (`groups_by_date`), and a subset can change which
opening that is. It needs a fleet replay of `clv_for_orders` (scoped vs not) over real orders before it is
proposed as identical.

## 6. Ownership

`clv_join.py`, `order_clv.py` and `paper_settlement.py` are held by OPEN lane `clv-fair-close` (session
69d80317; code landed `ed8f85d50` and loaded 11-27; owes readings only). Any fix here is a LOAN of one region,
which needs that owner's or the user's yes. Asked of the user 2026-11-29 ~2:30 PM CST; the user answered "Loan: index loop only (Recommended)", recorded on main `d04f03da7` (this lane's `Files:` + a loan note in `clv-fair-close`).

## 7. The fix, designed (NOT BUILT), and its PRE-REGISTERED prediction (written 2026-11-29 20:42Z = 2:42 PM CST, before any build or load)

The session was handed off by the user's ownership change before the build. Design, for the next driver:

- `clv_join.py`: `SAME_BOOK_INDEX_ENV = "SYNDICATE_CLV_SAME_BOOK_INDEX"`, `same_book_index_enabled()` (truthy 1/true/yes/on; absent = off).
- `_same_book_alternate_index(markets)`: (event_id, market, segment) -> [(bookmaker, state)] over every Mapping state, keys parsed by the scan's OWN expressions (`dict(part.split("=", 1) ...)`, `.strip()`, `.lower()`, `_key_segment`), in `markets` order, NOT filtered on the `event_id=` prefix (the scan is not).
- In `compute_clv_for_date`: `if same_book_index_enabled():` iterate the lazily built index's entry for `event_key` with the same body (`our_price` -> `resolve_close` -> stamp `same_book`, `matched_bookmaker`, `open_price_override` -> break); `else:` the shipped loop VERBATIM. The prototype that proved it is `C:\tmp\l2cost\prof\clv_ab.py` (source-transformed copy).
- One new line in both modes, never a report key: `[clv_join] CLV_SAME_BOOK date= sport= mode=on|off entries=<openings that entered the loop> markets=<len(markets)> seconds=<time in the loop>`. Off it is the baseline (work ~ entries x markets); on it is the reachability marker.
- Tests (new `tests/test_clv_same_book_index.py`): off != on (patch the scan to count iterations: > 0 off, 0 on); identical reports off vs on on fixtures with two books on one event, a second segment, a key not starting `event_id=`, a non-Mapping state, and two qualifying books (the first in `markets` order must win); existing `tests/test_clv_join*.py` pass in both modes.
- Betting change: landing default-off = no (one log line). Switching it on = YES (it moves the board build's cadence, which times every live bet) -> a betting-change window, the user's yes.

**PRE-REGISTERED PREDICTION for the first busy Saturday after it is switched on** (same clock window 12:30-6 PM CST; baseline Sat 11-28 above; readers `clv_days.py` + `clv_per_build.py` + `bp_timeline.py`; comparable only if >= 20 games are live and the `BOOK_QUOTES_LATEST_STATS` us/row clock factor is within 0.8-1.25 of 7.2 us -- otherwise CONFOUNDED):

- P1 reachability: every `[clv_join] CLV_SAME_BOOK` line reads `mode=on`; no `ORDER_CLV_FAILED` or `SETTLEMENT_FAILED` line the off days did not have.
- P2 commit-phase CLV per build p50 <= 25 s (baseline 33.1 s); soccer's commit-phase call p50 <= 12 s (baseline 19.2 s).
- P3 settlement-phase CLV: its cost is mostly the quote fallback (section 3), so the registered expectation is only 2-15 s less per straggler soccer call and a per-build p50 lower by >= 5 s.
- P4 `board_publication` p50 lower by >= 10 s against the comparable baseline, with the build count stated.
- P5 identity: `ORDER_CLV` `resolved` / `same_book_n` / `same_book_avg_clv_pct` on the first build after the switch equal the last build before it within one cycle's drift (no step change).
- FALSIFIED if P2 reads > 28 s with the clock factor in range, or if any P5 field steps at the switch.

## 8. BUILT 2026-12-02 (default off, not loaded) — the section 7 design, as code

Driver: project thread "Cut Saturday board slate build cost" (cloud session, coordinator's spawn 2026-12-02
21:57Z under board-memory-owner's 12-02 sweep). Branch `claude/project-thread-gyxnuh`, draft PR.

- `clv_join.py`: `SAME_BOOK_INDEX_ENV = "SYNDICATE_CLV_SAME_BOOK_INDEX"`, `same_book_index_enabled()` (absent =
  off), `_same_book_alternate_index(markets)` parsed by the scan's own expressions over Mapping states only, NOT
  filtered on an `event_id=` prefix, in `markets` order. In `compute_clv_for_date` the `on` branch iterates the
  lazily built index entry for `event_key` with the scan's body; the `off` branch is the shipped loop with its
  body unchanged (only an entry counter and a perf_counter around it). One new line per call, both modes:
  `[clv_join] CLV_SAME_BOOK date= sport= mode=on|off entries= markets= seconds=`.
- Tests: `tests/test_clv_same_book_index.py` (13). Reachability: off walks `markets.items()` 1 + entries times,
  on 1 + 1 with the index built once (and never when no opening enters). Parity: whole report equal off vs on
  on a fixture with a non-Mapping state, a post-kickoff (no-close) qualifying book ahead of the winner, a key not
  starting `event_id=` (it wins), an h1 segment key (only the h1 opening takes it), two qualifying books (first
  in order wins). Five same-book tests of `test_clv_join.py` re-run in both modes. 325 CLV tests pass with the
  switch absent and with it `1`; 1,185 tests that import clv_join / order_clv / paper_settlement pass (off).
- Classification: landing = `betting change: no`. Switching ON = YES (board cadence), section 7's prediction
  stands unchanged as the load's pre-registration. The off-mode `CLV_SAME_BOOK` line also gives the baseline
  (entries x markets, seconds) from the first ff that carries the code, before any switch.

## 9. The adopted child-slowdown lead (11-29, "a respawned board child slows to 811 s within 2 h") — READ 2026-12-02

Read-only reading on the fleet (Remote Control session on ClarkAndAddison, nice 19, scratch under
`C:\tmp\l2cost\child\`: `child_builds.py` -> builds.json, `verdict.py`, `trend.py`, `gaps.py`, `l2lines.py`).
Logs `refresh-worker.log{,.1..5}` reach back to 11-25 15:44Z (~1.5 days a file), so 11-29 is whole.

**Hypothesis H-CHILD (written into the lane before the test):** the slow builds are settlement straggler CLV +
commit CLV, not a heap climb. **FALSIFIED** on its own first criterion: in the 9 builds >= 500 s on 11-29
18-24Z, CLV is **34%** of the excess over that evening's 354 s median (26% counting only CLV above its own
median); the bar was 50%. **The memory-climb alternative is not supported either.**

| end Z | uptime min | wall s | excess | commit / settlement CLV (quote fb) | CLV share | shortlist s (med 154) | us/row (med 8.7) | RSS start/peak GB |
|---|---|---|---|---|---|---|---|---|
| 18:38 | 117 | 1248 | 894 | 71 / 473 (310) | 61% | 354 | 16.7 | 4.2/4.6 |
| 19:30 | 30 | 760 | 406 | 68 / 0 | 17% | 317 | 23.9 | 3.4/4.4 |
| 19:54 | 57 | 662 | 308 | 67 / 64 (19) | 43% | 241 | 15.5 | 3.9/4.0 |
| 20:16 | 76 | 818 | 463 | 53 / 308 (171) | 78% | 239 | 17.0 | 4.0/4.1 |
| 21:09 | 108 | 2097 | 1743 | 39 / 25 (10) | 4% | 1875 | 9.8 | 4.2/4.5 |
| 21:29 | 3 | 660 | 306 | 53 / 284 (167) | 110% | 124 | 9.2 | 2.2/3.5 |
| 22:57 | 26 | 740 | 385 | 69 / 16 | 22% | 402 | 17.0 | 3.1/3.6 |
| 23:24 | 50 | 892 | 538 | 44 / 19 | 12% | 586 | 17.1 | 3.5/3.9 |
| 23:46 | 75 | 734 | 380 | 42 / 125 (66) | 44% | 392 | 18.2 | 3.9/4.3 |

Totals: excess 5,423 s; CLV 1,821 s (commit 506, settlement 1,315, of which quote fallback 756); shortlist above
its median 3,146 s (58%).

1. **Settlement straggler CLV** explains 3 of 9 (18:38, 20:16, 21:29); the quote fallback is ~55-65% of it, and
   it is dear on a FRESH child's first build (106 s at 6 min uptime, 284 s at 3 min, 108 s at 3 min): a
   per-process cache that starts cold on every respawn. The section 8 index does not touch this.
2. **The other 6 are the shortlist on a ~2x slower host** (per-row clock 15-24 us vs 8.7 median; wall tracks the
   clock, Spearman +0.42..+0.88; the PARENT slowed in the same windows, MLB home context 529 s at 20:54Z).
   Host contention, not this child's code.
3. **[WITHDRAWN in section 10: a process-wide stall, not a recent-matchup overrun]** **21:09Z (the lead's 20:34:44Z build still running): 2,097 s at a NORMAL clock**, 1,872 s in
   `layer2_shortlist_build`, ~1,670 s between MARKET_GONE_REFERENCE and SOCCER_CONTEXT_CACHE; 1,693 CPU-s.
   Recent-matchup budgets (20 s) logged soccer 98.6, **nba 442.6**, soccer 132.4 s. The budget is checked only
   BETWEEN calls (`syndicate/features/shared/layer2_row_context.py` `spent >= budget` before
   `prop_recent_matchup_text`), so ONE slow call overruns it without limit. New lead, not CLV, not memory.

**RSS:** each child climbs ~2.2 GB at boot to 3.5-4.5 GB within ~30 min, then levels, whatever the wall does
(rho wall vs RSS at start -0.04; vs uptime +0.01). The 18:47Z respawn was a drain exit (rc 0).

**Does it repeat? No.** 11-30 18-24Z 63 builds p50/max 229/416 s; 12-01 18-24Z 95 builds 131/209 s; 12-02
00-06Z 60 builds 195/333 s; 12-02 12-23Z 110 builds 166/510 s (the one > 500 s is a fresh child's first build).
RSS 3.6-4.0 GB at start, wall vs RSS rho -0.22..-0.45. CAVEAT: lighter days, no stragglers after 11-29 but one
11-30 date on 12-01, so they rule out a memory ratchet and do NOT re-test the CLV load.

**Leads (not built; outside this lane's loan):** (a) make the recent-matchup budget bound a single call (or log
per-call outliers): one NBA overrun cost 442 s. Area board (layer2_row_context is shortlist code). (b) warm,
persist or scope the settlement quote-fallback across a child respawn (~100-280 s once per respawn); that is
`clv_join._quote_closes_for_openings` / `paper_settlement`, held by `clv-fair-close`, not lent.

## 10. CORRECTION to section 9 point 3, and the recent-matchup replay — 2026-12-02

**Section 9 point 3 is WITHDRAWN as stated.** Hypothesis H-MATCHUP (written before the test: one cold, slate-sized
read inside `prop_recent_matchup_text` runs ~400 s) is **FALSIFIED** by a replay (fleet SHA 190ab973 via
`git archive`, unchanged since 11-27; writes and sockets refused in-process; nice 19; readers under
`C:\tmp\l2cost\matchup\`):

- The board's own 11-29 prop rows (`decision_records/2026-11-29.pregame_lines.jsonl.gz`), one shared
  `build_read_cache` as `layer2_row_context` does: NBA n 1,884, median 5.9 ms, p99 9.0 ms, max 2,304 ms (the
  FIRST call: the cold `_box_index` over 168,484 box rows, `basketball.py:255`), slate 13.5 s. Soccer n 4,829,
  median 13.6 ms, p99 28 ms, max 1,755 ms (each league's first row: `soccer.py:744 _match_log_index`), slate
  62 s. 12-01 the same (not date-specific).
- **The "nba 442.6 s" was a process-wide stall:** refresh-worker.log got NO line from any thread of either
  process for 520.8 s (20:44:28 -> 20:53:09Z), including the parent's ~2 s MEMORY_WATCHDOG, while web logged
  WORKER TIMEOUTs (20:47, 20:49) and a WEB_LOOP_STALL, and live-odds-worker logged low_headroom 580-1,220 MB
  over its ceiling (20:40-20:57Z). The build's off-CPU time (2,092 wall - 1,693 cpu = 399 s) is about that
  stall. The soccer 132.4 s line follows two refresh-worker-only gaps (103.6 s, 127.5 s, 20:57:47-21:01:41Z).
  Cause NOT proven; VM memory pressure is the leading candidate (15.7 GB RAM, 4 GB swap, no PSI for 11-29).
- **The BUDGET_SPENT line names no caller.** The in-play overlay calls the same function in the refresh-worker
  PARENT's book-grid tick with a 20 s budget (`book_grid_artifact.py` `_INPLAY_EVIDENCE_SECONDS_DEFAULT = 20`)
  and a fresh read cache every tick; NFL hits at exactly 20.0-20.1 s several a minute fit the overlay. So
  "674 s of the 21:09 build was recent-matchup overruns" is unproven: those lines may be the parent's.
- Unexplained by the replay: nhl 100.9 s at 19:42:33Z and soccer 98.6 s at 20:40:35Z (no log gap > 9.2 s before).

**Built (log only, betting change no), on PR #152's branch:** `RECENT_MATCHUP_BUDGET_SPENT` now carries
`budget=` and `budget_source=caller|table`, and one call >= 5 s prints `RECENT_MATCHUP_SLOW_CALL sport=
budget_source= player= market= wall_s= cpu_s= spent=` (thread CPU: cpu << wall = a stall, cpu ~ wall =
compute). Text and budget behaviour unchanged; tests in `tests/test_book_grid_overlay_starvation.py`.

**No cap, index or cache key is warranted** (warm 6-14 ms; a per-call cap cannot preempt a frozen process).
Leads: (c) the overlay rebuilds the cold NBA box index (~2.3 s) and soccer match-log indexes (~1-2 s) every
tick because its read cache is new each tick (lane #790 / overlay owner); (d) a refresh-worker-wide freeze
11-29 20:44:28-20:53:09Z: log `/proc/pressure/memory` in MEMORY_WATCHDOG so the next one can be attributed
(fleet ops).

## 11. Queued for the 12-08 window — the load's pre-registration (written 2026-12-03 ~03:50Z = 9:50 PM CST 12-02, BEFORE any load)

Amyn pressed "Add it to 12-08" (project chat card, relayed 2026-12-03 03:44Z). That is an ADD, not a LOAD YES: the
load still needs Amyn's own 12-07 `LOAD YES` line under this item's letter in `.syndicate/window_2026-12-08_batch.md`.

- **Line:** APPEND `REFRESH_WORKER__SYNDICATE_CLV_SAME_BOOK_INDEX=1` (the board child is refresh-worker's; web and
  live-odds-worker stay absent = off, and their CLV reports are identical either way). REQUIRED: PR #152's code on
  `origin/main` (merge no earlier than 05Z 12-04). Kit + after-up reader: `C:\tmp\w1208_clvindex\` (sha16s recorded in
  lane `layer2-board-slate-cost` when built; handed to lane `window-1208-batch` for its letter and rehearsal).
- **Betting change: yes** (board cadence). It rides the batch's one count restart.
- **Revert:** remove the line, then a drained down/up (absent = off = the shipped scan).

**Prediction (section 7's P1-P5 stand as registered; these make them concrete for the first Saturday after the load,
12-12, 12:30-6 PM CST, against Sat 11-28; same readers; CONFOUNDED unless >= 20 games live and the
`BOOK_QUOTES_LATEST_STATS` us/row clock factor is within 0.8-1.25 of 7.2 us; with the 11-29 host-stall finding
(section 10), builds that overlap a refresh-worker log gap > 60 s are excluded and counted):**

- P1 reachability: after-up reader `T_LOADED_MET` (every `CLV_SAME_BOOK` line `mode=on`), no new
  `ORDER_CLV_FAILED` / `SETTLEMENT_FAILED`.
- P2 commit-phase CLV per build p50 <= 25 s (11-28: 33.1 s); soccer commit-phase call p50 <= 12 s (19.2 s). The ON
  line's `seconds` per call should read under 10% of the same sport's pre-load OFF `seconds` at a comparable
  `entries x markets`.
- P3 settlement-phase CLV per build p50 lower by >= 5 s (the quote fallback dominates and is untouched here; lane
  clv-fair-close may change it, which would CONFOUND P3: stated, not guessed).
- P4 `board_publication` p50 lower by >= 10 s against the comparable baseline, build count stated.
- P5 identity at the switch: `ORDER_CLV` `resolved` / `same_book_n` / `same_book_avg_clv_pct` on the first build
  after the up equal the last build before within one cycle's drift.
- **P6 identity by replay (new):** on a fleet date-sport from the week after the load, `compute_clv_for_date` run
  OFF and ON from the loaded code (offline, nice 19, writers refused) gives identical reports except rows appended to
  live files between runs, as in section 4's 8 cases; and the board's plans are unchanged in content: the
  switch reaches no row selection or stake (it changes only the time taken to produce the same `order_clv`).
- FALSIFIED if P2 reads > 28 s with the clock factor in range, if any P5 field steps, or if P6 finds a differing
  report row.

## 12. Lead (c), the in-play overlay's per-build cold index — MEASURED 2026-12-03 ~17:15Z, NO CACHE

Read-only (Remote Control on ClarkAndAddison, nice 19; scratch `C:\tmp\l2cost\overlay\`; logs 11-27 01:07Z ..
12-03 17:15Z). Hypothesis H-OVL (written before the test): the cold rebuild of the NBA `_box_index` and soccer
`_match_log_index` in every overlay build (fresh read cache per build, `inplay_overlay_row_context`) is material.
Falsified if < 5% of the book-grid tick's work or < 60 CPU-s per live hour. **FALSIFIED.**

- `[book_grid] INPLAY_OVERLAY`: NBA 2,260 builds over 40 live hours (50-67/h), `evidence_s` median 1.4-1.9 s
  (p90 2.5-5.0), 15 at the 20 s budget; soccer 2,881 builds / 59 h, `evidence_s` 0.0-0.4 s; NHL, NCAAB, WNCAAB,
  NCAAF ~0. Evidence is ~47-49% of NBA and soccer overlay time. `BOOK_GRID_TICK` work per tick: daily median
  2.3-10.2 s, p90 11.5-32.4 s; ticks 17-24 s apart; 2,049 s of tick work per NBA live hour.
- Cold cost bound: NBA builds with evidence, `evidence_s` p10 1.3 s, so the cold rebuild is <= ~1.3 s a build
  (the box-index walk alone on parsed CSVs: 1.20 s in a replay). Soccer <= ~0.3 s.
- Saving: NBA <= ~55-58 CPU-s per live hour (~2.8% of tick work); soccer <= ~6 CPU-s/h.
- Cost of a cross-build cache: the NBA box index is **103 MB** resident in the refresh-worker parent (2.24 GB now),
  the process that froze on 11-29. Not worth ~1.5% of one core. Also, `boxscores_history.csv` is rewritten
  intraday, which invalidates the signature.
- Replay overran its 30 CPU-s cap (42 CPU-s, nice 19, 17:15Z, outside the #880 window); soccer replay skipped.

**New lead (memory, area board):** each NBA overlay build peaks at ~450 MB in the parent: `common.iter_csv` keeps
every parsed box CSV row in the read cache (**345 MB**) plus the 103 MB index; the replay's RSS rose 481 MB.
Building the index while streaming, or not retaining parsed rows that only the index reads, would cut that peak
at no CPU cost IF no other reader in the same build re-reads those rows (`basketball.py` has four
`C.iter_csv` call sites; unverified). Replay-measured only; a lead, not a finding.

## 13. `SYNDICATE_PROP_EVIDENCE_BOX_INDEX_STREAM` measured — H-STREAM CONFIRMED (2026-12-03 17:29Z)

Hypothesis (written before the test): with the switch on, one NBA overlay-sized evidence pass peaks >= 250 MB lower,
index unchanged, text identical; falsified if < 150 MB or any text differs. Read-only replay of `75e22a370` (git
archive, fleet data root, nice 19, 52 CPU-s), two fresh processes, the same 40 NBA prop rows from the 12-02 grid,
one shared read cache:

| | off | on |
|---|---|---|
| peak RSS above baseline | 449 MB | **135 MB (-314 MB)** |
| parsed CSV rows held in the cache | 168,743 (5 files) | 30 (1 small file) |
| box index | 103.0 MB, 168,712 rows / 1,228 keys / 6,773 games | identical |
| texts | 40 non-empty | **0 differ** |
| CPU | 21.9 s | 8.9 s (cold-process; per-build saving on the fleet smaller, not measured) |

Off-arm cache clear + `malloc_trim` returned only 176 MB, so on the fleet part of each build's off-arm peak likely
stays in the parent's RSS. Not a betting change (identical text). Load = `REFRESH_WORKER__SYNDICATE_PROP_EVIDENCE_
BOX_INDEX_STREAM=1` (+ web if its Ask / overlay builds evidence) on a drained down/up at a quiet slot under
board-memory-owner's calendar (a refresh-worker restart kills an in-flight MLB sim); Amyn's yes first.
Prediction for that load: refresh-worker parent RSS p50 over live NBA evenings lower by >= 150 MB against the
week before, same `[book_grid] INPLAY_OVERLAY` evidence counts.

### 13a. Load reading, 2026-12-08 05:34Z (read-only; loaded 12-06 07:11:10Z, deploys.md, with #880/#156 env and #158 code)

- Reachability: the key is on refresh-worker only (env file line, role env, /proc of pid 558); after-up `BS_LOADED_HELD`:
  962 `BOX_INDEX_BUILT` lines, all `stream=on`, median `cache_csv_rows` 0 (off before: 360 lines, median 168,840),
  build 1.59 -> 1.24 s, 0 failures. HELD = 264 builds (27%) report `cache_csv_rows` >= 1,000 (max 379,728): the
  counter sums EVERY `csv` entry in the shared read cache, not only the box sources, so other CSV readers in the
  same build fill it (code reading, not verified). A counter caveat, not the switch failing.
- Memory reading (`boxstream_reading.py`, `--confounders 158`): **CONFOUNDED**. Parent RSS p50 1,619 -> 1,584 MB
  (raw -36 MB; prediction <= -150), p90 -255 MB; age-adjusted median -79 MB (12-07 +44, 12-08 -201); NBA overlay
  builds ratio 0.91, evidence_s 1.5 -> 1.4. Only 2 after-nights, both on a parent booted at the ~21:53Z 12-06 WSL
  restart that also cut the WSL memory cap (a second host change). Without the confounder it would read NOT_MET on
  p50; the p90 drop is in the predicted direction. **The -150 MB p50 claim is NOT shown.** No new failures.
- Next: a clean re-read needs >= 3 NBA nights with no other refresh-worker change (after 12-08's batch down/up,
  whose A/B items read the same RSS, so not before ~12-12).

### 13b. Clean re-read, 2026-12-14 ~02:05Z (read-only) — CONFOUNDED; the -150 MB parent-RSS claim is NOT measurable

- Only ONE of the three held nights was clean: 12-09 (parent age 10.2 h, p50 1,143 MB, 320 NBA overlay builds,
  age-fit residual -441 MB). 12-10 had no NBA overlay builds. 12-11 had a drained down/up at 04:40Z inside the
  window (p50 2,164 MB, residual +503 MB). Night-to-night spread (~470 MB of residual) is ~3x the bar tested.
- Over 6 after-nights (12-07..12-13): raw p50 -36 MB, p90 -255 MB, builds ratio 0.87, evidence_s 1.5 -> 1.5.
  The age-adjusted median swings between +44 and -201 MB on one night's parent age (the reader re-read 12-08 from a
  rotated file that starts mid-night and lost its age: a reader defect), so it is not evidence either way.
- Confounders 12-08 08:00Z..12-11 05:00Z: the 12-08 batch (A head rule, B host overdraft: both refresh-worker
  memory), a 12-08 crash restart, four more down/ups, a Windows Update outage, and three ups NOT in deploys.md
  (12-09 06:57-08:01Z / 19:04Z, 12-10 ~10:02Z); 12-12/12-13 carry two more unlogged ups and an UNCLAIMED_RESTART.
- Reachability holds: all 2,602 `BOX_INDEX_BUILT sport=nba` lines since 12-06 read `stream=on`. 578 (22%) still
  report `cache_csv_rows` >= 1,000 (max 471,844). On the loaded code that counter sums EVERY CSV in the shared read
  cache; PR #195 scopes it to the box sources. Until #195 loads, "held" cannot be told apart from other readers.
- **Verdict:** the replay's -314 MB per-pass peak (section 13) stands; the fleet-level parent-RSS prediction is
  UNSHOWN because fleet noise and restarts swamp it. Recommendation: leave the switch on (identical text, no
  failures), load #195's counter fix with the next routine refresh-worker restart, and judge the switch by the
  scoped counter (expect `cache_csv_rows=0` on every stream=on build) rather than by parent RSS.
