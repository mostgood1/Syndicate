# state — layer2

Split out of `state.md` by `scripts/split_state.py`. Bodies are verbatim.
The INDEX of every subject, across every part, is in `state.md`; the
one-subject-one-section rule is global and spans these files.
Same rules as state.md: when a fact changes, EDIT THE LINE.

## [layer2-board-keyvalue-ceiling] THE BOARD'S CEILING IS THE COMBINED KEY, NOT THE SHARDS — and `per_sport=3000` corrupted production for ~29 min `[verified 2026-08-31 18:25-20:0xZ, lane layer2-cap-raise]`

**Rows are sharded per sport and the merge SERVES the board.** `combined_keeps_rows=False`
on the writer while web served 1,634 rows — an empty combined key cannot otherwise
yield rows. Board 932 → 1,634 at `per_sport=1000`.

**`per_sport=3000` BROKE IT.** The combined key carries card/metadata that scales at
~2,200 B/row **even with `rows: []`** (3,754,595 B at 1,634 rows; 9,648,192 B at
4,552). The write refused at `9,648,192 > 8,388,608` **after the shards had already
landed**, freezing `shard_row_total=1635`; the merge then dropped
`unplaceable=2917` rows and **all of NCAAF**, for ≥3 cycles. It does not self-heal.
So the ceiling is **~3,600 TOTAL rows**, not per-sport, and shard headroom says
nothing about it.

**Live config (refresh-worker only):** `SYNDICATE_LAYER2_ROWS_PER_SPORT=1000`,
`SYNDICATE_LAYER2_ROWS_TOTAL=3000`, `SYNDICATE_LAYER2_COMBINED_ROWS=0`. Web and
live-odds-worker carry NO `LAYER2` keys. **`ROWS_TOTAL=3000` is UNEXERCISED** —
today's board is ~1,600 rows, so it has never bound.

**Build-scoped shards, live since 2026-10-08 00:51Z** `[verified 2026-10-08 01:52Z, lane layer2-shard-generations, deploys.md 01:52:38Z]`: the writer no longer overwrites shards in place. Each build writes `__g<gen>` row/card keys and the index (`shard_generation`) is the only pointer, so its write is the flip; a read gets one whole build. Current + previous generation kept (+~45 MB shortlist keys for one date), legacy in-place keys dropped at the second generation build. 889 reads over 3 builds: 0 `shard_index_stale`. The `written_at`-from-shards relabel below now fires only for legacy-layout indexes (e.g. old dates). The route forwards `shard_index_stale` / `index_written_at` (a2a7621b). Kill switch `SYNDICATE_LAYER2_SHARD_GENERATIONS=0`.

**Fixed and live** (`865c89be` 19:46:59Z, still in live `132559e1`): the merge sizes
from `max(index_total, highest_position+1)`, so a refused write leaves the board
STALE not WRONG, and `written_at` comes from the shards when stamps disagree —
without that the corrupted board reported `18:02:05Z` while serving 18:25 rows and
was **unfalsifiable** to any watcher keyed on `written_at`.

**THE FLIP IS VERIFIED IN PRODUCTION `[2026-08-31 22:50:26Z]`.** `cards` split into
per-sport keys makes the combined key FLAT in row count (451 → **0 B/row**,
measured on the real writer). `SYNDICATE_LAYER2_CARDS_INLINE=0` is live on
refresh-worker `7e678674`; web `7e678674` was deployed FIRST and its deployed SHA
confirmed to contain `_hydrate_layer2_cards` (it had ZERO an hour earlier — that
gate prevented a silent `cards_present=0`). Two clean pre-flip cycles passed
(1468==rows, 1498==rows, three sports each).

**EXERCISED AND PASSED** on the first rebuild under the flip: `combined_keeps_cards=False`
with `cards_present=2216 == rows`, all three sports — the writer stopped filling the
combined key AND web served every card back from the shards. The combined key is now
FLAT in row count, so the ~3,600-row ceiling that made `per_sport=3000` corrupt the
board is GONE. **A cap raise is now defensible but UNATTEMPTED, and must be measured
against the COMBINED key, not the shards** — that mistake caused the 18:25Z incident.
The 1534 → 2216 row change is SLATE (soccer 187 → 834), not headroom. **REVERT:** set
`SYNDICATE_LAYER2_CARDS_INLINE=1` and redeploy.

