# Layer 2 Games Rail monitor — Sat 11-28 (day 14)

Lane `layer2-rail-monitor`, session d58574cb. Lean mode: the Windows task SyndicateRailWatch reads every 20 min; the
nightly close writes the DAILY SUMMARY here.

## User decisions, 10:00 AM CST 11-28

Answering the three open decisions from the 11-27 close, typed in session d58574cb:

- **(a2) the carried card's rows and flags:** "1: Yes".
- **(b) NCAAB quotes filed by the Central tip day:** "2: filed by central tip time".
- **Close lane `nhl-live-join-stl-alias` and todo #860:** "3: yes if completed". Completed (tests, the 11-24 window
  load BC-069, the 11-25 live reading 2 of 2). **CLOSED 10:10 AM CST**; #860 archived to `todo_closed.md`.

## (b) measured before building: tip-day filing alone would starve the late games after midnight

Read-only, nice 19 (`C:\tmp\railmon\ncaab_shard_1128.sh`, `ncaab_shard_replay_1128.py`, output
`ncaab_shard_replay_1128.txt`). The two NCAAB games live across the 11-27 -> 11-28 roll were Creighton @ Gonzaga
and Texas Tech @ San Diego State.

**Where their quotes landed after midnight** (rows captured per 10 min, by shard file):

| UTC | 11-27 file (tip day) | 11-28 file | 11-29 file |
|---|---|---|---|
| 05:50Z | 382 | 0 | 0 |
| 06:00Z | 424 | 98 | 0 |
| 06:10Z | 430 | 0 | 96 |
| 06:20Z | 414 | 76 | 0 |
| 06:30Z | 403 | 0 | 0 |
| 06:40Z | 257 | 0 | 0 |
| 06:50Z | 139 | 74 | 0 |

**Which files were priced** (`LIVE_GAMELINE_BUILD sport=ncaab`, refresh-worker):

- 11-27: 15 builds in 05:50Z, then **1 build at 06:00Z and none after**.
- 11-28: 7-8 builds every 10 min from 06:00Z, index 2 (the two late games). Written 0-29 rows per 10 min (05:50Z on
  11-27: 101).

**Why.** The book-grid tick builds today, rebuilds yesterday ONCE after the roll, and builds forward dates
(`scripts/run_refresh_worker.py` ~7382-7389; a price-on-pull pass is today only). So after midnight:

- the tip-day file, which gets the #792 in-play pull's 60 s quotes (403-430 rows per 10 min), is never priced;
- the only priced file is today's, which gets just the shared sweep's copies (74-98 rows every 10-20 min). Its quotes
  age past the pricing ceiling between sweeps, so written falls to 0-29.

**So filing by the tip day alone is the wrong fix.** It would move those 74-98 rows into the tip-day file too, and
today's builds would have no quotes at all for the late games. The capture half already files by the tip day (the
#792 lane, `college-quote-capture-midnight`, found the same: quotes flowing, the prior date's join priced 0).

**What the files hold** (rows whose Central tip day is not the file's date):

| file | rows | off-day pregame | off-day in-play |
|---|---|---|---|
| 11-27 | 151,601 | 12,830 (62 games of 11-28) | 981 (11-25 / 11-26 games) |
| 11-28 | 24,209 | 8,561 | 604 (50 games of 11-27, 2 of 11-26) |
| 11-29 | 8,372 | 8,264 | 108 (the 2 late 11-27 games) |

Before midnight, in-play rows filed off their day are 0.5-0.8% of in-play rows. The cost is after midnight.

**The fix that would price them** has two parts. First, keep building the previous date's grid and in-play overlay
while one of its games is still live. Then file the sweep copies by the tip day. Both are betting changes (the
carryover board prices rows it does not price today), so 12-08 at the earliest, default-off on main. The cost is
unmeasured: the 11-27 file is 72 MB / 151,601 rows, and the worker rebuilds yesterday only once because a pivot that
size is expensive. Put to the user 11-28 ~10:15 AM CST.

## (a2) design: rows come from the live-rail read, not the combined board

- After midnight the late games' rows are in TODAY's in-play overlay (the 11-28 builds above, index 2).
- `/api/board/live-rail` already returns every live game row of a date's overlay, and the page polls it every ~15 s.
  The page then drops the late games' rows, because the board shows no row for them (#779's lower date bound, on
  purpose).
