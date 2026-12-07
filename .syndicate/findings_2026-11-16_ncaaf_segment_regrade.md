# NCAAF segment re-grade, weeks 12-14 (the first weeks the sim archive covers) — PRE-REGISTRATION (todo #805 + #807)

Written 2026-11-16 ~4:45 PM CST, before any week-12 game is played and before any data below is read.
User: "re-grade NCAAF segments too after three weeks" (2026-11-16, right after the NFL re-grade was registered in
`.syndicate/findings_2026-11-16_nfl_segment_regrade_808.md`). Run date: **Monday 2026-12-07, 10:00 AM CST**, after
championship Saturday 12-05, by a scheduled task.

## Why this re-grade, and what is different from #805

- #805's grade (`.syndicate/findings_2026-11-14_ncaaf_segment_skill.md`, 161 games, weeks 5-10) is what the board
  ranks on today (`measured_market_skill`, loaded 2026-11-14 23:32Z):
  - totals **+0.0230 [+0.0115, +0.0349], loses**, rank x0.769;
  - spreads **+0.0080 [+0.0010, +0.0153], loses**, x0.981;
  - h2h +0.0057 [-0.0012, +0.0131], parity, x1.0.
- **It could see only the Saturday late slates.** The week's sim file was rewritten through the week. Only a file
  written before kickoff was gradable, so 3,485 of 6,467 quoted markets were refused (`sidecar_written_after_kickoff`).
- **#807 now keeps every write** (`<SYNDICATE_DATA_ROOT>/sim_history/ncaaf/`, on the fleet since the 2026-11-15
  01:44:01Z ff). Each game can be priced off the last write before its kickoff, which is the file the board was
  serving. Weeknight and early-Saturday games become gradable for the first time.
- **Coverage starts at week 12.** Read 2026-11-16 22:32Z, the archive holds two pairs:
  - `wk11.20261115T164612Z`, written after every week-11 game, so week 11 stays ungradable;
  - `wk12.20261116T062636Z`.
  Weeks 12, 13 and 14 (Saturdays 11-21, 11-28 and championship 12-05) are the first fully covered weeks.
- **The engine is unchanged.**
  - NCAAF has priced on `data/calibration/ncaaf_profile.json` version **`ncaaf-goal-line-refit-1`** since
    2026-08-27 (`600a753af`), before #805's first graded week. Read 2026-11-16 22:4xZ:
    - the fleet checkout (`dac4d49f8`) carries that version;
    - no fleet role sets `SYNDICATE_CALIBRATION_PROFILE_DIR` or `SYNDICATE_CALIBRATION_PROFILE_PATH_*`, in the
      render_env snapshots, `local_production.env` or the running processes.
  - #808's switches stay OFF for NCAAF ("no clean held-out"), and tonight's profile load is NFL-only.
  - The NFL re-grade's line "NCAAF ... its profile stays OFF" means those switches, not this profile.
  - #805's registry load changed rank only, never a probability.
  - This re-grade is therefore an out-of-sample test of #805's verdicts on the same engine, over a wider
    population.

## Population

NCAAF 2026 games kicking off **2026-11-17 00:00Z .. 2026-12-06 12:00Z**. A game is graded if it has all four of:
- (a) a pregame h1/h2/q1-q4 totals/spreads/h2h quote (`captured_at < commence_time`) in the fleet's date files
  `ncaaf_source/tracking/book_quotes/2026-11-16.jsonl.gz .. 2026-12-06.jsonl.gz`;
- (b) a sim block through production's bridge, from the LAST kept or current write strictly before kickoff
  (`--archive`);
- (c) a final ESPN college-football linescore for that game id;
- (d) **the same NCAAF profile over the whole window:** `ncaaf-goal-line-refit-1`, with no
  `SYNDICATE_CALIBRATION_PROFILE_DIR` or `_PATH_*` key on any fleet role.
  - Evidence: `git log` of `data/calibration/ncaaf_profile.json` on main and on the fleet checkout, and the fleet
    ff records in `.syndicate/deploys.md` over the window.
  - If the profile changes in the window, the games priced from writes before and after the change are reported
    apart and never pooled.
  - G1 then takes the `ncaaf-goal-line-refit-1` games only.

