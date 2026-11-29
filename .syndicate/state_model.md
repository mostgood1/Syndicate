# state — model

Split out of `state.md` by `scripts/split_state.py`. Bodies are verbatim.
The INDEX of every subject, across every part, is in `state.md`; the
one-subject-one-section rule is global and spans these files.
Same rules as state.md: when a fact changes, EDIT THE LINE.

## [scheduled-model-evaluation] MODEL EVALUATION IS SCHEDULED NOW -- a daily Render cron grades the PRICED population per sport x market x segment x phase, and its validated buckets move Layer 2 scores `[2026-09-17, lane model-scorecard-cron, session 1628e558]`

**Before this, nothing evaluated a model on a schedule** and that was measured, not assumed: the only GHA `schedule:` is fotmob join coverage, the three Render crons (`sim-input-reports`, `ci-suite`, `mlb-season-artifacts`) evaluate no model, the 2026-09-14 assessment table was one-off with its scripts in a session scratchpad, and `bucket_search.py` only ran when a person ran it.

**WHAT RUNS.** Render cron **`model-scorecard` `crn-dam0ao942hec73cge0rg`** (standard plan, `30 11 * * *` UTC = 06:30 CDT, branch main, `autoDeploy` no), registered in `deploy_claim.py` / `deploy_preflight.py` / `deploy-guard.py`. `scripts/publish_model_scorecard.py` grades the Layer 2 PRICED population (`opportunity_population_ledger`, never the published subset) through `bucket_search.grade_population` plus the per-sport settlers in `population_outcomes*`, and publishes `reports/model_scorecard/*` (five explicit allowlist names; the state is gzipped). Served read-only at `/api/model-scorecard`, `/api/model-scorecard/<day>`, `/api/model-scorecard/overlay`, `/model-scorecard`. Mondays (Central) it also runs `scripts/run_weekly_backtests.py`.

**UPDATE `[2026-11-18, lane scorecard-grading-defects, session 3095af15, todo #848]`: TWO GRADING FIXES ARE ON MAIN DEFAULT-OFF (`SYNDICATE_SCORECARD_848_GRADING`, absent = `soccer/1` + `nhl/1` exactly); NOT LOADED.** (1) Soccer goal-scorer `no` sides were graded as `yes` (152 rows); `soccer/2` settles each row on its own side. The soccer props' -55% vs -7% is NOT a grading defect: it is the real hold of one-way ladders, and the one-way fair is what misreads it. (2) 780 of 782 NHL live `goals` ev10+ rows were priced on a quote their own book never returned after puck drop, which made NHL ev10+ read +153%; `nhl/2` voids a live NHL row whose own book quote was unseen in the 300 s before its sighting (`live_quote_unseen_at_sighting`). Loading is a BETTING CHANGE: the version bump resets soccer / NHL history, and the overlay's 14 soccer + 5 NHL rank / stake cells drop out for ~4 runs. **This job runs from the fleet checkout (`cwd=REPO_ROOT`), not a fresh clone**, so a code change reaches it with the next ff of `~/Syndicate`. Read-only re-run (real publisher, fleet disk mounted read-only, one pass): NHL live goals ev10+ 723 bets +152.9% -> 1 bet; soccer pooled -43.25% -> -43.23%. **A SPORT VERSION RESET REFILLS WRONG (existing defect, not fixed):** `grade_pending` commits a game once kickoff has passed without waiting for its later board dates, and the refill fetches 10 per run oldest-first, so soccer games commit on look-ahead sightings and lose their game-day and live rows (same 448 games: 41,516 rows refilled 5 x 10 vs 170,978). Any version bump for a sport recorded days ahead must refill in ONE run (`--max-board-dates 40`). Findings: `.syndicate/findings_2026-11-18_scorecard_grading_defects.md`.

**UPDATE `[2026-10-15, lane sim-gap-ev-study, session 9e18a0e7]`: THE SAME JOB ALSO RUNS THE SIM-GAP x EV STUDY -- reporting only, no consumer.** `scripts/publish_model_scorecard.py --simgap` (default on, fail-soft) wraps the grade OUTSIDE the optimizer. `syndicate/features/shared/sim_gap_ev_study.py` /2 writes `reports/model_scorecard/model_scorecard_simgap{,_state}.json` + `.md`: ROI vs the cell's own EV by sim gap x sim view x EV band x fair type, plus the engine read (trust weight by gap, calibration slope, lead time, big misses). VERIFIED 2026-10-15 21:56:54Z: a backfilled state (476 games, 09-30..10-14, `scripts/sim_gap_ev_study.py`) is on the data root, its grader signature EQUALS the fleet's, and the cron's own WebReader reads it back (476 games). FIRST CRON RUN VERIFIED 2026-10-16 11:30-11:33Z: `SIMGAP_STATE games=476 reset=None`, then `SIMGAP committed={'committed': 20} window_games=496 tested=329 signals=64`, files written 06:33 CT. THE >15-POINT ROWS GO DAILY via the recorder's raw sim `mp` (848ac784, landed 10-16 12:42Z): the recorder writes it, the scorecard keeps it (KEEP_FIELDS), and the study regrades its own copy with the capped gap restored, so H3 is in `engine.trust.h3`. NOT YET DEPLOYED as of 13:00Z: it needs a refresh-worker restart, scheduled after 13:27Z under the 60-min spacing. The first H3 reading is the 10-17 6:30 AM CT run, over games recorded after that restart. Findings: `.syndicate/findings_2026-10-15_sim_gap_ev_study.md`.

**UPDATE `[2026-10-05, lane daily-optimizer, session 5942cf5f]`: THE SAME JOB NOW ALSO RUNS THE DAILY OPTIMIZER, AND ITS FACTOR IS WIRED INTO RANK AND STAKE.** Since 2026-09-30 the job runs on the local fleet supervisor (`scripts/local_production.py` `ScheduledJob("model-scorecard", 11, 30, ...)`, data root `~/syndicate-prod/data`), not Render. `daily_optimizer.py` rides the job's graded rows: per-cell model edge shrink w* and PUBLISHED-recommendation ROI vs predicted EV (beside pooled), published to `reports/model_scorecard/model_scorecard_optimizer{,_state,_overlay}.json`. `optimizer_overlay.factor_for_row` in [0.5, 1.0] multiplies `layer2_board._apply_skill_reliability` (score) and `portfolio_commit._sizing_skill_factor` (stake); kill switch `SYNDICATE_OPTIMIZER_OVERLAY=off`; never withholds. Verified: fleet `~/Syndicate` at `bce1cb2a` (20:29:49Z), consumers import and read `overlay_absent` -> 1.0. VERIFIED 2026-10-06 11:32Z: the first graded run committed 12 games across 4 sports (mlb 2, nba 5, nfl 1, nhl 4), overlay 0/0 (`deploys.md` 10-06 14:5xZ). Roles load the wiring at their next restart. Detail: `.claude/skills/daily-optimizer/SKILL.md`.

