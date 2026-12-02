# state — football

Split out of `state.md` by `scripts/split_state.py`. Bodies are verbatim.
The INDEX of every subject, across every part, is in `state.md`; the
one-subject-one-section rule is global and spans these files.
Same rules as state.md: when a fact changes, EDIT THE LINE.

## [nfl-model-accuracy-backtest] NFL GAME LINES AND PROPS LOSE TO THE CLOSE IN EVERY MARKET; THE PROP PROBABILITY CARRIES NO INFORMATION AT THE LINE (slope ~0), THE MONEYLINE LOSS IS INFORMATION `[measured 2026-10-02/03, as-of, harness = production code, lane nfl-lines-props-backtest, NO DEPLOY]`

- **Harness:** `scripts/backtest_nfl_lines_props.py`.
  - It reproduces the fleet's `smartsim2_projections_2026_wk4.csv` EXACTLY (16/16 games, all fields).
  - Its props selfcheck has 0/8,976 mismatches vs `nfl_props_rows_for_week(use_artifact=False)`.
  - Detail: `findings_2026-10-02_nfl_lines_props_backtest.md`.
- **Game lines, 2022-25 pooled (1,087 games), dBrier model − de-vigged close:**

  | market | dBrier [CI] |
  |---|---|
  | ML | +0.0154 [+0.0093, +0.0206] |
  | spread | +0.0114 [+0.0057, +0.0178] |
  | total | +0.0192 [+0.0105, +0.0277] |

  - The sim beats the as-of league baseline on margin MAE (9.99 vs 10.71) and on ML.
  - Its spread/total cover probabilities are WORSE than the league-rate baseline. They are
    overconfident at the line: Murphy reliability 0.035 vs the book's 0.007.
  - ML is resolution-limited: corr(model margin, actual) 0.36 vs the close's 0.50.
  - 2026 wks 1-3 (48 games, current code re-run): margin MAE 11.64 vs 10.41.
- **Props, 2023-25 pooled (593 games, OddsAPI kickoff-10min):**
  - 7/8 continuous markets are worse than the de-vigged book; interceptions is at parity.
  - Anytime TD is worse even than the vig-inclusive yes price: +0.0088 [+0.0069, +0.0106].
  - **CORRECTED 2026-10-03 (lane nfl-prop-predictive-spread):** the PRODUCTION prop probability's
    calibration slope at the line is ~0 in every continuous market on 2025 (receptions 0.11, receiving
    yards −0.07, rushing yards −0.01, passing yards −0.06). The book's slope is ~1.
    - Widening the spread "closes" 56-85% of the Brier gap only by flattening noise toward 50%. It is
      NOT a repair; the earlier "reliability, not resolution, fixable" reading was wrong.
    - A market-anchored mean closes 86-97%: the information is in the line, so the fix is the mean's
      inputs (usage, depth chart, injuries).
    - Detail: `findings_2026-10-03_nfl_prop_predictive_spread.md`.
- **No market is gated or withheld** (user decision 2026-10-02, "every line is its own decision").
  The findings rank model changes; per-line scoring decides.
- **2026 data loss:** Render's disk was never exported after the 2026-09-30 suspension.
  - 2026 wk1 and wk3 prop prices exist nowhere.
  - The served 2026 wk1-3 game-line projections exist nowhere; the fleet copies are the 2026-08-01
    preseason backfill.
  - The only 2026 prop capture is the primary tree's untracked
    `data/nfl_source/oddsapi_player_props_2026_wk1.csv`, which holds WEEK 2.
- **Market-only (consensus-fair) edges are NOT earned at the close** `[measured 2026-10-03, lane nfl-off-market-edge, findings_2026-10-03_nfl_off_market_edge.md]`: props 2023-25, board-median edges 3,226 bets, claimed +1.88%, realized +0.30% [-3.05, +3.95]; claims >=10% realize -31%/-45%; game lines 2022-24 -6.4% [-17, +6] on +2.2% claimed. Leave-one-out adds no value. Kalshi NFL prop asks (venue_direct, since 2026-09-30) average -5.6% fee-net EV vs the consensus at first sighting; the forward fee-net CLV reading is lane `nfl-kalshi-forward-clv` (scheduled 2026-10-06).
- **WHY THE PASSING-YARDS PROB WAS WORSE THAN A COIN, AND WHAT SHIPPED** `[measured 2026-10-07/08; fleet VERIFIED 2026-10-09 00:35Z, lane nfl-passing-yards-prop-coin CLOSED]`: cause = QB identity (a quoted START priced off relief/mop-up games; < 2 full starts = 5% of FIT rows, 68% of the excess LL), plus a log-normal under-lean and, for attempts, SACKS counted as attempts. LIVE on the fleet (018a7c64), read off the wk5 artifact: (1) under-2-starts refusal, refused_qb_starts 20-22 per build; (2) passing_yards priced from FULL STARTS only, blend w=0 (25/25 QBs match; mean P(over) 0.503); (3) passing_attempts on OFFICIAL attempts (sacks + 2pt excluded) from full starts, CV 0.4281, k=4, w=0.16 (24/24 QBs; projection - line median +0.38). Held-out read: yards LL 0.7341 -> 0.7074 (2024), attempts 0.7371 -> 0.7183 (2025). STILL at/worse than a coin and the book: biases removed, not edges. Switches: SYNDICATE_NFL_QB_STARTS_REFUSAL, SYNDICATE_NFL_QB_STARTS_ONLY_RATE (absent = ON). findings_2026-10-07_nfl_passing_yards_coin.md. **NO INFORMATION BEYOND THE LINE** `[measured 2026-10-09, checkout, lane nfl-qb-prop-info-beyond-line CLOSED]`: y ~ logit(p_book) + logit(p_model) fit on 2023 quotes, applied to 2024: model weight -0.24 [-0.78, +0.19] (yards), -0.10 [-0.81, +0.63] (attempts); combined - book 0.0000 / -0.0024, CIs span 0. The model's edge on these markets is noise around the line; findings_2026-10-09_nfl_qb_prop_info_beyond_line.md. Also tested 2026-10-09 (lane nfl-qb-prop-unpriced-inputs): game-day WIND and QB PRACTICE status add nothing beyond the line either (all CIs span 0; practice underpowered). Every public input the platform holds is priced by the kickoff line; findings_2026-10-09_nfl_qb_prop_unpriced_inputs.md.
- **Segments (1H/quarters):** 0 gradable games. Prices exist on the fleet only for 2026-10-02 commence,
  and no consumer prices NFL segments.
- **Kalshi NFL prop +EV asks lose to the close after the fee** `[measured 2026-10-26, lane nfl-kalshi-clv-pooled, findings_2026-10-09_nfl_kalshi_clv_pooled.md, pre-registered, fleet data copied read-only]`: first fee-net +EV liquid Kalshi ask per line+side (>= 3-book consensus, production taker fee), weeks 4-7 2026: fee-net CLV -1.96% [-2.80, -1.14] game-clustered, n_with_close 196 / 56 games (wk4-6 alone -2.12% [-3.15, -1.09], n 150); gross of fee +1.76% [+0.81, +2.72]; control -6.52%. The edge exists before the fee and not after it at the full taker rate (NFL prop series unmapped, so an upper bound). Realized ROI spans 0 (+2.2%, n 193). Receptions 214 of 240 bets.

## [ncaaf-sim-view-coverage] NCAAF GAME LINES CARRY A SIM VIEW ON EVERY MARKET; EDGES ARE BOUNDED BY THE 15-POINT CAP; STAKES STAY ON PRICE `[measured 2026-09-18 on the served board, web + refresh-worker `983c77e9`, lane ncaaf-board-sim-coverage]`

- **Coverage, first build after the deploy (17:22:07Z):** FBS spreads with `projected` **186/186** (was 0 -- the margin had been blanked by design until the user reversed it: "they should be shown, period"); FBS game-line rows with a sim view **443/444**; games with any sim **56/74**, the 18 without all FCS opponents (SP+ is FBS-only -- no pregame model by construction).
- **Join:** tolerant of a neutral site listed the other way round (CFBD `Arizona State @ Kansas` at Wembley vs OddsAPI the reverse -- numbers restated in the board's frame, `orientation_flipped`), a kickoff drifting +/-1 day from the schedule copy (`kickoff_date_shifted`; the join reads the git 08-01 `games_2026.json.gz` after every deploy), and games absent from that copy (`undated`). Replay on production inputs: 53/18/3 unmatched -> 56/18/0.
- **Edges:** every two-sided pregame NCAAF game row now carries `edge_vs_market_pct`; **196/444** FBS rows keep a `model_edge_pct` on the Layer 2 row. **244 of the 248** without one have a sim-vs-market gap > 15 points, which `layer2_board._MODEL_EDGE_MAX_POINTS = 15.0` drops (platform-wide; user 2026-09-18: keep the cap). The rows still show the projection and probability. Ranking weight is further cut by `_apply_skill_reliability` off `NCAAF_MEASURED_SKILL`.
- **Sizing:** `portfolio_commit._PRICE_BASIS_SPORTS_DEFAULT = {"ncaaf"}` -- NCAAF stakes are sized market-fair even with a sim edge (user: "Show edges, size on price"). First plan after the deploy: **40/40** NCAAF positions `market_fair`, 0 with model probability != fair; the sim edge is RECORDED on the position.
- **`/ncaaf`** opens on the week_state target (week 3 on 2026-09-18); web's legacy recommendations_summary index (6 weeks tracked, only week 1 populated) no longer vetoes it.
- **Ratings:** from 2026 week 3 the pregame generator prices on `inseason_blend_ppa` (prior-season SP+ blended with season-to-date per-game PPA, weight n/(n+2)) -- first applied 2026-09-18 23:16:15Z, web's wk3 CSV 57/57. The current-season SP+ copy is re-fetched when > 6 days old (refreshed 23:16:11Z; CFBD's 2026 SP+ had moved on every name-matched team since the 09-05 snapshot). Backtest (held-out 2025 wk3-15, 644 games): margin MAE 16.33 -> 12.83, still +0.93 behind the close; totals NOT measured (`findings_2026-09-18_ncaaf_inseason_blend.md`). The live re-sim prices on the same blend since refresh-worker `c03351aa` (first tick 2026-09-19 00:57:50Z, `sp_ratings_source inseason_blend_wk3`); `SYNDICATE_NCAAF_INSEASON_BLEND=off` reverts both. **Forward grade, 2026 wk3-4 pregame snapshots, n=113 (measured 2026-09-28, `findings_2026-09-28_ncaaf_inseason_blend_forward.md`):** margin MAE blend 12.01 vs refreshed-2026-SP+ 11.38 vs DK close 10.06 (blend-SP+ +0.63 [-0.85, +2.07], unresolved); total MAE 13.80 vs 15.04 vs 12.38 (blend-SP+ -1.24 [-2.44, -0.04]). The backtest's -3.50 margin gain was vs PRIOR-season SP+ and does not transfer.
- **Player data:** Ask answers a typed NCAAF player question with last-N games, a 2026 season-to-date row and the published prop projection (web `b7faeb34`). `NCAAF_PLAYER_STATS_ENABLE_REFRESH_WORKER_AUTORUN` is `true`; the refresh runs daily ~22:48Z and chains the prop-projection build (`ncaaf_prop_projections_<S>_wk<W>.json`, allowlisted): first produced 2026-09-18 22:57:37Z (2,475 players, 5,911 projections), 197/209 NCAAF prop rows `projected` on the next board. Production's snapshot held 8,115 rows (2026 weeks 1-2, no 2025) that day, so last-season priors fall back to the role prior. Prop skill against prices: MEASURED 2026-10-02 and UNRESOLVED -- 350 rows / 22 games of real de-vigged wk4 prices, every market's CI spans 0 (`findings_2026-10-02_ncaaf_lines_props_backtest.md`). Against the player's own as-of mean (2025, as-of, n 4k-16k) the shipped mean WINS on passing yds/TDs, rushing yds, receiving yds and LOSES on receptions. Anytime TD is quoted one-sided (yes only) and cannot be graded against a book.
- **Accuracy diagnosis (lane `ncaaf-lines-props-backtest`, 2026-10-02; USER DECISION: every line is its own decision -- no market-wide gate):** 2025 season as-of through the production generator (626 of 644 games, wk3-14) vs the CFBD close: margin +0.90 MAE [+0.52, +1.30], total +2.16 [+1.49, +2.82] (also worse than naive team averages), h2h Brier +0.0096 [+0.0005, +0.0191], cover +0.021, over +0.055 -- all significant. 2026 production pregame (n=113, rebuild = production 113/113): margin +1.95 [+0.85, +3.02], h2h +0.039 [+0.013, +0.064]. Causes: margin/h2h = rating quality (model-minus-close carries no information: slope +0.05, n=626; home margin under-projected 1.96 pts vs the close's 0.67); totals = means 2x the market's spread (slope 0.33); cover/over probabilities priced off the model-vs-line gap (p<0.35 comes in 0.56); segments h1 -2.4, h2 +1.6. Props: lost 2026 wk1-2 logs on the fleet cost receiving yds +3.02 MAE [+2.24, +3.80], rushing +1.80. Ranked fixes with out-of-sample impact (total shrink k=0.30 -> 2026 MAE 12.16 < book 12.38; market-anchored over probability beats the book on 2026, Brier -0.0024 [-0.0048, -0.0001]) in `findings_2026-10-02_ncaaf_lines_props_backtest.md`.
- **Total-level shrink `[2026-10-05 14:18Z, VERIFIED on the local fleet, lane ncaaf-total-level-shrink]`:** pregame `NCAAF_TOTAL_LEVEL_SHRINK` 0.5 (68832abf) and live `NCAAF_LIVE_TOTAL_LEVEL_SHRINK` 0.3 (ad231ea0) are in the code refresh-worker (code=1111942f) and live-odds-worker (code=d7955a3c) run; neither SYNDICATE_ override key is set. One module, `syndicate/features/ncaaf/total_level.py`; market-implied FCS games exempt (1.0). Off switches: SYNDICATE_NCAAF_TOTAL_LEVEL_SHRINK=1 / SYNDICATE_NCAAF_LIVE_TOTAL_LEVEL_SHRINK=1. NOT YET SEEN: a live NCAAF snapshot stamped level shrink 0.3 (no game live since the load; next slate by Sat 10-10).

## [nfl-live-prop-capture] NFL PER-QUARTER PLAYER PRODUCTION IS CAPTURED AND RETRIEVABLE — the allowlist alone moved ZERO bytes `[verified end-to-end 2026-09-28T15:36Z, refresh-worker 02948aa0 + web 451f9fa6, lane nfl-ncaaf-live-props]`

`live_player_box` fetches the right rows during a live game and caches them
IN-MEMORY ONLY, so every live slate generated the dataset and threw it away.
`nfl_source/live_prop_capture/<date>.jsonl` now persists one snapshot per
(event, period) for periods 1-3, idempotent on a sibling `.done` marker.

**RETRIEVAL TOOK THREE DEPLOYS BECAUSE `HOT_ARTIFACT_PATTERNS` IS READ ON THREE
SIDES AND NONE OF THEM MOVES A FILE.** Allowlisting makes a path ELIGIBLE. The
capture is written on refresh-worker, which serves no HTTP; the stream/export
routes are served by **web off WEB's disk**. Retrieval after the allowlist alone
returns **404, not 403** — the worse failure, because it reads as "the capture
never happened".

    e0755d0f  refresh-worker  allowlist        (eligible; moves nothing)
    451f9fa6  web             allowlist + push
    02948aa0  refresh-worker  sweep, above every early return

**VERIFIED:** worker swept 3m33s after boot (`15:36:31Z SWEEP found=1
published=1`); `fetch_prod_artifacts_paced.py --pattern
nfl_source/live_prop_capture/*.jsonl` returned **62 rows off web** — event
401872962, period 3, **`clock_seconds_at 0`**, score 16-16, all 12
`CAPTURED_FIELDS` on all 62 rows. `clock_seconds_at` is the field that
distinguishes a genuine quarter boundary from a tick that merely landed inside
the window; a cutoff fit that ignores it is assuming its own premise.

**THE SWEEP'S HOOK PLACEMENT IS LOAD-BEARING, measured:** at the top of
`_maybe_capture_prop_snapshot` (above every early return) it ran 3m33s after
boot. Inside `record_quarter_snapshot` it fires only on a boundary ATTEMPT — and
on 2026-09-28 the tick ran every ~5 min emitting `no_period_or_clock=16` while
the slate held ONE game whose first boundary was **9.5 h away**.

**NOT YET MEASURED IN PRODUCTION:** the push on a FRESH snapshot. Only the sweep
over an existing file has run live.

## [nfl-prop-distribution-too-narrow] THE NFL PROP MODEL'S SPREAD IS 0.21x-0.65x OF PLAUSIBLE, AND THE SPREAD NEVER GOT THE SMALL-SAMPLE TREATMENT THE MEAN DID `[measured 2026-09-28, served payload + source, lane layer2-triad-alignment]`

Implied sd back-derived from the model's own rows, `(projected - line) / z(model_prob_over)`:

    Rushing Attempts 0.97 (0.21x)   Receptions 0.70 (0.35x)   Passing Yards 23.86 (0.37x)
    Passing TDs 0.50 (0.50x)  Receiving Yards 18.06 (0.64x)  Rushing Yards 19.63 (0.65x)
    Passing Attempts 5.78 (0.96x)   Interceptions 1.00 (1.25x)

An implied sd of **0.97 on rushing ATTEMPTS** says a back's carry count is known
to within one carry. `player_stats.py:541` returns `statistics.pstdev(values)`
over as few as 2 games:

1. **`pstdev` is the POPULATION sd (/n)** where a SAMPLE sd (/n-1) is wanted --
   understating 29.3% at n=2 and 18.4% at n=3, and `player_rate` filters
   `week < week` so n is 3 at week 4.
2. **NOTHING SHRINKS THE SPREAD, and this dominates.** A player with consistent
   usage (17/16/18 carries) yields `pstdev ~= 0.82` and the model asserts near
   certainty -- reproducing the measured 0.97 exactly. **`#471` established this
   defect for the MEAN of `anytime_td` and fixed it with swept Gamma-Poisson
   shrinkage (`ANYTIME_TD_SHRINKAGE_K = 12.0`, Brier 0.1973 -> 0.1680 on 8,464
   held-out rows). The identical argument for the SPREAD of every other market
   was never made.**

**THE "SEPARATE DEFECT" IN THE MEAN IS RETRACTED** `[diagnosed 2026-09-28]`. I
wrote that the mean is often far from the line (Boston 77.0 vs 35.5) and called
those rows wrong. **The estimator is UNBIASED:** the rolling mean against the
player's OWN future realised mean (both expectations, so single-game variance
cancels) is 0.983 / 1.019 / 1.000 / 0.978 for receiving_yards, rushing_yards,
receptions and passing_yards, and flat across n. The apparent bias was two
artifacts: (a) SELECTION -- on all rows the estimator UNDER-predicts (0.955-0.972)
and only over-predicts once conditioned on a high rolling mean (1.07-1.16),
decaying with n, which is regression to the mean; and (b) a ~20% MEAN-vs-MEDIAN
gap that is arithmetic, not disagreement -- a line sits near the median and these
markets are right-skewed (receiving_yards mean/median 1.206, rushing_yards 1.203),
with `passing_yards` at 0.987 as the control, symmetric because QBs always play.
The real residual is that the Normal is CENTRED ON THE MEAN against a line at the
median, overstating P(over) on skewed markets -- which is what the log-normal
blend exists to correct and was re-fitted for. Full working:
`.syndicate/findings_2026-09-28_nfl_mean_bias.md`.

**THE CONSTRAINT ON ANY FIX:** `_COVER_PROBABILITY_BLEND_WEIGHT` (`props.py:205`)
is a FITTED table calibrated on top of the current too-narrow sd, so widening
requires RE-FITTING it in the same pass (`model_engine_standard.md`: two
mechanisms shipped together produced a NEGATIVE interaction in 4 of 4 markets).

**NOT VERIFIED:** the raw game logs. `resolve_player_id` returns nothing in a
session worktree (`data/` is excluded), so the implied sds are back-derived from
production and the estimator is read from source, but no individual player's log
was inspected.

**COMPLETE AND DEPLOYED 2026-09-28: ALL EIGHT NFL PROP MARKETS PASS THE `#499` BAR.** Aggregate worst powered bucket **0.0811** (was 0.2231, five of eight failing), Brier 0.210901, held out 2024-25 through the shipped function. `41f14c3e` live on all three services 20:42-20:43Z, verified by content. Per-market: passing_yards 0.1324, passing_attempts 0.1463, passing_tds 0.0318, rushing_yards 0.0359, rushing_attempts 0.0404, receiving_yards 0.0740, receptions 0.1167, interceptions 0.0690. **IN EFFECT NOWHERE until the projection artifact rebuilds** -- reading scheduled 09-29 12:30 CT.

**SWEPT OUT OF SAMPLE 2026-09-28** (`scripts/calibrate_nfl_spread_shrinkage.py`,
fit 2022-23, reported 2024-25, graded through the PRODUCTION probability function
against real settled outcomes). SELECTED `estimator=stdev, k=3.0` on a genuine
convex minimum, with `stdev` beating `pstdev` at every k. **Held out on the SAME
28,618 rows: Brier 0.192516 -> 0.189037 (-0.003479), cov80 0.7011 -> 0.7541.**
Estimator fix -0.001989, shrinkage a further -0.001490 -- roughly equal, so
shipping one leaves half the gain. **STILL A PARTIAL FIX: cov80 0.7541 against a
0.80 target**, so the distribution remains too narrow after both.

