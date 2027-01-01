# Pre-registration: do pregame reasons predict college game totals beyond the price? (registered 2027-01-01, before any feature is built or any miss is computed)

Owner of verdicts: Evaluation. Features and data build: decision engine. Read-only research; no alert, no rule, no betting change. Men's first; women's waits for Friday's 2025-26 pull but its rules are fixed here.

## The question and the two steps
The price is the market's total. **Step 1 (all games, no betting):** does each reason predict the **miss = final total (ESPN, incl. overtime) minus the near-close line**, in points? This uses every game, not only ones that would fire. **Step 2 (only reasons that pass step 1):** does betting the side the reason points to make money at the near-close price?

## Unit, price and close (fixed)
- Unit: one game. One near-close line per game = the **median main total of the US books quoting it** (>=3 US books, excluding Kalshi, Polymarket, Pinnacle), at the last snapshot/quote before tip.
- 2025-26 (paid history, men's `ncaab_w6_scaled_2025-26` now; women's Friday): latest snapshot **within 1 hour before tip**. Games with none within 1 hour are not in step 1 (counted and reported). Each book's own `last_update` age is stored and reported.
- 2026-27 (our quote log `book_quotes`, change-only): the price standing at tip (last pre-tip quote per book).
- Step 2 price: the **middle book** (US book whose line is nearest the median) at its own line and price; men's also **Fanatics**, reported as its own line (games, return, interval). Women's has no Fanatics lines. Flat 1 unit, push void.

## Reasons: each on its own, expected sign named now (a positive slope = the game goes over the line more as the feature rises)
All features are built **as of the morning of the game** from ESPN results before it (a team needs >=5 games played; otherwise the game is excluded from that feature only), standardized to mean 0 and SD 1 inside the fit set, and the same transform is applied later.
| # | Feature | Definition | Expected sign |
|---|---|---|---|
| 1 | Pace | mean of both teams' season-to-date possessions per 40 min (ESPN box: FGA - OREB + TO + 0.475 FTA) | + |
| 2 | Form, last 5 | mean over the two teams of (points scored + allowed in last 5 games) minus their season-to-date mean of the same | + |
| 3 | Form, last 10 | same over last 10 games | + |
| 4 | Rest | 1 if either team played the day before (days rest <= 1), else 0 | - |
| 5 | Travel | away team's miles from its campus to the venue (neutral sites excluded from this test) | - |
| 6 | Opponent style | absolute difference of the two teams' season pace | - |
| 7 | Mismatch / blowout risk | absolute difference of the two teams' season-to-date average scoring margin | - |
| 8 | Line move | near-close line minus the earliest line seen >= 3 h before tip (missing if none) | + |
The signs are from the earlier finding that blowouts run 4-6% below the line's pace (7), that tired or travelling teams score less (4, 5), and that scoring environment persists (1-3). Nothing was looked up in the miss data. Feature 3 and 2 are two windows of one idea; both count.

## Splits (fixed; separate by sex)
- **Fit:** 2025-26 games 2025-11-03 .. 2026-02-10.
- **Confirm (one use):** 2025-26 games 2026-02-11 .. 2026-03-15.
- **Test:** 2026-27 games 2026-11-09 .. 2026-12-21 (our log; seen for other questions, so it counts as a try). Women's held-back slates from 12-22 are NOT read before 2027-01-05.
- **Clean holdout:** every game from 2027-01-05 on, plus women's totals 2026-12-22..12-31 after 01-05. Read once.

## Step 1 rule
Regression of the miss on one standardized feature (OLS, HC3 standard errors, own model per feature, no other variables). 8 tests per sex in one family.
- **Discovery:** slope on the fit set with Holm correction across the 8 tests at 5% (two-sided).
- **Confirm:** the slope has the expected sign and one-sided p < 0.05 on the confirm set.
- **Test:** same sign on the test set.
- A reason PASSES step 1 when all three hold; the clean holdout is then read once and must keep the sign (one-sided p < 0.10).
- A reason FAILS step 1 when its 95% interval on fit+confirm pooled rules out a slope as large as **0.5 points per SD** in the expected direction. Otherwise **CAN'T TELL**.

## Step 2 rule (only for step-1 passes, each counted as a try)
Bet the side the reason points to when the standardized feature is beyond +/- 1 SD (fixed), over if the expected-sign slope times the feature is positive, otherwise under. Near-close price of the middle book; Fanatics for men's separately. PASS: return >= +5% with 95% game-clustered bootstrap lower bound > 0 (2,000 draws, seed 20270101) on at least 400 bets combined across confirm, test and holdout, and positive in each. FAIL: >= 400 bets and upper bound < +2%. Else CAN'T TELL. Fanatics needs 250 bets for its own verdict.

## What it could possibly see (stated before the data)
- A standardized bet has SD about 1 per unit, so the smallest return detectable (95% one-sided, 80% power) is about 2.5 / sqrt(bets): 3,000 bets 4.5%, 1,000 bets 7.9%, 600 bets 10.2%, 400 bets 12.4%.
- Step 1 power is much higher than step 2: a one-SD feature moving the miss by 1 point is worth about +4-5% return at -110. With an assumed miss SD of 16.5 points (men's) and 15 (women's; both to be MEASURED on the fit set before any slope is estimated, standard deviation only), the smallest slope seen at the Holm-corrected level is about **1.2 points per SD with 2,100 fit games**, and about 1.4 points per SD on the confirm set (about 950 games).
- **The underpowered case, up front:** an effect of 0.5 points per SD (about 2% return, real but small) cannot be seen by this test. Most likely outcome for every reason is **CAN'T TELL**, unless a reason is large. A "fail" is only claimed where the interval excludes 0.5 points per SD. Step 2, if reached, can only see returns of about +8-10%, so it is likely to read "can't tell" too.
- Women's: fit set will be about 2,000 games only if the Friday pull returns pregame totals for the books that quote them; the power is lower if fewer than ~1,500 games qualify, and the verdict will say so.

