# NHL venue coverage: Polymarket and Kalshi NHL lines vs what the board matches (2026-12-06)

Lane `nhl-period-lines` (NHL owner). Coordinator relay 12-06 21:04Z: "Amyn wants every Polymarket and Kalshi NHL
line covered (game, period and props)". Read-only replays on the fleet at nice 19, code at origin/main plus this
branch. Scripts: `C:\tmp\nhl_venue\cov.py <date>` (listed vs matched, both venues, against the layer-2 shortlist the
commit prices) and `C:\tmp\nhl_venue\rungs.py <date>` (the new rung rows against both venues).

## What the venues list vs what we match, 12-06 (6 NHL games tonight)

Board side: the shortlist held 505 NHL rows (488 props, 5 totals, 5 spreads, 2 h2h); the full book grid held 6 games
with 12 spreads, 12 totals and 6 h2h rows, main lines only.

| venue | family | listed | matched | why not |
|---|---|---|---|---|
| Polymarket | full-game puck lines `asc-...-pos/neg-Npt5` | 36 | 5 | board has only +/-1.5 |
| Polymarket | full-game totals `tsc-...-Npt5` | 48 | 3 | board has only the main total |
| Polymarket | team totals `tsc-...-tt-<club>-Npt5` | 72 | 0 | no team-total rows (hockeysim writes no per-club PMF) |
| Polymarket | regulation 3-way `atc-...-reg-*` | 18 | 0 | no regulation-result row |
| Polymarket | period result / spread / total `atc/asc/tsc-...-p1..p3` | 51 + 36 + 72 | 0 | no period rows (batch item Y), and the join refuses `segment_market_not_full_game` |
| Polymarket | props: goals / points / assists | 80 / 83 / 62 | 28 / 14 / 24 | shortlist carries few players; `fixture_miss` 270 |
| Polymarket | saves | 15 | 0 | no saves row on the shortlist |
| Kalshi | KXNHLSPREAD | 82 (all dates) | 5 | board has only +/-1.5 |
| Kalshi | KXNHLTEAMTOTAL | 100 | 0 | `recognised_but_no_board_market` |
| Kalshi | KXNHL1P/2P/3P, ..TOTAL, ..SPREAD | 236 | 0 | no period rows; series not in the join's segment table |
| Kalshi | KXNHLGOAL / PTS / AST | 368 / 285 / 209 | 113 / 77 / 70 | rungs (2+, 3+) and players off the shortlist |
| Kalshi | KXNHLGAME | 104 (all dates) | 2 | shortlist carries 2 h2h rows; the grid has all 6 |

## Built (default off): full-game alt puck lines and alt totals

`syndicate/features/nhl/model_rungs.py`, switch `SYNDICATE_NHL_RUNG_ROWS` (absent = off), hooked after both NHL joins in
`board_enrichment`. For each pregame game with a main line it adds `spreads_alt` / `totals_alt` rows at every
half point within 6 goals, inside a 2-98% band, priced from hockeysim's settled margin / total PMF ANCHORED to the main
line (football's `anchored_game_ladder` solve: the market's no-vig fair at the main line sets the level, the sim the
shape). Edge withheld by name: these rows are for matching, display and price shopping. Polymarket admits `nhl` alt rows
only when `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES` names it (added to the opt-in set; absent = NBA only, as before).

Replay on the 12-06 fleet grid (built 21:09Z; 4 games pregame, 2 started and refused):
- Rows: 40 spreads_alt, 44 totals_alt (168 side rows).
- Polymarket, `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES` absent: 0 matched (168 `alt_line_league_not_measured`).
  With `nhl`: **106 matched** (66 totals, 40 puck lines). Signed-spread env changes nothing (106 both ways).