**FIRST PRODUCTION GRADING, served 15:50:13Z:** MLB 40 games / 22,622 graded rows / 3 dates, NFL 2 / 1,539 (props included), soccer 16 / 1,580; **112 cells**; 1,137 buckets, all `insufficient` (3-4 dates against the bar's 5); overlay 0 buckets. `mlb batter_home_runs` pregame reads **LOSES** (+0.0057 [+0.0037, +0.0078], 40 games) on the dry run.

**THREE THINGS THAT WILL BITE THE NEXT SESSION.** (1) **READ THROUGH `/api/ops/artifacts/stream`, NEVER `/export`** -- the first cron run's 58 export reads took 290 s (one board date 2 m 19 s) and web then answered `/api/board/game-chips` with 502 for all four kickoff dates, so the run graded NOTHING (`chips_unavailable` 61; the games correctly stayed pending). Stream measured 0.72 s for a 4.2 MB part and 3.3 s for the 33.9 MB state. (2) **The recorder writes a side once pregame AND once live** since `73f0ef67`; before that 5,406 of 8,685 (62%) MLB pregame sides in games that went live had no live row, and h2h (no line) could never produce one. (3) **History resets PER SPORT** when one sport's settler version changes; only a change to the shared grading core resets everything.

**THE OVERLAY MOVES SCORING (USER DECISION 2026-09-17 "Auto-update measured skill").** `skill_overlay` feeds `measured_bucket_skill.bucket_factor`: validated-only under `bucket_search`'s unchanged bar (60 games / 5 dates / FDR / leave-one-date-out), sample floors re-checked by the reader, 72 h expiry (3x the daily cron, never equal to it), 100-bucket cap, kill switch `SYNDICATE_SKILL_OVERLAY=off`; web reads its own disk, workers pull web's copy in the background. It is EMPTY until a bucket validates, and an empty overlay changes nothing.

**NHL settles and grades as of the 09-19 preseason.** `bet_status_nhl` is registered in `paper_settlement._default_resolver` (the pinned no-resolver set is now `{nba, ncaab}`) and `population_outcomes_nhl` grades the scorecard's NHL rows: ML / puck line / totals on the final score INCLUDING OT and the shootout, regulation 3-way on 60 minutes, periods, and player points / goals / assists / SOG / saves / blocks (shootout goals excluded from player goals). Live on refresh-worker `5cf06987` 17:10:04Z. **`api-web.nhle.com` has only been called from a laptop -- reachability from Render is part of the 09-19 reading -- and urllib's DEFAULT User-Agent gets 403 there.**

**Gradeability today, measured on 63,139 recorder rows (09-15/09-16):** MLB game lines and props GRADED; soccer full-game h2h/totals/btts graded and scorer/shots/assists/h1/corners added; NFL props and h1 graded (1,395 prop results, 44 h1); NCAAF props gradeable from web's weekly stats snapshot but no completed game had rows yet; WNBA's first rows are 09-17; soccer player CARDS are NOT gradeable (only team counts exist). Records written before 09-15 lack team names (soccer 2,129 `extra_no_team_names`).


**UPDATE `[2026-09-20, lane daily-accuracy-suite, session 9b88f9a2 — DEPLOYED, cron `361bc93d` live 17:39:05Z]`. COVERAGE MEASURED, TWO GAPS CLOSED, ONE NAMED.**
**What it covered, read off the 2026-09-20T11:31:56Z artifact:** 263 cells, 5 sports x pregame+live — mlb 18 markets, wnba 16, nfl 12, soccer 11, ncaaf 9. Verdicts 1 `beats_market`, 4 `loses_to_market`, 36 `parity`, **222 `insufficient` (84.4%)** — quoting "one cell beats the market" without that denominator is the easiest way to misread this artifact.
**`7d` and `28d` were serving BYTE-IDENTICAL cells** (263 each). Cause measured, not guessed: `effective_days = 6` for BOTH, because the recorder started 2026-09-14. `coverage.window_span` (nominal/effective/degraded) now ships in the artifact and the markdown prints a DEGRADED banner.
**Ungraded is now a RATE.** First real reading: **soccer 42.83% ungraded of 25,046 rows considered**, ncaaf 8.69%, mlb 7.46%, wnba 7.19%, nfl 2.29%. Soccer's was invisible under per-reason counts because its largest single reason is 11.53%. CAUSE UNKNOWN — `leads.md` 2026-09-20.
**NBA is graded; NCAAB was not on 09-20, for one named reason -- SUPERSEDED `[verified 2026-11-03, lane college-basketball-settlement]`: the 11-03 scorecard grades ncaab 28,687 of 28,975 rows over 121 games (halves included) and wncaab 1,668 rows.** NBA joined `population_outcomes_espn.HANDLED_SPORTS` — a REGISTRATION (the WNBA path already grades ESPN basketball) — and a real defect was fixed doing it: the prop settler hard-coded `self._summary("wnba", ...)`, so an NBA event id would have hit WNBA's endpoint. **NBA CORRECTNESS IS UNMEASURED and must not be claimed**: out of season until late October, so only REACHABILITY is proved (`sport_versions` carries `"nba": "espn/1"`, verified on a production dry run where the live artifact has no `nba` key). **NCAAB cannot be graded because no NCAAB team registry exists** — `canonical_team("ncaab", ...)` returns None for every school, so registering it would report `team_unresolved` on 100% of rows. Sport path, two-half regulation and halves-aware `_segment_closed` are all in place; a test pins the CAUSE so the exclusion cannot outlive it.
**NHL's zero is UPSTREAM of its settler.** `nhl/1` is registered and nhl is in the read list, but the recorder wrote **ZERO nhl board parts on 09-18/19/20**. Do not send anyone to the settler for this.
**The sport list now follows the calendar** (`SEASON_WINDOWS`, `--sports auto`), so NBA turns itself on in late October instead of relying on the old comment's "add them back when their seasons open". **Inert on landing: the derived list equals the tuple it replaced exactly on 2026-09-20**, pinned by a test.
**A READER exists:** the `/daily-accuracy` skill (`.claude/skills/daily-accuracy/`) reads the published artifact back — freshness from the artifact's own `generated_at`, never a scheduler field — and defers to the producer's `window_span` rather than recomputing it.
**OWED:** the first post-deploy run is **2026-09-21 11:30Z**, which is also this service's **first-ever weekly-backtest run**. Until it lands the published artifact still carries no `window_span`, no `ungraded_rate_by_sport` and no `nba`.

**UPDATE `[2026-09-21, lane inplay-skill-scoreboard, session a1e40980 -- MEASURED on production's state, fix on main NOT DEPLOYED]`. WHAT THE SCORECARD CANNOT SEE, AND WHY TWO RUNS OF IT DISAGREED.** (1) Both metrics need a MODEL edge (Brier of `fair + me/100`; ROI only where `me > 0`), so it grades the model and never the price-shopping edge that sizes live money. Live rows carry no model edge: graded live model rows over 28d to 09-20 were mlb 0 (2,154 game-cells present), wnba 0, nfl 0, ncaaf 16, soccer 118; all 129 `fair_method=consensus` x live buckets `insufficient`. (2) Verdicts depended on READ ORDER: `bootstrap_mean` resamples by index from a fixed seed, a run sees insertion order and the saved state comes back key-sorted; 4 of 12 shuffles of the same games changed the validated set (all `loses_to_market` <-> `parity`, never `beats_market`), and the 09-20 published run and a re-run of its own saved state disagreed on `mlb|batter_hits|full|pregame|fair_method=consensus`. The 2026-09-21 11:32:51Z run served 2,807 buckets (insufficient 2,665 / parity 133 / loses 9), overlay 9, weekly backtests `ok` 280.9 s. The fix (price-side `price_cells` / `price_by_fair_method`, sorted evaluators, no zero-game price rows) is DEPLOYED: cron `361bc93d` -> `4e6542f7` live 2026-09-21 14:22:23Z. Its first run (2026-09-22 11:30Z) regrades all history, because keeping `price` changes the grader signature. **Served vs refused (measured 09-21 by board lane):** the soccer in-play player-prop cells that read `edge_fails` are 99.9% `dead`-lane rows the board never serves; NCAAF in-play moneyline rows that ARE served rank at the top of the live board. The nightly verdicts pool both lanes (lead 2026-09-21 14:5xZ).

**UPDATE `[2026-09-28, lane live-props-model-probability, session f9c8d1b9 -- MEASURED on production]`. WHY LIVE PROP ROWS CARRY NO MODEL EDGE, per sport.** The recorder copies `model_edge_pct` verbatim; the gap is upstream of it. SOCCER: the live join priced one-sided props against the modelled fair (`edged_modelled=20..47`, 09-27) but never stamped `modelled_fair_side`, so `layer2_board._modelled_fair_edge_for` read None -- `me` on 0 of 3,547 live-aware soccer props 09-14..09-28. Fixed `1d64a4b2`, live on refresh-worker 16:59:30Z; first live-slate reading NOT yet taken. WNBA `[superseded same day, VERIFIED by holdout, live-odds-worker `6f7be98d` 21:08:47Z]`: WAS one pregame line per (player, market), 3-5 board rows matched per build (49 of 21,022 live props joined 09-17..09-27). NOW (live-odds-worker `8acfd9a1`, 21:56:30Z): points, rebounds and assists on a negative-binomial remainder over a game-state remaining-minutes model; threes on the negative-binomial over the projection's minutes; nothing prices on a normal; half-point line grid for points, rebounds, assists; the displayed live projection is the priced centre. Held-out September worst line-level gap (rotation): rebounds 3.1, assists 3.5, threes 5.9 pp; points 7.1 (not a clean holdout). Threes rate shrinkage toward pregame FAILED the September holdout and is not shipped. Points: the projection-minutes count variant lost Brier on September and was rejected; the GAME-STATE-minutes variant beat the normal on both axes (Sep 9.4 -> 7.1 pp rotation, skill +0.429 -> +0.471) and shipped -- but September also chose it, so 09-29 is its first clean test. The first live reading is owed (09-29 games). Reproduce with `scripts/fit_wnba_live_count_remainder.py`. NFL/NCAAF: no live prop probability exists.

## [settlement-autorun-live-settles-zero] THE EVALUATION-SETTLEMENT AUTORUN WAS LIVE ALL ALONG AND SETTLED ZERO — the switch was never the blocker, the JOIN was; fixed on main and live `[2026-09-08, lane restore-measurement, substrate render]`

- **Read from the service, not the ledger** (env snapshot 19:24:58Z; `/api/ops/evaluation-settlement/status`): refresh-worker carries `EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN=true`, `EVALUATION_SETTLEMENT_LOOKBACK_DAYS=7`, and the interval key PRESENT BUT EMPTY (so the 06:00 CT daily gate holds). The autorun ran 2026-09-08 11:14:12Z, state completed, error none — and **settled 0 of 29,630** (`unmatched_no_key_match` 23,080, `unmatched_no_graded_rows` 6,550) with MLB graded rows 8-15/day and soccer up to 343 available. The audit's "off by decision" was read from `render.yaml`; the live env said otherwise.
- **Cause, from one synthetic game built on the real grader shape:** record keys `{"823983","home ml","laa","moneyline"}` vs graded-row keys `{"home","sea @ laa home ml"}` — empty overlap by construction (gamePk dropped by `graded_outcomes`, side spelled differently, club a tri-code vs a title substring). **Fixed `5e84b758`** (`settlement_identity.py`: game id first, canonical club + side within the fixture second, loose overlap last; a record never settles against a different game; `unmatched_no_key_match_reasons` split five ways; `pending_by_sport` added). **LIVE on refresh-worker `aedb66c9` 19:58:07Z; first settled run expected ~11:00Z 2026-09-09** — until that `epoch` postdates the deploy, no number here is a result.
- **WNBA/NFL/NBA/NHL show NO `graded_rows_available` entry because the 7-day ledger held no PENDING records of those sports** (the grader is only called when one exists) — a producer question for the board-state recorder, not a grader gap. `pending_by_sport` now answers it directly.
- **Scope:** `EVALUATION_SETTLEMENT_SPORTS=mlb,wnba` set on refresh-worker (WP7 `3d08b860`; absent = all graders). Each lookback date is a 250-350 MB chunk; widen shard by shard, reading memory between.
- **Segment settlement exists now, all five sports** (WP1/WP2, on `aedb66c9`): resolvers grade first1/3/5, q1..q4, h1/h2 from linescores (MLB feed_live; WNBA quarter sidecar `linescores_<date>.json` written beside the final box — sidecar exists only after the next post-deploy build; NFL/NCAAF ESPN linescores persisted by the pollers; soccer halves from the summary header). A missing actual refuses `segment_actual_unavailable:<seg>`; `segment_refusal` (22b82428) stays the fallback. **Live scorer contract 3** grades totals/spreads on the point-forecast rule, quote-age bucketed; do not pool accuracy history across the 2→3 boundary.
- **Feedback multipliers are GATED** (`feedback_sample_gate`, floor 50, `SYNDICATE_FEEDBACK_MIN_SAMPLE`): production line 20:04:18Z `feedback_gated={"min_sample": 50, "sample_size": 0, "sport": true}`. They used to be inert only by recency (14-day chunk window last written 07-21) and would have switched on ungated.

**UPDATE `[2026-09-17, lanes settlement-final-score-grader + model-scorecard-cron, session 1628e558]`: THE 14.2% WAS A *MARKET* GAP, NOT A JOIN GAP -- FIXED AND LIVE.** Baseline read 12:00:34Z: settled **1,388 of 9,807 (14.2%)**, `game_not_graded` **6,815**. Cause, measured on web: `_mlb_graded_rows_for_date` takes the season card's `all_settled_rows`, which over 09-11..09-16 is **4,642 rows, every one carrying `game_pk`, markets = hitter/pitcher props plus ONE `ml` pick per game, and 0 totals / 0 run line / 0 segment rows**. All five `unmatched_samples` are totals overs on games that ARE in the graded index, so `game_not_graded` named the wrong thing: the game was graded, the market was not. Shipped (`89d43bfb`, `050204cd`, live on refresh-worker `5cf06987` 17:10:04Z): MLB graded from FINAL SCORES (totals at any line, run line incl. alt, both ML sides, first1/3/5), postponed / sub-9-inning / unknown-segment / ambiguous refusals, the reason split into `game_absent` + `market_not_graded`, one read and one crash-safe batched rewrite per ledger date (temp + fsync + `os.replace`, tail re-copied until stable). Offline replay: **5 of 5 samples settle, 0 of 5 before**; local benchmark 100 settlements on a 48 MB chunk **25.6 s -> 0.88 s**. `EVALUATION_SETTLEMENT_SPORTS` is still `mlb,wnba`; nfl -> ncaaf -> soccer widen one per daily run (user decision), owed to scheduled task `settlement-and-scorecard-morning-reading-0918`. The >= 60% target is a PREDICTION, not a reading.
## [ledger-and-primary-tree] — MEASURED 2026-09-02, this machine

**The primary shared tree is at `origin/main` (`a44dd4bf`), 0 behind / 0 ahead**
— first parity in 139 commits. Verified by `merge-base --is-ancestor`, not by
reading the log.

- **`LEDGER OVER BUDGET` in the session digest can be a STALE CHECKOUT.**
  `session-start.sh` stats `.syndicate/*` in whatever tree you started in. On
  2026-09-02 it reported `lanes.md 246KB>234KB, learnings.md 286KB>273KB` while
  `origin/main` held 148KB and 270KB, both under cap. **Read
  `git show origin/main:<path> | wc -c` before acting on that warning.**
- **learnings.md cap RAISED 280,000 -> 400,000** in `.claude/hooks/session-start.sh`.
  The old "+15% headroom" was consumed in under a day (240,442 -> 278,051,
  ~3KB/hour). Sizing rule now: the compacted floor plus the UNCOMPACTABLE
  WORKING SET, because `compact_learnings.py` compacts strictly BEFORE its
  cutoff, so one to two days of rules are never compactable.
- **Current, at `origin/main`:** state 89%, lanes 62%, learnings 72% of cap.
- **The trim tools' printed `cap 120000` is a REPORTING DEFAULT** (`--cap`), not
  the enforced budget. They will say `*** STILL OVER ***` on a file that is
  comfortably under the real cap. Do not act on that line.
- **Merging a stale branch RESURRECTS archived lane blocks** — 19 of them here,
  auto-merged with no conflict. Re-run `trim_lane_blocks.py --apply` after any
  such merge and check for lanes with two blocks. Rule in `learnings.md`.
- **THE `cap 120000` TRAP FIRED AGAIN, on the session that wrote the line above
  `[2026-09-02]`.** A session quoted `lanes.md` as "173% of cap" and then "1.26x
  over", and used that to justify two trim passes. The enforced budget is
  `session-start.sh:270` — **`lanes.md:240000`, `state.md:750000`,
  `learnings.md:400000`**. At its worst that day the file was **183,062 B = 76%
  of its real cap**, and no digest ever emitted `LEDGER OVER BUDGET`. The trim
  was still worth running — 14 blocks were genuinely duplicated across
  `lanes.md` and `lanes_history.md` — but the STATED reason was wrong twice.
  **Read the threshold from the ENFORCER (`session-start.sh`), never from the
  reporter.**

## [ledger-precommit-guard] LEDGER COMMITS ARE GUARDED AT TWO LEVELS — VERIFIED 2026-09-02

**A stale-tree ledger commit is now refused by git itself**, not only by the
PreToolUse hook. `376bfa94` — a kalshi CODE commit carrying a ~90-commit-stale
`lanes.md` — reverted a trim pass eight minutes after it landed. Both existing
predicates passed, correctly: the commit ADDED blocks, and **a deletion is
invisible to any predicate that looks only at what is present.**

- **The predicate:** a block VERBATIM in upstream `lanes_history.md` and absent
  from upstream `lanes.md` is being un-archived — which only happens when the
  committing tree is behind. `resurrected_blocks()` in
  `.claude/hooks/ledger_invariants.py`; BOTH guards import it, never restate it.
- **What it deliberately does NOT use**, both measured against the live ledger
  first and both would have blocked honest work: **SAME SLUG** (36 slugs live in
  both files — history holds SUPERSEDED blocks of lanes still alive, 18 of them
  OPEN) and **SAME HEADER** (24 match where only 14 bodies do).
- **`core.hooksPath = .githooks`**, set on this clone — one setting, all 48
  worktrees. `.githooks/pre-commit` + `.githooks/ledger_precommit.py`;
  `scripts/install_git_hooks.py --apply` installs it and REFUSES if `.git/hooks`
  holds real hooks, which `core.hooksPath` would silently disable.
- **It reads `git show :<path>`**, which resolves against `GIT_INDEX_FILE` — the
  TEMPORARY index of a `git commit -- <pathspec>`, the exact shape that clobbered.
- **FAILS OPEN in every direction.** No python, no checker, a crash, an
  unreadable index — all exit 0. Only an explicit exit 1 blocks.
- **IT INSTALLED INERT.** Worktrees sit at many commits, so the checker meets OLD
  `ledger_invariants.py` whose `violations()` takes `(rel, text)`; the 3-arg call
  raised `TypeError` and the blanket `except` swallowed it. Now degrades to the
  2-arg call — measured in the primary tree, **0 violations before, 2 after.**
- **COVERAGE IS PARTIAL and fills in as trees update.** A worktree without
  `.githooks/` runs no hook at all; one with an old `ledger_invariants.py` gets
  only the two original predicates. `--no-verify` and
  `SYNDICATE_ALLOW_LEDGER_COMMIT=1` bypass by design — this is a guardrail, not
  an enforcement boundary.
- **Prior art:** `[ledger-and-primary-tree]` already recorded that merging a
  stale branch resurrects archived blocks (19 of them). Its remedy was MANUAL;
  this makes refusal automatic.

## [replay-diff-gate] A PRODUCTION DAY NOW REPRODUCES OFFLINE, 0 MISMATCHES — and two board blocks provably CANNOT `[verified 2026-09-02, lane m625-replay-diff-gate, commits d8caea14 + 9dad0881, NO DEPLOY]`

`py -3 scripts/replay_diff_gate.py --date 2026-09-01` -> **PASS**, mirror
manifest `8d5c42ba8cb18c34`, against production's own `book_grid_2026-09-01.json`:
**280,840 leaves exact, 58,335 clock-derived fields within 0.1s of one shared
3.6s offset, 0 mismatches**, 0 outbound attempts. Runs the REAL
`run_refresh_worker:_run_book_grid_artifact_tick`. Re-verified from a CLEAN
CHECKOUT of `origin/main` after pushing. Full evidence:
`.syndicate/findings_2026-09-02_m625_replay_diff_gate.md`.

- **THE GATE HAS BEEN OBSERVED TO FAIL.** `--perturb` drops ONE line from the
  163 MB tick tape; it fails on exactly 8 fields.
- **NO_FIXTURE IS NOT A PASS.** `migration_gate.py --replay-date <D>` prints
  `Replay-diff: UNKNOWN`; its `ok` uses `is not False`. `--require-replay` makes
  the unknown case fail.
- **RUNNING A WORKER TICK LOCALLY CAN WRITE TO PRODUCTION.** The tick calls
  `publish_hot_artifact` (`run_refresh_worker.py:4753`), an HTTP POST onto web's
  disk. Anyone replaying a worker entrypoint with a live `ADMIN_TOKEN` pushes a
  locally-built artifact into production. The gate strips credentials AND denies
  every socket; the credential strip is what actually fired
  (`SKIP_NOT_CONFIGURED url_set=False token_set=False`).
- **PICK THE REPLAY DAY BY ITS PRODUCER COMMIT.** refresh-worker took **465
  successful deploys in 21 days**; of nine consecutive MLB dates only
  **2026-09-01** was built by `e4a471c0`. Replaying 2026-08-29 emitted
  `by_quote_age`/`fresh_quotes_only`, fields production's artifact does not have
  — the diff was measuring code drift, not correctness.
- **THE CLOCK IS AN INPUT.** Frozen to production's own `generated_at`, which
  then matches to the microsecond and is left CHECKED as the assertion the
  freeze took. One constant 3.6s residual, production stamping after the pivot.
- **TWO BOARD BLOCKS ARE NOT VERIFIABLE OFFLINE BY ANY TOOL, and this is an
  artifact-design gap, not a harness limit.** `data_root()/live/mlb_live_lens.json`
  is **NON-DATED and mutable** — no historical value exists — and web's disk
  holds **zero** files matching `live/*` (two reads 45 min apart) though the
  pattern IS allowlisted (`artifact_publisher.py:885`). It is the single cause
  of every remaining difference: **167 of 167** rows whose `projection` differs
  read `game.state = live` where production reads `pregame`, matching
  production's own `transitions: {"live->pregame": 229}`. Likewise
  `game_state.chips` needs D+1's slate while D's grid is built DURING D+1
  (`D+1 settled first` FALSE on **9 of 9** dates). **Until the live-lens
  snapshot is DATED or archived per tick, the board's live-state correction —
  229 rows on that day — cannot be checked after the fact.**
- **ONE `names_only=1` CALL INVENTORIES THE WHOLE HOT SET: 33,221 files /
  13.97 GB in 13.0s**, 2.8 MB of JSON, no file opened (`ops.py:2239-2260`). And
  a narrow `pattern=` costs EXACTLY the same as none — the handler globs all 168
  patterns first and filters after (`ops.py:2240-2248`). Take one inventory and
  filter locally; ten per-family queries are ten full walks.
- Mirror root: `SYNDICATE_MIRROR_ROOT`, refused inside the git tree or under
  OneDrive. `mirror_manifest.py` claims only transfer integrity plus a local
  sha256 — `names_only` returns no hash and no endpoint does, so it is NOT a
  claim that production's bytes equal ours.

## [lane-ledger-conflict-guard] THE LANE CHECKER USED TO PASS A FILE WITH CONFLICT MARKERS IN IT `[fixed 2026-08-30, `10f45a0c`; scope MEASURED 2026-08-31T02:5xZ]`

MEASURED: `.syndicate/lanes.md` sat `UU` in the shared tree from an unfinished
stash pop — markers at 3724/3778/3966 — and `scripts/check_lane_invariants.py`
printed **INVARIANTS HOLD**. It parsed BOTH sides as real lanes, so one lane
existed twice and read as two legitimate blocks rather than as corruption.

**Why that was worse than no check:** this is the script a session runs BEFORE
committing the ledger, so its green is the reassurance that precedes writing the
damage in. Three OPEN lanes (`venue-first-market-universe`,
`exchange-join-refusals`, `ncaaf-market-basis-picks`) existed ONLY on the stashed
side — zero copies in HEAD, zero in `origin/main`. Resolving the other way would
have dropped them to zero copies anywhere.

**Now:** any line starting `<<<<<<< ` or `>>>>>>> ` is refused BEFORE parsing,
with exit code **3** and every marker line named. A conflicted file is not a
ledger with violations, it is two files, so every downstream count is
meaningless — "cannot be checked" is a distinct answer from "failed".
`=======` is deliberately NOT a trigger: a markdown setext H1 underline is a run
of `=` on its own line. Verified both ways — the live 54-lane ledger still exits
0; a conflict spliced at line 3725 exits 3.

**THE OUTCOME WAS FINE AND THE TRIGGER IS STILL UNKNOWN.** The conflict was
resolved correctly by someone (strict union: `+153/-0` vs `origin/main`, all
four lanes once). But `stash@{0} "autostash"` was created 2026-08-29T16:24Z and
nothing explains what made it or what popped it — `rebase.autoStash` and
`merge.autoStash` are both UNSET repo-wide. It can recur.

**Do not trust `.syndicate/lanes.md.CONFLICTED.bak`** — measured 0 markers, 54
headings, all four lanes once. It is the RESOLVED file misnamed; the
pre-resolution state was never captured.


**WHAT IT CATCHES AND WHAT IT MISSES — MEASURED 2026-08-31T02:5xZ, on a real
failure.** A merge that produced NO conflict markers duplicated four lane blocks
in `lanes.md` and shipped as `48cc0770`. Run against that exact file,
`check_lane_invariants.py` **exits 1**: `VIOLATED: 1 contested file(s)`,
`pipeline/intelligence_state.py held by: layer2-cap-raise,
polymarket-yes-leg-binding`. **The checker was not blind — it was not run.** The
duplicate re-parented a claim set (`_claims` binds `- Files:` paths to the
nearest preceding header), and re-parenting surfaces as a contested file, which
is exactly what the existing check tests.

**The residual gap is the harmless half.** A bare duplicate `### <slug>` header
carrying no body claims nothing, so nothing is contested: injecting one gives
**exit 0, `INVARIANTS HOLD`**, with the lane simply counted twice. So the tool's
guarantee is "no claim has two holders", NOT "each slug appears once" — read its
green that way. A duplicate header is worth removing on sight, but only the
claim-bearing kind is load-bearing, and that kind IS caught.

## [settlement-resolver-coverage] SETTLEMENT: NFL CAN BE GRADED, NCAAF IS WIRED-BUT-UNVERIFIED, and three sports still cannot settle a bet `[verified 2026-08-28T03:59:18Z, lanes nfl-settlement-resolver / ncaaf-settlement-resolver]`

`paper_settlement._default_resolver` had builders for mlb/wnba/soccer only. NFL
orders returned `no_resolver_for_nfl` forever — measured 2026-08-28T02:50Z,
**6 of 21 orders on that slate (29%)**.

**VERIFIED, NFL** (refresh-worker `5a5efa8d`, read 03:59:18Z): `no_resolver_for_nfl`
**16 -> ABSENT**, `BET_STATUS resolved` **98 -> 114** (+16, exactly the count that
disappeared), `SETTLED 08-27 graded` **2 -> 9**. Two stages were needed, not one:
`nfl/live_game_state.py` fetches ESPN at call time and is keyed by
`(season, week, seasontype)`, so `scripts/poll_nfl_live_state.py` is the producer,
date-keyed and persisted through `refresh_state_store` (settlement runs on
refresh-worker; Render cannot share a disk between services).

**NOT VERIFIED, NCAAF** (refresh-worker `234c9e81` live 15:07:01Z): the counter
`no_resolver_for_ncaaf` was NEVER non-zero, because NCAAF orders have not reached
the ledger — so its absence is not evidence. Only no-harm is measured. Its join is
registry-backed, NOT `teams_match`: `_alias_map("ncaaf")` is `{}` and the fallback
heuristic matches "Michigan" to "Michigan State". `ncaaf_team_registry` holds 684
teams, 2,342 keys, and REFUSES the **128 ambiguous** ones (`tigers` names 25
teams); on the live 2026-08-29 ESPN slate 16/16 names resolved. Scheduled task
`verify-ncaaf-settlement-593` (daily 08:25 CT) reports PENDING rather than passing
on a quiet log.

**EVERY TRADED SPORT HAS A PAPER RESOLVER `[verified on the fleet 2026-11-03, lane college-basketball-settlement]`: `ncaab` + `wncaab` added (`bet_status_ncaab` / `bet_status_wncaab`, `6af0a1ce6`, refresh-worker 11-02 20:35Z); 6 of 6 11-02 NCAAB paper bets graded equal to ESPN's finals; the pinned missing set is EMPTY. No WNCAAB paper bet has existed yet, so that path is code + tests only (todo #755 (a)).** Before that, `_default_resolver` gained
`nhl` (`bet_status_nhl`, 09-19) and `nba` (`bet_status_nba`, 10-24). Pinned by
`tests/test_paper_settlement.py::test_the_traded_sports_WITHOUT_a_resolver_are_pinned...`,
so adding a sport to the board without a resolver now FAILS instead of quietly
demonstrating the bug. Pinned is not fixed. **NBA quarter/half GAME LINES grade off the daily ESPN linescore
(`#745`, main `aa8dd3c6`, NOT on the fleet at 20:4xZ 10-29):** read-only fleet dry run graded 15/15 archived
period rows and moved no other reason. Overtime follows each book's house rules (q4 includes OT at DraftKings
only; h2 at all four books read). Segment player props still refuse `actual_is_full_game_not_<seg>`.

