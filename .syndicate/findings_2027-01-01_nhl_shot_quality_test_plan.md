# NHL shot quality (league play-by-play) — pre-registered test plan

Written 2027-01-01 ~17:45Z, BEFORE any result was computed. Lane `nhl-live-period-state` (nhl-owner). Coordinator request 2027-01-01 17:16Z and 17:19Z.
Question: does the new shot-quality table (commit dea65ab31, missing-data thread) improve our NHL numbers, and does it beat the MARKET's own probability, not only our current model?
Nothing is loaded and nothing live changes. Betting change: no (analysis only).

## Inputs
- Tables: `shot_quality_player_game.csv.gz` (60,483 rows, 1,842 games, 2025-10-07..2026-12-13; features are L5/L10/season `_before` the game) and `shot_quality_team_game.csv.gz` (3,684 rows). The two holdout files (slate >= 2026-12-14) are NOT in my hands and stay with the coordinator until this plan is committed and every choice below is frozen.
- Our current model and the market, per row: the opportunity-population recorder on the fleet (`reports/intelligence/opportunity_population/<date>__nhl__part*.jsonl`): the FIRST pregame `over` row per (event, market, player, line) with both `mp` (our served model P(over)) and `fp` (market fair P(over)). Never the rewritten `predictions_*.csv`. Same construction as `scripts/nhl_prop_blend_forward_grade.py`. Recorder coverage starts 2026-09-30, so **market comparison exists only for 2026-27 games**. 2025-26 has no market or served-model rows and can only give a raw-skill check (below).
- Outcomes: FINAL regular-season boxscores in `nhl_source/data/ingestion_cache` (SOG > line, goals > 0.5, points > line). Player ids for the join come from the boxscore `playerId`; a row that does not match exactly one player is dropped and COUNTED.
- Regular season only. Unit of resampling: the game (game-clustered bootstrap, 2000 draws, seed 7).

## Windows (frozen)
- FIT: 2026-27 games 2026-10-07 .. 2026-11-14 (where mp, fp and the table all exist). The 2025-26 rows supply only the table's own history.
- CHOOSE: 2026-11-15 .. 2026-12-13. All tuning (feature set, shrinkage strength) is decided here and nowhere else.
- HOLDOUT: 2026-12-14 onward. Opened ONCE, after the code and choices are committed. No second look, no re-tuning after it.
- Power note: about 330 games to fit, about 130 to choose, and the holdout is about 3 weeks. A null may mean "not enough games". The result will say so.

## Method (frozen)
Stacking correction on the logit of the comparison probability, one model per market (SOG at each quoted line pooled with the line as a feature; GOALS; POINTS):
`logit P_new = logit P_base + b . z`, z = standardized shot-quality features (player xG, shots, unblocked attempts, high-danger attempts, PP attempts per game over L10 and season, xG per unblocked attempt; own-team xG for/against L10 and season; opponent xG against and unblocked attempts against L10 and season; games_before_n). L2-penalized logistic fit with the base logit as an offset; penalty picked from {0.1, 1, 10, 100} on CHOOSE by Brier. Rows with games_before_n < 5 are excluded from the test for both arms.
Two bases, two fits: **base = mp** (answers "does it improve our number") and **base = fp** (answers "does it add information the market lacks"). Candidate feature sets chosen on CHOOSE from: A = player features only, B = A + team/opponent features. Nothing else.
Team totals and game totals: base = the market fair P(over) `fp` from the quote log (the recorder's totals rows carry no `mp`, so no served-model comparison unless a time-stamped one is found; if none is, that part is reported as market-only). Features: team/opponent xG and attempts from the team table. Same windows and method.
Raw-skill side check (2025-26, exploratory, no market): Brier of a Poisson SOG/goal model using shot-quality L10/season rates vs a season-average-only rate, game-clustered.

## Scoring and the pass bar (frozen)
Per market, per row: d = Brier(new) - Brier(base); negative = new better. Report mean d, CI95, rows, games; also log loss.
- **PASS (proposes a load):** on HOLDOUT, the fp-based fit beats fp with CI95 upper bound < 0 for that market (market-beating), AND the mp-based fit beats mp with CI95 upper < 0. Needs >= 150 rows and >= 30 games per market, else INSUFFICIENT.
- **Improves ours only:** beats mp (CI upper < 0) but not fp: reported, NOT a load case (the books are sharper than our number already).
- Everything else is a FAIL. The holdout result decides; CHOOSE only tunes.
Headline cells: 5 (SOG, GOALS, POINTS, team total, game total), each with its own bar. No multiplicity correction on these five.

## Situations (Amyn: in every sport), counted in the cell total
Each headline cell is split by: back-to-back (team played the previous day vs not), home vs road, goalie confirmed before the row's time vs not (from `confirmed_goalies` cache as of the row time; if it cannot be rebuilt as of that time the split is reported "not testable", not guessed), division game vs not (static 2026-27 division map), special-teams mismatch (team PP attempts per game L10 minus opponent's, terciles: high, middle, low). That is 12 cells per market incl. the all-games cell: 5 markets x 12 = **60 cells**. Situation cells are DESCRIPTIVE. A situation cell counts as a finding only if it is significant after Holm across the 60 AND has the same sign on CHOOSE and HOLDOUT.

