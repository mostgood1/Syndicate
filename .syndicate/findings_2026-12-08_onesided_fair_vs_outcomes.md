# One-sided prop "fair" (book_margin_model) against real outcomes, every non-soccer sport (read-only) — 2026-12-08

Evaluation owner (lane `product-optimization-program`), taking the soccer owner's 12-07 lead ("worth checking other
sports' one-sided props the same way"). Read-only; nothing on the fleet changed. Betting change no.

## Source

- Rows: fleet opportunity population, pregame `kind=prop`, `fm=book_margin_model`, kickoff dates 2026-11-09..2026-12-06
  (soccer excluded: see findings_2026-12-07_soccer_props_vs_outcomes.md). 48,785 records.
- Graded with the model scorecard's OWN grader (`bucket_search.grade_population` + `build_extra_settler` + ESPN chip
  repair, as `publish_model_scorecard.py` binds them), run in the fleet venv with refresh-worker env at nice 19:
  17,935 graded rows; ungraded dnp_void 318, non_player_prop_unsupported 273, player_absent_unverifiable 214.
- Kit: `C:/SyndicateProd/research/onesided_fair/` (`grade_onesided.py`, `run.sh`, `analyze.py`, `curve.py`,
  `holdout.py`; output `graded.jsonl`). CIs are game-clustered bootstraps (1000, seed 7).

## 1. Realised / fair by cell (n >= 50)

| cell | n | games | fair | model | realised | realised/fair [CI95] |
|---|---|---|---|---|---|---|
| nhl goals (over 1.5 / 2.5 only) | 8,563 | 199 | 0.031 | 0.021 | 0.016 | **0.53 [0.44, 0.61]** |
| ncaaf anytime td | 3,573 | 215 | 0.312 | 0.312 | 0.263 | **0.84 [0.80, 0.88]** |
| nba double-double | 1,962 | 190 | 0.116 | 0.116 | 0.100 | **0.86 [0.76, 0.96]** |
| nfl anytime td | 1,243 | 57 | 0.191 | 0.212 | 0.183 | 0.96 [0.87, 1.07] |
| nba triple-double | 741 | 186 | 0.029 | 0.029 | 0.024 | 0.83 [0.49, 1.22] |
| nba / nhl two-sided-able stats (pts+reb, pts+ast, nhl player goals/assists/points) | 178-409 | | | | | 0.91-1.04, all CIs cover 1 |

By fair band, pooled: [0.01,0.02) fair 0.014 real 0.007; [0.02,0.05) 0.031 / 0.019; [0.05,0.10) 0.071 / 0.056;
[0.20,0.30) 0.248 / 0.194; [0.30,0.45) 0.376 / 0.325; [0.60,1) 0.702 / 0.633. The one-sided de-vig leaves the long
shots about 2x too likely and the middle 10-20% too likely: the favourite-longshot margin is not removed. NFL
anytime TD is the exception (long shots there run slightly UNDER real).

## 2. Held out (fit realised/fair per cell x fair band on 11-09..11-22, test 11-23..12-06)

| cell | n test | dBrier adjusted - raw [CI95] |
|---|---|---|
| nhl goals | 4,455 | **-0.00042 [-0.00064, -0.00016] (better)** |
| ncaaf anytime td | 1,344 | -0.00250 [-0.00540, +0.00052] |
| nba double-double | 923 | +0.00047 [-0.00131, +0.00238] |
| nfl anytime td | 657 | +0.00076 [-0.00184, +0.00332] |

## 3. Why it matters (money path)

The bettor pays the price, so realised P&L does not depend on this fair. What it moves: admission EV (`fair x odds - 1`)
on yes/over bets, and every scorecard verdict whose baseline is this fair. A fair 1.9x too high turns a -45% bet into
a "+EV" one. The 12-08 price-EV calibration agrees where there is volume: **Kalshi NHL goals (LIVE money) 38 orders /
32 games, claimed +3.8%, realised -15.5%, gap -19.2 [-38.5, -2.2]** (below the 40-order floor, so not flagged
OVERSTATED); paper Kalshi ladder NHL goals 584 / 223 g, gap -5.6 [-11.3, +0.6]. (Not proven to be this fair: the
order's fair source is not recorded per order.)

## Next

- Owner of the fix is the fair / decision path (a betting change, window + LOAD YES): a per (sport, market, fair band)
  realised/fair correction for `book_margin_model`, refit nightly, default-off. NHL goals passes held out today;
  NCAAF anytime TD is close. Evaluation can publish the table nightly beside price_ev_calibration if wanted.
- NHL owner: Kalshi NHL multi-goal orders look admitted on an inflated fair.
