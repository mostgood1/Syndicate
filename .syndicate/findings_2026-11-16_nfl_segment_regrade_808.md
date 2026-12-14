# NFL segment re-grade on the #808 profile, weeks 11-13 — PRE-REGISTRATION (todo #752 + #808)

Written 2026-11-16 ~3:40 PM CST, before any week-11 game is played, before the profile load reaches the fleet,
and before any data below is read. User: "run the #752 segment re-grade after three weeks" (2026-11-16).
Run date: Tuesday 2026-12-08, 10:00 AM CST, after week 13's last game (MNF 12-08 01:15Z), by a scheduled task.

## Why now, and why it is #808's market test too

- #752's grade (`.syndicate/findings_2026-11-13_nfl_segment_skill.md`, 44 games, weeks 7-10, the OLD profile):
  totals +0.0065 [-0.0132, +0.0264] parity, spreads +0.0089 [-0.0016, +0.0200] parity,
  h2h **+0.0123 [+0.0017, +0.0237] loses**. It asked for a re-grade once the sample doubles, about 3 more weeks.
- Tonight's NFL profile load (lane `nfl-profile-load`: `data/calibration/nfl_profile.json`, version
  `nfl-808-v3h0.03-t0.825`, the seven #808 switches ON, `home_field_bonus` 0.03, `touchdown_weight_multiplier`
  0.825) changes the very histograms the segment rows are priced from. On weeks 7-10 the sim's quarter shares were
  q2 0.279 / q3 0.234 against the league's 0.313 [0.305, 0.320] / 0.205 [0.198, 0.212]. #808's FIT puts each
  quarter inside the league's CIs.
- #808's held-out read covered only the full-game ML / total / spread. The quarter and half markets are where the
  fix should show, so this re-grade is the market test the #808 findings left owed.

## Population

NFL 2026 regular season, weeks 11-13: 43 scheduled games, kickoffs 2026-11-20 01:15Z .. 2026-12-08 01:15Z.
A game is graded if it has all four of:
- (a) a pregame segment quote (`captured_at < commence_time`) in the fleet's
  `nfl_source/tracking/book_quotes/<date>.jsonl.gz`;
- (b) a regular-season `smartsim2_segment_distributions_2026_wk<w>.json` block for the matchup;
- (c) a final ESPN linescore;
- (d) **NEW: that week's sidecar was written on the fleet AFTER the profile load's ff**, with a fresh process on
  the fleet reading `source=artifact version=nfl-808-v3h0.03-t0.825` over the whole week. Evidence: the ff time
  recorded in `.syndicate/deploys.md`, the sidecar's mtime, and no revert of the file on main or on the fleet
  checkout in the window. A week that fails (d) is excluded BY NAME. It is never mixed into the graded set.

## Method

Unchanged from #752 (`39fe2d752`): `scripts/nfl_segment_skill.py` as on main at run time.
- Market: each book's LAST pregame two-sided pair, de-vigged proportionally; the consensus line (most books, ties
  to the median); the market probability is the mean of the de-vigged books at that line.
- Model: production's `probability_above` over the sidecar histogram; home/over side, line in the away frame;
  h2h = segment margin > 0; h2 = q3 + q4 + OT; pushes dropped.
- Unit: game x segment x market. Families: totals, spreads, h2h, each pooled over h1/h2/q1-q4.
- dBrier = Brier(model) - Brier(market); 95% CI by game-clustered bootstrap, 2,000 reps, seed 752.
- Verdict: beats if the CI's upper bound < 0, loses if its lower bound > 0, else parity (stated with n).

## Gates

**G1 — the new profile against the market (weeks 11-13 alone).** Per family, the dBrier and verdict above, on
the SERVED sidecars. Weeks 7-10's old-profile numbers are reported beside it, never pooled with it: the profiles
differ.