**A COVERAGE "WIN" THAT IS NOT ONE:** 39,094 of 67,712 held-out rows are
unpriceable today (`raw sd == 0`) and any shrinkage rescues them -- but measured
on 2025, **99.4% are STRUCTURAL ZEROS** (`mean == 0`: a receiver's passing yards).
Counted, never folded into the Brier. The first pilot showed shrinkage winning by
-0.0516 purely because those rows entered one arm and not the other; pinning the
population removed the entire effect and the real one is 15x smaller.

**MUST SHIP WITH IT:** `_COVER_PROBABILITY_BLEND_WEIGHT` was fitted on top of the
current too-narrow sd, so `k=3` is best GIVEN that blend; widening the sd requires
re-fitting it in the same pass.

**SHIPPED AND DEPLOYED 2026-09-28** (`cf2cdbae` + `c3874b91`, live on web / refresh-worker / live-odds-worker, verified BY CONTENT `discrete=5 spread=2`; **IN EFFECT NOWHERE** until the prop projection artifact rebuilds -- `props.py` skips recomputation when the artifact answers and it predates every deploy): `stdev` + usage-scaled CV
shrinkage at a GLOBAL k=6, with the blend RE-FITTED (6 of 8 weights adopted, 2
rejected for losing out of sample). Held out 2024-25, high-usage p70, same 8,629
rows: **Brier 0.219600 -> 0.211765, worst bucket 0.2231 -> 0.0878 -- the first NFL
prop configuration to PASS the `#499` bar.** cov80 OVERSHOOTS to 0.8906 against
0.80: too narrow became somewhat too wide.

**A FALSE VERIFICATION WAS CAUGHT AND CORRECTED IN THE SAME PASS.** Two blend
re-fits measured the OLD spread, because
`backtest_nfl_props._rate_from_log` is a LOCAL COPY of `player_rate` whose
docstring said "identical math" and still called `pstdev`. They returned numbers
identical to SIX DECIMAL PLACES across eight markets -- impossible over a 3-5x
wider sd, which is what exposed it. `_rate_from_log` now calls the production
function.

**PER-MARKET `k` IS REFUTED** on its own out-of-sample grade: pooled Brier gain
-0.000077 (1% of the shrinkage's own -0.0078), 5 markets better and 3 worse, and
bucket gaps moving BACKWARDS on the two best-calibrated markets. `k` is done as a
lever.

**THE 3 MARKETS STILL FAILING SPLIT IN TWO.** `interceptions` (5 distinct
outcomes, P(0)=0.52) and `passing_tds` (6 distinct, P(0)=0.18) are DISCRETE -- a
continuous CDF cannot be calibrated against that support at any sd, which is why
per-market k moved them the wrong way. They want the `anytime_td` treatment (a
rate/count model, already precedented in `_nfl_prop_model_probability`).
`passing_attempts` (57 distinct) is the one genuine k case: fails at k=6 (0.1619),
crosses at k=2 (0.1463), NOT shipped.

Full working: `.syndicate/findings_2026-09-28_nfl_prop_model_diagnosis.md`,
`..._nfl_spread_shrinkage_sweep.md` and `..._nfl_per_market_k.md`.

## [nfl-model-edge-suppressed] NFL'S MODEL EDGE REACHES 3% OF THE SERVED BOARD, AND THE 15-POINT GUARD IS RIGHT TO REJECT IT `[measured 2026-09-28 on the served payload, lane layer2-triad-alignment]`

`model_edge` is the model's ONLY route into the score: `sim_component != 0`
tracks it exactly in every sport (nfl 6/6, ncaaf 127/127, soccer 1/1). Where it
is absent the row ranks on market EV alone and the model contributes zero --
while `score`/`score_v2` are present on 200/200 rows, so a field-list check
reads as "scoring applied" either way.

    sport   rows_with_model_edge/scored     served w/ model_edge
    nfl            91/682  = 13.3%               6/200  =  3.0%
    ncaaf         505/1000 = 50.5%             110/200  = 55.0%

Same engine, opposite outcome: NCAAF game rows 127/200 (64%) carry an edge; NFL
game rows **0 of 83**.

**THE CAUSE IS THE MODEL, NOT THE BOARD.** `_MODEL_EDGE_MAX_POINTS = 15.0`:

    sport   |edge| median   above cap   signed median   real-fair-only median
    nfl        31.41          86%         +21.21              21.92
    ncaaf      11.04          36%          -3.54              10.90

Served examples: `model=0.0002 fair=0.5101` (Judkins rush 55.5),
`model=0.9844 fair=0.5` (Watson pass 187.5). **Do not raise the cap** -- these
are the failure it exists for. 39 of 44 NFL rows also carry
`model_skill.sample_games = 0`.

**A SECOND DEFECT WAS CLAIMED HERE AND IS RETRACTED** `[same day, before any code
changed]`: that 12 of 50 NFL rows price against a "placeholder" 0.500 fair.
Recomputing the de-vig from the served book prices gives 0.4964-0.5002 on exactly
those rows -- NFL props are quoted near-symmetrically (Watson DK -112/-112, FD
-114/-114), so 0.500 is CORRECT market data. Their larger |edge| median (48.44 vs
21.92) is evidence about the MODEL, not the market: `edge = model_prob - fair`, so
a 0.500 fair is where a confident-but-wrong model shows its widest arithmetic gap.

**NOT A REGRESSION, and nearly filed as one:** NFL game `projection` coverage
reads 6% only because the board mixes three slate dates. Tonight's game is 5/5 =
100%; future weeks are 0% and correctly so. `[nfl-board-projection-coverage]`'s
2026-09-04 metric (`unmatched_game_rows`) no longer exists in the book-grid
payload and was NOT reproduced like-for-like.

Full working: `.syndicate/findings_2026-09-28_model_edge_coverage.md`.

## [nfl-board-projection-coverage] NFL BOARD PROJECTION COVERAGE IS 100% `[measured 2026-09-04T23:19:34Z on the served payload, lanes nfl-projection-et-datekey + nfl-la-rams-alias]`

`/api/board/book-grid?sport=nfl` reads **`unmatched_game_rows` 0** of 1,251 game rows;
all 78 Los Angeles Rams rows carry a projection. Two defects, two commits:

    299  baseline
     78  `52870f57`  the projection join compared a UTC day against an ET day
      0  `fb7a1f96`  nflverse writes the Rams `LA`; `_NFL_ALIAS_TO_NAME` knew only `LAR`

**CONFIRMED TWICE, on two different deployed commits and two different rebuilt
artifacts** — so this is not a one-artifact fluke:

    2026-09-04T23:19:34Z  refresh-worker `ea1e3ac0`   unmatched 0 / 1,251, Rams 78/78
    2026-09-05T02:18:14Z  refresh-worker `3a9153f4`   unmatched 0 / 1,251, Rams 78/78

web is ALSO on `3a9153f4` (live 2026-09-04T23:02:47Z). Verified by CONTENT, not only
ancestry: `git show 3a9153f4:.../team_aliases.py` carries the `"la"` entry, and both
`fb7a1f96` and `52870f57` are ancestors. Several sessions have deployed both services
since, and the fix has survived each — it is on `main`, so it rides along.

**THIS ENDPOINT SERVES `source: "precomputed_artifact"` — refresh-worker's output,
NOT web's request path.** A web deploy of the same commit moved the number by ZERO;
it moved only once refresh-worker had the commit AND rebuilt. Anyone changing
`attach_nfl_game_projections` or `team_aliases` must deploy **refresh-worker** and wait
for a rebuild before reading. Tells that the request path did not run: no
`projection_coverage` key in the response, and `projection` ABSENT (not null) on rows.

**nflverse vocabulary, enumerated over all of `data/nfl_source/schedule_2026.csv`:**
32 distinct codes, `LA` (Rams) and `LAC` (Chargers) present, **`LAR` absent entirely**,
`WAS` not `WSH`. `_NFL_ALIAS_TO_NAME` now resolves all 32.

## [ncaaf-zero-orders-is-two-gates] NCAAF ZERO ORDERS — SUPERSEDED 2026-09-11: the paper portfolio HOLDS NCAAF orders and they GRADE end-to-end; the two-gate analysis below is the 2026-09-01 state `[verified 2026-09-01, lane game-market-entry-roi-curve; superseded 2026-09-11, lane nfl-prop-grading]`

**SUPERSEDED 2026-09-11** (measured on `/api/portfolio/paper`; `deploys.md` 2026-09-11 08:50 CT, `4d7213d1`).
- **NCAAF orders exist.** Plan date 2026-09-10 holds **517 distinct NCAAF orders on 72 games**:
  - 211 in the portfolio book (`venue: paper`)
  - venue-comparison: `paper:prophetx` 178, `paper:novig` 74, `paper:kalshi` 54
- **They GRADE end-to-end.** On 2026-09-10, `paper_settlement` graded 20 FAMU @ MIA orders (plans 09-08 to 09-10) in its 21:55 and 22:37 CT runs. Every outcome is consistent with its `settled_value`.
- **What let them past the two gates below:**
  - `e6d5ab29` (2026-09-04, an operator decision) lets a NAMED sport size on market fair through the allowlist `SYNDICATE_PORTFOLIO_MARKET_FAIR_SPORTS`.
  - That key reads `mlb,nba,wnba,nhl,nfl,ncaaf,ncaab,soccer` on refresh-worker since 2026-09-16 20:58:44Z (USER DECISION: EV-only staking in every sport; it read `'ncaaf'` from 2026-09-04 to 2026-09-16). The in-play refusal of market-fair-only rows is KEPT by user decision.
  - `pick_gate`'s model denial is unchanged; sizing no longer needs the model edge.
  - This is the "explicit choice to size on market basis" that `#627`'s LIFT_CONDITION named.
- Read the analysis below as the 2026-09-01 state, not the current one.

The board is alive: `/api/board/layer2-shortlist?sport=ncaaf` serves **480 rows**,
`per_sport.ncaaf.selected=480`. The first zero is the SIZING input.

    model_edge_pct numeric     0 / 480      <- what the sizing path reads
    ev_pct         numeric   480 / 480
    ev_basis       market_fair on 480 / 480

1. `football/pick_gate.py` denies the MODEL claim on a measured out-of-sample
   loss: 2023 SP+ → 2024, n=2,233 clean, model margin MAE **15.775 vs market
   12.212, +3.563 at t=+17.20**, losing to the OPEN line by nearly as much and at
   every scale 6..24. Default deny; serving requires a recorded WIN.
2. `portfolio_commit.py:267` refuses any row with no `model_edge_pct`, by design
   ("a legitimate way to RANK and not a basis on which to SIZE"). **This is the
   gate that actually kills NCAAF**, since every served row is `market_fair`.

**`pick_gate`'s 2026-08-29 `(sport, market, BASIS)` re-key cannot produce orders
on its own** — it un-blocked RANKING; sizing still needs a model edge the gate
denies. Changing this is a PRODUCT DECISION, the position `#624` step 6 holds for
MLB props. **NCAAF settlement was verified end-to-end on 2026-09-11** (FAMU @ MIA, 20 orders; see the
SUPERSEDED note above). Re-read `#627`'s LIFT_CONDITION tripwire against that.

## [ncaaf-team-registry-two-files] THE RESOLVER READS THE *SNAPSHOT*, AND THE FILE BESIDE IT IS OLDER AND DIFFERENT `[measured 2026-09-03]`

Two registries live in
`data/ncaaf_source/source_artifacts/data/processed/team_registry/`:

| | `..._snapshot.csv` **(READ)** | `ncaaf_team_registry.csv` (not read) |
|---|---|---|
| `St. Anselm` | 0 | 1 |
| `Albany State GA` | 0 | 1 |
| St./Saint schools | 12 | 11 |

Same row count, different contents. **`resolve_team` / `_alias_map` read the
SNAPSHOT** (`oddsapi_lines.py:190` via `team_registry_snapshot_path()`), and
`feature_payload.py:136` reads snapshot first with the plain registry only as a
fallback. The snapshot is newer and authoritative: written by `d195be63`
(2026-08-26, "build the 2026 team data") from a live CFBD
`fetch_team_catalog(season=...)`; the other was last touched `4c5583fa`
(2026-08-01).

**The 2026 catalog RENAMED schools rather than dropping them:**
`St. Anselm` -> `Saint Anselm`, `St. Francis (PA)` -> `Saint Francis`,
`Albany State GA` -> `Albany State`. Three tests asserting the pre-2026
spellings failed while the resolver was correct throughout — `fold()` produced
the right keys and `_alias_map` was not dropping them as ambiguous; nothing
claimed those keys because the rows are not in the file that is read.

**How to avoid re-deriving this:** before concluding `resolve_team` is broken,
print `team_registry_snapshot_path()` and grep THAT file. Grepping the
sibling `ncaaf_team_registry.csv` will show the team and prove nothing.

## [smartsim2-total-carrier] THE ENGINE OVER-APPLIES TEAM QUALITY TO THE TOTAL IN BOTH FOOTBALL SPORTS, AND THE IN-ENGINE DIAL CANNOT REACH THE TARGET `[measured 2026-09-23, lane smartsim2-total-nonlinearity]`

Everything here is MEASURED on pinned 5x5 grids (one direction held at exactly
zero, R2 0.93-0.99) or on held-out fits. **Nothing here is armed.**

**THE ENGINE'S RESPONSE, in each sport's own units:**

    NFL     LEVEL  +16.092 / -11.405    DIFFERENCE  +7.3493 / -4.8940
    NCAAF   LEVEL  +23.172 / -14.207    DIFFERENCE  +9.5921 / -5.2508   (PROMOTED profile)
    NCAAF   LEVEL  +17.002 / -11.043    DIFFERENCE  +7.4558 / -4.9287   (shipped default)

The DIFFERENCE response is near-identical across sports and profiles, so it is
**a property of the shared engine, not of either sport's calibration**. And
**production's NCAAF profile responds MORE strongly than its shipped default**.

**WHAT ACTUAL OUTCOMES SUPPORT** (fitted on totals, never the market):

    NFL     keep offence 0.438   defence 0.026   (train 2023-24 n=544, test 2025 n=272)
    NCAAF   keep offence 0.112   defence 0.399   (train 2024 n=655, test 2025 n=645)

NCAAF's use the AS-OF-WEEK `blend_ppa` k=2 rating the generator really runs
(`backtest_ncaaf_total_units.py --asof`). A prior-season-SP+ basis is a DEGRADED
rating returning roughly half those ratios (0.062/0.253) -- a lower bound, not a
setting.

**THE IN-ENGINE DIAL IS THE WRONG-SIZED LEVER, AND THIS IS THE LOAD-BEARING
FINDING.** Armed at each sport's fitted ratios, the REALISED keeps are:

    NFL     set 0.438 / 0.026  ->  realised 0.759 / 0.572
    NCAAF   set 0.112 / 0.399  ->  realised 0.860 / 0.919

`drive_success` is ONE channel; the yardage formula
(`offense_rating*3.0 - defense_rating*2.2`) carries the rest untouched. So
`[nfl-total-level-gain]`'s PRE-ENGINE shrink is the correct lever for the LEVEL
-- it scales every channel proportionally -- and stacking the two would
over-shrink (0.3 x 0.759 ~= 0.228 against a 0.438 target).

**`drive_success_anchor` WAS WRONG FOR BOTH SPORTS: 0.40 -> 0.3271.** Only
`anchor == E[raw]` makes the shrink mean-preserving, and the population mean of
the unshrunk `drive_success_probability` through production's empty-payload path
measures **0.3271** for NFL (n=32) and NCAAF (n=1309) alike -- under that path it
is not a per-sport quantity. The 0.073 error is exactly the +3.86 mean-total
drift seen when a sensitivity was swept to 0.3.

**THE CAUSE IS NOT A BUG.** Points-per-drive is CONVEX in yards-per-play, which
is real football. What the engine LACKS is what cancels it in reality: blowout
damping (Q4/Q1 scoring ratio 1.447 matched vs 1.412 mismatched -- unchanged).
That mechanism is built and INERT, and does NOT fix the difference response
(slope +5.93 at strength 0.0, +6.00 at 0.9): at realistic mismatches the average
margin is ~5 points, so a 14-point-lead trigger never fires.

**EVERYTHING FROM THIS WORK IS INERT BY DEFAULT AND VERIFIED INERT** (default
regenerations reproduce the pre-change file on all 14 games and all 8 fields):
blowout damping 0.0, `SYNDICATE_NFL_TOTAL_DIFF_CORRECTION` absent = 0, split
offence/defence sensitivities 1.0/1.0, corrected anchor.

**DO NOT RE-FIT ANY ONE OF THESE IN ISOLATION.** Pre-engine ratings, in-engine
drive success and the post-engine output correction are three calibrations
around ONE carrier; each fit is valid only in the configuration it was measured
in.

## [nfl-total-level-gain] THE TOTAL WAS PRICED FROM A GAIN NOBODY FITTED, AND IT IS NOW SHRUNK AND VERIFIED ON THE SERVED BOARD `[measured and DEPLOYED 2026-09-23, lane nfl-total-sum-direction-scale]`

**THE DEFECT.** The margin reads the two teams' rating DIFFERENCE and the total
reads their LEVEL. `NFL_RATING_SCALE` was fitted by OLS of ACTUAL MARGIN on the
DIFFERENTIAL (see `[nfl-rating-units]`), and the level inherited that gain for
free. Measured on the served 2026 wk3 board: model total SD **9.02** against a
market **2.51**, MAE vs market 6.73, worst miss 14.3 (CIN @ PIT priced 33.2
against a close of 47.5) -- while the MARGIN over the same 16 games was fine
(SD 5.58 vs 4.86, MAE 2.38). Mean bias was +0.29 and corr +0.652: unbiased,
correlated, over-amplified -- a GAIN defect, not a level or sign defect.

**THE FIX, FITTED ON ACTUAL TOTALS AND NEVER ON THE MARKET.** Train 2023-24
(n=544), scored on a held-out 2025 (n=272), `backtest_nfl_rating_units.py
--total-level`. `NFL_TOTAL_LEVEL_SHRINK = 0.3`, applied to the two teams' common
LEVEL and leaving every difference intact. `SYNDICATE_NFL_TOTAL_LEVEL_SHRINK`
overrides; `1` is the kill switch and is byte-exact.

**VERIFIED ON THE SERVED BOARD 2026-09-23** (refresh-worker `b4fe8cc0` live
14:40:51Z; artifact rebuilt 15:41:55Z carrying `rating_source
...+level_shrink_0.3`):

    total SD            9.02 -> 4.47    (market 2.51)
    MAE vs market       6.73 -> 2.60
    games 7+ pts off       9 -> 1
    worst miss          14.3 -> 8.7
    margin SD           5.58 -> 5.29    (market 4.86; the level shrank, the difference did not)

**THE BASELINE ABOVE IS POPULATION SD (`statistics.pstdev`, ddof=0), AND A MONITOR MUST MATCH IT.** A scheduled re-reading on 2026-09-23 used the SAMPLE SD and every figure came out exactly sqrt(16/15) = 3.28% high on n=16 -- 4.47 read as 4.61, 2.51 as 2.59 -- on a byte-identical artifact that could not have changed, and its ledger row annotated the market as `(was 2.51)` as though lines had moved. Unpinned that is a PERMANENT phantom regression which would disguise the first real one. The task prompt now pins ddof=0; a re-run reproduced 4.47 / 2.51 / 2.60 / 5.29 to the digit.

**WHAT THIS IS NOT.** It is not a market-fit. The shrink improves accuracy
against ACTUAL totals, not only against the market: held-out 2025 MAE 10.97 ->
10.68 (market 10.39), and on 2026 wk1-2 production files scored against real
scores 12.98 -> 12.26 (market 11.19). **The model still LOSES to the close on
totals and must not price them** -- the same disposition `[nfl-rating-units]`
records for the margin.

**THE RESIDUAL IS NAMED AND CANNOT BE REACHED FROM HERE.** CIN @ PIT stays -8.7
from the market: the sim's own non-level variance. The dispersion model
(`SD_after/SD_before = sqrt(lambda^2*R2 + 1-R2)`) predicted 3.9 and measured
4.47, so it runs ~15% optimistic and should not be quoted tighter.

**A SECOND, SEPARATE DEFECT IS OPEN AND NOT FIXED (`#686`).** The engine's total
also responds to the rating DIFFERENCE -- measured causally with both sums
pinned at zero: NFL `+7.3493*off_diff -4.8940*def_diff`, NCAAF promoted
`+9.5921/-5.2508`. Reality gives that direction a coefficient of zero. The
correction for it is LANDED AND DISABLED because removing it bought nothing
measurable (t=-0.79, better on 139/272). See `[smartsim2-total-carrier]`.

## [nfl-rating-units] NFL'S SIM COULD NOT TELL TEAMS APART. THE CAUSE WAS THE SCALE CONSTANT, **NOT** A UNITS DEFECT — that diagnosis is FALSIFIED `[measured 2026-09-06; corrected and DEPLOYED 2026-09-07/08, lane nfl-rating-units]`

**UPDATE 2026-09-08 — THE UNITS DIAGNOSIS BELOW IS FALSIFIED, AND THE SCALE IS NOW LIVE.**

Per-play and per-game rating differentials are **the same signal**: Pearson
r = 0.99689 (2024) and 0.99668 (2025), SD ratio ~60x. The conversion is a LINEAR
RESCALING carrying no new information, and head to head on held-out 2025, each
with its own fitted coefficient, they are indistinguishable (MAE 10.58 vs 10.60).
So the flatness was never about the denominator — it was `NFL_RATING_SCALE`.

**THE PRICING VERDICT BELOW STANDS AND WAS INDEPENDENTLY REPRODUCED.** A second
implementation (`scripts/backtest_nfl_rating_units.py`, walk-forward, fit
2023-24, scored on 2025) gets model MAE 10.58 vs market 9.79 and straight-up
60.2% vs 64.2% — matching the 10.495 / 9.722 / t=+3.34 recorded below. **The
model still loses to the close and must not price.**

**WHAT CHANGED IS THE DISPOSITION, BY EXPLICIT USER DECISION**
`[2026-09-07: "Implement and ship before the opener"]`. `NFL_RATING_SCALE` is
now **20.0** and `SYNDICATE_NFL_PPG_RATINGS=1` is set on refresh-worker
(`abc56f64`, live 02:09:30Z). The section below concluded *"the units correction
stays gated OFF and no scale constant is adopted"*; that was a decision about
PRICING, and this is a decision about DISPLAY — the board was presenting 16/16
of week 1 as coin flips, which is false. **Whoever reads this should know the two
dispositions differ and the later one was taken with the earlier in view.**

**IT IS THE ACCURACY-OPTIMAL SCALE, NOT THE DISPERSION-MATCHING ONE** — which is
the distinction the section below warns about. Measured on 2026 wk1 at scale 20:
predicted `margin_mean` stdev **4.379**, against the MAE-optimal **4.36**
recorded below and the market's ~6.2. It is SHRUNK relative to the market, which
is the direction accuracy wanted.

**AND IT CLOSES THE `DERIVED, NOT VERIFIED` ITEM BELOW.** The implied scale ~25
was derived through `b=8.55` with the linearity check void (that job measured
the unfixed path). This did not derive it: the engine was RUN at scale 20 on
real 2026 wk1 inputs, twice, flag off vs on, and the realised spread is 0.980 ->
4.379 with `rating_source` unchanged in both arms. The transfer is measured now,
not assumed.

**OBSERVED IN PRODUCTION `[2026-09-08T22:32:51Z, deploys.md row of that time, commit 8c4aef01]`:**
production's own regenerated wk1 artifact reads `margin_mean` stdev **4.379**
(was 0.980) and 11/16 inside P(home) 0.35-0.65 (was 16/16), with `rating_source`
unchanged on all 16. That is the prediction, exactly. Lane `nfl-rating-units` CLOSED
2026-09-10 on that reading; `abc56f64` is an ancestor of live refresh-worker `6c727968`.

---

**THE SCALE WAS FITTED AND BACKTESTED. IT LOSES TO THE CLOSING LINE AND DOES NOT
SHIP** `[2026-09-06, walk-forward, 816 games, lane nfl-rating-units]`.

Design, stated because the result depends on it: ratings for season S week W use
only weeks **< W** plus season S-1 as fallback (production's own contract); the
coefficient is fitted on **2023-2024** and reported on **2025**, which it never
saw; and the objective is **MAE against actual margins**, NOT resemblance to the
market. Fitting the scale so the model's spread matches the market's 5.69 would
optimise for LOOKING like the market.

    FITTED ON TRAIN ONLY: a=+1.5, k=0.34  (implied NFL_RATING_SCALE ~25)

                     model MAE   market MAE   model-market
    TRAIN                10.410       9.756        +0.655
    TEST (held out)      10.495       9.722        +0.773

    paired per-game |error|, n=272:  mean +0.773, **t = +3.34**
    model closer on 118 of 272 games (43.4%); sign test z = -2.18

**It loses on TRAIN TOO** -- a model that cannot beat the market on the data it
was optimised against will not on new data. t=3.34 on the SAME games makes the
gap real rather than sampling noise. **So the units correction stays gated OFF
and no scale constant is adopted.**

**THE TWO OBJECTIVES ACTIVELY DISAGREE, which is why "match 5.69" was the wrong
target.** The MAE-optimal model has predicted stdev **4.36 against the market's
6.23** -- accuracy wants the model SHRUNK further, while dispersion-matching
wanted it widened. Choosing the scale that reproduced the market's spread would
have overshot accuracy in the name of looking right.

**WHAT IMPROVED, and it is real:** the units fix cures the pathology it was built
for -- coin-flip games fall from 93.8% to 3 of 14, certainty claims from present
to zero -- and NFL's 0.77 MAE gap is by far the SMALLEST of the three football
and soccer models measured against their markets (NCAAF loses by 3.563 at
t=17.2; soccer lost on a leak-free backtest and was held). NFL-with-the-fix is
the closest this platform has come to its own market. It still loses.

**SIGN CONVENTION CHECKED BEFORE USE, not after:** `spread_line` as-is gives
market MAE 9.756 against 14.283 negated, so as-is is correct. A flipped
benchmark would have made the market look terrible and the model look great.

**THE LINEARITY CHECK RAN AGAINST THE WRONG CODE AND IS VOID. My error, and the
mechanism is worth more than the number.** It ran `os.chdir(<primary tree>)` --
and I reverted that tree to the ORIGINAL per-play code, to move the change into a
worktree, WHILE THE JOB WAS STILL RUNNING. So it measured the unfixed path, where
`NFL_RATING_SCALE` does not exist and changing it is a no-op. The output said so
plainly and I nearly read past it: **margin ratio 20/10 = 1.000, stdev 0.000**,
with rating diffs of ~0.09 -- per-PLAY magnitudes, not the ~1.3 per-game ones.
A scale change that moves nothing at all is not a sublinear response, it is a
scale that was never applied.

**WHAT SURVIVES, and why.** The BACKTEST does not touch the sim or
`team_rating`: `nfl_backtest_scale.py` computes `diff_points` with its own
per-game centred implementation, so the fit (`k=0.34`) and the verdict
(model loses to the close, t=+3.34 on held-out 2025) stand independently of this.
The week-10 measurement (margin stdev 2.16 -> 11.44) also stands -- it ran BEFORE
the revert, against the fixed code.

**WHAT DOES NOT:** the implied `NFL_RATING_SCALE ~25`. It converts `k` through
`b=8.55` from that week-10 run, and the check that would confirm the engine's
transfer is linear across scales has NOT been run. It remains DERIVED, NOT
VERIFIED -- which is how it was labelled before this correction, and the label is
the only reason the error costs nothing downstream.

**THE SYMPTOM.** Across-game `margin_mean` stdev is **2.16 points** for NFL
against **15.37** for NCAAF, and **93.8%** of NFL games land in P(home)
0.35..0.65. A model that puts every matchup within a couple of points of even is
not miscalibrated -- it is not discriminating at all.

**LOCALISED TO THE RATINGS INPUT, NOT THE SHARED ENGINE.** The within-game
numbers are near-identical across the two sports -- `margin_stdev` 13.66 vs
13.14, `total_stdev` 11.87 vs 12.21 -- so the same code shapes one game's spread
in both and does it consistently. What differs is what it is fed.

**THE CAUSE, confirmed in the source.** `generate_smartsim2_nfl_projections
.team_rating` returns `_mean_epa(...)` -- expected points added PER PLAY, raw,
**uncentred and unscaled**. NCAAF's `sp_offense_defense_rating` returns
`(sp_rating - league_mean) / SP_RATING_SCALE` -- points per game, centred on the
league, divided by 10. Mean EPA/play has SD ~0.05-0.10 across teams; SP+ over 10
has SD ~1.3. **NFL feeds the engine roughly one twentieth of the rating spread.**

This is the SAME diagnosis this repo already made for the other sport and acted
on: `[ncaaf-ratings]` records PPA `overall` as "a PER-PLAY rate with SD 0.089 ...
which the engine rendered as margin SD **1.74** against a market SD of 14.46",
and the fix was SP+, "already denominated in points per game, which is the
quantity a margin model needs". NFL's 2.16 sits in that neighbourhood. **NFL is
one sport behind a fix already made.**

**THE FALSIFICATION TEST WAS RUN AND FAILED TO FALSIFY.** The stated alternative
was a neutral-default fallback swallowing real ratings. Measured over three
weeks: **zero `neutral_no_data`** -- wk1 16/16 `prior_season_fallback`, wk10
14/14 and wk11 15/15 `current_season_rolling`, with margin stdev 2.16 / 2.22 /
2.04. Every team has real EPA, the flatness is stable across weeks AND across
both rating sources, so it is structural rather than a data gap.

**THE ENGINE'S RESPONSE IS SUBLINEAR, so "multiply by 20" is NOT the fix.** A
~16x rating-spread ratio (NCAAF/NFL) produces only a ~7.1x margin-spread ratio.
Any scale factor has to be FITTED against held-out outcomes. **No refit is
shipped from this measurement** -- the soccer precedent in this ledger is a model
that was re-fitted, looked better, still lost to the market, and was correctly
held.

**WHAT IS NOT AFFECTED, traced rather than assumed:** player props. Every
consumer of `sim_engine.smartsim2` outside the engine package is
`ncaaf/{cards,game_projections,live_resim,smartsim2_projection,sources}`,
`nfl/smartsim2_projection`, and the generator/backtest/refit scripts. Neither
`ncaaf/prop_model.py`, `ncaaf/props.py`, `nfl/props.py` nor
`shared/prop_projections.py` imports it -- NCAAF props are an anytime-TD model on
historical rates. **The blast radius is game-level markets only: moneyline,
spread, total.**

## [football-smartsim2] FOOTBALL (NFL + NCAAF) — smartsim2 runs on FOUR SCALARS `[measured 2026-08-18, lane football-model-owner]`

**Owner: `football-model-owner`.** Strategy, every measurement and the exit
criterion: `docs/ai_context/ncaaf_beat_the_close_strategy.md` (§0–§13).
Pre-08-20 detail archived VERBATIM in `state_archive_2026-08-20.md`.

### THE DIAGNOSIS — dominated, not broken `[measured 2026-08-20, 751 clean OOS games]`

`actual = a + b*market + w*(model−market)` → **b=+0.990** CI [0.909,1.076] (the
closing line is UNBIASED) and **w=−0.028** CI [−0.130,+0.069] (the model's
deviation carries ZERO information). r(market,actual)=+0.645 → R² **41.6%**;
r(model,actual)=+0.421 → R² **17.8%**. **Gap = 23.8 points of R².**

The model has REAL signal and is strictly dominated: everything it knows the
market knows, and where they differ it is noise. **This one fact explains every
failed remedy** — no threshold, weight or subset helps a dominated model, so
STOP re-testing them. `scripts/grade_football_model_weight.py`.

### IT LOSES TO A MINDLESS SIDE BET `[2026-08-20]`

always-bet-the-underdog **51.2%** vs model **46.8%** (NCAAF, 735 bets);
**58.9%** vs **54.7%** (NFL preseason, 95 bets) — **−4.4 / −4.2 points, two
independent sports**. NCAAF ATS gets WORSE as the edge filter tightens
(46.8% → 45.2% at 10+ pts). `scripts/grade_football_playability.py`.

### EVERY LEVER MEASURED, ALL DEAD — do not retry `[2026-08-20]`

| lever | verdict |
|---|---|
| situational (8 factors) | PRICED. 1,746 games, no \|t\|≥2. Positive control t=+2.70 |
| injuries | **PRICED — RESOLVED on 4,431 games / 17 seasons (2009-25)**. All 4 measures null (best −1.74). Power stated: detects ~0.18 pts, observed −0.146. A 4-season run read t=−2.10/−2.23 and that was a FALSE POSITIVE — per-season slopes swing +0.73/+0.71/−0.95/−0.80 with 3 seasons crossing \|t\|=2 in BOTH directions. ATS 51.3/51.1/52.1/59.5%, none clearing 52.4% |
| returning production | pooled ΔMAE −0.062, t=−0.89. **Code REMOVED** |
| `SP_RATING_SCALE` | every scale 6..24 loses |
| blending | w≈0 → optimal blend is 100% market |
| three scalar totals fixes | measured dead |

**A WORKTREE COMMIT DOES NOT UPDATE THE PRIMARY TREE, AND THE GAP IS A REVERT
HAZARD** `[measured 2026-08-20]`. Today's `lanes.md` trims were committed from
worktrees; the SHARED tree's copy stayed at **127,558 B against origin's
106,084** — 21 KB stale. Any session editing `lanes.md` there and pushing would
have silently REVERTED the 34 KB trim and every lane edit landed since. After
working from a worktree, **sync the shared tree's copy back**, and verify by
HASH not by size. Note `git reset --keep origin/main` correctly ABORTS while
another session holds an uncommitted file (it hit `deploys.md`), so the safe
move is a single-file `git checkout origin/main -- <path>` followed by a commit —
`checkout <rev> -- <path>` writes the index EVERY session shares, and a stray
staged file is what gets swept into someone else's commit.

**THE `smartsim2_projections_*.csv` ALLOWLIST IS ORPHANED — THREE HANDOFFS HAVE
NOW FAILED** `[verified on origin 2026-08-20, after the NFL allowlist landed]`.
`basketball-model-owner` was asked twice and archived without acting;
`soccer-odds-capture-cadence-gap` closed; and `nfl-artifact-allowlist-add`
CLOSED-VERIFIED having added the NFL **injuries / roster / depth** patterns —
**not this one**. Checked `origin/main:artifact_publisher.py` directly: no
`smartsim2_projections` entry. `tests/test_football_projection_publish.py` still
reports **1 xfailed**, which is the designed signal.
**Consequence:** both football generators' `publish_hot_artifact` calls remain
INERT, and NCAAF projections still reach web ONLY via git + a web deploy — a
production deploy per model change. Whoever wants this fixed should add the one
line themselves rather than hand it off a fourth time.

**THE SOCCER SUITE IS SLOW BECAUSE OF ONE FILE. Both of my earlier diagnoses
were measurement bugs** `[bisected 2026-08-20]`.

    tests/test_soccer_market_anchoring.py  ALONE  13 passed in 1,064s (17m44s)
    the other 41 soccer files                     ~136s combined
    collect-only, all 8,900 tests                    6.06s

Eight tests in that ONE file: 241s, 163s, 124s, 122s, 120s, 118s, 116s, 55s.
They call `simulated_home_win_probability(simulations=300)` and
`solve_market_rating_shift(simulations=100)` — **Monte Carlo inside a solver
loop**, so every solver iteration runs hundreds of match simulations. Real
compute; not a fixture, not collection, not accumulated state.

**RETRACTED — THREE claims, all mine, all from measurement bugs:**
1. *"The cost is COLLECTION."* No: collection is 6.06s for all 8,900 tests.
2. *"Use explicit file lists, not `-k`."* No: explicit was SLOWER (875.8 vs 822.4).
3. *"Superlinear TEST INTERACTION, 4.76x."* **No — and this is the instructive
   one.** My per-file timing loop used `timeout 300`, which KILLED this file and
   wrote `none`. It never entered the "sum of individual runs", so the baseline
   was missing the single most expensive file. Files 1-25 showed 1.0x only
   because this file is #31. **There is no interaction effect.**

**What is actually true:** one pathologically slow file dominates. **CONFIRMED by removing it:**

    all 67 soccer files                    875.8s
    the same minus that ONE file (13 tests) 149.6s   633 passed, 0 failed
    -> 5.9x faster; that file was 83% of the suite's runtime

So `--deselect tests/test_soccer_market_anchoring.py` makes the soccer suite
usable as a pre-deploy gate (under 3 minutes) instead of ~15. **The proper fix
is that file's own `simulations=` counts, and it is NOT mine to make:** lowering
a simulation count to make a test fast is how a test stops testing anything, and
the precision each assertion needs has not been analysed.

**Note on precision:** the same file measured 511s inside a 42-file run and
1,064s alone, because several runs overlapped on this machine. Treat the
magnitude as "8-17 minutes, dominant either way", not a precise constant.

**CONSOLIDATED DEPLOYS ARE THE WORKING PATTERN FOR A BUSY DAY** `[2026-08-20]`.
114 files / 5+ lanes / **3 deploys**: refresh-worker `db469003` (9 files,
19:09:55Z), live-odds-worker `a381d652` (38, 20:04:14Z), web `454f3caa` (67,
20:20:34Z). Each verified BY CONTENT per file; web also on the served payload.
Tool: `scripts/build_consolidated_graft.py`. **It prevented two reverts,
measured**: web's parent moved TWICE mid-build so the file list was RECOMPUTED
(67→68→67, dropping `soccer/cards.py` once another deploy carried it), and the
builder REFUSED a graft when web read `d9a23a38` as live while `00541a8d` was
`update_in_progress`. **Reading the parent live is NOT enough — an in-flight
deploy leaves the OLD sha reading live.**

**THE SESSION DIGEST DOES NOT READ state.md, AND READS ONLY HEADINGS FROM
learnings.md** `[measured 2026-08-20 from .claude/hooks/session-start.sh]`.
state.md's own size costs nothing at session start — the hook's header records
that v1 cat-ed it, spent the whole ~2KB budget, and that was the bug being
fixed. learnings.md is grepped for FORBIDDEN/EXONERATED **headings only**, and
`lanes.md`'s OPEN LANES section truncates on **lane COUNT** (`LANE_CAP=600` vs
~6,489 B raw), not on file size — trimming lanes.md 134,022 → 98,118 B did NOT
stop it truncating. **So "LEDGER OVER BUDGET" is a byte warning about the cost
to whoever OPENS a file; it does not describe the digest.** Do not trim these
files expecting the digest to change.

**35 of 44 STANDING RULES REACHED NO SESSION until 2026-08-20.** The digest
grepped `^###` while learnings.md entries are written at `##` — 8 matched, 35
invisible, including "never point a worker publish URL at a public hostname".
Fixed in `362c505d`: matches `^#{2,3}`, clips each entry to 64 chars, takes the
TAIL so the newest rules show, and prints "showing 6 most recent of 43".
**Relaxing the grep alone would have been worse** — 43 headings ≈ 4,800 B against
a 450 B cap taken in append order would have shown only the OLDEST. That edit is
a CROSS-LANE take of `.claude/hooks/` (claimed by `repo-coordination`, OPEN)
made under explicit user instruction and messaged to them.

**NFL CLOSING LINES ARE FREE AND LOCAL — do not buy them.** nflverse
`schedules/games.csv` (2.2 MB) carries `spread_line` and `total_line` back to
**1999** alongside final scores; fetch via
`ingestion/nflverse_ingestion.py`-style release URLs, cached under
`tracking/nflverse/schedules_games.csv`. **`spread_line` IS the home-margin
prediction** (positive = home favoured), verified empirically: r=+0.431 with
realised home margin, MAE **10.264 as-is vs 14.645 negated**. Using it negated
inverts every conclusion while producing plausible numbers.
**OddsAPI historical NFL starts in 2020** — 2018/2019 return zero events (billed
0 credits), so a pre-2020 backfill buys nothing.

**NO USABLE NCAAF INJURY FEED.** CFBD's OpenAPI spec: **74 endpoints, none**.
ESPN core — NFL control **597 fresh injuries / 8 teams** vs CFB **1 record
across 60, dated 2020-11-21**. Cause: the NCAA has no mandatory injury report.
Re-check in-season with `scripts/probe_ncaaf_injury_feed.py`.

### SERVING STATE

- **Picks SUPPRESSED**, `syndicate/features/football/pick_gate.py`, default-DENY.
  `LIFT_CONDITION` (web `ea6f431f`, 8/8 probes) requires: ATS above the better
  naive baseline, 95% CI LOWER bound above **52.4%**, out-of-sample with subsets
  pre-specified, denominators in **BETS not rows** (per-book rows overstated
  significance **3.4×**). Pinned by `LiftConditionTests`.
- **Board serves SP+, WEEK 1 ONLY** (pregame window). 51 games, \|margin\| max
  50.60, SD 12.93. **A SINGLE READ IS NOT A MEASUREMENT** — 12 probes once read
  9 PPA / 3 SP+ because gunicorn workers cache independently. Probe repeatedly.

### ENGINE FACTS THAT REMAIN TRUE

- **9 feature blocks / 65 keys consumed, 0 of 3 production entrypoints pass a
  payload.** Every NFL/NCAAF game runs on four rating scalars plus a hardcoded
  `pace_seconds_per_play=24.0`. Reachability: 21 of 21 drive-prior fields move
  when fed. **Wiring it is NOT indicated** — §10's domination result means the
  payload path cannot supply what is missing. Gate:
  `scripts/football_sim_input_checklist.py`.
- Of the unfed blocks: `defensive_metrics` is **MISROUTED** (all 7 keys sit in
  `team_metrics`), `pace` is **NULL AT SOURCE** (all 4 keys `None`).
- **TWO unrelated football models exist.** `FootballSimulationAdapter` is not
  smartsim2; do not conflate them.
- `smartsim2/calibration_profile.py` showing as `M` in `git status` is a CRLF
  artifact, not an edit.

### OPERATIONAL — cost hours to learn

- **The artifact reaches web via GIT → WEB DEPLOY → BOOTSTRAP → MOUNTED DISK,
  NOT via the worker.** `smartsim2_projections_*.csv` matches none of the 127
  `HOT_ARTIFACT_PATTERNS`; web reads `SYNDICATE_NCAAF_SOURCE_ROOT`;
  `bootstrap_data_root` copies and **never prunes**. So the refresh-worker
  season-projection autorun regenerates a file **nothing reads**, and deleting a
  stale artifact from git does NOT remove it from the served disk.
  **CHANGED 2026-08-20 (`32148cac`, live on web `15a0be64`) — this path is now
  SEED-ONLY.** The boot sync copies an artifact root file only when the
  destination is ABSENT. A NEW week's `smartsim2_projections_*.csv` is a new
  path and still arrives; a REGENERATED file for a week already on the disk no
  longer overwrites it. Pruning is unchanged (still none). This makes the
  allowlist + `publish_hot_artifact` path the only way to UPDATE an NCAAF
  artifact already on web, so the owed allowlist entry is now load-bearing
  rather than tidy. Both
  generators now call `publish_hot_artifact`, INERT until
  `*_source/data/smartsim2_projections_*.csv` is allowlisted (handed to
  `soccer-odds-capture-cadence-gap`; asserted as `expectedFailure`).
- **`deploy_preflight --service web` can NEVER return CLEAR** — web emits no
  process telemetry. Use `--allow-off-main` and read the live SHA directly.
- **Do NOT diagnose NCAAF from a local checkout** — `data/**` is a lossy mirror.
- Stage 0 ledger: `syndicate/features/football/pick_ledger.py` +
  `build_ncaaf_pick_ledger.py` / `build_nfl_preseason_pick_ledger.py`.

## [ncaaf-calibration-profile-live] THE PROMOTED NCAAF PROFILE IS LIVE, AND PROMOTING ONE IS A **CODE DEPLOY** `[verified 2026-09-05, render]`

The production read `ncaaf-pace-block` left owed is DISCHARGED. refresh-worker
(`eb7951fe`) emits `[calibration] ncaaf profile source=artifact
version=ncaaf-goal-line-refit-1 goal_line_touchdown=True
drive_yardage_multiplier=0.95` — `source=artifact`, and BOTH discriminating
fields disagree with the in-source defaults (`False` / `1.15`), so this
distinguishes the promoted fit from the default rather than merely reporting a
healthy-looking string. All **51/51** rows of
`smartsim2_projections_2026_wk1.csv` carry `profile_source=artifact` +
`profile_version=ncaaf-goal-line-refit-1`, and all **51/51** served
`/ncaaf/api/cards` join back to that CSV by team pair with projected
total/spread equal to 1dp. Every NCAAF number on the board came from the
promoted fit. **Nothing is owed and there is no env var to set.**

**THE OPERATIONAL FACT, and it is the reusable one: a calibration profile is
selected by the CODE DEPLOY, not by configuration.**
`SYNDICATE_CALIBRATION_PROFILE_DIR` and
`SYNDICATE_CALIBRATION_PROFILE_PATH_NCAAF`/`_NFL` are **absent from all three
services** (enumerated live, paginated: web 77 keys, refresh-worker 154,
live-odds-worker 129). `calibration_profile_dir()` therefore falls through to
`repo_root_from(__file__)/data/calibration` — path arithmetic on the module's
own location, **with no `SYNDICATE_DATA_ROOT` term**. So the artifact publisher
CANNOT deliver a profile: it is not in `HOT_ARTIFACT_PATTERNS`, and
`export?pattern=ncaaf_source/historical_truth/*&names_only=1` returns
`count=0`. Promoting a re-fit means deploying every service that runs that sim.

**Only refresh-worker runs an NCAAF sim** (as a subprocess). web and
live-odds-worker never import the module, so `[calibration] ncaaf` matching
nothing in their logs is NOT evidence about them — they have no emitter to be
silent. (`learnings.md`: absent signal is a fact about the emitter.)

### Three corrections to the headline this lane promoted on

The `15.00% -> 7.24%, impossible drives 159 -> 0` framing is wrong in shape,
though the decision it justified stands.

- **`15.00% -> 7.24%` is the MEAN NORMALIZED ERROR over 7 scored metrics — NOT
  an impossible-drive rate.** The two were conflated.
- **`159 -> 0` is a COUNT at 120 games, and a count is not a rate.** State it as
  **~6.5–7.3% of all drives -> 0.00%**; the engine docstring independently says
  6.60%.
- **`-7.76 pts` is the TOP of the range, not the centre.** Out-of-sample
  replication over three seed blocks (200 games, neutral ratings): promoted
  **7.24 / 7.33 / 7.00** — stable, so the fit is NOT in-sample-only — but the
  DEFAULT arm ranges **15.00 / 13.94 / 12.72**, and the fit's own block is the
  default's WORST. Block mean is **13.89 -> 7.19, −6.70 pts.**

### On a REAL slate the composite gain mostly evaporates — the impossible-drive rate is the metric that survives

30 games kicking off 2026-09-05, 300 seeds, real SP+ ratings. The local run
reproduced production's served per-game score means **exactly (60/60 values,
max |diff| 0.0000)**, so these are production's own drives, not an analogue.

| | promoted (what ran) | shipped default (counterfactual) |
|---|---|---|
| impossible drives (>100 yd) | **1 / 221,557 = 0.0005%** | 18,647 / 190,850 = **9.77%** |
| longest drive | 103 yd | **528 yd** |
| scored mean abs err | 9.78% | 10.55% |

The composite improves only **0.77 pts** here, not 7.76. The default's
`yards_per_drive` (44.37 vs truth 42.49) even looks BETTER than the promoted
profile's 32.50 — bought by 9.77% of drives being physically impossible. **The
default's estimator is right for the wrong reason.** A single-slate composite is
confounded by slate composition; the impossible-drive rate is the
slate-independent, interpretable number. Judge future football re-fits on it.

### Two traps left standing

- **`smartsim2_projections_2026_wk2.csv` on production is a PRE-REFIT July
  artifact** — 49 rows, `generated_at` 2026-07-21, PPA-rated, and **no
  `profile_source`/`profile_version` columns at all**. Nothing serves it because
  the resolver pins week 1. **If the week resolver is ever fixed without
  regenerating wk2, the board silently moves onto a pre-refit artifact** — and
  the absent stamp columns mean it would not announce itself.
- **NFL's resolution is UNOBSERVABLE from production.** No `[calibration] nfl`
  print, and `nfl/smartsim2_projection.py` carries `profile_name` but not
  `profile_source`/`profile_version`. NFL running its in-source default (the
  deliberate decision) rests on inference-from-absence: file absent at the
  deployed SHA, no env override. NCAAF has an emitter AND an output stamp; NFL
  has neither. One line + two columns closes it.
- `calibration_profile_store.py`'s docstring — *"Nothing calls this yet from a
  live sim path"* — **is FALSE** for NCAAF since `600a753a` (2026-08-27) and for
  NFL since `#440` Phase 5. It is the first thing a future session reads here.

**Method note that cost a wrong first read:** `render_logs.py` returns the
NEWEST `limit` matches in a window, so a wide `--text calibration` window
returns 40 lines of `INTEL_TRACE {"calibration_error": ...}` and **hides** the
one line that matters. Narrow the window and quote the bracket: `--text
"[calibration]"`.

## [nfl-archived] NFL — earlier closed work, archived — **ARCHIVED 2026-08-19 to `state_archive_2026-08-19.md`, verbatim.**

## [football-model-leaks] FOOTBALL — TWO MODEL LEAKS, BOTH FIXED `[verified 2026-08-19, lane football-model-owner]`

**The football feature payload was LEAKED.** `build_nflverse_game_metrics`
computes EPA/success-rate/pass-rate from **the game being predicted** —
`_match_game_rows` filters pbp to that one matchup+week. Measured over 285 games
of 2023: **r = 0.988** against the final margin. Replacement
`syndicate/features/football/features/asof_team_form.py` certifies at **r = 0.235**
via an in-module assertion, not just a test.

**NCAAF ratings were LEAKED for backtests.** `/ppa/teams?year=S` is
season-aggregate. Measured over 558 games of 2024: full-season **r = 0.663** vs
as-of **0.509** — 30% inflation. Fixed to aggregate `/ppa/games` over weeks < N.
**`/ppa/teams` ACCEPTS `week=N` AND IGNORES IT** (identical rows and values), so
the obvious fix is a silent no-op. **`seasonType=regular` is load-bearing**: without
it `/ppa/games?week=1` returns the College Football Playoff, importing January
games into a week-8 rating — worse than the leak it replaced. **The 2026 opener is
UNAFFECTED** (no in-season history → 2025 prior-season fallback, verified).

**A population checklist CANNOT detect leakage.** A leaked field is 100%
populated by construction and passes every check this repo has — the input
checklist marked these FED, reachability passed, unit tests passed.

## [football-board-defects] FOOTBALL BOARDS — THREE DEFECTS SHIPPED AND MEASURED `[2026-08-18/19]` — **ARCHIVED 2026-08-19 to `state_archive_2026-08-19.md`, verbatim.**

## [football-engine-levers] FOOTBALL ENGINE — THE PAYLOAD IS THE WEAK LEVER `[measured 2026-08-19]`

**`feature_generation_payload` moves margin 0.553 pts; the RATINGS path moves it
2.322 — 4.2x, or 17.2% vs 4.1% of the 13.5-pt margin SD.** `build_drive_priors`
builds ONE game-level profile (never reads `away_*_rating`); per-team
differentiation is in `play_simulator.py:258-259`, on the ratings path.
**All three generate scripts ALREADY pass ratings, and NFL's are already as-of**
(`_mean_epa(..., before_week=week)`). The unwired payload was real and is the
wrong lever.

**AND THE PAYLOAD IS A MEASURED NULL** `[Phase 3, n=269, 2023, 300 seeds]`:
`dCRPS +0.0226 (0.97 SE)`, `dMAE +0.0256 (0.88 SE)` — nominally worse, under 1 SE
both ways. **It does not ship, and Phase 4 is moot.** An intervention worth 4.1%
of the outcome's spread cannot produce a detectable accuracy change even if
directionally perfect. **Anyone revisiting this should test the RATINGS path, not
the payload** — `asof_team_form.py` is built and certified for exactly that.

**Engine baselines do not match real NFL distributions** — `success_rate` assumed
0.500 vs a league mean of 0.422, `explosive_play_rate` 0.100 vs 0.066. Raw values
put league-mean `offense_index` at 0.405 vs a neutral 0.500 and suppressed every
game's total by ~2.6 pts. Re-centring on the **as-of** league mean restores 0.500.

### CONFIRMED — the emitter trace, and `psutil` was never the cause `[2026-08-19]`

**Upgrades the PROVISIONAL trace above to CONFIRMED, on direct evidence rather
than inference.** Two lines from the SAME tick of the SAME process on
refresh-worker, read from the Render logs API 2026-08-19T01:50:41:

    PROCESS_ENUM_DEBUG {"error_count": 1, "errors": ["psutil_unavailable:ImportError"], ...}
    ALL_PROCESS_MEMORY {"accounted_rss_mb": 1312.168, "container_memory_headroom_mb": 1811.645, ...}

**The worker emits `ALL_PROCESS_MEMORY` WHILE psutil is unavailable.** It falls
back to procfs and enumerates fine. So:

- **`psutil` is DEFINITIVELY not the cause** of web's dead preflight. The
  retraction filed earlier was right, and this is now measured rather than
  argued. **Installing it would have changed nothing.**
- **The caller trace is CONFIRMED.** The emitting line arrives from
  `live_lens_loop` — `start_live_lens_loop` is imported by
  `run_live_odds_refresh_worker.py` and by nothing else, and `app.py` starts the
  live-refresh and intelligence-state loops but NOT live-lens. **Web has no
  caller. It is not broken; it was never wired.**
- Therefore **`deploy_preflight.py` gates every service on a WORKER-ONLY
  signal**, and web's preflight has never been satisfiable. Tonight's
  break-glass was not an exception to a working gate — it was the only path web
  has ever had.
- **The fix is to make preflight service-aware**, NOT to add periodic work to a
  web process. A web deploy has no long job to land on: measured tonight, 4
  processes, all infrastructure, zero jobs.

**FOUR causes were proposed for this symptom and three were refuted** (broken
sampler / missing psutil / deleted emitter). This is the fourth and the only one
with direct evidence. **Instrument check that made it trustworthy:** the Render
logs `text=` filter was verified to work first — four strings visible in the
unfiltered feed each returned rows — so a null result from it is now evidence of
absence rather than of a broken query. **Earlier tonight I reported nulls from a
query I had never proven could return non-null.**

## [ncaaf-chip-grid-join] THE CHIP->GRID JOIN CALLED `teams_match` WITH ITS ARGUMENTS INVERTED `[measured 2026-08-29T18:43-18:59Z, web+worker 95c4fb12]`

**`board_enrichment._side_matches` called `teams_match(sport, row_team, token)`.**
The signature is `teams_match(sport, token, row_team)`, and the final heuristic
(`team_aliases.py:660`) splits **`row_team`** into words asking whether any
`word.startswith(token_norm)` — so it only answers when `token` is the SHORT
side. Over 8 real pairs from the 2026-08-29 slate: **0/8 as called, 8/8
reversed.** Not even `USC` against `USC Trojans`.

**Why it survived:** with an alias map BOTH sides resolve canonically and
`teams_match` returns at `team_aliases.py:644`, which is order-INDEPENDENT.
`_alias_map` is **EMPTY for ncaaf, nhl and ncaab** — only those three reach the
order-sensitive branch, and NCAAF was the one with a live slate.

**VERIFIED on `book-grid`:** ncaaf `game_state` went
`{"chips": 8, "rows_matched": 0, "unmatched_teams": [14 teams]}` ->
**`{"chips": 8, "rows_matched": 44}`**, `unmatched_teams` gone.

**Blast radius measured BEFORE shipping**, on production payloads, because this
touches every sport:

    sport   rows chips | as-called amb | reversed amb | delta
    mlb      300    17 |       300  35 |      300  35 | +0
    wnba     300     2 |       300   0 |      300   0 | +0
    nfl      300    16 |       115   0 |      115   0 | +0
    soccer   300   231 |       285   0 |      290   0 | +5
    ncaaf     43     8 |         0   0 |       43   0 | +43

No sport loses a match, none gains an ambiguous row, no pair flips True->False.
MLB's 35 ambiguous rows are identical in both orders and pre-existing.

**PROVEN ON BOTH SURFACES, and the distinction between them is load-bearing.**
`book-grid` re-runs `attach_game_state` at READ time on web; `layer2-shortlist`
is a PURE READ (`source: layer2_shortlist_artifact`) of a pool built on the
worker inside `_build_candidate_pool`, so it changes only when that pool is
REBUILT.

    layer2-shortlist  written_at 2026-08-29T19:03:08Z (post-fix)
    ncaaf  0/96  ->  49/92        mlb 400/400  wnba 374/374  soccer 400/400  nfl 18/18

    by kickoff date:  08-29  28/28 ALL     09-03   2/20 partial
                      08-30   6/6  ALL     09-04  13/38 partial

**Every row for a game today or tomorrow carries state**, against zero on every
date before. Coverage is strictly better everywhere; nothing regressed.

**Residual, NOW MEASURED — TWO causes, and only ONE is a defect.** Over the 10
unmatched matchups on 09-03/09-04:

- **9 are CORRECT.** They are FBS-vs-**FCS** (Albany, Bethune-Cookman,
  Merrimack, West Georgia, Arkansas Pine Bluff, Eastern Illinois, Idaho,
  Indiana State, North Carolina A&T). The board cards FBS-vs-FBS only, so no
  chip is built and no join is possible. This is the curated-subset property,
  working as designed — the earlier "hypothesis" is confirmed for these.
- **1 IS A REAL ALIAS GAP.** `Massachusetts @ Rutgers`, 09-03, **fbs vs fbs**,
  chip correctly built as `MAS @ RUT`. The Rutgers side matches on BOTH name
  and abbr; the UMass side fails on both:

      row "UMass Minutemen"  vs  chip name "Massachusetts" -> False
      row "UMass Minutemen"  vs  chip abbr "MAS"           -> False

  No heuristic can bridge `Massachusetts` <-> `UMass`; it is a vocabulary fact,
  the same class as `UNC` <-> `North Carolina` measured on NCAAB. Costs **4 rows
  on a future date**; no game in play is affected.

  **AND POPULATING `_alias_map("ncaaf")` DOES NOT FIX IT — built, measured,
  REVERTED 2026-08-29.** A map derived from
  `ncaaf_team_registry.unambiguous_team_index()` (2,232 keys) still returned
  `None` for `UMass Minutemen`, because team 113 carries no `umass` key — a
  derived map cannot invent vocabulary its source lacks. Worse, it made
  `canonical_team("ncaaf", "MAS")` resolve to **`UMass Dartmouth`** (team 379's
  real abbreviation), and once a map exists `teams_match` is MAP-AUTHORITATIVE
  (`team_aliases.py:640-644` skips the heuristics), turning a harmless miss into
  a confident wrong answer. Control after reverting: map back to 0 keys, the 8
  slate pairs still 8/8. **The gap is REGISTRY DATA, upstream of both** — CFBD
  does not ship the alias and `cfbd.py:475` is faithful to it. Handed to lane
  `ncaaf-settlement-resolver`:
  `.syndicate/handoff_2026-08-29_ncaaf_umass_alias_gap.md`.

## [ncaaf-live-lens-state] THE NCAAF LIVE LENS'S STATE BRANCH WAS UNREACHABLE, NOT EMPTY — **FIXED AND VERIFIED IN PRODUCTION** `[measured 2026-08-29T16:30:28Z, web 061d5b2b, lane ncaaf-live-lens-state]`

> **`Final` DISCHARGED 2026-08-29T19:32:02Z.** ESPN `post=1`; lens `Final=1`, eyebrow `'Final'`, `Score: NC 15 - 10 TCU`; strip head `'Final'`, rows `NC 15 / TCU 10`. The 'Final is unit-tested only' caveat below is superseded.

**The reading that matters, one script run, production and ESPN together:**

```
ESPN        events=8  in=1  post=0   UNC VS TCU  "4:00 - 1st Quarter"
PRODUCTION  games=51  Live=1  Final=0  Pregame=50
            card "NC @ TCU"  eyebrow 'Q1 - 4:00'
VERDICT     MATCH
```

25 minutes earlier, same endpoint, same game already in progress:
`Games 51 | Live 0 | Final 0 | Pregame 51`.

**`ncaaf/cards.py` contained ZERO occurrences of `live_state`.**
`publication_adapter._shared_game_state` derives `live`, `final`, `period` and
`clock` from exactly that key, so every NCAAF card carried
`{live:false, final:false, period:null, clock:"", startTime:null,
status:"Week 1"}` — `status` a constant, not a state. `_game_state_label`'s
live branch could not be taken by any input.

**This is the entry directly below this one coming due.**
`[ncaaf-board-surfaces]` shipped the state PATH on 2026-08-27 and said so
honestly: *"The live lens's state PATH is tested; its DATA cannot be until a
game is in progress."* That was accurate and it was a **deferred
falsification** — the first NCAAF game of the season was the test, and the
test failed. A caveat written down is not a defect prevented; it is a defect
scheduled.

### The join key was in the payload all along

`logo_url` carries ESPN's own team id (`.../i/teamlogos/ncaa/500/153.png`),
stamped by `_resolve_branding`. Measured over the 51-game week-1 board:

| key | result |
|---|---|
| **ESPN team id pair** | **51/51 carry both, 51 distinct pairs, exact** |
| abbreviation pair | **0 of 10** comparable games matched |
| display name | unsafe — no alias map, degrades to a prefix heuristic |

Board abbreviations are CFBD's, not ESPN's: `NC`/`UNC`, `SJS`/`SJSU`,
`NS`/`NCSU`, `VIR`/`UVA`, `JS`/`JVST`, `NDS`/`NDSU`, `SS`/`SAC`, `EM`/`EMU`,
`NMS`/`NMSU`, `FS`/`FSU`. **A board joined on abbreviations reports every game
pregame forever and is indistinguishable from the bug being fixed.** Names are
worse — `ncaaf-settlement-resolver` measured that NCAAF has no alias map, so
"Michigan" matches "Michigan State".

### What changed

- NEW `syndicate/features/ncaaf/live_game_state.py`. State semantics are
  IMPORTED from `scripts/poll_ncaaf_live_state._game_from_event` (owned by
  OPEN lane `ncaaf-settlement-resolver`, untouched) rather than
  reimplemented — that module warns against exactly this drift, and it already
  measured that `final` needs BOTH `completed` and `state == "post"`. This
  adds only the join key and `period`/`displayClock`, off the same event.
- Request-path fetch behind a 45s TTL cache and
  `warn_if_compute_in_request_path` — the shape `nfl/live_game_state.py`
  already runs in production. Fails soft to an EMPTY index; `matched` is
  logged separately from `live`/`final` so a dead join and a quiet slate are
  distinguishable (`NCAAF_LIVE_STATE ...`).
- Only dates that have STARTED are fetched — one call on opening Saturday, not
  ten for a week spanning 08-29..09-07.
- The lens now shows the REAL score (`Score: NC 3 - 3 TCU`) above
  `Predicted final:`. The old "NO LIVE SCORE, deliberately" rule was correct
  and its premise is now false: it refused because the only `score` in the
  contract was the PROJECTED one.
- `startTime` **8/51 -> 51/51**, from `scoreboard.kickoff` already on the
  card. Findings 2026-08-26 §1 flagged the null; no fetch was needed to fix it.

### Two things this did NOT fix, stated so nobody reads a match as completeness

- **NCAAF is still absent from `_LIVE_LENS_SPORTS`** in
  `shared/live_lens_loop.py` (`mlb, nba, wnba, soccer, nfl`). The cross-sport
  live-lens SNAPSHOT carries no NCAAF. This lane fixed the NCAAF board and
  lens, which are a different subsystem.
- **`Final` has not been observed in production.** At the time of the reading
  no game had finished. The final path is unit-tested only — the same class of
  claim that `[ncaaf-board-surfaces]` made about the live path, and it is
  named here rather than left implicit.

### A lane guard was silently claiming every sport's cards builder

The UNOWNED lane `soccer-board-mlb-parity` had a bare `cards.py` in the prose
of its `- Files:` block, inside a note that *said the claim had been removed*.
`lane-guard` matches on path SUFFIX (`rel.endswith("/" + f)`), and a bare
filename has no directory to disambiguate it — so that token claimed **mlb,
nba, nfl, ncaaf and wnba** cards builders at once, and blocked an NCAAF edit
during the first game of the season. `check_lane_invariants` passed the whole
time: it verifies each claim has exactly ONE holder, and this one did. Same
basename-collision class this file already records for `live_lens` across
eight sports. **A disclaimer beside a path does not unclaim it — only deleting
the path text does.**

## [ncaaf-market-basis-edge] NCAAF SERVES PICKS AGAIN — on a MARKET basis; the model gate is UNCHANGED and still denies `[verified 2026-08-30 03:0x-05:5xZ, web+refresh-worker+live-odds-worker `d7cda903`, lane ncaaf-market-basis-picks]`

**`pick_gate` was keyed `(sport, market)`, so a verdict about the MODEL also
denied a claim it never measured**: *this book's price beats the market's own
consensus*. Measured production 2026-08-29: **90 of 90 sides carried
`best[side].edge_vs_consensus_pct` while 45 of 45 rows rendered no edge.** The
number was computed (`book_grid.py:496`) and discarded at render. Registry is
now `(sport, market, BASIS)`; every model verdict is byte-identical and
`("ncaaf","spread",model)` still denies at n=2233, t=17.20.

**IT IS A PRICE-SHOPPING DELTA, NOT EXPECTED VALUE.** Anchor is
`consensus_vigged_price`; nothing de-vigs it. Adding Pinnacle improved the
ANCHOR, not the claim. Upgrading this to +EV owes a de-vig and a measurement.

**Served, verified:** sharps restored (book set **11 -> 25**, `pinnacle` 70 rows,
`novig` 158) — the env var `SYNDICATE_LIVE_ODDS_GAME_LINE_REGIONS` was **already
`eu,us_ex` on both workers all along**; its only READER was the MLB fetcher
until this lane, so it sat inert. Displayed sides **143 -> 418**, servable
**5 -> 125**, edge **p50 0.75 pts** — the gain is COVERAGE, not size (414 of 552
sides previously had one quoting book). `/ncaaf/picks` serves its 12-card cap;
"Picks suppressed" is gone from the served HTML.

**Guards fire on real data and that is why the big numbers are absent:** of 90
sides on the 08-29 slate, 58 refused "game has started" and 32 "1 book quoting",
including a 16.04pp outlier that was ten quotes on ONE line 115s apart (over
+1200 vs +175) on a live game.

**UNVERIFIED, and must not be cited as measured:** that this edge is
profitable; the two serving constants (3 books, 1.0 pt) are unfitted; no NCAAF
2026 outcome exists to grade the 125 picks against.

## [ncaaf-board-surfaces] NCAAF BOARD SURFACES — projections published, compact strip rebuilt, live lens state-aware `[measured 2026-08-27T15:47Z, web 87c36d05]`

**Projections reach the SHARED contract: 0/51 -> 51/51** on `home_mean`,
`away_mean`, `margin_mean`, `total_mean`, `home_cover`, `total_over`. They were
on the card all along in `metrics` — a DISPLAY list of label/value pairs — while
`shared_predictions`, which Layer 1, Layer 2, the compact cards and the market
board read, was null on every field but `home_win`.

**This was never the pick gate.** The gate governs PICKS and is correctly
denying them (margins lose to the close by 3.56 MAE at t=17.2). Projections are
a different surface that was never published.

**Compact strip, measured in a browser (desktop + 375px mobile):**

    generic fallback  435px   no crests, two PROSE blocks repeating the card below
    soccer's shape    181px   uniform across ALL 51, crest <img> 22x22

Uniform height is the load-bearing number — direct evidence nothing wraps.
`logo_url` was on every game and never rendered.

**Live lens is state-aware:** eyebrow is "Q2 · 7:31" / "Final" / kickoff instead
of one constant string x51, plus a Live/Final/Pregame header split. NO LIVE
SCORE — the contract carries none, and the only `score` in it is the PROJECTED
one.

**UNVERIFIABLE IN PRODUCTION, and say so rather than let a green read imply
otherwise:** `_EngineRowProjection` is unit-level only.
`build_smartsim_cards_page_context(selected_week)` takes a WEEK ONLY; 2026 has
no engine rows, so the board always falls through to standalone and the engine
path is UNREACHABLE while 2026 is active. The live lens's state PATH is tested;
its DATA cannot be until a game is in progress.

**2026-09-10: board ROWS take NCAAF live game state from the ESPN capture, not only from the chip** `[measured 2026-09-11T03:33:22Z, refresh-worker 5767e3ac, lane football-layer2-live-parity]`.
- `42d49364` added `ncaaf` to `_LIVE_GAME_STATE_SPORTS`. `attach_live_game_state_from_lens` now reads the poller's persisted capture (`scripts.poll_ncaaf_live_state.live_state_path`) for the ESPN dates of the grid's kickoffs, with a 900 s bound.
- First post-deploy build: `LIVE_GAME_STATE_JOIN sport=ncaaf supported=True corrected=35 pregame->final` (FAMU @ MIA).
- Why it mattered on 09-10:
  - The chip stayed `pregame` all game, because its index read UTC dates. The peer lane fixed that in `48621d65`.
  - `select_shortlist` dropped the rows at kickoff + 2 h (`rows_stale_kickoff` 58).
  - A final game's rows go to the unserved `dead` lane, not the served board.
- **In play, MEASURED 2026-09-12T18:23:08Z (build `written_at`), refresh-worker `9d580145`:** four FBS-vs-FCS games (Indiana, North Carolina, Kent State, Liberty; all in the 3rd quarter on ESPN) served 21 rows, all `game_state=live`, past kickoff + 2 h, `rows_stale_kickoff=0`. The state came from the CHIP (`48621d65`; `state_source` absent). The lens overlay ran with `corrected=0`, so in play it is a backstop, not the source. `live_gameline`: 14 of 21 rows carry a block, 0 priceable; Liberty's rows carry none. deploys.md 2026-09-12 13:25 CT.

## [ncaaf-props-live] NCAAF PLAYER PROPS ARE ON THE BOARD — first capture in this platform's history `[measured 2026-08-27T03:07:03Z, lane ncaaf-opener-regions-props]`

    prop_rows=38  status_rows=38  games_with_props=6  with_model_prob=33
    NC props   Jordan Shipp  Anytime TD - 4 books  +195  model 0.3602
    NC props   Demon June    Over 35.5 Rush Yds    -114  model None

**The proof is a 17-sample series, not a spot read.** 0 for 50 minutes straight
(02:17:33Z..03:00:56Z) with the artifact ALREADY on disk, `-1` through a deploy,
then 38 — which is what separates "web lacked the READER code" from "the data
was missing". `fetch_ncaaf_oddsapi_props_local.py` had existed with NO CALLER;
it now runs from `refresh_odds_sources.py` and publishes to an allowlisted path.
Multi-book: the parser kept 1 of N books before, now aggregates all (60 → 329
rows on capture).

`model None` on the yardage line is CORRECT — the model covers **Anytime TD
only**, because the 2025 backtest (Brier 0.18168) showed the player's own mean
beats it on continuous markets. **No 2026 outcomes exist yet, so production
calibration is UNVERIFIED.**

Region policy is **`us` ONLY** (user, 2026-08-27) — narrowed from `us`+`us2`.

## [ncaaf-payload-vs-market] THE ADVANCED-DATA PAYLOAD DOES NOT CLOSE THE GAP TO MARKET — a VALID null `[measured 2026-08-27, 693 paired games]`

    model MAE payload OFF   15.184
    model MAE payload ON    15.144
    market MAE, same games  11.854
    gap_to_market_ON        +3.290    BAR WAS <= 0

Closes **1.2%** of the 3.33-point gap; would need to be ~80x larger to ship.
**This is a null, not an unfed pipeline** — priors-moving block coverage 98.6%
(coach_continuity 714/714, returning_production 704/714). An earlier version of
the same harness reported "100% coverage" while both of those were absent for
every game. **Do not read the -0.040 as directional**: the harness emits no
paired SE or t-stat, so significance is unstated in both directions.

The WIRING is fine and stays (16/22 fields move, disk-backed, allowlisted).
Three blocks were never in this test and are the only route to a different
answer: `defensive_metrics` misrouted, `pace` null at source, `player_usage`
wrong grain. Full entry in `learnings.md`; do not re-litigate without new data.

## [ncaaf-readiness-2026] NCAAF SEASON READINESS — the model is ready, the MARKET is not connected to it `[measured 2026-08-25, four days before kickoff]`

Full assessment with every reading:
`docs/ai_context/ncaaf_readiness_assessment_2026_08_25.md`.

> **SUPERSEDED IN PART `[2026-08-27T03:18Z]`.** The prices ARRIVED. Same
> service, same endpoints: `candidate_generation sport=ncaaf generated=293
> markets={game: 255, prop: 38}`, 38 prop rows served on the board across 6
> games (33 carrying a model probability), and
> `PREGAME_PROJECTION_JOIN sport=ncaaf considered=94 projected=47`. What
> remains TRUE from this block: `odds_history_input entry_count=0
> present=false` — there is still no NCAAF odds history; **CLV no longer depends on it: since
> 2026-09-21 NCAAF closes come from `book_quotes` (09-19 board: 5,346 resolved, see state.md
> [open-problems]).** ALSO SUPERSEDED `[2026-08-27T15:47Z]`: the
> projections this block reports as absent now reach the shared contract on
> 51/51 cards — see `[ncaaf-board-surfaces]`. The readings below are the 08-25 state,
> kept because the diagnosis chain in them is still the right one.

**51 games render with a projection on every one, in production and locally.
Every surface that needs a PRICE is at exactly zero.**

    [prod 2026-08-25T14:21:27Z]
    overview_counts        dashboard_games_count=51 data_health=partial
    game_candidate_inputs  gameMarkets=0 game_market_recommendations=0 markets=5
    GAME_CANDIDATES_EXIT   sport=ncaaf rows=0
    candidate_generation   generated=0 markets={}
    SPORT_PROPS_DONE       sport=ncaaf pregame=0 live=0
    odds_history_input     entry_count=0 present=false shard_key=2026_wk1

`markets: 5` is a KEY count, not a value count. Measured on the same board
`[local]`: **markets non-null 0 of 51, predictions non-null 0 of 51,
shared_game_state.startTime 0 of 51** — the last two while the NCAAF card's own
`metrics`/`panels` carry the numbers and the kickoff correctly. A cross-sport
consumer reading the shared contract sees a sport with no model and no clock.

**THIS WEEKEND IS COVERED. 8 games 08-28..08-30, all FBS-vs-FBS, all 8 simmed.**
But "Week 1" as the board serves it spans **08-29 → 09-07**: 8 games this
weekend, **43 on 09-03..09-07**, all under one undated `WEEK 1` badge. And the
FBS-only filter drops **48 of 99** week-1 games (every FBS-vs-FCS matchup) —
free this weekend, half the slate from 09-05.

**NCAAF LIVE RE-SIM NOW COVERS FBS-vs-FCS `[2026-09-10, MEASURED, lane ncaaf-fcs-market-implied-rating]`.** Pregame projections stay FBS-vs-FBS (the filter above still holds for them). The live tick (`3e33f083`) adds FBS-vs-FCS games from the ESPN live index and rates the FCS side off the market's PREGAME spread and total. That line is captured only on a `pre` event and persisted in the tick's status, and it survives a restart (measured 16:54 CDT). Lanes are stamped `ratingSource: market_implied`, and `SYNDICATE_NCAAF_FCS_MARKET_IMPLIED` defaults on. FAMU @ MIA ran `live_resim` all game on 2026-09-10. NCAAF chip/card live state now reads ESPN capture dates (`48621d65`, verified 22:56 CDT); before that, an evening kickoff alone on its Eastern date never went live.

### THE BLOCKER IS ONE ARTIFACT FAMILY WITH NO PRODUCER `[the part that does not self-clear]`

`_smartsim2_standalone_market_lines` (cards.py:237) reads exactly
`data/ncaaf_source/data/cfbd_lines_{season}_wk{week}.json`.

- Written ONLY by `fetch_ncaaf_market_lines.py` / `fetch_cfbd_lines.py`.
  **Both have ZERO callers** — not `refresh_odds_sources.py`, not either
  worker, not any `.ps1`. Manual scripts.
- **Zero `cfbd_lines_*.json` in git at any SHA**, none on this checkout.
- **Not allowlisted** — `cfbd_lines_*` and `smartsim2_projections_*.csv` match
  nothing in `HOT_ARTIFACT_PATTERNS`. **CORRECTED 2026-08-25 (same day):** the
  earlier wording here, "0 NCAAF patterns of 155", was literally true and
  materially misleading. The patterns are SPORT-AGNOSTIC GLOBS, and two of them
  already match NCAAF — `*_source/tracking/book_quotes/*.jsonl` and
  `*_source/data/book_grid/book_grid_*.json` (fnmatch, verified). So NCAAF is
  covered for the shared quote/grid transport and is NOT covered for those two
  named files. `#552` routes the new OddsAPI capture through the covered path
  precisely so no allowlist edit is needed.

What the sweep DOES run for NCAAF is `refresh_ncaaf_oddsapi.py`, writing
`recommendations_summary/` off the legacy 2025 predicted-totals CSVs — which
production already reports absent for 2026 (`artifact_status data_health=missing
artifact_exists=false`).

**PREDICTION, to be READ on 08-28/29 and not believed:** the sweep arms,
`book_quotes`/`book_grid` fill, Layer 1 may populate — and the cards' `markets`
block STAYS NULL, so Layer 2 candidates stay at 0. Tokens: `markets.total.line`
on `/ncaaf/api/cards?week=1`, and `GAME_CANDIDATES_EXIT sport=ncaaf rows=`.

### TODAY'S SWEEP EXCLUSION IS THE GATE WORKING, NOT A DEFECT — VERIFIED, NOT ASSUMED

    [prod 2026-08-25T14:23:45Z] SWEEP_OWNERSHIP_EXCLUDED date=2026-08-25
      kept=mlb,wnba,soccer dropped=nfl:… ncaaf:not_in_SYNDICATE_ACTIVE_SPORTS

`SYNDICATE_ACTIVE_SPORTS` is **not in `render.yaml`** (0 matches) — a service
env var, so editing it would NOT fire `blueprint_sync`. But it should not need
editing: `#520`'s weekly carve-out keeps nfl/ncaaf/ncaab on the fast tick on
game days regardless of that var, at `horizon_days=1` (today+tomorrow). No
NCAAF game within 08-25..08-26 → correctly dropped; 7 games on 08-29 → should
claim on **08-28**.

**Confirmed the carve-out actually fires in production**, same file, same live
SHA (`620734fb`, byte-identical to this checkout), on NFL:

    [prod 2026-08-24T03:55:01Z..04:56:14Z, repeating]
    SWEEP_OWNERSHIP_WEEKLY_CLAIM sport=nfl kept=true
      reason=claimed_by_fast_tick_despite_SYNDICATE_ACTIVE_SPORTS

**Caveat: horizon 1 means no line history before Friday** — no opening-line
capture, no CLV baseline across the week, on a market trading for months.

### WEB SERVES AN 08-19 ARTIFACT AND THE WORKER'S DAILY REBUILD NEVER REACHES IT

Live web `0e0017d7` carries `smartsim2_projections_2026_wk1.csv`, 51 rows,
`generated_at 2026-08-19T22:11:51Z`, committed `46ca8445` on 08-24. The worker
regenerates daily (`SEASON_PROJECTION_LAUNCHING sport=ncaaf … age_seconds=86552`,
08-24T20:43:54Z) into a file web never reads. `CFBD_API_KEY` is present on
refresh-worker as a service env var (it is in no `render.yaml`), so `#458` is
resolved there.

**CORRECTED 2026-08-27: the inference that the generator SUCCEEDS was wrong.**
An age sitting at one interval rather than growing shows the job FIRES on
schedule; it says nothing about whether it completes. Measured from the Render
logs API this evening, four runs 21:21:37–21:23:31Z each printed their
calibration line at module import and then died ~1s later:
`HTTP Error 429: Too Many Requests` in `load_ppa_ratings_asof`. A crashing job
and a succeeding job produce the SAME age signal, because the age is stamped by
the launcher.

**Only week 1 exists** anywhere. Week 2 needs a manual commit + web deploy.

### THE BACKTESTS CANNOT BE REPRODUCED FROM THIS REPO, AND FAIL SILENTLY

    scripts/grade_football_playability.py:42   REPO = Path(r"C:\Users\tempadmin\OneDrive\Coding\Syndicate")
    scripts/grade_football_model_weight.py:36  REPO = Path(r"C:\Users\tempadmin\OneDrive\Coding\Syndicate")

Run here with `PYTHONPATH` set: **`0 gradable games` for both sports, exit 0, no
error.** Proximate cause is that the pick-ledger CSVs they grade
(`{sport}_source/data/pick_ledger/pick_ledger_*.csv`) are **untracked and
absent** — `git ls-files | grep pick_ledger` returns only the builder, the
module and its test. The hardcoded path is a second, independent barrier.

The conclusions are almost certainly right (stated with n and CIs). The problem
is that **the entire evidence base for suppressing NCAAF picks lives on one
laptop**, and re-running it anywhere else returns a clean, plausible zero rather
than failing. That is `model_engine_standard.md`'s unfed-input signature applied
to the EVIDENCE layer instead of the input layer.

### UI — the compact card is inherited, not designed

NCAAF falls to `_scoreboard_strip_generic.html`; only `mlb_main` and
`soccer_main` have their own. Against MLB's strip, NCAAF's has **no kickoff
time** (badge reads `WEEK 1`, identical on all 51), no score, **no logo `<img>`
though `logo_url` IS in the payload**, no market chips, no odds-freshness stamp
— and the `PROJECTED TOTAL` tile is **clipped at the card edge on every card**.
Two of ~4 text blocks per card say a legacy engine has no prediction, the second
repeating the first verbatim.

**Two fields named for quantities they do not hold** (the 2026-08-21 rule,
recurring): the header stat **`Candidates 51`** counts GAMES — production
generated **0** candidates from this board; and the main card's **Section 2 is
titled `Enhanced Totals Engine`** while holding SmartSim 2.0's numbers, beside a
panel saying the Enhanced Totals Engine has no prediction.

Props parity: MLB carries 10 props/ladder surfaces, NCAAF **zero**.

### PROPS ARE UNWIRED BY DESIGN AND THE DESIGN'S OWN DEADLINE HAS PASSED

`fetch_ncaaf_oddsapi_props_local.py`'s docstring says the join should be built
"once real market coverage is confirmed closer to the season
(**~2026-08-23 to 2026-08-30**)". That window opened two days ago; nobody built
it. No caller anywhere, no `oddsapi_player_props_*.csv` on disk. And the planned
rate basis — `player_stats.py` over the `player_game_stats` snapshot — has
**never produced a file**, correctly, since no 2026 games have been played. So
**week 1 has no rate basis for a props ladder regardless**; props are a week-3+
surface, not an opening-weekend one.

### SIM ENGINE — checklist FAILs, and that is a truth, not a work order

`scripts/football_sim_input_checklist.py`: **FAIL, 9 alarms.** 9 blocks / 65
keys consumed, **0 of 3 production entrypoints pass a payload**; every NCAAF
game runs on four rating scalars plus a hardcoded `pace_seconds_per_play=24.0`.
**Do NOT read this as "wire the payload"** — the domination result (b=+0.990,
w=−0.028, 751 clean OOS games) says the payload path cannot supply what is
missing, measured at 4.1% of margin SD against the ratings path's 17.2%.

One loose end worth a look: the checklist's NCAAF arm reports
**`UNMEASURED: loader returned 0 games`** from a checkout where the board
builder returns **51**. Different loaders; the checklist is measuring something
the board does not use.

## [nfl-autorun-chain-order] THE NFL AUTORUN CHAIN RAN THE FANTASY ARTIFACT ABOVE ITS OWN INPUTS — FIXED IN CODE, NOT DEPLOYED `[measured 2026-08-25, lane ncaaf-oddsapi-game-lines]`

Detail: `todo.md` `#554`. Two `learnings.md` rules filed the same day.

**THE DEFECT.** `build_nfl_fantasy_projection_artifact.py` reads injury
availability (`use_injury_availability`) and the news layer.
`_launch_autorun_nfl_fantasy_artifact` sat ABOVE both
`_launch_autorun_nfl_injuries_fetch` and `_launch_autorun_nfl_news_capture` in
the autorun `elif` chain. **Only one branch fires per tick** (`#341`), so on a
busy slate the artifact was built from yesterday's injuries and news. Order now:

    reconciliation -> evaluation_settlement -> pbp -> injuries -> roster
      -> depth -> news -> fantasy artifact -> mlb -> ...

Starvation is NOT reopened: everything now above the artifact is daily or
six-hourly gated, so the NFL block needs ~6 winning ticks/day out of ~2,880.
`#341`'s starvation came from sitting below HIGH-FREQUENCY branches, still
forbidden by the window assertion in `test_nfl_fantasy_artifact_autorun.py`.

**FOUR POSITION COMMENTS WERE STALE AND TWO CLAIMED THE SAME SLOT** — the
fantasy artifact and the injuries fetch both read "THIRD, directly behind the pbp
fetch"; the pbp branch said "SECOND" while sitting third. All rewritten as
RELATIONSHIPS. **Ordinals in an ordered chain are wrong the moment anyone inserts
above them, and nothing reports it.**

**THE TESTS WERE FIGHTING EACH OTHER, WHICH IS WHY THIS SURVIVED.**
`test_nfl_injuries_fetch_autorun`'s `index <= 2` had been UNSATISFIABLE alongside
the same file's `injuries == pbp + 1` ever since `evaluation_settlement` was
inserted above the pbp fetch. Two assertions that cannot both pass are not an
alarm; the pair read as pre-existing noise and the real inversion hid behind it.
Absolute indices replaced with relative bounds throughout.

**SEVEN TESTS WERE RED ON `origin/main`**, six reported plus one found while
verifying. Three unrelated causes: this one, plus three tests still steering the
pbp read with `DATA_ROOT` after `#441` deliberately moved `_pbp_path` off it, plus
a platform-dependent `mocked_popen.assert_not_called()` (on Linux
`ctypes.util.find_library` shells out to `/sbin/ldconfig -p`; green on the Windows
dev box, red here — and `find_library` caches, so 4 of 5 identical sites were
passing on test ORDER alone).

**CROSS-LANE AND UNMEASURED.** `scripts/run_refresh_worker.py` is claimed by TWO
OPEN lanes and was already this repo's one contested file. The edit reorders
existing `elif` blocks and corrects comments — no branch logic, gating or body
touched; reverting is re-ordering the same blocks back. The priority call
(which NFL job wins a tick first) was made on PRODUCER-BEFORE-CONSUMER grounds,
not measured, because the effect cannot be measured from a checkout. **The
owners should confirm it.** Nothing is deployed; `autoDeploy` is off.

## [ncaaf-capture-live] NCAAF captures from real OddsAPI: 184/184 teams, 432 rows on the 08-29 slate `[measured 2026-08-25T23:07:25Z, lane ncaaf-oddsapi-game-lines]`

**Only VERIFIED facts here.** Narrative in `log/2026-08-25.md`; deploy readings in
`deploys.md`.

```
live-odds-worker 23:07:25Z
  EVENTS events=111 teams=184 resolved=184 unresolved=0
  QUOTES date=2026-08-29 events=7 rows=432 appended=18
  DONE   events=111 dates=14 rows_appended=74
```

- **`appended` is the reading, never `rows`.** 432/18 — the mirror already held NCAAF
  quotes, so a row count reads as success whether or not anything was captured. The
  190KB `book_grid` at 22:14 was refused as evidence for exactly this reason.
- Grid moved after the capture: `book_grid_2026-08-29.json` 190,954 → **198,278 B**,
  checksum changed; new `book_grid_2026-08-30.json` (28,892 B).
- **`HOT_ARTIFACT_PATTERNS` gates BOTH ENDS.** The registry pull failed with **403, not
  404** — the file was on web and web refused it, because web ran an older SHA with the
  old 155-pattern tuple. Deploying only the puller is not deploying the fix.
- **live-odds-worker never runs `bootstrap_data_root`** (zero lines in 7 days), so a
  git-tracked file is present on web and absent on that worker. That asymmetry is
  invisible from a checkout and is why every local test passed at `resolved=0`.
- `FIXTURE_CADENCE sport=ncaaf interval=86400 reason=far:88h_out` — in the loop, on a
  DISTANCE-based cadence that tightens as kickoff nears. Being claimed by the fast tick
  does not mean a fast cadence.
- ~~**Layer 2 does not cover NCAAF until 2026-08-26**, and that is correct:
  `_SLATE_WINDOW_DAYS["ncaaf"] = 3` and the slate is 4 days out.~~
  **WRONG, AND THIS LINE CERTIFIED THE BUG AS CORRECT BEHAVIOUR `[2026-08-27,
  `#588`]`.** 3 never reached the openers from ANY anchor in the preceding week
  — the window ended 08-28 and the quote shards start 08-29, ONE DAY short — so
  `quote_rows` was empty, `layer2_shortlist` hit `if not quote_rows: continue`,
  and the sport was skipped BEFORE its enrichment loop on every build. Now
  **`_SLATE_WINDOW_DAYS["ncaaf"] = 7`**, matching nfl and soccer.
- `SWEEP_OWNERSHIP_EXCLUDED` prints only `if dropped:` — **its silence is not evidence
  of success.**

## [ncaaf-sweep-env-gate] RESOLVED — `SYNDICATE_ACTIVE_SPORTS` now carries `ncaaf,nfl`; the capture runs `[measured 2026-08-25T23:07:25Z, lane ncaaf-oddsapi-game-lines]`

PR #61 is DEPLOYED and live on all three services (`.syndicate/deploys.md`,
2026-08-25T20:31Z). It still captures nothing, and this is why:

