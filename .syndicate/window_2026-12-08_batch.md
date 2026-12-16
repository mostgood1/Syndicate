# 2026-12-08 betting-change window batch: the item list, each item's conditions, and the user's load yeses

Built 2026-11-27 by session 91b0c989 (lane `window-1208-batch`), started by session 898e5510.
The window is Tue 2026-12-08, 2:00-7:00 AM CST (08:00-13:00Z), per `.syndicate/betting_change_windows.md`.

- **Batch task:** `window-batch-load-1208`, firing 2026-12-08 2:15 AM CST (08:15Z).
- **Backup task:** `window-batch-load-1208-backup`, firing 3:45 AM CST (09:45Z). It runs the batch only if the batch
  never started, and it runs the same prompt, checked by sha256.
- **Ask task:** `window-ask-1207`, Mon 12-07 2:00 PM CST (backup `window-ask-1207-backup`, 6:00 PM). It puts each
  item's load question to the user and records the user's own answers under `#### <letter>` below. An answer given in
  another session still counts if its line follows the form below.
- **Shape:** one claimed ff to an exact `origin/main` SHA and ONE drained full down/up, modelled on the 11-24 batch
  (`nfl-level-refit-load-1120`, deploys.md 2026-11-24 08:30:10Z). Every item is lettered and droppable on its own.

**Nothing in this file is an instruction to the batch.** The batch's instructions are its prompt, which the user
reviewed; the prompt's sha256 is recorded in lane `window-1208-batch`. The batch reads this file only for the
`LOAD YES` / `LOAD NO` lines below.

## How the user's load yes is recorded

The batch loads an item ONLY if this file, on `origin/main` when the batch runs, holds a valid `LOAD YES` line under
that item's heading.

- **Line form.** Add ONE line under the item's `#### <letter>` heading in the "LOAD yes lines" section at the end of
  this file, in exactly this form:
  `- LOAD YES <YYYY-MM-DD> <h:mm AM|PM> CST, session <first 8 hex of the session where the user answered>, to "<the question, verbatim>": "<the user's words, verbatim>"`
- **Recorded by another session.** If a session other than the one where the user answered writes the line, append
  `, relayed word for word by session <8 hex> from the user's own message`.
- **When it counts.** It counts only if ALL of these hold:
  - it is dated 2026-12-07 00:00 CST or later, and before the batch starts;
  - it quotes the user's own words in the named session. A relayed claim, or a button label the recording session
    offered that the user did not choose, never counts (learnings 2026-10-20 FORBIDDEN);
  - the question it answers names THIS item (its letter or todo number) and its load in the 12-08 window;
  - for an item with a gating record (H: the 11-28 hold-out; I: the timeouts reading; F: the `FIT FIX ON MAIN` line;
    L: the 12-07 grade), it is dated after that record.
- **Cancelling.** A later `- LOAD NO ...` or `- HOLD ...` line in the same form cancels a yes.
- **Two exceptions** (STANDING load instructions; they need no 12-07 line):
  - D: it loads exactly when C loads.
  - M: it rides the batch's down/up whenever at least one betting item loads.
  - ANSWERED at install: the user answered "Yes, install it" (2026-11-27 ~4:29 PM CST, session 91b0c989) to "Install
    it as listed, or install with D and M also needing a 12-07 yes?". So D and M count on their standing words:
    D "load (b) in the next window" (11-26 ~10:12 PM CST); M "Next scheduled restart" (11-25 ~10:10 AM CST).
    A `- LOAD NO` or `- HOLD` line under `#### D` or `#### M`, dated after that answer, cancels either one.
- **Additions only.** Never edit or remove another session's line. Commit through a temp index on a freshly fetched
  `origin/main`.

## The items (load order A..M; each droppable alone unless its block says otherwise)

Every key below reads ABSENT on all three roles today, except J's and L's shadow lines. Every kit's dummy-file
self-test PASSED 2026-11-27 21:01-21:09Z, the real env file stayed byte-identical (sha16 `290f86bd5493eb45`). The
whole-batch rehearsal also PASSED: all 13 applies in this order on one dummy file, with no key twice, and the
earliest backup restored it byte for byte (`C:\tmp\w1208_batch\batch_dummy_rehearsal.sh`, output
`C:\tmp\w1208_batch\selftests_1127.out`).

### A — #850 J's narrowed checkout-HEAD hold (head rule)
- Line: `REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_HEAD_RULE=loaded`.
  - Code is `8e2149f0f`, and the fleet carries it. Absent means `any`, today's rule (`pipeline/board_build_process.py:674-678`).
  - BETTING CHANGE.
- Lane `board-split-memory-guard` (session 644b05ff); findings_2026-11-18_board_split_memory_guard.md s22-s25.
- Queue yes: "Queue it for 12-08", typed ~10 AM CST 11-27 in session 644b05ff. LOAD yes OWED.
- Condition: CHANGE J (`..._PARENT_RECYCLE_MB=1500`) still reads 1500 in refresh-worker's environ at the baseline.
  Without it, the line is inert.
- Kit: `C:\tmp\w1208_headrule\kit_env_headrule.sh` (`check | apply | restore <b> | after_up <utc>`). The load check is
  `after_up` printing `ARMED_HEAD_RULE=loaded`. Then P-HR1..P-HR4 run on the first two qualifying mornings.
