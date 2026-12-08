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

## 4. Follow-up (2026-12-07 evening): the ESPN goal-shrink stabilizer, fitted

The worked example in s2 is the ESPN goal shrink's 180-minute stabilizer. Fitted held out on the fleet's logs
(`C:/SyndicateProd/soccer_owner/prop_appear/stabfit.py`, `stabfit2.py`), mean Poisson log-lik per appearance
relative to S = 180 (higher is better):

| fit | n appearances | S 360 | S 720 | S 1,080 | S 1,500 | S 2,000 | S 3,000 | best |
|---|---|---|---|---|---|---|---|---|
| production-shaped, goals: 2025 players row (what the dedupe keeps) -> every 2026 appearance | 9,163 | +0.0076 | +0.0113 | **+0.0118** | +0.0115 | +0.0108 | +0.0095 | 1,080 |
| same, assists (`xa_per90`) | 9,163 | +0.0081 | +0.0128 | +0.0141 | **+0.0144** | +0.0144 | +0.0139 | 1,500 |
| within-season 2025 splits (40/60/80%), goals | 46,716 | +0.0076 | +0.0123 | +0.0137 | +0.0142 | **+0.0143** | +0.0139 | 2,000 |
| same, assists | 46,716 | +0.0084 | +0.0141 | +0.0162 | +0.0172 | +0.0177 | **+0.0180** | 3,000 |
| check: big-5 goals, within-season | 57,498 | +0.0079 | +0.0130 | +0.0145 | +0.0152 | **+0.0153** | +0.0150 | 2,000 |

Every fit puts the optimum 6-17x above 180, and S = 1,500 is within 0.0003 of the best in every row. Built
default-off: `SYNDICATE_SOCCER_ESPN_GOAL_SHRINK_STABILIZER` (absent, malformed, <= 0 or > 20,000 = 180 = today;
the audit's `espn_goal_shrink.stabilizer` and the `SOCCER_ESPN_GOAL_SHRINK ... stabilizer=` log line show the value
in use). Recommended value 1500. Scope: ESPN-sourced leagues only (Belgian Pro League, Championship, Eredivisie,
Primeira Liga); Understat and ASA rows are untouched. Team totals do not move (player shares re-normalise).
**Setting it is a BETTING change** (ESPN-league scorer/assist prices). Owed before any load: a served-price replay on
a rebuilt slate (the fits above score the input rate, not the priced row).

## 5. Follow-up (2026-12-07 late evening): big-5 Understat rates are not shrunk at all

Understat rows (big five) reach the engine unshrunk. Same production-shaped fit as s4
(`C:/SyndicateProd/soccer_owner/prop_appear/stabfit_us.py`, `stabfit_us_ci.py`): the 2025 Understat row's rate,
shrunk toward its (league, position-code) prior, scored by Poisson log-lik of 11,336 2026 big-5 appearances
(1,190 players joined by name). Gain per appearance relative to today (no shrink), 95% CI by player bootstrap:

| field -> outcome | S 360 | S 720 | S 1,500 | best |
|---|---|---|---|---|
| xg_per90 -> goals | **+0.0058 [+0.0022, +0.0101]** | +0.0057 [+0.0018, +0.0095] | +0.0042 [+0.0001, +0.0090] | 360 |
| xa_per90 -> assists | +0.0032 [+0.0018, +0.0048] | **+0.0034 [+0.0014, +0.0055]** | +0.0026 [-0.0002, +0.0052] | 720 |