```
[live_refresh_loop] SWEEP_OWNERSHIP_EXCLUDED date=2026-08-25
  kept=mlb,wnba,soccer
  dropped=nfl:not_in_SYNDICATE_ACTIVE_SPORTS ncaaf:not_in_SYNDICATE_ACTIVE_SPORTS
```

**Two gates, and reading the wrong one gives the wrong answer with total
confidence.** `ops_refresh._active_sports_for_date` (line 1150) is a CALENDAR
window and has NCAAF active since **Aug 15** — I read it first and would have
concluded the sweep covers NCAAF today. It does not. The live services carry
`SYNDICATE_ACTIVE_SPORTS=mlb,wnba,soccer`, which is checked FIRST, so
`ncaaf_game_lines_oddsapi` is unreachable in production no matter what SHA is
deployed. NFL is excluded the same way, four days from its own season.

`SYNDICATE_ACTIVE_SPORTS` is **not in `render.yaml`** — grep returns nothing —
so it is set per-service in the Render dashboard/API. That means changing it
does NOT need a `render.yaml` push and does NOT fire `blueprint_sync`; it is
`update_environment_variables` on each worker. Cheaper and far narrower than
`#284`'s blast radius, but still a production change: adding `ncaaf` starts
spending OddsAPI credits on a sport that has never been fetched.