## Tries and corrections
8 step-1 tests per sex (Holm). Step 2 tries are counted one per reason that reaches it. Any feature, window, threshold, price rule or split changed after this file is a new try in a new file. Discovered leads are leads until the clean holdout reads.
## Data hygiene
Model inputs must be computed as of the game's own morning (no look-ahead, no final-score leakage, injuries excluded because history isn't stored as-of). Home/away swap on neutral sites is handled by team-name matching with swap allowed; records of matched and unmatched games are reported per set. Time zone: game date = the ESPN scheduled date (Eastern).

## AMENDMENT 1 (2027-01-01 ~01:05Z, before any feature is built or any miss computed): step 1 becomes one pooled estimate
Agreed with the coordinator's point: step 1 has nothing to tune (one pre-named slope and sign per reason), so splitting it into three separate significance tests throws power away. **This supersedes the "Step 1 rule" and the power bullets above.**
- **Main step-1 test, per reason and per sex:** ONE pooled regression over all games in fit + confirm + test (men's about 4,700: roughly 2,100 + 950 from 2025-26, about 1,650 from our log), miss on the one standardized feature plus a **season fixed effect** (2025-26 vs 2026-27). Standardization uses the fit set only, fixed now. No feature, window or threshold is ever tuned on any of the pooled games.
- **Significance:** one-sided in the pre-named direction, Holm across the 8 tests in each sex, at 5%. Standard errors: HC3; a second run clustered by home team is also computed and the **larger** standard error is used. The two closing-price definitions (snapshot within 1 h in 2025-26; standing quote at tip in 2026-27) differ, so the season fixed effect absorbs the level shift and the same-sign check below guards the rest.
- **Consistency check, not a significance test:** the slope must have the expected sign in each of the three sets (fit, confirm, test) separately. A reason that is significant pooled but has the wrong sign in any one set reads CAN'T TELL, not PASS.
- **PASS step 1** = Holm-significant pooled AND expected sign in all three sets. Then the clean holdout (games from 2027-01-05, read once, untouched) must keep the sign with one-sided p < 0.10.
- **FAIL step 1** = pooled 95% interval excludes +0.5 points per SD in the expected direction. Otherwise CAN'T TELL.
- The confirm set is therefore no longer a separate "one use" test; it is pooled, and the clean holdout is the only untouched set.
- Step 2 is unchanged except that it runs on the pooled games' bets for reasons that pass step 1 (min 400 bets still; the bets come from all three sets), with the same-sign-per-set requirement on return as well as the clean holdout.

### Recomputed power (miss SD 16.5 men's / 15 women's, assumed until measured on the fit set; slope per 1 SD of the feature)
| Set | Games | Standard error | Smallest visible slope, Holm over 8, one-sided, 80% power | Same, a single uncorrected test |
|---|---|---|---|---|
| Men's, pooled | about 4,700 | 0.24 | **about 0.80 points** | about 0.60 |
| Men's, fit alone | about 2,100 | 0.36 | about 1.2 | about 0.9 |
| Men's, clean holdout at 1,000 games | 1,000 | 0.52 | about 1.7 | about 1.3 |
| Women's, pooled (if the pull gives about 2,000 qualifying 2025-26 games plus about 600 logged) | about 2,600 | 0.29 | about 0.95 | about 0.72 |
Reading the table: a real slope of 0.5 points per SD (about 2% return) is still invisible (step 2 still cannot see anything under about +8%); a slope of 1 point per SD (about +4-5% return) is visible in men's if it is real. The "fail" claim needs the pooled interval's upper limit below 0.5, which needs the estimate close to zero with a standard error near 0.24.

## AMENDMENT 2 (2027-01-01 ~01:20Z, before any price or result is joined to the features): the men's feature file and the join
- Feature file accepted as built: `syndicate_private/college/men_features.csv`, sha256 fe949eb7b3f55a65171902aec135fad341871e629ed72a7f45d54dde61728ef3, 9,218 games keyed by ESPN event id (no lines, no results). I checked feature 2 (form over the last 5) by hand against the box-score file on 6 games: it equals the mean of the two teams' (last 5 totals minus season-to-date mean total), as registered.
- Reading choices accepted as the decision engine stated them, recorded here: pace = a team's own possessions per 40 minutes with overtime counted as a longer game; form = the last min(N, games played) games; rest = 1 if either team played the Eastern date before or the same date; travel = miles from the away team's usual home city to the venue city (not campus to venue; neutral-site games have no travel); early-November games are blank until both teams have 5 games. The prereg's table keeps its meaning; these are the operational definitions.
- **Join rules (fixed before the join):** results = ESPN scoreboard final (incl. overtime) for the game id; completed games only. 2025-26 prices: the Odds API men's snapshots already pulled, latest snapshot 0-60 minutes before tip, median of each book's single main total across >=3 books. 2026-27 prices: the quote log, standing full-game quote at tip (each book's main line = the line whose Over and Under prices are nearest -110), median across >=3 books, excluding Kalshi, Polymarket and Pinnacle. Games are matched to ESPN ids by ET date (+/- 1 day) and team name (difflib ratio >= 0.82, home/away swap allowed); unmatched counts are reported per set.
- Feature 8 (line move) = near-close median minus the median at the earliest time >= 3 hours before tip with >= 3 books; a game without that is missing for feature 8 only.
- The set a game falls in is by ESPN ET date: fit 2025-11-03..2026-02-10, confirm 2026-02-11..2026-03-15, test 2026-11-09..2026-12-21. Games after 2026-12-21 and all from 2027-01-05 are not read.