## [execution-ledger-lost-live-rows] 30 LIVE FILLS PLACED 2026-09-01..09-04 ARE MISSING FROM THE EXECUTION LEDGER, BY DESIGN NOT RESTORED — correct any ROI, settlement or CLV analysis over those dates by hand `[recorded 2026-09-16, user decision "Record the gap, don't restore"; lane execution-ledger-live-trim]`

**What happened.** Before `a2a1fa32` the ledger's 5,000-record cap dropped the OLDEST rows regardless of mode, so live fills were evicted along with paper. The fix (only `paper` rows are ever dropped) is live on every service and verified: refresh-worker 377 `TRIMMED` lines and live-odds-worker 29, all `dropped_by_mode={'paper': N}`, 0 live rows dropped (to 2026-09-16 13:58Z).

**The money is not lost; the RECORD is.** The fills happened at the venues and the venue balances already reflect them. What is missing is their ledger rows, so anything computed from the ledger or the served live book over 09-01..09-04 undercounts these orders.

**Why not restored `[user 2026-09-16]`:** nothing can write ledger rows (the reconciler's orphan scan is report-only by deliberate design), 12 of the 20 Polymarket rows have no contracts/market/stake left in logs, and Polymarket's reconciler reads per order (`coverage=per_order`), so its orphan scan cannot see them at all. Restoring would need new code and two deploys to the live-order worker for analytics only.

**Kalshi, 10 fills, $55.73 incl. fees** (idempotency key, ticker, contracts @ price, stake, date): `e8f428191e6e7fe4619b6fb7` KXMLBTOTAL-26SEP011840TORCLE-7 over 6.5 8 @ 0.51 stake 4.55 (09-01); `5588591618c12ce924e460c0` KXMLBSPREAD-26SEP021940DETMIN-MIN2 home -1.5 3 @ 0.35 stake 1.31 (09-02); `4b7f70492ec2b49efd1da77c` KXMLBTOTAL-26SEP021540PHIAZ-6 over 5.5 10 @ 0.35 stake 3.88 (09-02); `0ddcbeb1087243302e6af69b` KXMLBTOTAL-26SEP021940MIAKC-9 under 8.5 19 @ 0.46 stake 9.03 (09-02); `b5c619d43febeecc16993e8d` KXMLBTOTAL-26SEP021940MILCHC-9 under 8.5 11 @ 0.49 stake 5.57 (09-02); `7a751f80634b54e1c51cc0fc` KXMLBTOTAL-26SEP022210STLLAD-8 under 7.5 12 @ 0.46 stake 5.78 (09-03); `7cd3ecdf3875c6838165c40d` KXMLBTOTAL-26SEP022138NYYLAA-5 over 4.5 19 @ 0.5 stake 10.12 (09-03); `ffd3ed75e9e0b14d6e30be8e` KXMLBTOTAL-26SEP031235SFPIT-9 under 8.5 19 @ 0.45 stake 8.71 (09-03); `92860aac7abf94b13ab6704f` KXMLBTOTAL-26SEP042210ATHSEA-8 over 7.5 12 @ 0.46 stake 5.96 (09-04); `ff62fde8eb851cfcf65bc57d` KXMLBTOTAL-26SEP042005TBTEX-9 under 8.5 5 @ 0.51 stake 2.59 (09-04).

**Polymarket, 20 fills.** Full detail for 8: `C7CNYDJV4KDH` tsc-mlb-bal-col-2026-08-31-10pt5 NO 5.04 @ avgPx 0.5000; `C7YJT13SEM9F` aec-mlb-ath-tex-2026-09-01 YES 5.35 @ avgPx 0.3350; `C8292W0ATMA3` tsc-mlb-phi-az-2026-09-01-7pt5 NO 4.11 @ avgPx 0.6500; `C84V9M1Z6MCK` tsc-lal-ala-osa-2026-09-06-2pt5 YES 15.76 @ avgPx 0.3700; `C8GBQRTHMMW0` atc-eflch-bur-mid-2026-09-02-bur YES 3.53 @ avgPx 0.3100; `C8ZAFJ9S6MW0` atc-lal-rso-cel-2026-09-03-cel YES 4.86 @ avgPx 0.2200; `C9B0G201JMVG` aec-mlb-stl-lad-2026-09-03 YES 5.26 @ avgPx 0.2800; `C9CHPYTAJMVG` aec-mlb-ath-sea-2026-09-03 YES 5.84 @ avgPx 0.2450. Id, side and fill price only for 12 (logs expired): `C4N3GPYA4GNQ`, `C5Z80VJKYKDK`, `C7A2NRX2EKDF`, `C7CEAC90MKDD`, `C7CEAP1SRKDM`, `C7CG2G8CCKDK`, `C7CGCT7PTKDN`, `C7CX3YKB4KDN`, `C7G9F92G8KDD`, `C7GA29PGCKDD`, `C7WAS5YB4MCS`, `C7V7H872JMA6`. Stake for the thin rows is unknown; read it from the venue by order id if an analysis needs it.

**Correction recorded with this:** `C7CNYDJV4KDH` was called "never filled" in lane `polymarket-no-fill-booking-audit` (2026-09-15). The venue ORDER_STATE read the same day says `ORDER_STATE_FILLED`, 5.04 contracts at avgPx 0.50, `tsc-mlb-bal-col-2026-08-31-10pt5` Under. It filled; its row was trimmed like the others.

**How to use this:** before trusting a ledger-derived number that includes 2026-09-01..09-04, add these 30 orders back or state the undercount.

## [execution-ledger-archive] THE EXECUTION LEDGER'S RECORD CAP (3,000) MOVES ROWS TO A DISK ARCHIVE; FULL-HISTORY READERS READ BOTH `[verified on the fleet 2026-10-08T17:01Z; 24h reading 2026-10-09T18:55Z, lane execution-ledger-keyvalue-growth CLOSED GOAL MET, a4259073]`

- `reports/intelligence/execution_ledger.json` (keyvalue) holds at most `_MAX_RECORDS=3000` rows (was 5000). Over the cap, `_trim_to_cap` takes SETTLED paper rows first, then ungraded paper; live rows are never trimmed. The rows are appended to `reports/intelligence/execution_ledger_archive/orders_<YYYY-MM>.jsonl` (plain disk under SYNDICATE_REPORTS_ROOT, shared by all three fleet roles, in the daily data backup) BEFORE the SET; a failed append keeps them in the document (`LEDGER_ARCHIVE_FAILED`).
- Measured 24h (2026-10-08T17:01:11Z -> 10-09T18:55:42Z): document 3,000 / 3,664,863 B (44% of 8,388,608); archive `orders_2026-10.jsonl` 2,349 rows == sum dropped over 365 TRIMMED, 0 duplicates; `full_history_orders()` 5,349; 0 KEYVALUE_WRITE_REJECTED, 0 LEDGER_ARCHIVE_FAILED over 442 KEYVALUE_WRITE_LARGE. Paper inflow ~600 orders/day.
- **Read history with `execution_ledger.full_history_orders()`**, not `_load()`: paper_settlement all-time summaries + credibility sample, the paper page, `ledger_summary(date)`, ops execution summary, the scorecard, both fitters do. `_load()` is the operational window (~4 days of paper). `apply_segment_regrade` still matches `_load()` only.
- An ungraded row that is archived can never be graded. 0 archived so far, BUT at 18:55Z 10-09 ungraded paper 2,438 + live 552 = 2,990 of 3,000 (ncaaf 2,028, nfl 144, wnba 93, soccer 65, nba 55, mlb 52): only 10 settled paper rows remain, so the next trims archive UNGRADED paper. Driven by the NCAAF grading backlog (leads.md 2026-10-08) -- now urgent.

## [execution-ledger-cross-service-race] THE MONEY LEDGER IS WRITTEN BY THREE SERVICES, AND SINCE 2026-09-11 EVERY WRITE IS ONE COMPARE-AND-SWAP (#656); the lost-update history is below `[CAS verified on production 2026-09-11T03:36Z, lane execution-ledger-cas; history verified 2026-08-28, lane portfolio-venue-and-side-integrity]`

`execution_ledger._persist` does a blind whole-document `write_json_file` — no
lock, no compare-and-swap, no merge. **refresh-worker** (settlement, grading)
and **live-odds-worker** (order placement, venue reconciliation) both `_load()`
the entire ledger, mutate their own copy, and write it back. Last writer wins,
with whatever it happened to load.

**MEASURED, from the two services' own `KEYVALUE_WRITE_LARGE` sizes:**

    refresh-worker  17:40:43  1,271,141   commit path
    refresh-worker  17:40:46  1,275,216
    refresh-worker  17:40:47  1,276,178   <- paper_settlement.py:542, 08-26 graded=8
    refresh-worker  17:40:48  1,276,296   <- paper_settlement.py:542, 08-23 graded=1
    live-odds-worker 17:41:00 1,268,265   <- 12s later, 8,031 bytes SMALLER
    live-odds-worker 17:41:02 1,268,265
    ... held at 1,268,265 for TWELVE MINUTES, then grows from its own orders

**The ledger went BACKWARDS by 8,031 bytes.** live-odds-worker's snapshot is
smaller than refresh-worker's write at 17:40:43, so it was holding a copy loaded
before that entire burst and wrote it back over the top. The 9 grades and every
`grade_check` memo from that settlement pass were discarded.

**HOW IT WAS FOUND, and the symptom is the thing to recognise again.** Two WNBA
totals reported `graded=8` for 2026-08-26 in the log while the served payload
showed **zero** live rows changing outcome across that pass. I spent three wrong
theories on "what filters these rows before the resolver" before running the
deployed predicate chain against the real records: `outcome` falsy,
`status='filled'`, `mode='live'`, age 42.8h/45.2h against a 24h grace — **they
pass every filter and reach the resolver.** Nothing filters them. They were
graded and the write was clobbered.

**SO THE DIAGNOSTIC SIGNATURE IS: a `SETTLED ... graded=N` line with N>0 and no
corresponding outcome change on the served payload.** Not a resolver problem.
Check the ledger write sizes across both services before touching a resolver.

**SCOPE — this is not about WNBA and not about settlement.** Any write to this
ledger from either service can be lost: a grade, a `grade_check`, a
reconciliation, a fill. It is the record of real money. `#600`.

**FIXED AND DEPLOYED — `f66c7441`, three-way merge in `_persist`. All three
services on `a36e3c1a` 2026-08-28 ~18:57Z; web on `89678782` 19:09Z.**

**DEPLOY-VERIFIED, PARTIAL.** The ledger stops going backwards: 18:55-18:57 runs
`1,295,990 -> 1,298,163` monotonic ACROSS the service boundary, against the
`-8,031` step that started this. `last_blind_write` is readable on
`/api/ops/execution/ledger-summary` and reads `None`.

**`last_blind_write` CANNOT READ ANYTHING BUT `None` IN PRODUCTION, so its null is NOT evidence**
`[corrected 2026-09-10 from code; found by lane execution-ledger-cas, confirmed by lane write-ahead-build-refusal]`.
- The field is set only when `_load()` raises inside `_merge_onto_current`.
- `_load()` cannot raise. `refresh_state_store.read_json_file_result` catches every read failure on BOTH
  backends (keyvalue and disk) and returns `(None, False)`, and `_load` turns `None` into an EMPTY ledger.
- So the `LedgerError` "refuse rather than look empty" path is dead in production.
  `test_an_unreadable_ledger_refuses_rather_than_looking_empty` passes only because it monkeypatches
  `read_json_file` to raise.
- A read failure during a persist is therefore a SILENT near-empty write, not a stamped blind one.

**`LEDGER_MERGE` HAS FIRED, AND THE MERGE IS NOT ENOUGH** `[measured 2026-09-10 off the 2026-09-04
logs, lane write-ahead-build-refusal]`.
- It fired as `concurrent=6` on live-odds-worker at 18:27:21Z, and as `concurrent=1` and `=2` on
  refresh-worker at 18:27:13Z and 18:27:24.508Z.
- The merge's fresh read and its SET are NOT atomic. They are ~0.3-0.5 s apart at 2.7 MB. A SET that
  lands between them is overwritten by the late writer's stale copy of every row it kept.

**The mechanism:** `_load()` captures a fingerprint per order, and a row the writer did not touch is left
to whoever did, as of the merge-read. A per-order upsert would NOT have fixed `#600`, because the stale
writer held every graded order.

**GUARANTEE, CORRECTED 2026-09-10: DIFFERENT ORDERS STILL CLOBBER** when a SET lands inside another
writer's merge-read→SET window. Measured 2026-09-04, three different orders in 1.1 s:
- Paper order `4aa69211…` lost its fill to live-odds-worker's 24.160 SET.
- Paper order Q was dropped by live-odds-worker's 25.083 SET.
- Live order `6bc5617c…` was reverted to `submitted` by refresh-worker's 25.228 SET. That froze both venues
  for six days.

The witness is paper rows stuck at `submitted`. Counted in the `paper:paper` bucket alone that was 13
across 09-06..09-11; across ALL paper buckets it is 24, and 37 over 08-29..09-11 `[re-counted 2026-09-10T22:31Z,
unchanged at 2026-09-11T03:26Z]`. It is an upper bound, since a crash mid-`place_order` leaves the same
shape. `2914b6c7` stops a refused BUILD from writing a row.

**THE SENT-ORDER EXPOSURE IS CLOSED BY A CAS IN `_persist`, DEPLOYED ON ALL THREE WRITERS**
`[2026-09-11, lane execution-ledger-cas, todo.md #656, de8a3f2a]`.
- The unchanged three-way merge now runs inside `refresh_state_store.compare_and_swap_json_file`: WATCH,
  merge, MULTI/SET/EXEC, and a WatchError re-reads and re-merges. The merge re-read is strict, and a
  blind fallback from an empty baseline is refused.
- web since 2026-09-10T23:19:34Z. Its CAS line is owed, because web writes only on operator actions.
- live-odds-worker since 03:22:35Z: `LEDGER_CAS_ACTIVE backend=keyvalue` at 03:23:41Z, from
  `reconcile_live_orders`. That is a committed WATCH/MULTI/EXEC on production Redis 7.2.4.
- refresh-worker since 03:24:50Z, by lane `nfl-layer2-kalshi-identity`'s deploy of `5767e3ac`, which
  contains the CAS by content. `LEDGER_CAS_ACTIVE` at 03:36:13Z was its first ledger write after boot.
  25 landed SETs followed by 03:37:27Z, from paper placement (`execution_ledger.py:1351 <- :1496`)
  and `paper_settlement.py:543`.
- **Collisions CAUGHT: 7 by 2026-09-11T13:41Z** `[verified]`.
  - refresh-worker 4 (05:15:11, :18 and :24, then 09:56:05Z).
  - live-odds-worker 3 (05:15:17Z `conflicts=1`, 05:15:26Z `conflicts=2`).
  - Six fell in one 16 s window with both workers writing: the 2026-09-04 shape. Each is a write the old
    code would have overwritten.
  - 0 `LEDGER_CAS_EXHAUSTED`, 0 `MERGE_READ_FAILED`, 0 `LedgerError`.
- **Size: BOUNDED.** The document is at the 5,000-record cap, at 1,192 B/order. That is 5,960,805 B,
  71% of the 8,388,608 B refusal ceiling (`SIZE_WARNING` 2026-09-11T03:30:23Z). `TRIMMED` drops the
  oldest rows, so any count summed over dates can fall as old dates leave. Read stuck rows per date.
  **The trim is also eroding SETTLED history, which sizing reads** `[verified 2026-09-11, lane nfl-prop-grading]`:
  - `SETTLED_SAMPLE` counts ALL-TIME settled decisions over this document, and it feeds `_sample_credibility`
    on every stake. It fell mlb 666 -> 495, nfl 12 -> 4 and wnba 40 -> 23 between 09-10 18Z and 09-11 10Z.
  - `TRIMMED dropped=1` fires about 800 times a day and rising.
  - Raising the cap alone hits the 8 MB ceiling at about 7,000 orders.
  - The fix is a user decision: `deploys.md` 2026-09-11 10:49 CT, `leads.md`.
- **Stuck paper, first window: MET** `[2026-09-11T13:41:50Z]`. 0 new stuck rows across 245 new paper
  orders (09-10: 2 of 595; 09-11: 2 of 468; 09-12: 0 of 132), with live placement in the window.
- **Stuck rows, second window: PAPER MET, LIVE FAILED** `[2026-09-12T16:37:01Z]`. Paper 09-11 2 of 586,
  09-12 0 of 354, 09-13 0 of 36 -- +340 orders and 0 new stuck paper rows, with 31 collisions CAUGHT and
  0 `LEDGER_CAS_EXHAUSTED` / `MERGE_READ_FAILED` / `LedgerError`. But 4 LIVE rows now sit at `submitted`
  (09-11 polymarket 1 of 4, 09-12 polymarket 3 of 8) where the first window read 0, so the close rule's
  "0 live rows stuck on any date" is not met and the lane did NOT close. No line blames the CAS:
  live-odds-worker was `oomKilled` 47 times in the window, once 2 min 25 s after the last stranded
  order was written -- the crash shape named as this verification's upper bound, attributed by timing
  and not by row. web's `LEDGER_CAS_ACTIVE` is still not
  exercised, because there has been no operator write.

The `off != on` 7 of 10 figure is from 08-28 and covers the whole-document clobber only.

**SEVERITY IS HIGHER THAN A LOST GRADE.** `reconcile_live_orders` writes
`reconciled_at` through the same path and the unreconciled gate is a GLOBAL
LATCH (`learnings.md` 2026-08-25: one resting order blocked live placement on
EVERY venue for 32 minutes). A lost `reconciled_at` can re-arm that block.

**CLAIM ATTRIBUTION CORRECTED:** this section first said
`portfolio-ledger-service-split` owns `execution_ledger.py`. It does not —
`check_lane_invariants.claims()` returns NOBODY for that file. Read the claim
map with the tool, not the prose.

## [probability-statistic-ownership] PROBABILITY-STATISTIC OWNERSHIP `[measured 08-15, shipped `2ac3c6bc`]`

- **THE AUDIT'S "TWO DE-VIG ORDERINGS" IS FALSIFIED. In the BOARD/ODDS path
  there is ONE, and `book_grid` is not a second.** `book_grid` never de-vigs — its whole import
  surface from the odds layer is `_implied_probability`, `_line_value`,
  `market_sides_for_quote`. The canonical ordering (`devig` →
  `fair_probability_by_book` → `consensus_fair_probability` median) already had
  both consumers (`layer2_board._fair_by_side`,
  `odds_book_quotes._fair_value_fields`). **Ranked #5's exit criterion was
  already satisfied. Do not re-open it as a de-vig collapse.**
- **What was duplicated is a VIGGED statistic**, hand-rolled in `book_grid` and
  `odds_book_quotes`: mean implied probability across books → a price. It is a
  PRICE-SHOPPING reference, margin-inclusive, and **not** a fair value; it is
  bounded below by zero against the best price by construction. Now owned by
  `opportunity_signals.consensus_vigged_price`. Removes 2 of Tier 3a's 31 copies.
- **Both copies diverged from the owner at the boundary:** p=0.5 → owner
  **+100**, copies **−100**; p∈{0,1} → owner refuses, copies raise
  **ZeroDivisionError**. Reachable, because
  `odds_book_quotes._implied_probability(0)` returns **0.0** rather than
  refusing. **The ±100 flip moves no derived number** — `implied(+100) ==
  implied(−100) == 0.5`, so `edge_vs_consensus_pct` is unchanged.
- **SCOPE, because the line above is easy to over-read:** "one ordering" is
  about the board/odds path only. Sport-local SIM market-anchoring has its own
  de-vig implementations and they were deliberately NOT touched —
  `soccer/features/market_anchoring.py::devig_decimal_odds`,
  `nhl/sim_engine/hockeysim/market_anchoring.py::devig_two_way_home_prob`, plus
  `scripts/backtest_soccer_h2h_calibration.py` and
  `scripts/validate_soccer_vs_market.py`. **The soccer ones are claimed by
  `soccer-model-coverage`.** These are the same engines `state.md` already flags
  as market-anchored and therefore partly circular; unifying them is a modelling
  decision, not a converter cleanup. `[verified 08-15 by repo-wide search with
  `.claude/worktrees/` excluded — those hold full repo copies and triple-count]`
- **Both production copies of the vigged mean are GONE, verified by search:** the
  only `mean_implied` left outside worktree copies is in
  `tests/test_devig_unification.py`, which reproduces the legacy arithmetic on
  purpose to prove valid prices did not move.
- **`edge_vs_consensus_pct` is now ABSENT rather than `0.0` when the consensus
  refuses, and that is verified no-break** across 6 consumer suites (92 green),
  including `tests/test_quote_ref.py`, which asserts the field directly.
  **The only real `book_grid` consumer is `nfl/preseason_cards.py`, reached
  through `read_book_grid_artifact` — an ARTIFACT HOP, so it does not import
  `book_grid` and an importer search cannot find it.** It already tolerated a
  `None` side, because `consensus[side] = None` was reachable before this change
  via the empty-prices branch. `prop_projections`' `consensus` key is a
  different producer's. `[measured 08-15]`
- **`/preflight` now prints the deployed commit of ALL THREE services** (D5),
  degrading a per-service read failure to that row rather than to the gate.
- **MLB prop skill numbers are now OUT-OF-SAMPLE. `D4` CLOSED `[measured 08-15]`.**
  Fitted on 2026-08-01..08-06 (n=1,246), scored on 08-07..08-13 (n=1,241), from
  production artifacts via `/api/ops/artifacts/stream` — **the checkout cannot
  do this** (864 `daily_summary` files, all 05-28..07-12, zero in August).
  Harness validated first: every in-sample figure reproduces the published table
  exactly, so the split reads the same data the module was built from.
  - **6 of 7 in-sample becomes 5 of 7 out of sample, and EXACTLY ONE verdict
    flips — `batter_hits`, the market the module quotes first.** In-sample
    margin **+0.0007**, which is smaller than the 4-dp rounding of its own
    published table; out of sample it LOSES by 0.0081. It never was a result.
  - **The leakage was NOT inflating everything** — four markets IMPROVE out of
    sample (`tb` +0.0256→+0.0313, `rbi` +0.0210→+0.0285, `r` +0.0243→+0.0289,
    `2b` +0.0009→+0.0044). It manufactured a win only where the margin was
    already indistinguishable from zero. **Do not assume the same shape of every
    other backtest here; measure it.**
  - **The BIASED-NOT-BLIND headline SURVIVES.** Correlations fall consistently
    and stay positive (hits .1607→.1487, tb .1523→.1262, rbi .1316→.1156, r
    .1620→.1520, sb .1605→.1322).
  - Each market carries `oos_debiased_beats_baseline` / `oos_margin` /
    `oos_correlation`; the served row's `debias_validation` is `out_of_sample`.
  - `hrr` is still a degenerate constant 0.0 in this window, so its absence from
    `_MARKET_SKILL` remains correct and `unmeasured` remains the truth.

---


### The ±4900 fair-price clamp — web + refresh-worker FIXED. live-odds-worker STILL CARRIES IT. **STILL NOT VERIFIED.**

- **THE WEB-ONLY DEPLOY WAS FALSIFIED IN PRODUCTION** `[measured 08-15 23:10:13Z
  and 23:15:46Z]`. Two triggers, two unrelated slates, both `PRE_FIX_MISPRICE`
  while a fix-carrying web SHA was live: nfl `h2h_3_way` 0.014698 → **+4900**
  (correct +6704); mlb `spreads` 0.009911/0.990089 → **±4900** (correct ±9990).
  `reports/clamp_watch/trigger_20260815T231013+0000.json`, `..._231546+0000.json`.
- **WEB IS NOT THE PRODUCER AND ITS FIX IS STRUCTURALLY INERT.** The block is a
  **backfill** — `if fair_probability is not None and card.get("fair_price") is
  None:` — so a value clamped upstream passes through untouched. Web can only
  act when the field arrives ABSENT. The producer is the intelligence-state
  loop: `SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP` is `true` **only
  on refresh-worker** (`render.yaml:499`).
- **refresh-worker FIXED: `57a437d5`, live 2026-08-16 00:23:04Z** — 0
  occurrences of `max(0.02, min(0.98` across all three files at the live SHA.
  Cut on live `2c14d9ae` (off-main deploy branch).
- **live-odds-worker STILL CARRIES THE CLAMP** on `c4116ab6`. Deferred by user
  decision — it does not run the intelligence-state loop, so it is not the
  producer. `079cc42b` is cut/tested/pushed on `deploy/clamp-workers-on-live`;
  **re-cut on the live SHA first**, that service moved 4× in 100 minutes.
- **STILL NOT VERIFIED** `[reads 08-16 00:24:04Z and 01:30:50Z]`: both
  `no_trigger` (12 then 68 rows, extremes 0.0687/0.8904). Same reading a quiet
  slate gives with the bug fully present. `out_of_clamp=0` is never evidence.
  Both of the real triggers came from **in-play** markets late in games.
- **A CLAIM'S TARGET IS AN INTENTION, NOT A DEPLOYMENT** `[measured 08-15/16]`.
  live-odds-worker's claim advertised clean target `49797f4b` for 45 min; it
  never landed. `c422f79a` then `c4116ab6` landed instead, both clamping.
  Verify by CONTENT at the live SHA.
- Superseded detail: web `e831263e`
  (`dep-da0d8vnlk1mc73fn8ta0`). **Survived two later deploys** — checked by
  CONTENT on each new live SHA (`bb23c8f9`, `8b010dac`): **0/0** occurrences of
  `max(0.02`. `render_deploy.py`'s descendant rule is what protects it.
- **THE FIX IS NOT VERIFIED IN PRODUCTION AND MUST NOT BE RECORDED AS SUCH.**
  The triggering row left the slate during the ~7 min build; the post-deploy
  read was `no_trigger`, which is the SAME reading a quiet slate gave before the
  deploy. **`out_of_clamp=0` is not evidence the fix worked** — that count comes
  from the WORKER's artifact and is independent of this web-side change.
  The watcher is running; **its next trigger is the verification**, and a
  `PRE_FIX_MISPRICE` against a fix-carrying SHA would be a real falsification.
- **BEFORE, measured:** nfl `h2h_3_way` away, JAX @ NO live,
  `fair_probability` **0.007934** published **+4900** vs correct **+12503**
  (off by 7603 pts). **That was ONE row echoed 14x in the payload, not 14 rows.**
- **`check_deploy_safety.py` IS REFRESH-WORKER SCOPED** `[measured 08-15]`. It
  has **no `--service` flag**; its blockers (MLB sim, odds refresh, board build)
  and its `--drain` are all refresh-worker work. **A `NOT CLEAR` from it does
  not, by itself, block a WEB deploy** — web runs **no background loops**
  (`MLB_ENABLE_LIVE_LENS_LOOP`, `SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP`,
  `SYNDICATE_ENABLE_INTELLIGENCE_STATE_BACKGROUND_LOOP` all `false` on the live
  service). Read it, then decide per service.
- **`check_deploy_safety.py` ALSO REPORTS `CLEAR` WHILE JOBS RUN ON THE SERVICE**
  `[measured 08-16 00:13Z refresh-worker, reproduced 00:29Z live-odds-worker]`.
  It returned `CLEAR`, exit 0, "Odds refresh: idle" while that same service ran
  `run_refresh_odds_job.py` → `refresh_odds_sources.py` →
  `build_soccer_artifacts.py --league <X>`. **Gate a worker deploy on
  `safety_rc == 0` AND zero `[JOB]` lines in `deploy_preflight --service <svc>`**,
  re-verified in the same shell command as the POST.
- **Web deploy contention is REAL: 6 deploys in ~50 minutes** from concurrent
  sessions. Landing one took THREE cuts — `render_deploy.py` refused the first
  as a 189-line rollback, Render canceled the second 0.4s after a competing
  deploy started. Budget for re-cutting; never reach for `--allow-rollback`.

### (superseded header, kept for the file/line map) — FIXED IN CODE, ONE THIRD LIVE

- **All three `max(0.02, min(0.98, p))` sites are gone from `main`** (`de0c367f`
  WNBA, `7bb74c95` `layer2_board` + the INLINE copy in
  `pipeline/intelligence_state.py`). All now delegate to
  `opportunity_signals.american_price`. Harness scores each **5/5**;
  `probability_to_american` collapsed **4 behaviour clusters -> 3**.
- **ONLY the WNBA third is LIVE** `[measured 08-15 18:1xZ by CONTENT on
  `1e44e1da`, not by ancestry]`. `7bb74c95` is **committed, not deployed**.
- **The clamp published wrong prices** `[measured 08-15 ~03Z]`:
  `/api/intelligence/query` served 1346 `fair_price` with **24 exactly on ±4900,
  none beyond**; mlb totals under `p=0.992056` published **−4900** vs correct
  **−12488**.
- **`/preflight` on `7bb74c95` = FAIL, and the change is not the problem.** The
  defect is only observable when a slate carries `fair_probability` outside
  [0.02, 0.98], and it does not today (108 rows, p=[0.058, 0.638]). A deploy
  would move 0 → 0. **Do not deploy it as a standalone "verified" fix.**
- **`fair_price` is stamped at SERVE time, not in the artifact** — 0 of 108
  shortlist rows carry it against 1800 served. So this is a **web-only** deploy:
  no refresh-worker restart, no in-flight sim at risk.
- **THE INSTRUMENT EXISTS. Do not re-derive it:**
  `python scripts/watch_clamp_trigger.py --once` (add `--interval 900` to poll).
  Exits **10** on a triggering slate and classifies production from PUBLISHED
  CONTENT — `PRE_FIX_MISPRICE` / `POST_FIX_OK` / `no_trigger`. **`no_trigger` is
  stamped NOT-evidence** in every record. Log: `reports/clamp_watch/`.
  **Its discriminator is the PROBABILITY being outside the band, not the price
  being at ±4900** — `american_price(0.98)` is legitimately −4900, so the naive
  check reports a misprice against correct post-fix output.
- **NEXT:** on a `PRE_FIX_MISPRICE` record, that IS the before-measurement.
  **The user has standing-authorised the deploy on trigger (2026-08-15), and the
  full procedure is `.syndicate/runbook_clamp_deploy.md` — execute that, do not
  improvise it.** `/preflight` is NOT waived; it can fail at trigger time for
  reasons that do not exist now. **The likely outcome is INCONCLUSIVE, not
  success:** the board rebuilds ~every 25 min, so if the triggering row leaves
  the slate before the post-deploy read, `no_trigger` proves nothing — it is the
  same reading the pre-deploy slate gave. Only a match on the recorded ROW
  IDENTITY counts. Until then the fix is correct-and-unproven, which is not the
  same as working.

## [nhl-sim-engine] NHL SIM (hockeysim) — `nhl_sim_input_checklist.py` PASSES, exit 0 `[measured 2026-08-20, lane nhl-model-owner]`
- **NHL LINEUPS NO LONGER DRESS PLAYERS THE NEWS COLLECTOR HOLDS OUT / IR / SUSPENDED** `[verified on the fleet 2026-10-16 4:24 PM CT, bf60a2b2, lane nhl-lineup-status]`: before, 10-13..10-15 dressed 32 such players and 0 played (the collector's OUT right 228/228). `collect.py` removes them before `infer_lines` (DTD stays dressed; switch `SYNDICATE_NHL_LINEUP_STATUS`, absent = ON) and writes `lineup_exclusions_<date>.json`; the first post-fix build excluded 7 and `measure_nhl_lineup_status.py --gate` PASSED (0 dressed-OUT rows). Not in any artifact allowlist; `nhl_sim_input_checklist.py` does not gate this feed.
- **THE NHL PUCKLINE PROBABILITY IS ON THE MARKET HOCKEYSIM PRICES -- home -1.5 / away +1.5, which the grid files at line +1.5 `[verified on the fleet's served board 2026-10-15 21:54:34Z, lane nhl-puckline-orientation, 05dea64e]`.** A spreads row's `line` is the AWAY point (`book_grid._canonical_line`, #262); `nhl/game_projections.py` had matched `line == -1.5` (away -1.5 / home +1.5) and stamped P(home -1.5) there, so the board served P(away +1.5) on away -1.5 (above the sim's own away moneyline in 21 of 21 games 09-30..10-14, lane sim-gap-ev-study; 2 of 2 on 10-15). After: line +1.5 priced 10 of 10 (was 0), line -1.5 0 of 2 with a named refusal, P(home -1.5) > P(home ML) 0 of 10. **NHL spreads rows at line -1.5 from before 21:54:34Z carry the wrong number -- drop them from any sim-vs-market study.** Lead, n=10 on one slate: the sim sits below the fair on home -1.5 in 9 of 10 (mean -4.3 pts) -- possibly a too-narrow margin distribution. Measurement: `deploys.md` 2026-10-15 21:53:40Z.
- **NHL PENALTY-KILL SKATERS ARE DRAWN BY PROJECTED SH MINUTES `[verified on the fleet 2026-10-08 02:53Z, lane nhl-pk-units]`.** calibration_profile pk_usage="minutes" (50910fb3; fleet ff 02:13:30Z, no restart); lineups carry proj_sh_toi (loader derives it as toi - EV - PP for older files). Fixed PK1/PK2 units put PK1 on ~0.88 of PK time; now every unit within +/-0.05 of real. Paired props regular BLOCKS@1.5 -0.00285 [-0.00370,-0.00193], none worse; first served slate (10-08) BLOCKS by unit PK1 1.360 -> 1.155, PK2 0.747 -> 0.871, none 0.458 -> 0.487, total -0.4%. Off switch: pk_usage="units".
- **TEAM POWER-PLAY TIME RUNS ~1.49x REAL IN THE PROPS ENGINE AND STAYS THAT WAY BY DECISION `[measured 2026-10-05..08, lane nhl-pp-time, CLOSED NOT MET]`.** Cause: every committed minor = 120 s of PP (real ~0.73 x 120 s) and the OT branch caps at 0.45. Fix exists on main, OFF: SimConfig pp_time_model="per_minor" + pp_rate_source="recent" (C20 recency rate from the special-teams builder; loader drops it when > 14 days stale) brings PP time to 1.04x, but every tested combination with re-fitted shot/EV/assist/line-quality rates lost to production at the priced lines (latest, held-out Jan-Apr: elite ASSISTS/POINTS@0.5 worse) -- production's rates are tuned around the inflated time. Game lines never read it.
- **NHL SEASON INPUTS ARE IN-SEASON FOR TEAM xG; THE PROPS INPUTS SWITCH ON 2026-11-01 BY DATE GATE `[verified 2026-10-04, lane nhl-season-inputs-in-season]`.** `team_xg_2026-2027.csv` is rebuilt every NHL generation (first written 16:46:48Z, 32 teams; predictions read it). `team_rates_ / team_special_teams_ / player_rates_ / team_elo_` are still the frozen 2025-26 `_latest` files: `inseason_season_inputs.py` (2fe903ca on main; floor 10 games, blocks at the prior) turns on from Nov 1 of each season, env `SYNDICATE_NHL_INSEASON_SEASON_INPUTS` overrides. The fleet carries 2fe903ca since 2026-10-05 14:15Z (1111942f; checked 14:19Z, no props season file yet). Re-measured on the current engine (c29e1271 + de074a80) 2026-10-05: SOG@1.5 Brier -0.00309 [-0.00420, -0.00200], POINTS@0.5 -0.00124, no line worse from November. Production reading owed 2026-11-01.
- **NHL STARTING GOALIES ARE DAILY FACEOFF CONFIRMED STARTERS WHEN POSTED, ELSE THE PROJECTION `[verified on production 2026-10-05 18:54Z, lane nhl-confirmed-goalies]`.** `confirmed_goalies.py` overlays `starting_goalies_<date>.csv` (Confirmed, posted before puck drop, name maps to a dressed goalie) once per date per producer run, before the slate is read. First read: 7/8 rows dailyfaceoff on 10-05, and the props sim's starters match (SAVES 20.7-24.2, backups 0). Backtest: starter accuracy 62.4% -> 85.6%; SAVES@22.5 Brier -0.0478. Off switch SYNDICATE_NHL_CONFIRMED_GOALIES=off. **SAVES lines are fetched since 2026-10-05 22:00:02Z** (fe0dc508, `player_total_saves`; before that NO NHL SAVES line was ever requested). First slate, 10-05: 10 lines, all on starters, priced with sim_starter 1 and served on the NHL book grid with projections. NHL SAVES is REGISTERED in measured_market_skill as LOSES TO THE MARKET (Brier +0.0274 [+0.0162, +0.0388], 881 lines / 435 games of 2025-26 vs historical player_total_saves closes; mean right, Poisson spread overconfident); served grid rows read it since the 23:46:37Z refresh-worker restart `[verified 2026-10-05 23:47Z]`.

- **GAME LINES HAVE NO SKILL OVER A TEAM GOAL AVERAGE (accuracy diagnosis; per user decision 2026-10-02 every line is its own decision, no market-wide gate) `[measured 2026-10-02, lane nhl-lines-backtest, re-sim of origin/main over as-of roots]`.** 2025-26 regular, n=1,132 / 143 dates: every game market TIES the as-of GF/GA baseline. ML dBrier -0.0036 [-0.0077,+0.0005]; it beats points%-log5. The regulation tie rate is 0.160 (model) vs 0.2465 [0.221,0.272] (actual). `game_market_sim` has NO OT: p_over is on regulation goals, which masks a +0.358 [+0.217,+0.498] regulation over-projection. `market_lines.load_market_lines` prices the median of every captured totals point, in-play included. Fix plan (not withdrawal): lane `nhl-game-lines-model`. **LIVE 2026-10-03 (measured on production):** the totals line is the books' modal pregame line (a18cda3e), and the game-market sim settles full-game with OT/SO, tie mass, empty net and regulation pace (7865b26e; off switch SYNDICATE_NHL_GAME_MARKET_CALIBRATION=off). vs the close (2025-26, n=1,131): at book parity on ML/PL/totals; regulation 3-way (n=1,132, pulled 2026-10-05) also at parity. **Game-line lambdas carry a GOALIE GSAx factor since 2026-10-05 20:21:01Z** (553cd7aa; opposing starter = Daily Faceoff confirmed else projection; k=160, prior w=0.25; off switch SYNDICATE_NHL_GOALIE_GSAX=off; verified reaching predictions 9/9 + 4/4; shipping form OOS OVER@close dBrier -0.00203 [-0.00443, +0.00069]). **Game-line team xG is SCORE-ADJUSTED since 2026-10-05 17:35:49Z** (7d23f09d, user override of H13; props unaffected; off switch SYNDICATE_NHL_SCOREADJ_XG=off; verified reaching predictions 4/4 + 9/9). Shipping form vs unadjusted on 2025-26: ML dBrier -0.00017 [-0.00036, +0.00002] -- production Brier3 +0.0014 [-0.0043, +0.0069], where the pre-10-03 sim was worse (+0.0120 [+0.0050, +0.0182]). Detail: `.syndicate/findings_nhl_game_lines_backtest.md`.


- **NHL IS LIVE AND MODEL-BACKED ON THE BOARD, AND IT HAS NO BOOK MARKETS `[verified 2026-09-20 03:0xZ, scheduled read-only reading, lane nhl-season-readiness -- lane CLOSED, GOAL MET]`.** Go-live was the live-odds-worker `--reinject-env` deploy `dep-daltt0ijnfac73aq63ag`, finished 2026-09-17T12:40:35Z. On 2026-09-19: **46** `ODDS_SWEEP_LAUNCHED date=2026-09-19 sports=...nhl...` lines, **0** `SWEEP_OWNERSHIP_EXCLUDED`, `predictions_2026-09-19.csv` PUBLISH_OK 11:05:10Z (2,223 B, checksum `1a390e3c6c14` unchanged all day), and `/nhl/api/cards?date=2026-09-19` serves 7 games from that file with `lookahead_applied` false and 7 distinct `total_mean` / `home_win`. Inputs on the pull source are POPULATED, not defaulted: five `_latest` files, 32 teams each, `elo` 32/32 and `xga60` 32/32 distinct. **`oomKilled` 0** over go-live .. 2026-09-20T00:00Z; all 8 `earlyExit` events are planned uptime recycles. **But every row is `anchor_state=no_market`** and OddsAPI attributes nhl 78 calls / 26 credits since 2026-07-28: TheOddsAPI lists preseason under `icehockey_nhl_preseason` and the fix `588d5a26` is ON MAIN AND UNDEPLOYED (live-odds-worker runs `7c5a1dad`).
- **THE PINNED MARKER `=== NHL RUNNER HIT ===` CAN NEVER BE READ FROM RENDER LOGS.** `scripts/refresh_odds_sources.py:2281` runs every per-sport step under `subprocess.run(..., capture_output=True)`, so the child's stdout is captured into a string and never re-emitted. Same for `[nhl_runner] NHL_SEASON_INPUTS`. Use the PARENT's lines instead (`ODDS_SWEEP_LAUNCHED`, `STEP_END`) or the artifact the child wrote. A zero from either marker is evidence about the emitter, nothing else.

- **PRODUCTION WIRING `[verified 2026-09-16, single-key env reads + code; lane nhl-season-readiness]`:** NHL generation runs ONLY inside live-odds-worker's refresh loop (`SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP` true there, false on web and refresh-worker); a launched refresh job always runs on refresh-worker. The runner reads inputs from its OWN disk (`root=artifact_root` = `<data_root>/nhl_source`). `SYNDICATE_ACTIVE_SPORTS` carries `nhl` on **live-odds-worker ONLY** (`mlb,wnba,soccer,ncaaf,nfl,nhl`); web is `mlb,wnba,soccer,nfl` and refresh-worker `mlb,wnba,soccer,ncaaf,nfl` `[single-key GETs 2026-09-20 02:5xZ]` -- so NHL reaches the NHL cards board but NOT Layer 2 (0 nhl rows, `active_sports` has no nhl). The five `_latest` inputs were published to web and sha-verified. Landed and LIVE since the 2026-09-17 12:40:35Z env re-inject: `e1398936` (calendar admits NHL from 09-19; runner pulls missing inputs from web) and `ade2a6ba` (allowlists `predictions_*`, `predictions_sim_*`, `lineups_*`; the `date=*` scoreboard deliberately excluded for walk cost). NHL 2026-27 (NHL API): preseason 2026-09-19, regular season 2026-09-29.

- **Started this session at 16 alarms, now 0.** Full pipeline trace + gating
  checklist: `docs/ai_context/hockeysim_engine_reference.md`
  (§1–§2zzz, §8/§8b), `docs/ai_context/nhl_model_inventory.md`, `todo.md`
  `#463`/`#470`.
- **Special teams, per-team AND league-calibrated**: PP/PK goal conversion
  (`pk_goal_cal_mult=0.4645`, `pp_goal_cal_mult=1.0` deliberately neutral —
  measured statistically indistinguishable from baseline), PP/PK shot volume
  (`pp_shot_cal_mult=0.9108`/`pk_shot_cal_mult=0.3369`, real per-team indices
  layered on top, verified not to disturb the calibration), block rate
  (`block_rate_ev/pk/pp_def` scaled 1.0631x from vendor defaults, real
  per-team `block_rate_index` layered on top, same verification).
- **Real xG model** (`historical_truth/shot_xg_model.py`, logistic on
  distance/angle/shot-type/strength/rebound/empty-net, 112,888 Fenwick
  shots): holdout AUC=0.7450, Brier=0.0667, league xGF/60 within 1.8% of the
  truth-calibrated goals/60 baseline.
- **`TeamRates.blocks_per_60`/`penalties_per_60` REMOVED, not fixed** —
  confirmed dead (populated, `engine.py` never read either field, proven via
  a byte-identical-output test) and no legitimate mechanism existed to wire
  them into without double-counting: blocks are already fully governed by
  the calibrated per-shot `block_rate_*` mechanism above, and penalty rate
  already drives PP/PK segment generation via `special_teams`'s
  `committed_per_game` (`engine.py:718-719`, confirmed by reading the code).
  Deleted from `HockeyTeamFeatures`/`TeamRates` and every call site, traced
  end to end across 15 files (§2l). `shots_per_60`/`faceoff_win_pct` remain
  reachable and unaffected.
- **Player usage weights built** (`shot_weight`/`goal_weight`/`block_weight`,
  828 players from 47,231 skater-game boxscore records) — these were ALREADY
  reachable pre-fix via `engine.py`'s position/TOI heuristic; real per-player
  data now layers on top, proven at the mechanism level with 3 dedicated
  tests, not just population.
- **`elo_blend_weight` stays at 0.0, deliberately** — a naive win/loss Elo
  does not beat a constant-home-rate baseline (Brier 0.2506 vs 0.2495).
- **Play-by-play ingestion is new substrate** (`NhlWebIngestClient.play_by_play()`,
  1,312 games cached) — was previously unused for NHL entirely (`#454`,
  closed as a data-availability gap this session).
- **`#470`: NHL's first market-comparison backtest** (`scripts/grade_nhl_predictions_vs_market.py`,
  Brier score, `devig()`, mirrors MLB's `convergence-phase7-crps` methodology).
  Confirmed non-circular by reading `adapters.py`/the `/nhl/api/cards` route
  directly — `build_game_prediction` never touches `market_anchoring.py`.
  **Pulls real PRODUCTION data** (`--source production`/`both`, public
  `/nhl/api/cards/dates` + `/nhl/api/cards`, no admin token) as well as the
  thin local mirror. Two real bugs found and fixed while building this, both
  by checking cached responses rather than assuming: (1) several
  `predictions_<date>.csv` files are byte-identical stale duplicates of an
  earlier date — deduped on `(date, home_abbr, away_abbr)`; (2)
  `lookahead_applied` does NOT mean live/circular adjustment despite the
  name — it means "requested date had no games, served the next date that
  does," fixed by keying rows on the RESOLVED date. **Measured, n=14-15
  moneyline/total across 12 dates (2026-03-01..2026-06-11)**: moneyline
  market wins (0.2905 vs 0.2769), total model beats market this run (0.2102
  vs 0.2378) — stated plainly as NOT a powered verdict either way, n is
  still far below what MLB's own much larger sample needed to find its own
  noise floor. Puck-line odds are not exposed by the production route at
  all; `--source both` covers it from local files (n=3).
- **Faceoff track FULLY CLOSED (§2m through §2zzz)**, not just the
  EV/OZ/DZ zone slice: `_faceoff_multipliers` was gated
  `faceoff_ev_only=True` but fed `TeamRates.faceoff_win_pct`, an
  ALL-SITUATIONS blend — closed in stages, each verified not to shift the
  league-wide average shot count (992-pairing round-robin every time, all
  well under 1%): (1) EV/OZ/DZ/NZ per-team zone indices + discrete-event
  decay curves (`zoneCode` confirmed empirically relative to the WINNER,
  not a fixed rink frame; OZ/DZ confirmed genuinely independent, r=0.69
  not ±1.0); (2) a strength-state (PP/PK) mechanism — the first faceoff
  effect outside even strength — where a naive combination of two curves
  inflated league shots +4.478%, found by the SAME round-robin check and
  fixed with an exact per-segment normalization down to +0.203%; (3) a
  per-team PP/PK-role-specific win index refining that mechanism; (4) a
  joint role×zone investigation that correctly DECLINED a full curve
  build — 4 of 6 population cells too data-thin (as few as 197 league-wide
  draws); (5) a player-level lineup-aware layer (real per-player
  `faceoffWinningPctg`-derived rates, TOI-weighted per tonight's confirmed
  roster) for both EV-only and strength-state segments; (6)
  `faceoff_alpha`/`faceoff_diff_clip` calibrated against 1,312 real games
  (95% CI `[-0.005, 0.439]` comfortably contains the vendor's `0.35` —
  decision: left unchanged, backed by measurement not left uncalibrated by
  default) plus a leave-one-out refit confirming that judgment; (7)
  `faceoff_mult_clip_low`/`high` closed with an algebraic proof (max
  possible swing `0.042` is strictly inside the clip's `0.10` headroom for
  ANY input, confirmed by an exhaustive `[0,1]×[0,1]` sweep), after an
  earlier "closes to zero" claim was found to have overstated itself and
  was corrected on the record rather than left standing; (8) the "one
  faceoff assumed per real segment" approximation MEASURED (106,272 real
  segment-windows: mean 0.684 real faceoffs vs the assumed constant 1.0,
  48.64% of segments have ZERO real faceoffs) then ADDRESSED via a
  multi-event-per-segment redesign (`faceoff_multi_event_segment_model`,
  default ON, draws real N∈{0..6} per segment) — built for EV segments
  first (honest non-confirming result: std moved FURTHER from real,
  96.71%→96.03%), then extended to strength-state (PP/PK) segments,
  which REVERSED that finding: combined round-robin std moved to 99.88%
  of real, essentially closing the gap the original measurement found.
  650 hockeysim/nhl tests pass (up from 254 at session start; two
  pre-existing tests in this exact mechanism family broke twice each on
  mean-based reachability comparisons and were durably fixed via
  per-seed-vector comparison, the technique every other test in the
  family already used). `todo.md`'s own addendum for items (7)/(8) is
  NOT YET WRITTEN as of that checkpoint. **THE BLOCKER IS GONE
  `[2026-08-20 ~20:0xZ]`: lane `mlb-overview-hydration-cost` released its
  `todo.md` claim and is now CLOSED, so nothing holds that file for this
  addendum. Whatever Monitor was watching for it to clear can stop.**
  reports) is written and pushed.