**NOT DONE — needs a user decision.** Detail and the exact change: `todo.md`
`#558`.

## [ncaaf-oddsapi-lines] NCAAF GAME LINES — LIVE IN PRODUCTION, 432 rows captured on the 08-29 slate `[measured 2026-08-25T23:07:25Z, lane ncaaf-oddsapi-game-lines]`

**Read `[ncaaf-readiness-2026]` first — this closes its stated blocker in CODE
and changes nothing that is running.** Detail: `todo.md` `#552`, `#553`.

**NO LIVE FETCH HAS HAPPENED.** This session had no egress to
`api.the-odds-api.com` (agent proxy answers 403 to CONNECT) and no
`ODDS_API_KEY`. Every number below comes from a REPLAYED FIXTURE built over the
real 8-game 08-29/08-30 slate. The fetch itself is unproven and must be proven
on the worker.

    markets non-null           0 of 51  ->  51 of 51   (8 with a real book line)
    Layer 1 market-board rows  0        ->  32         (ML/ML/spread/total x 8)
    team-name join             94 of 94 on the real week-1 slate, both directions
    tests                      354 ncaaf + 411 shared-contract green; CI archive 383 OK

**THE DESIGN DECISION WORTH KEEPING.** Lines go into the SHARED QUOTE LOG, not a
new file. `HOT_ARTIFACT_PATTERNS`' globs are sport-agnostic and already match
`ncaaf_source/tracking/book_quotes/*.jsonl`, and `run_refresh_worker.py`'s
book-grid pass already loops over `ncaaf` — so one capture feeds BOTH the cards
board and Layer 1, crosses worker→web with **no allowlist edit**, and avoids the
`artifact_publisher.py` collision with `basketball-live-momentum`. A bespoke
`ncaaf_*_lines.json` would have needed a new allowlist entry and given the board
a second line source free to disagree with Layer 1's.

