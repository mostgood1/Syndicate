# Layer 2 Games Rail, LIVE half: coverage map and ranked gaps (2026-11-29)

Lane `layer2-live-rail` (opened `d4ae317b1`). The user, 11-29 ~12:45 PM CST in the rail monitor's chat: "we need a
subsession that entirely owns the live portion of the rail which is looking for live opps and owns the optimization,
making sure all sporrs are covered, looking for gaps, etc".

Substrate: `fleet` throughout (`http://127.0.0.1:10000`, the fleet Redis, `~/syndicate-prod/logs`, the fleet's
`book_quotes` files). Every read is read-only at nice 19 (`ionice -c3` on the log scans). Nothing was loaded, restarted
or written on the fleet. Times are CST (UTC-6) unless marked Z.

Instruments (outside the repo, all read-only): `C:\tmp\livrail\coverage.py` (chips + rail + re-sim snapshots + quote
files, per live game), `join_agg.py` (refresh-worker `LIVE_GAMELINE_JOIN` over a window), `tick_agg.py` (re-sim tick
lines over a window), `postroll.py` (in-play quotes after the 06:00Z roll). Outputs: `cov_r1.json`, `join_1128.json`,
`join_1129am.json`, `ticks_1128.json`, `ticks_1129am.json`, `postroll.json` in the same folder. The rail monitor's own
`C:\tmp\railmon\p29_orient.py` was run once (12:52 PM) as a cross-check.

## 1. Live coverage map, 12:55 PM CST 11-29 (rail read 18:55:18Z, chips published 18:5xZ)

"Live lane" = the sport's re-sim / lens snapshot re-simmed the game. "Priced" = a full-game row with `live_aware` and a
`model_edge_pct`. "Flag" = the rail's MODEL != LINE rule (edge >= 3, book age <= 120 s at pricing, <= 300 s now).

| sport | live games | with live lane | with rail rows | with a live number | with priced rows | rail rows (priced) | flags |
|---|---|---|---|---|---|---|---|
| WNCAAB | 17 | 4 | 4 | 4 | 0 | 24 (0) | 0 |
| NCAAB | 7 | 7 | 7 | 7 | 3 | 94 (3) | 0 |
| NFL | 6 | 5 | 6 | 5 | 1 | 194 (1) | 0 |
| soccer | 6 | 4 | 6 | 4 | 2 | 36 (2) | 0 |
| NBA / NHL / NCAAF | 0 live (10 / 2 / 0 pregame) | | | | | | |

The rail monitor's R8 (12:43 PM) read 7 flags shown, 0 false, so flags come and go between readings; 0 at 12:55 PM.

**Every dark or unpriced live game, with its reason:**