- So the carried card can take its rows from that poll, plus `/api/board/live-rail?date=<the chip's own date>` if the
  previous date's overlay is ever built after midnight. It runs them through the rail's own row and flag code.
- No change to `pipeline/intelligence_state.py` or the combined board read. Display only, not a betting change: the
  rows never enter the shortlist or the plan.
- Files: `syndicate/templates/intelligence.html` (claimed by `surface-consistency-oversight` and
  `ncaab-total-overprojection`) and a JS test. Loan put to the user 11-28 ~10:15 AM CST.

## Built 1:56 PM CST 11-28: (a2) on main `8691fdc11`, (b) both parts on main `561f34aad` (default off)

The user's answers to the two follow-up questions (~10:20 AM CST, session d58574cb): chose "Both parts" for (b) and
"Yes, lend it" for the page.

**(a2) the carried card's rows** (`8691fdc11`, display only, not loaded)
- `withCarriedRailRows` (beside `mergeLiveRailFresh`) adds a carried game's own live rows to the RAIL's items. The
  rows come from today's live-rail read and, while a chip is carried, from `/api/board/live-rail?date=<its date>`.
  The rail's own derive, join and flag code then shows them. Rows join by their Central game date and sport.
- Off with the carry (`SYNDICATE_RAIL_PRIOR_DATE_LIVE_CHIPS=off`).
- Tests: `tests/js/game_rail_carried_rows.test.mjs`, 11 checks; FAILS on the pre-change page. All tests/js suites
  pass. `board_chip_freshness_badge` fails on this Windows checkout's CRLF copy for the old page too, and passes on
  an LF copy of the new one.