**TWO SILENT BUGS THE REACHABILITY TEST CAUGHT** — neither would have failed a
correctness test that only checked "the number is right when present":
1. The quote log normalises `selection` to `home`/`away`. Matching it against the
   TEAM NAME dropped every spread and moneyline while TOTALS — whose outcome name
   really is "Over" — kept working. That reads as thin book coverage, not a bug.
2. With a correct index, `markets` STILL stayed null on all 51: the card never
   emitted the `betting` block `publication_adapter._shared_markets` reads. The
   line existed and the board could not see it.

**AND ONE CAUGHT BY READING THE OUTPUT, NOT BY A TEST:** `p_home_cover` came out
**0.97** for a game the model has the home side LOSING to the spread by 4.6
points — the cover line was passed negated. Plausible-looking and exactly
inverted, the same shape as the nflverse `spread_line` trap already in this file.
Now pinned by a test asserting DIRECTION (`< 0.5` when the model trails the line)
rather than a value.

**TEAM NAMES ARE THE STANDING RISK.** OddsAPI sends "<School> <Mascot>"; the
board joins on CFBD's canonical name; ~680 schools share mascots. The resolver is
exact (school+mascot from the team registry, plus a validated supplement),
REFUSES ambiguity rather than guessing, and never keys on a bare mascot.
`fold()` transliterates diacritics before stripping punctuation — without that,
CFBD "San José State" and OddsAPI "San Jose State" never meet, because the
board's own `_normalize_text` DELETES non-ASCII instead of folding it.
**OddsAPI's exact spellings remain unverified**; `--report` prints every
unresolved name and `_ODDSAPI_NAME_SUPPLEMENT` is where they go.

**WIRED INTO THE SWEEP 2026-08-25** — `ncaaf_game_lines_oddsapi`, first of the
two NCAAF steps in `_build_ncaaf_steps`, phases `(pregame, live)`. A CROSS-LANE
take of `scripts/refresh_odds_sources.py` (held by OPEN lane
`layer2-sim-view-and-live-projection`) made under explicit user instruction,
scoped to one appended `RefreshStep` and nothing else, recorded in `lanes.md`.

**VERIFIED BY RUNNING THE SWEEP, not by reading the builder**: against a local
fake OddsAPI, `refresh_odds_sources.py --date 2026-08-29 --phase pregame
--sports ncaaf` wrote **192 quote rows** across the two kickoff shards and the
board then read `priced=8 of 51`, `layer1_rows=32`. `return_code=0` was
deliberately not taken as the acceptance reading — the step exits 0 whether or
not it captured anything.

**NO --season/--week, on purpose.** The capture shards each event by its OWN
commence date, because NCAAF weeks are not calendar windows (2026 week 1 spans
08-29→09-07) and the board reads quotes per kickoff date. Pinned by a test.

**NOT separately season-gated, also on purpose.**
`live_refresh_loop._weekly_sport_claimed_by_fast_tick` already decides whether
NCAAF is on the sweep at all, and `#520` records that re-applying an upstream
gate at the launch site is how NFL lost 24 hours of capture. Out of season the
call costs one credit and appends nothing.

**TWO STALE `test_ops.py` ASSERTIONS FIXED, one of them NOT MINE.** Both pinned a
sport at exactly one refresh step and read it as `refresh_steps[0]`.
`test_build_refresh_plan_uses_nfl_syndicate_runner_in_source_mode` had been **RED
ON `origin/main`** (verified in a clean worktree) since `nfl_schedule_refresh`
was added — that step is deliberate and load-bearing (`schedule_{season}.csv` is
a MODEL INPUT, +1.18 ROI points paired on 16,906 held-out 2025 bets) so the TEST
was stale, not the code. Both now assert the step NAMES IN ORDER and look each
command up BY NAME, which is strictly stronger than the count they replaced and
cannot be repointed by a third step appearing. `test_ops.py` is now **124 passed,
0 failed** (baseline 1 failed / 123 passed).

**A PRE-EXISTING NFL RED BAND EXISTS AND IS NOT MINE** `[surfaced 2026-08-25]`.
Widening a `-k` filter to include `nfl` revealed **6 failures that reproduce
identically on `origin/main`**: `test_generate_smartsim2_nfl_projections` (2),
`test_generate_smartsim2_nfl_preseason_projections` (1),
`test_nfl_injuries_fetch_autorun::DispatchOrder` (2),
`test_nfl_roster_depth_autorun::DispatchOrder` (1). Untouched by this lane and
left alone; recorded so the next session does not mistake them for new breakage.

**STILL OWED: a LIVE run.** Nothing here has touched real OddsAPI.

## [ncaaf-margin-calibration] NCAAF MARGINS ARE CALIBRATED; TOTALS ARE NOT `[verified 2026-08-19]`

**Margins fixed and measured** on the 2026 wk1 slate (51 games, 300 seeds):

| metric | before | after | market | ratio |
|---|---|---|---|---|
| margin SD | 1.74 | **15.37** | 14.46 | **1.06** |
| margin max | 7.80 | **50.64** | 49.50 | |
| total SD | 2.56 | 5.77 | 3.46 | **1.67** |

**The cause was the RATING SOURCE, not the engine.** CFBD PPA `overall` is a
per-play rate (SD 0.089); its differential rendered as margin SD ~2.3 through the
engine's ~17-pts-per-unit transfer. **SP+ replaces it** — points-per-game, and it
beat PPA on realised margins in two independent prior-season->next-season pairs
(r 0.506 vs 0.372; residual SD 17.63 vs 18.97, ~740 games each). `SP_RATING_SCALE
= 10.0`, calibrated on the real slate.

**TOTALS: the carrier is SCORING RATE, identified by decomposition.**
`total = drives x score% x pts/score` is exhaustive; across the slate's extremes
score% runs **20.8% -> 53.9% (2.6x)** while drives move only 24.4 -> 19.8 and
points-per-score is near flat. Real CFB converts ~35-45%. **TD share also runs
60.7% -> 83.8% against a real ~55-60%** — field goals are under-used at the top
end, which will distort FG props and alternate totals.

**THREE SCALAR FIXES FOR TOTALS ARE DEAD — do not retry:** the index clamp
(made margins AND totals worse, reverted), the yardage weight asymmetry (parity
was worse), and the `scoring_environment` weight asymmetry (a 3x reduction moved
total SD 0.07 pts, reverted). **They all damp INPUTS to a loop whose outputs
compound** across four-down sequences. The fix is in how `drive_simulator`
converts drives, and it is shared with NFL.

## [ncaaf-ratings-leak] NCAAF RATINGS WERE LEAKED FOR BACKTESTS — FIXED `[verified 2026-08-19]`

`/ppa/teams?year=S` is season-aggregate and contains the game being predicted:
**r 0.663 vs 0.509 as-of** over 558 games of 2024, a 30% inflation of apparent
skill. Fixed to aggregate `/ppa/games` over weeks < N.

**Two traps recorded because each produced a wrong result during the fix:**
`/ppa/teams` **accepts `week=N` and silently ignores it** (identical rows and
values), so the obvious fix is a no-op; and `/ppa/games` without
`seasonType=regular` returns the **College Football Playoff** under "week 1",
importing January games into a week-8 rating — strictly worse than the leak it
replaced. The tell was an impossible count (10 prior games through week 7), not
a failing test.

**The 2026 opener is unaffected either way** — no in-season history means the
2025 prior-season fallback, verified.

## [ncaaf-2026-data] NCAAF 2026 DATA IS BUILT AND SLATE-COMPLETE `[verified 2026-08-19]`

Coverage checked against the **94 FBS teams the wk1 slate needs**, not against
last year's totals: roster 15,442 rows / 138 teams / **0 missing**; coach
continuity 138 / **0**; returning production 136 / 2 (North Dakota State and
Sacramento State are FCS->FBS transitions with no prior FBS production —
legitimate); transfers 3,288 touching 137 teams / **0**.

**Five of seven builders could not run at all** — only `roster` and
`player_game_stats` loaded `.env`; the rest died on "Missing CFBD API key" from a
normal shell. Fixed at the shared choke point (`CfbdClient.from_env`). That is
likely why several snapshots had never been produced.

**None of it reaches the sim.** The generator is team-rating only. See
`docs/ai_context/ncaaf_data_pipeline.md` for the builders, their dependency
order, and the team_id-vs-name traps.

## [nfl-fantasy-engine] NFL FANTASY FOOTBALL ENGINE — **PASSES ITS FALSIFICATION TEST ON ALL FOUR CRITERIA, AND IS LIVE ON PRODUCTION `[web 003a5866, refresh-worker 6855fe96, read 2026-08-21T23:2xZ]`** — `/nfl/api/fantasy/draft-board` returns `available: true`, `mode: artifact`, and a real ordered board (Bijan Robinson RB1 VOR 167.9); the Fantasy pill is on the shared NFL nav — `render.yaml` was not touched, so no `blueprint_sync`; with `autoDeploy = no` this push ships nothing until someone deploys it. Depth chart current to 2026-08-21. `[measured 2026-08-21, lane nfl-fantasy-projections]`

ESPN-scoring season + weekly projections for QB/RB/WR/TE/K/DST at
`/nfl/fantasy`, with `/nfl/api/fantasy/{projections,draft-board}`. On `main` as
`45632889..c1c811c3`. **Every number below is from a local checkout, not from
production.** Pre-merge gate: the rebased branch, run in a tree WITH `data/`
present, produced exactly the four failures clean `main` already had -- zero
new. (Run in the sparse session worktree it showed four EXTRA failures, all
from `nfl_team_branding.csv` being absent under an excluded `data/`, not from
the code. A test failure in a sparse worktree is a fact about the worktree.) Reference:
`docs/ai_context/nfl_fantasy_engine_reference.md`.

**NEWS LAYER — two halves, and only one of them moves a number.**
The INJURY half is fitted and gated on: game designation → availability, graded
on 2,226 held-out player-weeks, MAE 6.894 → 4.399 (**+36.2%**). Measured
negative: adding the practice report made it WORSE (+25.8% / +30.9% vs +36.2%),
because the practice week is already priced into the designation.
The TEXT half (coach quotes, camp/role/workload talk) is CAPTURED and DISPLAYED
but **NOT SCORED** — `use_news_adjustments=False`. `scripts/capture_nfl_news.py`
builds an append-only dated archive (worker autorun, `interval_s=3600`,
CONFIRMED from the worker's own skip line) precisely because the text
was never ungradeable — it had merely never been STORED. Links use ESPN's own
athlete tags: measured 92 of 95 player-links via `espn_tag`, 3 via name match.
**The Buzz column is a DIALOG, not a tooltip** (`003a5866`): click the badge for the headline, the full description, when it ran and whether ESPN tagged it. Quiet rows are inert dashes, not empty buttons; article text is emitted ONCE per page as JSON keyed by player, because both tables render.
**NO CUSTOM HEADERS on any ESPN call** — see `learnings.md` 2026-08-21; a custom
UA 403s from Render AND from a dev machine, and `live_game_state.py:50` is where
that rule lives.
**MEASURED TWICE, AND THE ARCHIVE ACCUMULATES.** 22:28:32Z `fetched=50 new=50 total_today=50`; 23:29:29Z `fetched=50 new=2 total_today=52 linked=36` — 48 of 50 recognised as repeats by article id and the file GREW, which is the append-only merge doing the one job it exists for. Detail: `status=ok fetched=50 linked=35`, published, and `/nfl/fantasy` went from 0 live Buzz badges to 101 (58 players with coverage). Whole chain proven: worker fetch -> archive -> publish -> web disk -> request path -> rendered row.

**MEASURED, held out.** 2025 projected from 2022-2024 only, graded on ONE common
266-player set for every method:

| | baseline "last year" | engine | |
|---|---|---|---|
| season MAE | 49.41 | **47.67** | engine better |
| season spearman | 0.7058 | **0.7392** | engine better |
| per-game MAE | 3.68 | **3.56** | engine better |
| per-game spearman | 0.6138 | **0.6337** | engine better |

Rank correlation better at EVERY position. **The test ran four times: it passed,
then FAILED after a legitimate re-calibration, and the fail was reported rather
than tuned away.** Fixing the defect that fail exposed produced this result.

**THE AVAILABILITY COMPRESSION WAS THE DEFECT.** `_expected_games` scaled a role
curve by a health RATIO shrunk to the position mean and clamped to [0.5, 1.35]:
dispersion ratio 0.65 against the real spread, costing every genuine starter ~2
games (fit-season bias `0-4: +6.81 | 5-9: +3.34 | 10-14: +0.58 | 15-17: -2.00`).
Replaced with a DIRECT blend of a player's own games record and his projected
role's average. Dispersion **0.65 → 0.79** (2024), **0.71 → 0.81** (2025); bias
+12.03 → +6.91.

**THE TENSION THAT ALMOST HID IT: the blend is a WORSE predictor of GAMES (fit
MAE 3.55 → 3.65) and a BETTER predictor of SEASON POINTS (48.08 → 47.55).**
Compressing games toward the mean is exactly what minimises games error --
correct regression to the mean -- but season points are a PRODUCT of games and
rate, and a compressed factor biases the product. **A games-MAE sweep alone
would have REJECTED this fix.** Do not optimise the sub-quantity.

**TWO DEAD HYPOTHESES, measured, do not re-run:** the games curve IS
survivor-conditioned but fixing it is a NO-OP (teams already field 11 players
with carries and 15 with targets against a curve depth of 8, so zeros never
reach the modelled ordinals); and in-season callups take only **0.1-1.8%** of
team opportunity across 2023-25.

**RESIDUAL BIAS IS NOT A CONSTANT OFFSET** — it flips SIGN between seasons
(2024 -12.3 at >=8 games, 2025 +2.6). No level term removes it.

**CALIBRATION.** Constants selected on 2024 ONLY; 2025 never used to select
anything. Re-swept THREE times, most recently after the availability rebuild,
and **the third pass changed NOTHING** — every material constant was already at
the selected value, so the held-out result reproduces byte for byte. That is
stability across a structural change, which is stronger evidence than the
original selection. Confirmed with grid shape: `role_curve_strength` 0.0
(monotone, span 6.52 MAE, natural bound — pulling teams toward the league-average
split was the single largest accuracy loss in the engine);
`availability_history_half_games` 2.0 (clean interior peak, span 1.90);
`share_history_half_games` 18.0 (monotone to 18, turns at 26);
`rz_weight_receiving` 1.0. Seven others span 0.05-0.18 MAE and ship UNFITTED.

**A GRID'S WIDTH IS NOT ITS EFFECT SIZE.** The mechanical adoption rule flagged
`season_recency_weights` as material on a 1.43 MAE span; ~1.35 of that is the gap
between ONE prior season and more than one, which the default already clears.
Every multi-season option is within 0.08 MAE of every other and the "winner" beat
the incumbent by 0.0003 on a non-monotone ridge. REJECTED. The same rule
mislabelled `role_curve_strength` an edge selection when 0.0 is a natural bound.
Read the grid, not its width.

**A TEAM CODE THAT DOES NOT JOIN IS A SILENT WHOLE-TEAM DEFECT.** Refetching
`roster_2026.csv` changed Arizona from `ARI` to `AZ` while the schedule and pbp
kept `ARI`. Nothing raised: every Arizona player stopped joining to a team volume
or schedule, fell through to the no-market fallback, and STILL PRODUCED A
PLAUSIBLE NUMBER — Trey McBride held TE1 and his projection went UP. Fixed with
`fantasy_players.canonical_team()`; a test now asserts every roster team joins to
BOTH the schedule and usage. **Re-verify after any roster or schedule refetch.**

**THE ROLE PRIOR IS FITTED CONTEMPORANEOUSLY AND SPLIT BY EXPERIENCE.** Pairing
the CURRENT chart with the PREVIOUS season's usage priced "rank-2 QB" off a
population of displaced starters: Stetson Bennett, who has never taken an NFL
snap, drew a 0.374 pass share and pulled Stafford to 0.815. Now fitted
season-S-chart against season-S-usage over 2022-2025 (strictly before target),
keyed `(position, rank, rookie|no_prior_role|prior_role)`.

**HISTORICAL ROSTERS AND DEPTH CHARTS ARE NOW LOCAL** (`roster_{2022..2024}`,
`depth_charts_{2022..2025}`, via `scripts/fetch_nfl_rosters_depth_charts.py`).
Their absence was invisible — it surfaced as a calibration run scoring `inf` on
every parameter because `load_fantasy_players(2024)` returned an empty roster.
**nflverse publishes TWO depth-chart schemas** (dated snapshots for 2026,
week-indexed `club_code`/`depth_team` for 2022-2025); reading only the first
leaves every past season silently chart-less.

**GATE:** `scripts/nfl_fantasy_input_checklist.py --season 2026` exits 0 — 49
consumed fields populated, 15 documented sparse, 3 populated-but-unread surfaced
as dead weight. Emits UNMEASURED, never 0%, from a local checkout.

**NEWS/INJURY LAYER SHIPS OFF AND UNFITTED** — a MECHANISM added to an engine
calibrated without it (`model_engine_standard.md` s4.4), and no archived
historical news exists locally to grade its keyword weights. `?news=1` per
request; reachability-tested. **A share promotion and an availability cut of
reciprocal size leave the season total EXACTLY unchanged** (the pool normalises
on `share x games`) — correct, and it reads as "inert"; test the two separately.

**OWED BEFORE ANY DEPLOY** (nothing has been): build usage/news/input-report
artifacts ON THE WORKER; set `SYNDICATE_NFL_FANTASY_USAGE_STRICT=1` on web so a
request-path pbp parse fails loudly. A new usage FIELD needs
`build_nfl_fantasy_usage.py --force`, not just a deploy.

**BUZZ DUPLICATE-ACROSS-DAYS FIXED AND LIVE `[web 60ca2486, verified by Render
deploy record 2026-08-23T23:53:42Z]`.** The `[measured 22:28.../23:29...]`
line above proves the CAPTURE-time merge (`capture_nfl_news.py`, one day's
file) deduped correctly by article id. It does NOT cover the separate READ-time
aggregation `recent_news_by_player()` does across its 21-day window — that had
NO dedup at all, so a story surviving several days on ESPN's feed was counted
and DISPLAYED once per day it was captured, not once per distinct story,
crowding out real coverage under the `[:6]` cap. Fixed: dedupe by article id
(headline fallback) across the whole window, not just within one day's file.
Also fixed `date.today()` → `datetime.now(timezone.utc).date()` in the same
walk-back (`#518` timezone guard) and stale "Hover the badge" copy → "Click"
(the badge has been a click-to-open dialog since `003a5866`, not a tooltip;
the popup already rendered `description`, contrary to how the leftover copy
read). PR #24 (fix) + PR #26/#27 (ledger). Full detail and the deploy's actual
composition (73 commits rode along, unrelated to this fix) in
`.syndicate/deploys.md`, 2026-08-23 23:42-23:53Z entry + correction.

## [nfl-player-props-model] NFL PLAYER-PROP MODEL: `#471` FULLY CLOSED, ALL 6 TUNED CONSTANTS STABILITY-VERIFIED, ALLOWLIST GAP FIXED+LIVE — WEB DEPLOY OF THE FIX SET IN FLIGHT, NOT YET CONFIRMED `[verified 2026-08-19]`

`syndicate/features/nfl/player_stats.player_rate` (rolling season-to-date
rate) + `props._nfl_prop_model_probability` (Normal-CDF cover probability) —
the live NFL player-prop model — had never been backtested before this.
`scripts/backtest_nfl_props.py` (new) measured it over 152,919 real
(player, week, stat) rows, 2022-2025, complete local nflverse pbp (no
"Render is truth" caveat — historical/static data). **8 of 9 markets beat a
constant baseline both in-sample and out-of-sample** (fit 2022-2023, scored
2024-2025); `interceptions` genuinely shows no skill (corr 0.045). Full
table: `docs/ai_context/todo.md` `#471`, `.syndicate/deploys.md` 2026-08-19.

**Defect 2 FIXED, TUNED, MEASURED out-of-sample `[2026-08-19, lane
nfl-player-props-calibration-fix, 30caf008]`**: `anytime_td` at a rolling
rate of exactly 0.0 used to predict 0% (real hit rate ~13-14%, a
small-sample MLE problem). `player_stats.anytime_td_rate` now applies a
Gamma-Poisson shrinkage toward a no-lookahead league-wide prior, `k=12`
selected on 2022-2023 and only ever reported on 2024-2025 (never
re-selected there). OOS Brier 0.1973 → 0.1680 (8,464 held-out rows); the
raw_mean==0.0 bucket moved 0.0% → 18.0% predicted against a real 14.1% —
closes most of the gap, a ~4pp residual stays, stated not hidden. Real
trade-off: `anytime_td`'s point MAE got WORSE (0.358→0.386), correct for
a probability market (Brier is the graded metric) but a real cost.

**Defect 1 FIXED, TUNED, MEASURED out-of-sample `[2026-08-19, lane
nfl-player-props-skew-fix, 5def74df]`**: every count/yardage market's
Normal-CDF cover probability was overconfident near its own mean (~50%
predicted, ~37-44% actual) — real box-score stats are right-skewed,
`Normal(mean, stdev)` can't represent that. **First attempt (pure
log-normal, method-of-moments) was a NULL RESULT** — improved 4 of 8
markets, WORSENED the other 4 by overcorrecting; recorded (`reports/nfl_
cover_probability_model_comparison.json`), not shipped. **Real fix: a
per-market Normal/log-normal BLEND weight, closed-form Brier-minimizing**
(Brier is convex in a linear blend of two fixed probabilities — no grid
search), selected on 2022-2023, reported on 2024-2025:
`passing_attempts` w=1.0 (Brier 0.2062→0.1998), `rushing_yards` w=0.573
(0.2157→0.2111), smaller real gains on 3 more markets; `passing_tds`/
`interceptions` showed no real OOS benefit and ship UNCHANGED (w=0) —
not forced through. Full-scale re-run confirms the same shape
(`passing_attempts` Brier 0.1919→0.1836). Section 1 point-accuracy MAE
confirmed byte-identical before/after — no regression to any beats-
baseline verdict. Deliberately stdlib-only, no `scipy` (a declared-but-
never-imported dependency).

**`#471` is now FULLY CLOSED** — both calibration defects it found are
fixed and measured out-of-sample.

