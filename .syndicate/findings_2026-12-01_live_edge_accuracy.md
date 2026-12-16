# Live MODEL != LINE edge accuracy, 2026-11-17..11-30 (lane `live-edge-accuracy`, todo `#882`)

Read-only. Betting change: **no**. Written 2026-12-01 ~8 PM CST.

## What was built

`scripts/live_edge_accuracy.py` (+ `tests/test_live_edge_accuracy.py`, 10 tests). It reads the fleet's
live game-line ledgers (`<sport>_source/data/live_gameline_ledger/*.jsonl`, v >= 7) and rebuilds the
rail's own flag: |model - no-vig fair| >= 3 pp on a quote <= 120 s (`intelligence.html`
`liveRowFreshEdge`). Each flag is graded once, at first sighting per (game, segment, market, line,
side), against ESPN finals through `population_outcomes_espn.EspnPopulationSettler`'s team join.
Cells: sport x market (ML / spread / total, alternates apart) x edge size x game phase x quote age.
95% CIs are bootstrapped over GAMES; under 20 games a cell is UNMEASURED.

It differs from `layer2_rail_flag_grade.py` (layer2-rail-monitor): that grades what the page SHOWED
on one day; this grades every line the model priced, over any window. The page's stale-state hold
and age-now check are not visible in the ledger, so this population is a superset of the rail's.

**The #780 pre-registered cell stays blind**: NCAAB full-game totals at >= 20 pp are never
outcome-read here (112 first sightings withheld; `--include-prereg-780` only after that lane grades).

Inputs: fleet ledgers copied 2026-12-01 ~7 PM CST to `C:\tmp\live_edge_accuracy\ledgers` (11-17..11-30;
NBA 13 files, NCAAB 14, WNCAAB 14, NFL 8, NCAAF 9, NHL 12, soccer 11). Outputs:
`C:\tmp\live_edge_accuracy\out_1117_1130.{md,json}`, graded flags `flags_1117_1130.jsonl` (70,776).

## Coverage (what rests on what)

| sport | first-sighting flags | graded | games | not graded |
|---|---|---|---|---|
| NBA | 30,527 | 30,247 | 98 | 280 pushes |
| NCAAB | 34,453 | 34,062 | 600 | 182 game_not_found, 112 prereg-blind, 97 pushes |
| WNCAAB | 6,423 | 6,422 | 148 | 1 |
| NFL | 45 | 45 | 27 | ML only; ledger carries no clock (phase unknown) |
| NCAAF | 11,097 | **0** | - | all `team_unresolved` (ESPN registry join fails on ledger names) |
| NHL | 186 | **0** | - | no finals source in the settler |
| soccer | 4,193 | **0** | - | no finals source in the settler |

## Results (hit - fair = did the flagged side beat the book's no-vig price; hit - model = calibration)

A -110 bet needs about +2.4 pp over the no-vig fair to break even. These are 2 weeks and ~25 cells
read at once: treat every positive cell as a hypothesis to pre-register, not a proven edge.

| cell (full game) | flags | games | hit - fair pp [95% CI] | hit - model pp [95% CI] |
|---|---|---|---|---|
| NBA ML | 193 | 98 | +0.7 [-0.7, +2.2] | -5.8 [-7.3, -4.3] |
| NBA spread | 4,086 | 98 | +0.5 [-2.5, +3.4] | -7.0 [-9.8, -4.2] |
| NBA total | 4,554 | 98 | -0.5 [-4.1, +3.4] | -7.5 [-11.3, -3.5] |
| NBA alt total | 11,685 | 98 | -2.2 [-3.7, -0.9] | -13.9 [-15.4, -12.5] |
| NCAAB ML | 967 | 543 | +0.5 [-0.5, +1.4] | -5.8 [-6.7, -4.8] |
| NCAAB spread | 17,088 | 600 | +2.2 [+1.2, +3.2] | -5.8 [-6.9, -4.8] |
| NCAAB total (< 20 pp) | 16,007 | 597 | +3.6 [+1.6, +5.6] | -2.4 [-4.4, -0.3] |
| WNCAAB spread | 3,281 | 144 | +2.5 [+0.6, +4.3] | -7.6 [-9.6, -5.6] |
| WNCAAB total | 2,998 | 129 | +7.1 [+3.5, +11.0] | -1.5 [-5.5, +2.6] |