**(b) prior-date live pricing + tip-day filing** (`561f34aad`, lane `ncaab-prior-date-live-pricing`, todo #869)
- One key, `SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS` (absent = OFF), drives both halves, so tip-day filing can never
  load without the pricing it needs.
- Cost reading (BOOK_GRID_TICK, 11-28 04:00-07:00Z): an NCAAB build of the 11-27 file cost 4.5-11.5 s (mostly 5-7 s)
  before midnight; after it, today's builds took 0.6-7.6 s. INPLAY_OVERLAY for 11-27: 17-31 cards before midnight, 31
  at the one 06:02Z rebuild; 11-28's file after midnight: 20-21 cards at 06:01-06:04Z, then 0, 5, 1.
- Tests 12 new (real tick and writer, off != on) + 98 book-grid tick + 82 NCAAB writer pass. Kit self-tested on a
  dummy file; the key is ABSENT on all three roles.
- Owed: a place in the 12-08 batch (lane `window-1208-batch`), the user's 12-07 LOAD YES, and the after-load reading
  (`C:\tmp\w1208_prior_live\kit_after_up_prior_live.sh <D>`).

## Fleet-watcher flags answered (2:10 PM CST 11-28): soccer lens freezes, WNCAAB "orientation_reversed"

**Soccer, R2 / R8 (`stale_snapshot:soccer`).** Read-only, 13:00-20:00Z (`C:\tmp\railmon\soccer_freeze_1128.sh`,
`soccer_orders_1128.py`, output `soccer_freeze_1128.txt`):
- The lens froze 7 times: 14:59-15:17Z, 15:17-15:39Z, **15:42-17:16Z (94 min)**, **17:16-18:13Z (57 min)**,
  18:15-18:46Z, 19:06-19:31Z, 19:45-20:00Z. Fresh at 20:00Z.
- The cause is the same memory gate as 11-27: 245 soccer `LIVE_LENS_TICK_DIAG ... reason=low_headroom` lines. At 20:01Z
  live-odds-worker read 3,371 MB against its 3,072 MB cap (headroom -299 MB).
- Rows priced on a lens over 600 s old: 36 builds, 1,265 rows summed (max 75 per build); fresh builds 48 / 935.
- **Money: 0.** Soccer placed 8,371 orders in November, every one PAPER. Today 121 soccer orders, all paper; 20 in
  play, 11 of them inside a frozen stretch.
- So #865 `on` outside the window protects paper only. It is not a money risk reduction today. It stays the 12-08
  shadow item (the user's call).

**WNCAAB, R7-R8 (Boise State @ Missouri, North Dakota St @ McNeese, "orientation_reversed").**
- Change G is armed: `SYNDICATE_COLLEGE_LIVE_JOIN_ORIENTATION=on` on all three roles. It works for WNCAAB:
  `COLLEGE_ORIENTATION_JOIN sport=wncaab` joined Quinnipiac @ Wake Forest in 47 of 47 passes 16:00-20:00Z, 0 refused.
- The two games never reached G. The WNCAAB re-sim refused them: `WNCAAB_LIVE_RESIM_TICK ... live=21 resimmed=3
  refused=18 refusals={'no_margin_anchor': 18}` (20:05Z); at 18:3x-18:4xZ the snapshot had 17 games, 1 with a live
  lane, 16 pregame-only.
- **Why no anchor:** no pregame spread was captured. Of the 15 WNCAAB games tipping 11-28, 7 have NO pregame full-game
  spread in any file (`wncaab_close_1128.py`). Their first capture came 1-2 min after tip: McNeese 17:00Z tip, 17:02Z;
  Missouri 18:15Z, 18:17Z; Georgia Tech, Wake Forest, BYU, South Carolina, Providence the same. The last pregame capture
  was 16:36Z. A run-date filing gap is FALSIFIED: 0 of these games' pregame rows are in the 11-27 file.
- **The label was this helper's:** `p29_orient` passed the snapshot's own refusal (`no_margin_anchor`, "no closing
  full-game spread in the quote log") with `resim=REVERSED`, and `dash_update` reported the order instead.
- **Fixed in this lane:** a reversed entry the snapshot itself refused now reads as that refusal, with the order as
  detail. A reversed, re-simmed game stays `orientation_reversed`, because that would be a real G miss. Replay of R8:
  both games `orientation_reversed` -> `no_margin_anchor`. Live for the next tick (`C:\tmp\railmon\dash\`).
- **Not fixed (not this lane's):** WNCAAB pregame capture misses lines posted in the last ~30-90 min before tip, so
  those games get no live model. That is the WNCAAB odds sweep cadence. A lead for the user.

**Board, R2 (`board_slow`, max 706 s):** the same refresh-worker parent (pid 469, up since the 11-26 11:10 AM reboot).
At 20:05Z the board child was 4,124 MB. P2's known cause (the #850 note); lane `board-split-memory-guard`.

## R11 overlay gaps over 360 s (2:13 PM CST 11-28; the fleet-watcher's flag)

Read-only (`C:\tmp\railmon\overlay_gaps_1128.sh`, output `overlay_gaps_1128.txt`):

- **NCAAF:** 460 s with no overlay write, 19:34:23Z -> 19:42:03Z (cards 144 -> 131).
- **Soccer:** 430 s, 19:36:02Z -> 19:43:12Z (1 card). Then 412 s, 19:43:12Z -> 19:50:04Z (R12 will count it).
- **Cause: the book-grid tick's build cost and its slow-sport schedule (#790).**
  - The 19:36:17Z round built NCAAF in 58.3 s and soccer in 63.2 s (NCAAB 30.3 s).
  - The next round deferred both as slow sports (`deferred_slow`, 19:39:53Z).
  - The loop between ran NCAAB price-on-pull passes of 14-43 s each (NCAAB 5-7 s per build on 11-27's evening).
  - It is a Saturday slate of 65 live games.
- **Not the live-odds-worker's memory gate** (another role). No `MEMORY_GUARD`, `BOARD_PROCESS` recycle, rc 75 or
  `POST_BUILD_CHECK` line inside either gap.
- These are stalls by the 11-25 rule: cards were live before and after. A live row's quote aged past the 120 s
  pricing ceiling, so it was withheld for those minutes rather than priced stale.
- Whether the slow-sport schedule should run differently on a big live slate is the #790 owner's question. Not
  changed here.

**Correction, 7:14 PM CST 11-28 (lane `wncaab-pregame-anchor-capture`):** the WNCAAB answer above said 7 of 15 games had no pregame full-game spread in any file. Two of the seven, Wake Forest and South Carolina, got a live lane: their lines came seconds before the listed time and before the first play, which is the anchor's cutoff. For the whole day, 9 of 20 had no live lane, and all 9 were games no book in us/us2/eu/uk priced before tip. So this is not a capture cadence gap: see `.syndicate/findings_2026-11-28_wncaab_pregame_anchor.md`.

## DAILY SUMMARY -- Sat 11-28 (day 14), closed 1:26 AM CST 11-29

The Windows task took **45 readings**, every 20 min from 10:03 AM to 1:03 AM CST. **One tick failed**: at 10:24 AM the probe exited rc 1 after 68 s in `_read_status`, and the 10:43 AM tick read normally. The readings covered the last 90 min of the slate. POP_START is 16:00Z. Flags are graded on their first sighting against the finals by date (`C:\tmp\railmon\grade_2026-11-28_out.json`, re-graded at 07:25Z once SS @ HAW went final): 1,031 unique, 1,017 graded, 9 skipped (7 no probability, 2 team unmatched), plus the 5 EARLY flags. **The college Saturday:** up to 83 live games (R14, 2:43 PM) and 1,008 live rows (R28, 7:23 PM).

### The grade

| bucket | flags | games | W-L | hit | fair | hit - fair, 90% CI (game-clustered) |
|---|---|---|---|---|---|---|
| **ALL** | 1,017 | 155 | 519-495 | **0.512** | 0.494 | [-0.020, +0.057] |
| P3 first reading: yes | 183 | 98 | 86-96 | 0.473 | 0.494 | [-0.091, +0.049] |
| P4 fair < 0.40 | 74 | 47 | 19-55 | 0.257 | 0.249 | [-0.075, +0.097] |
| P5 NCAAB full totals | 148 | 59 | 69-79 | 0.466 | 0.499 | [-0.124, +0.056] |
| sport: NCAAF | 469 | 52 | 266-201 | **0.570** | 0.503 | **[+0.002, +0.131]** |
| sport: NCAAB | 390 | 61 | 183-207 | 0.469 | 0.498 | [-0.080, +0.024] |
| sport: WNCAAB | 19 | 7 | 11-8 | 0.579 | 0.502 | [-0.106, +0.222] |
| sport: NBA | 87 | 5 | 30-56 | 0.349 | 0.412 | [-0.211, +0.083] |
| sport: NHL | 14 | 9 | 12-2 | 0.857 | 0.532 | [+0.201, +0.460] |
| sport: soccer | 38 | 21 | 17-21 | 0.447 | 0.516 | [-0.212, +0.067] |

- **The flags beat their fair price on the point for the 11th day in a row (11-18 to 11-28); the CI does not clear 0** (1,017 flags in 155 games). The model's mean p was 0.598 against a 0.512 hit, ~9 pp over-confident on its own side (#847; 11-27 ~9 pp).
- **NCAAF cleared 0 above** (469 flags, 52 games), most of it in its calibrated totals: 154-111 (0.581 vs 0.498, CI [+0.002, +0.161]). **Overs cleared 0 above across sports:** 159-108 (0.596 vs 0.490, CI [+0.035, +0.169]); unders 0.456 vs 0.496 (288). 11-27 was the reverse.
- **NHL went 12-2** (0.857 vs 0.532); the CI clears 0 above, on 14 flags in 9 games.
- **NBA was below fair on the point again:** 0.349 vs 0.412 (87 flags, 5 games). Over the 9 graded NBA days (11-19..11-28): about 1,141 flags, hit 0.392 vs fair 0.414, below fair on the point on 7 of 9 days. This is a weighted sum of the daily buckets, with no pooled CI. It is evidence for per-line calibration (#847), never a gate.
- **Soccer calibrated totals cleared 0 below:** 9-15 (0.375 vs 0.523, 24 flags / 20 games, CI [-0.294, -0.006]). Soccer is paper-only.
- By market:
  - full-game totals 0.530 vs 0.490 (417);
  - full-game spreads 0.507 vs 0.489 (297); NCAAB's alone 0.451 vs 0.502 (122; 11-27: 0.689);
  - segment spreads 0.420 vs 0.481 (69);
  - segment totals 0.504 vs 0.504 (139);
  - moneyline 0.526 vs 0.523 (95).

### Pre-registered verdicts (standing P1-P6, P8)

| # | prediction | result | verdict |
|---|---|---|---|
| P1 | 0 rail-card contradictions | 0 at all 45 readings; 1 skew-consistent (R21, McNeese @ Louisiana u97.5); 0 `ours_resim_tick` | **MET** |
| P2 | board publication gap median <= 600 s, none > 1,800 s, 5:30-10:30 PM | 26 publications, median **589 s**, max **2,746 s** (6:22-7:08 PM), 12 over 600 s, 1 over 1,800 s (`p2_boardpub.py`) | **NOT MET** on the max (the median is met) |
| P3 | first-reading flags at or below fair | 0.473 vs 0.494, CI [-0.091, +0.049] | **MET** (within noise) |
| P4 | long shots (fair < 0.40) at most fair + 2 pp | 0.257 vs 0.249, +0.8 pp, 74 flags / 47 games | **MET** |
| P5 | report NCAAB calibrated live full totals | 148 / 59 games, 0.466 vs 0.499; under 112 (0.429) / over 36 (0.583); the flagged lines went over 85 of 148 | report |
| P6 | 0 pregame NCAAB / WNCAAB totals flags | 0 at all 45 readings | **MET** |
| P8 | score floor: 0 college calibrated full totals below the score | **11 of 3,025** rows, at R12 (7) and R13 (4) | **NOT MET on the count; timing, not the floor** |

- **Why P2 missed: the refresh-worker parent's ratchet, which the 7:13 PM restart reset.**
  - The 2,746 s gap (6:22-7:08 PM CST) ended five minutes before the refresh-worker TERM (user "Restart now", #850, lane `board-split-memory-guard`).
  - After the restart, the largest gaps were 998 s (it spans the restart itself) and 994 s.
  - The tick extras count 87 `MEMORY_GUARD_ABORT` 5 AM-9 PM CST, 3 of them after the restart.
  - The lane's own 6-hour verify read MET at 07:14Z: 3 aborts (25 in the 6 h before), 1 `heavy_build_refused` (6 before), parent p50 1,805 MB (deploys.md 2026-11-29 07:14:03Z).
- **P8's rows are the last seconds of regulation.** The probe sampled 6 of the 11 rows, all in 2 games:
  - Wofford @ Purdue Fort Wayne at R12, H2 0:15: the chip's own re-sim final 170.4 < 173 scored;
  - NC Central @ Gardner-Webb at R13, H2 0:00: 150.2 < 151 scored.
  - Both re-sims predate the score: timing, as on 11-20 and 11-27.
  - **0 live bets on either game** (`live_bets_for.py`; Fort Wayne's 2 matches are from 11-13).

### Owned readings

- **R-N, the soccer lane-age Saturday re-measure (#865): MET.**
  - `soccer_lane_age_1128.sh` (the 11-27 script plus a Saturday split; output `C:\tmp\railmon\rn_soccer_lane_age_1128b.txt`).
  - Over 16:00Z 11-28..08:00Z 11-29 there were 128 soccer join builds with a match in play. The 21 with no memory-gate skip since the last lens write peaked at **132 s** (p50 39 s), under the 450 s bar. So 600 s refuses only stalls.
  - The other 107 builds came after a gate skip: p50 1,154 s, max 5,543 s. Had the ceiling been `on`, 600 s would have refused 1,673 of the day's 2,229 priceable soccer rows (75%).
  - 12-08 loads it as `shadow` only (user "yes, add #865 to the batch as shadow"). Soccer is paper-only.
- **The carried card's rows (`8691fdc11`): the request half MET; the rows half has no population.**
  - At 07:21Z 11-29 the served page carried SS @ HAW (NCAAF, Q4 0:13, from 11-28) and requested `/api/board/live-rail?date=2026-11-28`. The card rendered live, with "no plays".
  - The 11-28 live rail held **0 rows**: every sport read `stale_`, and NCAAF's last write was 06:01:42Z.
  - Refresh-worker's last 11-28 `LIVE_GAMELINE_BUILD` ran at the roll: NCAAF at 06:01:41Z considered 216 and wrote 0; soccer at 06:03:28Z wrote 0. Nothing built 11-28 after that.
  - The 11-29 builds had no NCAAF, and soccer wrote 0 in all 53.
  - Not falsified: the falsifier needs rows on the 11-28 rail. But the card cannot show rows until something builds the prior date's live lines after the roll.
  - #869 (item O, 12-08) does that for NCAAB only (`SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS=ncaab`); tonight's carried games were NCAAF and MLS. The board's own carryover kept building 11-28 (`LAYER2_CARRYOVER` 06:06-07:16Z, `chips_live_now` 5 to 2).
- **R-F (#850):** not taken; its qualifier excludes a restart night.

### What the day found

- **Late NCAAF and soccer games lose live pricing at the roll, as NCAAB did on 11-26.** SS @ HAW had no live lines from 12:01 AM to its final (~1:24 AM), and DAL @ POR none from 12:03 AM. Recorded as a lead; #869's switch takes a sport list, but only NCAAB is built and tested.
- **The soccer live lens was stale at 20 of 45 readings** (16-82 min old, 1-19 matches in it), on live-odds-worker's memory gate again. `snapshot_stale` was the no-live reason for 8 matches.
- **Games with no live model, as unique games: 65** (11-27: 50), counted by the first reason seen:
  - `key_player_out` 17;
  - `resimmed_model_by_helper_read` 10;
  - `snapshot_stale` 8;
  - `not_in_resim` 7;
  - `orientation_reversed` 5 (I-29);
  - `no_margin_anchor` 5 (WNCAAB; see the in-play anchor test below);
  - `resimmed_lane_joined_rows_withheld` 3;
  - `resimmed_few_priced_rows` 3;
  - `resimmed_no_row_model` 2;
  - `budget_exhausted` 2;
  - `overtime_not_modelled` 2;
  - `no_plays` 1.
- **Sweeps refused: 414 of 590 (70%)**, the week's highest share (11-27: 62%).
- **Other readings:**
  - Dark rows: at most 13 (R11, 1:45 PM).
  - NHL odds child age: peaked at 764 s.
  - Overlay gaps over 360 s: 8, at 4 readings (max 500 s, R26 6:43 PM).
  - 0 false flags, 0 missed.
  - Web stale merges: 622 of 833.
- **The WNCAAB in-play anchor test** (lane `wncaab-inplay-anchor-test`, closed 11:46 PM CST): 79 games, a median 0.78 pts from the close against 2.46 for the raw sim. It would reach 11 of 20 unpriced games (`.syndicate/findings_2026-11-28_wncaab_inplay_anchor.md`).

### Loads (11-28 slate; none a betting change)

| time (CST) | load | how |
|---|---|---|
| 10:27 AM | the cheat-sheet form sections print their own record (#862) | ff `3f50a330d` + reload-web |
| 6:36 PM | the carried card's rows (this lane) | ff `8691fdc11` + reload-web |
| 6:45 PM | the cheat-sheet Value, Matchups and picks records (#862) | ff `ad43edc61` + reload-web |
| 7:13 PM | a fresh board-split parent (#850, user "Restart now"); it loads `ad43edc61` on that role | refresh-worker TERM |

At 1:54 PM, #857's web recycle limit was aborted before the down; nothing loaded.

### Open user decisions

- **Build the WNCAAB in-play anchor**, default-off, for a betting-change window (asked 11:46 PM CST 11-28).
- **The 12-08 window:** the batch LOAD YES ask for items A-O comes 12-07 2:00 PM CST. #865 rides as `shadow` only; `on` is not approved. Item O is NCAAB only.