**Production artifact-allowlist gap — FIXED, DEPLOYED, VERIFIED LIVE
`[2026-08-19]`**. `basketball-model-owner` added `nfl_source/oddsapi_
player_props_*.csv` to `HOT_ARTIFACT_PATTERNS` (deliberately scoped to
`nfl_source/` specifically rather than a broader `*_source/` glob, to
avoid matching an unrelated shallow-depth file in another sport's tree).
Deployed to web (scoped commit, parented on web's live SHA — a straight
`main` deploy would have carried unrelated concurrent work).
`/api/ops/artifacts/export?pattern=nfl_source/oddsapi_player_props_*.csv`
now returns `count: 14` on production (was 0). **Content checked, not
just presence**: production's real coverage EXACTLY MATCHES the local
git mirror — 13 header-only stubs (5 bytes each) plus the single real
populated week, `2025_wk22.csv` (10,208 bytes, matching the local copy).
**Resolves the earlier "believed but unverified" uncertainty**: the
mirror was NOT lossy for this artifact; production genuinely has no
richer real-odds coverage. No `#471` Section 3 re-run is owed — there is
nothing new to re-run against.

**All 6 tuned `#471` constants individually stability-checked against
genuinely independent data `[2026-08-19]`**, one lane per constant,
fit-half (2022-2023) vs an INDEPENDENTLY computed estimate on the
2024-2025 half (never used to select, only to compare — closed form for
the 5 blend weights, grid search for `anytime_td`'s shrinkage k since the
`(n+k)` denominator makes Brier rational not quadratic there):

| constant | half A | half B | ratio | verdict |
|---|---|---|---|---|
| `rushing_yards` w | 0.5731 | 0.5717 | 1.00x | STABLE |
| `anytime_td` shrinkage k | 12.0 | 12.0 | 1.00x (exact) | STABLE |
| `receptions` w | 0.1367 | 0.0771 | 1.77x | STABLE |
| `receiving_yards` w | 0.2158 | 0.1242 | 1.74x | STABLE |
| `passing_attempts` w | 1.1409 | 0.8842 | opp. sides of 1.0 | UNSTABLE — left capped |
| `passing_tds` w | 0.3155 | 0.0217 | 14.55x | UNSTABLE — left at w=0 |
| `interceptions` w | 0.1329 | 0.0287 | 4.62x | UNSTABLE — left at w=0 |

No code change resulted from any of the 6 checks — every constant was
either confirmed well-supported or was already at its correct
conservative/safe value. Reports: `reports/nfl_*_stability_check.json`
(one per constant/group).

**WEB DEPLOY OF THE FULL FIX SET IS IN FLIGHT, NOT YET CONFIRMED LIVE**
`[fired 2026-08-19T21:59:15Z]`. Scoped commit `f149f5e2`
(`syndicate/features/nfl/{props.py,player_stats.py}` only, parented on
web's live SHA `450e0d6e`), deploy `dep-da32ecou01pc73fojijg`. Last read:
`build_in_progress`. **Do not cite this fix as live in production until a
later state.md edit confirms `status=live` by content** — the code has
been on `origin/main` since earlier today, but `origin/main` is not
production.

**NFL has no distribution/PMF at all** for player props — confirmed
independently by `convergence-phase7-crps`'s 165-file/160-date check. This
backtest measures the ceiling of a mean+stdev approximation, not a real
simulated ladder like MLB's pitcher props.
- **THE NFL AND NCAAF PROP MEANS DO NOT OVER-FOLLOW RECENT FORM; THEIR GAP TO THE LINE IS 50-80% NOISE** `[verified 2026-11-28, fleet cheat sheets 10-15..11-27, NFL 1,128 / 709 and NCAAF 991 / 582 rows (fit / holdout), lane sim-form-regression, todo #868]`
  - Holding the projection and the line, form's coefficient is NFL +0.28 / +0.18 and NCAAF +0.54 / +0.16, never < 0 beyond noise.
  - The line's coefficient is NFL +0.80 / +0.75 and NCAAF +0.50 / +0.76.
  - Per market (NFL) it is about 1 for receiving and rushing yards.
  - Both means are equal-weighted season means (NFL `player_stats.py:706`, NCAAF `prop_projections.py:572`), so there is no recency weight to shrink.
  - A naive pull of the mean toward the line biases it +9-10% low, because a line sits near the median.
  - Findings: `.syndicate/findings_2026-11-28_sim_form_regression.md`.
  - **A line anchor on the median (LAD) FAILED its pre-registered bar** `[verified 2026-11-28 afternoon, same rows]`.
    The fit gave g NFL 0.90 (the ceiling) and NCAAF 0.51. It is not on main.
    - The lines themselves miss the median: actuals land above the line in 44.6% (NFL) and 40.7% (NCAAF) of holdout
      rows.
    - NFL keeps only 16% of the sim-backed rows.
    - Sim vs the line's NCAAF holdout overs went -25.2% (232) against unders +11.0% (172): `sim_edge` compares a mean
      with a median-like line. That section belongs to the cheat-sheet lane.

## [nfl-data-ingestion-autoruns] NFL ROSTER/DEPTH-CHART/INJURIES INGESTION — ALL 3 AUTORUNS ARMED, DEPLOYED, CONFIRMED FIRING — ONE PUBLISH SUCCESS STILL PENDING `[2026-08-21]`

`roster_snapshot_builder.py` and `depth_chart_snapshot_builder.py` are real
(both already consumed by `ask_the_syndicate_data.py`'s team-profile
evidence) but had NO automated production trigger before this session
(CLI-only) and both wrote via the probing-based `default_nfl_source_root()`
instead of `nfl_artifact_output_root()` -- the same `#389`-class write-side
bug already measured for SmartSim2 projections. Fixed (both switched to the
non-probing resolver; `injury_adjustment.py`'s depth-chart READ path also
had the sibling `#441`-class bug, fixed via a shared resolver mirroring
`nfl_pbp_path`/`nfl_injuries_path`), and wired into refresh-worker as two
new default-OFF autoruns
(`NFL_ROSTER_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN`,
`NFL_DEPTH_CHART_SNAPSHOT_ENABLE_REFRESH_WORKER_AUTORUN`).

**Armed and deployed in production** (refresh-worker, `df04c294` live
2026-08-20T17:32:54Z). Depth-chart: `LAUNCHING` clean on its first real
run, no crash. Roster-snapshot: crashed on its FIRST real run --
`ValueError: Roster snapshot validation failed: row 91 has invalid team
AZ; ...` (~90 rows, every Arizona Cardinals player) -- nflverse's own
team code for Arizona is `AZ`, not `ARI`, and `canonical_team_abbr` (the
shared `team_identity.py`) had no alias entry for it. **Fixed and
CONFIRMED WORKING against real production data**: the autorun's real
retry fired 2026-08-20T19:41:42Z, zero traceback in the full launch
window, `rows_written=2930` (the real 2026 nflverse roster, Arizona
included).

**`NFL_INJURIES_FETCH_ENABLE_REFRESH_WORKER_AUTORUN` -- ARMED
2026-08-21.** Deliberately deferred initially ("both autoruns" meant
roster/depth-chart specifically), offered as a ridealong to
`football-model-owner`; that session ended without acting (env var
confirmed absent across all 112 vars, no lane update mentioning it).
Armed directly on explicit user instruction: env var set, then a
user-triggered manual Render-dashboard redeploy (`deploy_preflight.py`
correctly refused a same-SHA redeploy as "ALREADY LIVE -- redundant",
no override exists for the env-var-only-refresh case). That manual
redeploy picked up `origin/main`'s tip (`916593f6`, 94 commits/48 files
past refresh-worker's prior SHA) rather than a scoped same-commit
refresh -- flagged immediately, confirmed clean (no traceback, memory
stabilized ~50% of container). `NFL_INJURIES_FETCH_LAUNCHING` fired
2026-08-21T02:10:40Z, result `"status": "unavailable"` (a real HTTP
404 from nflverse -- the fetcher's own documented NORMAL case for a
season with no injury reports published yet, not a crash). Autorun
confirmed correctly wired and firing.

**HOT_ARTIFACT_PATTERNS allowlisting: DONE, DEPLOYED, but a SECOND gap
found behind it (`nfl-artifact-allowlist-add` / `nfl-artifact-publish-
wiring`).** `basketball-model-owner` (the original handoff target)
archived without acting; taken directly since its lane was no longer
OPEN. Added the 3 patterns, deployed to BOTH web (`c5c1b0b5`, live
2026-08-20T20:59:56Z) and refresh-worker (`08bd601f`, live
2026-08-20T21:18:35Z). A real `/api/ops/artifacts/export` call against
production then returned `count: 0` for both checked patterns --
**allowlisting alone was not sufficient.** Traced (not assumed): NOTHING
called `publish_hot_artifact()` for any of the 3 artifacts --
`fetch_nfl_injuries.py` had no publish call site at all;
`roster_snapshot_builder.py`/`depth_chart_snapshot_builder.py`'s own
`publish=` flag only renamed the local file, never pushed cross-service.
Exactly `#208`'s lesson ("allowlisting PERMITS a transfer, it does not
MAKE one happen"), measured as real rather than hypothetical. Fixed --
all 3 scripts now call `publish_hot_artifact()` best-effort after a
successful write, mirroring `generate_smartsim2_nfl_projections.py`'s
existing pattern -- and deployed to refresh-worker (`d1a897b2`, live
2026-08-20T21:57:44Z).

**Roster/depth-chart's real retry (2026-08-21T01:42Z) hit a
TRANSIENT, UNRELATED web-restart DNS blip on the publish call** --
both wrote cleanly (`rows_written=2930` for roster, identical to the
earlier confirmed run) but `artifact_published=False` for both, traced
to `PUBLISH_FAILED ... Name or service not known` coincident with an
unrelated web deploy finishing at 01:43:40Z. Confirmed the transport
recovered fully (105 `PUBLISH_OK` lines for other artifacts within
minutes). **This is the one remaining unverified link**: all 3 autoruns
are armed, deployed, and confirmed firing correctly, but no clean
end-to-end publish success (a real `PUBLISH_OK` for one of the 3 NFL
paths, or a nonzero `/api/ops/artifacts/export` count) has happened
yet. Next roster/depth-chart retry ~21600s from 2026-08-21T01:42Z;
injuries fetch will retry on its own schedule too, and would also
confirm the publish path once nflverse actually has data to return.

## [nfl-player-props] NFL player props: capture fixed, model priced and BEATEN by the market

- **IN-PLAY CAPTURE (2026-09-13, lane `nfl-live-props-missing`) — capture fix DEPLOYED AND VERIFIED; board presence was INTERMITTENT.** Layer 2 live NFL props read 278 / 0 / 216 / 0 across builds 22:44-23:09Z (`deploys.md` 22:46Z, 23:12Z correction).
  - NFL (and NCAAF) OddsAPI prop capture stopped at each game's kickoff. `events_in_scope` dropped `commence_time < now` (`scripts/fetch_nfl_oddsapi_props_local.py`, NCAAF twin).
  - Served layer1 NFL 21:26:42Z: 0 of 1,998 prop rows had been seen after their own kickoff, so no live NFL prop could pass `opportunity_gate` (`live_market_stale`).
  - OddsAPI DOES serve in-play NFL props (probe 22:26Z: in-progress games listed by `/events`, 6 books, 25/25 markets updated after kickoff; finished games not listed).
  - Fix `637278e3` (`ODDS_API_LIVE_LOOKBACK_HOURS`, default 4.5) is live on live-odds-worker since 22:34:03Z. The flap: web merges `book_quotes/*.state.json` one at a time (cap=1) and 503s a concurrent publish, so the in-play last-seen clock lagged past the gate's 300 s ceiling. live-odds-worker `54f3d662` (live 23:24:15Z) retries that 503 in-call; verified `PUBLISH_RETRY_OK` on NFL state 23:29:59Z. Board persistence across builds is NOT yet measured (lane `quote-state-publish-retry`). refresh-worker (`cae4713e`) also publishes these paths without the retry.
  - The NFL odds sweep runs on **live-odds-worker** (09-13 logs), superseding the 08-21 line below.
  - `[live_refresh_loop] ODDS_SWEEP_LAUNCHED` prints before `launch_refresh_run` and counts refused launches too.

`[verified 2026-08-21, lane nfl-props-odds-allowlist]`

- **NFL/NCAAF prop capture returned ZERO rows for its entire existence.** Bulk
  `/sports/{key}/odds` does not serve player props (`422 INVALID_MARKET`,
  verified live); they are per-event only. Two market keys were also invalid.
  Fixed; refresh-worker live on `59afbbb6`. 0 -> 80 rows on a live run.
- **PRODUCTION BEHAVIOUR VERIFIED 2026-08-21T14:08:06Z.**
  `oddsapi_player_props_2026_wk1.csv` went **5 bytes -> 12,142 bytes** with a
  FRACTIONAL mtime (runtime write, not a boot copy). Content read, not inferred:
  **84 rows, 84 distinct players, real DraftKings Anytime TD prices**. Ran
  unattended on refresh-worker. First real NFL player-prop capture this platform
  has ever made.
- **NFL runs on `refresh-worker`, and ONLY there. CORRECTED 2026-08-21** —
  an earlier line here said live-odds-worker owned NFL in season. That was
  wrong. It was reasoned from `_weekly_sport_claimed_by_fast_tick` in the CODE
  and never checked against the env. Measured from live env-vars:

      refresh-worker    SYNDICATE_ACTIVE_SPORTS = nfl
      live-odds-worker  SYNDICATE_ACTIVE_SPORTS = mlb,wnba,soccer
      web               SYNDICATE_ACTIVE_SPORTS = mlb,wnba,soccer,nfl

  `SYNDICATE_ACTIVE_SPORTS` gates EARLIER than the ownership predicate, so
  live-odds-worker can never run NFL whatever the horizon says. Confirmed in
  its own logs, every tick:

      [live_refresh_loop] SWEEP_OWNERSHIP_EXCLUDED kept=mlb,wnba,soccer
        dropped=nfl:not_in_SYNDICATE_ACTIVE_SPORTS

  The horizon predicate is real but unreachable for NFL on that service.
- **The prop model does not beat the market**: -7.35% (best price, n=48,024) /
  -7.23% (DraftKings, n=13,368) over 64,007 graded bets, 2023-2025 REG closing
  lines. Fading it loses 16.93%, so the picks are correctly signed.
- **Price shopping is worth +2.95 ROI points**, controlled on 12,986 identical
  bets. Largest single lever measured.
- **Backfilled odds now exist on disk**: 109,750 rows / 513,235 quotes / 579 of
  816 REG games, 2023-2025. `data/nfl_source/` (untracked mirror).

## [nfl-game-context] Game context is built and measured, and INERT in production

`[verified 2026-08-21, lane nfl-props-odds-allowlist]`

- Implied team total + spread, self-normalised against the player's own history,
  fitted per market on 2023-2024. **Paired on 16,906 held-out 2025 bets:
  -7.44% -> -6.26% (+1.18 pts)**, brier and hit rate moving with it.
- **DEPLOYED INERT on web `7c2e92c0`.** It read
  `tracking/nflverse/schedules_games.csv`, which is gitignored and has no writer
  in this repo -- `count: 0` on web with the pattern confirmed deployed.
  Multiplier collapses to 1.0 for every player. Harmless, but doing nothing.
- Fix landed on `8fe78662` (reads `schedule_{season}.csv`, allowlisted, publish
  call added to `fetch_nfl_schedule.py`) and is **NOT DEPLOYED**.

## [cfbd-monthly-quota-exhausted] 2026-08-30 — LIVE: NCAAF projections are FAILING in production, on opener weekend

**MEASURED 2026-08-30T22:03:34Z**, one direct call to
`api.collegefootballdata.com/ppa/teams`:

    HTTP 429   {"message":"Monthly call quota exceeded."}

Not a rate limit. Not transient. The MONTHLY quota is gone and does not clear
until the month rolls (2026-09-01, ~2 days).

**Production is already failing on it.** refresh-worker, 21:07:50-21:08:01Z:
`generate_smartsim2_ncaaf_projections.py` -> `cfbd_backoff.call_with_retry`
exhausted 5 attempts on `GET /ppa/teams` and raised. The backoff (`bf184804`)
works correctly; there is nothing left to back off to.

**This is a SECOND cause of NCAAF's 0% model coverage, and it was previously
attributed entirely to the pick_gate suppression.** Of 373 NCAAF board rows:
~193 carry the gate's own named refusals (139 totals over-dispersion, 54
margin-loses-to-close), but ~180 carry **"no projection object at all"** — no
edge_unavailable_reason, no projection dict. That is the shape of a projection
that was never generated, which is what a quota failure produces.

**Blocked by this until the quota rolls:** any NCAAF backtest, the totals
accuracy measurement `pick_gate` demands, and live NCAAF projections. The
schedule loads from cache (`[games] source=cache`); PPA does not.

**WHAT IS LOCALLY AVAILABLE, and why it is only a PARTIAL unblock** (inventoried
2026-08-30):

    historical_truth/plays_2025_wk00..16.json.gz   17 files, per-week
    historical_truth/drives_2023..2025.json.gz
    historical_truth/games_2023..2026.json.gz      actuals
    data/cfbd_lines_*.json                          market lines
    data/smartsim2_projections_2025_wk*.csv         17, stale+leaked (evidence)

**PPA is fully derivable locally and leak-free BY CONSTRUCTION.** The play rows
carry a per-play `ppa` field: 40,904 of 55,079 non-null across 2025 wk1-4
(**74.3%**), 224 teams on both offense and defense. Aggregating weeks STRICTLY
BEFORE N is exactly `load_ppa_ratings_asof`'s definition, and reading only prior
weeks cannot leak. No CFBD call needed for PPA.

**BUT PPA-ONLY IS THE KNOWN-BAD PATH, so that unblock does not buy a
production-representative backtest.** `generate_smartsim2_ncaaf_projections`
prefers SP+ and falls back to PPA per team, and its own comment records why:
SP+ margin r 0.506 vs PPA 0.372, residual SD 17.63 vs 18.97 over 740 games, and
"PPA is a per-play rate whose differential SD of 0.136 produced **margin SD 1.74
against a market 14.46**".

**THIS RESOLVES THE DISPERSION CONTRADICTION recorded above.** The 752-record log
stamps `rating_source=cfbd_ppa_season_2025` -- the PPA path -- which is why it
measures **0.463x UNDER-dispersed**, while `pick_gate`'s 1.67x OVER was measured
on the SP+ production path. Different RATING SOURCES, not only different
populations or engines. The gate's figure is the production-relevant one; the
log's is not comparable to it and must not be averaged with it.

**SP+ is the missing input.** No `sp_ratings_*.json` on this disk. Its status on
Render is UNKNOWN, not absent: the generator dies on `/ppa/teams` before it ever
reaches SP+ loading, and there are ZERO `[sp_ratings]` log lines on either worker
in 6 days. The web disk export returns 0, but that is the wrong service.

**NET: the production-representative totals backtest stays blocked until the
quota rolls (~2026-09-01).** What local data DOES buy: the market benchmark
(`cfbd_lines_*`) and the actuals (`games_*`) are free, so once ratings exist the
join is cheap.

**PPA IS NOT CACHED and SP+ IS.** `436686a3` cached SP+ as "the one CFBD call
with no local substitute" — the same argument applies to `/ppa/games`, which
`load_ppa_ratings_asof` calls once per prior week (~15 per season). Caching it
would make backtests repeatable and quota-independent after one fetch. It does
not help before the roll: the cache is empty and cannot be filled.

## [ncaaf-live-resim] SMARTSIM2 CAN BE RESUMED FROM MID-GAME; ITS ENTRYPOINT COULD NOT `[measured 2026-09-05, lane ncaaf-live-resim]`

**LIVE-SLATE READING — PASS, AND IT CONFIRMS THE ENGINE PROPERTY ON REAL STATE
FOR THE FIRST TIME** `[2026-09-06 20:08:19Z, refresh-worker 58302f07, WSU @ WASH
Q1 11:54, lane ncaaf-live-resim-wire]`. The one thing nobody had: the worker's
live-state record feeding an IN-PROGRESS re-sim.

    19:48:27  rec 0 fetch 1 {record_stale:1}  live_resimmed 0
    19:58:55  rec 1 fetch 0 {}                live_resimmed 0
    20:02:11  rec 1 fetch 0 {}                live_resimmed 0
    20:08:19  rec 1 fetch 0 {}                live_resimmed 1   <- PASS

**`record_dates 1` and `live_resimmed 1` on the SAME line**, with
`game_not_in_progress` falling 3 -> 2. `situation` — the field that makes this a
re-sim question rather than an eyebrow question — is now exercised end to end in
production. Board: `sources_seen {live_resim: 1, pregame: 50}`, `index_size 1`,
**7 live_aware rows**, `sims 120`, `as_of 20:06:57Z`.

**THE VALUE LOOKED WRONG AND SURVIVED THE CHECK, which is the part worth
keeping.** Live P(home) read **0.991667 at 0-0 in Q1** — implausible on its face,
and the same shape as the defect this whole lane exists to fix (a pregame number
published on a live game). It is not that:

    live P(home)        0.991667
    pregame P(home)     0.9900        -> live - pregame = +0.0017
    market fair (devig) 0.9201        -> model - market = +0.0715

**A rest-of-game sim resumed at 0-0 with 3:06 elapsed SHOULD reproduce the
pregame number, and it does, to 0.2 pp.** That is the resume-at-kickoff identity
(`ca5be54b`, previously verified only on 40 shared seeds in a fixture) confirmed
on REAL PRODUCTION LIVE STATE. The implausibility is the MODEL's, not the live
path's: NCAAF's margin model loses to the close by 3.563 MAE at t=17.2, which is
why `pick_gate` denies it and why the edge is suppressed.

**MY PRE-REGISTERED PREDICTION WAS WRONG AND IS RECORDED AS SUCH.** I predicted
the PREDICTED FAILURE — `live_resimmed > 0` only ever co-occurring with
`record_stale`, the ~514 s cadence outrunning the 180 s tick. It passed instead,
because kickoff happened to land ~70 s after a record write. **The cadence
finding is unaffected and the prediction was probabilistic, not falsified: one
favourable draw does not make a 514 s write interval safe.** The 19:48:27 tick in
this very window still refused `record_stale`.

**STILL WITHHELD, AS DESIGNED:** `rows_live_gameline_edged 0`. The h2h row
carries `consensus {home -2128, away +1106}` — a real two-sided price — and is
refused `no_two_sided_market_price` because `ncaaf/game_projections.py` writes
`market_fair_prob_over` in its TOTALS branch and not its H2H branch. This reading
CONFIRMS that diagnosis on a live row: the market price exists, the projection
field does not. Spreads and totals refuse
`live_resim_published_no_distribution_for_this_market`, which is the deliberate
one-market-family choice.

**THE TICK NO LONGER FETCHES ESPN ITSELF — MEASURED, 6 TICKS OF 8**
`[2026-09-06 15:02-15:31Z, refresh-worker 58302f07, lane ncaaf-live-resim-wire]`.
`ncaaf-live-state-to-worker` made `poll_ncaaf_live_state` persist team
`location` and the raw `situation` (`1b266180`); this tick reads that record
first (`77abe822`). Production, 8 consecutive ticks: **6 served from the record
with `fetch_dates 0`**, 2 fell back and both said `record_stale` by name.
`live_index: 3` was **identical in both modes**, which is the "one index, two
sources" guarantee confirmed on real data rather than fixtures.

**THE CADENCE IS NOW MEASURED, AND IT IS 7.8x SLOWER THAN REPORTED**
`[2026-09-06 14:52:58-15:39:06Z, 400 web log samples, lane ncaaf-live-resim-wire]`.
Write timestamps RECONSTRUCTED per date as `log_time - age_seconds` from
`NCAAF_LIVE_STATE_FROM_WORKER`, not inferred from the sawtooth: **27 intervals,
median 514 s, mean 469 s, range 319-672 s.** All five dates move in lockstep
(gaps identical +/-1 s), so one pass writes every date -- the step rides a FULL
live-phase pass, which takes minutes, not the 60 s scheduling median its lane
reported.

**IT PREDICTS THE FALLBACK RATE, WHICH IS WHAT MAKES IT A FINDING RATHER THAN A
COINCIDENCE.** Expected share of samples finding the record older than a bound
is `E[max(0, gap-bound)] / E[gap]`: at my **400 s** that is **20.6%**, and the
tick independently observed **25.0%** (2 of 8). Two instruments, different data,
agreeing.

    bound  240s            -> 48.8%   <- WRONG FOR WEB. see the correction below
    bound  400s (mine)   -> 20.6%
    bound  700s          ->  0.0%

**CORRECTION — MY 48.8% FOR WEB OVERESTIMATED BY ~2x, AND THE MISSING RULE IS
WORTH MORE THAN THE NUMBER** `[measured by lane render-egress-transport on web,
14:00-16:00Z, 146 board builds / 876 date-reads]`. Production:
**worker 793 (90.5%), cache 45 (5.1%), fetch 38 (4.3%)**, and **all 38 STALE
refusals are `date=2026-09-06`** — 26.0% of TODAY'S-date reads, 4.3% of all
date-reads. So web is ~95.7% effective, NOT "roughly half".

**Why the model was wrong: web applies its 240 s bound ONLY to dates that can
still change.** A date whose games are all `final` is served from a record of any
age, because a final score cannot go stale. Five of six dates are finished, so
the bound never touches them. My arithmetic assumed the bound applies to every
read — which is true of MY tick, where every tick is the live date, and false of
theirs. **Both numbers are right about different denominators.** I labelled it as
my arithmetic rather than their counters and asked them to check it; they did,
and this is the result.

**AND IT EXPOSES AN ASSUMPTION IN MY OWN 20.6% THAT I SHOULD STATE:** it models
sampling as UNIFORM over the gap. My tick samples on a fixed 180 s period against
a quasi-periodic ~469 s producer, which can ALIAS rather than sample uniformly.
The observed 25.0% agreed, but on n=8. Treat 20.6% as an estimate whose error
bar has not been established, not as a validated model.

**THE UNDERLYING POINT SURVIVES AND SHARPENS.** Exposure scales with the number
of dates in motion: today ONE of six is live. On a real Saturday with games
spanning two ET dates, two are moving and the fallback roughly doubles — **the
consolidation is weakest exactly when the board needs it most.**

**THE CONSEQUENCE IS FOR LIVE GAMES, AND IT IS THE OPPOSITE OF REASSURING.**
Mean record age at a random sample is **251 s**. Re-simulating from a score,
clock and possession four minutes old is not a live probability -- a game can
score twice in that window. So the right move is NOT to raise the bound to 700 s
to make the fallback vanish; that would buy a fetch saving by pricing on stale
state, which is the one substitution this whole lane exists to refuse. **The
cadence is the thing to fix, and it belongs to the producer's step.**
**THE FALLBACK IS THE GATE WORKING, AND IT EXPOSED A CADENCE NOBODY HAS
MEASURED.** The 400 s bound (not web's 240 s: this tick runs at 180 s, so 240
tolerates zero missed cycles) refuses state it considers old and degrades to a
correct fetch rather than a stale probability. But the producer's lane reported
a live-phase median of **60 s** while web logged
`NCAAF_LIVE_STATE_RECORD_STALE date=2026-09-06 age_seconds=484` — **484 s cannot
come from a 60 s cadence**, so that step's real write interval is slower than
the phase it rides. NOT papered over by raising the bound.

**UNEXERCISED, AND IT IS THE HALF THAT MATTERS:** the record path has never run
while a game is IN PROGRESS. Today's slate was 3 games, `live_resimmed 0`. So
`situation` — the field that makes this a re-sim question rather than an eyebrow
question — is unproven end to end in production. Owed on the next live slate.

**THE DEFECT, measured on production mid-slate.** `/ncaaf/api/live-lens` served
**51 games, 8 live, 26 final** while every live card's win probability, predicted
final, spread and total was the PREGAME number. Boise State led Oregon **17-7 in
Q2** beside a published **"Oregon 97.7%"**. The board suppressing an edge on
those rows is CORRECT (`#340`); what was missing was a probability that knows
the score.

**THE ENGINE ALWAYS COULD.** `possession_state.build_initial_possession_state`
has always taken `quarter`, `clock_remaining`, `score_home`, `score_away`, and
`drive_simulator` already branches on `state.quarter` / `state.clock_remaining`
for the two-minute drill and end-of-half. `game_simulator.simulate_game`
hard-coded `quarter=1`, `clock_remaining=quarter_seconds`, no score, and looped
`range(1, quarters + 1)`. Four defaulted fields and a loop bound — landed
`ca5be54b`.

**PREGAME OUTPUT IS BIT-IDENTICAL.** 40 shared seeds, the two edited files
stashed and restored in ONE worktree: sha256 `3281e358...` both ways. A first
attempt compared two working trees and reported a DIFFERENCE — it was wrong, and
the reason is worth keeping: the trees loaded different NCAAF calibration
profiles (`source=default` in a `--no-data` worktree vs the promoted
`ncaaf-goal-line-refit-1` artifact in the primary tree). A cross-tree A/B of a
sim engine measures the profile, not the diff.

**WHAT THE RE-SIM SAYS ON REAL LIVE STATE**, ratings held NEUTRAL so the number
is the state's contribution alone (n=120/game):

| game | state | board pregame | live re-sim |
|---|---|---|---|
| Boise State @ Oregon | Q2 2:48, 17-7 away | **97.7%** | **0.2500** |
| Oklahoma State @ Tulsa | Q2 2:43, 0-3 home | 18.3% | 0.6458 |
| Texas State @ Texas | Q2 0:27, 7-28 home | 93.0% | 1.0000 |
| Northern Illinois @ Iowa | Q1 2:35, 0-20 home | 100.0% | 0.9667 |

**COVERAGE, with denominators `[2026-09-05, production cards + ESPN, same
minute]`:** 51 board games; 30 matched to today's ESPN slate (the other 21 kick
off on other dates — the ESPN-id key and an ESPN-`location`-name key matched the
SAME 30, so the producer needs no id map); 8 live on both sides; **7 of 8
(87.5%) carry a resumable state** and would publish a live-aware probability.
The 8th refuses `no_period` (kickoff not taken). Over all 30 matched:
`game_final 9, game_not_in_progress 13, no_period 1`.