- **Genuinely still open (non-faceoff)**: player-level usage-weight
  producer's small-sample floor (< 5 games falls back to heuristic, by
  design); the vendor's original block-rate EV:PK:PP-def ratio
  (0.45:0.55:0.35) was never itself validated, only scaled; xG model's
  rebound/tip-in coefficient sign is an open question; `#470`'s
  market-backtest sample (n=14-15) is nowhere near powered — re-run as the
  season resumes and dates accumulate.
- **Ingestion caches on the fleet** `[verified 2026-11-18 ~9:40 AM CST, lane nhl-stats-rest-cache, read-only]`: live-odds-worker sets `SYNDICATE_DATA_ROOT` but no `SYNDICATE_ARTIFACT_ROOT_NHL`, so the generation's boxscore cache (`nhl_web._default_cache_dir`) is the CHECKOUT's `~/Syndicate/data/nhl_source/data/ingestion_cache` (578 boxscores), not the data root's (1,092 files from other producers). The stats-REST report cache (`59fbefc71`, todo #839) is LOADED since 16:45:40Z 11-18 and writes `statsrest_*` + `club_schedule_*` under the data root (100 + 28 files by 16:59Z); pregame NHL generation 11-18+11-19 measured 293 -> 85 s `[verified 2026-11-18 11:00 AM CST, deploys.md 16:33:54Z]`.