## What a load would be
A display or pricing layer reading the tables at request time is a separate, later decision (betting change: yes if it alters which bets are placed, sized or held, which restarts the scale-up gate count). This file proposes nothing until the holdout is read.

## CHOOSE-window results and frozen choices (2027-01-01, before the holdout was requested)

Fit 2026-10-07..11-14, scored on 2026-11-15..12-13. d = Brier(new) - Brier(base); negative = new better. Rows with no base value are dropped for that base. Penalty grid {0.1,1,10,100}; the pick is the best CHOOSE d. Most picks sit at the top of the grid (100): shrinking to zero was preferred, which is itself a sign there is little signal. The grid was not widened (it was frozen in the plan's code).

| market | base | set | pen | rows | games | d Brier [CI95] | d log loss |
|---|---|---|---|---|---|---|---|
| sog | mp | A | 100 | 3783 | 195 | +0.00158 [+0.00078, +0.00242] | +0.00375 |
| sog | fp | A | 100 | 3982 | 195 | +0.00048 [-0.00008, +0.00107] | +0.00098 |
| goals | mp | B | 100 | 6652 | 194 | -0.00002 [-0.00023, +0.00019] | +0.00002 |
| goals | fp | A | 100 | 8615 | 195 | -0.00002 [-0.00015, +0.00010] | -0.00042 |
| points | mp | A | 100 | 3870 | 195 | -0.00109 [-0.00262, +0.00033] | -0.00245 |
| points | fp | B | 100 | 3904 | 195 | -0.00004 [-0.00122, +0.00115] | -0.00012 |
| total | mp | B | 100 | 174 | 162 | +0.00348 [-0.00076, +0.00780] | +0.00702 |
| total | fp | B | 100 | 420 | 195 | +0.00374 [-0.00327, +0.01015] | +0.00745 |

Team totals: the recorder carries no team-total rows at all, so that headline cell is not testable from recorded data. Game totals: 174 rows with our model and 420 with the market only on CHOOSE (about one game total per game), so that cell is underpowered whatever it shows.
Goalie-confirmed split: not testable (the tables carry no as-of-row-time goalie state). Situation results on CHOOSE are in the run output; the headline reading is on the holdout.

FROZEN: code at the commit that carries this section (scripts/nhl_shot_quality_build.py and scripts/nhl_shot_quality_test.py), picks in the table above. The holdout is requested next and run ONCE.

## RESULT `[2027-01-01, coordinator decision 17:28Z]`
**No sign of improvement in the choosing window; holdout not opened.** Nothing beat our model or the market on CHOOSE (SOG was worse than our model, +0.0016, CI above 0), and the penalised fit chose the strongest shrinkage (top of the grid) in all 8 cells, so opening the 12-14 onward games would only have spent clean data confirming a no. The two holdout files were never requested and nothing from 12-14 onward was computed (the boxscore cache holds those games, but no row after 12-13 was read: `--end` caps the date). The question is closed. The holdout games stay clean for a better idea.