**CAPS NOW STAGED AT 2000/6000, NOT DEPLOYED `[2026-09-01 01:3xZ]`.**
`SYNDICATE_LAYER2_ROWS_PER_SPORT=2000` + `ROWS_TOTAL=6000` are SET on
refresh-worker but the live SHA `6d024dc7` predates them; the 75% warn threshold
(`c461693e`) is on main and also undeployed. Both apply on the next
refresh-worker deploy by anyone. **MEASURED SAFE against REAL production rows —
combined key 220 B (0.0%), worst shard 50.6–55.2%** — which is the check that was
skipped before the 18:25Z incident. **UNTESTED AND UNTESTABLE TONIGHT: the board
is MLB-ONLY at ~547 rows** (slates finished; `LAYER2_BOARD_HEALTH` 01:14:48Z mlb
547, ncaaf 0, soccer 0), so nothing approaches even the OLD 1000 cap. Verifiable
only on a full multi-sport slate. **Two caveats:** the shard percentage is
SLATE-DEPENDENT (same config read 55.2% on a three-sport board, 50.6% on tonight's),
and 3000/sport sits at 74.6% — just UNDER the 75% line, so the warning is NOT a
guard against a 3000 raise.

**ALL THREE INCIDENT DEFECTS ARE CLOSED AND VERIFIED `[2026-09-01 00:15Z]`:** (1) the
refused write that left CORRUPTION not staleness — `865c89be`; (2) the shed that could
not shrink the combined key — cards split + flip; (3) the size instrument that measured
a payload nothing writes — `6d024dc7`, live 23:41:30Z on refresh-worker.
`SHORTLIST_PERSIST_LARGE` is GONE; `LAYER2_KEY_LARGE` reports **one number per KEY** and
names the lever that matches whichever key is biggest. Verified over two builds
(23:54:28Z, 00:15:02Z): both counters 0, `cards_present == rows`. Before the fix it fired
on EVERY build at `88.5 → 90.6 → 116.8 → 122.5` pct on a healthy board, advising a cap
that was not the constraint. **Do not act on any surviving reference to
`SHORTLIST_PERSIST_LARGE`; it no longer exists.** `openings` needs no split — `openings_index` never reaches the artifact.

**The board is GROUPED BY SPORT and always was** (FLOOR-THEN-MERIT, `layer2_board.py:2744`,
`4ef894e3`/#524) — NOT a sharding artifact. Reading `rows[:25]` reads the top of the
FIRST SPORT, not the board.

## [layer2-realized-accuracy] THE LAYER 2 BOARD'S REALIZED ACCURACY — the portfolio book is the surface, and the measurement chain is broken in four places `[verified 2026-08-31T17:3x-18:0xZ, lane layer2-accuracy-audit]`

**START HERE FOR ANY BOARD-ACCURACY QUESTION, NOT AT THE EVALUATION LEDGER.**
`pipeline/portfolio_commit.py:357` commits BOTH the paper and live portfolios
straight off `read_layer2_shortlist`, so `/api/portfolio/paper?date=` and
`/api/portfolio/live` are direct measurements of this board. The evaluation
ledger is the learning loop's INPUT, not the accuracy surface, and it currently
settles 0.2% (19,692 settleable, 35 settled).

**7 days, 2026-08-24..08-30, by bet type (paper):** game_line 142 settled 56.7%
**+25.3% ROI [95% CI +7.2..+43.4]** — the only bucket excluding zero;
game_total 141 / 47.5% / +9.8% [-9.3..+29.0]; player_prop 119 / 37.8% /
**-13.5%** [-33.5..+6.5]. **REAL MONEY INVERTS game_line:** h2h+spreads
12W-23L = **34.3% win, -23.9% ROI**. By sport (paper): mlb 375 settled (93% of
all), wnba 22, soccer 5, nfl 0, **ncaaf 0 — never bet, ever**.

**FOUR BROKEN LINKS, each measured, working backward from the board:**
1. **Board retention is ~4 days.** `/api/board/layer2-shortlist?date=` answers
   `no_shortlist_artifact` for 08-25/26/27. No retrospective longer than that
   is possible.
2. **MLB grading joins ~1 game in 14. FIX IS LIVE AND HAS NOT MOVED THE
   NUMBER. DO NOT RECORD THIS AS FIXED.** `[2026-08-31, lane layer2-accuracy-audit]`
   Baseline across the full window, both disks agreeing: `rows.all` =
   1/1/2/1/1/1/7 for 08-24..08-30 with 0/14/14/6/12/12/13 `Missing game-line
   match` warnings — **14 graded rows total, 71 lost joins.** That supply is
   what starves settlement (19,692 settleable, 35 settled).
   **WHAT IS LIVE:** `49c43aeb` (`_odds_paths` best-found-not-first-found +
   `daily/snapshots/` search), `04185203` (multi-date backfill), `a35591dc`
   (publish the rebuilt payload). `132559e1` (re-run a date that built but
   never published) is on main, NOT live.
   **THE BACKLOG REGRADE RAN AND RECOVERED NOTHING.** All seven dates rebuilt
   `ok=True` 19:03:47-19:08:33Z, each in **0.4-0.9 seconds** reporting
   `cards: 1`. A 14-game slate cannot be joined and graded in 0.4s. `ok=True`
   is an exit code, not a result.
   **WHY THE 14/14 PROOF DID NOT TRANSFER — READ THIS BEFORE TRUSTING ANY
   ARTIFACT-BASED PROOF IN THIS REPO.** The fix was proven on the freeze and
   live docs pulled from `/api/ops/artifacts/export`, **which runs on WEB and
   reads WEB's disk**. refresh-worker has its own disk. The proof established
   "the resolver works given these files present" and was used to claim "works
   on the worker", which was never tested. Presence is not reachability, across
   a service boundary this repo documents.
   **RESOLVED, and the resolver fix WORKS `[verified 2026-08-31 20:33Z]`.** The
   freeze IS reachable on refresh-worker at `daily/snapshots/<date>/`:
   2026-08-30 now reads `(pregame-freeze, 14 games)` with `Missing game-line
   match` **13 -> 0**, and raw moneyline candidates went **1-4 -> 12** against
   three pre-fix control dates. **The graded ROW count did not move (7 -> 7)**
   because `caps.ml = 1` absorbs the whole gain — so my claim that the join
   rate was starving settlement is **FALSIFIED by its own fix**. Graded rows
   come from the locked card, i.e. the policy's picks. See `todo #610`.
   **MLB prop supply is a SEPARATE defect (`todo #611`):** the prop pregame
   seal has produced nothing since 2026-08-16, so hitter/pitcher props grade
   against a post-slate remnant (~1 game). Leading cause **cadence** — measured
   2026-08-31, the MLB refresh ran 22:12:30Z against a 22:05:00Z first pitch,
   so `slate_started` was True and props were skipped by design. Not yet proven
   to be the whole cause. MLB odds refresh runs on **live-odds-worker**.
   **THE READING THAT DECIDES IT** is the always-on diagnostic shipped in
   `49c43aeb`: `Game lines read: <path> (pregame-freeze|live, N games)` in the
   payload warnings. `(live, 1 games)` => freeze unreachable worker-side, fix
   inert in production. `(pregame-freeze, 14 games)` => freeze found, failure
   is elsewhere. **It needs `132559e1` deployed** — the seven payloads carrying
   it were built before the publish call existed and nothing exports them.
   **MARKERS CANNOT BE CLEARED FROM OUTSIDE, measured:**
   `keyvalue/expire-run-artifacts` returns `matched_keys: 1` (surgical) and
   `skipped_no_run_stamp: 1` (refuses — run-stamped keys only); `keyvalue/sweep`
   only touches 10-day-stale keys. Hence the self-heal in `132559e1`.
   **THREE INSTRUMENTS WERE BLIND, all chosen for reachability rather than for
   answering the question:** `/mlb/api/market-accuracy` (wrong disk, and the
   backfill had no publisher), `graded_rows_available` (STALE — `epoch`
   unchanged for ~2h; moves only when the settlement autorun fires), and the
   builder's `stdout_tail` (JSON summary only, no warnings).
3. **NCAAF has never produced a graded row.** `_ncaaf_graded_rows_for_date`
   reads `cfbd_lines_*.json`; zero in the hot-artifact set.
4. **Soccer's biggest board market is ungradeable by construction.** Grader
   covers 3-way ML / totals@2.5 / BTTS; the board's #1 market is
   `alternate_totals_corners`, **573 of 2,623 rows (22%)**.

**THE FUNNEL IS THE OPTIMIZATION TARGET.** Refusals 08-24..08-31:
`no_model_edge_pct` **2,506**, `below_min_ev_pct` 1,567, below_min_stake 46,
zero_kelly 37 — ~4,150 against ~458 orders. Board side agrees:
**`model_edge_pct` is numeric on only 902 of 2,623 rows (34.4%)**,
`model_ev_pct` on 201. `ev_basis` = market_fair 1,451 / model_edge 184 /
model_probability 17 / unset 971 — on a `market_fair` basis the board is a
stale-price detector, not a model-vs-market edge.

**BOARD QUALITY, n=2,623 over the 4 dated snapshots:** books_quoting<=1 on
**1,511 (57.6%)**; book_age median 4,498s, **p90 36,816s (10.2h)**, >6h 21.3%,
`suspect_stale` 8.8%; movement not tracked 42.1%; `ev_pct`>0 on only 444
(16.9%), median **-2.35%**; model_skill measured 625 / unmeasured 882 / no
projection block 1,116. **Composition mismatch:** soccer 51% of board / 1.2% of
settled bets; ncaaf 33% / 0%; mlb 16% / 93%.

**NOT MEASURED, and it is the read that decides how to rank:** whether the
board's own `ev_pct`/`model_edge_pct`/`score` PREDICT the outcome. The
portfolio endpoints serve settlement marginals only (`by_sport`,
`by_market_family`, `by_venue_family`), never per-order rows, so no calibration
curve exists. Exposing settled orders with their board fields is the unblock.

## [layer2-score-outcomes] THE BOARD'S SCORE, GRADED ON OUTCOMES AND CLOSES FOR THE FIRST TIME -- real price edge, fee-blind ranking, non-monotone deciles `[2026-09-21, lane layer2-score-outcome-calibration, MEASURED on production files; fee-net score, score_v2 shadow + recorder fields and the venue fee/ceiling LIVE and VERIFIED 2026-09-21/22]`

**Read `findings_2026-09-21_layer2_score_outcomes.md` before changing any score term.** Three datasets: the recorder graded row by row (194,983 rows, 09-14..09-20, `scripts/score_ranking_backtest.py`), CLV on published openings with today's score recomputed exactly (157,079 rows, 931 games, 82 slates, 09-01..09-20), and paper bets (2,699 settled).

- **Price edge is REAL:** today's top-10 per slate beat the same book's close by +3.94% ROI-equivalent [+3.19, +4.80], 59.5% of the time. Outlier prices (5+ pp off the median book) correct toward us (+4.59%): no winner's curse in CLV terms.
- **But the ranking is FEE-BLIND:** Kalshi rows trail Kalshi's own close by -1.58 pts [-2.05, -1.15] before fees; 90 of 109 positive-EV Kalshi rows on the 09-21 board are non-positive after the fee; paper orders above 5.27% stated EV (all Kalshi/Polymarket) lost -26.7% [-46, -6].
- **Deciles are non-monotone:** top score decile ROI -14.9%, no better than deciles 2/3/6/8; paper bets hit 45.6% vs 45.2% break-even.
- **Efficient markets are where edge is least real:** 7+ books quoting = lowest CLV (+1.57%) and -13.8% ROI [-26, -3]; main pregame lines at EV 2-5.27% -21.2% [-37, -3].
- **`book_margin_model` fair is overstated 8.5 pp** (hit 18.0% vs 26.5%, 264 games).
- **A global favourite-longshot recalibration was measured and REJECTED:** slope > 1 in aggregate, but +EV longshots are calibrated; the +EV shortfall is at even money.

**LIVE AND VERIFIED (2026-09-21/22):** the fee-net value term (`SYNDICATE_SCORE_FEE_NET=1`, `dd43fd49`; MLB Kalshi half-rate series `03d3f801`, live 23:03:59Z 09-21 -- the first MLB fix `569ebca1` was INERT, 0 of 82, because the ticker is stamped after scoring); the `score_v2` shadow on every row (quarter-Kelly growth at the fee-net price x reliability; ranks nothing) and the recorder's `s2/n2/fb/bk` fields (`053ddd9e`); venue plans refuse `venue_ev_implausible` (> 5.263%) and `below_min_ev_pct_net_of_fee` and size on the fee-inclusive price (`4ee86561`). All on refresh-worker since `f0e60bec` 2026-09-22 00:12:34Z: Kalshi venue positions 53 -> 6, max EV 12.63 -> 5.11. Polymarket charges no fee at submit (`210dd3aa`, live-odds-worker 13:53:35Z 09-22). `ev_pct` stays gross. **Fee-netting beats the old score: +0.71 pts fee-net CLV at the top 25 [+0.40, +1.04], 82 slates.** The Kelly re-rank raises the top-10 break-even 0.378 -> 0.464 at equal edge overall, but is sport-dependent (soccer +3.00, NCAAF -2.71): NOT promoted, todo `#679` step 5 after 14+ days of recorder grading (from 09-22). The live-order half of the ceiling is owed by scheduled task `venue-fee-ceiling-live-orders-reading-0922` (13:00 CT 09-22).

**FLEET, VERIFIED 2026-10-03/04 (session 05b01a84):** still live after the move to the local fleet. Refresh-worker's process env carries `SYNDICATE_SCORE_FEE_NET=1`, and the served board scores 212/212 fee-venue rows on fee-net EV (193/193 NFL Kalshi; read ~23:40Z 10-03). It came only from the imported Render snapshot; it is now PINNED in `~/syndicate-prod/local_production.env` (2026-10-04 16:29Z, all roles, no restart; `deploys.md`).

  **THE FIRST SLATE AFTER THE DEPLOY WAS GRADED, AND IT IS NOT A VERDICT** `[2026-09-22, session dc70079c, no lane, substrate render]`. 09-21 was a 14-game Monday (MLB 3 — the whole league, confirmed against statsapi; NFL 1 MNF; NHL 8 preseason; WNBA 2; **no NCAAF and no soccer kickoffs**) and it CANNOT grade the fee-net score, for two structural reasons: the term only moves rows priced at a FEE VENUE (315 rows at the deploy reading, 158 of 1,837 later), and the recorder keeps FIRST sightings, so most of the day carries a pre-change `sc` even though the served board rescored it from 16:49 CDT. Measured anyway, 182,769 rows graded 09-14..09-21, bootstraps over GAMES: served-equivalent 7,124 rows **hit 48.1% vs 51.6% break-even, ROI -10.2% [-12.3, -7.0]**; bet window (EV 2-5.26) **-1.4% [-17.4, +20.4]** against a **-2.1%** week-before baseline; top-10 per slate **+15.1% [-42.5, +76.8]** against **+0.9%** — every contrast spans zero. **Deciles are still non-monotone** (top decile -16.7%, second worst of ten). `score_v2` on the 3,595 rows carrying `s2`: top-25 **hit 62.9% vs 53.1% break-even, ROI +6.4% [-11.9, +24.2]** against `sc`'s **+1.7% [-33.7, +41.5]** on the same rows — same direction as the in-sample fit, n=35, **filed as a LEAD, not a result**. Full working: `findings_2026-09-22_layer2_board_0921_reading.md`.

  **THE OWED VERIFICATION NOW HAS AN OWNER AND A DATE** `[2026-09-22]`. Scheduled task **`layer2-fee-net-7-slate-reading-0929`** (2026-09-29 10:00 CDT; brief `scheduled_task_layer2_fee_net_7_slate.md`) runs the paired top-K contrast with its verdict rule pre-registered (MET / INCONCLUSIVE / NOT MET on the top-25 interval) and fires on 09-29 rather than 09-28 because the recorder route needs 7 slates of `s2`/`n2`/`fb`/`bk` from 09-22. **`layer2-score-v2-promotion-decision-1006`** (2026-10-06 10:00 CDT; brief `scheduled_task_score_v2_promotion_decision.md`) is `#679` step 5, decided per sport, with a mandatory multiple-comparisons guard. Both are READ-ONLY and recommend only; neither deploys or promotes. **UNVERIFIED: whether either fires unattended** — scheduled tasks run only while the desktop app is open, otherwise at next launch.

  **THE OUT-OF-SAMPLE READING CAME BACK MET** `[2026-09-29, scheduled task layer2-fee-net-7-slate-reading-0929, read-only, substrate render, origin/main a5b06c7b]`. Fee-net CLV of the top 25 per date x sport slate, paired, the fee-net score minus the old score: **+0.65 pp [+0.45, +0.86]**, bootstrapped over 231 GAMES, **40 slates over 8 dates (09-21..09-28)**. Slate-paired it is +0.70 [+0.44, +0.97], against the in-sample +0.71. The top 10 is +0.54 [+0.20, +0.89]. The contrast was measurable: 211 of 853 picks differ, and the top-25 fee-venue share went 29.5% -> 4.9%. **It also holds on GROSS CLV (+0.29 [+0.10, +0.47])**, so it is not only the fee being charged to the old picks. MLB is the weak sport (+0.40 [-0.17, +0.94]). **The recorder route (outcomes, 7 dates) is uninformative**: -25.7 [-81.7, +6.6], caused by one +9900 Kalshi soccer row, and -0.6 [-11.7, +9.7] ex-soccer. **The stated-EV > 5.27% paper bucket is EMPTY** (0 of 3,600 orders, with the neighbouring buckets full). **The Kalshi half of the venue ceiling is DISCHARGED**: 26 live orders from 09-26, all <= 5.263 and all positive after the fee charged. `score_v2` is still a tally for `#679` step 5 (about 10-06). The section 6 paired script was never committed and was reconstructed for this run. Working: `findings_2026-09-29_layer2_fee_net_out_of_sample.md`. Also: `/api/portfolio/live` filters by `?on=<date>|all`, not `?date=`.

  **`score_v2` PROMOTION DECIDED, PER SPORT: DO NOT PROMOTE ANYWHERE** `[2026-10-06, scheduled task layer2-score-v2-promotion-decision-1006, read-only, substrate local fleet + Render pull for 09-21..09-28, origin/main 51d68f1a]`. The pre-registered rule is fee-net CLV, `s2` rank minus live `sc` rank, top 25 per date x sport, <= 3/game, bootstrapped over GAMES. The window is 09-22..10-05 minus 09-29 (the fleet has no 09-29 openings): **62 slates, 340 games, overall -0.04 [-0.17, +0.09]**, which reproduces the in-sample equal edge. **NCAAF -0.28 [-0.67, +0.11]** (106 games / 10 slates; first week -0.61 [-1.16, -0.06], second +0.16, so the halves disagree). NFL +0.04 [-0.14, +0.24] (32 / 13). MLB -0.19 [-0.58, +0.14] (87 / 11, regular season and postseason mixed). NHL -0.06 [-0.18, +0.05] (76 / 11, preseason). **Soccer NOT DECIDABLE**: -0.02 [-0.12, +0.06] on 17 games, and only 5 of 159 picks differ, because the CLV report resolves ~30 soccer rows a day and **0 on 10-03/10-04** while the fleet holds 967 soccer openings for 10-04 (a LEAD, not investigated). **WNBA +0.96 [+0.15, +1.78]** on 22 playoff games is the one interval clear of 0, but it has no in-sample sign to agree with, and one in six is what chance gives, so it is a lead and not a discovery. Nothing was REJECTED. The shape held (top-25 break-even 0.452 vs 0.413), but **beat-close did not** (59.2% vs 61.0%). Recorder outcomes (secondary, 467,833 graded, `s2` on 100% of rows) were +9.8 [+2.5, +16.9] at the top 25, and that number is driven by `sc` hitting below its own break-even (0.398 vs 0.424). It changes no verdict. A higher-hit, shorter-price board is a preference for the user to state. Working: `findings_2026-10-06_score_v2_promotion_decision.md`.

## [layer2-movement-term] EVERY LAYER 2 ROW IS NOW COMPARED WITH ITS OWN LINE'S OPENING — line_moved 913 -> 0, verified `[2026-09-20 16:23Z -> 2026-09-21 14:41Z, lanes layer2-line-movement-scoring / layer2-line-move-magnitude]`

**ADVERSE-MOVEMENT CHECK `[verified 2026-09-21, lane layer2-adverse-movement-sanity]`:** the top of
the board is enriched for price moves AGAINST the pick (67% of the top 100 vs 50% board-wide) because a
lengthened price carries more EV (H1). Those rows are NOT adverse selection: same-book forward CLV
(observation -> close) on 09-20's finished, trail-covered games, toward minus away -- nfl -9.92
[-11.49, -8.36] n 213/206, wnba -6.50 [-7.62, -5.38] n 382/466, mlb -14.23 [-20.15, -8.32] n 31/31;
circular controls near 0. Away-moved rows revert and beat the close.
**RE-RUN `[verified 2026-09-25, 09-20..24, event-clustered]`:** same-book price forward CLV toward
minus away: nfl -2.81 (event bootstrap [-11.35, -1.55], 16 games), wnba -3.13 ([-3.94, -2.58], 18),
mlb -7.37 ([-8.61, -6.10], 56). The effect is smaller than on 09-20 but still clear of zero. Circular controls are +1.6..+3.0,
so the reversion is PARTIAL. NCAAF is UNRESOLVED: -2.53 but on ONE game (11/11 keys); re-run after the 09-26 slate.
**THE SINGLE-BOOK TERM IS OFF `[verified 2026-10-02 17:42Z, a804550e, user decision, lane layer2-freshness-1h]`.**
Same-book drift with the consensus HELD reverts (MLB mirror 07-07..08-09, 408 games: longer +0.39 pp
[+0.29, +0.52], shorter -0.33 [-0.46, -0.21]), so `blended_score` no longer adds it
(`SYNDICATE_SCORE_SINGLE_BOOK_MOVEMENT=1` restores). The MARKET's move still ranks, through EV priced
against the current consensus, and is published as attribution-only `score.market_move_component`
(consensus pp / implied price). Fleet board after: 0/3,381 rows carry a movement component,
`rows_refused_by_movement` 490 -> 0, `market_move_component` sign = consensus arrow 1,792/1,792. Consensus
moves themselves are small and sport-inconsistent (MLB -0.09/+0.11 pp toward/against; NHL +0.62/-0.56 on 8
games) -- no fixed-sign extra term; measured NIGHTLY per sport by `scripts/consensus_movement_by_sport.py`
(scheduled job `movement-by-sport` 10:30 local; reports/intelligence/movement_by_sport/<date>.json)
(`findings_2026-09-21_top_opps_adverse_movement.md`, `findings_2026-10-02_layer2_market_moves_away.md`).
**MOVEMENT ON THE BOARD IS THE MARKET'S, END TO END `[verified 2026-10-02 20:45Z on the fleet, 3121b0c4, user
decision "NOTHING should reference just a single book", lane layer2-freshness-1h]`.** Same-line
`movement_vs_pick` = the no-vig consensus move (`movement_fair_from` -> `movement_fair_to`, +/-0.25 pp; `unknown`
when either end lacks a consensus -- never a book fallback); the sparkline plots that consensus
(`clv_price_trail.fair_move_series`, basis `consensus`; trail points carry `f` again); steam fires on the
consensus moving >= 2.42 pp in 3h (`steam_basis=market`); the card shows no book price, name or "book last moved"
clock. Served board: verdict vs consensus sign 0/3,247 disagree, sparkline slope 0/2,262. Same-book
`movement_price_*` stay as DATA (CLV harness, the gated-off term). Line-moved rows keep the line verdict.

**Movement is the board's second-largest value term and was already wired end to
end** — unusual here. `blended_score` = `ev_pct` + capped sim + capped movement,
then `min(value, value x reliability)`.

**DEPLOYED COEFFICIENTS, FITTED OUT OF THE SERVED PAYLOAD rather than read from
config** (1,413 real delta -> component pairs, rms 2.7e-5): **weight 0.05, cap
1.0, saturating curve** — equal to the code defaults, so no env drift.

Served board 2026-09-20T16:23:40Z, 2,000 of 5,556 rows:

    term                  coverage   non-zero   mean |x|   signed mean
    ev_component            100%        —         2.585        —
    movement_component      94.3%      70.7%      0.343      -0.255
    sim_component           76.1%      76.0%      0.740      +0.223

**LINE MOVEMENT SCORED EXACTLY 0.0, and it is the sharpest class of move.**
`_movement_from_opening` withholds `movement_price_delta` when the line moved —
correct, a price at a different handicap is not a price move — and NOTHING
replaced it. The 114 rows with a null `movement_component` were **exactly** the
114 `movement_basis=line_moved` rows. The steam detector reads the same withheld
delta, so steam on a line move was **structurally impossible**, not rare.

**MOVEMENT IS A NET PENALTY**: 1,151 rows negative vs 262 positive,
`movement_vs_pick` 60.5% away / 15.8% toward. Of 357 `rows_admitted_by_blend`,
movement admitted **0** and the sim **38** — and demotions were UNCOUNTABLE,
because a dropped row is not in the served payload either. Line-moved rows split
**59 away / 55 toward**, i.e. balanced: a discovery signal, not another penalty.

Removing the term reorders **99.5%** of rows (median 61 places of 2,000).

**DEPLOYED AND MEASURED** (refresh-worker + web `96e17478`, live 18:25:13Z; read against
`written_at` 18:34:07Z): line-moved rows scoring nothing **1266 -> 160**, so **1,063 rows now
score a line move that scored 0.0**. `rows_refused_by_movement` 349, `rows_admitted_by_movement`
167 (it had admitted 0). Signed mean **-0.2545 -> +0.0170**: no longer a net penalty. Cap held.
The moneyline line-gate waiver (`088f39fe`) is also live.

**THOSE 1,063 WERE MOSTLY NOT MOVES — FOUND 2026-09-21, FIXED AND VERIFIED THE SAME DAY.**
The openings index in `pipeline/layer2_shortlist.py` was keyed by the LINE-LESS
`movement_join_key`, first write wins, while the board publishes several lines of one bet
at once -- so every line but the first-recorded was compared with a DIFFERENT line's
opening. Live board 13:52:19Z: 538 of 912 line-moved rows (59%) still had their opening
line published in the same build; 506 were scored at median |component| 0.975 (233 at the
cap) against 0.352 for the rest.

**FIXED: a PER-LINE openings index** (`c1710042` + `c70329c2`, refresh-worker live
2026-09-21T14:36:42Z). `index_openings` keeps the earliest opening per bet AND the first
opening at each line; `_movement_from_opening` uses the row's OWN line first and the earliest
only when the row's line was never published. **Verified on the 14:40:44Z board, 4 of 4:**
`line_moved` **913 -> 0**; `movement_opening_match=same_line` on **1,949 / 2,000**; rows at
the cap **317 -> 63**; `rows_admitted_by_blend` 119 -> 112 (negative control). The other 51
rows are moneyline (`earliest_line`, line None both ends, `088f39fe` waiver) and get a price
comparison too. So the board's movement term is now, in effect, PRICE movement of the same
bet at the same line -- the calibrated path.

**THE CROSS-HANDICAP MAGNITUDE STILL EXISTS FOR GENUINE LINE MOVES AND IS STILL UNSOUND**
(`|fair_now - fair_open|` at two handicaps; can contradict its own sign) -- but on the verified
board it has **0 non-moneyline rows to act on**. Whether genuine line moves need a better
magnitude is an OPEN question, not a live defect.

**THE SAME-BET FIX (`d419cc24`) WAS FALSIFIED AND REVERTED (`f1fe4ee1`) — and the cause was
mis-diagnosed at first.** 174 of 342 scored rows conflicted. It was blamed on inconsistent
alternate-line fairs, from one vivid spreads row; decomposing all 173 showed **86% had a
correctly monotone curve** (only 14% did not) and only 7 were spreads. The dominant cause was
the openings index above -- the opening read at L0 was often not that bet's opening.

**THE WEIGHT REMAINS UNVALIDATED.** `scripts/decompose_movement_clv.py` ran end to end
2026-09-20 (n=101 from one 35-minute trail chunk, one date, one sport) after three of its own
defects were fixed by running it; **no CLV result is claimed.** It measures FORWARD CLV
(observation -> close), because movement is a leading segment of the open -> close path and
the naive contrast is circular.


## [sim-weight-clv-decomposition] `_SCORE_SIM_WEIGHT`'s OWN UNBLOCK CONDITION WAS RUN, AND THE ANSWER IS NO — leave `(0.125, 1.5)` alone `[2026-09-04, lane sim-clv-decomposition, READ-ONLY: no deploy, no env var]`

**A non-zero `sim_component` does NOT predict better CLV.** In the direction the
board rewards it predicts slightly WORSE CLV. Measured at adequate power — this
is a falsification, not an underpowered null.

**THE ORDER-SIDE JOIN IS DEAD, AND NOT FOR A SAMPLING REASON.** `_LEAN_FIELDS`
began persisting `model_edge_pct`/`ev_pct` at `04187cdf` (2026-09-03 14:22 CT)
and `sim_view` at `cb223b62` (17:26 CT); settlement is a once-per-Central-day
job at ~06:00 CT. Production `/api/ops/execution/ledger-summary?days=60&mode=paper`:
`sim_view` on **104 of 852 orders (12.21%)** and **13 of 667 settled (1.95%)**,
**all 13 `agrees`**. `disagrees` and `neutral` have never been placed ONCE.
Power: a 10pp ROI gap needs **3,796** settled attributed orders (per-bet ROI SD
~110pp) — ~108 days at ~55 attributed/day, and the treatment arm still would not
fill, because `disagrees` is EV-censored by the stake gates. **Do not wait on it.**

**WHAT WORKED INSTEAD.** `clv_opening_ledger._opening_record` has carried
`model_edge_pct`/`ev_pct` on every published row since **2026-08-15**, and
`clv_join` carries both onto each resolved row beside `clv_pct`. `sim_component`
needs no storage — it is exactly `clip(0.125 * model_edge_pct, +/-1.5)`. Harvested
17,714 resolved rows over 21 dates x 5 sports via `/api/ops/clv/report?rows=1`.
Two properties make this arm STRICTLY better than the order arm: it is
**uncensored** (no stake gate), and **`sim_view` IS the sign of `sim_component`**
(`layer2_board.py:3021-3035`), so the sign buckets ARE the agree/disagree split.

**RESULTS.** Pregame closes only (3,563 unknown-timing rows EXCLUDED, not folded
in; 40 in-play excluded; n=14,111). Book scopes never pooled. Fixed-effect pooled
WITHIN-CELL differences, stratified on sport x market x side x price bucket, cells
>=15/arm. CLV in **probability points**:

    contrast                                    diff     95% CI            n a/b
    props (book_agnostic) positive - negative  -0.113  [-0.253, +0.027]  2717/2448
    props (book_agnostic) has-view - absent    +0.176  [+0.074, +0.277]  6160/2658
    game lines (same_book) positive - negative -0.186  [-0.340, -0.033]  1309/1069
    game lines (same_book) has-view - absent   -0.099  [-0.237, +0.039]  2280/757
    props CAPPED - uncapped (positive only)    +0.017  [-0.155, +0.189]   655/2214
    game lines CAPPED - uncapped (pos only)    +0.010  [-0.511, +0.532]    40/119

Negative in BOTH scopes; the game-line CI excludes zero; 16/22 props cells and
12/17 game-line cells put the endorsed arm behind. Props dose-response is
monotone the wrong way (Q1 -1.500..-0.604 -> +1.6026 CLV; Q5 +1.248..+1.500 ->
+1.0805). **Powered:** props detects 0.25pp at 1,297/arm and has >2,400/arm, so
a props effect above **+0.03pp** is ruled out at 95%.

**HELD OUT, THE SIGN DOES NOT REPLICATE — and the two scopes disagree about what
tail calibration (shipped 2026-09-01) did:**

    props      PRE  -0.4137 (z -3.54, 12 cells)   POST +0.1155 (z +1.13,  9 cells)
    game lines PRE  -0.1245 (z -1.32, 15 cells)   POST -0.5177 (z -2.74,  5 cells, 247 rows -- THIN)

**COMPONENT AGAINST COMPONENT:** `corr(ev_pct, clv)` +0.4109 props / +0.0673 game
lines; `corr(sim_component, clv)` **-0.0821 / -0.0454**; and the load-bearing one,
`corr(ev_pct, sim_component)` = **-0.3644** — the terms pull against each other,
so weight moved onto the sim comes off the better-correlated term. **Caveat:** in
`book_agnostic_close` the opening is our best-of-N price and the close is
market-wide, so a high-EV row is far from consensus BY CONSTRUCTION and +0.411 is
inflated. In the clean `same_book` scope the EV contrast is -0.132 (z -2.03) —
*neither* component beats the close there.

**THE ARITHMETIC SCREEN CANNOT GATE A WEIGHT CHANGE, and this is its own finding.**
`scripts/score_sim_weight_impact.py` returns the IDENTICAL PASS at weight 0.125,
0.25, 0.5 and **1.0** with the cap at 1.5: `promoted` fires only when
`-5 + contribution > 0`, and the cap bounds contribution at 1.5. Uncapped its
boundary is `5.0/10.36 = 0.4826` (the spreads median), i.e. **3.9x headroom above
today's value**. It screens the CAP and is BLIND to the WEIGHT. Still a valid cap
screen; never cite it as validation of a weight.

**DECISION: LEAVE BOTH ALONE.** Do not raise (claim falsified at power; terms
anti-correlated). Do not lower to 0.0 — `blended_score` then reduces to `ev_pct`,
identical for every side under a proportional de-vig, so the board cannot pick a
side at all and the screen FAILs it; the measured cost of keeping 0.125 is at most
0.19 probability points, which is cheap for the only side-picking capability the
board has, and props presence is worth +0.176 [+0.074, +0.277]. Do not touch the
cap — inert in CLV terms but the only structural bar to the 2026-08-08 domination
failure. The surface's "price-led, sim-breaks-ties" description stays CORRECT.

**WHAT WOULD CHANGE IT.** POST-calibration props is the one cut that moved toward
the sim (+0.1155, z +1.13, n 1156/982). Re-run `scripts/decompose_sim_clv.py` over
2026-09-01..~09-18 once that window stands alone at ~2,500/arm. A positive
`positive - negative` with a CI excluding zero, AND game lines no longer negative,
is the first real evidence for a raise — and it is a NEW hypothesis, because this
data generated it.

**NOT CLAIMED:** this is the published BOARD population, not the bet slate (the
right population for a RANKING weight, not a claim about fills); CLV is not ROI;
the HRR-poisoned window 2026-06-04..07-08 **cannot** contaminate it — the openings
ledger starts 2026-08-15 and returns 0 for 08-14 and earlier.

## [layer2_board_display] LAYER 2 BOARD -- USER-VISIBLE DISPLAY BUGS, 2026-08-20 AUDIT

### 2026-08-21 -- FOUR MORE, ALL THE SAME SHAPE: a number computed in one frame, displayed in another `[code + artifact evidence, NOT a served-board read -- see the gap below]`

Found from a user screenshot of the served board (one MLB game, all LIVE rows).
Fixed on `claude/layer2-odds-refresh-kbcxs8`, lane
`layer2-sim-view-and-live-projection`. **NOT deployed** -- `autoDeploy = no`.

- **`Win%` WAS THE BOOKS-QUOTING MULTIPLIER, NOT A PROBABILITY.** `layer2_board.py`
  published `score["book_confidence"]` as `confidence`, and
  `intelligence.html:2180` renders `confidence` as the column labelled **Win%**.
  So **"Win% 100%" meant "5+ books quote this market"**. Confirmed 5/5 against the
  screenshot with nothing left over: 1 book -> 50%, 2 -> 70%, 3 -> 85%, 14 -> 100%,
  21 -> 100%, exactly `_book_confidence`'s `((1,0.5),(2,0.7),(4,0.85))` ladder.
  This is the most severe of the four: a reader takes it as a certainty.
  Now carries the side-correct model probability; blank where there is no model.
- **`model_probability` WAS THE WRONG SIDE'S.** `layer2_board.py` published
  `projection["model_prob_over"]` with no side awareness. That field is always the
  OVER/HOME framing -- the same file proves it at `_model_edge_for`, which maps
  `"home": model_prob_over`. `sim_view` IS side-adjusted, so **away and draw rows
  rendered a coherent badge beside the other side's probability**. Repro:
  home -> `agrees`/0.62 (right); away -> `disagrees`/0.62 (away is 0.38).
  Fixed by `_model_prob_for_side`, mirroring `_model_edge_for`'s three-way/two-way
  logic rather than reimplementing it.
- **THREE HITTER MARKETS COULD NEVER PROJECT.** `_HITTER_BUCKETS` named mean fields
  that do not exist in the artifact, so `projected` was `None` on every row of
  those markets forever -- indistinguishable from thin model coverage.
  Measured at bucket-row level against a real `daily_summary` (2026-07-10):

      batter_runs_scored  wanted runs_mean     artifact writes  r_mean
      batter_doubles      wanted doubles_mean  artifact writes  2b_mean
      batter_triples      wanted triples_mean  artifact writes  3b_mean

  Matches the screenshot exactly: all 8 `batter_runs_scored` rows blank, every
  `batter_hits`/`batter_rbis`/`batter_hits_runs_rbis` row populated.
  **MEASURED BEFORE/AFTER ON THE SAME REAL ARTIFACT** (15 games, 6,210 hitter
  bucket rows), which is the strongest evidence in this whole block because it
  is a coverage number rather than a code reading:

      market               mean key BEFORE   before        after (r_mean/2b_mean/3b_mean)
      batter_runs_scored   runs_mean          0/810   0%     810/810   100%
      batter_doubles       doubles_mean       0/270   0%     270/270   100%
      batter_triples       triples_mean       0/270   0%     270/270   100%

  **0% -> 100% on 1,350 projections.** Values are the right MAGNITUDE, not merely
  non-null: triples projects 0.058 against P(1+) 0.057, and for a rare event the
  mean must approximate the probability -- a wrong-field join would not do that.
  **THE FILE ALREADY KNEW** -- `_HRR_COMPONENT_MEANS` is
  `("h_mean", "r_mean", "rbi_mean")`, so the HRR derivation read runs correctly
  while the runs MARKET did not, twenty lines apart.
- **THE LIVE SIM'S VERDICT WAS UNLABELLED.** `live_projection_join` already
  recomputes `edge_vs_market_pct` from `live_prob_over`, so on a re-priced live row
  `sim_view` WAS the live sim's -- nothing said so. "our pregame model dislikes
  this" and "the re-sim, watching the game, dislikes this" rendered identically.
  Now `sim_view: live_disagrees` + `sim_basis`, gated on
  `projection["basis"] == "live_resim"` and NOT on game state, so a pregame
  projection sitting in a live game is not mislabelled live.
- Also: exactly-zero `model_edge_pct` was bucketed as `agrees` (`>= 0`); now
  `neutral`. And `pipeline/layer2_shortlist.py` now PRINTS the live-join
  telemetry (`LIVE_PROJECTION_JOIN sport=... projected=... lens_indexed=...
  miss_player=...`), which previously existed only inside the artifact payload --
  so "why is the Live column blank" was unanswerable from production logs.

**THE VERIFICATION GAP, STATED SO IT IS NOT CITED AS DONE:** none of this was read
off the served board. This session's egress proxy returns **403 for
`syndicate-an21.onrender.com`**, so the evidence is code + the real artifact files
+ the user's screenshot. Per this section's own 2026-08-20 note, checking the raw
shortlist row shape is NOT sufficient for this class of fix -- the read owed is of
`boardContract.cards`. Tests discriminate (5/5 fail pre-fix, pass post-fix), which
is not the same thing as a production measurement.

**Blank LIVE cells are NOT all a bug.** `attach_live_projections`' own telemetry
records the ceiling: the live lens indexed 81 rows against 1,385 live board rows
(2026-08-13). The join cannot project what the lens never produced, so some blanks
are correct and the fix for them is in the lens, not the board. The new log line is
what separates "lens produced nothing" from "lens had rows, join missed".


**All five items from the 2026-08-20 user-directed board audit are FIXED and
LIVE-VERIFIED.** `syndicate/templates/intelligence.html` unless noted.

- **Over/Under picks now show direction.** `propLine()` dropped the
  selection word (`"Under"`/`"Over"`) whenever it matched the card's
  fallback title, which is EXACTLY when both were the same placeholder
  value. **VERIFIED live: 273/273 (100%)** over/under rows show direction
  post-fix.
- **Projected is no longer blank for most moneyline rows.**
  `displayProjection()` had no fallback for h2h (no natural number to
  project pregame). Added a probability-derived fallback. **VERIFIED
  live: 84 of 94** previously-blank h2h `Projected` cells now populated
  (remaining 10 lack `model_probability` upstream — a real backend
  coverage gap, correctly left blank, not fabricated).
- **Live-game Projected/Live/Actual semantics fixed, backend.** Two
  independent gaps: (1) `live_projection_join.py` preserved the pregame
  number under `sim_projected` (`#412`) but then still overwrote
  `projected` itself with the live re-sim value three lines later,
  contradicting its own comment — measured 34/40 live rows with
  `projected == live_projected` pre-fix. (2) `_live_projection_columns`
  (`layer2_board.py`) never mapped `actual_so_far` to `actual` at all —
  zero hits repo-wide before the fix. **VERIFIED live (on the actual
  served surface, `boardContract.cards` — the raw `/api/board/layer2-
  shortlist` row shape exposes this data differently and checking only
  that is NOT sufficient for this class of fix): 36/48** live MLB prop
  cards now show a populated `Actual` and a distinct `Live` projection.
- **Movement/steam display fixed.** `renderMovement()` only read the
  legacy `line_odds_movement` nested shape; the real data moved to
  top-level `movement_state`/`movement_price_delta`/etc months ago
  (`#372`) and the frontend never followed — every tracked/flat row
  rendered blank regardless of real movement data existing. **VERIFIED
  live: 169/169 (100%)** tracked/flat rows now render real movement text
  (e.g. "Odds +226 · 12h ago"). Steam badge logic confirmed correct by
  code read; no real steam event occurred during the verification window
  to observe directly (`steamRows: 0` at check time — a real, expected
  state given the size-and-clock bar, not a rendering gap).
- **Compact game-card "uniformity" was a render-order race, NOT a
  chip-matching bug.** Original hypothesis REFUTED by measurement: chip-
  matching is 100% correct for today's real games (15/15). The actual
  cause: `loadGameChips()` fired AFTER the synchronous initial render, so
  the mini-card strip's first paint always used the chip-less fallback
  style — even for today's real games — then visibly relaid out once
  chips arrived a moment later. Fixed: fetch chips first, gate the
  strip's first paint on a `gameChipsLoadedOnce` flag with a sized
  skeleton placeholder instead of the wrong-shape fallback.
  **NOT live-verified with a timed capture** — confirmed by code read
  (exact line numbers for both bug and fix) plus the existing
  `deriveGameCards` Node harness (unaffected, still 10/10), not by
  screenshot/network-waterfall. Flag this gap to whoever next touches
  the game-card strip.

---

- **The soccer projection read was ONE DATE against a SEVEN-DATE quote window**
  `[moved here 2026-08-18 from a WNBA state snapshot]`. `#379`'s widening shipped
  inert — its only caller never passed `window_dates`. Fixed (`b4d82364`), **NOT
  deployed**. `window="slate"` is required; the resolver defaults to `"day"`.
- **Soccer's `recommendations_<date>.json` is NOT in `HOT_ARTIFACT_PATTERNS`** —
  it lives under `soccer_source/<league>/api/recommendations/` while the allowlist
  covers `source_artifacts/data/processed/`. `/api/ops/artifacts/export` returns
  `count=0` for it. **`/soccer/<league>/api/cards` is the readable substitute.**

## [layer1-layer2-boards] LAYER 1 / LAYER 2 BOARDS — session briefs exist; three facts worth not re-deriving `[code read 08-16 11:2x CDT, NOT a production measurement]`

Full briefs: `.syndicate/brief_2026-08-16_layer1_board.md`,
`.syndicate/brief_2026-08-16_layer2_board.md` (commit `01c53f56`). Lane names
`layer1-board-coverage` / `layer2-board-quality` are RESERVED BY BRIEF and
deliberately NOT opened in `lanes.md` — no session holds them yet.

- **L2 MOVEMENT IS LIVE ON EVERY ROW WITH AN OPENING `[verified in production 2026-09-15 19:57Z, refresh-worker `5686a555` / web `7ed1a18a`, lane `layer2-row-parity`]`.** It supersedes the 08-16 "disabled in code" note.
  - Source: the CLV opening ledger (`reports/intelligence/clv_openings/<date>.jsonl`), joined on `movement_join_key` = event, market, player, segment, side, with no line and no book.
    - Props are included.
    - It does not load the ~20MB odds history that stalled the build in `#372`.
  - Movement fields:
    - `movement_price_delta` is on the continuous cents scale (±100 both map to 0).
    - `movement_vs_pick` is the one direction verdict.
    - Steam needs `movement_basis=same_book`.
  - Sparklines: `clv_price_trail.py` records a change-only price trail each build (`SYNDICATE_CLV_PRICE_TRAIL`, absent = ON).
    - `movement_series` plots the implied probability of the label's own price from our publish to now, so a line cannot contradict its arrow.
    - The no-vig consensus move is `movement_fair_delta_pp`, shown in the tooltip only.
  - The score's movement term is POSITIVE when the market moved toward the pick.
  - Reading on 2,153 rows: `not_tracked` 0; 0 of 1,369 series against their arrow; movement component wrong sign 0 of 1,360.
  - When the L2-A fallback has cards, `read_combined_intelligence_response` withholds legacy prop/game rows: 0 on the board at 19:29:06Z.
- **The L2 scoring model EXISTS** — `blended_score()`,
  `opportunity_signals.py:497-575`, `min(value, value*reliability)`. Auditing it
  is the work; rebuilding it is not. The `min()` is load-bearing (it corrects a
  sign inversion on negative-value rows, `corr -0.8312` vs `+0.8560` control).
- **Layer 1 already publishes its own projection-coverage instrument** — the
  header's `N markets / M with a projection`, via `_classify_enrichment`
  (`layer1_board.py:328`) / `_row_is_enriched` (`:176`). Do not build a second.

**NOT established, and stated here so it is not cited as if it were:** "Layer 2
has no book allowlist" is a **negative from a grep over one file**. Layer 1's
list IS confirmed (`DEFAULT_BOOKS`, `templates/shared/layer1_board.html:267`,
client-side JS). Trace the served `book` field to its writer before acting.

## [layer1-board-date-scoping] THE BOARD WAS DROPPING GAMES TWO WAYS — both FIXED AND VERIFIED; a THIRD (soccer projections, late kickoffs) found 2026-09-19, FIXED `6419eea5` and VERIFIED 18:36Z — `[verified 2026-08-30 05:0x-05:5xZ, web+refresh-worker `d7cda903`]`

1. **A 9pm Central game was invisible.** The grid artifact is keyed by **UTC**
   date; the board scopes by **CENTRAL** game date; the read set was window+today.
   `window=day&date=2026-08-29` served **7 games** while
   `book_grid_2026-08-30.json` held Memphis @ UNLV at `02:19Z` = 9:19pm Central
   on the 29th. **7 -> 8 games, `rows_other_dates=0`.** Same game and cause
   `ncaaf/sources.py` already recorded; that fix corrected ONE consumer and the
   board was the second. Rule now lives in `layer1_board.artifact_read_dates`.
2. **Whole slates had no artifact.** `_SLATE_WINDOW_DAYS["ncaaf"]=7` sized BOTH
   display and BUILD; NCAAF week 1 spans ten days, so the last three days were
   unreachable by date. `?date=2026-09-05` **0 -> 67 games / 353 rows**; 09-06
   and 09-07 also reachable for the first time. Split into
   `artifact_window_days` (never below the display window). **The display width
   is UNCHANGED at 7** and `#565`'s per-sport cost pruning survives — three extra
   shard checks for NCAAF, none for any other sport.
4. **READING THE NEXT DAY'S GRID COULD SHOW ONE MARKET TWICE** `[verified 2026-09-21 17:06Z, web
   `7882372f`]`: a game whose kickoff MOVED (NCAAF announces times late) has quote rows in two
   shards, hence two grids, both inside the window. Served NCAAF 09-26 board: 11 duplicate
   game-market rows on 4 evening games -> 0; `merge_grid_rows_across_dates` keeps the fresher
   `updated_at` copy and the payload reports `rows_dropped_cross_date_duplicates`: 11 at 17:06Z,
   **55 at 19:21Z on grids rebuilt 18:30Z after the NCAAF writer fix** (fresh 09-26 copies win;
   still 0 duplicates; = an offline merge of the same two grids).
3. **THE PROJECTION SIDE OF (1) WAS STILL OPEN FOR SOCCER** `[defect verified
   2026-09-19 16:06-16:10Z, lane mls-board-evening-gaps; FIXED by `6419eea5`,
   VERIFIED 18:29-18:36Z on refresh-worker `aebc040d`: the UTC-09-20 grid reads
   09-19..09-26, `unmatched_by_league` mls 3730 -> 0, and all 13 MLS 09-19 fixtures
   are projected]`.
   - The grid build's soccer projection read (`board_enrichment._attach_projections_by_sport`
     → `resolve_window_dates(..., "slate")`, forward-only) is anchored on the
     artifact's UTC date. The sim files a fixture under its LOCAL date.
   - The UTC-09-20 grid read `recommendations_2026-09-20..26` and reported
     `unmatched_by_league {"mls": 3730}`.
   - All nine MLS fixtures kicking off after 00:00Z carried 0-1 projected rows on
     Layer 1 09-19, though every one was in `recommendations_2026-09-19.json`.
     The four 23:30Z fixtures, in the 09-19 grid, were projected (133-185 rows).
   - Nightly, for every late kickoff. The Ask and prop-evidence readers anchor on
     the local date and are not affected.
   - Also measured there, NOT this defect: the soccer 09-19 grid is `rows_total`
     11,673, `rows_truncated` 5,673. The cap is 6000, applied after a
     `-books_quoting, market` sort. That keeps all 5,143 multi-book rows and
     single-book rows in MARKET-NAME order; 6,538 rows are single-book.

## [board-chip-coverage] Layer 2 compact game cards — FULL chip coverage, verified 2026-08-26

Every compact card on the board resolves a live-scoreboard chip, measured from
refresh-worker logs the same evening:

    mlb 400/400   wnba 400/400   nfl 106/106   soccer 400/400

`CHIP_JOIN_COVERAGE` (`pipeline/layer2_shortlist.py`, per sport, every build) is
the instrument. It reports `chips=`, `chip_dates=`, resolution by index
(`by_id` / `by_matchup` / `by_canonical`), plus `needs_fallback`,
`no_chip_available` and `unknown_no_key` with named samples. Before it existed
this defect class was found ONLY by a person looking at the board — twice.

Three causes were closed, all previously invisible:

* **Phase offset.** The chip build resolved ONE matchday per league from
  `default_week(reference_date=today)`; on a Monday that is the matchday just
  played. 65 of 96 chips described finished fixtures. Soccer
  `no_chip_available` 251 -> 0; NFL was the same defect via an exact-date
  filter, 106 -> 0.
* **Two different names for one club.** Normalisation cannot bridge
  "Athletic Bilbao"/"Athletic Club"; both sides now carry `canonical_team`'s
  answer as a join key.
* **Alias gaps**, named by the telemetry itself: soccer `unknown_no_key`
  7 -> 0.

**The horizon is the CALLER's to ask for** (`include_upcoming`, default False).
`provider.games()` serves the home rail (means "today") and the chip strip
(means "the board's forward horizon"); overloading it silently doubled the
soccer home rail 98 -> 210 while fixing the board.

**The alias map has TWO CONSUMERS WITH DIFFERENT REACH.** `teams_match` falls
through to a shared-suffix heuristic; `canonical_team` is map-only and the chip
join calls it directly. A club can join fixtures fine and still return None for
a chip key. The asymmetry is principled: `teams_match` holds BOTH names and
answers "same club?", so a loose rule is safe; the chip index holds ONE name and
must mint a globally unique KEY, where the same rule mints collisions.

**`DIRECT_FEED_BOOKS` needs no widening.** `near_misses={}` across many builds,
one at 27,070 rows — the aggregator uses no spelling the exact match misses.
Reproduced independently by lane `board-staleness-visibility`.

## [chip-artifact-content-age] A chip artifact's TIMESTAMP and its CONTENT age are different numbers — verified 2026-08-27 (lane `mlb-chip-live-state`); **WORST MEASURED CASE IS NINE DAYS, NHL 2026-09-28, cause FOUND and FIXED** (lanes `nhl-board-row-date-mismatch`, `nhl-sim-artifact-backfill-fabricates`)

**`/api/board/game-chips` `published_at` bounds when the artifact was WRITTEN,
not how old the live state inside it is.** Measured 00:09:03Z, refresh-worker on
`f8d8b05f`: `published_at` 79 seconds old, content two innings — roughly fifteen
minutes — behind StatsAPI. `BOS` read `TOP 3` against `Bottom 5`; `MIL` read
`BOT 1 0-0` against `Bottom 3 4-0`.

**`#564`'s 120s freshness threshold and the page's stale badge both key on
`published_at`, so BOTH read healthy through this.** Same shape as
`[board-quote-staleness]`. A board build that takes ~750s cold stamps its
artifact at the END.