Built default-off on the same branch (PR 192): `SYNDICATE_SOCCER_UNDERSTAT_RATE_SHRINK` (minutes; absent, malformed,
<= 0 or > 20,000 = off = today). Position codes: the first of GK / D / M / F; "S" alone (substitute-only) takes the
league prior. Audit `understat_rate_shrink`, log line `SOCCER_UNDERSTAT_RATE_SHRINK`. Recommended value 500 (inside
both fields' flat optimum). It moves share from high-xG forwards toward the rest, which is the direction of s2's
big-5 anytime miss (non-forwards 25% low, top strikers calibrated). **A BETTING change when set**; the same
served-price replay is owed before any load. Note Understat is down since 11-18, so the rows it shrinks are frozen
at that date; the shrink does not depend on fresh Understat data.

## 6. Served-price replay for PR 192 (2026-12-08 morning; the gate both switches were waiting on)

`C:/SyndicateProd/soccer_owner/prop_appear/replay192.py` (read-only, stdout only). Every graded pregame anytime /
assists yes row, 11-09..12-06, first sighting, appearing players only. Each row's served Poisson mean (inverted
from `fp + me/100`) is rescaled by the change in the player's team share the switch causes, with team goal volume
held fixed (`share = rate * ems / sum_team`; checked: `goal_share / (xg_per90 * ems)` is constant within a team in
the build's own `recommendations_<date>.json`). Rosters, ems and served rates come from those build files; priors
and ESPN minutes come from today's players files (ESPN usage_inputs carry no minutes; 7,472 of 9,624 ESPN rows
re-derive the served rate within 10%). Mixture shape is ignored (mean scaled only). Game-clustered bootstrap, on
minus off (negative = better):

| arm | market | n / games | p off -> on (realised) | d log loss [95% CI] | d Brier [95% CI] |
|---|---|---|---|---|---|
| Understat S = 500 | assists | 2,283 / 136 | 0.0661 -> 0.0658 (0.062) | **-0.0040 [-0.0073, -0.0013]** | **-0.00030 [-0.00052, -0.00008]** |
| same | anytime | 3,689 / 207 | 0.0697 -> 0.0707 (0.083) | -0.0020 [-0.0043, +0.0002] | +0.00003 [-0.00025, +0.00033] |
| Understat S = 250 / 1,000 | assists | same | | -0.0030 / -0.0048 (both CIs below 0) | both below 0 |
| same | anytime | same | | -0.0018 [-0.0035, -0.0003] / -0.0019 [-0.0050, +0.0010] | ~0 |
| ESPN S = 1,500 | anytime, rows it moves | 202 / 28 | 0.1003 -> 0.1020 (0.094) | -0.0094 [-0.0252, +0.0028] | **-0.0023 [-0.0038, -0.0009]** |
| same | assists | 1 row moved | | n/a | n/a |

**Verdict:** Understat S = 500 PASSES on served prices (assists better on both scores, anytime no worse, stable
across S 250..1,000). ESPN S = 1,500 passes direction but is thin: ESPN-league props are barely priced in the
population (202 anytime rows in 28 games over four weeks, 1 assists row), so its effect on money is small either
way. Both are candidates for the 12-22 window on Amyn's LOAD YES; each is a betting change. Load them as two
separate items so each can be read on its own.

## 7. Lineup confirmation: the prop price never learns who starts (2026-12-08 morning)

- **Value if it did** (`C:/SyndicateProd/soccer_owner/prop_appear/oracle_start.py`, read-only). Fit a per-class
  multiplier on the served mean (starter vs off the bench, among players who appeared; DNPs are void at books) on the
  first half of 11-09..12-06 and test it on the second half (105 games, game-clustered):
  - **shots: d log loss -0.0239 [-0.0315, -0.0166], d Brier -0.0072 [-0.0101, -0.0043]** (starter x1.10, bench x0.50);
  - SOT: -0.0082 [-0.0146, -0.0020], Brier -0.0019 [-0.0037, -0.0002];
  - anytime: -0.0060 [-0.0110, -0.0018]; assists: no gain.
  The shots gain is about 4x any estimator fix in s3-s6. It is an upper bound: it assumes the lineup is known at price time.
- **Why the price doesn't know.** The engine already takes confirmed starters (`adapters._player_outputs_for_match` ->
  `build_usage_profiles(starters=...)`), but the build rarely runs after lineups are out:
  - 12-07's stderr shows `SOCCER_CONFIRMED_LINEUPS` with 10 of 1,030 sides confirmed (11-29: 4 of 692; 11-30: 0 of 500).
  - The pregame refresh runs every 2,700 s and builds dates days ahead; ESPN posts lineups about 60 min before kickoff.
  - The population's latest pregame sighting carries the same mean model probability as the first (shots 0.229 both).
- **Next build (default-off):** a lineup-triggered soccer re-price. When a match inside 75 min of kickoff gains
  confirmed starters, rebuild that league-date's props. Two things still need measuring: the soccer refresh's cost per
  league-date, and how many soccer prop orders are placed inside the last hour. The second decides whether this is
  worth money or only grading.