## [model-skill] MODEL SKILL (`#428`) — measured vs not

- **SOCCER PLAYER PROPS carry a measurement AT THE PRICE, not "never backtested"** `[verified 2026-10-05 on the 19:54:53Z served shortlist, lane layer2-unmeasured-per-line]`: one-sided markets (no under, no de-vig) are registered in `measured_market_skill` by flat ROI on the model's EV>0 side vs raw implied, with `roi_ci95`; `established_loss_rel` = max(0, -CI upper). anytime (-29.5% [-53.7, +0.8]) and SOT (-7.1% [-41.3, +31.1]) read parity -> factor 1.0; served 44/44 + 445/445 rows `status=measured`. first scorer (parity) and last scorer (LOSES, -66.8% [-92.4, -31.5] -> factor 0.5) are `1562ec43`, served 2026-10-05 21:54:52Z: first 42/42 measured parity, last 6/6 measured `loses_to_market` with `skill_reliability 0.5`. Shots/assists have readings but no board row, so no entry.
- **`#428` IS FOUR MODELS, NOT SIX.** `live_projection_join` is a JOIN and
  `game_board_contract` is a passthrough; neither is backtestable. Real targets:
  `soccer_projections`, `wnba_game_projections`, `wnba_projections`,
  `prop_projections`. `[from-code 08-14]`
