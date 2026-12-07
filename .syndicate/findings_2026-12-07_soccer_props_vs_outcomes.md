# Soccer props against real outcomes: the market "fair" is biased, the model's gap is small (read-only) — 2026-12-07

Soccer owner (lane `soccer-owner`), revived 2026-12-07 ~3:20 PM CST with the standing task "the next cell where the
sim can beat the market, or the next soccer prop or xG gap". Read-only: nothing on the fleet changed, nothing is
armed. Betting change no.

## Source and coverage

- Rows: the fleet's opportunity population, `reports/intelligence/opportunity_population/<date>__soccer__part*.jsonl`,
  pregame `kind=prop`, markets anytime scorer / shots / shots on target / assists. The population keeps ONE row per
  key (its first sighting, 12 h+ before kickoff for almost every prop row), which is the row the scorecard grades.
  `p_model = fp + me/100` (the scorecard's form; `mp` is null on anytime rows).
- Outcomes: `soccer_source/*/history/player_match_log_2026.csv` (ESPN boxes: starter, minutes, shots, SOT, goals,
  assists; goals per match 2.4-3.4 by league, so the log is complete).
- A priced player absent from the log did not play. Books void those, so they are counted, not graded.
- Window 2026-11-09..2026-12-06 (28 dates), 204 matches with graded anytime rows. Graded / void: anytime 3,799 / 2,873,
  shots 5,817 / 3,021, SOT 5,594 / 3,269, assists 2,350 / 1,516.
- Scripts: `C:/SyndicateProd/soccer_owner/prop_appear/` (`appear.py`, `startrate.py`, `compress.py`, `kcheck.py`,
  `nbreplay.py`, `goalfloor.py`, `byleague.py`, `byweek.py`); run in WSL with system python3 at nice 19.

## 1. The "fair" for one-sided soccer props is far above the real hit rate

Among players who appeared (yes/over rows, earliest sighting):

| market | n | market fair `fp` | model `p_model` | realised |
|---|---|---|---|---|
| anytime scorer | 3,799 | 0.156 | 0.069 | 0.082 |
| shots | 5,817 | 0.306 | 0.229 | 0.230 |
| shots on target | 5,594 | 0.198 | 0.119 | 0.126 |
| assists | 2,350 | 0.142 | 0.066 | 0.062 |

Every row is `fm=book_margin_model`, the one-sided de-vig. It leaves the fair 1.3x (shots) to 2.3x (assists) above
what happens. So **most of the soccer props' "model beats market" (optimizer w* 0.8-1.0, Brier gap -0.002 to
-0.007) is the model beating a biased baseline, not skill against the market.** The bettor pays the price, not
this fair, so EV is unaffected; the scorecard verdict and the #847 table's soccer prop cells are what it misleads.

The #847 table (`model_cell_calibration.json`) shrinks soccer pregame props toward this fair (k 0.88 anytime, 0.93
shots, 0.92 SOT). Measured on the same rows, that shrink moves the mean probability UP slightly (anytime 0.069 ->
0.075) and its Brier is marginally better (0.07062 -> 0.07041), only because the model runs low on anytime. It is
not harmful today, but the direction comes from a broken baseline. Lead filed for the evaluation owner.

## 2. Where the model itself is off

- **Shots, SOT, assists: calibrated in level** (realised / model 1.00, 1.06, 0.94 overall; no drift across
  11-01..12-06, so the Understat outage since 11-18 has not moved them).
- **Anytime scorer runs low: realised / model 1.25 in the big five** (353 goals vs 281 expected, 11-01..12-06), stable
  in each half-month (1.22, 1.32, 1.18). Top strikers are fine (top fifth by p: 1.05); the shortfall sits in
  non-forwards (middle fifths 1.10-1.43, the bottom fifth 3.05).
- **The tail is the clearest error:** rows priced under 1% hit 2.4-5.6x more often than priced. Nearly all are
  regular starters (recent start rate >= 0.5) priced as if they could not score or shoot.
- Worked example: Givairo Read (Feyenoord, right back, 12 of 12 starts) on 11-21 was priced anytime 0.0087.
  `usage_inputs.xg_per90` was 0.0078 because ESPN leagues carry goals, not xG, and the ESPN goal shrink
  (`build_soccer_artifacts._shrink_espn_goal_rates`) uses a 180-minute stabilizer, so 1,100 scoreless minutes keep
  86% weight on zero. He scored; after that one goal his rate was 0.077 (11-29: anytime 0.055).

## 3. Fixes tested held out (fit on the first half of the dates, test on the second; game-clustered bootstrap)

| fix | market | held-out d log loss [95% CI] | d Brier [95% CI] |
|---|---|---|---|
| fatter tails (gamma-Poisson, same mean) | shots | -0.0033 [-0.0071, +0.0001] | +0.0003 [-0.0007, +0.0012] |
| same | SOT | +0.0023 [-0.0017, +0.0058] | **+0.0012 [+0.0004, +0.0021] (worse)** |
| same | anytime / assists | ~0 | ~0 |
| goal floor `mu + 0.015` | anytime | **-0.0037 [-0.0073, -0.0002]** | -0.0001 [-0.0004, +0.0001] |
| goal floor `mu + 0.005` | assists | -0.0018 [-0.0048, +0.0004] | +0.0001 [-0.0000, +0.0002] |

Within-player overdispersion is small (2025 logs, starters >= 60 min: a = 0.07 shots, 0.10 SOT, 0.18 goals), so the
tail miss is the player's MEAN, not the shape. The goal floor's gain is real in log loss but not in Brier, and
anytime is a long-shot market with no live-money orders seen. **Not built: too small to justify a betting change.**

## Verdict and next

- No new soccer cell where the sim beats the market. Game lines still lose (12-04 findings); props' lead is mostly
  the biased fair.
- The mechanism worth a lane, if anytime matters: shrink each player's goal rate toward a position prior with a
  stabilizer FITTED on goals (a rare event wants thousands of minutes, not 180), for the ESPN leagues and as a
  floor for Understat. Re-fit, per the engine standard, since it moves team goal allocation.