- **WNCAAB, 13 of 17 dark:**
  - 10 refused `no_margin_anchor` by the re-sim: Youngstown St @ Kent St, Robert Morris @ Ball St, Lafayette @ Le Moyne,
    FDU @ Monmouth, Georgia Southern @ Furman, New Hampshire @ Central Conn, BU @ Bryant, St. Bonaventure @ Canisius,
    Manhattan @ FIU, New Mexico St @ UC Davis.
    **None of the 10 has a single book quote**, pregame or in-play, in the WNCAAB quote files for 11-28, 11-29 or 11-30
    (alias-key join, then a raw-name grep: 0 lines each). No book offers a market on them, so there is nothing to price
    and nothing for the in-play anchor (#870) to anchor from. Today they are not a pricing gap.
  - 3 at Q4 0:00 on the chip, already out of the snapshot (ETSU @ Louisville, NC Central @ Tennessee St, CSUB @
    Quinnipiac): end of game, not a gap.
  - The 4 with a lane have rows and a live number, and 0 priced: the join refused them on quote age (below).
- **NCAAB:** 7 of 7 have a lane and a live number; 3 priced. The rest are quote age, `quote_older_than_the_score`,
  `no_two_sided_market_price` and segment rows (by decision).
- **NFL:** NYG @ IND has no lane: `uninformative_probability` (p 0.4113 inside the 0.35-0.65 band the engine "has not been
  shown to beat the close in"; `nfl/live_resim.py:613`). The other 5 have a lane; 1 priced row of 194: quarter/half
  lines are unpriced by design, totals and spreads carry no distribution by design (graded FAIL), so only the
  full-game moneyline can price.
- **Soccer:** Leverkusen @ Dortmund and Gent @ Union SG have no model: the soccer live lens was last written 12:15:41 PM
  and is still stale at 1:02 PM (47 min), because live-odds-worker's memory gate skips every soccer tick
  (`LIVE_LENS_TICK_DIAG sport=soccer reason=low_headroom`, tree 3,622 MB vs the 3,072 MB budget, headroom -550 MB at
  19:01Z). The 4 matches in the frozen lens keep being priced from it (no lane-age ceiling until #865).

## 2. A full slate: Saturday 11-28 (4:00 AM CST 11-28 to 4:00 AM CST 11-29)

**The join, full-game live rows** (refresh-worker `LIVE_GAMELINE_JOIN`, summed over every build: one row-evaluation per
row per build, so these are rates with `considered` as the denominator, not distinct rows):

| sport | full-game row-evals | priced | quote > 120 s | interval swamps edge | no live lane | quote older than score | other |
|---|---|---|---|---|---|---|---|
| NCAAF | 43,449 | 10,878 (25.0%) | 23,161 (53.3%) | 4,853 | 4,139 | 0 | 418 |
| NCAAB | 26,100 | 2,913 (11.2%) | 12,403 (47.5%) | 4,819 | 1,706 | 3,619 | 640 |
| NBA | 15,743 | 3,075 (19.5%) | 10,631 (67.5%) | 1,406 | 556 | 0 | 75 |
| soccer | 8,213 | 3,345 (40.7%) | 1,578 (19.2%) | 2,091 | 985 | 0 | 214 |
| WNCAAB | 4,574 | 88 (1.9%) | 1,621 (35.4%) | 282 | 2,047 (44.8%) | 516 | 20 |
| NHL | 1,444 | 56 (3.9%) | 78 | 139 | 494 | 0 | 677 (totals no dist 418, puck lines display-only 259: both by design) |
| **all** | **99,523** | **20,355 (20.5%)** | **49,472 (49.7%)** | **13,590 (13.7%)** | **9,927 (10.0%)** | **4,135 (4.2%)** | |

Segment rows (halves / quarters / periods) are a separate population: 113,863 row-evals unpriced by decision (NCAAF
54,875, NBA 39,198, NCAAB 17,422, soccer 2,368). NFL had no games that day.

**The re-sim lanes, by live game-time** (re-sim tick lines; game-ticks = live games summed over ticks, ~2 min apart):

| sport | live game-ticks | dark | reasons |
|---|---|---|---|
| WNCAAB | 3,559 | 3,042 (85.5%) | `no_margin_anchor` 2,875, `pbp_score_mismatch` 66, `key_player_out` 45, `regulation_over` 33, `on_floor_incomplete` 20 |
| NCAAF | 3,839 | 313 (8.2%) | `key_player_out` 291 (7.6% of all NCAAF live game-time), `overtime_not_modelled` 22 |
| NCAAB | 2,691 | 154 (5.7%) | `key_player_out` 64, `no_plays` 43, `regulation_over` 34, `on_floor_incomplete` 9, `pbp_score_mismatch` 4 |
| NBA | 256 | 7 (2.7%) | `key_player_out` 7 |

**Soccer live lens:** 581 of 1,028 lens ticks on 11-28 returned False (56.5%), against exactly 581
`LIVE_LENS_TICK_DIAG sport=soccer reason=low_headroom` lines the same day; 334 of 788 so far on 11-29 (42.4%), against 335. Diagnosed by the rail monitor on 11-21 (lanes.md `layer2-rail-monitor` and the
memory-guard lane's RESULT): the gate sums the RSS of the role's whole process tree (worker ~1.4-1.7 GB plus odds and
lens children, `poll_soccer_live_state.py` ~450 MB a league) against `SYNDICATE_LOCAL_MEMORY_LIMIT_MB` 3,072, a
Render-era declared budget, on a 15,746 MB host; PSS reads ~18% under the RSS sum; overlapping soccer live odds runs are
the trigger. Levers were named then and none was taken; no lane owns it.

**The 06:00Z roll:** the board's carryover keeps rebuilding the prior date after midnight (`LAYER2_CARRYOVER ... built`
06:06-07:16Z 11-29, live rows 47 -> 7) and the NCAAF join still priced 24 -> 12 rows a build, but nothing rebuilds the
prior date's in-play overlay, so the rail's live lines for that date go to 0 (`LIVE_GAMELINE_BUILD` for 11-28 wrote 0 at
06:01-06:03Z and never ran again; the rail monitor's READING deploys.md 2026-11-29 07:26:32Z). Games with in-play
quotes after the roll (fleet quote files keep ~2 days, so two nights only):
- 11-27 night: NCAAB Creighton @ Gonzaga (+42 min), Texas Tech @ San Diego St (+59 min). Fixed by #869, 12-08 item O.
- 11-28 night: NCAAF Baylor @ Houston (+2 min), Oregon St @ Fresno St (+27), Sacramento St @ Hawaii (+78), Texas St @ Utah
  St (+27). All four filed in the 11-28 file, Central kickoff day. Soccer FC Dallas @ Portland (MLS): no in-play quote
  after 06:00Z in either file, so the lead's "none from 12:03 AM" cost at most a few minutes.
- Carryover nights 11-23..11-28: 1-5 games live after the roll each night (`chips_live_now`), for 30-130 min.
- #869's tick half is sport-generic (`_prior_date_live_pricing_sports` accepts any book-grid sport); only its writer
  half is NCAAB-specific, and NCAAF's writer already files by Central kickoff day.

**Side finding (to the rail monitor, its stale-live scope):** on the 11-26 roll the carryover rebuilt 11-25 for 5.5 hours
(06:35-11:38Z, 425-495 s a build, rows 4,715 -> 297) because 8 chips stayed `live`, against 2-3 real games. Logged in
leads.md.

## 3. Today so far (4:00 AM to ~1:05 PM CST 11-29)

- NFL: 1,871 row-evals considered, 9 priced (0.5%): segment 1,311, no distribution 235, no lane 225, quote age 84. The
  band guard held NYG @ IND's lane for 22 of 60 NFL live game-ticks (36.7%).
- WNCAAB: 1,017 considered, 22 priced (2.2%), quote age 592 (58%); lane dark 446 of 650 game-ticks (68.6%), 435 of them
  `no_margin_anchor`, today all on games with no market (section 1).
- NCAAB: 1,923 considered, 29 priced; quote age 527 of 1,069 full-game (49%).
- Soccer: 7,584 considered, 1,884 priced; the lens stall since 12:15 PM.

## 4. The gaps, ranked by size, each with its fix path

Unit: share of the 11-28 full-slate full-game live row-evaluations (99,523), unless named otherwise.

1. **Quote age over the 120 s pricing ceiling: 49,472 of 99,523 (49.7%), the largest gap in every busy sport** (NBA 67.5%,
   NCAAF 53.3%, NCAAB 47.5%). Known as #786. Its verdict (11-12): the ceiling reads `book_age_seconds`, how long the
   book's price has stood unchanged, not our copy's age, so faster pulls cannot move it. #780's grade found ~0 realised
   edge under 120 s and fake edge at 180-300 s, so the ceiling is protective by measurement. At 1:03 PM, the share of
   full-game live rows over 120 s by the book's clock but re-seen by our pull within 120 s was NCAAB 32 of 44, NFL 32 of
   102, soccer 11 of 23 and WNCAAB 3 of 21.
   **Fix path:** a read-only re-grade of #780's quote-age result, split by whether our own pull re-saw the price within
   120 s. If re-confirmed but unmoved prices realise their edge, a per-sport ceiling on that clock, default-off, for a
   window. If they do not, the ceiling stands and #786 closes. Caution: `book_updated_at` is OddsAPI's refresh time
   (learnings 2026-11-17), so the grade must define both clocks from the row's own fields first.
2. **Segment rows unpriced: 113,863 segment row-evals on 11-28** (a separate population, larger than all full-game rows).
   By decision per sport and segment (#763 college intervals; NCAAF's per-segment grade shows display only). **Fix path:**
   per-sport segment grades before any pricing; nothing to decide today.
3. **The probability interval swamps the edge: 13,590 (13.7%).** A statistical refusal (`prob_interval_swamps_edge`); more
   sims per live game would shrink it, and live-odds-worker is already over its memory budget. **Fix path:** later, after
   item 4; not put to the user today.
4. **No live lane, 9,927 (10.0%), five different causes:**
   - **WNCAAB `no_margin_anchor`:** 85.5% of live game-time on 11-28. But today 10 of 10 such games had no book market at
     all; #870's own population is 20 of 105 priced games over 11-21..11-27 (~3 a day). #870 is built default-off; its
     queue decision is the rail monitor's and is not re-asked here.
   - **Soccer lens memory gate:** 56.5% of lens ticks on 11-28, 42.4% today, a 47-min stall right now (2 of 6 live matches
     dark). Soccer is paper-only (all November soccer orders were paper). **Fix path:** the 11-21 levers: gate on PSS
     instead of summed RSS; size the budget against the host; skip off-season sports (MLB, WNBA) before the gate; stop
     overlapping soccer live odds runs. Unowned.
   - **NCAAF `key_player_out`:** 7.6% of NCAAF live game-time. Deliberate (lane `live-player-exit-gate`). **Fix path:** that
     lane's own grade of whether the refused games' lines were mispriced. Logged as a lead to it.
   - **NFL `uninformative_probability`:** 36.7% of NFL live game-time today. Deliberate: 93.8% of the engine's outputs fell
     in 0.35-0.65 and lost to the close at t=+3.34. **Fix path:** the h2h skill gate the guard asks for (an NFL live
     moneyline grade in the band, likely with a market anchor as NCAAF and NBA have). A modelling study.
   - **NHL:** 494 of 1,444 NHL rows (34%) had no lane on 11-28, reason not yet read (the NHL re-sim prints no per-tick
     refusal summary; the lens holds only the current state). **Fix path:** read the lens per game on tonight's slate.
5. **Quote older than the score the model saw: 4,135 (4.2%).** Protective by design. Nothing to do.
6. **After the 06:00Z roll: 1-5 games a night, 30-130 min each** (two nights measured by quote; the carryover counts for
   six). NCAAB is fixed by #869 (12-08 item O). **Fix path:** list NCAAF (and, once their writers are checked, WNCAAB, NBA
   and soccer) in #869's switch, with a per-sport off != on test. A betting change; it joins a window only on the user's
   own "queue" yes, routed to lane `window-1208-batch`.

## 5. Decisions put to the user (11-29)

Each is its own decision; nothing below is built or loaded without a yes.
- D1: run the read-only quote-clock re-grade (gap 1).
- D2: build a fix for the soccer lens memory gate (gap 4, soccer).
- D3: extend #869's prior-date live pricing to NCAAF and the other late-night sports, default-off (gap 6).
- D4: build the NFL live moneyline skill grade in the 0.35-0.65 band (gap 4, NFL).

Answers are recorded below, verbatim, when given.

**User, ~1:40 PM CST 11-29, in this session:** "we need to stop asking to reconnect render, that just needs to stop in
general.  Then I need you to proceed with solving all the issues".
- Render: now a CLAUDE.md rule (`7b4fbc11c`); the coordinator was told to drop its Render item.
- D2 BUILT, default-off, todo `#873`: `SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB` (soccer lens only, declared-budget
  path only), 14 new tests + 136 existing pass. Not a betting change by the evidence (soccer paper-only); its load
  (ff + one env key, drained down/up) is put to the user.
- D3 TESTED, todo `#874`: listing `ncaaf,wncaab` beside `ncaab` in #869's switch needs no code (8 new tests through
  the real tick and writers; 20 of 20 with #869's). Soccer and NBA are left out (section 4). A betting change: its
  "queue" yes is put to the user, for lane `window-1208-batch`.
- D1 and D4: read-only studies, pre-registered first; results in sections 6 and 7. Both say NO CHANGE.
- User answers to two load questions (AskUserQuestion, ~2:30 PM CST): to "#873 (...) When should it load?" the user
  chose the option "Tonight ~3 AM CST (Recommended)"; to "#874 (...) Queue it into the 12-08 window by widening item
  O's value?" the user chose "Queue it in item O (Recommended)". Neither was carried out here: the user's ownership
  change (~2:40 PM CST, this session on the "finish then hand off" list, "Do not run any fleet event ... No betting
  changes") hands both to the owners (section 8).

## 6. D1: is a price old by the book's clock but re-seen by our pull a real edge? NO (verdict as pre-registered)

Read-only. Pre-registered 2026-11-29 19:52:39Z (1:52 PM CST), one clock-only amendment 19:57:45Z, graded once
20:08-20:10Z. Everything: `C:\tmp\livrail\d1\` (`prereg.md`, `result.md`, `clocks.py`, `build_pop.py`, `grade.py`,
`grade_out.json`).
- **The clocks** (file:line in `result.md` section 2): the 120 s gate reads the grid row's `age_seconds`
  (`live_gameline_join.py:2948`): time since the current price first appeared in our change log, stamped with
  `book_updated_at` (OddsAPI's refresh time). The seen clock is time since our last pull that contained the price.
  The ledger stores only the book clock, and since 18:11Z 11-11 no refused row at all, so both clocks were rebuilt at
  each ledger record's build time from the change log and the per-pull heartbeats. Checked on 1,070 live grid rows
  copied 11-29 (NCAAB + WNCAAB): book clock exact on every row; seen bucket right on 89% of true-B and 96% of true-C.
- **Population:** priced full-game rows from the 600 s-ceiling era (college + NBA to 11-11 18:11Z; NHL + NFL to
  date). 87,724 graded states over 34 dates; per sport NCAAB 10 dates, WNCAAB 9, NBA 16, NCAAF 6, NHL 18, NFL 14.

| bucket | states / games | claimed | realised (hit - fair) | realised - claimed | Brier model - market | one bet / game hit |
|---|---|---|---|---|---|---|
| A book <= 120 s | 31,981 / 778 | +0.164 | +0.020 +- 0.010 | -0.144 +- 0.011 | +0.024 +- 0.004 | 0.495 (750) |
| B book > 120, seen <= 120 | 12,526 / 668 | +0.182 | +0.038 +- 0.012 | -0.144 +- 0.012 | +0.021 +- 0.005 | 0.500 (610) |
| C both > 120 | 43,217 / 722 | +0.194 | +0.101 +- 0.009 | -0.093 +- 0.009 | -0.006 +- 0.004 | 0.549 (676) |

- **Verdict:** B is NOT a real edge: its claimed edge overstates the realised one by 14 pp, exactly as A's does, the
  model's Brier still loses to the market, and one bet per game hits 0.500 against -110's 0.524. By the
  pre-registered stale-signature rule B reads "as fake as stale" (B - A +0.018 +- 0.008, 2.35 SE); by the numbers B
  behaves like A, not C (the 19% seen-clock misclassification alone would produce B's lift). So **a seen-clock
  ceiling would add volume, not edge: keep the 120 s book-clock ceiling.** This answers #786's open question.
- Not pre-registered: NCAAB B is indistinguishable from A (+0.001 +- 0.011); NBA B shows a real stale signature
  (+0.070 +- 0.016, mostly spreads). Three small cells pass (NHL h2h 81 B games, WNCAAB spreads 38, NCAAF h2h 56), all
  under the 100-game bar.
- A seen-clock ceiling would newly price ~10,000 row-evaluations a day (13-31% of today's age refusals are B).
- Limits: B and C rows come from the older untempered model; rows over 600 s were never recorded; bettability at
  the book is not visible; 13% of NCAAB / 9% of NBA states had no ESPN final.
- **The larger fact the grade also shows:** even fresh (A) priced rows realised +0.020 against +0.164 claimed in the
  600 s era. The post-ceiling re-grade of the priced rows is #780's owed item, running in session "Live game-line edge
  grading post-fix" (local_d4c2d715).

## 7. D4: does the NFL live moneyline beat the in-play market inside 0.35-0.65? NO; keep UNINFORMATIVE_BAND

Read-only. Pre-registered 2026-11-29 19:44Z (1:44 PM CST). Everything: `C:\tmp\livrail\d4\` (`prereg.md`,
`result.md`). dB = candidate Brier - market Brier, game-clustered SE; positive = worse than the market.

| | in band | out of band |
|---|---|---|
| G0 raw, replay (75 states / 51 games / 18 dates) | Brier 0.2282 vs 0.1956, dB +0.0326 +- 0.0141 | +0.0084 +- 0.0061 |
| G0 raw, production's own ticks (202 / 25 games / 10 dates) | 0.2331 vs 0.2061, dB +0.0271 +- 0.0128 | +0.0040 +- 0.0082 (571 / 31) |
| G1 margin anchored to the close (NCAAF method), replay | 0.2156 vs 0.1956, dB +0.0200 +- 0.0069 | +0.0060 +- 0.0051 |

- In band the engine's Brier (0.228-0.233) is barely better than a coin flip (0.250); the market scores 0.196-0.206
  and sits outside 0.35-0.65 on 31-35% of those states. Given the market the engine adds nothing (weight -0.94 +-
  1.02). The anchor halves the distance to the market but is still ~2.9 SE worse. **Both fail: the guard stays and
  no code change follows.**
- Method: in-band ticks are stored only as refusals with the probability, so production's own ticks graded G0 and G1
  needed an offline replay of the shipped `resim_live_game` at the ends of Q1-Q3 of 104 completed games (weeks 5-12,
  point-in-time ratings, nflverse play-by-play), 33 min wall at nice 19, writes stubbed to a decoy root that stayed empty.
  The rebuilt in-play market matched production's ledger comparator on 543 ticks (median difference 0.008).
- Two side findings, logged as leads to the football owner: the NFL live moneyline is Agresti-Coull smoothed TWICE
  (the lane publishes `(k+2)/(n+4)` at `nfl/live_resim.py:607-623`, then `price_moneyline` smooths again at
  `live_gameline_join.py:2086`; 680 of 680 matched ticks equal `(p*120+2)/124`; up to 0.016 toward 0.5); and
  `state_football.md [nfl-live-gameline-join]` says NFL live h2h is "never priceable" while the ledger shows priceable
  rows every slate (295 of 773 on 11-22, 74 of 231 on 11-29), with no edge (+0.0040 +- 0.0082).

## 8. Hand-off (this session is on the user's 11-29 "finish then hand off" list)

- Owner of this area: lane `layer2-rail-monitor` (owners.md row `live-rail`).
- **#873 load, owed to the live-rail owner:** the user chose "Tonight ~3 AM CST (Recommended)" (section 5). Not
  scheduled here. The load: a fleet ff to a SHA carrying `d4fc4b0ae`, `LIVE_ODDS_WORKER__SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB=2048`
  in `~/syndicate-prod/local_production.env`, a drained full down/up behind the claims and preflight, a ride-along
  check of everything else the ff carries; prediction in todo #873. Not a betting change by the evidence (soccer
  paper-only); `memory_observability.py` is the board area's file (Cross-area: board).
- **#874 queue, owed to fleet-ops (lane `window-1208-batch`):** the user chose "Queue it in item O (Recommended)":
  widen item O's value `ncaab` -> `ncaab,ncaaf,wncaab`. A drop-in kit, self-tested on a dummy file 20:39Z (SELFTEST
  PASS, the real env file untouched, the key ABSENT on all three roles): `C:\tmp\livrail\w1208_o874\kit_env_prior_live_874.sh`
  + `kit_after_up_prior_live_874.sh` (after-load reading for all three sports) + `selftest_kit_874.sh/.out`. The batch
  file and O's own kit are untouched.
- D1 and D4 need nothing further. The soccer lens stall levers beyond #873 (PSS basis, overlapping soccer odds runs)
  stay with the live-rail / soccer owners as context.
- NHL's missing lanes: already owned by session "NHL live re-sim lane coverage cycling" (local_0b4e3713, I-30), so
  this lane does not duplicate it.
- **PSS vs the host reserve, measured 20:56Z (2:56 PM CST), live-odds-worker tree (13 processes, /proc, nice 19):** RSS sum 3,537 MB, PSS sum 3,085 MB (0.872), against the declared 3,072: headroom -465 MB by RSS, -13 MB by PSS, both under the 300 MB floor; host MemAvailable 3,650 MB. The worker alone is 2,372 MB RSS. So a PSS basis (with off-season MLB / WNBA skipped first) would still have refused this tick, while #873's host reserve (2,048 + 300 = 2,348) would have granted it. A PSS basis inside `memory_headroom_snapshot` would also move every gate on the declared budget (board build, odds refresh, MLB sim), not just soccer. Sent to the owner; which design stands is the user's call.