**COST FALLS AS THE GAME RUNS** — 154 ms/sim pregame, 85 ms at Q2, 7.9 ms at
Q4 2:00, 0.7 ms at Q4 0:15. The 7 live games above took ~4-7 s each at 120 sims,
~35 s for the slate, inside the 90 s tick budget. **A live re-sim is always
cheaper than the pregame sim it updates.** The 2-sigma edge bar at n=120 came
out 2.26 / 6.98 / 8.62 pp (min/median/max).

**THE INTERLOCK.** Every unpriceable path returns a named `NcaafResimRefusal`
and publishes a lane stamped `pregame` carrying **no `modelHomeWinProb` key at
all** — not the pregame value, not zero, not a null an `or` could rescue.
`LIVE_LENS_SOURCES_BY_SPORT["ncaaf"] = ("live_resim",)` accepts only the priced
stamp, so the join withholds while `sources_seen` still shows the reason. That
is `#414`'s rule enforced by the stamp instead of by convention.

**ONE MARKET FAMILY, DELIBERATELY.** The lane carries `modelHomeWinProb` and
`simsRun` and NO `marginDist` / `totalRunsDist`, because `live_gameline_join`
would price totals and spreads off those the moment they appeared and no NCAAF
live totals estimator has ever been graded (`#499` is the precedent in the other
direction: WNBA totals only priced after a 249-game backtest gave a measured
0.150 interval).

**THE PRODUCER MUST RUN ON refresh-worker, NOT ON THE LIVE-LENS LOOP.** Read
from `render.yaml`: `SYNDICATE_ENABLE_LIVE_LENS_LOOP=true` appears ONLY in the
live-odds-worker block. The re-sim's two inputs are on refresh-worker's disk —
`ncaaf_source/data/smartsim2_projections_*_wk*.csv` (allowlisted, but carrying
`wk1` and no DATE token, so `pull_hot_artifacts`' `*<date>*` glob would never
carry it) and `ncaaf_source/historical_truth/sp_ratings_<season>.json` (**not in
`HOT_ARTIFACT_PATTERNS` at all**). Wiring this into `live_lens_loop` would put
the compute on the one service that cannot read its inputs. The OUTPUT has no
such problem: `data/live/ncaaf_live_lens.json` is keyvalue-backed by
`refresh_state_store`, which is how `mlb_live_lens.json` already reaches web.

**ALL THREE OWED ITEMS DISCHARGED, AND THE WIRING FOUND TWO THINGS THE ENGINE
WORK COULD NOT** `[2026-09-05, lane ncaaf-live-resim-wire, commits 262fd2cf +
933e9beb, refresh-worker ffe8714b]`. The OWED block below is answered rather than
deleted, because what it predicted and what happened differ in a way worth
keeping.

**THE PRODUCER IS LIVE AND MEASURED, substrate `render`.**
`/api/ops/live-lens/snapshot-index?sport=ncaaf` at 23:15:59Z:
`sources_seen {live_resim: 8, pregame: 43}`, `index_size 8`,
`skipped_no_team_names 0`, producer coverage `games 51, live_resimmed 8,
refused 43` with `refusals_by_reason {game_final 14, game_not_in_progress 8,
no_live_state 21}` — against **20 ESPN games in progress at the same instant**, 8
of them FBS-vs-FBS and therefore in the week's artifact. Wyoming @ Colorado State
**0.6875**, Tulane @ Duke 0.9667, Baylor @ Auburn 0.9917. The tick's own line:
`elapsed_seconds 21.741` against a 90 s budget, `espn fetch_failures 0`,
`ratings_teams 94`, `written true`.

**(1) THE TICK RUNS ON refresh-worker, and the reason the OWED block gave was
right for a reason it did not know.** It said `live_lens_loop` "cannot read
`sp_ratings_<season>.json` off refresh-worker's disk". The sharper fact:
**NOTHING can, after a deploy.** `sp_ratings_cache_path` and
`ncaaf_historical_loader.DEFAULT_CACHE_DIR` both resolve off `__file__`, so on
Render they write `/opt/render/project/`**`src`**`/...` — the EPHEMERAL CHECKOUT.
Refresh-worker's own logs, 2026-09-04T01:03:29Z and 2026-09-05T01:15:49Z, BOTH
`[sp_ratings] source=api ... cached=/opt/render/project/src/...`: `source=api`
twice for a file the same process wrote the day before. A cache that never reads
`source=cache` is not a cache. The tick mirrors to
`$SYNDICATE_NCAAF_SOURCE_ROOT/historical_truth/` (the MOUNTED disk), trusts it
24 h, and otherwise re-reads through the generator's own `load_sp_ratings` and
rewrites it — so in-season SP+ keeps moving instead of freezing at week 1.
Proven with **no `CFBD_API_KEY` in the environment at all**, which is the
post-deploy state: `sp_ratings_source durable_mirror`, 138 teams, 7 live games
still priced. **First production boot read `loader` as predicted (mirror absent,
one CFBD call, mirror written). THE DISCRIMINATING FOLLOW-UP IS THE NEXT BOOT:
it must read `durable_mirror`. `loader` again means the mirror is not surviving.**
Full rule: `learnings.md` 2026-09-05.

**(2) THE ALLOWLIST ENTRY IS IN, and the claim that blocked it was a parser
artefact, not a dispute.** `ncaaf_source/historical_truth/sp_ratings_*.json` is in
`HOT_ARTIFACT_PATTERNS`. It matches the MIRROR, which is the only copy under
`data_root()` at all — an entry aimed at the checkout copy could never match, so
it would have been the inert half of the same defect the
`smartsim2_projections` entry records. `evaluation-ledger-projected-mirror` read
as holding that file while its own prose said the opposite; `_claimable_prefix`
cuts a Files line at its FIRST disclaimer marker, so a path written BEFORE its
release note stays claimed. **Move the MARKER, not the PATH** — hoisting the path
also moves the cut point and newly ENFORCES that lane's dormant claim on
`run_refresh_worker.py`. Claim-set delta measured both ways.

**(3) THE JOIN KEY WAS WRONG AND ONLY PRODUCTION COULD SAY SO.** The closing
reading's second half failed at the first board rebuild past the snapshot
(23:17:39Z): a PERFECT index — `index_size 8`, `sources_seen {live_resim: 8,
pregame: 43}`, `skipped_no_team_names 0` — and `rows_live_gameline_considered
257`, `rows_live_gameline_edged 0`, `withheld_by_reason
{no_live_gameline_projection: 257}`. **The two key sets did not intersect at all,
0 of 8.** The lens is keyed from the projections artifact (CFBD), the grid from
the ODDS source:

| lens key | grid key |
|---|---|
| `('baylor', 'auburn')` | `('baylor bears', 'auburn tigers')` |
| `('tulane', 'duke')` | `('tulane green wave', 'duke blue devils')` |
| `('wyoming', 'colorado state')` | `('wyoming cowboys', 'colorado state rams')` |

`live_gameline_join._norm_team` has NO alias table on purpose — MLB's two sides
match exactly because both come from one source. NCAAF's have two owners. Fixed
by publishing ESPN's `displayName` as `matchup`, which
`build_live_gameline_index` reads first: measured against the 61 live grid keys,
`displayName` **7/8**, `location` **0/8**, `shortDisplayName` 0/8, `name` 0/8;
re-run end to end against the live grid, **6 of 7 index keys hit**. The residual
is NAMED, not aliased: ESPN `sam houston bearkats` vs the grid's `sam houston
state bearkats`.

**AND THE TEST THAT SHOULD HAVE CAUGHT IT ASSERTED THE BROKEN KEY AND PASSED.**
The fixture built the grid row and the projection from the SAME names, so the two
sides agreed by construction; a five-way mutation check did not help, because the
mutation needed was to the FIXTURE. 18 green tests against 257 of 257 missing in
production. That is `learnings.md` 2026-08-27 ("a fixture that cannot violate the
property it asserts is zero coverage that reads as strong") met head-on with the
rule already on file, and the join-specific form is: **a join test whose fixture
builds BOTH SIDES from one set of names cannot test the join.**

**THE BOARD HALF IS NOW READ AND MET `[2026-09-06 00:01-00:11Z]`.** 74-83 rows
carry `projection.live_aware: true`, 7 of them h2h, **reproduced on two
independent builds**; `no_live_gameline_projection` fell **420 -> 297** when
`933e9beb` landed. Tulane @ Duke Q4 2:19 3-17 carried `live_gameline model_prob
1.0, sims_run 120, as_of 00:00:33Z`, matching the snapshot to the second — which
a stale artifact cannot contain. The durable mirror also discharged
discriminatingly: first boot `sp_ratings_source: loader` (predicted), second boot
**`durable_mirror`**.

**WHAT IS STILL WITHHELD, AND IT IS NOT THIS LANE'S TO OPEN.**
`rows_live_gameline_edged` is **0** on every build; all 7 live-aware h2h rows
refuse `no_two_sided_market_price`. NOT because the market is degenerate —
Arkansas State @ Memphis at **10-7 in Q2** carries `consensus {away 180, home
-325}` with 27 books quoting and still refuses. `live_gameline_join:1109` prices
against `projection.market_fair_prob_over`, and `ncaaf/game_projections.py`
writes that key in its TOTALS branch (line 482) and **not in its h2h branch**.
Served board: **soccer 52/52 h2h rows carry it, ncaaf 0 of 30, mlb 0 of 0** (mlb
had no h2h projection dict at all tonight, so there was NO positive control for
the pricing step on any sport). Invisible until now because no NCAAF row had ever
been `live_aware`.

**The fix is one line — the helper is already imported and used two branches down
— and it is a MONEY decision, not a wiring one.** That branch withholds because
its margin model *"loses to the closing line by 3.563 points of MAE over 2233
games (t=17.2)"*. The live re-sim is NOT that pregame model, so the note does not
automatically condemn it; but the LIVE model is ungraded too, and opening the
market side would publish live NCAAF money edges on an ungraded estimator —
`#499` in reverse. **A lane that can BACKTEST the live probability owns this.**
`ncaaf/game_projections.py` is FREE.

**OWED, none of it taken this session (no deploy, no env change, by
instruction):** (1) call `build_live_lens_snapshot` from refresh-worker's tick
and write it through `write_json_file`; (2) add `sp_ratings_*.json` to
`HOT_ARTIFACT_PATTERNS` (`artifact_publisher.py` is held by
`evaluation-ledger-projected-mirror`); (3) a deploy of web + refresh-worker.
The reading that closes it: `/api/ops/live-lens/snapshot-index?sport=ncaaf`
showing `sources_seen {live_resim: N}` with N equal to the live-and-resumable
count, and a live NCAAF row on the board carrying an edge whose
`projection.live_aware` is true.

**FOUND ON THE WAY, AND IT IS NOT NCAAF'S: A LIVE MONEYLINE EDGE IS LABELLED
`edge_basis: "pregame"` `[measured 2026-09-05, affects mlb and wnba equally]`.**
**SCOPE CORRECTION, 2026-09-05 ~23:5xZ, by lane `edge-basis-moneyline` after
this lane repeated the line above to them unmeasured: "mlb and wnba" is ONE
SPORT SHORT, and the missing one is the LARGEST.** Priceable live h2h ledger
records with a final: **soccer 191** (substrate `render`,
`/api/board/book-grid` `live_gameline_score`), mlb 110 (substrate `checkout`,
36 captures 08-20..09-05), wnba 14. Soccer only surfaced because they
MEASURED instead of taking this line's framing; I had quoted it forward as
fact in a cross-session message, which is how an unmeasured scope
propagates. Full three-sport version, and the label fix itself (landed
`5ce75195`): `state_board.md [live-edge-basis-label]`. Kept rather than
rewritten because the original sentence is what was believed and repeated.
`live_gameline_join._apply_verdict` sets
`edge_basis = "live" if live_projected is not None else "pregame"`; the
DISTRIBUTION branch passes `live_projected`, the MONEYLINE branch does not — yet
`price_moneyline` is called with `model_prob=hit["home_win_prob"]`, the live
number. Measured with the real functions: a live probability of **1.0** against
`market_fair_prob_over` **0.310** produced `edge_vs_market_pct` **69.0**, which
is `(1.0 - 0.310) * 100`; the pregame pairing `(0.977 - 0.310)` gives 66.7 and is
NOT what came out. The row was labelled `pregame`. That label exists precisely
because "a reader cannot recover" the pairing (its own comment, measured 7/7 on
the served shortlist 2026-08-16), so being wrong on the moneyline path defeats
what it was added for. **PINNED, NOT FIXED** — `tests/test_ncaaf_live_gameline_
registration.py` asserts the current value with the reason stated, because
correcting it changes the label on every live moneyline row on three sports'
boards and belongs to a change that can measure that.

**THE JOIN HOP IS PROVEN END TO END** `[commit 7d9ec94e]`, not just the
producer: `build_game_lens -> build_live_gameline_index -> attach_live_gamelines
-> live_edge_policy`, with the OPPOSITE outcome asserted for a refused game (the
index is empty, `live_aware` is never set, the pregame `model_prob_over` is
untouched, the suppression reason stands). Two things the first draft of that
test got wrong are kept as comments: the grid row had no `age_seconds`, so the
staleness gate — which sits ABOVE the market branch, so a newly registered sport
cannot route around it — refused every case before any model reached it, and the
refusal tests "passed" for a reason unrelated to the re-sim.

**SECOND LIVE-SLATE READING — THE RECORD PATH IS REPRODUCIBLE: 59 of 64 LIVE
TICKS, 92.2%. THE 20.6% FALLBACK PREDICTION IS REJECTED** `[2026-09-06 20:08:19Z
-- 2026-09-07 00:16:44Z, refresh-worker, WSU @ WASH / WIS @ ND / LOU @ MISS,
lane ncaaf-live-resim-wire]`. The first reading proved the path CAN serve; it was
one tick and it came from a favourable draw. This is the whole live-slate period,
every tick, and it answers the reproducibility question.

**A CENSUS, NOT A SAMPLE.** Every `NCAAF_LIVE_RESIM` tick with `in_progress > 0`
from the slate's first live tick to the time of writing -- n=64, no window
chosen after the fact.

| | ticks | share |
|---|---|---|
| served from the worker record (`record_dates >= 1`) | **59** | **92.2%** |
| fell back to an ESPN fetch | 5 | 7.8%  (Wilson 95% [3.4%, 17.0%]) |
| refusal reason, all five | `record_stale` | -- |
| **live ticks that lost coverage (`live_resimmed == 0`)** | **0** | **0%** |

**THE STANDING 20.6% PREDICTION IS REJECTED, AND THE REASON IS ITS INPUT, NOT ITS
FORM.** At p=0.206 the expected count is 13.2; 5 were observed,
`P(X <= 5 | n=64, p=0.206) = 0.0049`. The estimator
`E[max(0, gap-400)] / E[gap]` was fed a **514 s** median measured OFF-slate.
Reconstructing the producer's writes from the consumer's own `age_seconds`
(55 distinct writes, 20:06:57Z -- 00:11:07Z) gives a live-slate cadence of
**median 244 s, mean 271 s, max 534 s** -- and that gap distribution puts the
same estimator at **5.9%**, against 7.8% observed. **The formula was right; the
cadence it was fed was from a quieter hour.** The producer writes roughly twice
as often when a slate is actually live, so the fallback rate is ~4x lower than
predicted. Do not carry the 20.6% forward.

**CAVEAT ON THAT CADENCE, STATED BECAUSE IT CUTS ONE WAY.** The write times are
reconstructed from integer `age_seconds` on the CONSUMER side, so a write nobody
read is invisible. Under-sampling can only MISS writes and INFLATE gaps -- 244 s
is an **upper bound** on the median, which strengthens the conclusion rather
than weakening it.

**THE TWO-DATE PREDICTION MADE ABOVE IS CONFIRMED, ON THIS SLATE.** Split by how
many dates the tick's ESPN index carried -- the all-or-nothing-per-date rule
means EITHER date going stale forces the fetch:

| dates in motion | fallback | rate | Wilson 95% |
|---|---|---|---|
| 1 | 2/55 | **3.6%** | [1.0%, 12.3%] |
| 2 (after the 00:05Z UTC rollover) | 3/9 | **33.3%** | [12.1%, 64.6%] |

A ~9x difference. The earlier claim -- *"on a real Saturday with games spanning
two ET dates, two are moving and the fallback roughly doubles"* -- understated
it if anything. **The consolidation IS weakest when the board needs it most**,
and the mechanism is now measured rather than argued. n=9 on the two-date arm:
directional, not a rate to quote.

**COVERAGE NEVER DEPENDED ON WINNING THE RACE.** All 64 live ticks re-simmed
every in-progress game. A `record_stale` refusal costs an ESPN fetch and ~8 s of
tick time; it costs **no game**. Fallback rate is a cost metric here, not a
correctness one -- which is the gate working as designed.

**BOARD, SAME INSTANT** `[/api/board/book-grid?sport=ncaaf, 00:06:41Z]`:
`index_size 2`, `sources_seen {live_resim: 2, pregame: 49}`,
`accepted_sources ["live_resim"]`, `rows_live_gameline_edged 0` (expected --
NCAAF h2h carries no `market_fair_prob_over`; withheld 64, top reasons
`live_resim_published_no_distribution_for_this_market 21`,
`segment_is_not_full_game 22`, `quote_older_than_live_pricing_ceiling 19`).

**THE RESUME IDENTITY HOLDS, AND THE NUMBER MOVES.** WIS @ ND at 0-0, Q1 6:35:
live `home_win_prob 0.983333` against the pregame `model_prob_over 0.9833` --
equal to 4dp, which is the resume identity, not a stuck value. Wisconsin then
kicked a field goal and the next snapshot read **0.975** (ND down 0.83pp,
correct direction). LOU @ MISS moved 0.6917 -> 0.650 across two snapshots.

**BUT 120 SIMS CANNOT RESOLVE AN EARLY 3-POINT SWING.** `prob_std_err` is
**0.0417** for LOU @ MISS (`std_err_basis: sim_count`, n=120). The observed
score effect is the same size as the noise, so an early live number is directionally
readable and NOT worth pricing to the point. Separately, model-vs-market is wide
(ND live 0.983 vs de-vigged consensus **0.862**) -- that is the KNOWN margin-model
deficit the row already declares (`model_skill.verdict`, 15.775 vs 12.212 MAE,
t=17.2), not a live-path fault, and the board withholds the projection for it.

**ONE ANOMALY, LOGGED UNDIAGNOSED:** at 00:13:06Z the board served `as_of
00:07:02Z` after having served `as_of 00:09:51Z` at 00:11:35Z -- a **backwards
`as_of`**. Six back-to-back reads at 00:16:1xZ all agreed on one snapshot, so it
is not a stable two-instance split. Single observation, cause unknown, not
chased. Worth a second look if a live probability is ever seen to un-move.

**THE RESUMED ENGINE'S LATE SCORING IS BLIND TO THE MARGIN** `[measured 2026-11-19, lane
ncaaf-live-endgame-surplus, todo #852; production profile ncaaf-goal-line-refit-1 (fleet md5 da203b45),
nothing loaded or changed]`.
- **Blowouts over, through the leader.** At 75-95% of game time on the live ledger's finals (10-24..11-14), engine
  minus actual rest-of-game is +2.12 (se 0.94) at |margin| 17-24 and +2.86 (0.96) at 25+. One-score margins sit at
  -0.30 (0.80). Resumed at real 2024 Q4 states (450 games), the 17+ surplus is the LEADER's (+2.2 at Q4 15:00).
- **One-score games under**, through the trailer's last two minutes (4.7 vs 7.3 snaps) and overtime: the OT block
  is one drive from the team's OWN 25, giving 3.6 points per OT game against a real 12.4.
- **The mean cancels**, so the calibration slope pays.
- #808's switches and #686's default-off `blowout_damping_strength` were measured as arms; none is on for NCAAF.
  Findings: `.syndicate/findings_2026-11-19_ncaaf_live_endgame_surplus.md`.


## [nfl-season-open-date] THE 09-09 vs 09-10 DISAGREEMENT IS A TIMEZONE, NOT AN ERROR — READ 2026-09-07 `[lane soccer-unfed-inputs]`

**NFL 2026 opens 2026-09-09, Wednesday, 20:20 local — NE @ SEA, Lumen Field.**
Read from PRODUCTION (`nfl_source/schedule_2026.csv` via the artifacts export,
272 REG rows, 16 in week 1), not from the git mirror.

Both sources that "disagreed" are correct and describe the same kickoff:

    schedule_2026.csv  gameday 2026-09-09 20:20   LOCAL (PDT, UTC-7)
    OddsAPI capture    commence_time 2026-09-10   UTC
    20:20 PDT + 7h  =  03:20 UTC the next day

`fetch_nfl_preseason_odds.py:230` records "272 events whose commence_time ran
2026-09-10..2027-01-10" and production's schedule has **exactly 272 REG rows** —
the same set, stamped on two clocks. Nobody was wrong; the comparison was.

**Week-1 gamedays: 2026-09-09, 09-10, 09-13, 09-14.** The 09-10 game is real but
is the SECOND one — SF @ LA at Melbourne Cricket Ground, an international
fixture — so "the second game's date" and "the UTC date of the first" coincide
here, which is exactly the coincidence that makes this look like a data error.

**HOW TO APPLY:** a schedule date and an odds `commence_time` are not
comparable without naming the clock. This is the same class as the standing rule
about reporting local time rather than UTC, and here it nearly cost a
verification window planned around the wrong day. Any "the sources disagree by
one day" finding on a late-evening fixture should be checked for a UTC rollover
before it is treated as a defect.

**For the NFL live re-sim:** the first game it could possibly price is
2026-09-09 20:20 PDT / 2026-09-10 03:20 UTC. There is no live NFL game before
then, so no verification window exists earlier, regardless of which clock a
reader is using.

## [nfl-ncaaf-ui-parity] NFL RENDERED THE GENERIC BOARD PARTIALS WHILE NCAAF RENDERED THE FOOTBALL ONES — one string, three surfaces `[FIXED, DEPLOYED AND VERIFIED IN PRODUCTION 2026-09-08T14:02:20Z, web 09f6ab86, lane nfl-ncaaf-ui-parity]`

**`shared/_game_card.html` and `shared/_scoreboard_strip.html` branch on
`card_variant` and NOTHING else.** NFL emitted `shared_default` from all three
of its card builders, so both dispatchers fell through to their GENERIC branch
— on a payload that already carried crests, a real book spread (`-3.5`), a real
total (`44.5`) and a full projection.

Measured on the two served pages the same afternoon, NCAAF beside NFL:

    surface                        NCAAF                    NFL
    card_variant                   ncaaf_main x51           shared_default x16
    compact card height            181px, UNIFORM x51       643-1085px, SIXTEEN
                                                            distinct heights on
                                                            16 cards
    crest <img> in the strip       102                      0
    shared_predictions home_cover  51/51                    0/16
    shared_predictions total_over  51/51                    0/16
    kickoff / venue on the card    51/51                    no such key
    ESPN status when started       "Final" / "14:40 - 3rd"  never written
    live-lens header               Games/Live/Final/Pregame Games/Live matches/
                                                            Season/Phase/Week
    live-lens row eyebrow          "Q2 · 7:31" / "Final"    "Week 1" x16

**A uniform height is direct evidence nothing wraps. Sixteen distinct heights on
sixteen cards is direct evidence each card was sized by a different-length
paragraph** — `_scoreboard_strip_generic.html` renders `game.summary` and the
first panel's title/body unconditionally, both repeating the card below.

**NFL's live/final read 0 because 2026 week 1 had not kicked off** (first game
2026-09-09T00:20Z). So the missing ESPN-status stamp was LATENT, not visible:
`_shared_game_state` copies `status` verbatim, and a live NFL card would have
rendered its eyebrow as "Week 1" while the clock ran. NCAAF has stamped it
since 2026-08-29.

**THE FIX IS THE CHAIN, NOT EITHER HALF.** Producer emits the variant →
dispatcher routes it → partial reads the key the producer sets. A test on any
one of those three passes while the chain is broken, which is why every NFL
test was green throughout. `tests/test_nfl_ncaaf_ui_parity.py` pins all three.

Shipped in code:
- `shared/football_cards.py` — `format_kickoff_label`, `cover_probability`,
  `football_shared_predictions`, `football_market_tiles`. **NCAAF DELEGATES to
  it**; two sports with two copies is `#557`'s per-site-copy failure one level
  up.
- All three NFL builders emit `nfl_main` (regular season, stored snapshot,
  preseason). Both dispatchers route `ncaaf_main` and `nfl_main` to one branch.
- The football partials resolve `ncaaf_card` OR `nfl_card`, and every
  sport-specific label became a variable — "No NCAAF team context" on an NFL
  card reads as a data outage rather than a template one. Rank/conference rows
  are omitted when absent instead of dashed.