The window is set by kickoff, not by week number. The generator's week numbering for championship week does not
matter: the bridge's own rule (a pair whose ESPN event is dated within a day of kickoff) picks the week.

**Archive integrity.** In the role logs over the window, count `sim_history_kept=`, `unchanged` and
`sim_history_error=` per week. A week with any `sim_history_error=` is excluded BY NAME, because a missed write would
hand its games an older write than the board served. If the logs no longer cover the whole window, say so; the
week is then graded, with the gap stated.

**Expected size** (not a target): the wk11 write held 67 games, so about 65 a week plus about 10 championship games,
roughly 140 simmed games. The count-only run sets the real number.

## Method

Unchanged from #805, with `--archive`:
- Grader `scripts/ncaaf_segment_skill.py` at blob **`97b450918eee`** (on main since `281c809a6`). It imports
  `scripts/nfl_segment_skill.py` at blob **`020cb082b5a9`** unchanged.
- **If either blob differs on main at run time,** run the registered blobs (`git show <blob>`) and report the diff.
- Library code (the bridge, `probability_above`, `segment_actuals`) is origin/main at run time, which is production's
  own. Report any change to those modules since `281c809a6`.
- Market: each book's last pregame two-sided pair, de-vigged proportionally; the consensus (modal) line.
- Model: production's `probability_above` over the write's histogram.
- Unit: game x segment x market. Families: totals, spreads, h2h, each pooled over h1/h2/q1-q4.
- dBrier = Brier(model) - Brier(market); 95% CI by game-clustered bootstrap, 2,000 reps, **seed 804** (the
  registered default).
- Verdict: loses if the CI's lower bound > 0, beats if its upper bound < 0, else parity (stated with n).
- `established_loss_rel` = max(0, CI lower) / Brier(market), as #805's registry rule.
- Order: `--count-only` first (it reads no box), record the population, then the grade.
- PYTHONHASHSEED=0, Idle priority.

## Gates

**G1 — the verdict of record: weeks 12-14 alone.** Per family, dBrier, CI, verdict and `established_loss_rel`.
- #805's weeks 5-10 numbers are reported beside it.
- A pooled weeks 5-14 figure is reported too, as descriptive only. The two populations differ by construction (late
  Saturday only vs all slates), so the pool is not the verdict.

**G2 — was #805's population representative?** Reported, not gated. Split the graded games in two:
- A: kickoff after the week's LAST write, which #805's as-of rule would also have kept;
- B: the rest, gradable only through the archive (weeknight and early-Saturday games).
Report per-family dBrier for A and B, and B - A with a game-clustered bootstrap CI (2,000 reps, seed 807).

**G3 — engine read, reported, not gated.** Per segment: sim mean vs actual, the PIT outer-20% share, and quarter
shares (sim vs actual), beside #805's.

## Predictions, registered now