- **MLB hitter props are MEASURED: BIASED, NOT BLIND.** 2,487 player-games,
  joined on `batter_id` (an exact join). Every counting market carries real
  signal AND loses to a constant baseline by sitting too high; de-biasing flips
  5 of 7 to beating it. `hits` r=0.16 +28.6%, `tb` r=0.15 +17.7%, `rbi` r=0.13
  +30.5%, `runs` r=0.16 +25.9%. `[measured 08-14]`
- **TWO stacked causes; a playing-time fix ALONE will not fix it.** `pa_mean`
  +18.4%, `ab_mean` +17.2%; per-PA rates still +12.2% after normalising.
  Opportunity explains **55%** of the count bias. Fix opportunity first, then
  RE-MEASURE. `[measured 08-14]`
- **"No measured skill" would have been the WRONG conclusion** and would have
  suppressed a model that needs calibrating rather than retiring. **Always
  decompose bias before publishing a skill verdict.**
- **SHIPPED:** refresh-worker `9972977f` / `098877e1` serves 24 MLB prop rows
  carrying `model_skill` with correlation and verdict. `batter_hits_runs_rbis`
  correctly stays `unmeasured` — it must not inherit a neighbour's number.
  Label-only: no projection, mean or edge changed. `[measured 08-15 00:35Z]`
- **`#425` skill declaration is LIVE, and measured markets carry their measurement** `[verified 2026-09-14, lane accuracy-assessment-0914]`:
  - `measured_market_skill` (31 measured (sport, market, segment, phase) entries) fills `model_skill` where no producer note exists. Live rows carry the LIVE entry; the MLB live-row reading is still owed.
  - Served census after web + refresh-worker `17c8208e`: Layer 2 shortlist unmeasured 605 -> 24 (NFL props, soccer corners / first-half totals); MLB book grid unmeasured 563 -> 252, exactly `batter_home_runs`.
  - Counts surface in the `projections` coverage block, **not** in `counts`.
- **Measured skill moves the Layer 2 SCORE, not admission or stake** `[verified on the 2026-09-14 21:11:04Z shortlist, refresh-worker 6438830d, all 3,038 rows]`:
  - A row whose note establishes a loss gets `score = min(score, score x factor)`, where `factor = max(0.5, 1 - 5 x CI-lower / market error)`, stamped `skill_source`.
  - Live factors: ncaaf totals 0.514; ncaaf spreads/h2h 0.814; soccer h2h 0.877; mlb outs 0.877; mlb earned_runs 0.979; nfl totals 0.859; nfl spreads 0.958. That is 626 rows, all `skill_source: "category"`.
  - A validated bucket overrides the category factor, but `measured_bucket_skill.json` is EMPTY. Only `scripts/bucket_search.py --write-table` on the recorder population fills it, and that is a user decision plus a deploy.
- **The pre-publication opportunity recorder is ON** on refresh-worker (`SYNDICATE_OPPORTUNITY_POPULATION_LEDGER=on`) `[verified 2026-09-14]`:
  - It records the first sighting per key per board date under `reports/intelligence/opportunity_population/`, published to web.
  - Team names since `6438830d`: soccer 832/832 post-live; the other sports not yet read.
- **`#425` degeneracy detection is LIVE and VERIFIED** — reports any
  `(kind, market, segment)` collapsed to one value across ≥4 distinct GAMES, all
  sports. It found a real defect unprompted on its first live board.
- **WNBA game lines: NOT MEASURABLE YET, nothing broken.** `pred_margin` starts
  2026-08-02; 9 of 361 completed games carry one; n=30 due ~2026-08-26.
- **PRODUCTION HAS FAR MORE HISTORY THAN THE CHECKOUT** — 81 WNBA dates vs "4
  files" locally, and the local files are 7-column stubs with no projection
  column. **Never scope a backtest from the checkout.** `[measured 08-14]`
- **Freeze breadth:** no new pair ships without archive-replay coverage. `[policy]`
  - The "69 pairs ship, 2 backtested" count dates from 08-14. On 2026-09-14 `measured_market_skill` carries 31 measured entries; the 69 was not re-counted.

---

- **VERIFIED 2026-10-15 00:45:59Z on the served shortlist (lane `model-edge-gap-attribution`, session 4ab694ed): EVERY established-loss row IS penalised, and `verdict_class` is NOT the field that does it.** Deployed `skill_reliability` over the served notes, n=2,716 rows carrying a `model_edge_pct`: all **1,011** rows whose verdict text says "loses to" carry `status: measured` AND `established_loss_rel > 0`, and all 1,011 get a factor below 1.0 (0.5 on 421, 0.514 on 43, 0.606 on 148) — **0 unpenalised**. 37.2% of edged rows are down-weighted. The other grades sit at 1.0: *at the price: no established loss* 899, **unmeasured 740 (by explicit design — "unknown must not be punished with an invented midpoint")**, parity 62. **The factor keys on `status` + `established_loss_rel`, never on `verdict_class`** — which is why **308 rows whose verdict text says "loses to" while their `verdict_class` reads `measured` (305) or `parity` (3)** are still scored correctly. That mislabel is a hazard for any CONSUMER filtering on the class, not a scoring fault. **Open as a risk question, not a defect: nba 32/32 and nhl 174/183 rows are entirely `unmeasured`, so their edges rank at full confidence.** Repeatable: `py -3 scripts/audit_model_edge_gap.py`.

- **VERIFIED 2026-10-15 19:2xZ on the fleet's published scorecard + overlay (lane `unmeasured-edge-risk-cost`, session 4ab694ed): A POCKET EARNS NOTHING, and the whole graded population loses to the market on Brier.** 28d, games-weighted: insufficient 276 cells/896 games **+0.006900**, parity 64/3,843 **+0.004281**, loses_to_market 9/676 **+0.020263**, beats_market 2/159 **-0.004214** (negative = model better, sign verified on a real cell). **Pooled unmeasured +0.006900 vs pooled measured +0.006301 — gap 0.000599**, so the `unknown -> factor 1.0` default costs ~nothing and should NOT be changed. **`parity` is a CI spanning zero, not a model matching the market.** The headline `beats_market: 14` is the overlay's **`skill_pocket`** (29 `skill_loss` + 14 = `validated=43`); **all 14 are soccer pregame full-game** across `player_shots_on_target`, `player_assists`, `player_shots`, `player_last_goal_scorer`, sliced by conditioning dimension, 66-88 games, all CIs excluding zero. **`established_loss_rel` is None on all 14 and a pocket carries NO reward field**, so `skill_reliability` returns 1.0 for it — a bucket measured to beat the market ranks identically to one never backtested. **Two served-side consequences:** `player_assists` is a PROPAGATION GAP (129 served rows read "model never backtested" for a validated bucket) and `player_shots_on_target` is TWO INSTRUMENTS (416 rows carry the ROI-at-the-price parity verdict while Brier says pocket).

- **CORRECTION 2026-10-15 21:3xZ to the line above (lane `skill-pocket-reward-reachability`, session 4ab694ed): A POCKET DOES EARN SOMETHING, and the earlier "a pocket earns nothing" was the WRONG INSTRUMENT.** `skill_reliability` is the CATEGORY factor; pockets are consumed by `measured_bucket_skill.bucket_factor`, which `layer2_board` consults FIRST — a validated pocket returns **1.0, cancelling the category demotion**, and the never-above-1.0 ceiling is deliberate ("the score's own guard only lowers"). **MEASURED LIVE:** fleet logs `[skill_overlay] SOURCE=overlay reason=ok buckets=43`; over **4,549 served rows (6 sports, phase pregame on all)** `bucket_factor` gives **1.0 on 794 rows** (pockets), six LOSS factors 0.85255-0.9685 on 726, None on 3,029; **1,520 of 4,549 match a validated bucket**. Pocket hits are all soccer props (SOT 422, shots 244, assists 128 / 10 buckets); loss hits NHL points+assists / 14 buckets. **The static `measured_bucket_skill.json` is EMPTY by design** (documented shipped state) and the live table arrives via `skill_overlay` (72h expiry, source-prefix check, background pull). **Consequence for the 2026-10-15 `player_shots` registration: 244 of its 373 served rows have their 0.915 demotion CANCELLED by `soccer|player_shots|full|pregame|price=long`; ~129 carry it applied.** Open for a human, not a defect: whether a pocket should raise a score ABOVE 1.0.

## [sim-scheduling-blocker] 2026-08-17 02:1xZ — VERIFIED (sim-scheduling): the primary goal has ONE blocker — **ARCHIVED 2026-08-19 to `state_archive_2026-08-19.md`, verbatim.**

## [sim-edge-analysis-2026-09-01] FULL-PLATFORM SIM-ENGINE EDGE ANALYSIS — strategy synthesis + new from-code facts `[2026-09-01, session syndicate-8d, read-only]`