**A PAST DATE IS SERVED FROM ITS ARTIFACT WHATEVER ITS AGE `[verified 2026-11-29 19:03:54Z, web `e0fe19f7f`, lane
`past-date-chips-latency`, todo #871]`.**
- The 120 s bound applies to today only. A date before Central today, whose artifact was written after that date's
  Central midnight, serves `source=worker_artifact_past_date`. The worker's last write lands 12:37-5:53 AM CST the
  next morning (11-19..11-28).
- Later-dated and unclosed same-day chips take the newest artifact's copy; only a sport no artifact closes is rebuilt
  inline (11-25: NBA + NCAAB).
- Switch `SYNDICATE_GAME_CHIP_PAST_DATE_ARTIFACT`: absent = on, `off` = the old full inline build.
- Before the change, every past-date request rebuilt all nine sports inline: ~8.6 s CPU, 68-97 s wall in a contended
  web worker. At the load: 0.37-4.4 s, same-day chips identical to the inline build on 4 dates.
- `GAME_CHIPS_INLINE_BUILD` prints per-sport `[wall_ms, cpu_ms, chips]` for every request-path build.

**NINE DAYS, NOT FIFTEEN MINUTES, AND THE CONTENT WAS ANOTHER DATE'S SLATE
ENTIRELY `[verified 2026-09-28 18:2x-18:5x CT, refresh-worker `fae9aab8`]`.** The
Layer 2 rail carried **7 NHL chips on a date the NHL's own API says has ZERO
games** (preseason ended 09-26). They were `predictions_2026-09-19.csv`
row-for-row AND IN ORDER — `gamePk` 1..7, the row counter — off an artifact
**46 seconds old** with `GAME_CHIPS_PUBLISHED ... ok=True` every ~3 min. Chips
carried `start_time_utc: null` and `status_token: null`, so no scoreboard join
could ever attach a score to a game that ended nine days earlier.

**TWO CAUSES, one per lane, both fixed and measured.** (1) `refresh_nhl_oddsapi.py`
copied the newest OTHER-dated CSV onto today's filename for six REQUIRED_ARTIFACTS
families, firing ONLY when generation produced nothing real — so it could only ever
fabricate — and its sole effect was to empty a WARNING that never gated. DELETED.
(2) `nhl/cards.py` resolved its slate from the FILENAME and never read the row's own
populated `date` column; `_prediction_rows_for_date` now refuses a row naming another
date. **Reading: nhl chips 7 -> 0, total 171 -> 164 (exactly -7), nfl 16 and soccer
148 unchanged**, off the first artifact the new code built.

**WEB AND REFRESH-WORKER DISAGREED ABOUT THE SAME DATE AND NOTHING REPORTED IT.**
`/nhl/api/cards?date=2026-09-28` on web looked ahead correctly to 09-29's five real
games while refresh-worker — which BUILDS the chips — had rows for 09-28 so its
lookahead never fired. Separate disks, one board; the only symptom was on the board
itself. `[nhl_cards] RESOLVED requested=... served=... lookahead=... source=...` now
prints every build so the split is legible without a deploy to go looking.