- UPDATE 2026-11-28 ~10:30 AM CST (session 91b0c989): a default-off follow-up is on main as `0cc34ecd0` (records
  `254d9f74e`, lane `board-split-memory-guard`, the user's "Yes, build it" in session 644b05ff). The `loaded` rule now
  exempts `scripts/rail_monitor/`, tooling no role reads; a loaded `.py` there still holds. On 11-28 those files were
  19 of the 22 the rule would have held on (findings s26-s27).
  - Checked here: `head_change_holds` runs only when the rule reads `loaded` (`pipeline/board_build_process.py:904`),
    and A's key is absent today, so the batch's step 3 classes it (a). A's line, kit (sha16 `08f90d8cf1bc5d24`), load
    check and REQUIRED `8e2149f0f` are unchanged; the prompt needs no edit.
  - If TARGET carries `0cc34ecd0`, A loads WITH the exemption; if TARGET stops before it, A loads with the stricter
    rule. A's tests now include a guard that fails if role code names `scripts/rail_monitor` as a path; a failure
    drops A in step 2.

### B — #850 host-headroom switch
- Line: `REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_HOST_OVERDRAFT_MB=1024`; the reserve stays at its default 2048.
  - Code is `9a9a0b207`, absent = off. BETTING CHANGE.
- Same lane and session as A; findings s18, s21, s25.
- Queue yes: "Queue it too", typed ~12:15 PM CST 11-27 in session 644b05ff. LOAD yes OWED.
- A and B load in the same down/up by plan, and either loads alone.
- Kit: `C:\tmp\w1208_hosthead\kit_env_hosthead.sh` (`check | apply [n] | restore <b>`).
- Load check: refresh-worker.log since the up shows the board child's
  `BOARD_PROCESS_HOST_HEADROOM installed ... overdraft_mb=1024 reserve_mb=2048` and `host_overdraft_mb=1024
  host_reserve_mb=2048` on the switches line.
- P-H1..P-H5 follow (P-H4 / P-H5 = an OOM kill or a board child rc -9 means revert).

### C — #861 one model number per Layer 2 card
- Line: GLOBAL `SYNDICATE_LAYER2_ONE_MODEL_NUMBER=on`.
  - Code is `d25f49964`, absent = off.
  - BETTING CHANGE, classed conservatively: the evaluation ledger's `model_probability` switches basis.
- Lane `surface-consistency-oversight` (session d5aa3287); findings_2026-11-23_surface_consistency.md "QUEUED FOR THE
  12-08 WINDOW".
- Queue yes: "Queue for 12-08", ~11:25 AM CST 11-24 in session d5aa3287. LOAD yes OWED.
- Kit: `C:\tmp\w1208_onenum\kit_env_onenum.sh`.
- Reader: `py -3 C:\tmp\w1208_onenum\read_after_load.py`, run on the first board build after the up (0 MET / 1
  violated / 2 blind / 3 not loaded).

### D — #847 (b) calibrated Sim / model EV display (rides with C)
- Line: GLOBAL `SYNDICATE_CELL_CALIBRATION_DISPLAY=on`.
  - Code is `75a787964`, absent = off. NOT a betting change.
- Lane `cell-calibration-847-b-load`; findings_2026-11-18_cell_calibration.md s6.
- Standing yes: "load (b) in the next window", typed ~10:12 PM CST 11-26 in session 77184c63.
- Coupled: "Hold (b) with it", ~10:19 AM CST 11-27. D loads ONLY if C loads, and drops if C drops.
- Kit: `C:\tmp\w1208_cellcal_b\kit_env_b.sh`.
- Reader: `py -3 C:\tmp\w1208_cellcal_b\read_after_load_b.py`, on the first board build.
- Needs a non-expired `reports/model_scorecard/model_cell_calibration.json` (72 h expiry; the kit prints `table_mtime`).

### E — #847 (c) rank/stake below the 0.5 floor
- Line: GLOBAL `SYNDICATE_CELL_CALIBRATION_RANK_STAKE=on`. BETTING CHANGE.
  - Code `75a787964`, plus the fixes `a15d94bbc` + `d381a806a` (on main, NOT yet on the fleet). The batch's ff must
    reach `d381a806a`.
- Queue yes: "Queue both", ~10:19 AM CST 11-27 in session e32fef1a. LOAD yes OWED.
- Kit: `C:\tmp\w1208_cellcal_cd\kit_env_cd.sh apply c`.
- Reader, on the first board build: `py -3 C:\tmp\w1208_cellcal_cd\read_after_load_cd.py --use c --fixes yes
  --ncaaf-835 <on if H loaded else off> --d-loaded <yes if F loaded else no>`.

### F — #847 (d) per-cell live probability
- Line: GLOBAL `SYNDICATE_CELL_CALIBRATION_LIVE_PROB=on`. BETTING CHANGE.
  - Code is `8acee817d` + `a15d94bbc` + `d381a806a`.
- Same queue yes as E. The user then said "Yes, both" (~2:25 PM CST 11-27, relayed by session e32fef1a), so (d) loads
  12-08 ONLY IF the FIT FIX (findings s8.3 option (i), lane `cell-calibration-847d-fit-fix`) is on main and tested by
  then. Otherwise it waits for 12-22.
- **Mechanical condition.** Lane `cell-calibration-847d-fit-fix` on `origin/main` carries a dated line beginning
  `FIT FIX ON MAIN <sha>` that names its test files. The batch checks that `<sha>` is an ancestor of `origin/main`, and
  runs those test files at Idle priority in its worktree, all passing. Today the fit fix is uncommitted.
- OPEN, the user's call at the load yes: the #835 skip covers NCAAF live TOTALS only. (d) still moves
  `ncaaf|spreads|full|live` on top of H's damping and I's end game, if they load too.
- Kit: `kit_env_cd.sh apply d`.
- Reader, DURING the first live slate (it reads the book grids):
  `read_after_load_cd.py --use d --fixes yes --ncaaf-835 <on|off>`.
- Live money: in-play live orders come from the Kalshi in-game module and do not size through `portfolio_commit`. So
  today (d) reaches rank, paper and decision records, not live in-play money.
- UPDATE 2026-11-27 ~4:50 PM CST (session 91b0c989): the fit fix is ON MAIN.
  - Commits `86fd3e943` + `d3ec5b72e`, pushed 4:37 PM CST on the user's "Yes, push it" (relayed by session 898e5510).
    Both read as ancestors of `origin/main` `071dbf20a`. New test file: `tests/test_cell_calibration_847d_fit.py`.
  - The batch's F condition is still NOT met: lane `cell-calibration-847d-fit-fix` has no `FIT FIX ON MAIN <sha>` line
    yet. Its owner, session 77184c63, was sent the line's form ~4:40 PM CST.
  - The ff must reach `d3ec5b72e` or later; any TIP from now on does.
  - The reader now requires `--fit-fix yes` (sha16 `e2c5f370e16d1d27`). The installed prompt passes it.
  - Read-only fact (session 898e5510): `SYNDICATE_PRICING_CALIBRATION` is on in all three roles, but the only pricing
    profile is mlb_source's (2026-10-12). So the pricing seam recalibrates no in-season (d) cell.
- UPDATE 2026-11-27 ~5:00 PM CST (session 91b0c989): F's mechanical condition is now MET on `origin/main`.
  - Lane `cell-calibration-847d-fit-fix` has a line beginning `FIT FIX ON MAIN d3ec5b72ed4fb6bbe5c17983fce2a7f06685d2c1`
    (dated 4:45 PM CST, session 77184c63, ledger `eb40bb5f9`). `d3ec5b72e` reads as an ancestor of `origin/main`.
  - Its seven test files are all on main, and the batch reruns them at Idle: `test_cell_calibration_847d_fit`,
    `test_daily_optimizer`, `test_model_scorecard`, `test_opportunity_population_ledger`,
    `test_live_totals_width_fit_source`, `test_layer2_board`, `test_live_gameline_join`. There are no reader_args.
  - F still needs the user's own LOAD YES under `#### F`, dated 12-07 or later.

### G — #863 NBA pregame reuse age limit
- Line: GLOBAL `SYNDICATE_NBA_PREGAME_REUSE_MAX_AGE_SECONDS=4500`. BETTING CHANGE.
  - Code is `f69f7b6c8` + `cc516f4b0`, absent = off. Both workers' odds sweeps run the NBA step.
- Lane `surface-consistency-oversight` (session d5aa3287).
- Queue yes: "Age limit, off", 11-27 in session d5aa3287. The ledger has ~11 AM and ~1 PM CST. LOAD yes OWED.
- Kit: `C:\tmp\w1208_nba863\kit_env_nba863.sh`.
- Reader: `py -3 C:\tmp\w1208_nba863\read_after_load.py <day>`, on an NBA game day before the first tip and >= 110 min
  after a scheduled pull. It is OWED after the load, not read at it. Cost: about +75k OddsAPI credits a month, an
  upper bound.

### H — NCAAF live totals pair, #835 + #852 (three lines, always together)
- **STANDING LOAD YES 2026-12-02 ~8:10 AM CST: H no longer needs a 12-07 LOAD YES line.** In session 91b0c989's chat,
  after being told "H still needs your yes in the 12-07 ask session", the user typed "use H then archive this session".
  H is now a standing item like D, M and N. It loads as #835 ALONE (the two lines below), and only if its gate and every
  other condition in the batch still hold. A `- LOAD NO` or `- HOLD` line under `#### H` dated after 2026-12-02 8:10 AM
  CST cancels it. The 12-07 ask no longer asks H; it briefs H and the user can hold it there.
- **CHANGED 2026-11-30 ~12:25 PM CST: H is #835 ALONE, two lines. The text below is the 11-27 pair, kept as history.**
  The user clicked "Yes, #835 alone" (11:49 AM CST 11-30, session 617b553b, the football owner) to "Load #835 alone in
  the 12-08 NCAAF window?". Session 91b0c989 read it in that session's transcript. It is NOT a load yes.
  - Lines: GLOBAL `SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION=on` and `SYNDICATE_LIVE_TOTALS_PROB_SCALE_NCAAF=1`. REQUIRED
    `f29c53e91`, `56e132d40`. Todo #835; lanes `football-owner` and `ncaaf-margin-aware-endgame`.
  - Kit `C:\tmp\w1208_ncaaf835\kit_env_ncaaf835.sh` (sha16 `8c7fb9a117e9f6c0`), exactly `apply 835`. It refuses if
    any of the eight NCAAF live keys is present. The pair kit is no longer used.
  - Gate: #835's items 1 and 2 PASS on 11-28 (met: items 1-4 PASS). #852 is out: its own mechanism failed on both
    hold-out slates, and all three of its expectations on 11-28.
  - A LOAD YES must answer the #835-alone question. The 12-07 ask now puts that question.
  - Owed at Army-Navy 12-12 (lane `football-owner`): `total_calibration.anchored > 0`, and no
    `NCAAF_LIVE_BLOWOUT_DAMPING on` line.
- Lines, GLOBAL:
  - `SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION=on` and `SYNDICATE_LIVE_TOTALS_PROB_SCALE_NCAAF=1` (#835, `f29c53e91`,
    `56e132d40`);
  - `SYNDICATE_NCAAF_LIVE_BLOWOUT_DAMPING=on` (#852, `44184da1e`).
  - BETTING CHANGE.
- Keep #835's key GLOBAL: (c)/(d)'s NCAAF-totals skip (`cell_calibration.py` `ncaaf_live_total_owned_by_835`) reads
  it in whichever role runs them.
- Lanes `ncaaf-live-total-dispersion` and `ncaaf-live-endgame-surplus` (session 617b553b).
- Queue yes: "Queue for 12-08 (Recommended)", ~9:40 AM CST 11-20 in session 617b553b. LOAD yes OWED in session
  617b553b's chat.
- **Condition:** the 11-28 hold-out read by task `engine-ncaaf-checks-1130` (Mon 11-30) must be recorded. That means:
  - a `## Hold-out check, 2026-11-28 slate` section in both `.syndicate/findings_2026-11-19_ncaaf_live_total_dispersion.md`
    and `.syndicate/findings_2026-11-19_ncaaf_live_endgame_surplus.md`;
  - #835 items 1 AND 2 read PASS there. Its own no-go rule: items 1 or 2 FAIL on 11-21 or 11-28 means #835 does not go;
  - #852's section reads `CHECK VALID`.
- On 11-21 it was mixed: #835 items 1-4 PASS and item 5 FAIL on one bucket; #852 failed its 17+ mean F-c. The user
  weighs that at the yes.
- Kit: `C:\tmp\w1208_ncaaf\kit_env_ncaaf.sh apply pair`.
- No NCAAF game falls between 12-08 and Army-Navy 12-12. So at the load only the env is read. The refresh-worker line
  `NCAAF_LIVE_BLOWOUT_DAMPING on strength=1.0 lead_threshold=17.0 lead_span=14.0` (21.0 / 7.0 with I) and the tick's
  `total_calibration.anchored > 0` are OWED at the next live NCAAF game.

### I — #859 margin-aware end game (only on top of H)
- **DROPPED 2026-11-30 ~12:25 PM CST: I is never IN. The text below is kept as history.** It went with the user's
  "Yes, #835 alone" (under H above): #859 rode only on the #835 + #852 pair, and its timeouts fix was never built. Todo
  #859 records it dequeued (`4e4db5fb7`). The 12-07 ask does not put I, and nothing is recorded under `#### I`.
- Lines, GLOBAL: `SYNDICATE_NCAAF_LIVE_BLOWOUT_DAMPING_THRESHOLD=21`, `SYNDICATE_NCAAF_LIVE_BLOWOUT_DAMPING_SPAN=7`,
  `SYNDICATE_NCAAF_LIVE_ENDGAME=on`.
  - Code is `b2ff241ae`. BETTING CHANGE.
- Lane `ncaaf-margin-aware-endgame` (session 617b553b).
- Queue yes: "queue the end-game load set for the 12-08 window", ~6:10 PM CST 11-21. LOAD yes OWED, separately from H.
- **Conditions:**
  - H loads in this batch. The kit refuses the end game without the pair.
  - The real-timeouts hold-out is MET 11-21.
  - A dated ledger reading in lane `ncaaf-margin-aware-endgame` or todo #859 shows a live NCAAF scoreboard row carrying
    `homeTimeouts`/`awayTimeouts`. It is NOT recorded today.
- Kit: `kit_env_ncaaf.sh apply endgame`.
- OWED at the next live game: `NCAAF_LIVE_ENDGAME on concede_deficit=25 ...` and live lanes with
  `endgame.timeouts_fed=true`.
- UPDATE 2026-11-28 (session 91b0c989): the timeouts reading is RECORDED, so I's third condition is met as written.
  - Todo #859 carries `TIMEOUTS READING 2026-11-27 10:08 PM CST: 1227 of 1227 live NCAAF reads carry
    homeTimeouts/awayTimeouts as ints 0..3` (7 games), ledger `bbcb51d21`, by session 309b272a. Details:
    `.syndicate/findings_2026-11-27_ncaaf_live_timeouts_reading.md`. The fleet's own 296 live `/ncaaf/api/cards` rows
    carry both keys too.
  - **DEFECT, read before the yes.** ESPN's college scoreboard does NOT reset timeouts at halftime. It shows 3 minus
    every timeout used in the game, floored at 0; college rules give each team a fresh 3 for the second half.
    - At the break, in 3 of 3 games watched, the halftime value carried into the second half.
    - Against ESPN play-by-play (6 games, 1164 reads): the carry-over reading has 0 mismatches, the per-half reading
      has 403.
    - In Q4, 541 of 606 team counts read low; in 170 a team showed 0 while it still had timeouts.
  - Why it bites: `ncaaf/live_resim.py:1004-1007` passes the feed's values in every period, with no halftime check.
    smartsim2 reads them only under `end_of_half_clock` (`smartsim2/game_simulator.py:175`), which
    `SYNDICATE_NCAAF_LIVE_ENDGAME=on` turns on. So loaded as built, I runs the second half on too few timeouts. The
    11-21 hold-out never tested this input; whether its CFBD timeouts also carry over is unchecked.
  - A fix to the second-half value changes nothing while the end-game key is absent, so it can land on main before
    12-08 without being a betting change. The installed prompt requires only `b2ff241ae` for I, NOT a fix: a 12-07
    yes would load I as built unless the prompt is edited. Load as built, wait for a fix, or move to 12-22 is the
    user's call.
- **ANSWERED 2026-11-28 ~9:58 AM CST:** the user answered "Fix it first" (session 91b0c989) to "Item I's
  second-half timeouts read low. Fix it before 12-08, or move I to 12-22?".
  - The task prompt now DROPS I unless todo `#859` on `origin/main` carries a dated `TIMEOUTS FIX ON MAIN <sha>` line
    that names its tests, with `<sha>` an ancestor of `origin/main` and those tests passing in the batch's step 2.
  - A 12-07 LOAD YES for I must be dated after that line. Without the fix, I waits for 12-22, and H still loads at
    17 / 14.
  - The fix is being built by session 309b272a, the session that took the timeouts reading, briefed ~10:00 AM CST
    11-28. `live_resim.py` is held by lane `live-player-exit-gate`, so its loan goes to the user with the push question.
  - The new prompt hashes are in lane `window-1208-batch`.
- NOT in the batch: `SYNDICATE_NCAAF_LIVE_MARGIN_ANCHOR` (`cf12ae61f`). The user has made no load decision and it has
  no kit line.

### J — Polymarket stale cancel, shadow -> on
- Line: `LIVE_ODDS_WORKER__SYNDICATE_POLYMARKET_STALE_CANCEL=on`, promoted IN PLACE from the 11-24 shadow line.
  - Code is `7bc613347`. BETTING CHANGE (a live venue write).
- Lane `polymarket-stale-cancel` (session 69d80317); findings_2026-11-21_polymarket_stale_cancel.md.
- Queue yes: "yes, add the Polymarket stale cancel to the 12-08 queue" (11-21, relayed by the fleet-watcher). LOAD yes
  OWED, typed in session 69d80317's chat.
- **Read before the yes:**
  - The +3 d shadow reading (11-27) was quiet: 0 WOULD_CANCEL, and 0 of 26 orders untouched >= 15 min.
  - So S2 (the client id and slug we send match the venue's) and S3 (no would-cancel order later fills) are UNTESTED,
    with 0 samples.
  - The first live cancel is the probe.
- Kill rules after the load: P1-P5 (the first `CANCEL_STALE` must return `CANCEL_SENT`, and the order must read
  cancelled within 2 passes; any exception to taker / >= 900 s / drift >= 0.01 means kill).
- Kit: `C:\tmp\w1208_pmstale\kit_env_pmstale.sh apply on`. Revert: remove that one line (absent = off), then a
  drained down/up.

### K — #845 soccer Understat-outage splice
- Line: GLOBAL `SYNDICATE_SOCCER_UNDERSTAT_SPLICE=1`.
  - Code is `1ef73b910`, absent = off. BETTING CHANGE (every big-5 rating).
- Owner: todo #845; lane `understat-fetch-failures` CLOSED 11-18.
- Queue yes: "queue the splice for the 12-08 window", 11-18 4:57 PM CST. LOAD yes OWED. Show the user the real-gap
  result first: on 69 outage matches at one round the splice is WORSE than frozen, +0.0084 [+0.0015, +0.0185]; the
  1,818-match backtest favours it at 4+ rounds.
- The SA-arm re-read through the 12-05/06 weekend is owed, and no task holds it.
  - UPDATE 2026-11-29 12:58 PM CST: now held by tasks `understat-845-reread-1207` (Mon 12-07 10:45 AM CST) and `understat-845-reread-1207-late` (12:40 PM, only if the first is not COMPLETE), on the user's "Yes, schedule it" (session e32fef1a) to "Schedule the #845 SA re-read for Mon 12-07 morning, before the 2 PM ask?". Each records a `RE-READ 2026-12-07` line under todo `#845` before the 2 PM ask. Before 2 PM it may be PARTIAL: E0/SP1/I1 updated only at 5:53 PM CST on 11-23.
  - UPDATE 2026-11-29 1:29 PM CST: an evening run, task `understat-845-reread-1207-eve`, was added at 6:15 PM CST (retry 7:15 PM if still PARTIAL), on the user's "Yes, add the 6:15 PM run" (session e32fef1a). It records after football-data's evening update and reports K's `#### K` line; a `- LOAD NO` or `- HOLD` line before 2:15 AM cancels a yes. It never writes one.
- **Condition:** `bash /mnt/c/tmp/w1208_batch/understat_status.sh` reads `understat_state=down` when the batch runs.
  2026-11-27 21:07Z: `down` since 2026-11-18T19:22:04Z, `last_ok_at=None`.
- Kit: `C:\tmp\w1208_batch\kit_env_845.sh`, built 11-27 by this lane; self-test 13/13 PASS.
- Load check: `SOCCER_UNDERSTAT_SPLICE league=<big5> ... spliced_matches=N` with N > 0 in a worker log, at the next
  soccer artifact build. OWED if no build runs in the window.
- **K variant K-xg (added 2026-12-07; install approved by the user's own "Yes install it", 05:24Z):** right after K,
  APPEND GLOBAL `SYNDICATE_SOCCER_UNDERSTAT_SPLICE_XG=shots` (shots-based xG; soccer owner, PR #185) ONLY if PR #185 is
  merged and in TARGET; otherwise K loads as-is (goals). Rides on K's LOAD YES; registered once with K. Evidence: 117
  matches since the outage, shots beat goals on 1X2 log-loss, CI [-0.0071, -0.0006]. Kit
  `w1208_splicexg/kit_env_splicexg.sh apply` (sha16 `a0856646df07dbae`). Load check: the K log line carries
  `xg_mode=shots`. Revert: remove the K-xg line (back to goals).

### L — #856 hold-value exits, shadow -> on
- Line: `LIVE_ODDS_WORKER__SYNDICATE_EXIT_HOLD_VALUE=on`, promoted IN PLACE from the 11-24 shadow line.
  - Code is `ace2020d3`. BETTING CHANGE.
- Lane `hold-value-exits` (owner session ffd41dea, archived); findings_2026-11-20_hold_value_exits.md.
- No queue yes for `on` exists. It is a candidate that loads only on BOTH of:
  - a SUPPORT verdict from the pre-registered 12-07 grade (task `hold-value-shadow-grade-1207`, 12:30 PM CST; backup
    4:30 PM). The batch requires lane `hold-value-exits` to carry a `12-07 GRADE [...]: SUPPORT (STRONG)` or
    `SUPPORT (WEAK: CI spans 0)` line;
  - a LOAD YES here.
- Kit: `C:\tmp\w1208_batch\kit_env_856on.sh`, built 11-27 by this lane. It promotes in place, never appends, and
  refuses anything else (rc 5). Self-test 15/15 PASS.
- Load check: the first `EXIT_TICK status=ok` after the up carries `hold_value={'mode': 'on'`, and 0 `EXIT_TICK_FAILED`.
- P1-P6 (findings s5) are read over 12-08..12-21.
- Revert: edit that one line back to `=shadow`, then a drained down/up. Never restore L's own backup after later
  kits applied: it lacks M's line.

### M — #857 web recycle limit (NOT a betting change)
- Line: `WEB__SYNDICATE_WEB_WORKER_ANON_LIMIT_MB=1500` (absent = 650, `gunicorn.conf.py:114`).
- Lane `web-recycle-anon-limit`.
- Standing yes: "Yes, after #853" (11-20), then "Next scheduled restart" (~10:10 AM CST 11-25, rail monitor's chat).
  It rides the first drained full down/up, and none has happened since 11-25. The 11-26 17:10Z reboot was not drained
  and carried no key.
- Kit: `C:\tmp\w857\kit_env_857.sh`. Load check: `kit_after_up_857.sh <up utc>`. P1-P9 are read the first evening,
  5-11 PM CST.
- **LOADED 2026-11-29 08:23:28Z (2:23 AM CST), outside this batch**, by lane `web-anon-limit-load-1129` (a drained
  full down/up; deploys.md entry of that instant). Read ~4:35 PM CST 11-29: `kit_env_857.sh check` reads
  `lines_any_anonlimit_key=1`, and web's env carries 1500. So the batch should drop M as already loaded.

### N — #865 soccer live lane-age ceiling, SHADOW only (NOT a betting change)
- **Added 2026-11-27 ~6:50 PM CST, after install.** The load order is now A..N. The task prompt was edited; its new
  hash is in lane `window-1208-batch`.
- Line: GLOBAL `SYNDICATE_LIVE_GAMELINE_SOCCER_LANE_AGE=shadow`.
  - Code is `fabdd54f7`, absent = off = today. Shadow stamps the soccer lens time on each live lane and counts what a
    600 s ceiling would refuse (`lane_age_would_refuse` on `LIVE_GAMELINE_JOIN`). It refuses nothing.
  - `on` refuses stale soccer lanes, is a BETTING CHANGE, and is NOT approved. The code reads any other set value as
    `on`, so the batch runs the kit exactly as `apply shadow`.
- Lane `soccer-live-lane-age-ceiling` (rail monitor, session d58574cb); todo #865.
- Add yes: the user answered "yes, add #865 to the batch as shadow" (~6:10 PM CST 11-27, session 86352bc9, the
  fleet-watcher) to "#865 soccer age limit: add it to the 12-08 batch as 'on' or 'shadow', or leave it out?". Session
  91b0c989 read those words in that session's transcript as the user's own message. It adds N; it is NOT a load yes.
- LOAD yes OWED: a 12-07 LOAD YES under `#### N`, as for the betting items. Whether N should instead ride on standing
  words, as D and M do, was put to the user 11-27 in session 91b0c989. Until a recorded answer changes the task, N
  needs the 12-07 line.
- **ANSWERED 2026-11-27 ~8:35 PM CST:** the user answered "Ride like M" (session 91b0c989) to "How should item N
  (#865, shadow) get its load yes?". So N is STANDING, like M, and the 12-07 line above is NOT needed. A `- LOAD NO` or
  `- HOLD` line under `#### N`, dated after 2026-11-27 8:35 PM CST, cancels it. N still rides only on a betting item's
  down/up, in shadow only.
- Not a betting change, checked by session 91b0c989 in the code on `origin/main`:
  - in the join's row loop, the soccer lane verdict refuses a row only when the mode is `on`;
  - otherwise the stamped time is read only by the shadow tally, the display-only block, `quote_behind_score_verdict`
    (ncaab/wncaab only), the ledger record (not one of `_moved`'s dedupe fields) and `engine_experts` (paper-only);
  - so it gets no register row.
- Rides only on a betting item's down/up, like M, and never causes one.
- Kit: `C:\tmp\w1208_soccer_lane_age\kit_env_soccer_lane_age.sh` (sha16 `eb2a77214f756828`), built by the rail
  monitor. Self-test PASS 11-27: the real env was untouched, and the key reads ABSENT on all three roles. The
  whole-batch rehearsal A..N also PASSED (`C:\tmp\w1208_batch\batch_dummy_rehearsal_a_to_n.sh`, output
  `rehearsal_a_to_n_1127.out`).
- Load check: `kit_after_up_soccer_lane_age.sh <up utc>` (sha16 `21189172f32096cd`). Soccer join lines with a match in
  play carry a numeric `lane_age_max`, and shadow refuses none. With no soccer in play in the window, it is OWED at
  the first match.
- Revert: remove the one line (absent = off), then a drained down/up.

### O — #869 NCAAB prior-date live pricing (a BETTING change)
- **Added 2026-11-28 ~6:40 PM CST, after install.** The load order is now A..O. Both batch prompts and both 12-07 ask
  prompts were edited; their new hashes are in lane `window-1208-batch`.
- Add yes: the user answered "Yes, add it as O" (~6:33 PM CST 11-28, session 91b0c989) to "Add #869 (NCAAB prior-date
  live pricing) to the 12-08 batch as item O?". The rail monitor (session d58574cb) asked for it. It adds O; it is NOT
  a load yes.
- LOAD yes OWED: a 12-07 LOAD YES under `#### O`, as for A-L. O has no gating record.
- Line: GLOBAL `SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS=ncaab`. Code `561f34aad` on main; absent = off = today.
  - One key drives two parts, which must load together, so the line is never role-scoped:
    - refresh-worker's book-grid tick keeps pricing the previous date while its quote file takes fresh quotes, for up
      to 6 h after midnight CT;
    - NCAAB's quote writer files each quote under its Central tip day.
  - Part 2 is the "NCAAB Central-day quote shard" candidate listed under "Not in the batch" below.
- Lane `ncaab-prior-date-live-pricing` (rail monitor, session d58574cb); todo #869. The user chose "Both parts" (11-28
  ~10:20 AM CST).
- What it fixes, measured 11-28: after the 11-27 -> 11-28 roll, the 11-27 file took 403-430 quote rows per 10 min
  from the in-play pull, and none were priced. Today's builds priced only the sweep copies: overlay 0-5 cards, against
  17-31 before midnight.
- Kit: `C:\tmp\w1208_prior_live\kit_env_prior_live.sh` (sha16 `d6cac41abe54d7f1`), built by the rail monitor.
  - Self-test PASS 11-28 1:56 PM CST: apply idempotent, restore byte for byte, the real env untouched. The key reads
    ABSENT on all three roles.
  - The whole-batch rehearsal A..O PASSED 11-28 6:36 PM CST (`C:\tmp\w1208_batch\batch_dummy_rehearsal_a_to_o.sh`,
    output `rehearsal_a_to_o_1128.out`): 15 applies on one dummy file, no key twice, O one GLOBAL `=ncaab` line, the
    earliest backup restored it byte for byte, and the real env stayed untouched (sha16 `290f86bd5493eb45`).
- Tests: `tests/test_prior_date_live_pricing.py`.
- Load check: the env reading at the load, plus any `QUOTE_SHARD_TIP_DAY league=ncaab` line since the up. The full
  reading is OWED on the first night with an NCAAB game still live after midnight CT: `kit_after_up_prior_live.sh <D>`
  (sha16 `480e99aaab4b8f8f`).
- Revert: remove the one line (absent = off), then a drained down/up.
- Register: a betting change; `--loaded-at` is the later of the two workers' starts.
- **WIDENED 2026-11-29 ~5:10 PM CST by #874** (lane `layer2-live-rail`, todo #874): the value is now
  `ncaab,ncaaf,wncaab`. The user chose "Queue it in item O (Recommended)" (2:36 PM CST 11-29, an AskUserQuestion
  answer in session f5ac7c0d) to "#874 extends #869's after-midnight live pricing from NCAAB to NCAAF and WNCAAB (a
  value change: ncaab -> ncaab,ncaaf,wncaab; tested, no code). It is a betting change. Queue it into the 12-08 window
  by widening item O's value?". Session 91b0c989 read it in that session's transcript. It is NOT a load yes.
  - No new code: `561f34aad` already reads a comma list (the book-grid tick) and takes `--league wncaab` (the quote
    writer). #874's tests are `tests/test_prior_date_live_pricing_sports.py` (`d4fc4b0ae`). NCAAF files by kickoff
    day already, so it prints no `QUOTE_SHARD_TIP_DAY` line.
  - Kit, replacing the one above: `C:\tmp\livrail\w1208_o874\kit_env_prior_live_874.sh` (sha16 `e7520ef9d5fdc4d8`),
    self-test PASS 20:39Z 11-29. Reader: `kit_after_up_prior_live_874.sh <D>` (sha16 `382473388462001e`), per sport.
  - The 12-07 question now names `=ncaab,ncaaf,wncaab`. A LOAD YES must answer that question.

### P — #875 NHL live intermission resume + 60 s re-sim budget (a BETTING change)
- **Added 2026-11-29 ~4:50 PM CST, after install.** The load order is now A..P. Both batch prompts and both 12-07 ask
  prompts were edited; their new hashes are in lane `window-1208-batch`.
- Add yes: the user answered "Yes, add it" (2:36 PM CST 11-29, session db579b68, the NHL owner) to "Add the NHL fix
  (both switches, 60 s budget) to the 12-08 window batch?". Then "Yes, unarchive it" (4:32 PM CST, same session) to
  "Unarchive the 12-08 batch's session so it can add the NHL fix as item P?". Session 91b0c989 read both in that
  session's transcript as the user's own messages. They add P; they are NOT a load yes.
- LOAD yes OWED: a 12-07 LOAD YES under `#### P`, as for A-L. P has no gating record.
- Lines, role live-odds-worker (the only role that runs the live-lens loop, the only caller of the NHL lens builder):
  - `LIVE_ODDS_WORKER__SYNDICATE_NHL_LIVE_INTERMISSION_RESUME=on`: re-sim P1/P2 intermissions as the next period at
    20:00, instead of refusing them;
  - `LIVE_ODDS_WORKER__SYNDICATE_NHL_LIVE_RESIM_BUDGET_SECONDS=60`: the per-tick budget (absent 25 s; capped at 120 in
    code).
  - Code `502e10567` on main, already in the fleet checkout; absent = byte-identical to before.
- Lane `nhl-live-lane-flicker` (owner lane `nhl-owner`); todo #875; findings
  `.syndicate/findings_2026-11-29_nhl_live_lane_flicker.md`.
- What it fixes, measured 11-13..11-28 (17,705.8 live NHL game-minutes): a model on 71.9%; refused in intermission
  19.4%; out of budget 8.3%. NHL was 5 of 43 live bets since 11-24.
- Kit: `C:\tmp\w1208_nhl875\kit_env_nhl875.sh` (sha16 `0871a38c2dd7812b`), built by the NHL owner.
  - Self-test PASS 11-29 20:38:41Z: apply idempotent, restore byte for byte, CONFLICT (rc 5) writes nothing, the real
    env untouched. Both keys read ABSENT on all three roles.
  - The whole-batch rehearsal A..P PASSED 11-29 4:40 PM CST (`C:\tmp\w1208_batch\batch_dummy_rehearsal_a_to_p.sh`,
    output `rehearsal_a_to_p_1129.out`): 16 applies on one dummy file, no key twice, P exactly its two
    `LIVE_ODDS_WORKER__` lines, the earliest backup restored it byte for byte, and the real env stayed untouched
    (sha16 `86f2e8bde789597d`).
- Tests: `tests/test_nhl_live_intermission_resume.py` and `tests/test_nhl_live_lane_coverage.py`.
- Load check, right after the up: `C:\tmp\w1208_batch\nhl875_lens_check.py <up UTC>` (sha16 `b959bd0bead49699`), one
  read-only redis GET of the NHL lens snapshot. MET = `P_LOADED_MET` (`budgetSeconds` 60.0 and
  `coverage.intermissionResume` present, written after the up). Read 11-29 ~4:40 PM CST: `P_NOT_LOADED` (25.0, no
  tally), the expected baseline.
- Owed (the NHL owner): the pre-registered prediction (findings s5) on the first slate with at least 7 NHL games:
  `scripts/nhl_live_lane_coverage.py --date <slate>`. With a model >= 90%; falsified below 85% or above 2%
  `in_intermission`; a live-lens cycle p50 above 125 s is a cost failure.
- Revert: remove its two lines (absent = today), then a drained down/up.
- Register: a betting change; `--loaded-at` is live-odds-worker's start.

### Q — #870 WNCAAB in-play margin anchor (a BETTING change)
- **Added 2026-11-29 ~5:10 PM CST, after install.** The load order is now A..Q. Both batch prompts and both 12-07 ask
  prompts were edited; their new hashes are in lane `window-1208-batch`.
- Add yes: the user typed "Queue the in-play anchor for 12-08" (2:51 PM CST 11-29, session d58574cb, the rail monitor),
  after that session asked "Queue the WNCAAB in-play anchor for the 12-08 window?" (12:45 PM CST). Session 91b0c989
  read both in that session's transcript. It adds Q; it is NOT a load yes.
- LOAD yes OWED: a 12-07 LOAD YES under `#### Q`, as for A-L. Q has no gating record.
- Line: GLOBAL `SYNDICATE_COLLEGE_LIVE_INPLAY_ANCHOR_LEAGUES=wncaab`. Code `acef50ed9` on main, already on the fleet
  checkout; absent = off = today.
  - A WNCAAB game with no pregame close (`no_margin_anchor`) is anchored on the median of its first three in-play
    full-game spreads, backed out with the score and clock at each quote, used only when all three came with at least
    75% of regulation left. A close always wins.
  - Its only reader is the college live re-sim (`ncaab/live_resim.py`), which runs on live-odds-worker. GLOBAL so the
    switch follows that loop if it moves role.
- Lane `wncaab-inplay-anchor-build` (owner lane `layer2-rail-monitor`); todo #870; findings
  `.syndicate/findings_2026-11-29_wncaab_inplay_anchor_build.md`.
- Measured there (the rail monitor's reading, not re-run here): on 11-21..11-27, 79 of 85 close games anchored at a
  median 0.81 points from the close (raw sim 2.46), and 11 of 20 no-close games anchored. About 1.6 anchored games a
  day.
- Kit: `C:\tmp\w1208_inplay_anchor\kit_env_inplay_anchor.sh` (sha16 `498084f257303589`), built by the rail monitor.
  Self-test PASS 2:54 PM CST 11-29: apply idempotent, restore byte for byte, the real env untouched. The key reads
  ABSENT on all three roles.
- The whole-batch rehearsal A..Q PASSED 11-29 5:01 PM CST (`C:\tmp\w1208_batch\batch_dummy_rehearsal_a_to_q.sh`,
  output `rehearsal_a_to_q_1129.out`): 17 applies on one dummy file (O with #874's kit), no key twice, O one GLOBAL
  `=ncaab,ncaaf,wncaab` line, Q one GLOBAL `=wncaab` line, the 11-30 #873 line untouched, the earliest backup restored
  it byte for byte, and the real env stayed untouched (sha16 `86f2e8bde789597d`).
- Tests: `tests/test_college_live_inplay_anchor.py`.
- Load check: the env reading at the load, plus one `kit_after_up_inplay_anchor.sh <up UTC>` read (sha16
  `188b719568af82c9`): `MET`, `NO_POPULATION` (owed again), or `NOT_REACHED` (owed if no WNCAAB tick ran since the up;
  a DEFECT on a snapshot written after the up). Its dry run 2:56 PM CST 11-29 read `NOT_REACHED`, as it should before a
  load.
- Revert: remove the one line (absent = off), then a drained down/up.
- Register: a betting change; `--loaded-at` is live-odds-worker's start.

### R — NBA exact-target calibration (a BETTING change; a data file, no env line)
- **Added 2026-11-30 ~4:30 PM CST, after install.** The load order is now A..R (I dropped). Both batch prompts and both
  12-07 ask prompts were edited by lane `basketball-owner` on the user's instruction; their new hashes are in lane
  `window-1208-batch`.
- Add yes: the user answered "Yes go ahead" (2026-11-30 2:38 PM CST, project chat, message
  cmsg_01JycxHQqWUEqfm81EsgUmRTAs4MLEixHbB4vE6cL5GPUA) to "Should I add the NBA exact-target fix to the 12-08 window
  batch?", then wrote "Add the NBA exact-target item from lanes.md window-1208-batch (main d224e7f75) to the batch list,
  the 12-07 ask task and the load task, and give it a letter." (3:49 PM CST, thread of lane `basketball-owner`). It adds
  R; it is NOT a load yes.
- LOAD yes OWED: a 12-07 LOAD YES under `#### R`, as for A-L. R has no gating record, but it should load after the
  12-07 grades (#821 9 AM, #818 1 PM CST), which any 12-08 run is.
- Change: create `~/syndicate-prod/data/nba_source/data/processed/nba_engine_config.json` =
  `{"enabled": true, "league_params": {"exact_target_calibration": true}}`. NO env line, no restart needed: the reader
  `_nba_engine_config_local` (`basketball_props_smart_sim.py`, commit `9beb1677c`, on the fleet since 10-15) re-reads it
  per game. Its `league_params` ride on the pregame cfg as `league_params_overrides`, so the NBA live re-sim resumes on
  the same engine through the persisted engine inputs. Absent = today.
- What it changes: the NBA pregame player sim lands on its own target total (replay of 81 games 11-17..11-28: OFF
  +6.21 [5.79, 6.71] over target, ON -0.19 [-0.58, +0.26]); served player prop means move <= 0.001 MAE (H-OS2). The live
  re-sim starts ~6 points lower. Lane `basketball-owner` (H-OS1 corrected, H-OS2), main `36b982bb1`, `d79579fee`.
- Kit: `C:\tmp\w1208_nbaexact\kit_nba_exact.sh` (sha16 `ebbb0b6dc9e1a6e9`): `check`, `apply` (refuses if the file
  exists in any form, rc 5), `restore` (deletes the file only if its bytes are exactly the kit's, else rc 6),
  `after_load <UTC>`. It takes no env backup and prints no `backup=` line. Self-test PASS 2026-11-30 ~4:20 PM CST
  (`kit_selftest_nba_exact.sh`, output `selftest_1130.out`): absent check, write, exact JSON, second apply refused,
  restore removes, a foreign file refused and left in place, `after_load` NOT_REACHED on an empty dir; the real file
  reads ABSENT.
- Tests: `tests/test_nba_engine_config.py`.
- Load check: `kit_nba_exact.sh after_load <write UTC + 10 min>`: `MET` (every NBA engine-inputs pickle written since
  carries the override), `NOT_REACHED` (no NBA pregame sim since: OWED, read by lane `basketball-owner`), or `DEFECT`.
  Owed to lane `basketball-owner`: the first slate's served `score.total_mean` minus target within +/-2 (baseline +6.6).
- Revert: `kit_nba_exact.sh restore` (deletes the file; effective from the next game sim). No down/up needed.
- Register: a betting change; `--loaded-at` is the file write instant (`written at=` in the apply output).

### S — the live stake step-up, step 1: 2x (a BETTING change)
- **Added 2026-11-30 ~6:50 PM CST, after install.** The load order is now A..S (I dropped). Both batch prompts and both
  12-07 ask prompts were edited, and the recorder accepts S; their new hashes are in lane `window-1208-batch`.
- Add yes: the user wrote "add 2x step up" (2026-11-30 6:34 PM CST, project thread, message
  cmsg_01JycxHQqWUEqfm81EsgUmRT7zYjQXant1pAe8ATV9sgx5); session 58f466f9 made the edit. Before that, to the plan's three
  questions, the user answered "move forward with your recomendations - if I need more capital on Kalshi for 2X let me
  know (or if the capital is the issue for bet sizing tell me and Ill add funds)" (11-29 5:27 PM CST). That is the
  plan's D1: step 1 may load in the 12-08 window, OVERRIDING the 11-16 scale-up gate ("no stake increase until 1-4
  pass"; NOT MET 11-29, 50 of 800 events). It adds S; it is NOT a load yes.
- LOAD yes OWED: a 12-07 LOAD YES under `#### S`, as for A-L. S has no gating record.
- Lines (two; absent = 1x = today):
  - APPEND `REFRESH_WORKER__SYNDICATE_LIVE_STAKE_MULTIPLIER=2`. `commit_live_venue_plan` (refresh-worker) multiplies
    each live model-edge stake after compounding, one-contract floors included, never past the order's funding cash.
    Code `68037672f` on main and in the fleet checkout; `HARD_CEILING = 2.0`, any other value is off and stamped
    `invalid`. It changes no row's selection.
  - PROMOTE `LIVE_ODDS_WORKER__SYNDICATE_INPLAY_ENTRY_ORDER_DOLLARS` 3 -> 5, in place (1.67x; $5 is the code ceiling
    `ORDER_DOLLARS_CEILING` in `inplay_entries_live.py`).
  - NOT the plan's third line (event cap $30): live-odds-worker already reads `SYNDICATE_LIVE_EVENT_MAX_DOLLARS=50`
    (read 2026-11-30 ~6:40 PM CST), above a 2x game, so a $30 line would lower it.
- Plan: `.syndicate/plan_2026-11-29_live_stake_step_up.md` (PR #129, merged); lane `live-stake-step-up` (area execution).
- Kit: `C:\tmp\w1208_stakestep\kit_env_stakestep.sh` (sha16 `956b2e00504834e6`): `check`, `apply`, `restore <backup>`.
  `apply` decides both lines first: `CONFLICT` (rc 5) writes nothing and takes no backup when a multiplier line already
  exists in any form, or the in-play key is not exactly one `LIVE_ODDS_WORKER__...=3` line.
  - Self-test PASS 2026-11-30 ~6:45 PM CST (`selftest_kit.sh`, output `selftest_1130.out`): promote + append, the
    promoted line stays on its own line, event cap 50 and day dollars 100 untouched, mode 600 kept, second apply
    idempotent, restore byte for byte, four CONFLICT cases (rc 5, nothing written, no backup), the real env untouched.
  - `check` on the real file 6:45 PM CST: `lines_any_multiplier_key=0`, `lines_inplay_order_3=1`; roles:
    live-odds-worker `SYNDICATE_INPLAY_ENTRY_ORDER_DOLLARS=3 SYNDICATE_LIVE_EVENT_MAX_DOLLARS=50`, the multiplier
    ABSENT everywhere.
  - The whole-batch rehearsal A..S PASSED 2026-11-30 ~6:48 PM CST (`C:\tmp\w1208_batch\batch_dummy_rehearsal_a_to_s.sh`
    sha16 `0335d96ac0937775`, output `rehearsal_a_to_s_1130.out`): 17 applies (no I; R writes no env line) on one dummy
    file that carries the real in-play and event-cap lines, no key twice, S exactly its two lines, the earliest backup
    restored it byte for byte, and the real env stayed untouched (sha16 `4472a7b75ca26ca1`).
- Tests: `tests/test_live_stake_multiplier.py`.
- Load check: the env reading, then `/home/amyn/.venvs/syndicate/bin/python /mnt/c/tmp/w1208_stakestep/stakestep_after_up.py
  <up UTC>` (sha16 `d25c868438755a76`; read-only): `S_LOADED_MET` (a Kalshi live plan written after the up carries
  `stake_multiplier.on=true`, multiplier 2.0), `S_NOT_REACHED` (no Kalshi live plan with positions since the up: OWED),
  `S_NOT_LOADED` or `S_DEFECT` (a DEFECT after a good apply). Its dry run 2026-11-30 ~6:40 PM CST read `S_NOT_LOADED`,
  the expected baseline.
- Owed (lane `live-stake-step-up`): `S_LOADED_MET` on the first live slate; the first live Kalshi order's stake about
  twice its compounded figure; then the plan's section 4 step-back triggers (Kalshi capital 20% below its load reading:
  back one step; 30%: back to 1x).
- Revert (a risk reduction, allowed outside a window): remove the multiplier line and set the in-play line back to
  `=3`, then a drained down/up.
- Register: a betting change; `--loaded-at` is the later of the two workers' starts.

### U — static WSL DNS across the batch's down (a HOST step, NOT a betting change; added 2026-12-03 by lane fleet-ops-owner)

- What: `/etc/resolv.conf` becomes a static file (1.1.1.1, 8.8.8.8) and `/etc/wsl.conf` gains `[network]
  generateResolvConf = false`, with a `wsl --shutdown` between the batch's down and its up (WSL reads that line only at
  boot). Why: on 11-30 the WSL DNS relay died for ~10 h and the fleet resolved nothing; a 12-02 apply without the
  restart was undone by WSL within minutes (deploys.md 2026-12-02 20:28:51Z).
- User: "add DNS to the 12-08 batch" (2026-12-02 3:51 PM CST, project thread), after "yes to all" (1:13 PM CST) to
  "DNS fix permanent during the 12-08 restart?". STANDING: no LOAD YES line; rides only on a betting item's down; a
  `- HOLD` or `- LOAD NO` under `#### U` dated after 2026-12-02 3:51 PM CST cancels it.
- Kit `C:\tmp\w1208_dns\kit_dns_static.sh` (sha16 `dce6deed93969070`; self-test 11 of 11 PASS 12-02), revert check
  `probe_hosts.sh` (`c1fc7b2ead1a9c42`). Never registered with `betting_change.py`. U never stops the batch.
- Revert: `restore <backup>` inside a fleet stop, `wsl --shutdown`, then the up.

### V — #872 CLV same-book alternate index (a BETTING change; added 2026-12-03)

- Line: APPEND `REFRESH_WORKER__SYNDICATE_CLV_SAME_BOOK_INDEX=1`. Field `clv_same_book_index_in_environ`, baseline
  ABSENT. Absent = off = the shipped O(openings x markets) scan.
- REQUIRED `75ee3f6a8` (PR #152, merged 2026-12-03). Lane `layer2-board-slate-cost`, todo `#872`. Prediction:
  `findings_2026-11-29_layer2_board_slate_cost.md` section 11 (P1-P6, read Sat 12-12 against Sat 11-28).
- Added on the user's "Add it to 12-08" (project chat card, relayed 2026-12-03 03:44Z). That is an ADD, NOT a load
  yes: V needs its own valid LOAD YES line, asked in the 12-07 ask.
- Kit `C:\tmp\w1208_clvindex\kit_env_clvindex.sh apply` (sha16 `5f86a0b0369f0671`, self-test 18/18). Whole-batch
  rehearsal with V (`rehearsal_a_to_t.sh`, sha16 `508dddae7347ae38`) PASS 2026-12-03 ~16:10Z. Reader
  `clvindex_after_up.py <up UTC>` (sha16 `88359493dae65a4d`, verdicts V_LOADED_MET / V_NOT_REACHED / V_NOT_LOADED /
  V_DEFECT; self-test PASS).
- Register `--loaded-at` = refresh-worker's start. Revert: remove the line, then a drained down/up.

### W — #816 NCAAB totals spread-only refit (a BETTING change; added 2026-12-03)

- Line: APPEND GLOBAL `SYNDICATE_COLLEGE_TOTAL_SPREAD_ONLY_LEAGUES=ncaab`. Field `college_total_spread_only_leagues_in_environ`,
  baseline ABSENT. Absent = none = today's level fit for every league.
- REQUIRED `7f5ca1eef`. Lane `ncaab-total-overprojection` (owner lane `college-basketball-owner`), todo `#816`. Reader:
  `total_prob_calibration.refresh`, the refresh-worker's daily NCAAB totals refit after 11:00Z. If the up ends after
  11:00Z 12-08 (the day's file already written), W takes effect at the 12-09 refit: stated, not a defect.
- Evidence: the pre-registered 11-24 7-day grade's T3 recommended the flip (served minus spread-only Brier +0.00484
  [+0.00230, +0.00737], 284 games; `findings_2026-11-16_ncaab_total_overprojection.md`).
- Added by lane `college-basketball-owner` (session 4015c490) on the user's "procceed with your recos" (5:03 PM CST
  11-29) to building it behind an off switch for 12-08; fleet ops handed it the batch files ("You do it", 12-03). That
  is an ADD, NOT a load yes: W needs its own valid LOAD YES line, asked in the 12-07 ask.
- Kit `C:\tmp\w1208_spread_only\kit_env_spread_only.sh apply` (sha16 `6ecd7f176d7358d3`; self-test PASS 23:12Z 11-29).
  Tests `tests/test_college_total_calibration.py`. Register `--loaded-at` = refresh-worker's start. Owed: the refit line
  `FIT league=ncaab ... level=zero`. Revert: remove the line, then a drained down/up.

### X — WNCAAB live full-game spreads width scale (a BETTING change; added 2026-12-03)

- Line: APPEND GLOBAL `SYNDICATE_LIVE_SPREADS_PROB_SCALE_WNCAAB=2.81`. Field `live_spreads_prob_scale_wncaab_in_environ`,
  baseline ABSENT. Absent = WNCAAB k 1.0 = today. No code beyond the fleet's HEAD (`spreads_prob_scale` per-sport keys).
- Fit: `scripts/live_totals_width_fit.py` SPORTS=wncaab MARKET=spreads UNTIL=2026-12-01 P_SOURCE=engine, 256 games:
  walk-forward Brier, one k minus k=1, -0.005 +- 0.003; model minus market +0.005 -> +0.000. Lane
  `college-basketball-owner` (leads.md d4c6bb24 (b)).
- Added by lane `college-basketball-owner` on the user's "proceed" (16:03Z 12-03) to the WNCAAB spreads refit. That is
  an ADD, NOT a load yes: X needs its own valid LOAD YES line, asked in the 12-07 ask.
- Kit `C:\tmp\w1208_wncaab_k\kit_env_wncaab_k.sh apply` (sha16 `859cb7bc8999cefd`; self-test PASS 12-03). Tests
  `tests/test_live_margin_prob_scale.py`. Register `--loaded-at` = refresh-worker's start. Owed: WNCAAB full-game spreads
  ledger rows with `prob_scale` 2.81 on the first WNCAAB slate. Revert: remove the line, then a drained down/up.
- Whole-batch rehearsal A..V then W, X on a dummy env (`C:\tmp\w1208_college\rehearsal_a_to_x.sh`, sha16
  `6681fb25aa627a7a`): PASS 2026-12-03 ~17:2xZ (append-only, re-apply writes nothing, earliest restore byte-identical,
  real env untouched).

### Y — NHL period lines: P1-P3 capture + period distributions, display only (a BETTING change; added 2026-12-04)

- Lines: APPEND GLOBAL `SYNDICATE_NHL_SEGMENT_MARKETS=all` and GLOBAL `SYNDICATE_NHL_PERIOD_PMFS=1` (always together).
  Baseline ABSENT on all three roles (kit check 2026-12-04 13:05Z). Absent = off = no segment pull, no period column.
- REQUIRED `ae3683fe7`. Lane `nhl-period-lines` (area nhl, the NHL owner thread). Why a betting change although nothing
  is priced: capture puts NHL P1-P3 rows on the board and Suggested admits rows on market EV alone. Cost: ~1,700
  OddsAPI credits a night pregame + ~190 per live game (user "Approved on all" 12-04 covered the credits).
- Added on the user's "Yes to both" (2026-12-04 7:03 AM CST, project chat, relayed by the coordinator) to "Can NHL
  period lines load in the 12-08 window?". Dated before 12-07, so it is a QUEUE yes under this file's rule: Y needs its
  own valid LOAD YES line, asked in the 12-07 ask.
- Kit `C:\tmp\w1208_nhl\kit_env_nhl.sh apply y` (sha16 `b968f633b4541450`; dummy self-test PASS 2026-12-04 13:05Z,
  `selftest_kit.out`). Tests `tests/test_nhl_segment_capture.py`, `test_nhl_period_pmfs.py`, `test_nhl_period_projections.py`.
- Verify after up: refresh log `[local_nhl_odds] SEGMENT_PLAN ... est_credits=` and `NHL_SEGMENT_ROWS rows>0`; the NHL
  quote shard carries p1-p3 rows; the next `predictions_<date>.csv` has a non-empty `period_pmfs` and
  `predictions_<date>.period_freeze.csv` exists; NHL board payload `period_display.rows_shown > 0`.
- Grade PRE-REGISTERED 2026-12-04 (`findings_2026-12-04_nhl_period_lines.md`): `scripts/nhl_period_grade.py`, the 14
  Central slates after the load, read on L+15 (12-23 for a 12-08 load), >= 80 games. Only NOT_LOSING takes a
  period-line betting proposal to the user. Register `--loaded-at` = refresh-worker's start.
  Revert: remove both lines, then a drained down/up.

### Z — NHL props season-average blend (a BETTING change; added 2026-12-04)

- Line: APPEND GLOBAL `SYNDICATE_NHL_PROP_SEASON_BLEND=1`. Baseline ABSENT on all three roles (13:05Z 12-04). Absent =
  off = byte-identical props artifacts. Read by `scripts/build_nhl_artifacts.build_props_for_date` (refresh-worker).
- REQUIRED `8c785ced1`. Lane `nhl-period-lines`. Evidence (`findings_2026-12-04_nhl_props_accuracy.md`): held out
  11-21..12-03, 101 games, Brier blend minus served: SOG -0.0049 [-0.0072, -0.0026], assists -0.0027, points -0.0026
  (paired CIs exclude 0); goals and saves unchanged. Still not better than the market.
- Added on the user's "Yes load that too" (2026-12-04 7:04 AM CST, project chat, relayed by the coordinator) to "the
  NHL props fix ... Want it loaded too?". A QUEUE yes under this file's rule: Z needs its own valid LOAD YES line,
  asked in the 12-07 ask. Independent of Y: either loads alone.
- Kit `C:\tmp\w1208_nhl\kit_env_nhl.sh apply z` (same kit; self-test PASS). Tests `tests/test_nhl_prop_season_blend.py`.
- Verify after up: the first props build logs `[hockeysim] NHL_PROP_SEASON_BLEND ... blended=N` with N > 0.
- Forward grade PRE-REGISTERED here, 2026-12-04: the 14 Central slates after the load, served SOG / assists / points
  first pregame sightings in the opportunity-population recorder, graded by `NhlPopulationSettler`; Brier served minus
  de-vigged market with a 2000-draw game bootstrap. PASS if each market's point is below its 11-21..12-03 served value
  (SOG +0.0087, assists +0.0057, points +0.0038); FAIL (revert in the next window) if any market's CI lower bound
  is above its pre-load value. Register `--loaded-at` = refresh-worker's start. Revert: remove the line, then a
  drained down/up.

### AA — NBA live projection: one projected margin/total for every NBA live line (a BETTING change; added 2026-12-04)

- Lines: APPEND `WEB__SYNDICATE_NBA_LIVE_PROJECTION=on` and `LIVE_ODDS_WORKER__SYNDICATE_NBA_LIVE_PROJECTION=on`
  (always together). Baseline ABSENT on all three roles (kit check 2026-12-04 ~14:4xZ). Absent / anything but `on` =
  off = the live gameline join byte-identical to before.
- REQUIRED `cf2b51e8e` (on main). Lane `nba-live-projection` (area basketball). Prices NBA live spreads / totals and
  their alts from Normal(market mean + w(phase) x (sim mean - market mean), sd(t)); cells with w = 0 are withheld as
  `nba_projection_market_only` (`findings_2026-12-04_nba_live_projection.md`).
- Added to the batch 2026-12-04 at the coordinator's request (lane fleet-ops-owner). It needs BOTH, on `origin/main`:
  (1) a dated PASS line from the basketball owner on the forward grade 12-04..12-07 (frozen tables, `bt.py` scorer on
  new dates, no refit; the lane's falsification test), written in lane `nba-live-projection` after the 12-07 grade; and
  (2) its own valid LOAD YES line under `#### AA`, asked in the 12-07 ask. Without either, AA is OUT. A FAIL or no
  grade line by the batch's STEP 1: AA is OUT and the batch goes on without it.
- Kit `C:\tmp\w1208_nbaproj\kit_env_nbaproj.sh apply` (sha16 `4e2177829ee81507`; dummy self-test PASS 2026-12-04,
  `selftest_kit.out`: both lines, append-only, re-apply writes nothing, restore byte-identical, a foreign line of the
  key refuses with rc 5). Success: `appended WEB__...`, `appended LIVE_ODDS_WORKER__...`, `lines_nbaproj_web_on=1`,
  `lines_nbaproj_low_on=1`, `lines_any_nbaproj_key=2`. Tests `tests/test_nba_live_projection.py`.
- Verify after up: `kit_web_env.py SYNDICATE_NBA_LIVE_PROJECTION` reads `on` on web master and workers, and
  `kit_role_env.py` reads `on` on live-odds-worker; on the first NBA live slate the live gameline ledger carries
  projection-priced NBA rows (and `nba_projection_market_only` withholds where w = 0).
- Register `--loaded-at` = live-odds-worker's start. Revert: remove both lines, then a drained down/up.
- Whole-batch rehearsal A..X then Y, Z, AA on a dummy env (`C:\tmp\w1208_nbaproj\rehearsal_a_to_aa.sh`, sha16
  `3b738743e9ad244c`): PASS 2026-12-04 (append-only, re-apply writes nothing, earliest restore byte-identical, real
  env untouched).
- Kits are durable from 2026-12-04: every 12-08 kit is copied to `C:\SyndicateProd\w1208_kits\tmp\` (301 files,
  `MANIFEST.sha256`); `bash /c/SyndicateProd/w1208_kits/restore_kits.sh` puts back only files missing from C:\tmp.
  Nine shared/B/J kits had already been wiped from C:\tmp and were rebuilt byte-exact (their pinned sha16s match).

## Overlaps: what loading together confounds, and which readers still tell the changes apart

- **Y vs Z.** Different NHL markets (period game lines vs player props); Y's grader reads period lines only, Z's reads
  props only. **Y/Z vs P (#875 NHL live).** P acts on live full-game re-sims; Y's grade is pregame period lines, Z's is
  pregame props. NHL bet-level P&L after the window cannot separate them.

- **One count restart.** Every betting item restarts the scale-up gate's count once, together.
- **Q vs X (WNCAAB live spreads).** Q changes which games get a margin anchor; X tempers the spread probability. Q's reader counts anchors (`inplay_first3`), X's reads `prob_scale` on the ledger rows, so each stays readable.
- **(d) and the NCAAF pair (F vs H/I).** They touch the same NCAAF live rows.
  - TOTALS: with #835 on, (c) and (d) skip `ncaaf|totals*|full|live` in code. That needs the key GLOBAL.
  - SPREADS: not skipped. (d) moves them on top of #852/#859.
  - The cd reader cannot separate the two unless `--ncaaf-835` is stated correctly. The pair's own instrument is
    `total_calibration.anchored` and `prob_scale`.
- **C, D, E, F on cards.** Each changes a different field, so each reader stays clean:
  - #861: `model_probability_basis=model_edge`;
  - (b): `cal_cell`/`cal_k`, with Win% left raw;
  - (c): `optimizer_factor` in `ranked_all`;
  - (d): `live_cell_calibration` on the grids' `live_gameline` rows.
  - With (c) and (d) both on, fix 1 stops (c)'s k on (d)-stamped rows, and the cards cannot show which rows were
    stamped. Only the rails are judged there.
- **G vs E.** #863 changes which NBA rows exist and are Suggested, so an NBA slice of (c)'s rank/stake reading is
  confounded. #863's own reader (snapshot age, stale share) is separable.
- **A vs B.** Same role. The head rule acts 3-6 AM CST and the host headroom 5-10 PM CST. A morning parent recycle
  frees host memory, so read P-H1..P-H5 with that day's recycle (yes/no) beside them. P-H1 is attributable to B
  only on no-recycle days.
- **M vs A/B/G.** #857's P4 (sum of fleet RSS) overlaps the #850 memory readings and #863's extra NBA runs. P3 (web
  workers only) stays separable.
- **J vs L vs F/G (live-odds-worker).**
  - J's P5 (re-place after a cancel) is confounded by any change in entries from F or G.
  - L's P1/P5 (take-profit sales, entries) are confounded likewise. Read them per cell, or with F/G's days excluded.
  - J's cancel counts (P1-P4) and L's `hold_value` rows are separable.
- **K.** Soccer ratings only; no row collision found.
- **N vs K.** Both are soccer. K changes the big-5 ratings. N in shadow prices nothing, and its counters (`lane_age_max`,
  `lane_age_would_refuse`) are their own fields on the soccer join line.
- **O vs C/E/F.** O adds priced NCAAB rows for the previous date between midnight and 6 AM CT. C, E and F act on
  those rows too, so an NCAAB after-midnight slice of their readings is confounded. O's rows are separable by date and
  hour: a previous-date build after 06:00Z, flagged `prior_live` on `BOOK_GRID_TICK`.
- **O vs A.** O's extra previous-date builds (4.5-11.5 s each on 11-28) run on refresh-worker 0-6 AM CST, and A's head
  rule acts 3-6 AM CST. Read A's P-HR mornings with that night's `prior_live` tick count beside them.
- **O vs J/L.** If O adds NCAAB entries after midnight, J's P5 and L's P1/P5 are confounded the same way as by F or G.
- **P vs every live lens lane (N included).** P's 60 s budget lengthens the NHL tick, and with it the shared live-lens
  cycle on live-odds-worker (predicted p50 <= 125 s, from 88-107 s). Every sport's lens lanes there refresh a little
  less often. Judge N's shadow lane ages, and any live-lens age reading, against the post-load cycle.
- **P vs F/L.** F and L change live bets and exits across sports, so NHL bet-level outcomes after the window cannot
  separate P from them. P's own reader counts lens lanes, not bets, so its prediction stays readable on its own.
- **P vs live-odds-worker memory.** That role already runs at 100-131% of its memory budget daily (another lane's
  reading). P adds CPU per tick and one small 30-minute memo of intermission lens results.
- **O widened vs H/I/F (NCAAF).** O now prices previous-date NCAAF rows after midnight too. H, I and F act on NCAAF live
  rows, so an NCAAF after-midnight slice of their readings is confounded. O's rows are separable by date and hour
  (`prior_live` on `BOOK_GRID_TICK`). No NCAAF game is scheduled before Army-Navy 12-12.
- **Q vs C/E/F.** C, E and F act on WNCAAB rows too, so a WNCAAB slice of their readings is confounded. Q's lanes are
  separable by `marginAnchor.source=inplay_first3+pregame_sim`.
- **Q vs J/L.** New WNCAAB live entries confound J's P5 and L's P1/P5, as O does.
- **Q vs O widened to `wncaab`.** Both add WNCAAB live rows. O's are previous-date builds after 06:00Z; Q's are lanes
  with `marginAnchor.source=inplay_first3+pregame_sim`. Separable.
- **S vs every live P&L reading.** S changes stake SIZE, not which rows bet. Readers that count rows, cancels, exits or
  lanes (C, E, F, J P1-P4, L's `hold_value` rows, N, O, P, Q) stay separable. Any dollar P&L, ROI-in-dollars or drawdown
  reading after the window is at the new size, so compare per-bet returns, not dollar totals, across the load. J's P5
  and L's P1/P5 are dollar-weighted where they sum stakes.
- **S vs the scale-up gate.** S rides the batch's one count restart (plan D2); it adds no restart of its own.
- **Q vs live-odds-worker capacity.** Each newly anchored game is one more re-sim job a tick on its two college sim
  workers (about 1-2 games a day; not measured). The same role carries P's longer NHL ticks.

### AB — PR #175 venue coverage: Polymarket NFL props / college spreads, Kalshi NFL extra series (a BETTING change; added 2026-12-06)

- Lines (always together): refresh-worker `SYNDICATE_POLYMARKET_PROP_LEAGUES` promoted in place `nba,nhl` -> `nba,nhl,nfl`;
  APPEND `REFRESH_WORKER__SYNDICATE_POLYMARKET_SIGNED_SPREAD_LEAGUES=ncaab,wncaab`,
  `REFRESH_WORKER__SYNDICATE_KALSHI_EXTRA_PROP_SERIES=on` and `LIVE_ODDS_WORKER__SYNDICATE_POLYMARKET_PROP_CANONICAL_MARKET=on`.
- REQUIRED `d58a63139`. Lane `portfolio-monitor`. Replay 12-06: NFL props 0 -> 307 matches (91 anytime TD), college
  spreads 0 -> 19 of 24 board rows, +101 Kalshi NFL matches. Kit `w1208_pmcov/kit_env_pmcov.sh apply` (sha16
  `c76e172f065b66c1`). Register `--loaded-at` = the later worker start. Revert: prop line back to `nba,nhl`, the three
  appended lines removed, then a drained down/up.

### AC — College rung rows + PR #177 college alt admission (a BETTING change; added 2026-12-06)

- Lines: APPEND GLOBAL `SYNDICATE_COLLEGE_RUNG_ROWS=on` (`08340a082`, lane `college-rung-rows`) and
  `REFRESH_WORKER__SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES=ncaab,wncaab` (PR #177, `e71d3e86d`). Replay 0 -> 1,106
  Polymarket college matches. Kit `w1208_rungs/kit_env_rungs.sh apply` (sha16 `eaa9c285d3b3ad47`). Memory gate on the
  first full NCAAB build: `w1208_rungs/mem_check.sh <up UTC>` (sha16 `d85d12a70ccb8c25`), `AC_MEM_VIOLATED` = revert.
  Owed (fleet-ops-owner): college rung rows' count in the layer2 shortlist. Revert: remove both lines (AE/AH present:
  take only ncaab,wncaab out of the alt line).

### AD — College Polymarket slug tokens (a BETTING change; added 2026-12-06)

- Line: APPEND GLOBAL `SYNDICATE_COLLEGE_POLYMARKET_TOKENS=on` (`e8a56dd16`, lane `college-polymarket-tokens`). Kit
  `w1208_cbbtok/kit_env_cbbtok.sh apply` (sha16 `ca87ab1b58e64202`). Revert: remove the line.

### AE — NFL rung rows + Polymarket NFL alt admission (a BETTING change; added 2026-12-06)

- Lines: APPEND `REFRESH_WORKER__SYNDICATE_FOOTBALL_RUNG_ROWS=on` (PR #176, `d3f6eacb5`, lane `football-model-rungs`);
  `nfl` added to the refresh-worker alt-line leagues (AC's line -> `ncaab,wncaab,nfl`, or `=nfl`). Gate: execution's
  `AE REPLAY PASS` line (`df5274863`; matches 1,874 -> 2,714). Kit `w1208_fbrungs/kit_env_fbrungs.sh apply` (sha16
  `74c0e980ee782ddb`). Owed (fleet-ops-owner): NFL rung rows in the layer2 shortlist.

### AF — Kalshi NBA half/quarter lines + LA city initials (a BETTING change; added 2026-12-06)

- Lines: APPEND GLOBAL `SYNDICATE_KALSHI_NBA_SEGMENT_LINES=on` and `SYNDICATE_KALSHI_CITY_INITIAL_NAMES=on` (PR #178,
  `707ef1213`, lane `portfolio-monitor`). Replay: Kalshi NBA matches 246 -> 389; `team_side_unresolved` 137 -> 0. Kit
  `w1208_kalshinba/kit_env_kalshinba.sh apply af` (sha16 `1c156a1f2831abe3`). Revert: remove both lines.

### AG — NBA team-total rows priced and joined to Kalshi team totals (a BETTING change; added 2026-12-06)

- Lines: APPEND GLOBAL `SYNDICATE_KALSHI_TEAM_TOTALS=on`, `SYNDICATE_NBA_TEAM_TOTAL_ROWS=on` and
  `SYNDICATE_NBA_TEAM_TOTAL_PRICE=on` (PR #178). Replay: 658 rows all priced, 532 Kalshi sides matched, median gap
  0.009. Kit `w1208_kalshinba/kit_env_kalshinba.sh apply ag`. Load check: `[board_enrichment] NBA_TEAM_TOTAL_ROWS`
  after the first NBA build (owed fleet-ops-owner). Revert: remove the three lines.

### AH — NHL alt puck lines and alt totals + Polymarket NHL alt admission (a BETTING change; added 2026-12-06)

- Lines: APPEND `REFRESH_WORKER__SYNDICATE_NHL_RUNG_ROWS=on` (`729e3b009`, lane `nhl-period-lines`); `nhl` appended in
  place to the refresh-worker alt-line leagues (`ncaab,wncaab,nfl,nhl` with AC and AE), or `=nhl`. APPLIED LAST.
  Replay (findings `4e2cea5ea`): Polymarket NHL alt matches 0 -> 106, median gap 0.02-0.03. Kit
  `w1208_nhlrungs/kit_env_nhlrungs.sh apply` (sha16 `58de7cc5367c240c`). Owed (fleet-ops-owner): NHL rung rows in the
  layer2 shortlist. Revert: remove the rung line, take only `nhl` out of the alt line.
- AB..AH added to the batch 2026-12-06 by lane `fleet-ops-owner` at the coordinator's requests; the INSTALL of the
  re-pinned prompts was approved by the user's own "yes install it" (21:17Z 12-06). That is not a load yes: each
  item still needs its own LOAD YES under its `####` heading, asked in the 12-07 ask. Rehearsal A..AH
  (`w1208_pmcov/rehearsal_a_to_ah.sh`, sha16 `7c5e16da3076753b`) PASS; real env untouched.

### AI — in-play NBA prop pull spacing 180 s (treated as a BETTING change; added 2026-12-06)

- Line: APPEND `LIVE_ODDS_WORKER__SYNDICATE_NBA_IN_PLAY_PROPS_INTERVAL_SECONDS=180` (absent = 240). Fresher in-play prop
  quotes can change which live prop bets pass freshness gates. Kit `w1208_nbaival/kit_env_nbaival.sh apply` (sha16
  `b34cdb57137a2200`). Owed: OddsAPI credits per hour after the load. Revert: remove the line.

### AJ — per-sport book grid row caps (treated as a BETTING change; added 2026-12-06)

- Lines: APPEND `REFRESH_WORKER__SYNDICATE_BOOK_GRID_MAX_ROWS_SOCCER=10000` and `..._NBA=7000` (absent = 6000). PR #183,
  merged as `8cfffd0bc`; precondition: that merge is in TARGET. Kit `w1208_gridcap/kit_env_gridcap.sh apply`. Shares the
  memory gate with AC and AK; on a violation revert AJ, then AK, then AC. Revert: remove both lines.

### AK — NBA prop ladder rung rows (a BETTING change; added 2026-12-06)

- Line: APPEND `REFRESH_WORKER__SYNDICATE_NBA_PROP_RUNG_ROWS=on`. Preconditions: execution's `NBA PROP RUNG REPLAY PASS`
  line on `origin/main` (findings `43755fa82`, on PR #182: Kalshi 444 -> 1,134, Polymarket 456 -> 1,553, median gap
  0.027, 0 flips), and `1f7d32949` (blocks dropped) an ancestor of TARGET. Kit
  `w1208_nbaproprung/kit_env_nbaproprung.sh apply` (sha16 `24d147fab885888d`). Revert: remove the line.

### AL — in-play Kalshi / Polymarket US quote streams, publish only (NOT a betting change; added 2026-12-06)

- Line: APPEND `LIVE_ODDS_WORKER__SYNDICATE_VENUE_WS_QUOTES=on` (PR #182). Never registered in `betting_change.py`.
  `SYNDICATE_VENUE_WS_OVERLAY` (a betting change) stays absent on every role. Precondition: PR #182 merged and in TARGET.
  Kit `w1208_wsquotes/kit_env_wsquotes.sh apply` (sha16 `172f95a9424edf59`). Load check: `[live_odds_worker]
  VENUE_WS_QUOTES` boot line and live-odds-worker peak RSS (near its 3,072 MB cap). Revert: remove the line.
- AI..AL, plus the AE ncaaf option and the AH v2 kit (`939a6534fb471dcd`) and its period-series guard precondition,
  added 2026-12-06 by lane `fleet-ops-owner` at the coordinator's requests; the INSTALL of the re-pinned prompts was
  approved by the user's own "yes install it" (23:42Z 12-06). Not a load yes: each item still needs its own LOAD YES,
  asked in the 12-07 ask. Rehearsals A..AL (`w1208_pmcov/rehearsal_a_to_al.sh` sha16 `5ce433d7436215e8`, `_ncaaf`
  `dfa15a6717ac243f`) PASS; real env untouched.

### AM — layer2 order candidates writer (NOT a betting change; added 2026-12-07)

- Line: APPEND `REFRESH_WORKER__SYNDICATE_LAYER2_ORDER_CANDIDATES=on` (PR #183, `8cfffd0bc`). Each board build writes
  every value-floor prop row to `<data root>/layer2/order_candidates/order_candidates_<date>.json` on disk, for
  execution's paper comparison of extra props. Never registered in `betting_change.py`. The reader
  `SYNDICATE_PORTFOLIO_ORDER_CANDIDATES` (a betting change) stays absent on every role. Kit
  `w1208_ordercand/kit_env_ordercand.sh apply` (sha16 `4a0387ccdaebe15a`). Joins the memory gate, reverted first.
  Revert: remove the line.

### AN — portfolio max positions 50 (a BETTING change; added 2026-12-07)

- Line: APPEND GLOBAL `SYNDICATE_PORTFOLIO_MAX_POSITIONS=50`, asked for in the user's own words 12-06 23:43Z ("We should
  increase to 50 at least"); still needs its own LOAD YES. The live plan's cap is 25 today (refresh-worker's
  `fleet_env` snapshot; web shows the default 12). 12-06 23:46Z CST plan: 25 / source env, 11 positions, 46 refused
  `beyond_max_positions`, $37.38 of a $200 slate ceiling. A temp `--home` build gives 50 on all three roles. Precondition:
  no stored `max_positions`. Kit `w1208_maxpos/kit_env_maxpos.sh apply` (sha16 `33932e4fc672919c`). Revert: remove the
  line (refresh-worker back to 25).
- AM and AN added 2026-12-07 by lane `fleet-ops-owner` at the coordinator's requests; the INSTALL of the re-pinned
  prompts was approved by the user's own "Yes install it" (00:38Z 12-07). Rehearsals A..AN
  (`w1208_pmcov/rehearsal_a_to_an.sh` sha16 `6ebab4f68d7a4c76`, `_ncaaf` `566de85f3674a1d5`) PASS; real env untouched.

### AO — soccer live quote-age ceiling 120 s (a BETTING change; added 2026-12-07)

- Line: APPEND GLOBAL `SYNDICATE_LIVE_GAMELINE_SOCCER_QUOTE_AGE=on` (PR #185, merged `a12d818e6`; absent = 600 s, on =
  120 s). Soccer live game-line orders priced against quotes 120-600 s old stop. The user's soccer-thread "Load yes"
  (12-06 11:25 PM CST) is not a recorded LOAD YES; it needs its own line under `#### AO`. Kit
  `w1208_quoteage/kit_env_quoteage.sh apply` (sha16 `92ce947d6aa69641`). Revert: remove the line.

### AP — soccer settler surname match (a BETTING change; added 2026-12-07)

- Line: APPEND GLOBAL `SYNDICATE_SOCCER_SETTLER_SURNAME_MATCH=on` (PR #185). A surname unique in the match settles a
  player row that voided as `player_not_in_box` (25 rows on the 12-05 cheat sheet). Reaches every role and the
  supervisor jobs. The cheat-sheet reconcile task takes it from `local_production.env` once `~/Syndicate` carries
  PR #186 (`088c4c2cc`, merged 12-07); proof is its `RECONCILE fleet_env_switches taken=` log line. Same soccer-thread
  note as AO. Kit `w1208_surname/kit_env_surname.sh apply` (sha16 `d508587cbd766d59`). Revert: remove the line.

### AQ — NBA first-half team-total rows (a BETTING change; added 2026-12-07)

- Line: APPEND `REFRESH_WORKER__SYNDICATE_NBA_TEAM_TOTAL_H1_ROWS=on` (PR #187, merged `482022631`; its own switch,
  absent = off). Works only with AG's switches, so AQ is IN only if AG is IN. Live money: Kalshi NBA first-half
  team-total orders (replay 88 of 88 markets matched). Kit `w1208_nbah1/kit_env_nbah1.sh apply` (sha16
  `caebbb40859c4b94`). Revert: remove the line.

### AR — NHL team goal PMF column (NOT a betting change; added 2026-12-07)

- Line: APPEND GLOBAL `SYNDICATE_NHL_TEAM_GOAL_PMFS=on` (`3ffb5d956`). The NHL predictions file gains a
  `team_goal_pmfs` column for execution's replay; no rows. `SYNDICATE_NHL_TEAM_ROWS` stays absent everywhere. Never
  registered in `betting_change.py`. Kit `w1208_nhlteampmf/kit_env_nhlteampmf.sh apply` (sha16 `437e28f324251ca3`).
  Revert: remove the line.
- AO..AR added 2026-12-07 by lane `fleet-ops-owner` at the coordinator's requests; the INSTALL of the re-pinned prompts
  was approved by the user's own "yes install it" (17:41Z 12-07). Rehearsals A..AR (`w1208_pmcov/rehearsal_a_to_ar.sh`
  sha16 `860ce98570c78d95`, `_ncaaf` `c72fa1ab0bc6a32b`) PASS; real env untouched.

### AS, AT, AU, AV — PR #188 Polymarket segments / segment spread orders / NBA team totals, Kalshi college either-order (BETTING changes; added 2026-12-07)

- Each item APPENDS two role lines, `REFRESH_WORKER__<KEY>=on` and `LIVE_ODDS_WORKER__<KEY>=on` (web absent):
  AS `SYNDICATE_POLYMARKET_NBA_SEGMENT_LINES` (NBA halves and quarters, replay 258 -> 850 slugs, 0 flips), kit
  `w1208_pmnbaseg/kit_env_pmnbaseg.sh` sha16 `5a7ba139fafb2e6a`; AT `SYNDICATE_POLYMARKET_SEGMENT_SPREAD_ORDERS` (the
  executor places half, quarter and NHL period spreads), kit `w1208_pmsegspread/kit_env_pmsegspread.sh` sha16
  `c58dcc51ae093967`; AU `SYNDICATE_POLYMARKET_NBA_TEAM_TOTALS` (0 -> 240 of 280; IN only with AG), kit
  `w1208_pmnbatt/kit_env_pmnbatt.sh` sha16 `745989f73000ebca`; AV `SYNDICATE_KALSHI_COLLEGE_EITHER_ORDER` (college blob
  written home-first, 40 misses -> 0), kit `w1208_kcollege/kit_env_kcollege.sh` sha16 `2acc135ae6b6d689`.
- Hard precondition for all four: PR #188 MERGED and its merge commit in TARGET. Verify after the first NBA slate:
  `scripts/venue_gap_census.py nba <date>`, Polymarket NBA unmatched near 530 (from about 1,370). Lane
  `portfolio-monitor`. Revert: remove an item's two lines, then a drained full down/up.
- Added by lane `fleet-ops-owner` on the user's "do it now" (22:11Z 12-07, relayed by the coordinator); the INSTALL was
  approved by the user's own "yes install it, load AS AT AU AV" (22:47Z 12-07). They came after the 12-07 ask, so their
  LOAD YES lines are recorded from the oversight thread. Rehearsals A..AV (`w1208_pmcov/rehearsal_a_to_av.sh` sha16
  `6f183b74b2b41969`, plus `_ncaaf`) PASS; real env untouched.

### AW — web home embed row cap 600 (NOT a betting change; added 2026-12-07)

- Line: APPEND `WEB__SYNDICATE_HOME_EMBED_ROW_CAP=600` (`b70ced23c`; absent = off). The home page's HTML embed carries
  the first 600 ranked rows; the page's own first query brings the full board (about 20.6 MB -> about 3.0 MB expected).
  Never registered in `betting_change.py`. Kit `w1208_embedcap/kit_env_embedcap.sh apply`. Readings owed to the surfaces
  owner lane `surface-consistency-oversight`. Revert: remove the line, then a drained full down/up.
- Added by lane `fleet-ops-owner` at the coordinator's request (22:55Z 12-07); INSTALL approved by the user's own "yes
  install it, load AW" (22:58Z 12-07). Rehearsals A..AW (`w1208_pmcov/rehearsal_a_to_aw.sh`, plus `_ncaaf`) PASS.

### AX, AY — college basketball live-coverage fixes (BETTING changes; added 2026-12-08)

- AX: APPEND GLOBAL `SYNDICATE_NCAAB_RESIM_OFFICIAL_SCORE_FALLBACK=on` (`cf8235769`): the NCAAB/WNCAAB live re-sim resumes
  from ESPN's official score on a play-by-play mismatch instead of refusing `pbp_score_mismatch`. Kit
  `w1208_ncaabofficial/kit_env_ncaabofficial.sh`.
- AY: APPEND GLOBAL `SYNDICATE_COLLEGE_LIVE_TOTALS_WITHOUT_ANCHOR=on` (`75d36a3b3`): a live college game with no margin
  anchor publishes totals only (margins withheld, h2h/spread rows refused by name). Kit
  `w1208_collegetotals/kit_env_collegetotals.sh`.
- Both moved here from the 12-22 queue below on the user's "include tonight" (01:37Z 12-08, relayed by the coordinator);
  INSTALL approved by the user's own "yes install it, load AX AY" (01:43Z 12-08). Lane `college-basketball-owner`.
  Rehearsals A..AY (`w1208_pmcov/rehearsal_a_to_ay.sh`, plus `_ncaaf`) PASS. Revert: remove the line, then a drained
  full down/up.

### AZ — bet slip, display only (NOT a betting change; added 2026-12-08)

- APPENDS one GLOBAL line `SYNDICATE_BET_SLIP=on` (GLOBAL because the book-grid build runs on several roles); kit
  `w1208_betslip/kit_env_betslip.sh` sha16 `11328def4f4d8137`. `SYNDICATE_BET_SLIP_UNIT_DOLLARS` stays absent. Writes only
  `reports/intelligence/bet_slip/`; touches no order, plan or portfolio file. Registered nowhere in `betting_change.py`.
- Precondition: PR 174 merge `233b5d712` in TARGET. After-load check (`/api/bet-slip` enabled=true, a `BET_SLIP` log line,
  `slip_*.json` files) owed to the decision engine owner at 7:15 AM CST. Revert: remove the line, drained down/up.

### BA — Polymarket game totals rung drop (BETTING change; added 2026-12-08)

- APPENDS `REFRESH_WORKER__SYNDICATE_POLYMARKET_GAME_TOTAL_RUNG_DROP=on` and
  `LIVE_ODDS_WORKER__SYNDICATE_POLYMARKET_GAME_TOTAL_RUNG_DROP=on` (web absent); kit `w1208_pmtotrung/kit_env_pmtotrung.sh`
  sha16 `3d6e864793b5cd4d`. An out-of-order game totals ladder drops only its bad rungs (at most a third) instead of the
  whole ladder (12-08: 63 of 86 NCAAB totals ladders condemned).
- Precondition: PR 191 merge `a7ee2d366` in TARGET. First-slate reading owed to `portfolio-monitor`. Revert: remove both
  lines, drained down/up.
- AZ and BA were added by lane `fleet-ops-owner` on coordinator relays 05:10Z / 05:11Z 12-08; the INSTALL was approved
  by the user's own "Yes install it load AZ and BA" (05:17Z 12-08, oversight thread), which is also their LOAD YES.
  Rehearsals A..BA (`w1208_pmcov/rehearsal_a_to_ba.sh` sha16 `0d14b40c2f458322`, plus `_ncaaf` `371e971755117469`)
  PASS; real env untouched. Main prompt sha16 `6c0e3646a850fad8`, backup `e5c767cde0c1a446`.

## Not in the batch (no load yes, no kit line, or already loaded)

- The `SYNDICATE_COLLEGE_POLYMARKET_TOKENS` and `SYNDICATE_COLLEGE_RUNG_ROWS` entries below are now items AD and AC (2026-12-06).


- `SYNDICATE_NCAAF_LIVE_MARGIN_ANCHOR` (#859 anchor, `cf12ae61f`): no load decision. The anchored spreads k
  `d8d0af0b7` is HELD by the user ("Yes, hold it").
- #816 spread-only: now item W (added 2026-12-03; switch `SYNDICATE_COLLEGE_TOTAL_SPREAD_ONLY_LEAGUES`, `7f5ca1eef`).
- #836 end-of-game freshness `on`: no queue yes, and no outcome grade.
- The staked-probability guard `..._STAKED_PROBABILITY_UNFITTED=market`: no queue yes.
- #842, #844, #834, the Central soccer shard, #861 step 1c: already loaded (11-24 / 11-25).
- The NCAAB Central-day quote shard (rail monitor 11-26): a candidate, with no lane and no decision.
- `SYNDICATE_COLLEGE_POLYMARKET_TOKENS=on` (lane `college-polymarket-tokens`, added 2026-12-06 on execution's ask): 142 NCAAB / 108 WNCAAB Polymarket slug tokens (`longwd`, `ohiost`, ...) learned from venue_odds 11-03..12-06 resolve to their schools. Same events, both clubs resolved by name: NCAAB 307 -> 1,039 of 1,700, WNCAAB 132 -> 409 of 1,679 (in-sample; the rest mostly have no board game). Pairs with execution's PR #175 signed-spread admission. A BETTING change: QUEUED FOR THE 12-22 WINDOW unless the 12-08 batch is re-pinned; needs its own LOAD YES.
- `SYNDICATE_COLLEGE_PREGAME_JOIN_ORIENTATION=on` (lane `college-pregame-orientation`, added 2026-12-05): the pregame college model attaches to a NON-neutral game the odds feed and ESPN orient differently (Villanova / Saint Joseph's, 1 of 51 games on 12-05). Built default-off; QUEUED FOR THE 12-22 WINDOW, not this batch (the batch's prompts and recorder are pinned at A..AA). Replay on the fleet's 12-05 rows: off 0/9 rows projected, on 9/9, every served number equal to the market (margin weight 0, #816 totals calibration), so its edge effect today is nil. Needs its own LOAD YES.
- `SYNDICATE_COLLEGE_PREGAME_MARGIN_SCALE=0.675` (lane `college-pregame-margin-width`, added 2026-12-06): compresses the pregame NCAAB full-game margin histogram (sim sd 14.9 vs real 12.0). Out of sample on Kalshi rungs: -0.0081 [-0.0096, -0.0066] Brier vs today, 740 games; still +0.0038 behind the Kalshi mid, and served spreads/moneylines are the market fair at margin weight 0, so no edge today. QUEUED FOR THE 12-22 WINDOW; needs its own LOAD YES.
- `SYNDICATE_COLLEGE_RUNG_ROWS=on` (lane `college-rung-rows`, added 2026-12-06 on the user's "yes grab everything"): model-only `spreads_alt` / `totals_alt` full-game rows at every half-point line within 16 points of each NCAAB / WNCAAB game's main line, priced by the main-line-anchored sim (with the margin scale above), EDGE WITHHELD. Replay on the fleet's 12-06 grids (mid-afternoon, unstarted games only): +1,988 NCAAB and +1,377 WNCAAB rows, 2.7 MB + 1.8 MB JSON, +1.4 s NCAAB attach. A full morning slate is roughly 9-10k NCAAB rows: measure host memory at the load. Pairs with execution's alt admission for ncaab/wncaab (needs their replay). QUEUED FOR THE 12-22 WINDOW unless the 12-08 batch is re-pinned; needs its own LOAD YES.
  - 2026-12-07 WIDENED (lane `college-rung-ladder-width`): default span 16 -> 26 (`SYNDICATE_COLLEGE_RUNG_SPAN`) and spread ladders always reach +-12 of pick'em (`SYNDICATE_COLLEGE_RUNG_DOG_SPAN`), so both clubs' "wins by over N" ladders and the venue tails have rows (execution's 12-07 replay at 16: 98 Kalshi spread rungs refused `spread_line_orientation_mismatch`, 123 Polymarket spread + 57 Kalshi total rungs unmatched). SIZE: 12-07 replay on 38 unstarted NCAAB games 4,021 rows / 5.4 MB at 26 vs 2,701 / 3.6 MB at 16 (+dog); a full morning slate may be ~3-4x that, so measure host memory at load and set SPAN=16 if tight.
  - 2026-12-07 NEW (lane `college-rung-ladder-width`): `SYNDICATE_COLLEGE_SLATE_SEED_ROWS=on` seeds a model-only h2h/spreads/totals row for every pregame-simmed, unstarted college game no book quotes (WNCAAB 12-08: books quoted 2 of 16; the seed covers all 11 Kalshi WNCAAB events execution found off-board). Edge withheld (no consensus), so on its own it places nothing; it gives the venue joins a row to land on. Load WITH RUNG_ROWS. Betting change: yes (the venue joins can price these games). Owed: LOAD YES; after-load reading = execution's census WNCAAB event match (baseline 2 of 13).
  - 2026-12-08 NEW (lane `college-team-total-rows`): `SYNDICATE_COLLEGE_TEAM_TOTAL_ROWS=on` adds model-only `team_totals` rows (NBA's shape) for every pregame full-game college game with a main total + spread (seeds included): club mean = main lines split per team, sd from the pregame sim, normal, +-`SYNDICATE_COLLEGE_TEAM_TOTAL_SPAN` points (default 6). Edge withheld. 12-08 replay: NCAAB 2,025 rows / 1.9 MB on 81 games, WNCAAB 1,425 / 1.3 MB. For Polymarket NCAAB `tsc:tt` (258 unmatched on execution's 12-08 census); the join extension is execution's. Betting change: yes when loaded. Owed: LOAD YES; after-load reading = Polymarket NCAAB tt matched.
  - 2026-12-08 NEW (lane `college-venue-margin-anchor`): `SYNDICATE_COLLEGE_LIVE_VENUE_ANCHOR_LEAGUES=wncaab` anchors a women's live re-sim with no book close on Kalshi's pre-tip "wins by over X" ladder (50% strike; order: close, ladder, in-play). 12-01..12-07 replay: anchored WNCAAB games 72 -> 222 of 313; ladder vs close median abs err 0.77 on 61 games (93% within 3, max 4.4). NCAAB already has a close on every game: list wncaab only. BETTING change (prices live rows on newly anchored games); needs LOAD YES. Load check: a `marginAnchor.source` of `kalshi_ladder_pretip+pregame_sim` on a WNCAAB live lane; reading: the WNCAAB `no_margin_anchor` share falls from ~67%. `.syndicate/findings_2026-12-08_college_venue_anchor.md`.
- `SYNDICATE_NCAAB_RESIM_OFFICIAL_SCORE_FALLBACK=on` (lane `ncaab-resim-official-fallback`, added 2026-12-06 on the live rail owner's ask): when an NCAAB / WNCAAB play-by-play log disagrees with ESPN's official score by more than a lagging header (12-06 Arkansas-Pine Bluff @ Texas A&M: pbp 64-25 vs official 61-25, refused as `pbp_score_mismatch`, no live model), the live re-sim starts from the official score with the difference booked to the current period, and the lane is marked `scoreSource=official_fallback` with no score-change time (the quote-order join keeps its stricter rule). Still refuses if the current period would go negative. Absent = off. QUEUED FOR THE 12-22 WINDOW unless the 12-08 batch is re-pinned; needs its own LOAD YES.
- `SYNDICATE_COLLEGE_LIVE_MODEL_KEY_EXITS=on` (lane `ncaab-model-key-exits`, added 2026-12-06 on the coordinator's ask under the user's never-throw-out-a-game rule): an NCAAB / WNCAAB key exit that is not a foul-out (off_floor, in-game injury, ejection, replaced) is MODELLED instead of refusing the game `key_player_out`: the player is pinned at the foul limit in the engine state, so the engine drops every lineup holding him (the foul-out mechanism), and a pinned player in the on-floor five clears that side's five. A name the engine frame cannot match still refuses. 12-06 case: Miss Valley St @ North Texas refused from 22:32Z (UNT Reece Robinson, out since H1 15:14). Size: 12-05 refused 18 of 113 NCAAB games for 27 lane ticks. Absent = off. QUEUED FOR THE 12-22 WINDOW unless the 12-08 batch is re-pinned; needs its own LOAD YES.
- `SYNDICATE_NBA_LIVE_MODEL_KEY_EXITS=on` (`4eb111eac`, lane `basketball-owner`, added 2026-12-08 by fleet-ops-owner at the coordinator's request): the NBA port of the college key-exit pin above. A key exit (off_floor / injury / ejection / replaced) in the NBA live re-sim is modeled by pinning the player at the foul limit instead of refusing the game. CAVEAT FOR THE ASK: off_floor can be a rest, so the pin understates the team if the player returns. Absent = off. A betting change. QUEUED FOR THE 12-22 WINDOW; needs its own LOAD YES.
- `SYNDICATE_COLLEGE_LIVE_TOTALS_WITHOUT_ANCHOR=on` (lane `college-live-totals-without-anchor`, added 2026-12-07 on the coordinator's ask under the user's never-throw-out-a-game rule): a live NCAAB / WNCAAB game refused `no_margin_anchor` (no closing spread) is simmed anyway and publishes TOTALS ONLY; its win probability and margin histograms are withheld, and the join refuses each h2h / spread row as `live_margin_withheld_no_anchor`. Totals never used the anchor. Size, fleet live evidence 11-23..12-06: WNCAAB refused 497 games for it, 84 with tradeable totals or moneylines (the other 413 had no quotes at all). Pairs with item Q (the WNCAAB in-play anchor), which turns some of these back into fully priced games. Touches `live_gameline_join.py` (one refusal + lens acceptance) and the orientation field table. Absent = off. QUEUED FOR THE 12-22 WINDOW unless the 12-08 batch is re-pinned; needs its own LOAD YES.

- `SYNDICATE_SOCCER_SETTLER_SURNAME_MATCH=strict` (PR #243, lane `soccer-asian-line-pricing`, soccer-owner, added 2026-12-09): CHANGES AP's value on -> strict in `local_production.env` (the line is GLOBAL; replace the value, add no second line). Tier 4 then also needs the first names to agree (same first letter or a reviewed FIRST_NAME_ALIASES pair). Replay over every 11-13..12-08 soccer sheet: 9 -> 6 matches, all 3 wrong-player matches dropped (Braian -> Martin Ojeda, Cristian -> Zaid Romero, Felipe de Andrade Vieira -> Ronaldo Vieira), all 6 right kept (in-sample). `reconcile_cheat_sheets` carries the value. A BETTING change (scorecard grading). QUEUED FOR THE 12-22 WINDOW. LOAD YES 2026-12-09 8:17 AM CST, soccer project thread (msg cmsg_01JycxHQqWUEqfm81EsgUmRT2jPSZ5noTpEqDEWMq8dxD9), to "Should the stricter soccer name matching load in the next betting window?": "load yes". After-load check: the next RECONCILE line prints taken=[('SYNDICATE_SOCCER_SETTLER_SURNAME_MATCH', 'strict')], and the 11-19 Braian Ojeda rows read player_not_in_box again.

- REPLACED 2026-12-15: NBA `score_effect_k` 0.004 FIRST (existing field, no code load; held-out CRPS PASS, lane `nba-endgame-tie` FINDING 2026-12-15), then `endgame_tie_p` 0.18 (RE-FIT WITH k 2026-12-16: at k=0.004 the sim ties regulation 2.55% vs 4.32% real over 370 games; tie_p 0.15 -> 4.00%, 0.20 -> 4.54%, so 0.18 ~ 4.3%; CRPS unchanged within noise, the evidence is the tie count 16/370; the old 0.30 over-shoots to ~6% once k is on). Needs the ff of 1257efc6b loaded first. Original entry: NBA `endgame_tie_p` 0.30 (lane `nba-endgame-tie`, basketball-owner, added 2026-12-14 on the coordinator's ask; QUEUED FOR THE 12-22 WINDOW, needs the user's LOAD YES; a BETTING change): the engine levels NBA regulation 2.0% vs 4.3% real (370 games 10-20..12-13) and over-weights 1-2 point finishes (8.1% vs 5.9%). ORDER MATTERS: (1) the ff that carries `1257efc6b` (EventSimConfig.endgame_tie_p, default 0 = byte-identical) must be LOADED on refresh-worker AND live-odds-worker first; (2) only then add `"endgame_tie_p": 0.30` to `event_sim_config` in the fleet's `~/syndicate-prod/data/nba_source/data/processed/nba_engine_config.json` (re-read per game, no restart). A config line on old code is an UNKNOWN field and REJECTS the whole file (`NBA_ENGINE_CONFIG_REJECTED`, which would also drop `exact_target_calibration`). Verify: next smart_sim file's regulation margin mass at 0 ~4-5% (was ~2%); no NBA_ENGINE_CONFIG_REJECTED in the refresh-worker log. Revert = delete the config key. Forward read pre-registered in the lane (300 graded games).

## LOAD yes lines

(Additions only, under each item's letter, in the form above. The batch reads them from `origin/main`.)

#### A
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item A (#850 head rule, REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_HEAD_RULE=loaded) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for A (board head rule (#850)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### B
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item B (#850 host headroom, REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_HOST_OVERDRAFT_MB=1024) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for B (host memory headroom 1024 MB (#850)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### C
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item C (#861 one model number, SYNDICATE_LAYER2_ONE_MODEL_NUMBER=on; D rides with it) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for C (one model number (#861); D rides with it) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### D
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### E
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item E (#847 (c) rank/stake, SYNDICATE_CELL_CALIBRATION_RANK_STAKE=on) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for E (cell calibration in rank/stake (#847c)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### F
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item F (#847 (d) per-cell live probability, SYNDICATE_CELL_CALIBRATION_LIVE_PROB=on) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for F (per-cell live probability (#847d)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### G
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item G (#863 NBA pregame reuse age limit, SYNDICATE_NBA_PREGAME_REUSE_MAX_AGE_SECONDS=4500) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for G (NBA pregame reuse age limit (#863)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### H
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### I
- NOT LOADED 2026-12-08: dropped 2026-11-30, never IN
#### J
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item J (Polymarket stale cancel, LIVE_ODDS_WORKER__SYNDICATE_POLYMARKET_STALE_CANCEL shadow to on) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for J (Polymarket stale-order cancel shadow to on) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### K
- LOAD NO 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item K (#845 soccer Understat splice, SYNDICATE_SOCCER_UNDERSTAT_SPLICE=1; in shots-xG mode if PR 185 is merged) in the 12-08 window?": "No, not 12-08: K"
- LOAD NO 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for K (soccer Understat splice in shots-xG mode (#845)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- NOT LOADED 2026-12-08: LOAD NO (user "No, not 12-08: K", 12-07)
#### L
- NOT LOADED 2026-12-08: no LOAD YES; 12-07 GRADE INSUFFICIENT (gate not met)
#### M
- NOT LOADED 2026-12-08: already loaded 2026-11-29 08:23:28Z (lines_any_anonlimit_key=1 at the check)
#### N
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### O
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item O (#869 + #874 college prior-date live pricing, SYNDICATE_PRIOR_DATE_LIVE_PRICING_SPORTS=ncaab,ncaaf,wncaab) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for O (college prior-date live pricing (#869/#874)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### P
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item P (#875 NHL live intermission resume and 60 s re-sim budget, two LIVE_ODDS_WORKER__ lines) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for P (NHL live intermission resume and 60 s re-sim (#875)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### Q
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item Q (#870 WNCAAB in-play margin anchor, SYNDICATE_COLLEGE_LIVE_INPLAY_ANCHOR_LEAGUES=wncaab) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for Q (WNCAAB in-play margin anchor (#870)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### R
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item R (NBA exact-target calibration, the data file nba_engine_config.json with exact_target_calibration=true) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for R (NBA exact-target calibration data file) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (file written 08:30:27Z) (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### S
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item S (the 2x live stake step-up: REFRESH_WORKER__SYNDICATE_LIVE_STAKE_MULTIPLIER=2 and in-play order dollars 3 to 5) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for S (2x live stake step-up) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### T
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### U
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### V
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item V (#872 CLV same-book index, REFRESH_WORKER__SYNDICATE_CLV_SAME_BOOK_INDEX=1) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for V (CLV same-book index (#872)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### W
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item W (#816 NCAAB totals spread-only refit, SYNDICATE_COLLEGE_TOTAL_SPREAD_ONLY_LEAGUES=ncaab) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for W (NCAAB totals spread-only refit (#816)) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### X
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item X (WNCAAB live spreads width scale, SYNDICATE_LIVE_SPREADS_PROB_SCALE_WNCAAB=2.81) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for X (WNCAAB live spreads width 2.81) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### Y
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item Y (NHL period lines, SYNDICATE_NHL_SEGMENT_MARKETS=all and SYNDICATE_NHL_PERIOD_PMFS=1) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for Y (NHL period lines and period PMFs) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### Z
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item Z (NHL props season blend, SYNDICATE_NHL_PROP_SEASON_BLEND=1) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for Z (NHL props season blend) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AA
- NOT LOADED 2026-12-08: no AA GRADE PASS line and no LOAD YES
#### AB
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AB (PR #175: Polymarket NFL props and college spreads, Kalshi NFL extra prop series; live money) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AB (Polymarket NFL props and college spreads plus Kalshi NFL props) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AC
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AC (college rung rows plus Polymarket college alt admission; live money) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AC (college alt rungs on Polymarket) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AD
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AD (college Polymarket team tokens, SYNDICATE_COLLEGE_POLYMARKET_TOKENS=on) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AD (college Polymarket team tokens) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AE
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AE (NFL rung rows plus Polymarket NFL alt admission; live money) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AE (NFL and NCAAF alt rungs on Polymarket) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AF
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AF (PR #178: Kalshi NBA half/quarter lines and LA city initials; live money) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AF (Kalshi NBA halves and quarters) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AG
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AG (PR #178: NBA team-total rows priced and joined to Kalshi team totals; live money) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AG (Kalshi NBA team totals) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AH
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AH (NHL alt puck lines and alt totals plus Polymarket NHL alt admission; live money; only if the NHL period guard is on main) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AH (NHL alt puck lines and totals on Polymarket) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AI
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AI (NBA in-play props every 180 s instead of 240; about 1k more OddsAPI credits an hour while NBA is live) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AI (NBA in-play props every 180 s) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AJ
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AJ (book grid row caps: soccer 10000, NBA 7000; adds memory; only if PR #183 is merged) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AJ (book grid row caps) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AK
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AK (NBA prop ladder rung rows on Kalshi and Polymarket; live money; only with execution's replay pass) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AK (NBA prop rung matching on Kalshi and Polymarket) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AL
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AL (in-play Kalshi/Polymarket quote streams, publish only, not a betting change; only if PR #182 is merged) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AL (in-play venue quote streams, publish only) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AM
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AM (order candidates file for execution's paper test of extra props; not a betting change) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AM (order-candidates file, paper only) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AN
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AN (max positions 25 -> 50 on the live plan; a betting change, as you asked on 12-06) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AN (max positions 25 to 50) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AO
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AO (soccer live quote-age limit 600 s -> 120 s; a betting change) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AO (soccer live quote age 600 s to 120 s) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AP
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AP (soccer settler surname match; a betting change) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AP (soccer settler surname match) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AQ
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AQ (NBA first-half team-total rows on Kalshi; live money; only with AG and only if PR 187 is merged) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AQ (Kalshi NBA first-half team totals, only with AG) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AR
- LOAD YES 2026-12-07 5:05 PM CST, session 91d5c572, to "Load item AR (NHL team goals distribution column for execution's replay; no rows, not a betting change) in the 12-08 window?": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR"
- LOAD YES 2026-12-07 5:12 PM CST, session da114c7f, to "Load answer for AR (NHL team goals column, no rows) in tonight's 12-08 window": "Yes, load A B C E F G J O P Q R S V W X Y Z AB AC AD AE AF AG AH AI AJ AK AL AM AN AO AP AQ AR. No, not 12-08: K"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AS
- LOAD YES 2026-12-07 4:47 PM CST, session da114c7f, to "Load answer for AS (Polymarket NBA halves and quarters, SYNDICATE_POLYMARKET_NBA_SEGMENT_LINES) in tonight's 12-08 window": "yes install it, load AS AT AU AV"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AT
- LOAD YES 2026-12-07 4:47 PM CST, session da114c7f, to "Load answer for AT (Polymarket half, quarter and NHL period spread orders, SYNDICATE_POLYMARKET_SEGMENT_SPREAD_ORDERS) in tonight's 12-08 window": "yes install it, load AS AT AU AV"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AU
- LOAD YES 2026-12-07 4:47 PM CST, session da114c7f, to "Load answer for AU (Polymarket NBA team totals, SYNDICATE_POLYMARKET_NBA_TEAM_TOTALS; only if AG loads) in tonight's 12-08 window": "yes install it, load AS AT AU AV"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AV
- LOAD YES 2026-12-07 4:47 PM CST, session da114c7f, to "Load answer for AV (Kalshi college games listed home team first, SYNDICATE_KALSHI_COLLEGE_EITHER_ORDER) in tonight's 12-08 window": "yes install it, load AS AT AU AV"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AW
- LOAD YES 2026-12-07 4:58 PM CST, session da114c7f, to "Load answer for AW (web home embed row cap 600, WEB__SYNDICATE_HOME_EMBED_ROW_CAP) in tonight's 12-08 window": "yes install it, load AW"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AX
- LOAD YES 2026-12-07 7:43 PM CST, session da114c7f, to "Load answer for AX (NCAAB/WNCAAB live re-sim official-score fallback, SYNDICATE_NCAAB_RESIM_OFFICIAL_SCORE_FALLBACK) in tonight's 12-08 window": "yes install it, load AX AY"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AY
- LOAD YES 2026-12-07 7:43 PM CST, session da114c7f, to "Load answer for AY (college live totals without a margin anchor, SYNDICATE_COLLEGE_LIVE_TOTALS_WITHOUT_ANCHOR) in tonight's 12-08 window": "yes install it, load AX AY"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### AZ
- LOAD YES 2026-12-07 11:17 PM CST, session da114c7f, to "Load answer for AZ (bet slip, display only) in tonight's 12-08 window": "Yes install it load AZ and BA"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
#### BA
- LOAD YES 2026-12-07 11:17 PM CST, session da114c7f, to "Load answer for BA (Polymarket game totals rung drop) in tonight's 12-08 window": "Yes install it load AZ and BA"
- LOADED 2026-12-08 08:41:18Z (deploys.md 2026-12-08 08:39:54Z (2:39 AM CST))