**G2 — the profile A/B on the same games (#808's market test).**
- Both arms are rebuilt in research through production's `build_projection`, with the
  `scripts/football_scenario_rates.py` harness on a private root pulled after week 13.
  - Each week is as-of `before_week`.
  - Seeds 1..`SEEDS_PER_GAME`, PYTHONHASHSEED=0, Idle priority.
  - The segment block comes from production's `FootballSegmentAccumulator`.
- Arm NEW reads the profile file. Arm OLD reads the in-source default
  (`SYNDICATE_CALIBRATION_PROFILE_PATH_NFL` at a path that does not exist).
- Both arms are priced at the same consensus lines as G1.
- Reproduction check, reported first: how many games' NEW-arm blocks equal the served sidecar's. If inputs differ
  (injury or roster snapshots of the day), say how many and why. G2 uses the rebuilt pair only.
- d = Brier(NEW) - Brier(OLD) per family; 95% CI by game-clustered bootstrap, 2,000 reps, seed 808.
- Verdict: better if the CI's upper bound < 0, worse if its lower bound > 0, else no detectable difference.
- Per-segment ds are reported, not gated.

**G3 — engine read, reported, not gated.** The sim's quarter shares (both arms) and the actual shares on these
games, beside the league's 2022-25 CIs.

## Predictions, registered now

| # | prediction |
|---|---|
| P1 | G1 totals and spreads: parity (the CIs span 0) at n of about 43. |
| P2 | G1 h2h: the point estimate is below weeks 7-10's +0.0123. |
| P3 | G2 totals: d < 0 in point estimate, with q2 and q3 the most improved segments. P(CI upper < 0) about 0.3. |
| P4 | G2 spreads and h2h: no detectable difference. |
| P5 | G3: arm NEW's q2 and q3 shares fall inside the league's CIs; arm OLD's do not. |

**Falsification of #808's segment claim:** G2 totals reads WORSE (the CI's lower bound > 0).

## What the result is allowed to change

- **Nothing is changed by the run itself.** The run writes results here, plus the todo, the log and a deploys.md
  READING.
- **G1's verdicts** may replace the NFL segment entries in `measured_market_skill` (today: weeks 7-10's, h2h rank
  x0.962). That is a code change and a load: the user's call after the read.
- **If G2 reads WORSE on any family,** the profile goes to the user for review. The off switch is removing
  `data/calibration/nfl_profile.json` in a commit, then an ff and a drained refresh-worker restart.