**THE COMPARISON MUST BE IN THE BOARD TIMEZONE, and getting that wrong cost a
regression the same evening `[verified 2026-09-28 19:3xZ, web `cfba2895`]`.** Two date
formats are in use: current-season files carry a BARE date, last season's carry a UTC
TIMESTAMP against a board-LOCAL filename, so a late game sits one UTC day ahead of its
slate. A 10-character truncation dropped those: **13 of 16 games served across six
affected dates, and 2026-05-24 served 05-25's slate with `lookahead=true`** — the guard
against serving another date's games caused exactly that. `_row_slate_date` converts to
`America/Chicago` (the board's own clock: `default_date()` is `central_today_iso()`) and
restored **16 of 16**. NOT settled by the data: across all 16 timestamped rows Central
and Eastern never disagreed, because none started later than 01:00Z.

**THE DISCRIMINATOR BETWEEN A STALE CHIP AND A BLANKED ONE IS THE TOKEN, NOT
THE SCORE.** A blanked game (`#581`) carries `0-0` AND a bare `LIVE`/`FINAL`
with no inning. A stale game carries a real inning that is merely behind. Both
present as "the score is wrong", and reading the score alone gets it backwards
— this was nearly called a `#581` regression off a watcher line that reported
only score mismatches.

**THE CAUSE IS BOARD-BUILD DURATION, NOT THE LENS BOUND.** A first hypothesis
blaming `_MLB_LIVE_LENS_MAX_AGE_SECONDS = 15 * 60` was FALSIFIED the same hour:
one build later, WARM, the same worker with the same bound served an inning gap
of **max 1, mean 0.25 over 8 live games** (`pub=00:15:18Z`). A bound does not
know which build it is in — if it were admitting the staleness, a warm build
would be just as stale. The content is about ONE BUILD old, and this file
already carries the numbers: **cold 747.8s, warm 107.8s**.

**So the exposure is a ~12-minute window after every worker RESTART, not a
standing lag** — and a restart is what every deploy causes. refresh-worker was
deployed three times on the evening of 2026-08-26. Same family as
`[board-quote-staleness]` and `#563`'s deploy-cadence finding.

**Open as `todo.md #585`, not fixed.**

## [chip-refresh-worker-pull-hop] REFRESH-WORKER'S HOT-ARTIFACT PULL FLOOR WAS SET BY LIVE-ODDS-WORKER — one shared keyvalue watermark; fix `082da3e3` LIVE on both workers and VERIFIED on two pulls `[verified 2026-09-15 20:38-21:04Z, lane soccer-live-scoreboard-range-stale]`

- **Where the soccer chips' live state comes from:** refresh-worker builds `/api/board/game-chips` every ~120 s from ITS OWN disk copy of `soccer_source/<league>/api/live_state/live_state_<date>.json`. That copy arrives only through `pull_hot_artifacts` inside the heavy board build, one date per build, alternating today and tomorrow. Nothing writes a keyvalue copy of that path.
- **The floor was one key:** `reports_root()/refresh_status/latest/hot_artifact_pull_watermark.json`, keyvalue-backed, with the same `SYNDICATE_REPORTS_ROOT` on both workers. refresh-worker's requests carried live-odds-worker's pull start as `since=` (20:41:05Z -> 20:39:04Z; 21:02:50Z -> 20:58:06Z).
- **Web's `/api/ops/artifacts/export?pattern=*<today>*` timed out** on ~1 in 6 of refresh-worker's today-pull requests on 09-15 (10 of 60 lines, 08:57-20:41Z), and on both workers in the same seconds (20:17Z, 20:41Z).
- **Measured effect:** the chips served pre-deploy soccer state for 11 publishes (20:38:19-21:01:41Z) while web held the fresh file. They were fresh on the first publish after refresh-worker's first successful today-pull (21:02:50Z -> 21:04:02Z).
- **Exonerated:** the card builder (web's own cards from the fresh copy were correct), the source roots (`/opt/render/project/data/soccer_source` on both workers), and a stale keyvalue copy.
- **Fix `082da3e3`, LIVE and VERIFIED:** live-odds-worker 21:38:19Z, refresh-worker 22:12:03Z (both `2d579fd1`). Readings, `deploys.md` 22:14Z and 22:39Z: refresh-worker's first pull after go-live carried the 2 h clamp (`since=` 20:12:51Z, its new key empty) and its second carried **22:12:51.435Z, its own previous start** (a 26.7-minute window) while live-odds-worker pulled ~13 times on its own floors (22:16:58Z..22:37:20Z). Under the shared key that request would have inherited ~22:34:42Z, a ~5-minute window. A FAILED pull still does not advance a floor (live-odds-worker repeated `since=22:26:31Z` across two DNS errors and a timeout).
- **Shape:** the key is `.../hot_artifact_pull_watermark/<service>/<date|all>.json`. A new scope starts at the 2 h clamp; export size measured flat (15.5 MB JSON at 30 min and at 2 h). It rides `8c089e8c` (live-odds-worker build in progress 21:33Z). **Production reading OWED:** refresh-worker's first pull after go-live must carry its own floor.
- **THE WATERMARK NO LONGER SKIPS A TRUNCATED EXPORT** `[2026-09-16, lane web-export-timeout; web + refresh-worker `e6b4bb94`, live-odds-worker `09c3e44a`]`: a `since` read is filled oldest-first and returns `next_since`; the pull records that cursor, and HOLDS its floor if a truncated read carries none. Verified on production by forced truncation: 6 reads, 6 of 6 files, 0 missing. A cursor rounded UP by a caller no longer skips its file (count 0 -> 1 on the same file). The client's resume branch has not fired in production — nothing truncates at 48 MB. The 2 h window clamp remains a separate, now-logged skip (`PULL_WINDOW_CLAMPED`).
- **WEB'S EXPORT WALK IS PREFILTERED BY DATE** `[2026-09-17, lane web-export-walk-prefilter, web `4515ae77` live 03:41:10Z]`: a dated export matches ~59,180 files across history and now stats only those its date can match (19-1,738). `names_only` walk median 37.3 s -> 2.55 s (n=10 each); warm real body pulls median 2.5 s, 0 of 76 over 30 s; worker dated pulls 0 of 73 timed out. Each request logs `ARTIFACT_EXPORT_WALK` counters. The first requests after a web restart are still slow (cold cache: 134.5 s probe, 70-83 s pulls).
- **REFRESH-WORKER'S DATED PULLS NO LONGER TIME OUT** `[2026-09-16, lane web-export-timeout; `6ac08075` via off-main `793b621b` 19:33:20Z, then main tip `a1047e60` 20:15:12Z]`: `pull_hot_artifacts` defaults to 90 s, and the live-lens tick passes an explicit 30 s. **0 of 12** dated pulls timed out after go-live against 13 of 28 (46%) before; live-odds-worker, still at 30 s, timed out 12% in the same window. Tomorrow's floor is now recorded by its own successful pull (next request `since` = prior start, no clamp). **The walk's cost is unchanged** (web's export still stats every pattern-matched file across history before the date filter; hypothesis H5, not measured on production). **The 2 h window clamp BITES:** 20:35:20Z skipped 2,821.9 s of tomorrow's changes after a floor frozen by timeouts and a 2 h gap between tomorrow pulls; 3 files, 0 provably lost (`deploys.md` 20:47Z).
- **The web export timeouts are DIAGNOSED, and the truncation beside them is PARTLY fixed** `[2026-09-16, lane web-export-timeout; cap LIVE web `1ddb5854` 04:04:57Z, refresh-worker + live-odds-worker `5abc20f3`]`: a per-file cap (8 MB) now keeps the accumulators out of the bulk export and names them, and the workers log `PULL_INCOMPLETE`. Verified: refresh-worker's first pulls received **95** and **77** files where the same window pre-fix returned 4. Truncation then persisted on the 24 MB budget (77 files, ZERO oversize skips), so **the budget was raised to 48 MB, LIVE on web `62694269` 14:09:41Z** and verified on a discriminating read: 38.54 MB across 134 eligible files returned `truncated=False` with all 134 delivered. Memory impact at long uptime is unmeasured, and the watermark still advances past anything a future truncation skips. The timeout itself is NOT fixed. Before the fix: the cost is the tree WALK, whose duration on identical work spans 13.10-38.13 s (median 15.21 s, 1 of 7 over the client's 30 s timeout — production sees ~1 in 6). Bodies do not drive it; hitting the 24 MB budget `break`s the walk early, so a bigger change-set returns FEWER files FASTER. **Next to it and worse: every full export sampled came back `truncated: true`, the client never reads that field, and the watermark advances past every undelivered file** — same shape as `082da3e3`. Evidence: `findings_2026-09-16_web_export_walk_and_truncation.md`.
- **OPTION 2, THE HOP REMOVED FROM THE CHIP PATH (LIVE: web `4f65f2b2` 00:21:07Z, refresh-worker `1175e0ef` 00:36:13Z; landed `2df28280` + memo `1175e0ef`).** `syndicate/features/soccer/cards.py`'s two live reads (`_live_state_entry`, `_live_vintage`) now go through `sources.board_live_state_payload`, which overlays `live/soccer_live_lens.json` -- the keyvalue-backed aggregate all three services share -- on top of the per-league file whenever the aggregate is strictly newer. `games` is replaced (a match it no longer lists has ENDED); `finals` is written OVER an existing `match_box` record so six settlement scalars cannot delete the goal list; an absent or FAILED league (`leagues_checked` minus `errors`) is never read as `nothing in play`.
  - **REACHABILITY MEASURED, not assumed** `[2026-09-15 23:57Z, web /api/ops/live-lens/{status,snapshot-index}]`: the soccer tick runs on a **60-second** interval, `lastTickAt` 23:57:09Z, `lastTickOk: true`, soccer `ok: true`, `activeSports` includes soccer, and the snapshot sits at `/opt/render/project/data/live/soccer_live_lens.json` -- the exact path, and therefore the exact keyvalue key, `board_live_state_payload` builds. `snapshot_date` 2026-09-15, `snapshot_game_count` 0 (nothing live at that minute). ONE writer: web reports `enabled: false` for its own loop and reads the owner's status out of the shared store.
  - **THE TWO STAMPS ARE NOT COMPARABLE AS TEXT, and production proves it:** that snapshot is stamped `2026-09-15T18:57:08-05:00` (CENTRAL -- `write_json_file` -> `normalize_timestamped_payload` rewrites `generated_at`), while the per-league file keeps UTC (`23:22:19+00:00`, a plain `write_text` in `poll_league`). The aggregate is 34m49s NEWER and a string compare ranks it FIVE HOURS STALE. The overlay compares parsed instants; `test_a_CENTRAL_stamped_aggregate_is_not_read_as_stale` pins it.
  - **Both deploys verified as REGRESSION readings only** (`deploys.md` 00:17:53Z, 00:33:10Z): web's own card build and refresh-worker's published chips are byte-identical across the deploy (`cards_digest` c9db0b04e0f9873a; `chip_score_digest` 6c8725cacf0633ca on the first artifact published after go-live, 00:37:17Z). That is what was PREDICTED -- the overlay must be a no-op while `games` is empty -- so it proves the reader did not break the board and nothing more.
  - **Effect MEASURED on a live match** `[verified 2026-09-16 17:31-17:43Z, La Liga OSA @ ATM + SEV @ DEP, web e6b4bb94, refresh-worker 03851b5a -> 9c98fd8f; deploys.md 17:44Z]`: the chips are no longer bounded by the today-pull. Every chip built after the aggregate held the match was served **0-4 match-minutes** behind ESPN, score correct (7 reads). Chip clocks equal ESPN's clock at the latest aggregate stamp to within 1 minute, and they do not advance across a publish when the aggregate has not ticked. **Two corrections to what was predicted:** (a) while games are live the aggregate ticks every **143-187 s**, not 60 s, so served lag is that tick plus the ~2 min publish, with a worst case of about 5-6 match-minutes; (b) a match that is in play but not yet in the aggregate still reads the pull-hop file. SEV @ DEP's first chips read 6-7 behind while the aggregate held 1 of 2 games (inference from stamps, one match). `e115cd6b` was not exercised (no penalty or own goal).
  - **CONFIRMED by a second live match, and the score path is exercised** `[verified 2026-09-16 19:57-20:18Z, La Liga RAC @ BAR, web e0aee286, refresh-worker 793b621b; deploys.md 20:19Z]`: over 22 same-instant reads the chip clock was 1-5 match-minutes behind ESPN. The live aggregate ticked every **136-176 s** (9 stamps, `snapshot_game_count` 1), so a new goal reaches the chip one tick plus one publish later (measured 2m45s, 2m48s, 4m06s). A publish built just before a tick misses a goal ESPN has shown for 80+ s. A `penalty---scored` goal is counted on the chip (`e115cd6b` live); no own goal has been observed live. **`published_at` does not stamp the served content:** the chip score and clock advanced twice while it stayed at 20:11:11Z (cause unread).
  - **A REFRESH-WORKER RESTART CAN SERVE OLDER SOCCER DATA THAN WEB** `[verified 2026-09-17 00:05-00:38Z, lane soccer-postponed-served-final; deploys.md 00:39Z]`: after refresh-worker `1011bfef` went live 00:04:19Z, the chip for the postponed ATH @ LEV (`401882870`) went from `pregame` (23:00-23:57Z) back to `final 0-0` on every publish to 00:37:34Z, while web on the same card code (`c49ecd3d`) served it correctly at 00:38:55Z and web's own `recommendations_2026-09-16.json` (23:34Z) and la_liga live_state (00:33Z) no longer held the match. **Traced 2026-09-17 01:25Z (`deploys.md`):** NOT the recommendations copy (refresh-worker published its own at the clean 171,140 B before and after the restart). A fixture absent from recommendations is carded by `cards._unsimulated_game` from the SCHEDULE artifact. refresh-worker's la_liga `schedule_2026.json` was last built by refresh-worker itself at 21:51Z on OLD code (`post`), and is never re-pulled (the file has no date in its name). `schedule_payload`'s `@lru_cache` had frozen a pre-postponement read until the 00:04Z restart. The disk copy itself was NOT read. Fix `bea2a355` (the memo follows the file; `_unsimulated_game` refuses unplayed) is live on refresh-worker `05b808cc` since 05:47:43Z; verification needs the next unplayed fixture.
  - **The live aggregate has ONE writer, live-odds-worker** `[verified 2026-09-17 00:37Z, single-key env reads]`: `SYNDICATE_ENABLE_LIVE_LENS_LOOP` live-odds-worker `true`, refresh-worker `false`, web absent. The soccer pregame artifact autorun runs on live-odds-worker only (`SYNDICATE_ENABLE_SOCCER_PREGAME_REFRESH_AUTORUN=true`, interval 14400), yet la_liga recommendations for 2026-09-16 were generated at 21:37, 22:43, 22:56 and 23:34Z (cause unread).
  - **Originally expected (superseded by the line above):** the chips stop being bounded by the last successful today-pull (~15-30 min apart, ~1 in 6 timing out) and become bounded by the 60 s aggregate tick. The pull hop is NOT removed from anything else -- every other per-league soccer artifact still rides it.

## [layer2-rail-group-join-keys] THE GAMES RAIL BUILT EACH GAME FROM ITS FIRST ROW, AND A SHORT CLUB NAME MINTED A FAKE ABBR — both FIXED and VERIFIED in production `[verified 2026-09-16 14:20-14:50Z, web `3b26ca89` + `9dceb84a`, refresh-worker `1923d677`, lane layer2-chip-rail-duplicate]`

- **`deriveGameCards` (`intelligence.html`) takes a group's join fields from its FIRST row.** The two soccer row families disagree: La Liga steam/prop rows (`sport: "la liga"`, abbr matchup, NO `away_key`/`home_key`) vs `layer2_shortlist` rows (full names, keys). When a keyless row ranks first, `chipForGame` misses on all four indexes and the unclaimed chip seeds a SECOND, count-0 card. Measured on SEV @ DEP 2026-09-16: 3 keyless rows ranked 8/13/15, 20 keyed rows from 32. **Fixed `acad4e44`:** the group backfills the key PAIR from any row (no overwrite, no half-pairs). Only `awayKey`/`homeKey` are merged; `matchup`, `sport` and `fallbackDate` are still first-row values.
- **The replay's detectors 1 and 2 (`chips seating MORE THAN ONE card`, `normalized team pairs`) CANNOT see this shape**, and they read 0 on the broken template. `tests/js/game_rail_production_replay.mjs` detector 3 (a chip-SEEDED card whose game has keyed board rows) reads 1 old / 0 new, and is the one to use.
- **`soccer/cards._abbr` mints `longest_token[:8].title()` on a `team_by_name` miss**, so a club the branding CSV spells differently from ESPN shows a truncated name (`Deportiv`) in a tri-code slot. The chip `key` was right: `game_chip_scoreboard` asks `canonical_team`, and `team_by_name` did not. **Fixed `68f54d81`:** `team_by_name` retries through `canonical_team("soccer", ...)` LAST, accepted only if the club is in that league's index (`Athletic` -> Charlton Athletic -> None in La Liga). Census, 410 (league, name) pairs: 1 changed, 0 existing hits moved.
- **Board CSS** `9dceb84a`: the strips used the LIGHT native scrollbar (`scrollbar-color: auto`, root `color-scheme: normal`), and the bet-slip rail column started on the exact pixel the full-width Games section ended. Now a dark thin scrollbar and 16 px (`.board-games-section`).
- **Readings:** `deploys.md` 2026-09-16 14:20:54Z (rail, with a same-payload control), 14:31:13Z (chip abbrs 3 -> 0 on the first post-go-live artifact), 14:43:13Z (CSS served + rendered at 1600x900).

## [layer2-market-gone-league-cadence] `_drop_market_gone_rows` DELETED LIVE MARKETS whenever a partial pass was the newest stamp (soccer per league, MLB prop chunks) — FIXED `03851b5a`, LIVE on refresh-worker 16:11:39Z and VERIFIED over 4 builds `[verified 2026-09-16 13:33-17:02Z, lane soccer-board-tomorrow-shortlist-collapse]`

- **Symptom:** served soccer rows 1,089 (board state 13:57Z) -> 288 -> 186; rows from the 09-17 shortlist 844 -> 3. The shortlists still SELECT ~1,000 soccer rows each (09-16: 1,069, 09-17: 991); the loss is `pipeline/layer2_shortlist.py:_drop_market_gone_rows`, which logs per build on refresh-worker: `MARKET_GONE_DROPPED` soccer = 770, 794, 9, 12, 828, 851, 883, 827, 20 (13:33-15:06Z). Gate config is identical in every build. **MLB flaps the same way** (1,228 -> 1 -> 1,098 -> 5), mechanism for MLB NOT tested.
- **Mechanism (H5, confirmed):** `_classify_stale_row` first asks `as_fresh_as_sweep` — row seen-age <= 1.5 x the NEWEST stamp in the whole `(sport, selected_date)` state file + 300 s. Soccer is captured PER LEAGUE on different cadences: `2026-09-19.state.json` had 67 events / 9 leagues last seen 14:11-14:12Z and 4 events, all La Liga, at 15:09Z. One league's pass makes the file read as freshly swept, so every other league's row (>= 900 s old) is classified, finds no fresher sibling, and is dropped as `market_gone` — though its league was swept normally. Rows survive only in builds within ~15 min of their own league's pass. Replay, same rows and instant: file-wide newest -> 3,461 `market_gone`; league-scoped newest -> 0.
- **Second defect beside it, NOT the cause (H4 falsified):** the drop reads `read_quote_last_seen(sport, selected_date)`, but game markets are filed by COMMENCE date (`fetch_soccer_oddsapi_props_local.py` groups by `commence_time`), so the 09-16 file holds corners/btts/h2h keys only for the 4 fixtures commencing 09-16. Swapping in the rows' own 09-19 file changes nothing (still all `market_gone`), because the file-wide newest stamp is the binding error in both.
- **Kill switch exists:** `SYNDICATE_DROP_MARKET_GONE_ROWS=0` (env, refresh-worker; needs a deploy to take effect). It also re-admits genuinely dead markets, which is why the drop was added (`b54e6a68`, user 2026-08-30 "Drop them").