1. **The model is over-confident in every sport and market** (its side probability exceeds the hit
   rate by 2-14 pp), worst on NBA alternates and on the biggest gaps (12 pp+: -11 to -20 pp). The
   direction is often right; the size is overstated. That is a stake-sizing and calibration problem
   before it is a feature problem.
2. **NBA has no edge in any main market** over two weeks; the line beats the model on NBA alt totals.
   The one NBA exception is the closing phase (last 10% of regulation): spreads +12.4 [+6.4, +18.6],
   70 games, and it holds on quotes <= 30 s (+13.5 [+4.8, +22.5], 50 games).
3. **College is where the edge lives, and it grows late in the game.** NCAAB totals closing phase
   +10.8 [+7.3, +14.5] (398 games), and on quotes <= 30 s +14.5 [+9.9, +19.7] (244 games), so it is not
   the stale-quote artefact #780 found. It is mostly OVERS: NCAAB late overs +14.4 [+10.1, +19.2]
   (354 games), late unders +4.8 [+0.7, +8.8]. That points at end-game free-throw scoring the market
   under-prices and the engine's end-game fouling captures.
4. **Game shape matters.** NCAAB totals late with a 13+ point margin +11.6 [+7.7, +15.5] (249 games);
   WNCAAB totals early/mid with a 13+ margin +11.9 [+5.1, +18.7] (91 games), driven by UNDERS
   (WNCAAB unders late +16.7 [+7.5, +26.2], 93 games; overs ~0). Blowout scoring is where model and
   market part, in opposite directions by league.