Full report: artifact "Where the Edge Lives"
(https://claude.ai/code/artifact/342e3562-d25c-43e4-a617-28e2039001ee); condensed
version + all file:line cites: `.syndicate/findings_2026-09-01_sim_engine_edge_analysis.md`.
Synthesis of the three accuracy assessments + six code surveys. Headline: the
market wins every properly-measured game main line (only unpowered exception:
NHL totals n=14-15); `sim − market` staking is the sim's error term; the plan is
(1) fitted market+sim blend per market, (2) volume to props/derivatives/
correlations/live, (3) venue-hold routing, (4) loop closure, (5) abstention+
sizing. NEW from-code facts this session `[from-code, agent surveys]`:

- **MLB per-sim JOINT outcomes are generated and DISCARDED at aggregation**
  (`daily_update.py:4380-4505` keeps marginal histograms only; H+R+RBI is the
  lone within-sim sum). Persisting per-sim vectors/moments = SGP/ladder/
  derivative pricing asset. A TRUE live MC exists (`live_mc.py`, 120 sims, full
  state incl. count/runner-ids/pitch-counts).
- **Basketball sim is market-anchored UPSTREAM**: quarter means blend to market
  at `margin_w=0.95` / `total_w=0.7` (`sim/quarters.py:66-67`) — downstream
  "edges" vs the same market are noise by construction (mechanically explains
  `#615`). Production `n_sims=100` (`render.yaml:1017`) ⇒ ±5pp MC error.
- **NBA still carries the WNBA bugs**: `p_win = implied + ev`
  (`refresh_nba_oddsapi_props.py:1159,1251,1315`) + arithmetic American-price
  averaging (`:2148-2152`); no clamps, no totals withhold. Port before season.
- **The WNBA live T0-3 hole located**: the JSONL tick writer re-derives `klass`
  in absolute points, bypassing the API layer's "never BET on
  line_source=model" gate (`app.py:46302-46316` vs `:40612-40616`).
- `is_home` hardcoded 0.0 at basketball props inference
  (`basketball_props_features.py:371`); opponent features never fed.
- **`manager_tendencies.json` CANNOT exist on Render** (untracked +
  repo-relative path) — resolves the convergence-phase7-crps open question; all
  30 teams share one ManagerProfile. MLB umpire input likewise unfeedable in
  prod (Windows-only prefetch; mechanism live at ±8%). MLB NWS weather is
  captured on schedule and NOT joined to the sim (open half of `#84`).
- NHL/NCAAB: no settlement resolver, no live poller (bets cannot settle); NHL
  fetcher never requests p1/p2/p3 segment odds. T-window closing sweeps exist
  for MLB+WNBA ONLY — every other sport's "close" is cadence luck.
- Soccer `fit_soccer_probability_calibration.py` output has NO consumer; drift
  detector has no scheduled caller; the only closed auto-calibration loop
  platform-wide is basketball's 7-day mean-bias.
- **OddsAPI: 4,959,329 of 5,000,000 remaining (99.2% unused)** per
  `odds_regions.py:63-66` — the [sharp-reference-price] 92.8%-burn line above
  is overwritten as stale. Historical endpoints: 10 credits/market-region.

## [accuracy-autorun-rearm-state] `#626`(h) IS ARMED, RAN, AND PASSED. The budget, not memory, is now the constraint. `[2026-09-04, lane accuracy-autorun-rearm CLOSED / accuracy-ledger-budget-raise OPEN]`

**Do not re-derive any of this. Superseded the 09-03 "one env key away" text.**

    ACCURACY_SUMMARY_ENABLE_REFRESH_WORKER_AUTORUN = true   (armed 2026-09-04, deploy 7f44f5eb live 14:20:32Z)
    AUTORUN_DONE sports=8 elapsed_s=669.389 error=none      14:34:27Z -- FIRST production run ever
    peak memory_anon_mb 1481.6 of a 4096 ceiling            BELOW the ~1877 baseline cycle peak
    09-02 OOM peak was 3868                                 this run peaked 2386 MiB under it
    oomKilled: LAST FAIL 2026-09-02T15:32:56Z, none since, zero restarts

**THE OOM RISK IS DISCHARGED.** `_project_evaluation_record` took 4.014 resident
bytes per file byte to 0.053; the 09-02 kill cannot recur from this path.

**WHAT REPLACED IT — the cap now costs coverage, which is what the 90MB budget
did before it:** `bytes=1999970055 budget=2000000000` (99.9985% of cap),
`skipped_budget=24`, `truncated=1`, `dates=8` of ~32 chunks. Raised 2GB -> 4GB
(`b55fa165`), **LIVE on `2332b47b` since 15:00:12Z**, verified by CONTENT.
Staged rather than jumping to the ~8.2GB that would admit all 32 chunks: measured
marginal cost is AT MOST 350.6 MiB per 2GB accepted, ~3x worse than the ratio
predicts, so 8.2GB projects to ~2566 MiB and lands too close to the ceiling if it
coincides with the 1877 baseline peak.

**EXERCISED -- THE PRE-REGISTERED `~12` BRANCH FIRED, AND A FIXED BYTE BUDGET GETS
WORSE WITH TIME `[updated 2026-09-10, lane accuracy-ledger-budget-raise]`.** First
4GB run, 09-05: `count=21 skipped_budget=12 dates=21` of 33 chunks -- the byte
budget is the wrong instrument. 09-10: `count=16 bytes=3999961107 records=91265
skipped_budget=22 dates=16` of 38 chunks. The average admitted chunk grew 190.5 ->
250.0 MB, so the same 4GB buys five fewer days, and the 28-date drift window
rests on 16. 09-10 peaks, refresh-worker: in-run anon 2,034.9 MiB (12:33-12:57Z),
pre-run 2,732.6 MiB (12:00-12:33Z) -- the run window is again NOT the worker's
peak. **A chunk-count bound (45 days; the byte budget kept as a 45 x 256 MB
backstop) is LIVE on refresh-worker `86c82220` since 2026-09-10 20:13:21Z**, carried by
a peer's deploy and verified BY CONTENT, with both env overrides absent. **The
SINGLE-PASS autorun (one ledger read for all eight sports) is LIVE on
`c29a7d4e` since 21:50:27Z**, also through a peer's deploy. Both were
EXERCISED by the 2026-09-11 autorun on `1e1285a4` (12:48:08-12:52:24Z, both
lines present BY CONTENT). It logged ONE `LEDGER_CHUNKS_ACCEPTED count=39
bytes=8538595882 records=205482 skipped_budget=0 skipped_chunks=0 dates=39
truncated=0`, which is the whole ledger, in `elapsed_s=255.5` (09-10: 1,359). The
in-run peak anon was 3,179.0 MiB, over the 2,600 revert line as written. But the
peak sample is `board_contract_end` 10 s in, the pre-run ambient was HIGHER (peak
3,540.0, median 3,305.7), and anon fell across the read. It was not reverted: the
job's own anon cost is not yet separable from ambient, and the user decides.
Predictions 1 and 3 HELD; 2, 4 and 5 MISSED. The lane stays OPEN
(`deploys.md` 2026-09-11, 'the pre-registered reading').

**A LEDGER RECORD IS ONE PER BOARD RECOMMENDATION PER `source_fingerprint` CHANGE**
(`maybe_record_board_state_to_evaluation_ledger`, `pipeline/intelligence_state.py:3023`),
~2.9 per row per day over ~2,027 rows — **NOT one per order.** `record_recommendation`
is the primary writer (`intelligence_evaluation.py:2542`); `record_portfolio_event`
(`:2553`) writes nothing only because that caller passes no `portfolio_events` key.
**A payload accident, not a structural guarantee** — a caller that supplies one makes
a per-order growth term real.

**HOW TO GET A DEPLOY WINDOW ON THIS SERVICE, after four attempts failed on "wait
for a quiet worker":** preflight CLEAR stays VALID 15 MINUTES once written, so it
only has to be CAUGHT once and need not coincide with the deploy. Windows last
under 25 seconds; **poll at ~12s**. CLEAR arrived on the 4th poll. Also expect the
25-minute deploy-spacing lockout (`#563`) — the worker is often idle DURING the
lockout and busy by the time it lifts, which is exactly why waiting kept losing.

## [nhl-live-resim] NHL HAS A LIVE RE-SIM, IT SEES ITS SLATE, AND A LIVE NHL GAME REACHES THE BOARD -- moneyline and totals, not puck lines `[measured on the fleet 2026-11-10T01:48Z, lane nhl-live-resim-slate-root; first measured 2026-09-25T03:01:14Z, lane nhl-live-resim]`

- **2026-11-29 `[measured on the fleet, lane nhl-live-lane-flicker, todo #875]`: A LIVE NHL GAME CARRIES A MODEL FOR 71.9% OF ITS LIVE MINUTES, NOT ALL OF THEM.** 17,706 live game-minutes, 11-13..11-28, from `live_evidence/nhl`. The rest are the producer's own refusals: `in_intermission` 19.4% (every intermission, by design until now) and `budget_exhausted` 8.3% (the 25 s tick budget under live-odds-worker contention). One writer (only live-odds-worker runs the live-lens loop), not two. A fix is ON MAIN DEFAULT OFF (`502e10567`): `SYNDICATE_NHL_LIVE_INTERMISSION_RESUME` resumes a P1/P2 intermission at the next period's 20:00, and `SYNDICATE_NHL_LIVE_RESIM_BUDGET_SECONDS` sets the budget. The fleet checkout already contains `502e10567` (HEAD `fd18080c7`, read 22:33Z 11-29). NOT LOADED: it is item P of the 12-08 betting-change window batch (`0863e273c`; two `LIVE_ODDS_WORKER__` lines, `60` s) and loads only on the user's 12-07 LOAD YES under `#### P`. Load check `C:\tmp\w1208_batch\nhl875_lens_check.py`, `P_NOT_LOADED` on 11-29. Findings `.syndicate/findings_2026-11-29_nhl_live_lane_flicker.md`.

- **2026-11-09 `[verified on the fleet, lane nhl-live-resim-slate-root]`: ON THE FLEET THE RE-SIM COULD NOT SEE ITS SLATE
  AGAIN, and that is fixed.** `build_live_lens_snapshot` called `build_slate_features(date)` with no root, and
  hockeysim `loaders.nhl_source_root()` honours only `SYNDICATE_ARTIFACT_ROOT_NHL` (unset), so it read the fleet
  checkout's git mirror `~/Syndicate/data/nhl_source`, whose scoreboards end 2026-06-14. Every live game refused
  `no_slate_features` (11-09 01:21Z: `liveResimmed 0`, `no_slate_features 4`). Fix `7d48129c5`:
  `_slate_features_root()` = `default_nhl_source_root()` (the pregame producer's root) unless
  `SYNDICATE_ARTIFACT_ROOT_NHL` is set; coverage carries `slateFeatureGames`. Loaded 03:53:10Z 11-09; the 11-09
  snapshot reads `slateRows 3, slateFeatureGames 3`. **Measured on a game in play `[2026-11-10 01:05-01:48Z]`:**
  NYR@EDM `liveResimmed 1`, `LIVE_GAMELINE_JOIN sport=nhl index=1`, and on the served board moneyline 1 of 1 and totals
  2 of 2 live NHL rows with a live number, puck line 0 of 1 (deploys.md 2026-11-09 01:25:21Z). Intermissions refuse
  `in_intermission` and drop the join to `index=0` until play resumes (by design). A second blocker, also fixed: the snapshot
  published `/v1/score`'s SHORT names ('Rangers') while board rows and the join use full names; `365be1a90`
  publishes the scoreboard's names by gamePk (full names 3 of 3 on 11-09 17:20Z). Moneyline rows can gain a live
  probability and totals rows the live total COUNT (`projection.total`, the mean); puck lines cannot (no margin
  distribution) -- pinned in `tests/test_live_display_other_sports.py`.
- **"INERT until the season opens" was WRONG and is retracted.** NHL preseason began
  2026-09-19; eleven games were played on 2026-09-24 and six were live at once. The
  chain was exercised, not idle.
- **THE PRODUCER PUBLISHED AN EMPTY SLATE THROUGH ALL OF IT**, root-caused and fixed
  the same night (`fde7e7d4`, live on live-odds-worker 02:55:51Z). Measured
  same-instant on the live endpoint: Python's default urllib User-Agent gets **HTTP
  403**, `Mozilla/5.0` gets **200 with 11 games**. `except Exception: return []` then
  spelled that 403 as "no games scheduled", so the tick reported `ok: true` in under a
  second with `games_in_snapshot: 0` and nothing to diagnose.
- **VERIFIED AFTER THE FIX:** `games_in_snapshot` **0 -> 11**,
  `sources_seen: {'pregame_only': 2}` -- the slate is read and refusals are correctly
  stamped and rejected.
- **STILL NOT TRUE: `indexed: 0`.** No NHL game has reached the board carrying a
  probability. This is the FIRST of three gates, not the last.
- **OPEN, and it blocks the next gate:** `skipped_no_team_names` **9 of 11** -- a game
  refused at `live_state_from_score_row` is published with empty `away_name` /
  `home_name`, so the join cannot match it and drops it. The refusal published ON
  PURPOSE is invisible for exactly the games that refused earliest.
- **Calibration remains unobtainable** before the regular season. Offline-verified
  only: puck-drop identity (seed for seed, p(home) 0.4867 both ways, n=300) and
  monotone ordering in the scoreline.

- **The engine could always do this; its entrypoint could not.** `GameState`
  has always carried `period` / `clock` / per-team `score` (`state.py:36-40`),
  the period loop has always been a pure function of `(gs, rates, period_idx)`
  (`engine.py:2019`, the PRODUCTION path per `runtime.py:40-48`), and
  **`period_seconds` was ALREADY a parameter** --
  `T = int(period_seconds or self.cfg.seconds_per_period)` (`engine.py:526`),
  already exercised with a non-default value by the overtime call
  (`engine.py:2064`). `simulate_with_lineups` simply never passed them.
- **NOT A NEW MECHANISM**, so `model_engine_standard` 4.4's re-fit requirement
  does not bite: goals are Poisson in `rate * T / 3600`, so the remainder of a
  period is the same process over a shorter interval. No rate changed.
- **MEASURED, n=300 shared seeds, rates fixed:**

      pregame entrypoint                   p(home) 0.4867   14.94 ms/sim
      resumed P1 20:00, 0-0  (identity)    p(home) 0.4867   14.53 ms/sim
      resumed P3 10:00, home -1 (1-2)      p(home) 0.1867    3.44 ms/sim
      resumed P3 05:00, home -2 (1-3)      p(home) 0.0233    2.05 ms/sim
      resumed P3 05:00, home +2 (3-1)      p(home) 0.9867    1.89 ms/sim
      resumed P3 00:30, home +3 (4-1)      p(home) 1.0000    1.07 ms/sim

  The identity is asserted SEED FOR SEED: resuming at the opening faceoff IS the
  pregame sim. **Cost FALLS as the game runs**, so a live re-sim is always
  cheaper than the pregame sim it updates -- which is what makes a per-tick
  budget affordable on the 2GB live-odds-worker.
- **The chain, end to end:** `nhl/live_resim.py` (moneyline ONLY --
  `modelHomeWinProb` + `simsRun`; margin/total distributions deliberately NOT
  published because no NHL live totals estimator has been graded) -> registered
  in `_LIVE_LENS_SPORTS` with builder/validator/path -> `live/nhl_live_lens.json`
  in `HOT_ARTIFACT_PATTERNS` **and** the unconditional per-cycle pull (it carries
  no date, so the incremental pull structurally cannot request it) ->
  `_LIVE_GAMELINE_SPORTS` + `LIVE_LENS_SOURCES_BY_SPORT["nhl"] = ("live_resim",)`.
- **THE REFUSAL STAMP IS REJECTED**, and that pairing is the point (`#414`):
  a game the producer refused (no clock, intermission, unrecognised state)
  publishes a lane stamped `pregame_only` carrying NO probability, and that stamp
  is not an accepted source. NHL is deliberately NOT in `_LIVE_PROP_SPORTS`
  (no live prop producer) and NOT in `ANALYTIC_LIVE_STD_ERR_BY_SPORT` (it
  publishes `simsRun`, so `prob_std_err` derives the interval).
- **Reads `/v1/score/<date>`, not `/v1/schedule`**, which returns `clock: null`
  on live games (7 of 7 measured 2026-09-22). A missing clock REFUSES rather
  than assuming a full period.
- **INERT AND CORRECTLY SO:** `attach_live_gamelines_for_sport([], sport="nhl")`
  returns `supported=True  reason='no published live-lens snapshot'  rows=0`.
- **NOT CLAIMED: that the probability is CALIBRATED.** hockeysim is an EV/Poisson
  approximation per period and its market backtest is unpowered (n=14-15 games /
  12 dates). Verified is the ORDERING and the puck-drop identity.
  **PRODUCTION READING OWED** and not obtainable before early October 2026.

---

## [nhl-player-props] NHL PLAYER PROPS ARE PROJECTED AND PRICED ON THE BOARD, PER-LINE GATED -- and the engine still loses to a player's own average in most markets `[verified 2026-10-03 21:16Z on the fleet, lane nhl-player-props-projection]`

- Served /api/board/layer2-shortlist: NHL prop_rows_with_projection 1,017/1,035, all with probability, refused_by_line {} (deploys.md fd4693cd). Producer: `scripts/build_nhl_artifacts.py::build_props_for_date` writes `props_recommendations_<date>.csv` (+ line_slot/proj_toi/sim_starter/game_type) and `props_recommendations_all_markets_<date>.csv`; board join `syndicate/features/nhl/prop_projections.py`, called from the NHL branch of `board_enrichment._attach_projections_by_sport`.
- Per-line refusals only (user decision 2026-10-02): no line slot / goalie not the sim starter, preseason game, row without line context. No market-level withhold.
- Engine accuracy (backtest `scripts/backtest_nhl_props.py`, 2025-26 as-of, paired): every market loses to the player's own average except SOG(F) and SAVES (ties). Elite playmaker forwards projected ~0.66 of their real assists before 7f56875e (see the assists line below) (shots 0.96, goals 1.03); four fixes for that were falsified.
- NHL generation does NOT run in the live phase (live NHL odds runs use `refresh_nhl_oddsapi.py --mode fast`): a slate's projections freeze at its last pregame full run `[verified 2026-10-03, odds_refresh_20261003_202020]`.
- PP/PK units come from real PP/SH minutes (NHL stats API `skater/timeonice`, browser User-Agent required; positional 3F+2D / 2F+2D only as fallback) `[verified 2026-10-04 23:52Z, fleet lineups_2026-10-05: PP1 7x 4F+1D, 1x 5F; c29e1271]`.
- The engine over-allocates top-line ice time (EV rotation weighted by TOTAL TOI incl. PP: L1 21.56 sim vs 19.39 real) and simulates flat per-minute shooting across lines (L1 0.110 vs 0.133 real); the two errors partly cancel, so fixing either alone backtests worse `[measured 2026-10-05, 12 slates / 2,945 player-games]`. Elite playmakers project ~0.66 of their assists `[measured 2026-10-03]`.
- NHL assists are credited by each on-ice teammate's as-of assists per teammate goal (A/(onGF-G), NHL stats `skater/goalsForAgainst`, shrunk to F 0.503 / D 0.319), weight prior**1.5*(share/prior)**2 `[verified on the fleet 2026-10-05: 7f56875e lineups 144/144 assist_share + checklist PASS 18:56Z; 82e26761 position power 1.5, props D +12.1% / F -4.4% 19:55Z -- lane nhl-elite-assists]`. Backtest: elite playmakers ~0.78x real assists (was 0.66x), D 0.99x, F 1.01x.
- Lineups dress book-listed skaters first, then whoever played the team's most recent game, then by total TOI `[verified on the fleet 2026-10-05: cb1bb280, last-game absentees 12/144 -> 1 and 26/324 -> 3, each an unfillable 12th-F slot -- lane nhl-scratch-dilution]`. Backtest: slotted-but-did-not-play 10.4% -> 6.0%.
- Power-play skaters are drawn per PP segment by systematic sampling on each player's projected PP minutes (`proj_pp_toi`, real PP TOI over the window), not fixed PP1/PP2 units: PP1 members' share of team PP time 0.664 vs real 0.632 (was 0.903) `[verified on the fleet 2026-10-06 00:15Z, af737b31 -- lane nhl-elite-pp-onice]`. Total sim PP time still runs 6.84 vs 4.66 min/game real (lane nhl-pp-time).
- While team rates are last season's frozen file (no team_rates_<season>.csv), each team's shots_per_60 = 0.6 team rate + 0.4 dressed-roster per-game SOG sum (unrated skaters at F 1.2 / D 0.9); off once the in-season file exists (2026-11-01) `[verified on the fleet 2026-10-06 14:51Z, f88c9453 -- lane nhl-early-season-shot-volume]`.

## [model-edge-ceiling] THE 15-POINT MAGNITUDE BOUND IS GONE: REPLACED 2026-10-19 BY THE PROBABILITY-SPACE TEST ITS OWN DOCSTRING DESCRIBED, AND VERIFIED ON THE SERVED BOARD — coverage 81.0% -> 90.6%, refusals 407 -> 41

`_MODEL_EDGE_MAX_POINTS = 15` drops `model_edge_pct` when `abs(edge) > 15`. Over 2,855 rows carrying both an edge and a model probability it rejects 525.

- **The classified quantity is the model's OWN probability, not a reconstruction**: `market_fair_prob_over + edge_vs_market_pct/100` equals `model_prob_over` on **2,855 of 2,855 rows, 0 disagreements**.
- **Rejected (525): 0 IMPOSSIBLE, 55 extreme (10.5%), 470 ordinary (89.5%).** Accepted control (2,330): 0, 26 (1.1%), 2,304. Extreme = model prob >=0.85 or <=0.15, the docstring's own case.
- So by its own stated criterion the bound runs **8.5:1 false-positive** and **admits 26 extreme rows anyway**, 7 of them MLB game lines. A direct test on `model_prob_over` would refuse **81 rows, all 81 extreme, 0 ordinary** — strictly better on both sides at once.
- **The derivation population is nearly absent**: MLB h2h has **3 rows** on this slate, all accepted. **320 of the 525 rejections (61%) are NFL/NCAAF player props**, market classes the bound was never derived on. On MLB and NCAAF game lines the sign is INVERTED (rejected rows more ordinary than accepted: 100% vs 87%, 97% vs 91%).
- **ENGINE READ — the 461 rejected PROP rows are a bug list, not an edge list.** Concentrated: top 3 families = **51%** (NFL receiving/rushing/receptions = 233 of 461). **CORRECTED 2026-10-16:** the tail is not a global under-bias. With the ACCEPTED population as control (my first read conditioned on `abs(edge)>15`, which SELECTS extreme ratios and meant nothing alone), all 495 accepted prop rows pool to median `projected/line` = **1.0785 (+7.85%)** with only 29.9% below the line, while the rejected big families sit at **0.707..0.765** — the OPPOSITE direction. So the failure is **BIMODAL**, not an offset: a model normally ~8% ABOVE the line that in a few hundred markets sits 25-30% BELOW it. (The raw directional split was 33.4% of rejected over vs 43.8% of accepted.) **Six families are 100% one-sided, all UNDER** (ncaaf rushing yards 0/16, nhl assists 0/14, nhl points 0/10, nfl passing tds 0/9, ncaaf passing yards 0/8, nhl saves 0/6) — scored against the MEASURED base rate p(over)=0.334, each is only p=1.5e-03..8.7e-02, so **six at once is the finding, not any one**.
- **`mlb strikeouts` — WITHDRAWN 2026-10-19, NOT a scale bug (lane `mlb-strikeouts-scale-check`).** The original reading stands as a reading — 5 of 5 rows rejected, all OVER, mean abs edge 26.4, max 43.4, and `mlb walks_allowed` 1 of 1 the same way — but it counted `edge_vs_market_pct` (RAW) where the consumer reads `model_edge_pct`, and for this family those differ by **16.7x**. Re-measured on a live slate: `model_skill` carries `parity with the market: Brier +0.017 [-0.009, +0.042] over 193 starts; biased high ~13%`, and `market_shrink` (`mlb-market-shrink-2026-10-10`) pulls `model_probability_raw` 0.6652 to 0.4241 against a market fair of 0.4129 — 96% of the way to the price — so the raw **+25.65** is SERVED as **+1.539** (`ev_pct` 2.173). The bias was already measured and already absorbed. **The other families still stand, for a reason the 10-16 reading never established:** their `calibration_method` is `identity`, so raw IS served there. `market_shrink` fires on **6 of 2,714 measured rows** and only those 6 have a `calibration_cell` at all. Detail: `.syndicate/findings_2026-10-19_mlb_strikeouts_scale_check.md`.
- **COUNT CORRECTION 2026-10-16: the row counts above are 1.47x a count of DISTINCT markets.** `edge_vs_market_pct` is the OVER-direction edge regardless of the row's side (`0.681 - 0.5174 = 0.1636` -> `16.36`, exactly), so a market surfacing both sides counts one disagreement TWICE in the same direction. Measured: **387 rejected NFL+NCAAF rows -> 263 distinct (player, market, line, game)**, 124 two-sided. The RATIOS (89.5%, 8.5:1, 33.4/43.8) are unaffected — they scale both sides — but "470 ordinary rows refused" is about **320 distinct markets**.
- **The guard is load-bearing for the blind spot**: dropping the edge also removes those rows from every accuracy/CLV surface that reads it, so the families with the worst projection error are the least visible.

**NO CODE CHANGE — the bound's value is a risk decision owed to the user.** It gates ranking on money-adjacent rows, an ordinary implied probability is not a CORRECT one, and skill is already handled separately (`_apply_skill_reliability` + `bucket_factor`). Detail: `.syndicate/findings_2026-10-15_ceiling_implied_probability.md`.


**OUTCOME `[2026-10-19, user decision "replace the ceiling"]`.** Everything below is the MEASUREMENT THAT MOTIVATED the change and is kept for that reason; the bound it describes is no longer live. `_model_edge_for` now refuses only when the model's probability is extreme WHILE the market's is not, plus an impossible-probability guard. **Served reading, gated on the payload's `written_at` (20:23:00Z) exceeding the restart (20:12:41Z): rows carrying `model_edge_pct` 2,992/3,695 (81.0%) -> 3,606/3,979 (90.6%); bound refusals 407 -> 41; the old reason absent; `model_probability_extreme_against_ordinary_market` 41; `no_projection` 169 -> 173 as an untouched control.** The rate matched the pre-deploy in-process prediction to two decimals (90.63% both).

**Scope and limits.** The same constant still bounds three OTHER quantities — `_modelled_fair_edge_for`, `_three_way_leg_edge`, `_calibrate_model_edge` — whose populations were never measured and which did NOT change. Revert is a CODE revert (revert, ff, TERM); the env flag needs a full down/up because role env is captured at `up`. Thresholds 0.85/0.15 are the docstring's own and are UNFITTED — a live NHL row at 0.1917 sits 4 points above the floor. **No outcomes were used anywhere in this arc**, so returning 366 rows to ranking is correct-by-the-stated-criterion, NOT shown profitable.

## [prop-projection-support] NFL PROP SUPPORT IS NOW PUBLISHED AND SERVED (0 of 1,070 -> 1,067 of 1,067, `5457b428`); NHL AND MLB STILL CARRY NONE, AND THE ORIGINAL "SOCCER 0 of 391" WAS A MISCLASSIFICATION — MEASURED 2026-10-16, served board, cap defeated, gated on `kind == "prop"`

Of **1,165** prop rows carrying a `projected` value:

- `sample_games` populated on **69 (5.9%)**, `projected_sd` on **44 (3.8%)**; `samples` / `n_games` / `support` / `games` / `sample_size` on **0** each.
- **CORRECTED + RESOLVED 2026-10-16.** The original census classified by market NAME (`not in GAME_LINES -> prop`), and the row's own `kind` field says otherwise. **Soccer has ZERO `kind == "prop"` rows**: the 352 rows counted as soccer props are `alternate_totals_corners` with `kind == "game"`, a team market, so `sample_games` was never the right field to expect there and "soccer 0 of 391" is WITHDRAWN. Soccer's player-prop source backs this up — 139 recommendation files in the 10-1x window carry 0 `player_props` entries.
- **On the correct population (`kind == "prop"`, 2,090 rows) after `5457b428`:** NFL **1,067 of 1,067** `sample_games` (922 `projected_sd`), NCAAF **723 of 723** (470), NHL **156 rows NONE**, MLB **144 rows NONE**. Platform `sample_games` **1,790 of 2,090 (85.6%)**, `projected_sd` 1,392 (66.6%). NFL was 0 before the fix, so the remaining gap is NHL + MLB, not NFL or soccer.
- Among the **206** ceiling-rejected prop rows, **188 (91.3%) carry no support field at all** (18 have `sample_games`, 11 `projected_sd`).

**This is why the crude guard exists.** It is the `model_engine_standard.md` failure exactly: a field the consumer could read, unfed, indistinguishable from a working feature except in the data. Observed cost — 19 rows project under HALF the line while the accepted population sits +7.85% ABOVE it (Braelon Allen 3.8 vs line 15.5, edge -49.93; Jalen Brooks 5.333 vs 21.5, -48.73), all rotational players, and **no field on the row distinguishes small-sample noise from an edge**. Two rows are worse because they are ACCEPTED and LIVE: Jayden Daniels and C.J. Stroud project **exactly 0.000 interceptions** against a 0.5 line, passing the ceiling because the resulting edge is small — the guard catches implausible EDGES and cannot catch an implausible PROJECTION implying a small edge.

**Step 1 DONE for NFL** (`5457b428`, served; the copy was 2 lines — the values were already on `entry`). **Step 2 ANSWERED 14:4xZ, and NEGATIVELY: the support does NOT separate rejected from accepted.** Median `sample_games` is **5.0 on both sides** (156/157 rejected and 453/453 accepted at <=5) because in week 6 it is a CALENDAR count, not a volume one — it cannot tell a rotational player from a starter. `sd/mean` is 0.862 vs 0.757, heavily overlapping. **What does separate them is a low ABSOLUTE projection:** `projected/line` < 0.6 on **19% of rejected vs 1% of accepted (19x)**, and a yardage projection < 8 units on **23% vs 1% (23x)** — a ROLE disagreement, not a sample problem. That still explains only a FIFTH; the other ~80% carry ordinary ratios, matching the 89.5%-ordinary-probability finding. **JOINT BEHAVIOUR MEASURED 2026-10-16 19:0xZ, NFL yardage, 442 distinct markets:** MAG (production) refuses 116 (26.2%), IMPL 21 (4.8%), OPP (`projected_opportunities` < 1.5) 39 (8.8%). **84 of MAG's 116 (72.4%) are refused on MAGNITUDE ALONE** — neither implausible as a probability nor low-role, the same conclusion the 89.5%-ordinary reading reached via a different instrument. IMPL and OPP are COMPLEMENTARY (union 49, only 11 of 60 flag-instances redundant; OPP catches 28 IMPL misses, IMPL 10 that OPP misses). On THIS population IMPL is a complete subset of MAG (21 of 21), which does not contradict the platform-wide 81-row figure — that included game lines. Replacing MAG with (IMPL or OPP) would return **84 rows** and newly refuse **17** that MAG accepts; the 17 are the case for an independent signal, since a magnitude bound cannot see them. **Nothing here uses outcomes**, so the 84 are unjustified-by-the-bound, NOT shown profitable. 13.1% have unknown opportunity and a gate is silent there by design. Thresholds are unfitted. Making support usable needs a VOLUME count (targets/carries/snaps) in `nfl/props.py`'s rate computation — a producer change, not a copy. **ALL FOUR MODULES NOW PUBLISH SUPPORT, 2026-10-16:** NFL `sample_games`/`projected_sd` (`5457b428`, VERIFIED served 0 of 1,070 -> 1,067 of 1,067), NHL `proj_toi`/`line_slot` (`1ca7041f`), MLB `pa_mean`/`ab_mean`/`lineup_order` (`587d4163`), and NFL `projected_opportunities` (`dea6cee5`) — the last being the field `sample_games` could not be, since it needs no new computation (`receptions`/`rushing_attempts`/`passing_attempts` are already stats and already markets) and it SEPARATES where `sample_games` did not: projected receptions spans 0.67..10.33 (15x, median 3.20) against `sample_games`' identical 5.0 medians, and 4 of the 6 players below 1.00 are the collapsed rows from the ceiling study. **Three readings remain OWED** (NHL `proj_toi` 0 of 156, MLB `pa_mean` 0 of 161, NFL `projected_opportunities` 0) pending a refresh-worker restart; **UPDATED 18:4xZ: all four code commits are now on the FLEET checkout** (a peer fast-forwarded `dea6cee5` during the afternoon), so NO ff is owed — a single refresh-worker restart lands all three readings. The worker has NOT restarted: pid 810306 still dates from 13:27:56Z, 5h15m earlier. Re-read 18:4xZ with same-instant controls in one fetch: NFL `projected_opportunities` **0 of 708**, NHL `proj_toi`/`line_slot` **0 of 261**, MLB `pa_mean`/`lineup_order` **0 of 137**, against NFL `sample_games` **708 of 708** and NCAAF `sample_games` **775 of 775** — so the instrument reads non-zero and all three zeros are real. **SOCCER needs nothing: it has ZERO `kind == "prop"` rows.** Step 2 is the measurement that currently cannot be taken at all and is the one that would settle the ceiling question. Detail: `.syndicate/findings_2026-10-16_prop_projection_support_gap.md`.

**FALSIFIED on the way here, recorded so nobody re-runs them:** sack yardage leaking into QB rushing yards is **EXONERATED by code** (`player_stats.py:500` accrues only when `rusher_player_id` matches; a sack has no rusher). `projected = -0.400` as a shared CONSTANT is **withdrawn** — one player on re-measure, nowhere else platform-wide, and a negative observed average is legitimate for a pocket QB.

## [cell-calibration] ONE PER-CELL CALIBRATED MODEL PROBABILITY IS ON MAIN, EVERY USE DEFAULT-OFF, NOT LOADED -- held-out Brier gain verified on the scorecard population; NO held-out gain on the Games Rail's flags `[verified 2026-11-18 7:22-7:40 PM CST on a read-only copy of the fleet's optimizer state, main 75a787964 + the (d) wiring, lane cell-calibration-847, todo #847]`
- **Rule:** `logit p' = logit fair + k_cell (logit p_model - logit fair)`. The cell is the optimizer's `sport|market|segment|phase`. k = clip(the CI upper of the w* pooled per sport|market, 0.10, 1), only on a cell whose own optimizer verdict is overconfident. NBA is fitted only on games dated 11-19 on (I-25); college totals only on games dated 11-17 on (#816). Code: `syndicate/features/shared/cell_calibration.py`.
- **Switches, all absent = off:** `SYNDICATE_CELL_CALIBRATION_RAIL` (a), `_DISPLAY` (b), `_RANK_STAKE` (c, BETTING), `_LIVE_PROB` (d, BETTING). (d) is wired into both live pricers in `live_gameline_join` (a loan from `live-player-exit-gate`, user-approved 11-18 8:32 PM CST), default-off; it skips college totals (#816).
- **Table:** `reports/model_scorecard/model_cell_calibration.json`, written by the model-scorecard cron from `75a787964` on. **NOT yet on the fleet** (no ff carries it); until it exists, every consumer serves raw.
- **Held-out:** scorecard ΔBrier −0.0062/row [−0.0102, −0.0021] (23,564 rows / 367 games / 7 dates). Rail flags +0.0010 nats/flag [−0.0030, +0.0051] (1,120 flags; 182 in served cells). Findings: `.syndicate/findings_2026-11-18_cell_calibration.md`.