- **FIX (live `03851b5a`):** `_sweep_reference_age` -- the reference is the most recent pass that re-observed >= 50% of keys seen within `SHORTLIST_MAX_QUOTE_AGE_SECONDS` (nothing recent -> the newest stamp, the old slow-sweep protection); and a row is judged only by state files that HOLD its group (its commence-date file and the shortlist date's), each with its own reference, dropped only if every judge says `market_gone`. Instrument: `MARKET_GONE_REFERENCE sport= date= keys= newest_age_s= reference_age_s=` per file per build on refresh-worker. Verified: soccer max drop 753 -> 12 and MLB 1,009 -> 217 over the first 4 builds; the 16:19:41Z build ran with a partial pass newest (MLB `913 / 3251`) and dropped mlb 84 / soccer 5; served soccer 1,160 at 17:02Z with both shortlists holding soccer at once. `deploys.md` 16:05:22Z, 17:02Z.
- **Full-day reading `[2026-09-17 16:05Z, scheduled task market-gone-full-day-reading-0917]`: HELD.** 107 builds, 2026-09-16 16:19Z .. 2026-09-17 16:00Z, fully paged. Of those, 89 were PARTIAL-PASS: soccer max drop 23 (median 5), mlb max 171 (median 83). 0 `DROP_FAILED`/`DROP_SKIPPED`. Served soccer 985. Aside, not graded: ncaaf dropped ~460 per build 09-16 17:17-21:46Z. -> deploys.md `2026-09-17 16:05Z (11:05 CT)`.

## [kalshi-prop-quote-identity] KALSHI PROP QUOTES WERE FILED UNDER THE CANONICAL KEY WITH NO GAME, AND REFRESH-WORKER'S NFL PROP ARTIFACT WAS FROZEN FOR TWO DAYS — both fixed; the artifact half MEASURED, the quote half owes a production reading `[2026-09-10/11, refresh-worker 5767e3ac, lane nfl-layer2-kalshi-identity]`

**What the user saw on the NFL board:** a "Matchup" game card holding 65 opportunities from eight games. Every row read NO SIM VIEW at -0.9% EV, the "fair" price was the row's own price +2, and the labels were raw `player_pass_tds`.

**Quote half.**

- The defect had three parts:
  - `odds_book_quotes.quote_rows_from_kalshi_matches` (#617) wrote Kalshi prop quotes under the join's CANONICAL key, with no `home_team`/`away_team`/`commence_time`, into the BOARD-date shard.
  - The NFL/NCAAF OddsAPI capture writes DISPLAY labels (`Receptions`) into Central KICKOFF-date shards.
  - `book_grid._instance_key` keys on the raw market.
- Consequences:
  - Each Kalshi price became its own one-book row. Its fair was de-vigged against itself, so EV = -hold/2.
  - The NFL prop join refused these rows as `unsupported_markets`.
  - The rows had no game and no `game_state`, so no live gate could refuse them. Peer `2edf8b82` measured SF @ LAR's 16 served as pregame during the game.
  - `game_date` fell back to the board date. The rail then folded the label-less groups into one card.
- Measured on web's NFL 09-10 shard: 261 such rows, 0 with `commence_time`, and 150 of them for other days' games.
- Fix:
  - `book_quote_prop_market` relabels nfl/ncaaf props.
  - Identity is stamped from the same event's board rows, for ALL sports.
  - nfl/ncaaf rows are filed by kickoff date.
- Replayed over production's shards: 180/180 rows relabelled. 15/15 (09-10) and 77/77 (09-13) Kalshi instances merge into their sportsbook rows.
- **The production reading is OWED:** the first tick with an NFL prop match. The two ticks after the deploy had none. It is ARMED as scheduled task `nfl-kalshi-identity-sunday-reading`, which fires once on 2026-09-13 at 12:30 CDT (verified enabled via `list_scheduled_tasks`, 2026-09-11). The task takes R1 (relabel), R2 (the 09-13 shard) and R3 (served rows with no game state during live games), and closes the lane only if all three pass.
- **Early evidence, 2026-09-11 -- NOT the formal reading:** web's NFL 09-13 shard holds 498 Kalshi prop rows, all captured after the deploy (04:05-09:53Z). All 498 carry a display label (`Receptions` 316, `Passing TDs` 182), `commence_time` and `home_team`. The user's 09-11 "Matchup" card is residue: web's NFL 09-11 shard holds 205 Kalshi rows, all captured 09-10 20:35-23:31Z by the pre-deploy code, which filed under the board date and also built TOMORROW's board. No 09-12 NFL shard existed at 15:3xZ.

**Artifact half: MEASURED.**

- `build_nfl_prop_projections` repaired only an EMPTY local copy, and refresh-worker cannot build the artifact.
- So the worker kept a 980-row copy built 2026-09-08T20:17:22Z, before the line key existed. Only Anytime TD could match it.
- The builder now pulls over a populated copy and keeps the pull only if it is populated and not older. Otherwise it rolls back.
- Production readings:
  - `REPAIR_PULLED_NEWER 980 -> 1140` at 03:50:19Z.
  - Ingest `artifact_rows` 683 -> 1140, and `rows_with_projection` 237 -> 877.
  - Page sim views 116 -> 602, of which 486 are not Anytime TD.

**Standing rule:** a Kalshi prop price is filed in the shard's own vocabulary and on the shard's own date. `tests/test_kalshi_book_quote_capture.py` pins the label map against both fetchers' `MARKET_STD_MAP`. `Interceptions` is the one label `market_keys` cannot canonicalise, so it passes through unrelabelled.

## [layer2-live-quote-age] LIVE LAYER 2 ROWS WERE AGED ON THE MOVEMENT CLOCK — the observation gate and the in-play sizing refusal are LIVE since 20:20Z, and live cards show the price's age since 21:43Z `[verified 2026-09-12 18:39-21:53Z, lane layer2-live-scorecard-gate]`

**Production behaviour, measured on `/api/board/layer2-shortlist`:**

- `opportunity_gate.evaluate` judges an in-play row on `book_age_seconds` (time since the price MOVED, ceiling 900s) and never on `quote_seen_age_seconds` (time since we LOOKED). `quote_seen_age_seconds` is stamped at BUILD time, so what is served is older by the shortlist's own age.
- Build 18:34:57Z: NCAAF live opportunity rows at seen age p50 351s, p90 1,013s; read 267s and 562s after build. Example: WF @ PUR Q4 10:32 ranked +4.8% EV on book age 618s, seen age 1,013s.
- Build 18:44:05Z, live opportunity rows: MLB 12, all <=120s. NCAAF 53: 26 <=180s, every one venue-quoted; 13 >900s and 14 with no seen clock, every one sportsbook-priced.
- Every NCAAF row is `ev_basis=market_fair` (model edge withheld by the measured gate). Both sides of one total were +EV at once on 2 of 8 two-sided live lines, and 9 of 29 live markets carried more than one line.
- 09-12 builds served: 18:34:57, 18:44:05, 18:54:48, 19:10:31, 19:21:09, 19:28:10Z (gaps 421-943s). Refresh-worker `LAYER2_BOARD_HEALTH sport=ncaaf` at 19:21:06Z: `age_p50s=697 age_p90s=9025`.
- Until 20:20Z `portfolio_commit` had no in-play or quote-age refusal. `execute_portfolio._kalshi_price_for` re-reads the live ask but refuses only when our side got DEARER.

**One-build NCAAF collapse, 19:21:09Z:** refresh-worker `MARKET_GONE_DROPPED ... ncaaf=868 ... total=1214 of 4929` (the four builds before: 1/33/22/1) served 356 of 1,224 selected; the 19:28:10Z build served 1,166. Not the shard merge: web logged 0 `LAYER2_SHARD_MERGE` lines 18:55-19:27Z. The API does not return `rows_market_gone_dropped`, so only refresh-worker's log shows it. Cause (books pulling in-play markets vs a capture gap) is UNPROVEN; see `leads.md` 2026-09-12.

**live-odds-worker, Render events:** `server_failed` oomKilled 2Gi at 18:08:51, 18:30:14, 18:42:16 and 18:59:57Z on 09-12, during the NCAAF slate.

**DEPLOYED 2026-09-12** by lane `nfl-prop-certainty-refusal`, under a user override that session reports: web and refresh-worker `77f8d890` (live 20:11:32Z and 20:20:09Z), carrying `8d4aceff`.

- In-play rows must also be observed within `LIVE_QUOTE_MAX_OBSERVED_AGE_SECONDS` = 300s (`live_quote_unobserved`; env `SYNDICATE_GATE_LIVE_MAX_OBSERVED_AGE_SECONDS`). Its EFFECT is measured on the served board (session capture of `/api/board/layer2-shortlist`, NCAAF, split by build `written_at`): live opportunity row-polls observed more than 400s old at build were 1,637 of 3,716 over 13 builds before 20:20:09Z, and 0 of 14,103 over 60 builds after. 659 after were 300-400s old, which is the ~97s gap between where the gate judges and where the age is stamped. The reason itself is still not read: dead rows are not served, and there is no reason counter.
- **The gate judges an age ~97s younger than the row publishes.** The gate runs inside `build_layer2_rows` at `pipeline/layer2_shortlist.py:1359`, BEFORE `apply_venue_quotes` at `:1495`, whose `stamp_candidate_freshness` re-stamps `quote_seen_age_seconds`. The 39 served Polymarket rows were judged at 256s, published at 353s, and served ~74s later.
- `portfolio_commit` refuses `in_play_market_fair`, and it **fires**: `PLAN_WRITTEN date=2026-09-12` 20:43:45Z `in_play_market_fair: 41`; the live Polymarket plan refused 13. Revert with `SYNDICATE_PORTFOLIO_IN_PLAY_MARKET_FAIR=allow`.
- From 20:20Z openings record `game_state`, `book_age_seconds`, `quote_seen_age_seconds` and `quote_source`. None has been read on a production record yet.
- **Live price age on cards:** web `064fb6af`, live 21:43:49Z. `renderFreshness` shows "Price seen ≈Xm ago": the seen age plus the time since the freshest artifact build (`state_meta.read_at - newest_age_seconds`), styled stale over 300s. The served page is content-verified, and the user confirmed on the live board ~21:53Z that it shows a plausible age.

**Before the deploy, refresh-worker's heavy build aborted every cycle** (`MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint floor_mb=1900`, 19:42-20:08Z), so no `PORTFOLIO_COMMIT` ran from 14:34:17Z to 20:45:13Z. There were 0 aborts 20:20-20:40Z after the reboot, which is boot-confounded. **The gate is NOT shown to improve results:** the 09-12 capture at 19:04Z did not discriminate, n=7 vs n=9.

**Grading:** `scripts/layer2_live_scorecard.py` (`a989e256`) settles `reports/intelligence/clv_openings/<date>.jsonl` against `/api/board/game-chips`. `--split-at` splits results into windows by `captured_at`. Departures: refresh-worker records which +EV markets LEFT the board at each build (`clv_departure_ledger`, live since `3e18be8e` 2026-09-13 14:14:19Z); web exports `reports/intelligence/clv_departures/<date>.jsonl` since `9c7d34bc` (14:44:53Z, `PUBLISH_OK` 14:45:37Z); the scorecard reports `n10`/`gone10` from it. Verified end-to-end 2026-09-13 21:45Z against a same-slate NFL capture: 209 of 209 verdicts agree (57 live). The day's file then held 34 builds, 1,739 departures and 665 returns (1,034,914 B). Builds were 222-1,421 s apart, against ~7 min on 09-12, and a later deciding build reads more gone (live 63% when it came within 15 min, 78% beyond). A sighting counts only if the log has a build at its stamp. Openings captured from refresh-worker's 20:20:09Z deploy carry `game_state`, `book_age_seconds`, `quote_seen_age_seconds` and `quote_source` (4,731 of 4,731; 0 of 19,658 before). FULL-SLATE reading (all 80 09-12 NCAAF finals, 1,661 +EV opportunities): in-play after the deploy 264-246-1, +23.56u (+4.61%, 61 games); in-play before it (by clock) 149-161, -9.41u (-3.04%, 33 games). Those are different games and hours, so the gap is not a gate effect. At the shown price, stale live rows did not settle worse (session capture: served under 5 min +5.81% on 71 games, 10 min+ +15.80% on 25), but they were gone at +10 min more often (61% vs 75%). Its team join is complete only with the NCAAF registry reachable (0 unmatched vs 32 without). The opening ledger is heavy: 09-11 closed at 22,607,063 B, 67.4% of the 32 MiB tripwire; 09-12 closed at 23,513,778 B (70.1%), last record captured 04:58:46Z, the Central date roll (full export 2026-09-13 07:35:57Z).

## [layer2-prior-date-carryover] A GAME STILL LIVE AT MIDNIGHT CT LOST ITS LAYER 2 BOARD — the carryover and the stale-live label are LIVE; the midnight crossing is MEASURED on NCAAB (it rebuilds; the college live lane was the missing piece, #774) `[verified 2026-09-13 13:23-16:24Z, lane layer2-prior-date-live-carryover; crossing 2026-11-10, lane college-live-resim-midnight]`

**Mechanism, measured on refresh-worker logs 2026-09-13:**
- The board window is `_default_board_window_dates(central_today_iso())`: today..today+2, with future days kept only if they are in `_supported_intelligence_dates()`. At 05:00:00Z (midnight CDT) the prior date leaves it. The last `BOARD_WINDOW_QUEUED date=2026-09-12` was at 04:56:07Z; from 05:00:08Z only 09-13 was queued.
- A queued prior-date payload would be refused anyway: `_watched_payload_eviction_reason` returns `stale_date`. That guard exists because a full publication of a rolled-over date once emptied the served board (2026-07-25).
- The next date's board cannot carry the game. `resolve_window_dates` is forward-only, and NCAAF quote shards are keyed by Central kickoff date (NMS @ HAW kicked off 11:05 PM CT on 09-12).
- Result: `/api/board/layer2-shortlist?sport=ncaaf&date=2026-09-12` kept serving its 04:58:55Z build, 28 rows `live` over six games (five already final), until at least 15:00:41Z.
- On 09-12 every build of that date was the FAST path (`LAYER2_FAST_REFRESH`, `elapsed_s` 133-182); the heavy build was refused throughout.

**Live now:**
- refresh-worker `c114e1aa` (live 16:23:12Z, contains `822ee0ba`):
  - Each `_background_loop` pass calls `_maybe_carry_over_prior_date_layer2`.
  - It rebuilds the prior Central date through `_refresh_layer2_shortlist_only`, never a queued payload, so there is no pool build, no latest-key write and no portfolio commit.
  - It keeps rebuilding while that date's last good build had `live_rows` or `chips_live` > 0. With no signal after a restart, it builds once.
  - Capped by `SYNDICATE_LAYER2_CARRYOVER_MAX_HOURS`: default 6 (absent = 6); 0 disables.
  - It yields to the fast path's 300 s per-date rate limit, a deploy drain, a resident MLB sim and the execution guard.
  - Log lines: `LAYER2_CARRYOVER date= decision= reason=`; `LAYER2_FAST_REFRESH` gains `live_rows=` and `chips_live=`.
- web `822ee0ba` (live 15:07:20Z): `/api/board/layer2-shortlist` serves rows a build older than `SYNDICATE_LAYER2_LIVE_STATE_MAX_BUILD_AGE_SECONDS` stamped `live` as `game_state=unknown`, `is_live=null`, `market_state=unknown`, keeping `game_state_at_build`.
  - The ceiling defaults to 1800 s (absent = 1800); 0 disables.
  - Top-level fields: `build_age_seconds`, `live_state_max_build_age_seconds`, `rows_live_state_stale`.
  - It relabels rows only. The combined board's cards are restated separately, by `_refresh_layer2_live_state`.
  - **`_refresh_layer2_live_state` reads the worker-published chips `[verified 2026-09-15 02:34Z, web c4f45fee]`.** It reads `read_game_chips`, the artifact `/api/board/game-chips` serves (fresh <= 600 s wins over the in-process build), not only `build_game_chips`.
    - The in-process build on web yields no live NFL chips. Before the fix every live NFL L2-A card stayed unrestated and was re-gated watchlist / `no_game_state`: DEN @ KC 72 props, NFL live cards 0.
    - After it: 72 props `opportunity` / `live`, NFL live cards 87, `LAYER2_LIVE_RESTATED` 932 of 2718.
    - The combined board also restates per-date state rows before its first contract build (`dedfede6`); that path had no rows in production.

**Readings:**
- W1 MET, 15:08:17Z: the 09-12 NCAAF board went 28 -> 0 `game_state=live`, with `rows_live_state_stale` 28. The 09-13 board (build 746 s old) kept its 10 live rows, 0 relabelled.
- R1 MET, 16:23:59Z: `LAYER2_CARRYOVER date=2026-09-12 decision=skip reason=past_cap hours_since_roll=11.4 max_hours=6.0`, 6 s after `BACKGROUND_LOOP_START`.

**The midnight crossing, MEASURED on NCAAB `[2026-11-10, lane college-live-resim-midnight; fleet refresh-worker logs]`:**
- The carryover DOES keep rebuilding while a game is live across midnight CT, and stops when it ends.
  - 11-09 roll (WICH vs USC): `decision=built` 06:08, 06:14, 06:21, 06:28, 06:37Z; then `skip reason=nothing_live_at_last_build` 06:41Z.
  - 11-10 roll (PORT @ HAW): `built` 06:05-07:19Z, every ~6 min, a `rate_limited` wait between builds; then `skip` 07:22:30Z, 3 min after the build with `chips_live_now=0`. Each build took `elapsed_s` 40-114.
- **But the NCAAB rows it rebuilt had no live lane.** Every NCAAB `LIVE_GAMELINE_JOIN` after 06:00Z read `games_in_snapshot=0`: `no_live_gameline_projection`, priceable 0, display 0.
  - Cause: the college re-sim tick switched to the new date's scoreboard at the roll.
  - Fix on main `97cb5d477`, NOT LOADED: todo `#774`.
- **NBA has the same gap, MEASURED `[2026-11-10, lane nba-live-resim-midnight; fleet live_resim_history + logs, ESPN]`:**
  - 4 of 20 regular-season slates (10-20..11-09) had play after the roll: +56.7, +21.1 (OT), +4.9 and +2.6 min.
  - Every NBA `LIVE_GAMELINE_JOIN` after the 11-05 and 11-07 rolls read `games_in_snapshot=0`, 0 projected; the joins just before read 25-76 / 31-42 priceable.
  - Props: every `LIVE_PROJECTION_JOIN sport=nba` after the 11-05 / 11-07 rolls read `considered=None reason=live-lens snapshot for nba carries no liveProps (producer not wired)`, on the carryover builds too. The joins just before the roll projected 86-128 / 55-299. Cause: the page lens `nba_live_lens.json` is built for `central_today_iso()` only, and `_attach_native_resim` copied re-sim `liveProps` only onto that date's card games `[measured 2026-11-10, lane nba-live-props-midnight]`.
  - Game-line fix `eeb2461c7` (todo `#776`) and props fix `53f8a0b26` (todo `#777`): both ON FLEET DISK since the ff to `47450ce07` at 18:10:15Z 11-10. The props fix makes the lens carry the previous date's re-sim rows inside the same window, and web's read-time refresh accept them; it needs `eeb2461c7`. **ALL LOADED:** `#777`'s web half at `reload-web` 18:10:25Z (workers started 12:10:24 PM CST). The re-sim and lens halves loaded at live-odds-worker's own recycle (`RECYCLING after 20956s` 22:07:17Z, jittered 6 h; supervisor `exited code=0`, no TERM). The new pid is 362628, started 22:07:26Z on `47450ce07`. **`#777` predicate MET:** at 22:09:49Z the Redis NBA lens (built 16:08:42 CST) carries `native_resim.prior_slate` (null outside the window), and 0 Tracebacks since the recycle. **`#777` midnight reading, 11-11 06:00-06:11Z, OKC @ POR live:** `PRIOR_SLATE_ATTACHED ... with_live_props=1 live_props=1114` from 06:01:02Z. The carryover's `LIVE_PROJECTION_JOIN sport=nba considered=293 projected=230 edged=219` (06:05:43Z; it was `considered=None` on 11-05 / 11-07) — the PROPS JOIN WORKS AFTER THE ROLL. **But the SERVED previous-date board has 0 NBA rows:** `layer2-shortlist?date=2026-11-10&sport=nba` returned 0 at 06:08Z, with `by_lane {dead: 6983, opportunity: 8}` of 6,991 and `live_rows_now=0` (367 pre-roll), because NBA book-quote capture for the game stopped at the roll (`book_quotes/2026-11-10.jsonl` last write 05:59:54Z, measured by lane `layer2-lookahead-live-dedupe`; dead reason inferred `live_quote_unobserved`). Cause CONFIRMED 11-11 (code + fleet log): the live-odds-worker's NBA in-play lane gates on Central today, so its last launch was 05:59:52Z. Fix `eacc9f990` (todo `#782`) LOADED 11-11 (refresh-worker 18:11Z, live-odds-worker 18:14Z, deploys.md 18:22:59Z); served `dead_by_reason` MET; the midnight served-board reading OWED. Readings are in `#776` / `#777`.
- **An NBA game live at the 11-11 roll had no board rows after midnight, although `#776`/`#777` kept its re-sim and props alive** `[verified 2026-11-11 06:00-06:10Z, lane layer2-lookahead-live-dedupe; refresh-worker log + fleet tracking files]`:
  - The game: OKC @ POR 11-10 (tip 04:14Z; Q3 at 05:58:40Z; Q4 from 06:04:48Z).
  - The carryover built 11-10 at 06:06:28Z. The joins had the game: `LIVE_GAMELINE_JOIN sport=nba games_in_snapshot=1 projected=103 priceable=52` and `LIVE_PROJECTION_JOIN projected=230` (06:05:43Z).
  - Yet it selected **0 NBA rows**: 367 at 05:59:39Z -> 0, `per_sport.nba.available=0`, `by_lane.dead=6983`.
  - NBA book-quote capture for the 11-10 game stopped at 05:59:54Z (last write of `tracking/book_quotes/2026-11-10.jsonl`), and none of its quotes reached the 11-11 shard. The dead reason is INFERRED, not read: `live_quote_unobserved`, quotes over 300 s old.
  - So `#776`'s MET predicate can read MET while the board shows the game nothing. Lead 2026-11-11 in `leads.md`.
- **Look-ahead boards hold no earlier Central date's games** `[verified 2026-11-11 00:48Z and 06:05Z, todo #779 CLOSED]`:
  - **Source (refresh-worker `9fee4160d`, live 00:30:09Z 11-11):** `select_shortlist` drops a row whose game starts before midnight Central of the board's OWN date (`horizon_anchor`). The prior-date carryover keeps its own games (`before_board_date=0` at the 11-11 roll). Off switch: `SYNDICATE_SHORTLIST_LOWER_DATE_BOUND=off`. Logged as `before_board_date=` on `LAYER2_SHORTLIST` / `LAYER2_FAST_REFRESH`.
  - **Web net (`0290d505a`):** `_drop_lookahead_duplicate_game_cards`. It has dropped 0 since the source fix.
- Cost: while the carryover runs, today's board and the prior date alternate ~3-minute fast builds.


## [mlb-doubleheader-joins] A TEAM PAIR WAS NOT A GAME: EVERY MLB DOUBLEHEADER JOIN COLLAPSED, AND SIX ARE NOW FIXED AND LIVE `[verified 2026-09-22, lane mlb-doubleheader-e2e]`

TB @ NYY played a split doubleheader on 2026-09-22 (gamePk 823543 17:05Z, 823494 23:05Z; OddsAPI events `394e1e2b` 17:06Z, `574050c1` 23:06Z). Every join that keyed a game on its TEAM PAIR kept one half for both, measured on the served board at 16:29Z:

    join                                    was                                   now (board ~16:37:38Z, deploys.md 16:29:43Z)
    attach_game_state (chip)                G2 rows read G1's chip "12:05P CT"    own chip; rows_resolved_by_start_time 310, ambiguous 0
    attach_live_game_state_from_lens        first lens game per pair              own game (G1 live never moved G2)
    prop_projections game lines             G1 h2h 0.531 (= G2's sim)             0.606 (its own); rows_resolved_by_game_pk 269
    prop_projections player props           both halves 1.502/0.308 (= G2's)      G1 1.513, G2 1.502
    kalshi_board_join props                 both rows -> one ticker               each contract to its own game's row (`prop_game_resolved`)
    polymarket_board_join                   a line only one half lists paired     `dhN` must equal the row's game number
    venue fan-in (`venue_quote_fanin`)      G2 rows stamped G1's ticker/price     `|dh<n>` keys; doubleheader_sides qualified 507
    vendor pick lines (daily_update_multi)  both cards priced off G2's event      823543 -> 394e1e2b 17:06Z, 823494 -> 574050c1 23:06Z (cards 17:28Z)
    `_refresh_layer2_live_state` (web)      G2 cards took G1's state and score     own chip (G2 pregame while G1 LIVE, 17:04:11Z)
    Layer 2 page rail                       one merged card + an empty one        two cards: "TOP 1 ● LIVE" and "6:05P CT PREGAME" (17:03:56Z)

The rule is one helper, `shared/doubleheader.py`: nearest start to the row's own `commence_time`, refusing a pair it cannot separate by 45 min and (MLB) a lone hit more than 12 h away. The same rule fixes a SERIES collision: the pair repeats on consecutive days and a multi-date board took whichever date's chip was indexed first.

**NOT measured:** the ORDER path on a real position -- no TB/NYY venue position was planned or ordered through 17:3xZ, so the Kalshi/Polymarket fixes are verified only offline on production ticker/slug shapes. Kalshi listed no G2 PROP events at all that day (public API), so "G2 prop `venue_ref` = None" is the honest answer, not a join failure.
**STILL PAIR-KEYED (not fixed):** vendor `build_season_betting_cards_manifest._load_game_lines_lookup` (grading), the OddsAPI props file (one entry per player, events merged), `live_gameline_ledger.record_key` (no event_id), `settlement_identity` phases 2/3 for records with no id. Order SETTLEMENT is safe: `bet_status_mlb` matches on commence_time within 1 h and refuses `ambiguous_doubleheader`.

## [nhl-chip-start-time] NHL CHIPS CARRIED NO START TIME AND NO STATUS TOKEN UNTIL 2026-09-22 — FIXED AND LIVE -- BOTH HALVES MEASURED `[verified 2026-09-22 pregame + 2026-09-23 live, lane nhl-compact-card-start-time]`

Every NHL chip read `start_time_utc: None`, `status_token: None` and `game_key` "1".."10" (a row index), so the Layer 2 Games rail showed a bare "NHL PREGAME" where every other sport shows "MLB · 5:35P CT". The NHL card game is built from `predictions_<date>.csv`, which carries only `date` (`odds.commence_time` = "2026-09-22", no `T`). The live overlay `_apply_nhl_live_scores` ALREADY fetched the NHL schedule (`NhlWebClient.scoreboard_day`: id, `startTimeUTC`, state, period, clock; 10 of 10 of that day's cards join by full team name) and `_load_nhl_scoreboard_rows` dropped `gameDate` on the way.

`3e8ff188` (refresh-worker, live 17:34:59Z): the loader keeps `gameDate`, the overlay stamps it (refusing the client's `<date>T00:00:00Z` placeholder) and sets `live_state.period` / `.clock`. Measured: chips 0/10 -> 10/10 with start time and token (artifact 17:35:51Z), rail "NHL · 6:00P CT PREGAME NYI – NYR" (17:36:51Z), NHL now interleaved by start with MLB/WNBA.

**LIVE HALF MEASURED 2026-09-23 00:23:37Z (7:23 PM CT), both halves now MET** (scheduled task `nhl-live-chip-reading-0922`, read-only). Off a `worker_artifact` 18.7 s old: **NHL 7 of 10 chips `state: "live"` with a period token and numeric scores on both sides** -- "P2" x5, "P1" x2 -- while 3 of 3 unstarted kept "8:00P CT"/"9:00P CT"; rail "NHL · P2 | ● LIVE | NYI | 0 | NYR | 3", no bare "LIVE" and no bare "NHL PREGAME" on any of 15 cards. Period agrees with NHL's own `/v1/schedule/2026-09-22` on 10 of 10 (one score off by a goal: ~2 min read skew on a live game). WNBA same-shape check PASSED too: 3 of 5 live at "Q2 0.0" / "Q1 2:03" / "Q1 0.0", period agreeing with ESPN 5 of 5. **The NHL token carries NO clock, and that is the SOURCE:** `/v1/schedule/<date>` returns `clock: null` on 7 of 7 live games and `NhlWebClient.scoreboard_day` (`local_nhl_odds.py:316`) reads exactly that endpoint, so `clock_value` is None before the overlay sees it -- `/v1/score/<date>` or gamecenter would carry one, unclaimed. **`/api/board/game-chips` IGNORES `?sport=`** (`sport=nhl` and `sport=wnba` returned byte-identical 77,136-byte payloads with all four sports); filter on the chip's own `sport` field. The card's `gamePk` is deliberately still the row index: other NHL rows join on it.


## [ncaaf-kickoff-cache] AN UPCOMING NCAAF CARD READ "TBD" BECAUSE THE COMMITTED CFBD CACHE WAS THE JULY SNAPSHOT — FIXED BOTH HALVES, HELD `[verified 2026-09-22, regression reading 2026-09-23, lane ncaaf-kickoff-cache-staleness]`

Measured four days before the games: `/api/board/game-chips?sport=ncaaf&date=2026-09-26` returned 65 chips with **43 on the noon-Central fallback** (`2026-09-26T17:00:00+00:00`) and 42 `status_token`s reading "Sat Sep 26 - TBD". `build_ncaaf_chip_games` writes `startTime: None` when the schedule row says `startTimeTBD`, and `_resolve_scheduled_start_utc` then falls back to noon.

**TWO THINGS WERE TRUE AT ONCE, and only the second moved the board:**
1. `games_payload_is_stale` only asked whether a game that kicked off >12 h ago was still `completed: False`, so kickoff times firming up never triggered a refresh. `97066dbe` adds: a `startTimeTBD` whose own kickoff is within 10 days is stale (bounded to CFBD's firming window; the producer stays quota-latched and throttled).
2. **`DEFAULT_CACHE_DIR` IS THE REPO CHECKOUT, NOT THE DISK** (`/opt/render/project/src/data/ncaaf_source/historical_truth/games_2026.json.gz`), so a worker-side refresh is ephemeral and never reaches web -- and the chips for an UPCOMING date are built INLINE ON WEB (`source: inline_artifact_missing`; today's read `worker_artifact`), from web's committed copy. That copy was the July snapshot: 888 rows, `completed: False` on 888 of 888, 42 week-4 TBD. `cc5bdfb1` re-fetched it from CFBD.

After web `cc5bdfb1` (20:11:20Z): placeholder starts **43 -> 0**, "TBD" tokens **42 -> 0**, distinct starts 14 -> 20 matching CFBD/ESPN (19:30Z x12, 16:00Z x11, 23:00Z x7, 23:30Z x6). The single chip still at 17:00Z is LIN @ EMU, a REAL noon-CT kickoff.

**HELD 2026-09-23 16:36Z, four days still out** (read-only scheduled reading): placeholder starts **1**, "TBD" tokens **0 of 218**, distinct starts 23 in the 09-26/27 window; the surviving 17:00Z chip is LIN @ EM and ESPN lists exactly one 17:00Z event that day, LIN @ EMU. ESPN cross-check 65 events / 20 distinct kickoffs / 0 TBD, matching on 19:30Z x12, 16:00Z x11, 23:00Z x7; `/intelligence` carries zero "TBD" in 13.4 MB against a live 09-26 population. **The reading still reads `source: inline_artifact_missing`, so `97066dbe`'s worker-side staleness rule is UNTESTED IN PRODUCTION BY CONSTRUCTION** — the served upcoming-date chip never comes from the worker's copy, so only a re-staled COMMITTED cache could exercise it. **SUPERSEDED, not measured:** the worker's in-process interval after the 20:32:19Z revert (config proven; `3600` was proven in-process at 19:52:18Z beforehand). The NFL lane moved that key 86400 -> 60000 -> 86400 on 09-23, so the 15:42:19Z NCAAF launch line reads `interval_seconds=60000` for THAT lane's reason and its 09-24 reading owns the residual. **Worth knowing:** NBA/WNBA/NHL chips for a PAST date read pregame with no score because the live supplement is today-only, while MLB reads final with scores off its per-date `feed_live` artifacts; nobody claims that.

## [mlb-live-gameline-venue-segment] MLB LIVE GAME LINES SERVE NO SIM EDGE BECAUSE THE VENUES QUOTE FULL-GAME CONTRACTS AND THE LIVE BOARD IS MOSTLY SEGMENTS - the key-vocabulary fix was real and was NOT the constraint `[verified 2026-09-24, refresh-worker `38155379`, lane mlb-live-gameline-venue-freshness]`

- **The symptom, served board 2026-09-23 ~23:21Z:** live MLB props 45 of 58 rows
  `projection.live_aware`; live MLB game lines **0 of 57**.
- **THE BOOKS CANNOT MEET THE 120s LIVE-PRICING CEILING.** Over ALL 202
  sportsbook live MLB game rows `quote_seen_age_seconds` is
  p25=p50=p75=max=**206s** -- a single capture stamp -- and `book_age` p50 261s.
  **1 of 202** passes. The venues can: Kalshi MLB 22.8s, Polymarket 78.5s.
- **THE BINDING CONSTRAINT IS SEGMENT, NOT FRESHNESS AND NOT KEYS.** Live funnel
  (`VENUE_KEY_SHAPE`, 2026-09-24T16:40:33Z): of **427** live sides only **23**
  find a venue quote at all, and **17 of those 23 (74%) are refused for segment
  mismatch**, leaving **6** repriced. `SEGMENT_MISMATCH_GRID count=17` agrees and
  its samples name it -- `mlb|first5|h2h <- kalshi|full|h2h|KXMLBGAME-...`,
  `mlb|first5|totals|3.5 <- kalshi|full|totals|KXMLBTOTAL-...`. Every reprice
  that lands is a `full` row (`matched={'full|kalshi|KXMLBTOTAL': 42,
  'full|polymarket_us|-': 24}`). `_segment_disagrees` is RIGHT to refuse: pricing
  a first-five moneyline off a full-game contract is a category error.
- **THE TWO VENUE PASSES SPOKE DIFFERENT VOCABULARIES, and fixing that moved
  nothing.** `apply_venue_quotes_to_grid` runs BEFORE `attach_live_gamelines` --
  the only pass whose re-stamped age the join can see -- and built ROLE keys
  only (`_ROLE_KEYED_MARKETS` excludes `h2h`), while Kalshi keys a moneyline by
  CLUB. `_candidate_keys`, which HAS the club/token shapes, runs AFTER the join.
  `404d2194` gave the grid path those shapes and measured **NOT MET** (stale
  refusals unchanged as a RATE: 100%/100%/87.7% after vs 100%/94.7% before).
  The instrument then showed the shape is HEALTHY -- pregame 24/24/24/24
  (offered/present/taken/repriced) = 12 games x 2 h2h sides; live 8 offered, 8
  present -- so it was simply never the bottleneck. `role` keys match nothing at
  all (3531 offered, 0 present), which is why the club shape was needed.
- **EXONERATED:** the `book_age` (time since the price MOVED) vs `seen_age`
  precedence swap admits **ZERO** extra rows on the full 202-row population. It
  looked promising on the served top-200 only because every fresh row in that
  slice is an exchange row -- a selection artefact.
- **RETRACTED:** `AMBIGUOUS_UNNAMED_REJECTED sport=mlb` 0 -> 164 is NOT evidence
  of the club-key change. The jump is 01:51:37Z and the deploy went live
  02:06:45Z, 15 min later, with no deploy on either worker between 19:37:21Z and
  02:06:32Z. `_key_claimants` maps only ROLE keys, so that guard cannot reject a
  CLUB key. Cause of the jump is in the data and UNIDENTIFIED.
- **NOT YET MEASURED:** whether the 6 live sides that do reprice clear the 120s
  ceiling downstream. At the 16:40Z read the join held only 6 full-game rows
  (`considered=61` = 31 `segment_pricing_disabled` + 24 `segment_is_not_full_game`
  + 6 stale) -- too thin. Needs a fuller slate.

---

## [layer2-board-redesign] LAYER 2 BOARD PAGE: ONE NAV, VISIBLE FILTERS, RESEARCH RAIL + SLIP TRAY, LOGOS, AND AN EMBED THAT PARSES -- LIVE on web `2735d39a`, refresh-worker `6eae7e0a` `[verified 2026-10-08 15:46-17:49Z on the served fleet page, lane layer2-board-ui-redesign]`

- **Nav:** one macro, `templates/shared/_site_nav.html`, called by `base.html` and `_standalone_app_header.html`. Before, the standalone copy lacked Portfolio (~40 sport pages) and `/mlb/live-lens`, `/nfl/preseason` had no nav.
- **The home embed parses in a browser, and it did not before:** escaped twice since ebd17ee2 (2026-09-22, `&#34;`), and it carried bare `NaN` (21 tokens 10-08). Now `| safe` in the template and `json_safe_value` in `_embed_json_text`. With the API blocked, rows render in 6.1 s (before: never). Embed 49.0 MB -> 18.1 MB raw (`top_opportunities` = pick_id refs into `ranked_all`, `recommendations` = alias); gzip 7.84 -> 2.93 MB.
- **Prop `projection["side"]` is the FRAMING of `model_prob_over`, always "over"; the lean is `projection["lean"]`** (NHL/NBA/WNBA producers). Writing the lean there inverted every under-leaning prop's probability and edge. NHL: 367 inverted / 230 consistent at 16:59Z -> 0 / 597 at 17:30Z.
- **Team logos:** `features/shared/team_logos.py` from the committed branding CSVs (mlb/nba/nhl/ncaab tracked since 2735d39a); stamped as `home_logo`/`away_logo` in `_hydrate_board_response_payload`. 5,205 / 5,206 served rows.
- **Layout:** research rail 340 px >=1280, 260 px 1024-1279, pull-out 768-1023, bottom sheet <768; blotter 9 columns (fits: 1071 in 1072 at 1440). Slip = pill + tray. NOT `.board-rail`, so `board_rail_toggle.js` stays a no-op here.
- **Game chips:** `logo` + live `situation` LIVE since the 18:52Z refresh-worker restart (chip logos 198/200 served).
- **Charts (verified 2026-10-08 20:42-20:55Z served):** rows carry `sim_ladder` (producer's own P(over t) near the line, `ladder_kind` total/margin; margin ladders are in the AWAY frame, so a home -1.5 row reads P(margin > +1.5)) and the page draws it only when the point at the line reproduces the row's probability within 2 pts. Game ladders: mlb 53/53, nba 1,048/1,048, nfl totals 46/46, ncaaf 253/290. Prop `recent_values` + game `team_recent` ([date, for, against], `team_recent_results.py`, local files only, 120-day window; NBA/WNBA deliberately absent).
- **Interval rows never show full-game team history:** `team_recent_segment` must equal the row's segment or the page draws nothing (web a5defd29, live 20:59:51Z). Only NCAAF has interval history (quarter line scores); MLB innings / NFL quarters show none.
- **NFL h1/h2/q1-q4 and full-game spreads are priced** from `smartsim2_segment_distributions_<season>_wk<week>.json` (`nfl_segment_projections.py`, NFL branch of `board_enrichment`): 12/12 interval + 5/5 full spreads on the 20:50-20:55Z saves (0/14 before).
- **Games-rail cards (lane games-rail-full-detail, verified 2026-10-09/10 on the served /api/board/game-chips):** pregame `footer` (line + goalies / probables / NFL slot; NBA/WNBA/NHL/NCAAF all, soccer ~3/4); PPD state + void note; `plays` on finals from the worker's per-day record `reports/intelligence/layer2_game_plays/<CT date>.json` -- game lines graded from the final score (soccer h2h three-way: a draw LOSES a side bet; BTTS graded; corners / interval lines = 'not graded'); NCAAF live line from ESPN `situation` ('FS ball . 4th & Goal at LOU 2 . red zone'). Prop W/L waits on `layer2_pick_results/<date>.json`, written by evaluation settlement -- NOT YET WRITTEN (settlement had graded 0 records of 10-08/10-09 at 2026-10-10 15:06Z). Unavailable at source: NHL clock / SOG / power play, NBA bonus, soccer xG.
- **Soccer BTTS and Asian handicaps are priced** from the sim's own scoreline distribution (`soccer_projections._btts_prob_from_scorelines` / `_handicap_prob_from_scorelines`, quarter lines split, p = W/(1-U), away-frame line): BTTS 45/45, handicaps 46/46 with charts on the served board after the 2026-10-09 00:40Z refresh-worker restart (both dates re-saved 00:50-00:56Z). Board-wide `no sim view` rows 27 at that reading.
- **`sim_unpriced_reason`** (noise / average / one_sided / live / other) drives the tag text; NCAAF "spot"-role prop refusal KEPT by user decision 2026-10-08.

## [layer2-history-charts] LAYER 2 + ASK HISTORY CHARTS: DATED PROP FORM, TEAM TRENDS VS TODAY'S LINE, NO GOAL HISTORY ON CORNERS -- LIVE on all three roles (fleet `64909dba`) `[verified 2026-10-10 on the served page and live Ask POSTs, lane board-history-charts]`
- **Prop recent form** carries `recent_values` + aligned `recent_dates` / `recent_opponents`, built in-process on refresh-worker: `layer2_board._chart_columns` <- `intelligence_recent_matchup.RECENT_VALUES` <- `prop_evidence/<sport>.py` facts `game_labels` / `opponents`. Per-sport time budget is `layer2_row_context._RECENT_MATCHUP_BUDGET_SECONDS_PER_SPORT` 60 s (soccer 90 s).
  - Served 2026-10-10 14:41Z: NFL 848/853 with dates (needs the nflverse roster fallback, `_nfl_roster_player`); NCAAF/NHL/soccer/WNBA all have dates = values.
  - NFL labels are season-week (`26-W4`), not dates.
- **Team trend on game rows** comes from `team_recent_results.team_recent_results(sport, team, before, segment=)`: newest-first `[date, for, against]`, 120-day window, the row's own interval.
  - Interval history exists for NCAAF only; MLB innings and soccer halves return [].
  - NBA/WNBA read the NEWEST `player_game_log_<season>.csv` only, so NBA is [] until the 2026-27 regular season (opener 10-20; reading owed). WNBA 483/502 served 10-09.
  - Reading MET 2026-10-26 15:48Z (served page, shortlist written_at 15:46:38Z): NBA game rows 988/988 carry team_recent, full-game 721/721, 18/18 teams, all matching the 2026 log (43 regular-season games 10-20..10-25) and ESPN on two 10-25 finals. NBA interval rows now carry per-period history too (267/267; not verified).
- **`team_recent_results.is_score_market`**: corners / cards / bookings / team-total markets get NO team history, on the board and in Ask. Served 0/195 on 10-10 16:15Z; before the fix, 132+ soccer corners rows showed goal totals against a corners line.
- **Ask the Syndicate** `_team_trend_evidence` runs for every sport but answers only a resolved GAME board row. It gives each team's last 10 vs today's line by the board's own rules: totals vs the line, margin + the team's own spread, moneyline won.
  - Both renderers (`ask_bar.js renderEvidenceChart`, `syndicate.html renderVisualChart`) draw `marker` dashed, use a signed scale and dim `hit: false`. Before 10-10 no renderer drew `marker`, so Ask's prop form charts never showed their line.
  - Live POSTs 10-10 15:14Z: NCAAF/NFL/NHL 6/6, soccer 5/6, MLB 5/6, NBA 0/6 (preseason).
- **Measuring traps (each produced a false "broken" reading on 10-10):**
  - A card fix is on the served board only after EVERY horizon date's stored shortlist is rewritten. The page merges the next days' shortlists.
  - An Ask probe must use the button's payload (nested `context`, "What's the case for and against ...") and a shortlist fetched after the last rebuild: `resolve_board_row` is exact-or-nothing.
  - Offline `read_layer2_shortlist` needs the web's `SYNDICATE_REFRESH_STATE_*` + `SYNDICATE_REPORTS_ROOT` keys. They are set at supervisor `up`, not in local_production.env.
- **Not built:** past-line overlays (closing lines exist only from 2026-09-30).
- **Past-game lines on prop bars `[verified 2026-10-15 00:45Z, lane past-line-overlays, 12828120]`:** each bar carries that game's OWN main closing line (`recent_lines`, from `settlement_inputs/closing_lines_<date>.csv`, exact date; main = closing over price closest to even; tie, unpriced, alternate or interval = none), drawn as a tick with the hit rate against those lines and the window (`recent_lines_from`, first file 2026-09-30). NFL/NCAAF join through `game_dates` (schedule game_id / CFBD id -> Central date). Served: NHL 164/168, MLB 180/180, NFL 521/829, soccer 1,020/1,362 dated props with a line; a player whose past closes had no line (e.g. NCAAF Anytime-TD-only) correctly gets none.

## [layer2-suggested-opps] SUGGESTED OPPS -- a per-line bet flag on top of the full board; the paper book stakes only it `[2026-10-13, lane layer2-suggested-opps, session 9e18a0e7; LIVE on the fleet 16:49:10Z, verified served]`

- **What it is:** `layer2_board._stamp_suggested` stamps `suggested` / `suggested_reasons` on every candidate at build: market EV >= +2% (`SYNDICATE_SUGGESTED_MIN_EV_PCT`), fee-net (`score_v2.ev_net_pct`) where a venue fee applies, a two-sided fair (NOT `book_margin_model`), plausible + non-stale quote, one side per line. Recorder field `sg`. Board `Opps` filter (All default, `?opps=suggested`). `pipeline/portfolio_commit.suggested_rows` -> the paper book stakes only suggested rows (`SUGGESTED_GATE` log line, `plan.suggested_gate`).
- **Why (user decisions 2026-10-13: "Build it, default All", "Yes, one definition"):** weekend 10-10/11 published rows: all -10.0% [-12.2, -8.0] (177 games); EV >= +2% +4.6% [-4.1, +14.0], live +9.9% [+1.7, +18.0], exchange-priced +9.6% [+1.2, +17.8]; staked paper 10-10..14 -2.5%. `findings_2026-10-13_layer2_weekend_assessment.md` §7.
- **NOT a withhold:** every criterion is a line property; All still serves every line (PRIME DIRECTIVE, learnings 2026-10-05). A first-draft "drop model-against rows / EV floor 0 where no model" was withdrawn for exactly that reason.
- **First reading (16:59:10Z build):** 43 of 5,096 suggested (0.8%); reasons ev_below_min 1,909 / one_sided_fair 601 / ev_net_of_fee_below_min 292.
- **Caveat that travels with it:** pregame EV 2-5.27% graded -21.2% [-37, -3] over 09-01..09-20 (`[layer2-score-outcomes]`); the weekend's pregame EV >= 2 was -7.5% (n.s.). Live and exchange are the strongest cells. One weekend: re-grade on `sg` before moving the threshold.
- **Graded on `sg` (verified 2026-11-02, `findings_2026-11-02_suggested_grade.md`):** pooled 10-17..11-01 -1.1% [-5.2, +3.0] per bet (5,353 / 551 games), ladders once +1.8% [-1.6, +5.1], all priced -12.6%; third window 10-26..11-01 +1.7% [-3.8, +7.2] (2,883 / 223), ladders once +2.9%; weekend 10-31/11-01 +0.2% (860 / 115). EV at the Shin close, pregame: pooled +0.45% [-0.20, +1.07] (839 / 352), third window -0.61% [-1.49, +0.24] (374 / 156), which trips the lower criterion on its point estimate. It is soccer: -4.86% [-7.30, -2.44] (61 / 34), +0.22% without it, and Pinnacle is exonerated. Raise reversed (-1.1 pts). NHL props -4.5% on the third window, so restrict is not met. NBA total lean gone (37/38 over 76 games). Recommendation: keep 2% (user's call). Alt-ladder cap: 210 of 210 main-book multi-rung ladders 10-27..11-01 exceed their largest rung; the held-orders read uses the 3,000-row document (hypothesis).
- **Graded as its own set, daily (verified on the fleet 2026-11-18 6:07 PM and 10:57 PM CST, lane `layer2-suggested-grader`, `findings_2026-11-18_suggested_set_grade.md`):**
  - `scripts/grade_suggested_set.py` grades the earliest `sg=true` sighting with the scorecard's own grader. It reproduced the 11-02 grade exactly.
  - Output: `<data root>/reports/suggested_set/suggested_set_latest.json`, in the rail monitor's row shape.
  - Refreshed daily by Windows task `SyndicateSuggestedSet`, 7:15 AM local. The task runs `C:\SyndicateProd\suggested_set\run_suggested_set.sh` (a copy of `scripts/run_suggested_set_daily.sh`) and logs to `~/syndicate-prod/logs/suggested_set.log` with `=== end ... rc=N`. Test run 11-18 10:57 PM CST: rc=0.
  - Kickoffs 10-21..11-17, regular season: -3.02% [-5.56, -0.51] per bet (11,748 / 1,338 games) vs +3.41% promised market EV. Ladders once -1.8%. Whole board -10.69%, published -5.87%, staked +2.69%.
  - NBA -3.20% and NCAAB -8.95% trail their published sets (-1.16%, -4.66%).
  - **Before 11-19 the recorder held only about half the suggested lines:** 304 of 610 suggested at a day's last build (10-23..11-17) have an `sg=true` record, because it wrote a line once per board date at its first sighting.
  - **Fixed and LIVE since 2026-11-19 04:46:47Z (10:46 PM CST 11-18), `199d6c529`:** the recorder also writes a line's FIRST SUGGESTED sighting per (board date, phase), under the sidecar key `<key>#sg`. It runs in the board child only.
    - The off switch is `SYNDICATE_OPPORTUNITY_POPULATION_SUGGESTED_SIGHTING=off`.
    - POPULATION lines carry `suggested_pending=N suggested_sighting=on`.
    - First build: 103 records.
    - Earliest-sighting readers are unchanged.
    - Windows that reach back before 11-19 keep the blind spot.
- **Paper-book stake cap per alt ladder (verified 2026-10-26, user decision "cap paper stake per alt ladder"):** `pipeline/portfolio_commit.cap_alt_ladder_stakes`, MAIN paper plan only (not paper2, live plans or `paper_ladder`). Ladder = (event, market without `_alt`/`_alternate`, segment, player, side); budget = its largest rung, held or planned; today's main-book orders (`venue=paper`) spend it first; new rungs scale into the rest, held at the $1 min, never dropped. Live 6dd8a536 (refresh-worker 9:52 AM CT); reading 10:04 AM CT: held $3.23 + new $4.45 -> $1.22 = $4.45, ordered at $1.22. Log `[portfolio_commit] ALT_LADDER_CAP ... held_rungs= held_source=`. Stakes only: the flat-unit `sg` grade is unaffected.

## [layer2-likelihood-shadow] SHADOW LIKELIHOOD -- the measured under tilt stamped beside the fair on NBA and NCAAF prop rows; nothing consumes it yet `[verified 2026-10-14 00:47Z served + 12:48Z fleet, lanes signal-engine-nba / signal-engine-football, session 9e18a0e7]`

- **What it is:** `layer2_board._stamp_likelihood_shadow` writes `row.likelihood = {mode: "shadow", p, p_market, adjustments, ev_pct}` from `matchup_signals.likelihood_adjustments`: `nba.under_bias` +0.0123 to the under / -0.0123 to the over on NBA prop rows (8 counting markets; pooled H6 residual), `ncaaf.under_bias` +0.0238 / -0.0238 on NCAAF prop rows (receptions, receiving / rushing / passing yards, rushing attempts, passing TDs; pooled HU-NCAAF residual). One-sided `book_margin_model` fairs are skipped. Switches: `SYNDICATE_NBA_UNDER_BIAS_DELTA`, `SYNDICATE_NCAAF_UNDER_BIAS_DELTA` (0 = off). The score, Suggested and the portfolio still read `quote.fair_probability`; the recorder keeps `lk` / `lke`.
- **Verified (NCAAF):** refresh-worker restarted after a save 00:44:23Z; shortlist written 00:47:24Z: 62 of 62 NCAAF prop rows stamped (baseline 0 of 62 at 00:24Z); recorder `opportunity_population/2026-10-13__ncaaf__part000.jsonl` held 4 records with `lk` + `lke`. After the 12:47:59Z supervisor `up`, refresh-worker runs `1e1385ba`, which contains `82f9d695`.
- **Verified (NBA):** read 2026-10-26 16:01Z (11:01 AM CT) on the fleet's served `/api/board/layer2-shortlist?sport=nba`: 333 NBA prop rows, all regular-season games (10-26 / 10-27 slates; no preseason or playoff row). 316 of 321 rows on the 8 counting markets stamped `mode: shadow`, every one `nba.under_bias` with p - p_market = +0.0123 on 159 unders / -0.0123 on 157 overs; the 5 unstamped are `book_margin_model` one-sided fairs (the designed skip). 0 of 12 rows on other markets (double_double 7, blocks 3, triple_double 1, steals 1) stamped. Recorder `opportunity_population/2026-10-26__nba__part*.jsonl`: 14,800 records, all with `lk` + `lke` (10-25: 32,160 / 32,160). `nba-signals` ran 10-26 11:50Z rc=0 (`logs=967 players=398 fired={'nba.b2b': 54}`).
- **`nba-signals` job (11:50Z daily):** loaded; ran 2026-10-14 12:48:00Z rc=0 (`NBA_SIGNALS_AS_OF season=2026-27 date=2026-10-14 logs=0 players=0` -- no 2026-27 regular-season log until the opener).
- **What the tilt rests on (registered tests):** NBA H6 +1.0% / +1.6%, NCAAF +2.35% / +2.42% (both windows CI > 0); NOT present in NHL skaters / saves or WNBA (faded mid-season), NFL only under the zero-play sensitivity. Blind unders lose to the hold in every sport. Forward reads registered (none consumes the board): H7 + H7-late, R1-NBA (2027-04-11), football fades F9/F10a/F10b (~2027-01), NHL K1-K5 (2026-12-31), NHL S1F (after 2027-04-18), R1-WNBA (2027-09-30) -- specs in the lanes, findings `findings_2026-10-1[34]_*signals*.md`.

## [forward-inputs-mirror] FORWARD-TEST QUOTE LOGS ARE MIRRORED OUT OF RETENTION'S REACH -- the daily fleet job `preserve-forward-inputs` runs at 7:05 AM CT, rc 0 on 10-19 / 10-20 / 10-21 `[verified 2026-10-21 on the fleet, lane forward-input-preservation (CLOSED, GOAL MET), session 9e18a0e7]`

- **Why:** `artifact_retention`'s `book_quotes` rule deletes `*_source/tracking/book_quotes/<date>.*` after 120 days; the registered forward tests (H7 / H7-late / R1-NBA, R1-WNBA, K1-K5, S1F, M1 / M2, F9 / F10a / F10b) each read a season of them.
- **What:** `scripts/preserve_forward_inputs.py` copies each CLOSED day's (or week's) quote file, filtered to `kind == "prop"` rows of the tested markets and gzipped, to `<data root>/research/forward_inputs/<sport>/quotes/<name>.jsonl.gz`; window 2026-10-13..2027-10-05 plus the 2026 weekly football files. No retention rule matches that path (tested against `artifact_retention._rule_for`). **`--restore` writes a mirror back to `<sport>_source/tracking/book_quotes/` only where the original is gone -- run it before each final read.**
- **Verified:** hand run 17:37:28Z -- 2.4 MB, held nba 1 / nhl 1 / mlb 1 / nfl 2 / ncaaf 4.
- **NOT yet verified:** a scheduled run. SCHEDULED_JOBS `preserve-forward-inputs` 12:05Z is in fleet checkout `a78aab9c`, but the running supervisor started on `63631afb` (no key in `scheduled_jobs.json`). Read `job preserve-forward-inputs ... rc=0` after the next `up`; deadline 2027-02-10 (the 10-13 files' 120th day); a hand run is the fallback.

## [news-collectors] FREE NEWS COLLECTORS (ESPN injuries NBA/NHL/NFL/WNBA/MLB, NBA referee crews, NHL officials + scratches) -- accurate and running; the NHL/NFL out-player gate CONSUMES them on the served board `[verified 2026-10-14 21:53-21:55Z; consumer verified 22:58:43Z on the fleet, session 9e18a0e7]`

- **What:** `scripts/collect_news_snapshots.py`, Windows task `SyndicateNewsCollector` every 10 min (nice 19, WSL), 0 OddsAPI. Writes append-only change logs under `<data root>/news/` (`<sport>/injuries/<UTC date>.jsonl`, `nba/referees/`, `nhl/gameinfo/`), last-seen state in `news/_state/`, run status in `news/_status/last_run.json`.
- **Verified accurate:** same-instant vs ESPN, the saved state matched exactly in all four sports (NBA 139, NHL 125, NFL 800, WNBA 48 athletes; 0 status differences); replaying the change logs alone rebuilds that state exactly. Flapping is negligible (NFL 5 of 259 clears came back with the same status; 0 elsewhere). NHL: referees + linesmen first captured 24-29 min before puck drop on all 6 games of 10-13, scratch lists tracked to puck drop (e.g. Cale Makar scratched). 10-14: 91 runs, every one `errors: {}`.
- **Gaps:** the collector pauses when the host sleeps (10-14 06:21-12:51Z, 390 min; the whole fleet pauses with it). ESPN's college-football injury feed is dead (newest 2020), so NCAAF is not collected.
- **USED BY (2026-10-14 22:58Z):** `syndicate/features/shared/news_availability.flag_out_player_props`, called from `board_enrichment.attach_projections` for nhl / nfl / mlb (MLB gated to its 2027 regular season), flags OUT / IR / suspended players and NHL scratches for that game, matched on team + name; served reading: NFL 10 flagged (Thornton Jr. / Etienne unseated), NHL Wyatt Johnston. Off switch `SYNDICATE_NEWS_OUT_GATE`. Also read by `scripts/build_cheat_sheets.py`'s news block and `scripts/news_price_follow.py`. Basketball still uses its own feeds (`_OUT_PLAYER_FEED_ROOTS`).
- **RUN TIMES COME FROM THE COLLECTOR'S LOG, NOT THE CHANGE LOGS** `[verified on the fleet 2026-10-26 19:4xZ, lane e5-venue-news-lag]`:
  - `~/syndicate-prod/logs/news_collector.log` holds one `NEWS_COLLECT {json}` line per run, quiet runs included: 1,983 runs from 10-13 19:29Z to 10-26 19:56Z. A feed's `errors` key marks a run that did not observe it.
  - The union of the change logs' `captured_at` shows only 1,450 runs and 106 false gaps over 25 min. The log shows ONE gap: the 390-min 10-14 sleep.
  - An event consumer that needs "the previous / next run" must read the log.
  - E5 (`scripts/e5_venue_news_lag.py`, `#739`) consumes the collector, with name-level de-duplication.

## [cheat-sheets] CHEAT SHEETS + PLAY CARDS -- served in the app, scheduled daily; 10-14 is BETA, 10-15 the first official day `[verified 2026-10-15 00:43-00:59Z on the fleet, lanes cheat-sheets / play-cards, session 9e18a0e7]`
- **2026-11-13: section rules v2 is LIVE** `[verified 2026-11-13 19:36Z on the served page and the fleet's sheets, lane cheat-sheet-section-optimization, todo #797]`. Each sheet carries `section_rules`, and every reader (page, record, reconcile, review) re-derives a day under that day's own version, so past days keep their record. v2 adds "Sim vs the line" on every sport, with each sport's pre-launch record in its header. Value needs the sim on its side. Hot form, one-sided is retired (record label "(retired 11/13)"). Matchups admit on the same-line vs-opponent record only. The player-vs-player sections need their history to point to the side, and are on probation. Picks stay in -250..+250. When the sim projects 5%+ beyond the main line, its side is the one shown. 11-13 was the first v2 day (mixed: its morning locks were v1). The record with `sim_edge` is OWED after the 11-13 10:50 PM reconcile. Evidence: `findings_2026-11-13_cheat_sheet_section_assessment.md`.
- **2026-10-22 (verified on the served pages, deploys.md 2026-10-22 15:40Z):** a RECONCILED sheet's exported section shows ONLY what went out on its graphic, as it went out (posted copy: price, book, fair, form) -- `page_payload` `shared`; NHL 10-21 consistency 12 -> the 8 posted, 7-1. The season record carries TWO values: ALL (every featured bet) and SHARED (`shared_day`: posted bets at the posted price) with an All featured | Shared toggle -- official SHARED 26-14 +3.36u vs ALL 626-564 +15.23u at 10:40 AM CT.
- **2026-10-21 (verified, deploys.md 2026-10-22 05:0xZ):** open sheet props the recorder never held are graded from ESPN's box by the production settler (NCAAF 10-20 91 -> 128 of 147); SGP calibration (`grade_sgp_paper`) is graded nightly for every SGP sport.
- **2026-10-27 (verified on a read-only fleet snapshot, lane `sgp-pjoint-calibration`, prereg `1e7793e3`, todo `#743`):** the nightly `SGP_PAPER` calibration line WAS biased toward over-prediction, until the fix below.
  - `summarize` counts tickets with an unresolved leg, and those can lose but never win. The bias is +2.4 pts [+1.3, +3.5] pooled and +4.3 [+2.6, +6.3] in NHL.
  - Correlation-family legs carry no `player_id`. 34% of NHL sheet-row SGP legs stay pending for good: 488 of 493 pending NHL legs have no `player_id`.
  - On clean tickets, `p_joint` is NOT SHOWN miscalibrated: +1.7 pts [-3.1, +6.4] pooled, over 971 tickets / 139 games, dated <= 10-26.
  - **FIXED on the fleet** `[verified 2026-10-28 04:50Z, first nightly line; deploys.md 2026-10-27 16:16:15Z + 2026-10-28 05:08Z]`: `84967f75` (ff, no restart) plus a 15-file leg-actuals backfill to 10-16. `SGP_PAPER` calibrates on resolved parlays only (`unresolved_leg` counts the rest), and id-less NHL / NFL legs grade by name + team. NHL 22.5% vs 22.0% predicted on 853 resolved (was 19.4% vs 22.1% on 666, 150 pending); NFL 30.1% vs 32.8% on 193.

- **PICKS REFRESH EVERY 15 MIN + NFL SGP SECTION** `[verified on the fleet 2026-10-16]`: Windows task `SyndicateCheatSheetPicks` runs `build_cheat_sheets.py --picks-only` every 15 min (today + tomorrow; `.build.lock` with the full builds); the first run (3:37 PM CT) merged 15 board picks the 12:30 PM build lacked, 21.6 s; 13 runs by 6:38 PM. NFL sheets carry a `sgp` section (`syndicate/features/nfl/sgp.py`: measured copula correlations, fair odds + "worth it at" first, the book price an ASSUMED-discount estimate) and a paper ledger graded nightly after the reconcile (`grade_sgp_paper.py`); first live render = the 10-18 sheet, NOT yet observed.
- **The picks pull's board query, per run** `[verified 2026-11-18 02:40-02:56Z on the fleet, lane cheat-sheet-picks-row-refs]`: `fetch_board_cards` (picks runs and full builds) posts the full-form `/api/intelligence/query`: 12.4-14.8 MB gzip on the wire (web.log, the task's own calls 00:07-02:52Z) and ~67-69 MB for web to serialise. Main carries `row_refs` + `decode_row_refs` (`aaff7fb04`, docstring `598981f93`): 4,521,512 B on the wire and 24,516,064 B serialised, cards identical at one state. NOT on the fleet checkout (`~/Syndicate` at `3920a2d4d`, read ~02:57Z) until the next ff (todo `#833`).
- **Where:** generator `scripts/build_cheat_sheets.py` (fleet checkout, writes `<data root>/cheatsheets/<sport>/<YYYY-MM-DD>.json`); page `/cheatsheets` (blueprint `syndicate/blueprints/cheat_sheets.py`, template `syndicate/templates/cheat_sheets.html`, read per request -- a ff updates it without a reload); "Cheatsheets" is in the ONE site menu (`templates/shared/_site_nav.html`). Pick graphic `/cheatsheets/card/<sport>/<date>/<card_id>`; images `/cheatsheets/img/<key>.webp` from `<data root>/cheatsheets/.img_cache/` (the generator fetches each once; the web never fetches).
- **Rules:** a day's sheet holds that day's games (US Central) and is a RECORD -- a game a later build no longer prices keeps its last rows; `--from-quotes` rebuilds games that started before any sheet priced them from each book's last pregame quote (Shin per book, median). Regular season + postseason get sheets, preseason does not (`SEASON_PHASES`). Nothing a viewer sees is in UTC. 10-14 = Beta chip; `play_cards.OFFICIAL_START = 2026-10-15` -- earlier cards stay on the ledger, never in the record.
- **What each section claims:** Value = best price beats the no-vig fair by >= 2% (the only edge measured to hold at the close). "Hot streaks: already in the price" (consistency backtest 10-14: 5/5 streaks 2.6 pts BELOW the Shin fair over NFL+NBA+MLB). "Hot form, one-sided prices" = form + model only, no fair exists (soccer props are ~all one book, over only). A game's own sheet adds "Every prop on the board".
- **Player vs player** `[verified served 2026-10-15 02:20Z MLB / 02:33Z NHL]`: MLB batter vs the probable starter and pitcher vs the opposing roster (StatsAPI `vsPlayer`, `syndicate/features/mlb/batter_vs_pitcher.py`); NHL skater vs the opposing likely starter ("(started)" once the game is on, from the box score) and goalie vs today's opponent (api-web.nhle.com play-by-play `goalieInNetId`, `syndicate/features/nhl/skater_vs_goalie.py`). Both free and keyless, no OddsAPI; cached under `cheatsheets/.<sport>_cache/<date>/`, NHL finished games' shots for good in `cheatsheets/.nhl_pbp/`. Frozen record rows keep what their build gave them -- the 10-14 NHL saves rows predate the feature, so 10-14 shows no goalie rows.
- **Defender matchups** `[verified served 2026-10-15 03:02Z NFL; NBA module live + tests only -- no NBA sheet before 10-20]`: NBA who guarded him (stats.nba.com `leagueseasonmatchups`, today's opponent's current defenders, 3 regular seasons, `syndicate/features/nba/defender_matchups.py`); NFL PLAYS ON THE BALL -- breakups, INTs, tackles after the catch by today's active defenders, from the nflverse pbp + roster on the data root (`syndicate/features/nfl/defender_matchups.py`). NFL is NOT coverage: no free source charts who covered whom, and a TD / out-of-bounds catch credits no defender; the page says so. The generator now sets `SYNDICATE_DATA_ROOT` from `--data-root` and refuses a different one (88fce6f7).
- **Reconciled sheets** `[verified served 2026-10-15 12:31Z]`: `scripts/reconcile_cheat_sheets.py` grades each day's sheet with production's grader (`score_ranking_backtest pull`, no OddsAPI) into `<sport>/<date>.reconciled.json` beside it; the page's Pregame / Reconciled toggle shows each bet's result, units at the best price and a record per featured section. Task `SyndicateCheatSheetsReconcile` 7:45 AM + 11:50 PM CT. 10-14 graded: MLB 214/214, NHL 100/102, NCAAF 90/118, soccer 109/144. Each graded prop also shows the ACTUAL stat (a total: the combined score), read from production's own comparisons by a pass-through tap in the reconcile process -- the settlers are not edited; 10-14: 508 over/under values, 0 disagreeing with the result `[verified 2026-10-15 12:43Z]`.
- **FIRST OFFICIAL DAY GRADED** `[verified 2026-10-16 12:46Z, the 7:45 AM CT reconcile]`: 10-15 featured 62-48 +6.03u. Syndicate picks 6-2 +3.67u (8 bets); price plays 2-8 -5.90u (10 bets). The review flags nothing: every section is below the 30-bet floor or within noise. Gradeable share: MLB 99%, NHL 95%, NFL 79%, NCAAF 30% (48 of 159 props) -- the open gap. The 11:50 PM CT run settled nothing ("no file"); the 7:45 AM run is the one that grades the prior day.
- **Season record + daily review** `[verified served 2026-10-15 13:02Z]`: `/cheatsheets/record` reads `cheatsheets/record.json` (rebuilt by every reconcile: featured sections only, a bet once a day, beta apart from the official record from 10-15). The reconciled view has a recap per section and explains every unsettled bet; games carry their finals. `scripts/review_cheat_sheets.py` runs after each reconcile (health + section trends; flags need 30+ bets and |z| >= 2, proposals only) and the Claude task `cheat-sheet-review` reports it daily ~8:08 AM CT -- skill `.claude/skills/cheat-sheet-review`.
- **Labels: SYNDICATE PICK vs PRICE PLAY** `[verified on the fleet 2026-10-15 22:04:56Z, 280c8100]`: a featured pick is a SYNDICATE PICK only when the sim backs the price edge by a full point -- `cs.sim_backs_pick`: board `sim_view` not against (disagrees / contradicts / neutral), and `p_model - p_market >= 0.01`. With no probability, it is a PRICE PLAY, never a PICK. User decisions 10-15: "Split the label", then "1-point floor". The floor exists because NBA totals serve a 5%-weight sim blend from 10-20, ~0.2 pts off the market. The season record and the review split picks from price plays. On the fleet, 24 of 24 10-15 picks keep their stamped label under the floor. **PRICE PLAY UNTIL GRADED** `[verified on the fleet 2026-10-15 22:48:58Z, 8eca7258]`: `cs.UNGRADED_SIM_MARKETS = {("nhl", "spreads")}` holds NHL puckline picks at PRICE PLAY (user: "Puckline picks are price until graded"; the puckline sim went live 10-15 21:54Z). Lift an entry once `model_scorecard_simgap.json` shows that market's sim cells graded at >= 30 games.
- **Graphics brand** `[verified served 2026-10-16 16:11-17:07Z, 8de3deee / 1d76b72f / dc4b783b]`: cards and the sheet page take every colour from `syndicate/static/brand/syndicate_roi_brand.json` (`brand_kit.py`; a test fails on a colour literal in either template); card order HEADER, MATCHUP, BANNER, HERO (the athlete's cutout; a side's team star; a total's two), BET, DASHBOARD, ANALYSIS, TICKER, FOOTER. User 2026-10-16: no play NUMBER on any graphic; no 'FREE PLAY' -- a sheet-row card is a SYNDICATE PICK or a PRICE PLAY by `play_cards.row_label` (the picks' rule; never in a market where the model trails the book), and a PRICE PLAY shows no sim number; college athletes (`logo_only_sports` ncaaf, ncaab) are shown by the team logo -- served NCAAF page 0 faces of 159 rows, NFL control 163/163; the public page never names the internal board ('Layer 2' -- a test keeps it out).
- **NCAAF prop grading** `[verified 2026-10-15 13:41Z]`: a player the CFBD snapshot lacks is graded from ESPN's box (the snapshot is partial); absent from both stays unverifiable. 10-10 slate: graded +286, unverifiable 1,030 -> 744 (genuinely no stat line). Settler `population_outcomes_espn.py`, lent to this lane from `daily-accuracy-suite`.
- **Schedules (Windows Task Scheduler, the SyndicateNewsCollector pattern):** `SyndicateCheatSheets` 8:30 AM / 12:30 PM / 4:30 PM CT (WSL, nice 19, log `~/syndicate-prod/logs/cheat_sheets.log`); `SyndicatePlayCards` 9:15 AM CT (Windows py over \\wsl.localhost for the Playwright PNGs, then `grade_play_cards.py`; log `logs/play_cards.log`). FIRST SCHEDULED RUN NOT YET OBSERVED (10-15 8:30 AM).
- **Ledger + RESULT cards** `[verified 2026-10-16 17:05-17:07Z on the fleet, lane result-cards]`: `<data root>/playcards/ledger.jsonl` -- the 4 10-15 cards graded 2-2, +0.06u (Glasnow W, Texas State W, Finnie L, Caminero L), closing fair on 3 of 4. Every settled card gets `<date>/<nn>_<sport>_<id>_result.png` (WIN/LOSS stamp, final, line vs sim vs actual, the close, WHAT HAPPENED + THE VERDICT: close x result quadrant, the sim judged only on a SYNDICATE PICK, NHL ice time / MLB PA + batters-faced usage as opportunity vs efficiency) and a record in `playcards/postmortem.jsonl` (rewritten whole each grader run). Written by `grade_play_cards.py` (the 9:15 AM task).
- **Player faces (sheets + play cards)** `[verified served 2026-10-15 04:16Z MLB / 12:05Z NHL]`: rows without a face are filled from the day's league rosters (MLB StatsAPI, NHL API -- the ones player-vs-player already fetches), plus positions; accent-safe matching; a nickname matches by initial + last name only when unique. 10-14: MLB 21/21, NHL 42/42 players. Soccer stays partial (38/100): ESPN has no photo for most MLS players; their cards show the crest.
- **Known thin spots:** soccer has no fair line on its props, no DvP and no injury feed; NBA preseason is excluded by design until 10-20; the board's NHL headshots/side get the per-slate roster fix only at the next refresh-worker restart (the sheets already have it: NHL identity 47/47).

## [nhl-nfl-live-prop-actuals] LIVE NHL / NFL PROPS GET A DISPLAY-ONLY BOX-SCORE ACTUAL -- LOADED 11-09 (b2a5013e2), VERIFIED LIVE 11-10 02:52Z (served NHL 37/38, NFL 123/125, 0 priced); board-build rows LAG the box `[verified 2026-11-10 03:03Z, lane nhl-nfl-live-prop-actuals (CLOSED), todo #769]`
- **Before:** live NHL/NFL props had no Live proj. and no Actual. Served 01:31Z 11-09: NHL 0/29, NFL 0/140. `attach_live_projections_for_sport` served only mlb/wnba/soccer(+nba).
- **Now (on the fleet):**
  - NHL's live-odds-worker re-sim tick and NFL's refresh-worker re-sim tick put each live game's box on its snapshot as `livePlayerStats`.
  - `live_player_actuals.attach_live_player_actuals` writes `actual_so_far` onto live prop rows, using the settlement graders' market map and player matcher. It never writes `model_prob_over` or `live_aware`, so no edge.
  - Readable as `LIVE_PLAYER_ACTUALS_JOIN sport=nhl|nfl` (refresh-worker.log) and in `coverage.livePlayerStats` / `coverage.live_player_stats` on the two snapshots.
- **No NHL Live proj., by measurement:** the live re-sim omits `special_teams_cal`, so its per-player rest-of-game means run +4..+13% above the pregame prop sim at the P1 20:00 identity. With the cal: exact.
- **Verified live (served board 11-10 02:52Z):** NHL PHI @ VAN 37 of 38 live props carry an Actual; NFL BUF @ MIN 123 of 125. 0 carry a Live proj. or `model_edge_pct`.
  - Refusals work as designed: two Elias Petterssons on VAN (ambiguous), scratches, and NFL players with no stat yet (ESPN's box omits them).
  - Their `edge` / `ev_pct` is the quote layer's consensus price edge, which all live props carry, NBA included.
- **Not yet true: read-time freshness.** Board-build rows (`layer2_shortlist`) keep the Actual from their own build.
  - At NFL halftime, 14 of 28 lagged the box (Allen 70 vs 122 passing yards), while in-play overlay rows were 40 of 40 exact.
  - One payload can show the same player and market at two values.
  - Web refreshes NBA at read time. The NHL/NFL fix is LOADED on web 11-10 15:45:23Z (`fd05acb13`, lane `nhl-nfl-actual-read-time`): web re-reads the box at request time, Actual only. Replay: NFL two-value groups 7 of 43 -> 0. NHL read LIVE 11-11 00:20-00:40Z (3 polls):
    - 0 split groups;
    - 232 of 232 rows equal to the published block, which trails the box by up to ~100 s.
    NFL READ LIVE 11-15 18:30-19:11Z (5 polls, 7 games): 0 split groups; 2,206 of 2,206 rows equal to the published block, 130 of them board-build rows; 0 Live proj. / model edge (deploys.md 2026-11-15 19:11:28Z; todo #769 (c) done, lane closed).
- **Beside it:** the NHL live game-line name mismatch (snapshot `'Penguins'` vs board `'Pittsburgh Penguins'`) is RESOLVED: lane `nhl-live-resim-slate-root` closed 11-10 with GOAL MET.

## [layer2-live-display-other-sports] LIVE GAME-LINE ROWS THE JOIN WON'T PRICE SHOW A DISPLAY-ONLY Live proj. IN NCAAB / WNCAAB / NFL / NHL (NBA's #762 pattern) -- LOADED 11-09 (aa5f50ac5), VERIFIED on live slates; NCAAF verified 2026-11-11 `[verified 2026-11-10 02:10Z, lane live-display-other-sports, todo #771]`
- NCAAF `[verified 2026-11-12 02:45Z, lanes live-display-other-sports + ncaaf-live-segment-display, todos #771 + #785]`:
  - Full-game: 43 -> 44 of 81 served live rows with a Live proj. (the one gain is a full-game moneyline; deploys.md 2026-11-11 00:22:48Z).
  - SEGMENT rows (h1 h2 q1-q4) since `b43236e17` + `96131f985`: the NCAAF live re-sim publishes per-segment blocks (smartsim2 `quarter_log` + ESPN linescores) and `board_enrichment` builds NCAAF segment indexes with segment pricing off.
  - Shown, by the per-segment grade (`.syndicate/findings_2026-11-11_ncaaf_live_segment_grade.md`): totals h1 / h2 / q2 / q3 show the live total + P(over), q4 the live total only, q1 nothing; spreads show P(home covers) on all six (`_RAW_MARGIN_DISPLAY_SPORTS` = nba, ncaaf); moneylines stay blank.
  - Served 11-12 01:05-02:45Z: 28 of 28 rows the grade allows on the games the join matches; 0 of 48 segment rows with an edge or `live_aware` (deploys.md 2026-11-12 02:55Z). Off switch `SYNDICATE_NCAAF_LIVE_SEGMENTS=0`.
- **Mechanism:** `live_gameline_join.LIVE_DISPLAY_SPORTS` = nba, ncaab, wncaab, ncaaf, nfl, nhl. A live row the join refuses to price can still carry `live_display`; `layer2_board._live_projection_columns` maps it to `live_total` / `live_model_probability`. It never writes an edge or `live_aware`, and no code reads `live_model_probability` except the board column that writes it (`layer2_board.py:4059`).
  - Display branches: stale-quote full-game rows, full-game moneyline (the home win %, restated per side), and college half/quarter rows (`segment_display_only`). Totals are shown raw; margins only where the producer anchored them.
  - Outside NBA, a display number needs a lane as fresh as pricing would require (`_display_lane_fresh`).
  - **Blank by decision:** NFL spreads (lane margins graded FAIL, 0.4290 vs 0.150) and NHL puck lines (no margin distribution).
- **Served board, old code -> now on the same board** (deploys.md 2026-11-09 17:21:39Z, 23:09:54Z, 2026-11-10 02:10:49Z):
  - WNCAAB 6 -> 19 of 22 live game rows with a Live proj.
  - NCAAB 50 -> 244 of 260 on the evening slate (83 of the added rows are half rows).
  - NFL 9 -> 10 of 21 and NHL 1 -> 2 of 3: +1 full-game moneyline each.
- **Moneyline rows carry the join's own verdict.** The display attaches to every full-game h2h row the join touches, priced or refused. Such a row can show `live_aware` and an edge, both from `price_moneyline`, which this change leaves alone; it now also shows the live % beside them.
- **Now true (todo #791, LOADED 2026-11-12 15:25:08Z):** an NCAAF game whose ESPN team name differs from the odds feed's joins its live re-sim lane.
  - `live_gameline_join` tries the exact-name key first, then, for ncaaf only, the canonical pair from `team_aliases.chip_join_key`.
  - Served 11-13 02:40-04:20Z, Louisiana Ragin' Cajuns @ UL Monroe (alias-only): 10 of 10 / 13 of 13 / 19 of 19 rows with a Live proj. The shortlist counted `rows_joined_by_team_alias` 55-65 a read (deploys.md 2026-11-13 05:43:14Z). Was: UMass @ Toledo 11-11, 0 of 17.
  - Off switch `SYNDICATE_LIVE_GAMELINE_TEAM_ALIASES=off`.

## [layer2-live-rail-edges] LIVE RAIL CARDS SHOW OUR LIVE RE-SIM VS THE BOOK'S LIVE LINE PER MARKET; A "MODEL ≠ LINE" FLAG ONLY ON A QUOTE <= 120 s OLD AT PRICING, WORDED AS A DISAGREEMENT -- LOADED ON WEB 2026-11-11 17:28Z `[verified 2026-11-10 23:45-23:58Z (payload) + 2026-11-11 17:30Z (served page) + 2026-11-11 23:15Z-00:46Z 11-12 (evening flags, MET); lane layer2-live-rail-edges, todo #781]`
- **Why live cards had no line: display, not data.** The chip `footer` (the book line) is pregame-only. On the served board at 23:45Z, all 50 live full-game rows carried `line`, `live_total` / `live_model_probability`, `model_edge_pct` (on `live_aware` rows) and `book_age_seconds`.
- **The card** (`intelligence.html` LIVE RAIL LINES block):
  - LIVE / OURS / BOOK / AGE per full-game spread, total and moneyline.
  - OURS is the card's own live re-sim "Proj final"; BOOK is the line priced closest to even.
  - AGE is `book_age_seconds`, the grid's `age_seconds`: the clock #780 graded. Once the board is over 300 s old, AGE shows the age now, in orange.
- **The flag** (`MODEL ≠ LINE` badge, a "≠ ... model +x pts vs a 47s line" line, and the rail filter All games / Model ≠ line / Spread / Total / ML, `?live_edge=`) needs all of:
  - a `live_aware` `model_edge_pct` >= 3;
  - a quote <= 120 s old at pricing, in every market (#780 addendum: realised ~0 under 120 s; the fake edge clearly from 180-300 s);
  - an age now <= 300 s.
  - It is never called an edge, and it is a rail view that removes no board row. The join's 600 s ceiling is unchanged.
- **Served board 23:58:33Z:** 4 live games with a line; 2 flagged (RUTG o149.5 +10.0 on 47 s, GTWN o141.5 +8.0 on 52 s). RUTG o147.5 +14.2 on 153.5 s was not flagged.
- **Served page (17:30Z, after the load):** FDU @ ETAM `Total 141.6 / 139.5 / 14m`, `ML ETAM 86% / −750 / 10m`. FAMU @ KC shows the book lines with OURS blank (a `pregame_pace` block, not a re-sim). 0 flagged, with quotes 7-14 min old. The filter shows `Model ≠ line 0`.
- **Intervals (LIVE since 18:11:22Z 11-11; served page read 19:37Z, UIW @ UCD 1H/2H rows):** each interval the book still quotes gets its own row after the full game (1H / 2H / Q1-Q4 ...). OURS comes from the card's PROJ box (a half on a quarter card = Q+Q). Settled periods are skipped; `_alt` lines count as their family. College interval rows never flag (no priced edge, #763).
- **Evening slate, 2026-11-11 23:15Z-00:46Z (deploys.md 2026-11-12 00:56Z):**
  - 14 flags on the served page over 4 of 10 readings. Every one matched a qualifying row at the same line, quote age and edge; 0 false.
  - Flags go dark when refresh-worker's book-grid tick saturates. With NBA live, the NBA in-play overlay takes 94-234 s per build, so the college overlays refresh every ~5 min and their quotes pass 300 s before they are shown (todo #790).
  - A DOM reader must wait for the page's own query, which lands ~80 s after the cached embed paints.
- **Live coverage, measured 2026-11-29 (lane layer2-live-rail, read-only on the fleet; findings `.syndicate/findings_2026-11-29_layer2_live_rail.md`):** on the 11-28 slate the join priced 20,355 of 99,523 full-game live row-evaluations (20.5%); quote age over the 120 s ceiling refused 49,472 (49.7%; NBA 67.5%, NCAAF 53.3%, NCAAB 47.5%), and that ceiling stays (D1: re-seen-but-unmoved prices realise +0.038 against +0.182 claimed). Re-sim lanes were dark for WNCAAB 85.5% of live game-time, NCAAF 8.2%, NCAAB 5.7%, NBA 2.7%; 11-29's ten WNCAAB `no_margin_anchor` games had no book quote at all. The soccer lens lost 581 of 1,028 ticks to `low_headroom` (#873 on main, default off, load owed). #874 (#869 for NCAAF + WNCAAB) is tested, its window queue owed to fleet-ops.

## [board-query-cold-read] THE LAYER 2 BOARD QUERY'S COLD `board_read` IS A NEW WEB WORKER BUILDING A BOARD THE OTHER WORKER ALREADY HOLDS -- fix on main `9931a787b` DEFAULT-OFF, NOT LOADED `[verified 2026-11-19 ~12:50 PM CST from the fleet web log, read-only; lane board-read-cold-share, todo #853]`

- **The cache:** `read_combined_intelligence_response`'s cache is PER gunicorn worker, keyed on `(dates, sport, limit)`.
  - It expires on TTL (fleet web: 180 s) or on a newer in-play overlay past a 22 s floor (fleet web values, read
    11-19).
  - Nothing reads the published board's version: a new board reaches a worker only through one of those two
    expiries.
- **The overlay warmer** rebuilds only the keys this process's own requests watched in the last 600 s, and only on
  a newer overlay. It never refreshes on TTL. It starts at the process's first board call.
- **Cold reads** (board_read > 2 s):

  | window (CST) | cold | new worker's first read | TTL | overlay |
  |---|---|---|---|---|
  | 11-18 5-11 PM | 75 of 125 | 69 | 2 | 4 |
  | 11-17 5-11 PM | 198 of 370 | 151 | 24 | 23 |
  | 11-19 7 AM-1 PM | 41 of 60 | 24 | 13 | 4 |
  | 11-19 5-11 PM | 114 of 195 | 96 | 4 | 14 |

  Instrument: `scripts/rail_monitor/coldread_attrib.py`.
- **Memory:** a worker that has built the board is recycled at anon p50 980 MB, against a limit p50 634 MB (11-18
  evening, n 82, 75 hard, 13.7/h). So warming a board at worker boot would raise the recycle rate.
- **Switch:** `SYNDICATE_COMBINED_BOARD_SHARED_COPY` (absent = off) shares one worker's build through
  `/dev/shm/syndicate-combined-board-<uid>`.
  - Not on the fleet: no `WEB__` key is set (read 6:24 PM CST 11-19).
  - QUEUED as droppable CHANGE F of batch task `nfl-level-refit-load-1120` (Tue 11-24 2:15 AM CST) on the user's
    "Ride along next restart" (~6:20 PM CST 11-19); kit `/mnt/c/tmp/w1124_853/`.
  - Loading it is an env change (a drained full down/up). It is not a betting change: every reader is a web route.
  - First-evening P1-P6: `.syndicate/findings_2026-11-19_board_read_cold_share.md`.