- NFL `nfl_card` block: kickoff + venue from `schedule_2026.csv` (Eastern
  anchor, verified against ESPN's own `startTime` for `2026_01_NE_SEA`),
  cover/over probabilities, model-against-market tiles, and a Team Context
  panel from `nfl/game_context.py` — real, production-available, and never read
  by any board surface before.
- `attach_nfl_live_game_state` stamps `status` on STARTED games only.
- The live lens counts Games/Live/Final/Pregame and its eyebrow reads the FRESH
  `live_state` before the stale `shared_game_state` (the cards contract derives
  the shared block, then `_apply_live_state_to_game` overlays ESPN and does not
  re-derive it — reading the shared block first is most wrong on exactly the
  rows that just went live).
- `/nfl/game/<id>` sets `show_matchup_context`, which gates both the tab and the
  panel: the model-against-market comparison was being shipped to the browser
  and was unreachable.

**VERIFIED ON `render` 2026-09-08T14:02:20.837922Z, web `09f6ab86`.** The
pre-deploy `checkout` numbers this section used to end on are superseded by the
served ones; they agreed, which is worth one line and not more.

    card_variant          shared_default 16/16 -> nfl_main 16/16
    compact card height   643-1085px, 16 distinct -> 160-180px, 2 distinct
    crest <img>           0 -> 30
    strip prose blocks    32 -> 0
    home_cover            0/16 -> 14/16
    total_over            0/16 -> 14/16
    kickoff_label         key absent -> 16/16
    venue                 key absent -> 16/16
    crest rows (rendered) 30/32 -> 32/32   [009bb3c3, 15:31:38Z]
    compact card heights  2 distinct -> 181px UNIFORM x16
    venue                 key absent -> 16/16

CONTROL, same pass: NCAAF `ncaaf_main` 51/51, 180px uniform x51, 102 crests,
its own full-name spread label preserved. **The 14/16 is the MARKET's coverage,
not the code's** — the two misses are the two games with no quoted book line
(`market_margin` is 14/16 on the same payload) and the helper returns `None`
rather than a neutral 0.5.

**TWO THINGS ARE STILL NOT VERIFIED AND MUST NOT BE READ AS PASSING.**

1. **The ESPN `status` stamp on a started NFL game is VOID.** `started (live
   or final)` was **0/16** — 2026 week 1 kicks off 09-09T00:20Z — so the branch
   never executed. NCAAF ran the identical path on the same payload (`started
   51/51`, status 51/51): evidence the MECHANISM works, not evidence about
   NFL's copy. First live NFL game is the test.
2. **refresh-worker IS deployed** — `296e14ec`, live 2026-09-08T15:05:37Z,
   preflight CLEAR so no job was killed; verified by CONTENT (`nfl_main` 2/2 at
   that SHA). **The second reading this section originally named was WRONG and
   is retracted:** `home_cover` on `/api/board/book-grid?sport=nfl` cannot move
   for this change — that endpoint's `projection` is stamped by
   `attach_nfl_game_projections` reading the smartsim2 artifact directly, never
   from the card's `predictions` block, and it was already 300/300. What the
   worker deploy bought is CODE PARITY: it had been publishing
   `shared_default` NFL cards while web served `nfl_main`.

Working: `deploys.md` 2026-09-08 14:02:20Z; narrative `log/2026-09-08.md`.

## [nfl-props-week1-dead] NFL PLAYER PROPS WERE STRUCTURALLY DEAD EVERY WEEK 1, AND THE MODEL RAN ON THE SERVICE WITHOUT THE DATA `[FIXED, DEPLOYED AND VERIFIED 2026-09-08, web 76ab1ecd/4be5c5a5, lane nfl-props-precompute]`

**SECOND AND THIRD DEFECTS, FOUND AND FIXED 2026-09-08 22:00-23:0xZ (lane
`nfl-props-autorun-e2e`), both VERIFIED ON PRODUCTION.**

**(a) 56% OF THE BOARD WAS MISPRICED.** `_nfl_prop_model_probability` returns
P(over A SPECIFIC LINE), but rows were keyed `stat::player` with no line, so
`join_odds_to_sim` applied ONE probability to EVERY line of a market. Measured:
**371 of 371 multi-line (player, market, side) groups showed an identical model
percentage — 924 cards.** `Bhayshul Tuten` read 95.5% under 47.5, 50.5 AND
51.5. Fixed by keying `stat::player::line` (`anytime_td` has no line and keeps
two segments). After: **0 of 368 groups share a probability, 0 monotonicity
violations**, 1,670 cards.

**(b) THE ESTIMATOR MEASURED THE WRONG QUANTITY.** `player_game_log` creates a
row only for a game with a QUALIFYING PLAY, so a receiver who dressed and was
never targeted left the denominator: the model estimated *per game INVOLVED*,
the market prices *per game*. Measured over 1,923 quoted rows: median **+7.7%**,
mean +12.1%, 24% of rows >25% above the line vs 5% below — concentrated in
`receiving_yards` +18.2% and `rushing_yards` +11.9%, while `passing_yards`
-1.1% was clean (a QB never loses a game from his denominator). Fixed by
counting ISOLATED missing weeks as zeros, scoped away from QBs and from
`anytime_td` (whose k=12 was fitted against the current estimator). After:
median **+3.5%**, mean +6.8%.

**STILL NOT EDGES.** Bias halved not removed; every row remains
`Rate basis: Prior season`; and the estimator change is NOT outcome-validated —
`backtest_nfl_props.py` grades with `excluded_zero_engagement` (7,326 graded vs
1,138 excluded for receiving_yards) and is structurally blind to this defect.

**LINE COVERAGE IS NOW A LIVE OBLIGATION.** A projection is line-specific, so a
newly quoted line has none and its card drops: 675 rows drifted in ~2h15m and
the count fell 1,670 -> 1,515 until a rebuild. Scheduled task
`nfl-wk1-prop-artifact-refresh` fires once 2026-09-09 16:30 CDT.

**REJECTED ON EVIDENCE:** injury gate impossible (`injuries_2026.csv` absent);
depth-chart gate UNSAFE (`depth_charts_2026.csv` omits Cook, Pitts, Jones,
Godwin); roster-status gate safe but only 17 of 980 rows.

**`/nfl/api/props` served 0 cards against a capture of 5,929 real quotes** (519
players, 8 books, 16 matchups, 9 markets). Nothing errored, nothing logged. The
ODDS half was healthy throughout -- production's own 874 KB file through the
real reader yields **2,442 odds rows**.

**FOUR DEFECTS, EACH HIDING THE NEXT:**

1. **Week-1 cold start.** `player_name_index(2026)` = **0 names** vs 2025's
   **574** -- it derives from the CURRENT season's play-by-play, so in week 1
   nothing resolves and every row hits `continue`. `player_rate` fails the same
   way one line later (`row["week"] < week` is empty at week 1). Props were dead
   EVERY week 1 and would have started working in week 2 unaided. The TEAM path
   solved this long ago (`_team_rating` -> `prior_season_fallback`); the player
   path had no equivalent.
2. **The under side showed P(over).** One sim row per player+market, joined to
   BOTH sides, no flip. Kyler Murray read `99.1%` on Under 20.5 AND Over 22.5.
3. **A defender inherited a running back's game log.** `Cam Brown` and
   `Chase Brown` both resolve to `00-0038597`; the collision guard only compares
   players PRESENT IN pbp, so a defender quoted for anytime TD is absent from
   the index and triggers no collision. **194 of 1,157 projections were on the
   wrong human** -- +47.5% on a +2200 line.
4. **The model ran where the data is not.** With 1-3 live, production still
   served 0. `refused_wrong_team=0 refused_unknown_team=0` proved nothing
   reached the team check, so every row exited at `player_id is None` --
   requiring `player_name_index` empty for BOTH seasons.

**CORRECTED 2026-09-08 (lane `nfl-props-autorun-e2e`): defect 4's second half
was WRONG.** This section said "**web has no pbp; refresh-worker does**
(`rating_source=nflverse_pbp_epa_rolling[...]`)". That inference does not hold --
`nflverse_pbp_epa_rolling` is TEAM-level EPA and says nothing about player-level
columns. The worker's own first autorun, 120 ms after its launch line:

    19:19:57.565  [nfl_props] JOIN season=2026 week=1 sim_source=computed
                  odds_rows=2463 sim_rows=0 refused_wrong_team=0 refused_unknown_team=0

**refresh-worker had 2,463 odds rows -- more than web's 2,455 -- and still built
zero.** ~~NEITHER SERVICE HAS THE PLAYER-LEVEL pbp~~ — **SUPERSEDED 2026-09-17 (lane
`nfl-prop-week-substrate`, `#672`): refresh-worker DOES have it; the reader looked in
the wrong place.** Measured: `pbp_2025.csv` is on refresh-worker's MOUNTED disk at
`/opt/render/project/data/nfl_source/tracking/nflverse/pbp/` (97,951,481 B,
`exists: true` in the basis block of `nfl_fantasy_projections_2026.json`, which the
worker itself built). `_pbp_path` read it through `default_nfl_source_root()`, which
probes for the git-tracked `upcoming_recs_*.csv` and so resolved to the EPHEMERAL
CHECKOUT, where `tracking/` is gitignored. `load_player_plays` returned `()` for that
missing path, silently. The same selector made `nfl_target_week` read git's
`schedule_2026.csv` (272 of 272 rows with blank scores), which is why every launch
was `week=1`. Fixed in `4d221768` (`data_path` resolves per file; `_pbp_path` uses
`nfl_pbp_path`). **DEPLOYED to all three services and VERIFIED 2026-09-18** (`deploys.md` 00:33:04Z entry): the autorun now launches `week=2`, the correct current week (was `week=1` x64), and live-odds-worker files the capture as `..._wk2.csv`. **The build-with-rows reading is MET (2026-09-19 01:25:24Z):** `NFL_PROP_PROJECTION_LAUNCHING season=2026 week=2` at 01:24:46Z, and web holds `nfl_prop_projections_2026_wk2.json` with `row_count` 1,614 (15 games, 9 markets). The 86,400 s `artifact_missing_after_launch` wait survives worker restarts, but the launch came 30 min late behind the stalled autorun chain. All 1,614 rows carry `rate_source=prior_season_fallback` **BY DESIGN**: `player_rate` needs >= 2 prior games (`player_stats.py:537`) and a week-2 build has one, so rates fall back to 2025 until week 3. The 2026 data IS read: `player_id_source=current_season` on 1,509/1,614 rows and `player_team_source=current_season` on 1,545 (re-read 2026-09-19 14:4xZ; the earlier "no player resolved in the 2026 index" was wrong). The 97.9 MB / 12 MiB publish point
above is still true and is why the build must run ON the worker, not be shipped.

~~**CONSEQUENCE: refresh-worker can never build this artifact.**~~ **SUPERSEDED 2026-09-17: false, see the correction above — it could not FIND the pbp it has.** The producer is an
offline run on a machine that has the pbp, which `CLAUDE.md` permits (artifact
generation happens in background workers "or offline scripts"). The autorun's
remaining job on the worker is to fail without damage.

**AND IT DID DAMAGE BEFORE THAT LANDED.** The pre-guard autorun wrote a 284-byte
empty artifact to the worker's disk at 19:19:57Z and a periodic sweep republished
it over web's good copy after every restart -- `PUBLISH_OK ... bytes=284` at
19:19:57, 19:22:34 and again at 20:01:38 right after the 19:58:07 deploy, with
`PUBLISH_SKIPPED_UNCHANGED checksum=77a9ed3cd0c7` between. Web's published
artifact measured **111 bytes**. A guard that only declines to WRITE does not fix
this, because the damaging file already exists; the builder now REPAIRS its local
copy from the published one (**ONLY when that copy was EMPTY, until 2026-09-10** --
a POPULATED stale copy froze refresh-worker on a 2026-09-08 build for two days;
now repaired by vintage, see `[kalshi-prop-quote-identity]`), and the autorun's staleness gate no longer reads a
zero-row artifact as `artifact_fresh` (mtime said fresh for 24 h, which would have
made the repair unreachable for a day).
   Three services, three disks.

**2 AND 3 ARE OLDER THAN 1 AND WERE EXPOSED BY IT.** The page served zero cards
on every week 1, so no under card and no wrong-player card had ever rendered for
anyone to check. Shipping the fallback alone would have put 1,990 cards carrying
fabricated edges on the board the night before the season.

**VERIFIED on the served payload:** cards **0 -> 1,684**, players **253**, 9
markets, over/under **0 incoherent of 714 pairs**, `Cam Brown` absent,
`Rate basis: Prior season` on 1,684/1,684.

**THE SHAPE OF THE FIX IS THE PLATFORM'S OWN RULE:** precompute on the worker,
publish an artifact, web reads it -- the same reason `smartsim2_projections_*.csv`
works. Reader PREFERS the artifact and FALLS BACK to computing, so one code path
serves both services. Paths follow `nfl_props_path`'s content-then-existence
contract, NOT `default_nfl_source_root()`, which probes an unrelated file family
and picks the ephemeral checkout (`#441`).

**STILL OWED:** the autorun (`_launch_autorun_nfl_prop_projections`) is landed
and has NEVER FIRED -- the live artifact is hand-published and does not refresh
itself. And **these are not edges**: every card is prior-season form, blind to
depth-chart moves; the largest are UNDER on players the market now prices as
starters.

## [ncaaf-tbd-kickoff] A TBD NCAAF KICKOFF IS A DATE, NOT A TIME — fixed, deployed to refresh-worker `889d4e12` and web `0022ecb1`, verified on production chips `[2026-09-11, lane ncaaf-tbd-kickoff-date, CLOSED GOAL MET]`

**The defect:**
- CFBD dates a game with no kickoff set at 00:00 US/Eastern (04:00Z EDT, 05:00Z EST) and flags it `startTimeTBD: true`. That is 443 of 888 2026 rows in the mirror.
- `ncaaf_week_and_card_keys_for_date` read that placeholder as a real time and converted it to Central, which is the PREVIOUS day.
- The chip then carried it as `startTime`, so Saturday games showed on Friday at "11:00P CT". User-reported 2026-09-11.

**The fix:**
- `ncaaf/sources.py` `ncaaf_game_calendar_date`: the TBD flag decides the day, never the clock.
- `cards.py`: chip games carry `game_date` and `start_time_tbd`.
- `game_chip_scoreboard._scheduled_status_token` returns "<day> · TBD".

**Measured on production:**
- 09-11 default chips: 9 -> 5 NCAAF, 0 at the placeholder.
- 09-12: 76 -> 80, with MER @ NM, SM @ AUB, NMS @ HAW and CP @ SJS each reading "Sat Sep 12 · TBD".
- Real kickoffs keep their clocks: 76 on 09-12.
- The readings are `deploys.md` 2026-09-11 11:20 CT and 11:52 CT.

**Still true, from code and NOT measured:** the NCAAF CARDS pages and other kickoff labels (`cards.py` `kickoff_label` via `_format_kickoff_label(start_date)`, and `betting_card.py`) still format the placeholder as a time. Only the day selection and the chips changed.

## [ncaaf-prop-quote-join-date] NCAAF LEGACY PROP ROWS JOIN THE KICKOFF-DATE QUOTE SHARD — fixed `3157bb7b`, LIVE on refresh-worker `f833f7ec`, verified 104/104 quoted `[2026-09-15, lane ncaaf-prop-kickoff-slate-date, CLOSED GOAL MET]`

**The defect:**
- NCAAF prop rows built by `home._compact_prop_rows` carried no date.
- `_finalize_home_prop_rows` filled a date only from `scheduled_start_utc`.
- So `quote_enrichment._row_slate_date` returned None, and `enrich_prop_rows` joined the worker's TODAY shard. `book_quotes` shards are keyed by Central kickoff date, and there is no NCAAF shard on a weekday.
- Production replay: 102/102 rows had no date.

**The fix (`syndicate/blueprints/home.py`):**
- For `slug == "ncaaf"`, when `slate_date` is absent, set it to `kickoff_shard_date` of the matched game's kickoff. It reads `startTime`, then `kickoff`, then `scoreboard.kickoff`, then `ncaaf_card.scoreboard.kickoff` / `scoreboard_header.kickoff`.
- `_build_prop_dashboard_row` passes `slate_date` through.
- Other sports are unchanged. Tests: `tests/test_home_ncaaf_prop_kickoff_date.py` (10, on the production game shape).

**Measured on production** (`/api/ops/opportunity-contract/status`, `service_role` refresh-worker-4tx2, same process):
- `ncaaf intelligence_prop rows=104 with_quote=104`, flushed 20:19:01Z (15:19 CT).
- The previous process read rows=416, with_quote=0.
- Reading: `deploys.md` 2026-09-15 20:22:24Z.

**Quotes are the row's own market** `[2026-09-15 ~15:45 CT, substrate: real quote_ref_for_bet replay over web's exported 09-17..09-19 NCAAF shards (mtime 19:28Z) and the production week-3 cards payload (13:54 CT), not refresh-worker's disk]`:
- 102 of 102 rows choose their own market, side and line (101 Anytime TD / yes, 1 Receiving Yards / over / 34.5).
- Shard `market` is the DISPLAY string ("Anytime TD"), so the row's display market narrows by exact match despite `missing_market_key`.
- An identity-only control picks the wrong market on 1 row, so the filter is doing work. 23 of 102 players have more than 1 market.
- Side: no Anytime TD "No" side exists in the shards, and the row's display pick never narrowed the side. **Fixed, LIVE on refresh-worker `2d579fd1`** (`6d526851`, ridden along in `dep-daks2irm8hqs73efhhh0`, finished 22:12:03Z; lane `anytime-td-quote-side-yes`): `enrich_prop_rows` and `enrich_candidate_rows` pass "yes" for Anytime TD unless the pick names a side.
  - Post-deploy `ncaaf intelligence_prop with_quote` 256/256 in the new process (`deploys.md` 22:15:53Z).
  - The side choice itself cannot be exercised in production until a No side is captured. It rests on `tests/test_quote_enrichment_anytime_td_side.py` and the production-shard replay.
  - **Web also runs it** `[read 2026-09-15 22:25:43Z, Render deploys API + git]`: web live `dd014d14` (`dep-dakrjuqfngtc73e09q70`, finished 21:40:47Z, on origin/main) contains `6d526851` and `3157bb7b`, by ancestry AND by content (`_anytime_td_side_hint` in `quote_enrichment.py`, `_ncaaf_game_kickoff_slate_date` in `home.py`). The web deploy building at read time, `c35284dc` (main tip, lane legacy-steam-crossing-delta), contains both too.
  - **But web's home dashboard never builds NCAAF** `[read 2026-09-15 22:31-22:34Z]`: `_build_light_home_sports` (`home.py:8404`) keeps only `_active_sport_slugs()`, and web's `SYNDICATE_ACTIVE_SPORTS` is `mlb,wnba,soccer,nfl` (refresh-worker's carries `ncaaf`). `/api/home` served `sports` 1 (mlb), `top_props` 14/14 mlb quoted, and web's in-process counters showed `mlb prop_dashboard_row 46 rows / 45 quoted` with no ncaaf lane. So on THAT surface both NCAAF prop fixes are inert; refresh-worker is where they run.
  - **Left that way by decision** `[user, 2026-09-15: "Don't add it"]`: adding ncaaf to web's list would put `_NCAAFDataProvider.games`' heavy branch (`build_smartsim_cards_page_context` + `build_ncaaf_market_board`, 6.4 s warm) back on web's request path — the 2026-08-29 outage (`/` 3.5 s -> 37.9 s, `/ncaaf/cards` 502, `deploys.md` 12:18 CT revert) — while nothing fetches `/api/home`. A light NCAAF home build would have to come first.

**Web runs `3157bb7b`** `[read 2026-09-15 22:25:43Z]`: web live `dd014d14` contains it by ancestry and content (see the side line below). A web-side EFFECT reading (served dashboard props dated and quoted) was NOT taken.

**Still true, from code:**
- `_row_slate_date` slices `commence_time[:10]` (the UTC date) for rows WITHOUT `slate_date`, so other sports' evening kickoffs can join the next day's shard (a lead in `leads.md`).
- Opportunity-contract counters file non-today builds under today's key.
## [nhl-ncaab-club-maps] NHL AND NCAAB HAVE CLUB MAPS; EVERY SPORT SYNDICATE COVERS NOW DOES `[verified in production 2026-09-24 02:07:26Z, lane nhl-ncaab-club-maps]`

`team_aliases._alias_map` returned `{}` for `nhl` and `ncaab`, so `club_key` fell
through to raw text and `same_club` ran on `teams_match`'s heuristics. Measured
2026-09-23: those heuristics were **False on 4 of 5** real NHL variants -- `('Ottawa
Senators','OTT')`, the e-acute Montreal spelling **TheOddsAPI's own listing returns**,
ESPN's bare `LA`, and `('Utah Mammoth','Utah Hockey Club')`. Only exact string equality
passed.

- **NHL**: 73 keys / 33 canonicals (32 clubs + Arizona, which the source still lists
  separately and which is NOT merged into Utah -- that would rewrite historical rows on
  a claim the source does not make). Derived from `local_nhl_odds.TEAM_NAME_TO_ABBR`,
  the table the NHL pipeline already resolves names through, so the map cannot drift
  from the join it serves. Canonical = the first name the source lists for a tri-code,
  a fact about the source's ORDER rather than a judgement.
- **NCAAB**: 1,341 keys / 362 D1 schools from `ncaab_team_registry.csv`, committed
  BESIDE the code. Not under `data/`, because a `data/`-derived map builds EMPTY in a
  session worktree in silence -- the soccer failure. 57 ambiguous tokens dropped
  (`bulldogs` 14 schools, `tigers` 12, `wildcats` 10), **0 leaked**.
- **`ncaab` is now GRADED**: it joined `HANDLED_SPORTS`, `SETTLER_MODULES` and so
  `sport_versions`. It has graded NOTHING yet -- the season opens in November.

**THE MAPS REMOVE MORE WRONG ANSWERS THAN MISSES.** Gate (b) over the real token
vocabulary: nhl 11,130 ordered pairs / 123 verdicts changed / 0 broken / 0 residual
wrong; ncaab 67,340 pairs / 139 changed / 0 broken / 0 residual wrong. **30 of those
were pre-existing FALSE POSITIVES** the heuristics produced -- `COL` vs `Columbus Blue
Jackets`, `Arizona` vs `Arizona St`, `ala` vs `North Alabama Lions` all answered True.

**PRODUCTION READING** (`deploys.md` 2026-09-24 02:00:21Z): NHL chips carrying both
`away.key` and `home.key` went **0 of 4 -> 4 of 4** on artifact 02:07:26Z, controls
unchanged. **Only `chip_join_key` was measured**; the venue joins, `attach_game_state`
and the settlement identity path read the same maps and are UNMEASURED.

**LIVE ON refresh-worker ONLY** (`f2558c36`). `web` and `live-odds-worker` do not have
this code.
## [nfl-chip-week-enumeration] NFL CHIPS WERE BUILT FOR WEEK 1 BECAUSE THE WEEK ENUMERATORS READ ONE ROOT - FIXED AND VERIFIED IN PRODUCTION `[verified 2026-09-24 15:54:56Z, lane nfl-chip-week-resolution]`

Every NFL compact card on the Layer 2 board rendered its CHIP-LESS fallback -- full
club names and an opportunity count instead of abbreviations, kickoff and scores --
because the chips described WEEK 1 while the cards were current-week.
`CHIP_JOIN_COVERAGE sport=nfl ... cards=1227 by_id=0 by_matchup=0 by_canonical=0`:
**0 of 1,227 joined**, against wnba `by_matchup=1116 no_chip_available=0` in the same pass.

**CAUSE: `#672` LEFT HALF-FINISHED.** `_first_existing_root` picks an NFL root by
probing for `upcoming_recs_*.csv` -- a GIT-TRACKED file the ephemeral checkout has and
the mounted disk may not -- so it can return the CHECKOUT on a service whose disk holds
the real artifacts. `#672` fixed `data_path` to resolve PER FILE and left the two week
ENUMERATORS on that single probed root, so `available_weeks(2026)` read `[1]` on
refresh-worker while the per-file lookup found week 3 on the disk.
`cards._resolved_week(3)` then fell through `default_week`'s `weeks[-1]` to **1**.
**Web, whose probe landed on a root carrying more weeks, resolved 3 and served week-3
cards: two services, two answers, from one line.** The date->week resolver was CHECKED
and is innocent -- `regular_season_game_ids_for_date(2026,'2026-09-24')` returns 3.

**FIXED** (`7931b18a`, refresh-worker live 15:49:10Z): both enumerators scan every root;
`week_summaries` resolves a projection week's path per file; and `_resolved_week` now
PRINTS `[nfl_cards] WEEK_SUBSTITUTED season= requested= resolved= available=` when it
answers with a different week than asked -- the substitution was silent, which is why
1,227 unjoined cards went unreported.

**READING:** `by_matchup` **0 -> 1,230 of 1,230**, `chip_dates` moving from week-1 finals
to the current week, off a line the new code emitted at 15:54:56Z. `deploys.md 776db7a5`.

**LIVE ON ALL THREE SERVICES** `[verified 2026-09-24 20:14:23Z, lanes web-nfl-week-alignment + live-odds-worker-nfl-week-alignment]`: refresh-worker 15:49:10Z, web 19:22:32Z, live-odds-worker 20:07:46Z, all `7931b18a`.

**WEB WAS NEVER DEFECTIVE, AND THAT IS NOW MEASURED RATHER THAN INFERRED.** Its probed
root carries weeks 1-3, so `_resolved_week` had a real `available_weeks` to answer from
and each archived date resolved ITS OWN week: `09-20 -> 2026_02 x16`, `09-14 -> 2026_01
x16`, `control_value=3`, all three IDENTICAL across the deploy (a null prediction stated
before it and held). **The two services disagreed because their DISKS did, not their
logic, which is why verifying the fix on one said nothing about the other.**

**THE END-TO-END READING, on the surface the user looks at:** `/api/board/game-chips?date=2026-09-24`
serves `source=worker_artifact`, 16 nfl chips, all `2026_03`, and a sample chip is
COMPLETE rather than the fallback — `2026_03_ATL_GB`, `ATL @ GB`, kickoff
`2026-09-25T00:15:00+00:00`, `state=pregame`, `status_token=7:15P CT`. That is the
user-reported card, rendering. `deploys.md 5703578e` (web) / `a6740a82` (live-odds-worker).

**`WEEK_SUBSTITUTED` HAS NOW BEEN OBSERVED IN PRODUCTION** `[verified 2026-10-01, local fleet web.log, lane nfl-backfill-autorun-gate]`: `[nfl_cards] WEEK_SUBSTITUTED season=2026 requested=4 resolved=1 available=[1]` (55 lines, last at web.log line 4264) while the local disk held only the preseason BACKFILL for wk2-18 (`is_preseason_backfill_projection` True, so every reader excluded it) and the season-projection autorun called that file `artifact_fresh` by mtime. The emitter works. The autorun half is FIXED in `e04f6738` (`_season_projection_should_launch`: an NFL backfill-shaped artifact takes the MISSING branch, reason `artifact_is_preseason_backfill`, `#389` backstop kept), live on the local refresh-worker since 2026-10-01 15:03:39Z; its first live firing was observed 2026-10-06T03:38:25Z (wk5, see deploys.md) and again at the predicted wk5->wk6 rollover 2026-10-13T04:23:04Z (wk6; file all `current_season`, served, verified 2026-10-13 14:26Z).

## [nfl-live-gameline-join] NFL LIVE RE-SIM LANES WERE UNREADABLE BY THE BOARD JOIN — FIXED AND DEPLOYED, LIVE READING OWED `[deployed 2026-09-28T17:32:31Z, refresh-worker f9506b26, lane nfl-live-gameline-full-rows]`

- Through 2026-09-27 the NFL re-sim priced games (1-4 per tick) but the join indexed none: snake-case lane fields (`model_home_win_prob`/`sims_run` vs the join's `modelHomeWinProb`/`simsRun`) and tri-code game names vs full-name grid rows (0/16 pairs). No NFL full-game live row ever reached the live-gameline ledger.
- Now: lanes carry camelCase fields + `projection {total, homeMargin}`; NO `marginDist`/`totalRunsDist` (spreads/totals withheld by name, scored on means); names canonical full, codes kept.
- SUPERSEDED 2026-12-02 (football-owner, lead from layer2-live-rail): NFL live h2h IS priceable line by line. `SYNDICATE_LIVE_GAMELINE_PUBLISH_DISABLED_SPORTS` (set to `nfl` on refresh-worker 2026-09-28 17:08Z, user decision) was deleted from the code on 2026-10-05 by the user's "stop withholding markets" directive (lane stop-market-withholding), so the `nfl` value still carried by the running refresh-worker is inert. Each NFL live h2h line is refused only by its own precision bar; the ledger showed 295 of 773 priceable on 11-22 and 74 of 231 on 11-29, with no measured edge (Brier vs market +0.0040 +- 0.0082).
- NOT YET MEASURED LIVE: first reading is MNF 2026-09-28; receipt + verify criteria in `deploys.md` 12:32 PM CT.

## [nfl-game-day-injuries] NFL GAME-DAY INJURY CAPTURE IS ENABLED ON REFRESH-WORKER; ITS STATUSES FILE NOW CROSSES TO LIVE-ODDS-WORKER — CAPTURE READING OWED `[2026-09-28, lane nfl-game-day-injuries]`

- VERIFIED (user-pasted production log, refresh-worker, 2026-09-28): `NFL_GAME_INJURIES_FETCH_ENABLE_REFRESH_WORKER_AUTORUN` is on and gated by the T-3h window -- `NFL_GAME_INJURIES_FETCH_SKIPPED reason=outside_window next_game_in_14619s`.
- VERIFIED (code + tests, `01092639`, #116): `statuses_<date>.json` is written on refresh-worker and read on LIVE-ODDS-WORKER by `_starting_soon_injury_change_sports`. Before #116 it was unallowlisted and never published, so that trigger was inert. Now in `HOT_ARTIFACT_PATTERNS` and published on every rewrite; live-odds-worker's `pull_hot_artifacts(*<date>*)` fnmatches it. Per-game snapshots and `changes.jsonl` stay local.
- WHERE FLAGS GO: `SYNDICATE_SLATE_PHASE_OBSERVE` and `SYNDICATE_SLATE_STARTING_SOON_ENABLED` are read only on live-odds-worker (`live_refresh_loop`); refresh-worker ignores them.
- NOT YET MEASURED: refresh-worker + web on `01092639` reported live by the user (no SHA reading taken); no `fetched=1` capture, no pulled statuses file, no `SLATE_PHASE` line on live-odds-worker observed yet. First chance: MNF 2026-09-28 window.