- Agreement |row - Polymarket prob|: spreads n 40 median 0.027, p90 0.059; totals n 66 median 0.020, p90 0.056;
  0% over 15 pp; mean signed -0.005. Worst 0.095 (one game's 5.5/7.5 totals).
- Kalshi, no change to its join: 20 matches (every 2.5 rung of the 4 pregame games, both sides), |row - Kalshi side
  prob| median 0.050, p90 0.064, the row below Kalshi's ask-side price each time (that is spread plus fee). The 1.5
  rungs pair with the book's main rows, which already exist.
- **2026-12-06 PASS (NHL alt rung rows: join orientation and agreement, Polymarket and Kalshi).**

Turning either switch on is a betting change (new rows can be priced and ordered), so it waits for a window and LOAD YES.

## Not built yet, in order

1. Period lines: rows arrive with batch item Y (12-08). The joins then need NHL period admission: Kalshi
   KXNHL1P/2P/3P (+TOTAL, +SPREAD) in a segment table under an env, and Polymarket p1..p3 segment slugs. That is
   execution's code (lead filed). Note Kalshi's "wins the 1st period" is a two-way contract where a tied period is NO
   for both clubs, not a three-way.
2. Team totals (172 markets) and regulation 3-way (18): hockeysim must write a per-club goals PMF and a regulation
   result split first; then rows like NBA's `team_totals` shape.
3. Props: rung rows (2+ goals, 3+ points) and players the shortlist drops.

## 2026-12-06 ~23:10Z: props the venues list and we don't (execution's census follow-up)

Scripts `gridjoin.py`, `goalcov.py` and `proprungs.py` in the scratch folder named above. Kalshi KXNHLGOAL/PTS/AST for 12-06 games: 753 markets.

**Most "players not on the board" ARE on the board. The SHORTLIST drops them.** Kalshi goals 12-06: of 307 markets,
232 have the player on the shortlist at that rung, 60 have him on the book grid but not the shortlist, 13 have him
on the grid at another rung, and 2 have him nowhere (Freddy Gaudreau, no sim row). Joining every market against the
full grid instead of the shortlist: Kalshi 237 -> 524 matched; Polymarket goals 149 -> 273, points 63 -> 273,
assists 100 -> 261 matched sides. So the join universe (the layer-2 shortlist read by `_board_rows_for_join`) is
the larger gap, and it belongs to execution / layer 2, not to NHL rows. Lead filed.

**Built, default off: `nhl/prop_rungs.py`, `SYNDICATE_NHL_PROP_RUNG_ROWS`.** Skater rungs for GOALS/POINTS/ASSISTS at every
half point no book quotes, for players hockeysim projects with a line slot. Poisson mean re-solved to the book's main
line where one exists, else the sim mean. Club saves rows `team_total_saves` (club = `team`) from the sim starter's
NB saves, anchored the same way to the starter's book saves line. Edge withheld on all of them.

Replay, 12-06 grid with games treated as pregame:
- Rows: POINTS 351, ASSISTS 268, GOALS 13, club saves 354/386 (12 clubs).
- Kalshi: grid 524 -> grid+rungs **724 of 753** matched. 29 left `no_matching_board_row`, and 39 have `no_kalshi_price`.
- Agreement with Kalshi's side price, on the 4 games not yet started at the read (n 298): median 0.018, p90 0.095,
  3% over 15 pp, mean signed -0.008.
- Polymarket: points 273 -> 477, assists 261 -> 400 matched sides (goals unchanged at 273).
- **2026-12-06 PASS (NHL skater prop rungs: join + agreement on Kalshi; join on Polymarket).**

**Club saves: NOT a pass.** The Polymarket join does not read `saves-<club>` yet. A hand pairing on 4 unstarted games
(35 rungs, venue 3-97%) put the rows BELOW Polymarket: median |gap| 0.186 with the sim mean, and 0.098 once the starter's
book line anchors it, with mean signed -0.104. Two reasons are known. The venue counts relief saves. Its saves books
look thin: some markets carry one price (`["0.9900"]`) or a pair that is not a yes/no pair. The rows are display and
match only. Execution should pair and replay them with real quotes before any order (lead filed). One club (Chicago,
Commesso) had no book saves line, so its rows stay on the raw sim mean, and it is the worst pairing.

## 2026-12-06 ~23:20Z: relief-goalie term for club saves (execution PR 182 asked for it; default off)

`SYNDICATE_NHL_CLUB_SAVES_RELIEF` (absent = off) in `nhl/prop_rungs.py`. Club saves = the starter's anchored mean + 0.57,
priced NB with k 23.6 instead of 16.367. Measured on 532 regular-season club-games, 2026-09-29..12-03 (fleet box
scores): a relief goalie appeared in 31 (5.8%) and saved 9.77 on average when he did. Relief also NARROWS the spread
(unconditional variance: starter 45.8, club 37.2), because a pulled starter's low count gets topped up. k is DERIVED
by carrying that variance drop into the sim-mean frame; it is not fitted on graded club saves, of which there are none yet.

Hand pairing against Polymarket, 4 games not started, 35 rungs: off median |gap| 0.098, mean signed -0.102. On:
**0.051, mean signed -0.065**, p90 0.160 (vs 0.173). It moves the right way, but the model still sits below the venue. Execution's own
join (PR 182) is the replay of record. Re-run it with the switch on.

**23:20Z, execution's replay with relief ON (PR 182, the replay of record):** 33 of 55 matched (unchanged), p90 0.137 -> 0.110,
median 0.016 -> 0.043, signed bias +0.035; BUF 22+ closes, CHI 23+ still flips, EDM 21+ flips the other way. NOT a pass.
Decision (NHL owner): do NOT tune the relief weight to tonight's 33 Polymarket quotes -- that fits the term to the venue
it is supposed to be judged against, on one night of thin books. The term is judged on OUTCOMES: club saves settle from
the box scores the fleet already caches, so grade off vs on (starter-only NB 16.367 vs +0.57 / k 23.6) on log loss over
the club-games from 2026-12-07 on, using each night's pregame anchored starter mean, read once there are >= 150 club-games
(~2 weeks). The rows stay display-only and refused for betting until then; the switch stays off.

## 2026-12-07: team totals and regulation 3-way (built default off, not replayed yet)

Step 2 of "Not built yet". Two switches, both absent = off:
- `SYNDICATE_NHL_TEAM_GOAL_PMFS` (hockeysim, landed f143dd5f8): the predictions file gains `team_goal_pmfs`, each
  club's settled goals PMF plus the regulation split `{home, tie, away}`, from the same served draws as the settled
  total and margin PMFs. A regulation tie credits the OT goal to home with the calibrated OT win probability q. It writes a
  column only, and nothing reads it unless the next switch is on.
- `SYNDICATE_NHL_TEAM_ROWS` (`nhl/model_rungs.add_nhl_team_rows`, hooked in board_enrichment after the rung rows):
  `team_totals` rows for each club at 0.5..6.5 inside the 2-98% band, plus one `h2h_3_way` regulation row per pregame
  game (sides away/home/draw). These are priced straight off the calibrated sim, since no book quotes either market
  on the NHL grid. Edge withheld by name. `game_projections` parses the column and swaps the clubs when hockeysim's
  frame is flipped (tested).

Not a PASS yet: no fleet predictions file carries the column, so there is no venue agreement replay. Owed: run one
date's hockeysim with the column on (nice 19), then pair it against Polymarket `tt-<club>` / `reg-*` and Kalshi
KXNHLTEAMTOTAL. The joins do not admit NHL team totals or regulation yet (lead filed to execution).

## 2026-12-08: three-way rows (regulation + P1-P3) and team totals, replayed on the 12-08 fleet (PASS on agreement)

Execution's 12-08 census counted about 210 three-way markets a day with no board row: Kalshi KXNHL1P/2P/3P (90),
Polymarket p1-p3 club/draw (90) and Polymarket regulation (30). `SYNDICATE_NHL_TEAM_ROWS` (still absent = off) now also
adds a P1-P3 `h2h_3_way` row per game from the period's home-margin PMF (`period_pmfs`); a level period is the draw. A
book's three-way row for that segment wins whenever one is on the grid. The rows need no team_goal_pmfs column.

Item Y LOADED in the 12-08 window: env up at 08:42Z, and `predictions_2026-12-08.csv` plus its period freeze carry
period_pmfs on 10 of 10 games. Item AR also loaded: team_goal_pmfs on 10 of 10. NO period book rows exist yet: the 11:20Z
team-odds write and the book-quote log hold full-game rows only. That is expected. The segment fetch's pregame tier opens
6 h before puck drop (`DEFAULT_PREGAME_WINDOW_SECONDS`), so tonight's ~00:00Z games first capture at ~18:00Z (noon CST).
The NHL segment bases include `h2h_3_way`, so a book-quoted period three-way arrives then if the books carry it. Check
the book-quote log for `segment` p1..p3 after 18:00Z.

Replay, 12-08 fleet grid + predictions, rows built by the code (scratch `nhl_venue/threeway.py`): 30 period three-way,
10 regulation, 137 team totals. Polymarket hand pairing, de-vigged within each three-way (the yes prices sum to ~1.14):
- regulation: 30 legs, median |gap| 0.021, p90 0.033, mean signed 0.000. Draw leg: +0.022, so the model's tie is a
  little above the venue.
- P1 / P2 / P3: 30 legs each, median 0.017 / 0.015 / 0.025, p90 0.035 / 0.032 / 0.042. P3 draw +0.028.
- team totals (`tsc-...-tt-<club>-Npt5`, yes = over, normalised): 119 pairs, median 0.030, p90 0.080, mean signed +0.003.
- **2026-12-08 PASS (NHL three-way and team-total rows: agreement with Polymarket, 10 games).** These are rows for
  matching and display, with edge withheld. Execution's joins must still admit them (lead filed 12-07). The switch is a
  betting change, so it needs a window plus LOAD YES.

## 2026-12-08 ~9:30 AM CST: regulation draws are over-produced; default-off SYNDICATE_NHL_TIE_WEIGHT built

- Trigger: on 12-08 the sim's regulation draw sat ~0.02 above Polymarket's de-vigged draw on every game (section above).
- Kalshi OT rule (read from Kalshi's public market rules, 12-09 SJ@LA): KXNHLTEAMTOTAL counts OT goals, and a shootout win
  credits the winner one goal. KXNHL1P..3P count only that period's goals. Both match hockeysim's settlement, so
  execution's cc9422b34 joins are rule-consistent on the NHL side.
- Actual 2026-27 regulation-tie rate: 0.2096 (100 of 477 graded regular-season games went to OT/SO; fleet
  ingestion cache lastPeriodType). All 485 finals: 0.2103 [0.174, 0.247]. The 2025-26 fit targeted 0.2465.
- Production's modelled regulation tie: ~0.26 mean (12-08 team_goal_pmfs reg.tie, 10 games: 0.232-0.268). A recompute
  from the predictions CSV period projections reproduces production within ~0.008 (12-08 validation), giving a mean of 0.2615
  across the 477 games.
- Regulation three-way logloss by tie_weight (477 games): 0.7539 (prod) 0.95028 | 0.65 0.94747 | 0.55 0.94532 |
  0.45 0.94380 | 0.30 0.94299 | 0.0 0.94882. Walk-forward half split (cut at the median date), first 238 / second 239:
  0.30 0.94652 / 0.94081, 0.45 0.94635 / 0.94258, 0.7539 0.95112 / 0.95072. The lower weight wins in BOTH halves.
- Side effects at 0.30 vs prod: full-game ML logloss 0.59894 vs 0.60421 (better); the settled total drops ~0.012 goals. The
  recompute's total bias is -0.50 against production's model_total bias of -0.152 [-0.361, +0.057] (n 477, ~ the book line's
  -0.176), so the CSV lambdas are not production's for totals. Only tie LEVELS are read from the recompute.
- Built: `adapters.game_market_calibration` reads SYNDICATE_NHL_TIE_WEIGHT (absent, unparsable or outside [0, 2] gives
  the fitted 0.7539, byte-identical; the legacy switch still wins). Tests: tests/test_nhl_tie_weight_override.py
  (6 pass, incl. off != on reachability). Script: scripts/nhl_tie_weight_fit.py.
- It IS a betting change: the value moves p_home_ml, the puck line and the OT goal in totals. Proposed value 0.40,
  between the in-sample optimum (0.30) and a pool with 2025-26's 0.2465 rate. It is a 12-22 window item and needs LOAD YES.
- Pre-registered re-read on or after 12-21: rerun the script on games 12-08..12-20 only (out of sample for this fit).
  It PASSES if 3-way logloss at 0.40 < at 0.7539 on those games. Otherwise drop the item.

### 2026-12-08 ~9:20 AM CST addendum: tie-weight re-check at PRODUCTION lambda levels (supersedes the logloss table above)

- The CSV period columns are pre-anchor (their recompute's total ran 0.5 goals low). Rescaled per game so the settled total
  matches production's model_total. Mean regulation tie at 0.7539: 0.2533 (production's 12-08 mean 0.259). At 0.40: 0.2131,
  vs 0.2096 actual.
- Walk-forward: the first half (238 g) picks 0.40 (0.94245 vs 0.94564 prod). Out of sample, on the second half (239 g),
  0.40 scores 0.93905 vs 0.94632 prod (-0.0073 per game). 0.40 is confirmed; the script now applies the rescale.
- Period draws at production levels, prod weight vs actual (485 g): P1 0.341 vs 0.334, P2 0.309 vs 0.278, P3 0.287 vs 0.250
  (SE ~0.02). At 0.40: 0.338 / 0.305 / 0.283. So the tie weight barely moves period draws. The P2/P3 excess (P3 z~1.7) is a
  separate mechanism, a candidate overdispersion or late-game score effect. Lead only; the 12-23 period grade reads it.

### 2026-12-08 ~2:00 PM CST: first period-totals read vs de-vigged books (1 slate, a reading, not a test)

- Model period_pmfs total P(over), minus each book's de-vigged P(over) averaged across books (latest quote per book), on the
  8 of 9 captured games that match:
  - P1: -0.029 (19 lines, 0.5-2.5).
  - P2: -0.057 (28 lines).
  - P3: -0.034 (21 lines).
- The model is under the books in every period, most in P2. This agrees with the 477-game actuals (P1+P2 regulation goals
  ~0.2 light, the model's total ~0.15 under the final). It does NOT agree with P3 being over-weighted relative to the market.
- Script: C:\tmp\nhl_venue\psplit_2026-12-08.py (date arg). Re-read with >= 3 slates on or after 12-11. A period-level total
  re-scale (P1/P2 up) is the candidate fix, default-off, only if the gap holds across slates.
- 2026-12-08 ~3:05 PM CST add-on, same slate with the full game included (9 games): model minus book P(over) is
  P1 -0.031, P2 -0.059, P3 -0.034, and FULL -0.043 (21 lines, 5.5-6.5). The periods inherit the full-game level gap.
  Relative to it, only P2 is lower (about -0.016), so this slate shows no period-SPLIT error beyond noise. The fix question is the
  full-game total level, which anchoring already owns. No build. The 12-11 re-read compares each period's gap against the
  full-game gap, not against zero. Script: C:\tmp\nhl_venue\psplit_full_2026-12-08.py.

## 2026-12-08 ~4:20 PM CST: NHL PERIOD alt rungs built default-off (SYNDICATE_NHL_PERIOD_RUNG_ROWS)

- Ask: execution counts 75 unmatched Kalshi NHL period alt rungs (spreads "by over 1.5", totals 0.5 / 2.5) and ~104 Polymarket
  P1-P3 totals and spreads.
- Built: `model_rungs.add_nhl_rung_rows(..., segments=)` runs the same anchored ladder on each P1-P3 main book row (books now
  quote p1-p3 totals/spreads on the grid: 10-13 rows per period market on 12-08), shaped by that period's `period_pmfs`
  total / home-margin PMF, span +/-3 goals, band 0.02-0.98. Edge is withheld by name. Its own switch,
  SYNDICATE_NHL_PERIOD_RUNG_ROWS, absent = off. With only SYNDICATE_NHL_RUNG_ROWS on, the segments stay {"full"}
  (byte-identical; tested). The board_enrichment hook passes the switch's segments. Tests: 17 pass in
  tests/test_nhl_model_rungs.py (5 new).
- Replay on the 12-08 fleet grid (2,000 rows) + production projections (switch on in the replay only): 269 period rungs on 10 of 10
  games, refused 0; per period, totals_alt 37-49 and spreads_alt 45-50, including totals 0.5 / 2.5 and spreads +/-1.5 on
  every game. Script: C:\tmp\nhl_venue\prung_replay_2026-12-08.py.
- Not a betting change while the edge is withheld. The venue joins must admit segment p1-p3 `*_alt` rows (execution's side).
  Load with the other NHL row switches in a window.
- 2026-12-08 ~4:05 PM CST, execution's replay with SYNDICATE_NHL_PERIOD_RUNG_ROWS on needed no join change. Kalshi NHL matched
  went 1,428 to 1,503 of 1,520, with all 75 period lines matched. Polymarket went 1,533 to 1,647 of 1,789, with all P1-P3 totals and
  spreads matched. Load it with the other NHL row switches in a window.

## 2026-12-09 ~4:05 PM CST: next cell, the PERIOD 3-WAY DRAW (books overprice the P2 draw?) + PRE-REGISTRATION

- Read (`scripts/nhl_period_draw_vs_book.py`, run on the fleet; 12-08 + 12-09 slates, 12 games, latest quote per book).
  Mean de-vigged book draw vs the model's period_pmfs draw. Model values are pre-anchor; they are read here, never graded.

  | period | book rows | book draw | model draw | model minus book | actual draw, 485 finals 09-29..12-07 |
  |---|---|---|---|---|---|
  | P1 | 72 | 0.321 | 0.343 | +0.023 | 0.334 |
  | P2 | 57 | **0.324** | 0.310 | -0.014 | **0.278** |
  | P3 | 52 | 0.254 | 0.287 | +0.033 | 0.250 |

- Reading:
  - The books price the P2 draw like the P1 draw, ~0.32. This season's P2 finals tie only 0.278 (SE ~0.020 on 485 games), about 2.3 SE below. P1 and P3 book draws sit within ~1 pp of the base rate.
  - The model is no help here: its P2/P3 draws are also too high (the period-draw read above).
  - So the candidate cell is a BASE-RATE fade of the P2 draw, not a sim edge. The sim-side fix is the period-draw estimator lead already recorded.
  - Only 12 book games, so this is a lead, not a cell.
- PRE-REGISTRATION (frozen now, before window data):
  - Window: games 2026-12-10..2026-12-30. Read on 12-31 with the player-points grade.
  - Book: every captured book's last pre-game h2h_3_way p2 quote. Average implied probability, de-vigged.
  - Outcome: the P2 goal margin from the ingestion-cache landing summary.scoring.
  - Primary metric: actual P2 draw minus mean book draw, with a game-clustered bootstrap CI95.
  - CONFIRMED needs both: >= 100 games, and a CI upper bound < 0.
  - Secondary: the flat dutch of P2 home + P2 away at each game's best captured prices, ROI with CI. This is the only way to bet "no draw" from 3-way prices. A promotable cell needs ROI CI lower > 0.
  - REFUTED: CI lower > -0.01. INCONCLUSIVE: anything else.
  - The P1/P3 draws are read alongside as controls, with an expected gap ~0.
  - Nothing bets on this before a clean pass plus a window with LOAD YES.

## 2026-12-10 ~4:45 PM CST: period-draw estimator fix, HELD-OUT NULL (not built)

- Test: `scripts/nhl_period_draw_fit.py`, run on the fleet.
  - Data: 503 games from 10-01..12-09, re-simulated at production settings from the rescaled period lambdas, against landing period scoring.
  - Fit: a per-period draw factor on the first half (251 games, 10-01..11-05), with the removed draw mass given back to home/away pro rata.
  - Score: the second half (252 games, 11-05..12-09).
- Train factors: P1 0.945, P2 0.838, P3 0.790 (model draw 0.341/0.309/0.287 vs train actual 0.323/0.259/0.227).
- Held out, the second half tied MORE: actual 0.337/0.282/0.266 vs model 0.342/0.309/0.288.
  - The correction does not improve period 3-way logloss in any period: P1 +0.0004, P2 -0.0005 (a hair better), P3 +0.0028 worse.
  - Every CI95 straddles 0 (P2 [-0.014, +0.013]). Draw Brier is flat to worse.
  - The same holds at tie weight 0.40.
- Verdict: the first-half draw deficit did not persist. A fixed draw factor is NOT built, and no switch is added. The model's P2/P3 draws remain ~3 pp high on the pooled season, which is not significant for a factor fit on half of it. Re-test at ~1,000 games (around 01-25).
- The P2 book-fade pre-registration (above) is unaffected. Second-half P2 actual 0.282 is still below the books' ~0.324 on the 12-08/12-09 sample.

## 2026-12-11 ~6:15 AM CST: Kalshi NHL series the code never references (public series list, read-only)

- **Census.** Kalshi lists 97 hockey series. Game-day NHL series absent from `syndicate/`: KXNHLF10G (goal in the first 10 minutes), KXNHLOT / KXNHLOVERTIME (goes to OT), KXNHL1P/2P/3PBTTS, KXNHLFIRSTGOAL, KXNHLSAVE.
- **Open tonight** (12-11/12-12 slates, 17 games):
  - Only **F10G** and **OT** have markets: 17 each, all two-sided. Size is thin: F10G ~900 contracts at the touch, OT 1-9.
  - BTTS, first goal and SAVE: zero open markets.
- **Model vs venue vs season:**
  - **F10G.** Model `p_f10_yes` on tonight's 4 games was 0.557-0.594, against Kalshi mids 0.565-0.600 on the same games (all within ~1 pp). Season actual 0.597 (509 games). The model TIES the venue, so this would be a match-only row with no edge.
  - **OT.** Kalshi mids ~0.20; season actual 0.204. The model's regulation tie (`team_goal_pmfs.reg.tie`) is 0.21-0.26 tonight: OVER-produced, the same defect `SYNDICATE_NHL_TIE_WEIGHT` targets (12-21 read).
    - OT is the 3-way draw leg we already price.
    - Today a model-side OT bet would be the wrong side.
- **Not built.** Neither is a cell. Adding F10G/OT to the catalogue would add match-only rows; that is execution's call and low value. If tie_weight 0.40 loads, re-check OT vs Kalshi for agreement.

## 2026-12-11 ~3:45 AM CST: OT (regulation tie) vs Kalshi KXNHLOT -- independent support for tie_weight 0.40

- **Script.** `scripts/nhl_ot_vs_kalshi_read.py`, read-only. It re-simulates each game in the 12-11 / 12-12 predictions from its period lambdas: same seed, 40k sims, production empty-net / settlement, tie_weight 0.7539 (live) vs 0.40 (the 12-22 item). The comparison is the Kalshi KXNHLOT mid at ~3:40 AM CST. 16 of 17 games matched; MTL-CBJ had no Kalshi market.

  | | mean P(OT) | mean abs gap to Kalshi |
  |---|---|---|
  | live, tw 0.7539 | 0.254 | 0.035 |
  | tw 0.40 | 0.214 | **0.007** |
  | Kalshi mid | 0.218 | |
  | season actual | 0.204 (509 games) | |

  - At 0.40, every game sits within about 1 pp of Kalshi's mid, inside its spread on most of them.
- **Reading.** This is a price-agreement check, not a graded result: one snapshot, no outcomes. It agrees with the 12-08 three-way read (books' regulation draw) and the season rate. Today the live model over-prices OT by ~3.5-4 pp.
- The 12-21 tie-weight read remains the gate. This is supporting evidence for it. Nothing changed; betting change no.

## 2026-12-11 ~8:10 AM CST: 12-22 readiness replay of SYNDICATE_NHL_TIE_WEIGHT=0.40 on production inputs

- **Method.** Ran `build_nhl_artifacts.py --date 2026-12-11 --props` on a scratch copy of the fleet's `nhl_source/data`.
  - The scratch `SYNDICATE_DATA_ROOT` had no store backend and the `PERIOD_PMFS=1` switch set. The fleet was untouched, and the scratch was deleted afterwards.
  - Arms: off, then `TIE_WEIGHT=0.40`. The on arm also set `CLUB_SAVES_RELIEF=1`, but that has no effect in the producer: it lives in `prop_rungs.py` (board rows behind `PROP_RUNG_ROWS`), and its unit tests cover it.
- **Result (4 games).** All four games moved:

  | game | P(home ML) off -> on | P(total over) off -> on |
  |---|---|---|
  | NYR@DET | 0.5368 -> 0.5388 | 0.4310 -> 0.4262 |
  | CGY@PHI | 0.5595 -> 0.5628 | 0.3798 -> 0.3745 |
  | NYI@CAR | 0.7143 -> 0.7242 | 0.4629 -> 0.4600 |
  | LAK@SJS | 0.4431 -> 0.4400 | 0.4771 -> 0.4716 |

  - Fewer ties push the favourite's moneyline up. Fewer overtime goals push the total down.
  - The props output had the same 732 rows.
- **Verdict.** The tie-weight switch is reachable on real inputs, and its direction matches the design. It is ready for 12-22 with LOAD YES.

## 2026-12-21 ~10:30 AM CST: REGISTERED READ, tie weight 0.40 vs 0.7539 on 12-08..12-20 -- FAIL, 0.40 does NOT load

- **Command.** `nice -n 19 ~/.venvs/syndicate/bin/python scripts/nhl_tie_weight_fit.py 2026-12-08 2026-12-20` on the fleet's data. The window argument is new and optional: it keeps only games in the window, and the default (all games) is unchanged. Rule as registered 12-08: rerun on games 12-08..12-20 only, which is out of sample for the fit. PASS if 0.40 beats 0.7539.
- **Window:** 198 games. The actual regulation tie rate was **0.313** (it was 0.2096 on the 477 fit games). The model's mean tie is 0.255 at 0.7539 and about 0.21 at 0.40.
- **3-way logloss on the window (lower is better):**

  | tie_weight | logloss |
  |---|---|
  | 0.7539 (production) | **1.04109** |
  | 0.65 | 1.04497 |
  | 0.55 | 1.04966 |
  | 0.45 | 1.05542 |
  | 0.30 | 1.06650 |
  | 0.00 | 1.10076 |

  - **Production beats every lower weight in the window.** Monotone: the lower the weight, the worse the score.
- **Walk-forward inside the window:** the first 90 games pick 0.40-0.50 (0.98258 vs 0.98531 at production), and the last 108 games (actual tie 0.389) go to production (1.08758 vs 1.12226 at 0.40).
- **All-season check (675 games, 10-07..12-20):** actual tie 0.240. Production 0.97421, 0.65 0.97371, 0.55 0.97391, 0.45 0.97489. Production is within 0.0005 of the best, which is a flat optimum, not a mis-set weight.
- **Verdict: FAIL.** The 0.40 fit was an artefact of a quiet stretch of regulation ties (0.21 over the first 477 games). Regulation ties then rose to 0.31 in the next 198. SYNDICATE_NHL_TIE_WEIGHT=0.40 is **withdrawn from the 12-22 window**. The switch stays on main, default-off, and unused.
  - Caveat: the period lambdas come from `predictions_<date>.csv`, which is rewritten after games, and the 198 games are one window. Even so, the direction (production at or better than every lower weight) holds in all three cuts above.
  - This also withdraws the OT-vs-Kalshi support (12-11): Kalshi's OT price (~0.20) and the model's tie ran together in a low-tie stretch, and that stretch is over.
- **Betting change:** no.

## 2026-12-22 ~10:40 AM CST: REGISTERED READ, club saves relief term off vs on -- ON better (166 club-games, 104 games); needs LOAD YES with PROP_RUNG_ROWS

- **Script.** `scripts/nhl_club_saves_relief_grade.py --data-root ~/syndicate-prod/data --start 2026-12-07 --end 2026-12-21` (read-only). Club-games 12-07..12-21, regular season, FINAL boxscores; club saves = sum of its goalies' saves. The starter mean is the recorder's first pregame full-game saves `over` row per goalie, its model P(over) inverted through NB(k=16.367) to the sim mean (the club is the confirmed starter's team). Off: NB(mean, 16.367). On: NB(mean + 0.57, 23.6).
- **Result: 166 club-games (rule needs >= 150), 104 games. On minus off, log pmf per club-game: +0.0346, game-clustered 95% CI [+0.0153, +0.0537]. ON is better.**
- **Caveats.**
  - The mean used is the SIM mean, not the book-anchored mean the board prices from (book-anchored rows exist for 1-3 goalies a night). The sim mean runs LOW here: mean realised club saves 24.94 vs mean starter lambda 23.10. So part of the gain is the +0.57 shifting the mean up, not the narrower spread.
  - Still the registered unit and passes. A cleaner follow-up would grade on the book-anchored mean where one exists; not needed to decide.
- **Verdict:** relief ON passes the rule as registered. `SYNDICATE_NHL_CLUB_SAVES_RELIEF` lives in `prop_rungs.py`, so it only acts when `PROP_RUNG_ROWS` is on (it is a board-row term; club-saves rows stay refused for betting). Load needs LOAD YES in a window. Betting change: yes if loaded with rows that are betable, no while the rows stay display-only.

## 2026-12-22 ~12:20 PM CST: club saves relief -- the +0.57 is right for BOOK-ANCHORED means; a bigger mean shift only helps the unanchored sim mean

- **Decomposition** (`scripts/nhl_club_saves_relief_grade.py`, 166 club-games, per club-game log pmf vs starter-only): shift +0.57 alone +0.0182, spread (k 23.6) alone +0.0126, both +0.0346.
- **Held-out mean fit** (`scripts/nhl_club_saves_mean_fit.py`, rule pre-registered 12:10 PM CST: a fitted shift must beat shipped relief on the held-out half, CI95 lower > 0, in BOTH date-half folds, for each mean source). Dates split at 12-14.
  - **Sim mean** (inverted from the served model P(over)): realised minus mean = +1.84. Fitted shifts 1.78 / 1.90. Fitted minus relief: +0.0247 [-0.009, +0.0587] and +0.0189 [-0.0194, +0.0583]. Neither fold clears 0. NOT better than relief.
  - **Book-anchored mean** (inverted from the market-fair P(over) at the same line, which is what `solve_nb_mean` gives the board where a book line exists; all 166 club-games had one): realised minus mean = **+0.49**. Fitted shifts 0.25 / 0.71. Fitted minus relief: -0.0017 [-0.009, +0.0054] and -0.0012 [-0.0046, +0.0025]. No difference.
- **Verdict.** The sim mean is low by 1.84 saves, but the book anchor absorbs almost all of it: against the anchored mean the shipped +0.57 is within the fit's noise (0.25-0.71). So no mean fix is needed for anchored rows, and relief ships as is. A larger shift would only matter for a club with no book line (sim mean only); those rows are display-only anyway. No half-fix to wait for: relief is ready for 01-05 on this evidence.
- Betting change: no (read only).

## 2026-12-22 ~1:30 PM CST: prop rung SHAPE grade (calibration vs outcomes) and the club-saves venue-price forward rule

- **Script.** `scripts/nhl_prop_rung_shape_grade.py` (read-only; rule in its docstring, written before the run). The anchored Poisson (mean re-solved so P(over) at the book's main line = market fair; main = most books, ties lower) prices every half point above the main line; scored against realised goals / assists / points from FINAL boxscores. Recorder first pregame over-rows, 11-01..12-21, game-clustered CI. Calibration only: not a comparison to a venue price.
- **Result (residual = realised - predicted P(over)):**

  | market | rung | rows | predicted | realised | residual [CI95] |
  |---|---|---|---|---|---|
  | goals | 1.5 | 2,122 | 0.0536 | 0.0542 | +0.0006 [-0.0088, +0.0106] |
  | goals | 2.5 | 131 | 0.0265 | 0.0076 | -0.0188 [-0.0273, -0.0021] |
  | assists | 1.5 | 6,437 | 0.0737 | 0.0648 | -0.0089 [-0.0158, -0.0018] |
  | assists | 2.5 | 1,202 | 0.0373 | 0.0349 | -0.0024 [-0.0121, +0.0089] |
  | assists | 3.5 | 34 | 0.0281 | 0.0 | -0.0281 [-0.0305, -0.0257] |
  | points | 1.5 | 6,550 | 0.1371 | 0.1307 | -0.0064 [-0.0161, +0.0035] |
  | points | 2.5 | 3,840 | 0.0569 | 0.0508 | -0.0061 [-0.0146, +0.0024] |
  | points | 3.5 | 707 | 0.0346 | 0.0226 | -0.0120 [-0.0225, 0.0000] |
  | points | 4.5 | 46 | 0.0282 | 0.0 | -0.0282 [-0.0305, -0.0260] |

  Pooled verdicts under the rule: goals SHAPE-OK, points SHAPE-OK (residual -0.0068, CI [-0.0148, +0.0015]), **assists SHAPE-FAIL (over-priced -0.0079, CI upper -0.0011)**.
- **Reading it.** The Poisson is a little fat-tailed everywhere and badly so at the deep rungs: every rung 2.5+ for goals and 3.5+ for assists / points sits below its prediction (goals 3+: 2.7% predicted vs 0.8% realised). The first rung above the main line is close for goals and points. So the shape does NOT justify an Under or Over bet at the deep rungs, and no rung has been compared with a venue price. Rung rows stay display-only; if ever opened for betting they should stop at the first rung above the main line, and assists need a shape fix first.
- **Alt full-game ladder:** NOT gradable yet. The settled total / margin PMFs are not stored at pregame time (predictions are rewritten after games); `SYNDICATE_NHL_PREDICTIONS_HISTORY` (queued for the 12-22 window) will store them. Re-grade about 2 weeks after that load. Until then the 12-06 venue-agreement replay is the only evidence, and it is not outcome evidence.
- **Club saves venue-price forward rule (set 12-22, coordinator: relief beating no relief does not show the model beats Polymarket).** After the 01-05 display-only load, grade the FIRST pregame sighting per Polymarket `saves-<club>-gte<N>` rung matched to a `team_total_saves` row: paired Brier(model P(over)) - Brier(venue mid, no-vig where two-sided), outcome from the club's realised saves, game-clustered CI95, leave-one-day-out. PASS (propose opening `SYNDICATE_POLYMARKET_NHL_CLUB_SAVES` for betting) only if >= 150 matched rows over >= 40 games AND the CI95 upper < 0 AND LODO < 0. Read on or after 2027-01-19 (14 days of data). Needs the venue mid captured pregame in the population recorder; if it is not, that is the first thing to fix. Until a PASS: display-only, no venue key for betting.
- Betting change: no (read only; the 01-05 load is display-only).

## 2026-12-22 ~2:10 PM CST: club saves vs the POLYMARKET price, retroactive 12-07..12-21 -- PASS on both arms; and the default-off rung limit

- **Script.** `scripts/nhl_club_saves_venue_grade.py` (read-only). The venue's own price history is on disk (`reports/intelligence/venue_odds/polymarket__nhl__<date>.json`, per-slug `points` with `ts` and `yes`), so the check does not need the recorder or the load: it can be run retroactively now and again forward. Rule as registered 12-22 ~1:30 PM CST: paired Brier(model) - Brier(venue), game-clustered CI95, leave-one-day-out; PASS = >= 150 matched rows over >= 40 games AND CI95 upper < 0 AND LODO < 0. The rule applies to BOTH arms below.
- **Model:** the book-anchored club starter mean (recorder's first pregame market-fair `fp` inverted through NB 16.367) + 0.57, NB(k 23.6), P(saves >= N). **Venue price:** `yes` of `astatc-nhl-...-saves-<club>-gte<N>`; FIRST = first point at or before puck drop (often a junk 0.99 opener), LAST = last point before puck drop. Outcome: realised club saves, FINAL boxscore.
- **Result (465 rung-rows, 68 games):**

  | venue arm | model - venue Brier | CI95 | LODO max | mean model / venue / realised |
  |---|---|---|---|---|
  | FIRST pregame point | -0.0560 | [-0.0958, -0.0151] | -0.0437 | 0.534 / 0.740 / 0.581 |
  | LAST pregame point | -0.0219 | [-0.0431, -0.0038] | -0.0197 | 0.534 / 0.534 / 0.581 |

  **PASS on both arms.** 440 rung-rows had no anchored mean / final box score / start time and 85 had no pregame venue point; refused, not imputed.
- **Caveats.** (1) The venue series is `yes` per timestamp, not a bid/ask: it is not a fillable price, and these markets are thin (55 a night). (2) The model's mean is built from the BOOK's fair at the same line, so the finding is "the books' view carried to the club total beats the venue's price", not an independent sim edge. (3) One 15-day window; the registered forward read (>= 2027-01-19) stays the confirmation. (4) Mean model P equals mean venue P on the LAST arm, so the gain is in the per-rung shape, not the level.
- **Verdict.** The venue-price rule passes retroactively. This does NOT open betting: the 01-05 load stays display-only, per the coordinator; the retro pass is the reason the forward read is worth taking seriously and the reason execution's refusal path is the right place to test fillability. Betting change: no.
- **Rung limit built, default OFF** (`SYNDICATE_NHL_PROP_RUNG_LIMIT`, `prop_rungs.rung_limit_enabled`): with it on, skater rungs shrink to GOALS and POINTS, only those ANCHORED to a book main line, and only the first half point above the main line; assists and sim-only ladders are refused (`rung_limit_market`, `rung_limit_no_book_anchor`). Club saves rows are untouched. Absent = byte-identical (reachability test off != on in `tests/test_nhl_prop_rungs.py`). Needs a window and LOAD YES with `PROP_RUNG_ROWS`. Betting change: no (display rows; execution's refusal keeps withheld-edge rows from becoming orders).

## 2026-12-22 ~3:00 PM CST: club saves at the Polymarket ASK after fees -- ROI +51% on 261 bets, but size and settlement are unverified; do not read it as fillable

- **What is on disk.** `venue_daily_odds` stores, for Polymarket, per slug points `{ts, yes, no}` where yes and no are the YES ask and the NO ask. NO bid, NO size, NO last trade (`polymarket_daily_rows` fills none of the depth fields). A point is appended only when the price moved, so the age of the last pregame point is a floor on how long it sat unchanged. So the ask can be graded; whether anything was resting at it cannot.
- **Script.** `scripts/nhl_club_saves_fill_grade.py` (read-only). Buys the side the model prefers at the ask, 1 contract, taker fee theta p (1-p) with theta 0.0695 (`venue_fees.polymarket_fee_dollars`), last pregame point, NO ask carried forward when the last point lacks one (22 of 465 rungs have none at all). Model, outcome and matching as in `nhl_club_saves_venue_grade.py`. ROI = profit / cost, game-clustered CI95.
- **Result (465 priced rungs, 12-07..12-21):**

  | edge threshold | bets (YES / NO) | games | ROI | CI95 | mean price |
  |---|---|---|---|---|---|
  | > 0 | 261 (175 / 86) | 55 | +51.4% | [+27.8%, +73.6%] | 0.276 |
  | > 3 pp | 213 | 48 | +63.9% | [+39.4%, +87.1%] | 0.252 |
  | > 5 pp | 189 | 43 | +75.1% | [+46.9%, +105.9%] | 0.242 |

  **By price age at puck drop** (edge > 0): < 30 min +58% [+8%, +114%] (83 bets); 30 min - 2 h +76% [+11%, +145%] (55); 2 - 6 h +37% [+1%, +71%] (102); >= 6 h +45% [-22%, +112%] (21). 46% of priced rungs were refreshed in the last 30 minutes, 5% unchanged for 6 h or more. The edge is not concentrated in stale quotes.
- **Why this is not "an edge".** (1) NO SIZE: nothing on disk says one contract, let alone the stake, could be bought at that ask. A resting one-lot quote at a stale level looks exactly like this. (2) SETTLEMENT: I grade on the box-score saves (regulation plus overtime, shootout excluded); the venue's rule for the club's saves (regulation only? overtime?) is not confirmed, and it moves a count by a few. (3) The model mean is built from the books' fair at the same line, so this is "sharp-book fair carried to a thin venue", whose edge is the venue being slow, which is exactly what a thin, stale quote also means. (4) One 15-day window, 55 games; mean price 0.28 means mostly cheap YES tails. (5) No tuning was done: thresholds 0 / 3 / 5 pp are the only variants and all are shown.
- **What would answer fillability.** A record-only capture of best bid, best ask and size at the touch on the `saves-` rungs from listing to puck drop (the depth fields `venue_daily_odds` already defines, which the Polymarket slate reader does not fill). With it the 01-19 read can regrade at the ask with size, not just at the ask. Plus the venue's written settlement rule for the club's saves. Betting change: no (capture and display only).