| # | prediction |
|---|---|
| P1 | G1 totals: **loses** (the CI's lower bound > 0), with the point estimate within ±0.015 of #805's +0.0230. |
| P2 | G1 spreads: the point estimate > 0 (verdict loses or parity). |
| P3 | G1 h2h: parity. |
| P4 | G1 totals: the model's calibration slope (logit fit beside the market) stays below 0.3, as #805's −0.03. |
| P5 | G2: no family's B - A CI excludes 0. |
| P6 | G3: the sim's q2 share is below the actual and its q3 share above (#808's shape, with #808's switches OFF for NCAAF). |

**Falsification of #805's registry verdicts:** a G1 family reads parity or better where #805 read loses, or loses
where #805 read parity.

## What the result is allowed to change

- **Nothing is changed by the run itself.** The run writes results here, plus the todo, the log and a deploys.md
  READING.
- **G1's figures are the candidate registry update** for the 18 `("ncaaf", ..., pregame)` entries in
  `measured_market_skill`. That is a code change and a load, the #805 recipe: a fleet ff, a claimed and drained
  refresh-worker TERM, and reload-web. The user decides after the read.
- **If P5 fails** (B differs from A), #805's verdict rested on an unrepresentative slice. That goes to the user with
  the G1 numbers.
- **Out of scope:** an NCAAF profile, meaning #808's switches on NCAAF. That arm belongs to lane
  `football-scenario-calibration`, and nothing here grades it.

## Data (copied read-only from the fleet at run time, never written back)

- Quotes: `~/syndicate-prod/data/ncaaf_source/tracking/book_quotes/2026-11-16.jsonl.gz .. 2026-12-06.jsonl.gz`
  (the date files only, not the `*_wk*.jsonl` files).
- Current writes: `~/syndicate-prod/data/ncaaf_source/data/smartsim2_{projections,segment_distributions}_2026_wk*.{csv,json}`.
- Kept writes: `~/syndicate-prod/data/sim_history/ncaaf/` (all files).
- Linescores: ESPN, cached to `linescores.json` in the run directory.
- Run directory: `C:\tmp\ncaaf_seg_regrade\`, a new one. `C:\tmp\ncaaf_seg\` stays #805's.

---

## RESULTS — run 2026-12-07 ~10:00-10:10 AM CST (scheduled task `ncaaf-segment-regrade-805`, lane `ncaaf-segment-regrade-805`, session a2aedafc)

Read-only. Nothing on the fleet was written, nothing was loaded, `measured_market_skill` is untouched.
Run directory `C:\tmp\ncaaf_seg_regrade\` (`result.json`, `result.obs.json`, `g2.json`, `g2.py`, the copy and
check scripts). Idle priority, PYTHONHASHSEED=0.

### Preconditions

- **(d) profile — HELD as written.** `data/calibration/ncaaf_profile.json` last changed `600a753af` (2026-08-27)
  on origin/main AND on the fleet checkout `~/Syndicate` (HEAD `ca54610be` at the read); version on the fleet disk
  `ncaaf-goal-line-refit-1`. Key `SYNDICATE_CALIBRATION_PROFILE_DIR` / `_PATH_*`: 0 in `fleet_env/web.json`,
  `fleet_env/refresh-worker.json`, `fleet_env/live-odds-worker.json` and `local_production.env`;
  `~/syndicate-prod/render_env/` holds no json (moved to `fleet_env/` 11-17); 0 of 7 readable fleet python
  processes carry it. No profile change in deploys.md over the window. No split needed.
- **NOT covered by (d), reported: an NCAAF ENGINE change inside the window.** deploys.md 2026-12-05 01:54:17Z
  (7:54 PM CST 12-04): `d61b48a84`, neutral-site symmetrisation ON (lane `ncaaf-schedule-refresh`), and a hand
  re-run of week 14 at 01:55Z. The registration's "the engine is unchanged" premise therefore does not hold for
  week 14's neutral-site games. 6 graded games were priced off the 12-05 01:55Z write (Texas-Georgia,
  Toledo-Buffalo, UCLA-Indiana, Wake Forest-Miami: symmetrised; NDSU-New Mexico, North Texas-UTSA: campus games,
  byte-identical rows per that entry). The registration names no rule for this, so G1 below is AS REGISTERED
  (all 145 games). A sensitivity without those 6 games, **descriptive and NOT registered**, changes no verdict:
  totals +0.0185 [+0.0077, +0.0306], spreads +0.0070 [−0.0006, +0.0146], h2h +0.0096 [+0.0023, +0.0173]
  (139 games, seed 804).
- **Archive integrity.** Role logs (`refresh-worker.log` .. `.log.5`) reach back only to **2026-11-30 23:58Z**:
  week 14 is covered (5 × `sim_history_kept=unchanged` 12-01..12-06, 0 `sim_history_error=`); **weeks 12 and 13
  are not covered by any surviving log** and are graded with that gap stated (deploys.md 11-17 06:38Z and 11-18
  06:37:28Z readings had 0 errors through 11-18). 0 `sim_history_error=` lines in every log that exists. No week
  excluded. The two week-14 writes at 12-05 01:33Z and 01:55Z have no `sim_history_kept=` line in the role log
  (the 01:55Z one is the hand re-run above).
- **Grader blobs — as registered.** `git ls-tree origin/main`: `scripts/ncaaf_segment_skill.py` 97b450918eee…,
  `scripts/nfl_segment_skill.py` 020cb082b5a9…. No substitute needed.
- **Library changes since `281c809a6`:** `ncaaf/oddsapi_lines.py` (`4bfaa108a`, quote-shard streaming for the line
  index; `resolve_team`, the one function the grader imports from it, is outside the diff) and
  `shared/football_segment_distributions.py` (`0a60d9e0a`, order-insensitive archive dedupe; `sim_history_names`
  unchanged). `ncaaf/segment_projections.py`, `ncaaf/game_projections.py`, `shared/segment_actuals.py`: no change.
- **Team registry:** the fleet's `ncaaf_team_registry_snapshot.csv` copied read-only and pointed at with
  `SYNDICATE_NCAAF_SOURCE_ROOT` (the worktree has no `data/`); sha `cceced97`, the same as #805's.

### Population (count-only first, then the grade)

- Quotes: 12 date files exist of 2026-11-16..12-06 (absent on the fleet: 11-16, 11-22, 11-23, 11-25, 11-29,
  11-30, 12-01, 12-03, 12-06). 150 quoted events, kickoffs 11-17 23:08Z .. 12-06 01:16Z: **0 outside the window,
  nothing filtered.**
- Count-only: 2,633 segment markets quoted over 149 games; refused `no_projection_pair` 29; **eligible 2,604
  markets / 145 games**. The grade then refused 127 more as `push`: **2,477 observations, 145 games**, kickoffs
  2026-11-17 23:00Z .. 2026-12-06 01:00Z (Tue 11-17 5:00 PM CST .. Sat 12-05 7:00 PM CST).
- Week of pricing: wk12 66 games (all off the 11-17 06:31Z write), wk13 69 (31 off 11-22 15:21Z, 38 off
  11-28 18:27Z), wk14 10 (4 off 11-30 16:05Z, 6 off 12-05 01:55Z).
- Slot (CST): weeknight 33, Saturday before 2:30 PM 51, Saturday 2:30 PM or later 61.
- Expected ~140; got 145.

### G1 — verdict of record, weeks 12-14 (seed 804, 2,000 reps)

| family | lines | games | Brier model | Brier market | dBrier [95% CI] | verdict | established_loss_rel | #805 weeks 5-10 (registry) |
|---|---|---|---|---|---|---|---|---|
| totals | 869 | 145 | 0.2648 | 0.2483 | **+0.0165 [+0.0062, +0.0280]** | **loses** | 0.02477 | +0.0230 [+0.0115, +0.0349] loses, 0.04617 |
| spreads | 866 | 145 | 0.2563 | 0.2496 | +0.0067 [−0.0008, +0.0140] | **parity** | 0 | +0.0080 [+0.0010, +0.0153] loses, 0.00387 |
| h2h | 742 | 145 | 0.2274 | 0.2175 | **+0.0098 [+0.0025, +0.0169]** | **loses** | 0.01163 | +0.0057 [−0.0012, +0.0131] parity, 0 |
| all | 2,477 | 145 | 0.2506 | 0.2396 | +0.0111 [+0.0054, +0.0169] | loses | | +0.0125 [+0.0069, +0.0186] loses |

**Calibration (logit fit of the outcome on logit(market) + logit(model), the grader's own):**

| family | model weight | model calibration slope | market calibration slope | #805 (w / slope) |
|---|---|---|---|---|
| totals | −0.025 | **0.044** | 1.557 | −0.075 / −0.028 |
| spreads | +0.102 | 0.171 | 0.553 | +0.008 / 0.182 |
| h2h | −0.112 | 0.677 | 1.002 | +0.12 / 0.723 |

Segment alone (descriptive): totals h1 +0.0346 [+0.0118, +0.0601] and q1 +0.0310 [+0.0135, +0.0495] lose;
spreads q2 +0.0174 [+0.0032, +0.0302] and h2h q2 +0.0173 [+0.0040, +0.0314] lose; every other segment parity;
only totals q4 (−0.0040), spreads q1 (−0.0079) and h2h q1 (−0.0040) have a point estimate in the model's favour.

**Weeks 5-14 pool: COULD NOT BE BUILT.** #805's observations (`C:\tmp\ncaaf_seg\result.obs.json`) are gone; that
directory holds only `envread.sh`, `find.sh`, `logread.sh`. Not substituted (a re-run of #805 would be a new grade).

**Falsification rule:** met for TWO families. Spreads reads parity where #805 read loses; h2h reads loses where #805
read parity. Totals agrees. `established_loss_rel` differs in all three (totals 0.04617 → 0.02477, spreads
0.00387 → 0, h2h 0 → 0.01163).

### G2 — was #805's population representative? (reported, not gated; seed 807, 2,000 reps)

A = kickoff after the week's last write (the current file's `generated_at`: wk12 11-22 07:12:58Z, wk13 11-28
18:27:36Z, wk14 12-06 02:00:11Z); B = the rest. **A = 38 games, all week 13** (27 Saturday-late, 11
Saturday-early); week 12's last write came after every week-12 game and week 14's after every week-14 game, so
B = 107 games (33 weeknight, 40 Saturday-early, 34 Saturday-late).

| family | A dBrier [CI] (38 g) | B dBrier [CI] (107 g) | B − A [95% CI] |
|---|---|---|---|
| totals | +0.0119 [−0.0089, +0.0364] | +0.0181 [+0.0063, +0.0302] | +0.0061 [−0.0203, +0.0315] |
| spreads | −0.0019 [−0.0169, +0.0142] | +0.0097 [+0.0020, +0.0178] | +0.0117 [−0.0070, +0.0294] |
| h2h | +0.0003 [−0.0152, +0.0171] | +0.0133 [+0.0060, +0.0206] | +0.0129 [−0.0063, +0.0306] |

B − A bootstrap: A's and B's games resampled independently each rep from one `random.Random(807)` (B drawn first).
No CI excludes 0. Every point estimate has B worse than A, but A is one Saturday (38 games) and the CIs are wide.

### G3 — engine read (reported, not gated; 145 games)

| segment | sim mean | actual | bias [95% CI] | PIT outer-20% | #805: bias, PIT |
|---|---|---|---|---|---|
| full | 50.9 | 51.9 | −1.0 [−3.5, +1.6] | 0.30 | −1.3, 0.37 |
| h1 | 24.6 | 25.8 | −1.2 [−2.9, +0.7] | 0.28 | −1.3, 0.37 |
| h2 | 26.3 | 26.1 | +0.2 [−1.5, +1.8] | 0.26 | −0.0, 0.29 |
| q1 | 10.9 | 10.6 | +0.4 [−0.8, +1.5] | 0.28 | +0.7, 0.27 |
| **q2** | **13.7** | **15.2** | **−1.5 [−2.8, −0.2]** | 0.24 | −2.0, 0.27 |
| q3 | 12.0 | 11.2 | +0.8 [−0.3, +1.9] | 0.24 | +0.5, 0.26 |
| q4 | 14.2 | 14.1 | +0.0 [−1.3, +1.2] | 0.23 | −0.1, 0.27 |

Quarter shares (sim / actual): q1 0.215 / 0.204, **q2 0.269 / 0.293**, **q3 0.236 / 0.216**, q4 0.278 / 0.272
(#805: q2 0.269 / 0.301, q3 0.236 / 0.221). Same shape; the outer-20% PIT shares are closer to 0.20 than #805's.

### Predictions

| # | prediction | result | |
|---|---|---|---|
| P1 | totals loses, point within ±0.015 of +0.0230 | loses, +0.0165 (0.0065 away) | **HELD** |
| P2 | spreads point > 0 | +0.0067 (parity) | **HELD** |
| P3 | h2h parity | **loses**, CI [+0.0025, +0.0169] | **FAILED** |
| P4 | totals model calibration slope < 0.3 | 0.044 (model weight −0.025) | **HELD** |
| P5 | no family's B − A CI excludes 0 | none excludes 0 | **HELD** |
| P6 | sim q2 share < actual, q3 share > actual | q2 0.269 < 0.293; q3 0.236 > 0.216 | **HELD** |

### What this changes

Nothing by itself. G1 differs from the 18 `("ncaaf", …, pregame)` registry entries: spreads loses → parity
(rank x0.981 → x1.0), h2h parity → loses (x1.0 → a penalty), totals loses at a smaller loss (0.04617 → 0.02477).
Updating the registry is a code change plus a load (the #805 recipe), and since it moves board rank it is likely a betting change (window rules apply); it is the user's call.
P5 held, so #805's slice was not shown unrepresentative.