- **NCAAF (#805) is out of scope:** its profile stays OFF.

## Data (copied read-only from the fleet at run time, never written back)

- Quotes: `~/syndicate-prod/data/nfl_source/tracking/book_quotes/2026-11-19 .. 2026-12-07` (`.jsonl.gz`).
- Sidecars: `~/syndicate-prod/data/nfl_source/smartsim2_segment_distributions_2026_wk11..13.json`. The exact path
  is whatever `nfl_artifact_output_root()` resolves on the fleet; confirm it before copying.
- Linescores: ESPN, cached to a json.
- The private root for G2: the same pull recipe the #808 held-out used for `C:\tmp\football_scenarios\nfl_root_2026`.


## RESULTS — run 2026-12-08 ~10:00-10:25 AM CST by the scheduled task `nfl-segment-regrade-808` (lane `nfl-segment-regrade-808`)

Read-only on the fleet. Data copied to `C:\tmp\nfl_seg808\` (not in git). PYTHONHASHSEED=0, Windows IDLE priority.
Nothing in the pre-registration (population, gates, seeds, method) was changed after reading data.

### Population actually graded: WEEK 11 ONLY, 13 games, 222 game x segment x market observations

**Condition (d) fails for weeks 12 and 13, EXCLUDED BY NAME.** The profile under test was not reverted, it was
REPLACED: `nfl-813-refit-v3h0.03-t0.925` (commit `04d199abe` on main, touchdown multiplier 0.825 -> 0.925, lane
`nfl-level-refit-load`) loaded on the fleet in the 11-24 window batch, **2026-11-24 08:30Z (2:30 AM CST)**
(deploys.md 2026-11-24 08:30:10Z, register BC-059). So no week after 11 ran on `nfl-808-v3h0.03-t0.825`.

| week | sidecar written (fleet mtime, CST) | profile live over the week | (d) |
|---|---|---|---|
| 11 (11-19 TNF .. 11-23 MNF CST) | 2026-11-23 11:04:55 AM (`generated_at` 17:04:55Z) | t0.825: ff 11-17 9:25:08 AM CST, refresh-worker TERM 9:47:38 AM CST, fresh-process read `source=artifact version=nfl-808-v3h0.03-t0.825` (deploys.md 11-17 15:25:08Z); replaced 11-24 2:30 AM CST, after the week's last game | **PASS** |
| 12 | 2026-11-29 11:02:17 PM | t0.925 from 11-24 2:30 AM CST | **FAIL: excluded** |
| 13 | 2026-12-06 10:44:39 PM | t0.925 | **FAIL: excluded** |

- The ff date: the task text says "the night of 2026-11-16"; the ff actually ran **2026-11-17 9:25 AM CST** (the
  user's "Ff now" came the next morning). The pre-registration already keyed (d) on 15:25:08Z.
- Revert check: on main and on the fleet checkout `~/Syndicate` (HEAD `5e5fa24fc`), the file's only commits are
  `f5be2b5e2` (t0.825) and `04d199abe` (t0.925). There is no revert.
- Fresh process under refresh-worker's environ (pid 218585), 2026-12-08 10:04 AM CST: `source=artifact
  version=nfl-813-refit-v3h0.03-t0.925`. That is the current state, and it confirms the exclusion of weeks 12-13.
- **The pre-registration's power assumption (n of about 43 games) does not hold: 13 games.** Every verdict below
  rests on 13 games, and the CIs are about 2x the width the predictions assumed.
- Caveat on "served": the week-11 sidecar on disk is the Monday 11-23 11:04 AM CST rewrite, after the Thursday and
  Sunday games. The as-of is `before_week`, so it carries no week-11 outcome, but it is not byte-for-byte what was
  served at each kickoff (earlier rewrites, all on t0.825, are overwritten). #752 graded the same way.
- No week 12/13 number was computed or read. A t0.925 segment grade is not this registration, and it would need its own.

### G1 — the t0.825 profile against the market (week 11 alone; NOT pooled with weeks 7-10)

`py -3 scripts/nfl_segment_skill.py --sidecars C:\tmp\nfl_seg808\sidecars --quotes C:\tmp\nfl_seg808\quotes --linescores C:\tmp\nfl_seg808\linescores.json --out C:\tmp\nfl_seg808\result.json`
(main at `d6d2363ec`; seed 752, 2,000 reps; 753 segment markets quoted, 519 refused `no_sim_block` (weeks 12-13,
excluded), 12 pushes.)

| family | wk11, t0.825 (n / games) | Brier model / market | dBrier [95% CI] | verdict | wk7-10, OLD profile (#752) |
|---|---|---|---|---|---|
| totals | 78 / 13 | 0.2653 / 0.2534 | +0.0120 [-0.0051, +0.0327] | parity (underpowered) | +0.0065 [-0.0132, +0.0264] parity, n 262 / 44 |
| spreads | 77 / 13 | 0.2572 / 0.2465 | +0.0107 [-0.0114, +0.0346] | parity (underpowered) | +0.0089 [-0.0016, +0.0200] parity, n 263 / 44 |
| h2h | 67 / 13 | 0.1907 / 0.1720 | +0.0186 [-0.0065, +0.0418] | parity (underpowered) | **+0.0123 [+0.0017, +0.0237] loses**, n 221 / 44 |

- Every point estimate is above 0: the model is worse than the de-vigged pregame consensus in all three families.
  None is shown to lose, only because 13 games cannot show it.
- **G1 differs from the registry** (`measured_market_skill._NFL_SEGMENT_FAMILIES`, weeks 7-10): h2h reads parity
  here against the registry's "loses". The point estimate is WORSE (+0.0186 vs +0.0123); only the CI widened.

### G2 — the profile A/B on the same games (#808's market test)

**Reproduction check, first: 0 of 13 NEW-arm blocks equal the served sidecar's.**
- Cause: the ratings input. All 26 teams' week-11 ratings, rebuilt by `team_rating` from today's fleet `pbp_2026.csv`
  (copied 12-08, file mtime 12-08 4:00 AM CST), differ from the served `smartsim2_ratings_2026_wk11.json` (written
  11-23 11:04 AM CST), max |diff| 0.041.
- Seeds match (1..300 sequential in both), and so do `sims` 300 and the segment source. Per-game `total_mean` is
  within 0.8 points (MIN@SF 49.77 served vs 48.97 rebuilt), and the quarter shares agree to 0.001.
- Same mechanism as lane `nfl-engine-level-2026` (11-17): nflverse revises `pbp_2026` after the fact. The 11-23
  pbp is not recoverable, so G2 uses the rebuilt pair only, as registered.

Arms: production's `build_projection` (`SEEDS_PER_GAME` 300, seeds 1..300), the `football_scenario_rates._nfl_init`
harness (`backtest_nfl_lines_props.configure_env`, production env, IDLE), private root
`C:\tmp\nfl_seg808\root\nfl_source`, as-of week 11, segment blocks from `FootballSegmentAccumulator` written by
`write_segment_distributions_artifact`.
- NEW: `SYNDICATE_CALIBRATION_PROFILE_PATH_NFL` = `f5be2b5e2`'s file, read `source=artifact version=nfl-808-v3h0.03-t0.825`.
- OLD: that variable at a missing path, read `source=default`.

Both arms are priced at G1's consensus lines (222 paired observations). d = Brier(NEW) - Brier(OLD), game-clustered
bootstrap, 2,000 reps, seed 808. Driver `C:\tmp\nfl_seg808\g2_arm.py`, scorer `g2_score.py`, output `g2_result.json`.

| family | n / games | Brier NEW / OLD / market | d [95% CI] | verdict |
|---|---|---|---|---|
| totals | 78 / 13 | 0.2620 / 0.2823 / 0.2534 | -0.0204 [-0.0427, +0.0006] | no detectable difference |
| spreads | 77 / 13 | 0.2561 / 0.2630 / 0.2465 | -0.0069 [-0.0194, +0.0052] | no detectable difference |
| h2h | 67 / 13 | 0.1893 / 0.1912 / 0.1720 | -0.0019 [-0.0141, +0.0095] | no detectable difference |

Per segment (reported, not gated), d [95% CI], 13 games:
- totals: h1 -0.0309 [-0.0557, -0.0068]; h2 -0.0306 [-0.0640, +0.0053]; q1 +0.0068 [-0.0152, +0.0303];
  **q2 -0.0621 [-0.1060, -0.0179]**; q3 -0.0025 [-0.0700, +0.0665]; q4 -0.0030 [-0.0255, +0.0217].
- spreads: h1 -0.0182 [-0.0322, -0.0039]; h2 +0.0095 [-0.0226, +0.0418]; q1 -0.0045 (n 12); q2 -0.0197
  [-0.0391, -0.0010]; q3 -0.0112 [-0.0443, +0.0254]; q4 +0.0027 (n 12).
- h2h: h1 -0.0092 [-0.0194, +0.0001]; h2 +0.0224 [+0.0000, +0.0432]; q1 -0.0107 (n 9); q2 -0.0115
  [-0.0262, +0.0026]; q3 -0.0225 (n 7); q4 +0.0088 (n 12).

NEW is better in point estimate in all three families and **WORSE in none** (no CI lower bound > 0).
#808's segment claim is **not falsified**. Both arms still sit above the market in every family.

### G3 — engine read (13 games; reported, not gated)

| quarter share | arm NEW (t0.825) | arm OLD (default) | served wk11 sidecar | actual, these 13 games | league 2022-25 [95% CI] |
|---|---|---|---|---|---|
| q1 | 0.193 | 0.202 | 0.193 | 0.190 | 0.194 [0.187, 0.201] |
| q2 | **0.314** (in) | 0.279 (out) | 0.314 | 0.391 | 0.313 [0.305, 0.320] |
| q3 | **0.203** (in) | 0.234 (out) | 0.203 | 0.172 | 0.205 [0.198, 0.212] |
| q4 | 0.287 | 0.283 | 0.288 | 0.247 | 0.282 [0.274, 0.290] |

- Mean sim total: NEW 45.07, OLD 45.39. Actual on these games: 47.38.
- The served sidecar's engine read (`result.json`): totals biased low in h1 (-4.68 [-9.32, -0.27]) and in q2
  (-4.38 [-7.55, -0.74]). Week 11's q2 ran unusually high (0.391 of points), so 13 games say little about shape.

### Predictions

| # | prediction | result |
|---|---|---|
| P1 | G1 totals and spreads: parity at n ~43 | **HELD** (both CIs span 0), but at n 13, not 43 |
| P2 | G1 h2h point below wk7-10's +0.0123 | **FAILED**: +0.0186 |
| P3 | G2 totals d < 0, q2 and q3 the most improved; P(CI upper < 0) ~0.3 | **FAILED as written.** d -0.0204 < 0 held, and q2 is the most improved (-0.0621). But q3 (-0.0025) is not: h1 and h2 (-0.031 each) improved more. CI upper +0.0006, just not < 0. |
| P4 | G2 spreads and h2h: no detectable difference | **HELD** |
| P5 | G3: NEW's q2 and q3 inside the league CIs, OLD's not | **HELD** (NEW 0.314 / 0.203 in; OLD 0.279 / 0.234 out) |

Falsification (G2 totals WORSE): **not met.**

### What this changes

Nothing was changed. G2 read WORSE on no family, so the profile is not referred for review (and t0.825 is no
longer live anyway). **G1's h2h verdict (parity) differs from the registry's (loses).** Whether to replace the NFL
segment entries in `measured_market_skill` is the user's call, a code change and a load. This run's reading:
13 games on a profile that is no longer served, with a worse point estimate. That is weak grounds for lifting the
h2h "loses" entry.