5. **ML is flat everywhere** (no sport's ML cell clears 0), and NCAAB ML mid-game the line beats the
   model (-7.6 [-14.2, -1.1], 129 games).

## Optimization features: proposed (none built, none loaded; each is the user's call)

Order = expected value per unit of work, given the readings above.

- **O1. Per-cell confidence shrink (calibration, no new data).** Every cell reads over-confident;
  #847's per-cell calibration (`cell_calibration.py`, `SYNDICATE_CELL_CALIBRATION_RAIL`) is the
  mechanism. Feed it sport x market x phase x edge-size cells and re-check that this tracker's
  hit - model CI covers 0 afterwards. Owner: layer2-rail-monitor / product-optimization-program.
  A betting change if it touches staking; display-only if it only changes the rail's flag.
- **O2. Phase gating of the flag.** Early-game flags carry no edge anywhere; late/closing college
  flags do. Weighting or showing flags by phase is a rail change (display) before it is a staking one.
- **O3. Flag context capture (read-only, the prerequisite for every data feature).** Join each graded
  flag, at its `recorded_at`, to ESPN play-by-play for: live pace (possessions vs the pregame
  expectation), team FG% / 3P% vs season (shooting luck), team fouls and bonus status, players in
  foul trouble (PF >= 2 in H1 / 4+ late), current scoring run, and lead changes. Then measure which
  of these explain the flag's hit - fair residual. Nothing in the ledger carries them today. This is
  the step that turns "game shape, trends, momentum, pace, FG%, bonus, foul trouble" into numbers.
- **O4. College bonus mechanism.** `docs/ai_context/ncaab_live_tier.md` says the college engine has no
  team-foul bonus while second halves score +8.0 more than first; finding 3 (late overs) is the market
  side of the same effect. Add the 1-and-1 / double bonus (LeagueRules already has the thresholds),
  then RE-FIT the rates that were absorbing it (model engine standard: mechanism vs estimator).
- **O5. Blowout / garbage-time shape** (finding 4): bench-minutes and pace change at large margins,
  per league; measure with O3 first.
- **O6. Momentum: test, don't assume.** NBA's own finding (`findings_2026-10-09_nba_live_situation_targets.md`)
  measured no total pace persistence beyond the pregame total. O3 tests runs against the residual
  before any mechanism is added.
- **Other sports:** NCAAF needs the ESPN team join fixed for ledger names (11,097 flags ungradable);
  NHL and soccer need a finals source; NFL rows carry no clock. Fix the instrument before reading them.

## Owed

- Re-run weekly (the script is fast: ~2 min for 14 days); compare windows, never pool across a
  betting-change load (#821 F1 grade 12-06/07, the 12-08 window batch).
- NCAAF finals join; NHL / soccer finals source; NFL phase.

## 2026-12-02 update: rail-shown join and play-by-play context (O3 BUILT) `[user 12-02 "proceed with next steps"; "that should be feeding all your work"]`

Window 11-17..12-01 (one more day). Inputs: the fleet ledgers, the Rail Watch shown flags
(`C:\tmp\railmon\readings\flags.jsonl`), and the ESPN play-by-play for 909 basketball games (1 had no
play-by-play). Outputs: `C:\tmp\live_edge_accuracy\out_1117_1201.{md,json}`,
`ctx_1117_1201.{md,json}` and `ctx_flags_1117_1201.jsonl`. Copies for the owners dashboard:
`C:\SyndicateProd\owner_watch\inputs\live_edge_{accuracy,context}_latest.*`. The source map for every
lane is `.syndicate/dashboard_data_sources.md`.

### Shown on the rail vs priced but never shown

The join:
- 7,533 unique shown flags; 5,814 keyed to a graded game, 3,848 matched to a ledger flag.
- 1,581 sit on games the ledger did not grade: NCAAF / NHL / soccer.
- 1,966 keyed flags have no ledger flag, because the rail's calibrated number crossed 3 pp where the ledger's did not, or the line differs.
- "Not shown" is mostly "the ~20-min monitor never sampled it", not a rail refusal.

| cell (full game) | shown: flags / games, hit - fair | not shown: hit - fair |
|---|---|---|
| NCAAB ML | 286 / 253, **+9.0 [+4.1, +13.6]** | -2.6 [-4.5, -0.8] |
| NCAAB spread | 1,059 / 529, +3.5 [-0.0, +6.8] | +2.2 [+1.2, +3.1] |
| NCAAB total | 1,447 / 592, +3.5 [+0.3, +6.8] | +3.8 [+2.0, +5.7] |
| WNCAAB total | 217 / 103, +8.6 [+1.8, +15.9] | +7.0 [+3.7, +10.5] |
| NBA spread / total | 176 / 78 and 295 / 101, both ~0 | ~0 |

What this shows:
- **The rail's extra filters matter for NCAAB moneyline:** the ML flags it showed beat the line, and the ones it didn't trailed it. The filters are the stale-state hold, the age-now ceiling and the per-cell calibration (#847).
- Everywhere else, shown and not-shown read the same.

### What in-game conditions move a flag's result (positive = the flag is WITH the condition)

About 150 cells were read at once, so roughly 7 will clear 0 by chance. Below are the ones with tight intervals and a story the other cuts support. Each is a lead to pre-register, not a result.

| condition | cell | flags / games | hit - fair pp [95% CI] | against it |
|---|---|---|---|---|
| **Teams in the bonus, over flagged** | NCAAB total, 2 teams in bonus | 733 / 303 | **+13.7 [+8.6, +18.5]** | overs with 0 in bonus +2.8 [-1.8, +7.9] |
| same | NCAAB total, 1 team in bonus | 611 / 265 | +12.8 [+6.5, +19.2] | |
| **Bonus, under flagged** | WNCAAB total, 1 team in bonus | 277 / 85 | +18.3 [+8.7, +28.2] | WNCAAB overs ~0 in every bonus state |
| **Flag goes with the last 2 min's scoring burst** | NCAAB total, run_2min high | 4,685 / 592 | **+9.6 [+7.5, +11.7]** | low +1.2 [-2.0, +4.6] |
| same | WNCAAB total, run_2min high | 838 / 126 | +12.8 [+7.6, +18.2] | |
| **Flag goes with the scoring pace** | NCAAB total, possession pace high | 5,399 / 570 | +6.6 [+3.3, +10.3] | low +1.5 [-2.4, +5.2] |
| same | WNCAAB total, scoring pace vs line high | 938 / 118 | +12.0 [+5.5, +18.7] | low +0.8 |
| **ML: backing the leader / the better-shooting team** | NCAAB ML, flagged team leading 3+ | 400 / 367 | +3.9 [+0.5, +7.6] | trailing -5.1 [-9.5, -0.5] |
| same | NCAAB ML, eFG diff high | 190 / 189 | +7.8 [+2.4, +13.0] | low -4.9 [-10.5, +0.7] |
| **NBA spread: backing the trailing team** | margin for flag < 1 | 1,347 / 106 | +7.8 [+2.5, +13.1] | leading 9+: -5.1, over-confident -13.9 |
| Free throws already going against the flagged team | NCAAB spread, FT-rate diff low | 5,262 / 603 | +5.3 [+2.1, +8.4] | high -0.5 [-3.7, +2.9] |

**Not supported:**
- **Foul trouble** moves nothing that clears noise in any sport.
- **Lead changes** (back-and-forth games) move nothing either.
- **Hot shooting on totals** (eFG vs league) moves NCAAB/NBA totals within noise. WNCAAB unders do best when shooting is COLD, +10.8 [+2.9, +19.4], which is pace/regression, not a shooting edge.

**Reading.**
- In college totals the model beats the line most when free throws are coming and when scoring has just accelerated. The market is slow to price bonus free throws and a fresh scoring burst; the engine's end-game fouling captures some of it.
- So the edge is a **timing / state-freshness** edge as much as a model edge. That fits #780's caution, and the stale-state hold the rail already applies.
- In college ML the model over-rates comebacks and cold-shooting teams (O1-type over-confidence, concentrated on trailing teams).
- In the NBA, big-lead spread flags are where the over-confidence lives.

### Next (each the user's call; none is a betting change until it touches a live flag or stake)

- **O2 refined:** show or weight the rail's college totals flags by bonus state and recent run, and NCAAB ML flags only when the flagged team leads. Pre-register these on 12-02..12-15 games before any change.
- **O4 confirmed as the top engine lead:** the college bonus mechanism. Bonus-state overs are the single biggest cell.
- **O6 (momentum) gets a narrow form:** a 2-minute scoring run, on totals, in college. Test it in the engine only together with the bonus, because both are free-throw and possession effects.
- **Foul trouble: not worth building now** (no signal).

## PRE-REGISTERED 2026-12-02 9:25 AM CST (pushed 15:25:19Z, `3e31abb39`), before any 12-02 game finished `[user 12-02 "proceed" to "Pre-register the bonus, 2-minute-run and ML-leader rules on 12-02 to 12-15 games before changing anything"]`

The rules, population, thresholds and verdict logic are fixed in `scripts/live_edge_prereg_1202.py`, with tests in `tests/test_live_edge_prereg_1202.py`.
- **Window:** Central slate dates 12-02..12-15.
- **Grade:** graded ONCE on or after 12-16. The script refuses an earlier grade; `--count-only` prints no outcome.
- **Verdict per rule:**
  - THIN under the rule's minimum games.
  - PASS if the 95% game-bootstrap lower bound is > 0 AND the point is >= +2.4 (the -110 break-even).
  - FAIL if the upper bound is < +2.4.
  - OPEN otherwise.

| rule | population (full game, flags as the tracker defines them) | min games | training read 11-17..12-01 |
|---|---|---|---|
| R1 | NCAAB totals, OVER flags with >= 1 team in the bonus | 100 | +13.3 [+9.1, +17.4], 429 games |
| R2 | WNCAAB totals, UNDER flags with >= 1 team in the bonus | 30 | +18.8 [+9.8, +27.6], 93 games |
| R3 | NCAAB + WNCAAB totals, flags WITH the 2-min scoring run (run_2min >= 1.5) | 100 | +10.3 [+8.3, +12.4], 716 games |
| R4 | NCAAB ML, flags on a team leading by 3+ | 100 | +3.9 [+0.3, +7.6], 367 games |
| R5 | NBA spreads, flags on a team trailing or level (margin < 1) | 30 | +7.8 [+2.4, +12.8], 106 games |

The training reads were selected from about 150 cells, so they are optimistic by construction. A PASS changes nothing by itself: using a rule on the rail or in staking is a separate change, the user's call, and it loads only in a betting-change window.

**How to grade on 12-16:**
1. Copy the fleet ledgers for 12-02..12-15 (`C:\tmp\live_edge_accuracy\pull.sh`, with dates widened).
2. Run `live_edge_accuracy.py --start 2026-12-02 --end 2026-12-15 --rail-flags ... --flags-out F`.
3. Run `live_edge_context.py --flags F --context-out C`.
4. Run `live_edge_prereg_1202.py --context C --json-out ...`.
5. Record the verdicts here and in todo #882.

## 2026-12-02: SELECTION, NOT CALIBRATION -- every priced row graded at the same state `[basketball-owner's caveat, 12-02: "grading only flagged rows mixes selection (winner's curse) with calibration"]`

**Method.** Same window (11-17..12-01) and same first-sighting rule, but `--min-edge-pp 0`: every priced line is graded on the side the model leaned. That is 92,338 graded first sightings. Output: `C:\tmp\live_edge_accuracy\all_rows_1117_1201.{md,json}`.

The table gives hit - model in pp, full game, by the size of the model's gap to the fair:

| cell | 0-1 pp | 1-3 pp | 3-5 pp | 5-8 pp | 8-12 pp | 12 pp+ |
|---|---|---|---|---|---|---|
| NBA spread | -2.1 | -2.9 | -3.9 | -4.1 | -12.1 | -9.1 |
| NBA total | -1.9 | -0.8 | -2.9 | -10.9 | -11.6 | -14.7 |
| NCAAB spread | -0.2 | -0.4 | -2.9 | -5.9 | -7.7 | -12.2 |
| NCAAB total | +1.2 | -0.4 | -1.6 | -4.3 | -5.8 | -7.5 |
| WNCAAB spread | -4.8 | -1.0 | -3.3 | -5.4 | -8.9 | -11.3 |
| WNCAAB total | +0.8 | +1.3 | +1.2 | -0.4 | -6.1 | -12.0 |

**Reading.**
- Where the model nearly agrees with the line, it is CALIBRATED: hit - model is within noise of 0 in every 0-3 pp cell except NBA spread 1-3 at -2.9 [-5.8, +0.0].
- The shortfall grows steadily with the gap. So the over-confidence is SELECTION: the model's biggest disagreements are disproportionately its own errors.
- It is not a uniform calibration offset. A flat shrink of every probability would be the wrong fix.
- The fix is a shrink of the GAP toward the fair, growing with its size. That is #847's per-cell k (O1), and it agrees with basketball-owner's 12-02 reading: the live width is about right, and the over-confidence sits in the mean's distance from the line.

**Hit - fair stays positive at large gaps in college,** so the direction is right and the size is overstated:
- NCAAB spread 12 pp+: +4.4 [+1.7, +7.1]
- NCAAB total 12 pp+: +7.1 [+0.4, +14.2]
- WNCAAB spread 12 pp+: +7.0 [+1.5, +12.3]

The implied gap multiplier k = (hit - fair) / (model - fair):
- NCAAB spread 12 pp+: about 0.27
- NCAAB total 12 pp+: about 0.5
- NCAAB total 3-5 pp: about 0.6
- NBA: about 0 in every cell, which means no measured edge.

These are rough, so FIT them with #847's fitter rather than read them off.

**NBA:** there is no edge at any gap size over 106 games, and the shortfall grows with the gap. The NBA live re-sim's disagreements with the line should be shrunk almost entirely to the market until something changes.

## 2026-12-02: does #835 (12-08 item H) keep the NCAAF totals edge? YES, on the 107 games it can be tested on `[football owner's ask via the coordinator]`

**Method.** I re-scored every priced NCAAF full-game totals line, first sighting per (game, line, side), from the tracker's `--min-edge-pp 0` run over 11-17..12-01. The script is `C:\tmp\live_edge_accuracy\rescore_835.py`, with a copy in the #835 kit as `C:\tmp\t835\rescore_835_live_edge.py`.
- **#835's inputs** per game come from that lane's own kit: C (the close) and E0 (the kickoff re-sim) in `ledger_inputs_2026-11-21.json` / `_11-28.json`.
- **Pricing** is the kit's normal twin, `ledger_eval.py`: c = m + (C - E0)(1 - e), k ramps 1.2 -> 1.6 over 50-95%, sd = 0.61 + 12.82 sqrt(1 - e), join k = 1. States at e >= 0.95 are dropped, as the kit does.
- **Production** is the served P (the #780 k).
- **Population and scope:** a flag is the rail's rule (>= 3 pp, quote <= 120 s), on the same states and the same ESPN finals for both arms. The 107 games are the two Saturdays the kit covers. 1,336 line-states on other days have no C / E0 and are not scored.

| arm | flags | games | hit - fair pp [95% CI] | hit - model pp [95% CI] | mean gap |
|---|---|---|---|---|---|
| production today | 2,955 | 107 | +10.9 [+6.3, +15.3] | +0.2 [-4.5, +4.7] | 10.6 |
| **#835 anchor + widen, join k 1** | **3,543** | **107** | **+11.0 [+7.4, +14.6]** | -3.3 [-6.9, +0.3] | 14.3 |

**By gap, #835:**
- 3-5 pp: +2.7
- 5-8 pp: +3.5
- 8-12 pp: +11.3 [+5.7, +16.9]
- 12 pp+: +18.0 [+13.2, +22.5], over-confident -6.3

**By phase, #835:**
- early +9.1
- mid +13.8
- late +9.5, against production's +4.4
- closing +25.6

**Reading:**
- #835 keeps the edge: same size, a slightly tighter interval, 20% more flags, and a better late game.
- It reads a little over-confident at 12 pp+, which the rail owner's gap k would handle. Note that the gap k was fitted on production's numbers, so it must be re-fitted on #835's numbers before both load.
- Not tested: weekday games, and anything after 11-28.

## REGISTERED 2026-12-02, for the football owner's ask (1)

- Every NCAAF grade from this tracker is split at the #835 load (the 12-08 window, 2-7 AM CST): pre-load and post-load populations are never pooled.
- **Bowls are pre-registered as post-#835** (if it loads; if not, as production).
- **R6:** NCAAF full-game totals flags, by the tracker's default rule, on slate dates from the load through the last bowl.
- **Verdict:** R1-R5's logic in `scripts/live_edge_prereg_1202.py` (PASS: 95% game CI > 0 and point >= +2.4; FAIL: upper < +2.4), with a 30-game minimum. Graded once, after the last bowl.

## 2026-12-02: football play-by-play context (`scripts/live_edge_context_football.py`)

**Coverage.** 11,065 graded NCAAF and NFL flags, 11-17..12-01, from 162 games. 0 games lacked play-by-play.
- NCAAF flags are placed at the ledger's game clock.
- NFL flags are placed by wallclock (45 flags): NFL ledger rows carry no game state, and they are ML only.
- Output: `C:\tmp\live_edge_accuracy\ctx_fb.{md,json,jsonl}`.

**NCAAF totals (+9.7 [+6.6, +12.7], 135 games): the edge does not depend on the game situation.** It is positive in every bucket of:
- scoring pace
- play pace
- yards per play
- field position
- down

The strongest bucket is flags going with a hot scoring pace, +14.2 [+8.7, +19.3]. Taken with the #835 re-score, this is a CENTRE edge: the engine's level against the market's. It is not a situational one, so no football feature is proposed for totals.

**NCAAF spreads (+5.2 [+2.6, +7.8]): backing the team that is behind, or that has played worse, beats the line.**

| bucket | hit - fair pp [95% CI] | games |
|---|---|---|
| flagged team trailing | **+13.6 [+7.0, +20.4]** | 134 |
| flagged team leading by 6+ | +0.2 [-6.7, +7.1], over-confident -9.6 | 133 |
| flagged team out-gained (yards per play diff low) | +11.5 [+2.6, +19.2] | 127 |
| flagged team out-gaining (high) | -0.1 [-7.5, +7.5] | 128 |
| opponent in the red zone right now | +13.3 [+5.8, +20.8] | 107 |

**The same shape as NBA spreads.** There, backing a team trailing or level reads +7.8 [+2.5, +13.1] (R5). The market over-reacts to the scoreboard and the box score; the model's regression toward the pregame strengths is right.

**NCAAB moneyline is the exception:** there the model over-rates comebacks (R4).

**Moneyline is flat in both football sports.** NFL is too thin to read (45 flags).

**R7, registered 2026-12-02 (before any bowl):**
- **Population:** NCAAF full-game spreads flags on a team trailing (margin_for_flag < 0), by the tracker's default rule.
- **Window:** slate dates from the #835 load through the last bowl. If #835 does not load, from 12-08.
- **Verdict:** R1-R5's verdict logic, with a 30-game minimum.
- **Grade:** once, after the last bowl, beside R6.

## 2026-12-02: soccer graded (the soccer owner's finals, PR #145 `scripts/soccer_live_finals.py`)

- **Coverage:** 3,851 of 4,213 soccer first-sighting flags graded, 11-17..12-01; 362 are pushes. A two-way h2h draw settles as "home did not win" (DRAW_IS_A_REAL_OUTCOME).
- **Soccer is paper-only.**

| cell | flags / games | hit - fair pp [95% CI] | hit - model pp |
|---|---|---|---|
| ML | 336 / 191 | -0.1 [-2.1, +1.9] | -9.3 |
| spread | 1,874 / 191 | +4.3 [+1.9, +6.9] | -13.5 |
| total | 1,641 / 195 | +4.6 [+1.7, +7.5] | -10.2 |

- **The most over-confident sport:** at 12 pp+ the model overstates by 15-20 pp.
- **Weaker on the freshest quotes** (<= 30 s): spread +4.2 [-0.3, +8.8], total +2.6 [-1.4, +6.8]. Part of the soccer edge is stale prices.
- **Phase reads `unknown`:** soccer ledger rows carry no period / clock and no `progress_fraction`, which is an instrument gap.
- **The daily task** now refreshes the soccer finals and grades soccer. It also writes the football context (`live_edge_context_football_latest.*`).
- **Soccer phase, 2026-12-02 (from the soccer owner's key-event clock, `SoccerFinals.progress`, PR #145 389dd3f74):** 3,847 of 3,851 graded flags now carry a phase. The soccer edge is a LATE-match edge:

| market | late (70-90% played) | early | mid |
|---|---|---|---|
| spread | **+11.4 [+5.3, +17.4]**, 128 games | +3.3 [-0.8, +7.3] | +2.4 [-1.7, +6.4] |
| total | +7.4 [+0.1, +14.3], 111 games | +4.3 [-0.2, +8.7] | +4.0 [-0.6, +8.7] |

  Closing (the last 10%) is thin. ML has no edge in any phase.

## 2026-12-16 GRADE of the 12-02 pre-registration (R1-R5, games 12-02..12-15) `[2026-12-16 ~9:30 AM CST, evaluation owner, session a9fdc75f]`

Run as registered, once: `live_edge_accuracy.py --ledger-root <fleet data root> --sports nba,ncaab,wncaab --start 2026-12-02 --end 2026-12-15 --flags-out F` (graded flags: NBA 18,805, NCAAB 31,101, WNCAAB 7,229; `--rail-flags` omitted, it only adds the shown split), then `live_edge_context.py --flags F --context-out C`, then `live_edge_prereg_1202.py --context C` (rc 0). Outputs `C:\SyndicateProd\research\prereg1202\` (grade.json). Betting change: no; a PASS changes nothing by itself.

| rule | games | flags | hit - fair, pp [95% game CI] | verdict |
|---|---|---|---|---|
| R1 NCAAB totals, OVER, >= 1 team in the bonus | 413 | 1,613 | +10.5 [+6.2, +14.7] | **PASS** |
| R2 WNCAAB totals, UNDER, >= 1 team in the bonus | 115 | 507 | -3.2 [-11.4, +5.3] | OPEN |
| R3 NCAAB + WNCAAB totals, run_2min >= 1.5 | 690 | 5,975 | +9.3 [+7.5, +11.1] | **PASS** |
| R4 NCAAB ML, team leading by 3+ | 329 | 363 | +3.1 [-0.4, +6.8] | OPEN |
| R5 NBA spreads, team trailing or level | 72 | 827 | +4.2 [-2.9, +11.1] | OPEN |

No FAIL (no upper bound below +2.4). R2 reversed sign from its training read (+18.8). Using R1 / R3 on the rail or in staking is a separate change, the user's call, window only.

