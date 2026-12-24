# NHL period lines: capture, sim output, display, and the pre-registered grade (2026-12-04)

Lane `nhl-period-lines` (area nhl). User "Approved on all" (12-04, relayed by the coordinator) on steps 1-3 of the
interval plan (Claude Doc "Interval bets for every sport: inventory and plan"), including the OddsAPI credit cost.
**Betting change: no** for the code (inert on main: both keys absent). The LOAD is treated as a betting change
(see "Load plan"). Nothing loads until the env keys are set at a drained `down`/`up`.

## What was built (all default-off)

| step | switch (absent = off) | what it does |
|---|---|---|
| (a) capture | `SYNDICATE_NHL_SEGMENT_MARKETS=all` | `local_nhl_odds.collect_nhl_segment_rows` asks the per-event endpoint for h2h, h2h_3_way, spreads, totals x p1-p3 (12 keys) on regular-season games; pregame tier every 30 min over 6 h, live tier every 10 min over 2h45. Rows go to the book-quote log tagged p1-p3, not the team-odds CSV. `SYNDICATE_NHL_SEGMENT_LIVE_WINDOW_SECONDS=0` = pregame only. |
| (b) sim | `SYNDICATE_NHL_PERIOD_PMFS=1` | hockeysim's calibrated game sim adds `period_pmfs` (each period's total and home-margin pmf, same draws, late empty-net goals in P3) and `predictions_<date>.csv` gains a `period_pmfs` column. Every other output is byte-identical (tested). |
| (b') freeze | same key | `predictions_<date>.period_freeze.csv` keeps each game's FIRST row of the day with `frozen_at` (see "Why a freeze"). |
| (c) display | follows the column | each P1-P3 h2h / spreads / totals board row gets `display_prob_over` beside the de-vigged fair; `model_prob_over` and `edge_vs_market_pct` stay None, reason `nhl_period_display_only`. Nothing ranks or bets it. |

Cost (estimate, every requested market billed): pregame ~12 games x 12 pulls x 12 markets = ~1,700 credits a night;
live ~16 pulls x 12 markets = ~190 per live game, so ~2,300 more on a 12-game night. The approval named
1,500-3,000 a night "before live pulls"; turning the live tier on is the user's call (pregame only is one env key).
`SEGMENT_PLAN ... est_credits=` in the refresh log is the reading.

## Why a freeze: the day's predictions file is rewritten after the games

Measured 2026-12-04 ~12:30 AM CST: 12-02's 12:03 PM copy (`C:\tmp\nhl751\predictions_2026-12-02.pre.csv`) vs the
fleet file at end of day: MTL-TBL p_home_ml 0.490 -> 0.416 and total line 6.0 -> 5.5; UTA-WPG 0.570 -> 0.536. The
fleet's 12-03 file was last written 11:48 PM CST, after every game. So any grade read off
`predictions_<date>.csv` grades numbers anchored to markets that had seen more than a pregame bettor could.
The daily optimizer is NOT affected (it grades the opportunity-population recorder's rows as served).
This is also the `#751` leakage check: it confirms the hazard; the any-line grade must use a pregame copy.

## PRE-REGISTERED 2026-12-04 ~12:45 AM CST, before any period line is captured

- Grader: `scripts/nhl_period_grade.py` exactly as on main at this lane's land, default flags.
- Window: the first 14 Central NHL slates that begin AFTER the load that sets both keys (load day L; slates
  L+1 .. L+14), read on or after L+15. Data: a read-only copy of the fleet's `nhl_source/tracking/book_quotes/`
  and `nhl_source/data/processed/predictions_*.period_freeze.csv`.
- Unit: one observation per (game, period, market) at the main line (most books at their last pregame capture).
  Model = the frozen first write, refused unless `frozen_at` < puck drop. Market = per-book de-vig, median over books.
  Actual = ESPN period linescores. Pushes (incl. a tied period on the 2-way ML) excluded.
- Score: Brier(model) - Brier(market), game-clustered bootstrap 2000 draws seed 7; w* reported beside it.
- Verdict on the pooled "all" cell: INSUFFICIENT if < 80 games; LOSES_TO_MARKET if CI lower > 0; NOT_LOSING if
  point <= 0 and CI upper < +0.005; else NOT_PROVEN. Per-market and per-period cells are descriptive only.
- Only NOT_LOSING takes a period-line betting proposal to the user (step 6 of the plan): a betting change,
  default off, a betting-change window and the user's LOAD YES. Anything else: report and keep display only.

## Load plan (a drained full down/up; treated as a BETTING CHANGE, see below)

**Why the load is treated as a betting change although no model number is priced.** Capture puts NHL P1-P3 rows
on the board, and Suggested admits a row on market EV alone (`layer2_board._suggested_reasons`: price shopping
against the consensus fair, no model needed), as it already does for other sports' period lines. So turning
capture on can change which lines Suggested lists, and the user bets by hand from Suggested. Conservative call:
the env load goes in a betting-change window with the user's LOAD YES. The code on main is inert (keys absent).

1. Land on main (this lane). An ff alone changes nothing: both keys are absent.
2. At the 12-08 betting-change window's drained `down`/`up` (2-7 AM CST), with the user's LOAD YES,
   add `SYNDICATE_NHL_SEGMENT_MARKETS=all` and `SYNDICATE_NHL_PERIOD_PMFS=1` to `~/syndicate-prod/local_production.env`
   (global), with the usual env reading before/after (`scripts/fleet_role_env_reading.py`).
3. Verify: the refresh log's `[local_nhl_odds] SEGMENT_PLAN` line (est_credits) and `NHL_SEGMENT_ROWS rows>0`; the
   NHL quote shard carries p1-p3 rows; the next `predictions_<date>.csv` has a non-empty `period_pmfs` and the
   freeze file exists; the NHL board payload carries `period_display.rows_shown > 0`.

## Handed off (leads)

- execution owner: Kalshi `KXNHL1P/2P/3P` (+SPREAD/TOTAL) registration and "period" in the catalogue's segment
  regex. Registering a venue for period lines IS a betting change (it makes them placeable).
- board owner: render `display_prob_over` in the pregame model cell for display-only rows (today the cell reads
  `model_prob_over` only), clearly marked unmeasured.

## 2026-12-10 ~11:45 PM CST: interim look (NOT the pre-registered read) + a grader fix

- **Grader fix.** `nhl_period_grade.py` read only `book_quotes/<date>.jsonl`. The fleet gzips past days to
  `.jsonl.gz`, so every older day graded as silently EMPTY. First run 12-08..12-10: 12-10 only (11 games). It now
  reads `.jsonl.gz` too and counts a `no_book_quotes_file` refusal when neither file exists. The test is in
  `tests/test_nhl_period_grade.py`. Scoring is unchanged. This IS the grader the pre-registered read uses; without
  the fix, the 12-23 read would have graded only its last day.
- **Load day.** L = 12-08 (LOAD YES 12-07, item Y). Pre-registered window: slates 12-09..12-22, read on or after
  **12-23**. A read on 12-11 is not a valid look.
- **Interim, descriptive only** (12-08..12-10, 24 games, 198 obs, fleet copy, frozen first writes):

  | cell | dBrier vs market | CI95 | w* |
  |---|---|---|---|
  | all | +0.0064 | [+0.0014, +0.0113] | -1.7 |
  | h2h | +0.0083 | [+0.0028, +0.0139] | |
  | spreads | +0.0072 | [-0.0002, +0.0153] | |
  | totals | +0.0041 | [-0.0063, +0.0138] | |
  | p1 | +0.0084 | | |
  | p2 | +0.0037 | | |
  | p3 | +0.0072 | | |

- **Reading.** Already losing to the market, and w* < 0: where the model disagrees with the books, the books are
  right. This matches the 12-09 under-bias read (model P(over) 3-7 pp below books in every period).
- Period lines stay display only. No betting proposal is in prospect unless the 12-23 read says NOT_LOSING.

## 2026-12-11 ~12:30 AM CST: period level bias, diagnosed, + a SHADOW arm pre-registered

- **Diagnosis** (`scripts/nhl_period_level_read.py`, fleet, regular season, landing files):

  | | P1 | P2 | P3 | regulation | final |
  |---|---|---|---|---|---|
  | actual, 477 games, 10-01..12-07 | 1.839 | 2.168 | 2.134 | 6.140 | 6.350 |
  | model period lambdas, same games | 1.735 | 2.064 | 2.136 | 5.935 | model_total 6.198 |

  - The lambdas come from `predictions_<date>.csv`, which is rewritten post-game. That is acceptable for a mean only; nothing is graded off it.
  - Frozen pmf means on 12-08..12-10 (P3 includes empty-net goals): 1.70 / 2.03 / 2.18. The books' implied Poisson means on the same games: 1.83 / 2.15 / 2.25, close to the actuals.
  - So the period lambdas are ~0.2 goals per game LOW, all of it in P1 and P2. The likely cause: `regulation_scale` 0.9398 and `league_baseline_goals_per_60` 3.1269 were fit on 2025-26, and 2026-27 scores more (final 6.35 vs 6.25).
  - This also explains the 12-09 "model P(over) below books in every period" read and part of the interim loss.
- **Not built into the engine.** `regulation_scale` is fitted jointly with `tie_weight` and `empty_net_p` (model_engine_standard: a mechanism change requires a re-fit). The `SYNDICATE_NHL_TIE_WEIGHT=0.40` window item interacts with it.
- **SHADOW ARM, PRE-REGISTERED NOW** (12-11 ~12:30 AM CST). Multipliers frozen from games through 12-07 only: actual/model = **P1 1.060, P2 1.050, P3 1.000**.
  - The grader's new `--period-scale p1,p2,p3` re-simulates each frozen game from its own lambdas times the multipliers, using the production calibration and a fixed seed per game. `1,1,1` is the paired baseline.
  - Smoke test on 12-08 only (outside the window, 10 games): frozen +0.0079, re-sim 1,1,1 +0.0075, arm +0.0058. The re-sim reproduces the frozen pmfs.
  - No in-window day was looked at with the arm.
  - Read on or after **12-23**, on the same window as the served read (slates 12-09..12-22), with three runs: default (served), `--period-scale 1,1,1` and `--period-scale 1.060,1.050,1.000`.
  - Score: the paired per-observation Brier difference arm minus re-sim baseline, game-clustered bootstrap 2000 draws, seed 7, pooled "all" cell.
  - **PASS** = CI95 upper < 0, AND the arm's own verdict vs the market is not LOSES_TO_MARKET.
  - A pass makes a default-off engine change (a period-level factor fitted with tie_weight), a betting change for a later window with LOAD YES. A fail closes this.

## 2026-12-11 ~12:50 AM CST: the same level gap reaches full-game totals (note for the 12-21 tie-weight read)

- **Season level gap.** Model `model_total` is 6.198 against an actual final of 6.350 (477 games through 12-07).
- **Anchored full-game P(over) on the freeze rows** (12-08..12-10; only 10 rows had a market at the first write): model 0.448 vs the book's fair 0.497 at lines 5.5-6.5. The model leans UNDER by ~5 pp even after `anchor_weight` 0.35.
- **Consequence for 12-21.** The tie-weight 0.40 item moves mass off low-scoring regulation ties, so it raises P(over). Part of what it "fixes" may be this level gap rather than tie frequency.
  - The 12-21 read should report the mean model-minus-fair P(over) on full-game totals before and after, beside its Brier.
  - A tie-weight pass that comes only from the level gap should be re-fitted jointly with `regulation_scale`, not loaded alone.
- Read-only; nothing changed.

## 2026-12-11 ~2:15 AM CST: joint level refit -- full-game totals do NOT support it (NULL, not built)

- **Data.** The 2026-27 per-game lambdas carry no clean pregame copy: `predictions_<date>.csv` rewrites even the period lambdas post-game (12-02 MTL P1 0.839 -> 0.760), and freezes exist only from 12-08. So the walk-forward test used the one pregame-honest source: the opportunity-population recorder's first pregame sighting of each full-game total line (`scripts/nhl_totals_level_read.py`, fleet).
  - 369 lines, 346 games, 10-17..12-10; outcome = final incl. OT/SO from the landing files.
- **Served vs market, Brier minus fair:**
  - Fit (<11-21): +0.0012 [-0.0061, +0.0086]. Model P(over) 0.469 vs fair 0.499, hit 0.531.
  - Held out (11-21..12-10): -0.0038 [-0.0154, +0.0076]. 0.452 vs 0.501, hit 0.485.
  - The served total leans UNDER by 3-5 pp but TIES the market. The anchor absorbs the level gap on the full game.
- **Level shift.** Fit +0.40 goals on the pre-11-21 window; held-out paired shifted minus served -0.0001 [-0.0115, +0.0114]. NULL.
- **Decision.** No joint refit of `regulation_scale` + `tie_weight` now. The level gap is real in the raw lambdas (period lines, which are NOT anchored, show it) but costs nothing measurable on the anchored full game.
  - The fix stays the period-only shadow arm pre-registered above (12-23 read).
  - The 12-21 tie-weight read still reports the model-minus-fair P(over) before and after.
  - Re-test the full-game level at ~600 graded games (~mid-January).

## 2026-12-11 ~5:30 AM CST: LIVE period totals vs in-play books -- first look + a PRE-REGISTERED cell

- **Prep for 12-14.** `nhl_live_cell_grade.py lines` runs as one command. The NHL live ledger starts 11-09 (the directory was created then; no retention rule touches it), so the 12-14 read's 11-05 start is effectively 11-09. Nothing is lost before the read.
- **Gap.** The live game-line ledger records period rows with no state and no fair (`segment_is_not_full_game`), so no live period cell was gradable. But `book_quotes` captures in-play P1-P3 totals (12-10: ~1,100 in-play quotes, 8 books).
- **Read.** `scripts/nhl_live_period_totals_read.py`, 12-08..12-10, 24 games.
  - Model: goals so far in the period + Poisson(frozen pregame period lambda x clock left / 1200).
  - State from the ledger's full-game rows (<= 90 s old). Market: per-book de-vig, median. Outcome: the landing file.

  | cell | all quotes | STRICT (no goal in the 180 s before capture) |
  |---|---|---|
  | all | -0.0046 [-0.016, +0.007], 396 obs | -0.0003 [-0.013, +0.014], 279 |
  | current period, <= half left | -0.0252 [-0.048, -0.004], 108 | **-0.0183 [-0.041, +0.003], 80 / 21 games** |
  | current period, > half left | +0.0026 | +0.0101 |
  | later period | +0.0037 | +0.0024 |

  - Most of the non-strict "edge" is stale book quotes after goals, which a bettor cannot take.
  - The late-in-period remainder holds a strict point estimate of -0.018, but on 80 obs with 8 cells looked at. A candidate, not a pass.
  - 355 quotes had no ledger state within 90 s: a coverage gap in the join, not filtered on outcome.
- **PRE-REGISTERED NOW (12-11 ~5:30 AM CST).**
  - Cell: STRICT, current period, <= half the period left, P1-P3 totals.
  - Window: slates 12-11..12-24, read on or after **12-25**. Same script, same flags, `STRICT=1`, dates as arguments.
  - PASS = CI95 upper < 0 on >= 60 games AND the worst leave-one-date-out mean < 0.
  - A pass makes a default-off build: ledger period rows carry state + fair, and a live period-remainder price. That is a betting change for a later window with LOAD YES. A fail closes it.

## 2026-12-11 ~5:00 AM CST: period-level switch BUILT default-off (ready if the 12-23 shadow arm passes)

- `SYNDICATE_NHL_PERIOD_LEVEL="p1,p2,p3"` (`hockeysim/adapters.py: period_level_factors`). Absent, malformed, or any factor outside 0.5-1.5 = OFF.
- With `SYNDICATE_NHL_PERIOD_PMFS` on, it runs a second draw with the scaled period lambdas on the same seed, and that draw replaces ONLY `period_pmfs`. Every full-game number (ML, totals, puck line, team pmfs, F10) comes from the unscaled draw, unchanged.
- `tests/test_nhl_period_level.py` covers three things:
  - parsing;
  - off != on (P1/P2 means +12% or more at factor 1.2), with every other row field identical;
  - the switch is inert without period pmfs.
- **Load rule.** Only if the 12-23 shadow arm PASSES, with the pre-registered factors `1.060,1.050,1.000`, in a betting-change window with LOAD YES. Period rows are display-only today, and Suggested can list them (see the load plan above), so this counts as a betting change. Its cost is one extra 20k-draw sim per game when on.

## 2026-12-15 ~7:40 PM CST: the pregame FREEZE is written ~2 days early with NO odds -- re-scoping the reads that depend on it

- **Measured on the fleet** (`predictions_<date>.period_freeze.csv`, the first write per game):

  | slate | rows | anchor_state | frozen_at |
  |---|---|---|---|
  | 12-08 | 10 | anchored | 12-08 08:46Z |
  | 12-09 | 3 | no_market | 12-08 08:47Z |
  | 12-10..12-16 | 4-13 each | ALL no_market | 2 days before the slate (e.g. 12-10's at 12-08 09:08Z) |

  - Every slate after 12-08 was first written about 2 days early, before any odds. Those rows are the UNANCHORED sim, written before goalies are confirmed.
- **Effects:**
  - **12-23 anchor-weight grade (`nhl_anchor_weight_grade.py`): VOID.** It needs anchored rows, and after 12-08 there are none (export 12-08..12-14: 10 rows, 40 refused not_anchored). Re-registered below.
  - **12-23 period-lines read: still runs as registered**, but on the EARLY UNANCHORED number, not the served one. Read its result as "the sim's own period lambdas 2 days out". The P1/P2 level gap may be partly the anchor's absence. The level arm (1.06/1.05/1.00) is graded on the same rows, so the paired comparison stays fair.
  - **The 12-11 closure of the "predictions rewrite" lead overstated the fix.** The freeze stops in-play leakage, but it does not hold the served pregame number.
- **Built (default-off, record only, betting change no):** `SYNDICATE_NHL_PREDICTIONS_HISTORY`.
  - `artifacts.record_prediction_history` appends each game's row whenever it CHANGES, stamped with `written_at`, to `predictions_<date>.history.csv`.
  - Graders (`nhl_anchor_weight_grade.pregame_rows`, `self_tune/nhl_rows.py`) take each game's LAST row written before puck drop. They fall back to the freeze when there is no history.
  - Tests: off writes nothing; on dedupes unchanged rows; the in-play rewrite is excluded.
- **Load:** env `REFRESH_WORKER__SYNDICATE_NHL_PREDICTIONS_HISTORY=1` at the next drained up. It is record-only and NOT a betting change, so it needs no LOAD YES, but it rides the 12-22 window's up (owed item).
- **RE-REGISTERED anchor-weight read:**
  - L = the history load date.
  - Run `nhl_anchor_weight_grade.py --start L+1 --end L+14 --fit-end L+7` on or after L+15.
  - The rule is unchanged. The self-tune tunable `nhl.market_anchor_weight` reads the same rows and stays INSUFFICIENT until then.

## 2026-12-24: the pre-registered strict live period-totals read (commit 09462751c), read once `[lane nhl-games-pregame-vs-close]`

Window slates 12-11..12-22 (no NHL games 12-23/24, so the window is complete). Same script, `STRICT=1`, run on read-only fleet copies (ledger, book_quotes,
freeze, landing files). 1,370 obs / 91 games; skipped: 853 no ledger state within 90 s, 323 strict (goal in the last 180 s), 72 period over.
- **Registered cell (strict, current period, <= half left): sim - market Brier -0.0162 [-0.0285, -0.0047], 481 obs / 84 games.** Scaled arm -0.0158 [-0.0279, -0.0044].
- Leave-one-date-out over the 12 dates: every drop stays negative, worst **-0.0134**. No date carries it.
- Other cells: all -0.0067 [-0.0128, -0.0005]; current period -0.0091 [-0.0161, -0.0016]; > half left -0.0022 [-0.0083, +0.0044]; later period -0.0009 [-0.0076, +0.0061];
  P1 -0.0121 [-0.0213, -0.0024], P2 -0.0023 [-0.0104, +0.0057], P3 -0.0071 [-0.0191, +0.0052].
- **VERDICT under the written rule: PASS** (CI95 upper < 0, 84 >= 60 games, worst LODO < 0).
- Caveats that stay: 853 quotes had no ledger state (join coverage, not outcome-filtered); the market is the median over books, not a price a bettor holds; one cell of 8
  was pre-registered, the rest are descriptive. Per the pre-registration a pass makes a DEFAULT-OFF build (ledger period rows carry state + fair, plus a live period-remainder
  price). That is a betting change for a later window with Amyn's LOAD YES. Nothing built or loaded here.

## 2026-12-24 (later): could the passed cell be BET? EXPLORATORY second look at the SAME 84 games, plus the forward rule `[lane nhl-games-pregame-vs-close]`

`scripts/nhl_live_period_totals_bet_read.py` (same strict obs; bet = the side the sim prefers; flat $1; game bootstrap CI95). `*` = that book still quotes the
same line, both sides, at its next snapshot. Registered cell, 481 obs / 84 games: hit **0.790 against fair 0.677**.

| | n | ROI best shown price | ROI DraftKings | DK, line still there |
|---|---|---|---|---|
| cell | 481 | +0.159 [+0.079, +0.245] | +0.106 [-0.004, +0.223] (n 252) | +0.221 [+0.058, +0.371] (n 107) |
| best price, line still there | 143 | +0.191 [+0.063, +0.314] | | |
| P1 / P2 / P3 (best) | 201 / 150 / 130 | +0.216 [+0.098, +0.323] / +0.052 [-0.073, +0.181] / +0.194 [+0.017, +0.382] | | |
| gap < .03 / .03-.06 / > .06 (best) | 82 / 142 / 257 | +0.081 [-0.103, +0.269] / +0.158 / +0.185 | | |
| under / over (best) | 430 / 51 | +0.148 [+0.065, +0.230] / +0.255 [-0.065, +0.575] | | |

Fanatics quoted too rarely (n < 10). Reading: **90% of the bets are unders** and the edge lives there (hit 0.81 vs fair 0.70); the 51 overs are noise, and when the book's
line is still there the overs LOSE (-0.56, n 19). P2 is flat. The "line still there" filter does not shrink the edge, so it is not mainly lines the book was about to pull.
What it does not prove: one slate window (12 dates), correlated minutes inside a game (the bootstrap is by game), the best price is the max over books and can be a stale
book, and DK is thin (252). Small gaps (< .03) carry nothing.

**Reconciling "live period lines lose".** The loss Amyn was told about is the PRE-GAME served period pmfs (12-08..12-10 interim: dBrier +0.0064 [+0.0014, +0.0113], w* -1.7,
period lambdas ~0.2 goals/game low, all in P1 and P2). This cell is a different object: the in-play REMAINDER, strict and late, where the goals so far are known and only
<= 10 minutes of a low lambda are left. A low lambda costs the pregame price and HELPS an under on a late remainder, so the two readings do not contradict each other, but
the cell may be partly "low lambda meets a late-period lull in goals the books price through". The shadow arm (scale 1.060/1.050/1.000) did not change the cell
(-0.0158 vs -0.0162), so the lean is not the lambda level alone.

**FORWARD RULE, registered 2026-12-24 for new games from 12-27 on (nothing from 12-11..12-22 counts).**
- Cell: strict (no goal in the last 180 s), current period, at most half left, P1-P3 totals. Bet side = the sim's preferred side. Same script, same flags.
- Read once on the first date with >= 60 games in the cell, or 2027-01-31, whichever is first.
- PASS = (a) sim-minus-market Brier CI95 upper < 0 AND (b) ROI at the best shown price with the line still quoted > 0 with CI95 lower > 0 AND (c) worst leave-one-date-out
  Brier < 0 AND (d) the under side alone passes (a)-(c). Overs are reported, never decisive.
- A pass authorises only a default-off priced build and a proposal for a betting-change window with Amyn's LOAD YES. A fail closes the cell.
- Until then: display only, off by default (`SYNDICATE_NHL_LIVE_PERIOD_REMAINDER`, `syndicate/features/nhl/live_period_totals_cell.py`: pure price + cell test, 4 tests). Wiring a
  row into the live rail is the live rail owner's: it needs the state the ledger already has (state_period, state_clock_seconds, goals this period from the score, time since
  the last score change, live_state_as_of <= 90 s old) and the frozen pregame period lambda for that game (`predictions_<date>.period_freeze.csv`, first write).
