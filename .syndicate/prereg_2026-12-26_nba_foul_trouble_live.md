# Registered test: does foul trouble at the quarter breaks predict the rest of the game beyond the live line? (NBA, written 2026-12-26 before any foul-trouble number is joined to any price or outcome; the study was restarted after a session restart, nothing had been computed)

Same method, data, split, price rule and pass bar as `prereg_2026-12-26_nba_shot_quality_live.md` (result: no, PR 501). Only the signal changes. Closest prior work: PR 484 A2 had "foul trouble" as one family inside a larger live score and found it priced in (no gain beyond the market); 477's form study counted players with 4+ fouls and found nothing beyond line plus clock. Neither isolated lost minutes of rotation players against the live game-line price. This is a third try on live NBA game lines (A2, shot quality, this one).

## Signal (all constants fixed now, none fitted)
- Personal fouls per player up to the break from the play text in `~/ledgers/nba_espn`: shooting, personal, loose ball, personal take, transition take, away from play, clear path, flagrant, offensive foul (not the "offensive foul turnover" line, which repeats it) and offensive charge. Technical fouls are not counted. The fouling player is the name that starts the text; names are matched to the game's box score, unmatched names are counted and ignored.
- A rotation player is one whose average minutes over his last 10 games before the date (box scores, at least 5 games) is at least 20.
- In trouble: at the end of period 1 two or more fouls; at the half three or more; at the end of period 3 four or more.
- Expected lost points for a team = sum over its players in trouble of 0.30 x (his average minutes) x (minutes left in the game / 48) x (his points per minute over the last 10 games). The 0.30 is a flat guess of how much of his normal minutes a coach takes away, not fitted.
- Spread signal D = lost points of the away team minus lost points of the home team (positive: the away team is more hurt). Totals signal S = home + away lost points.

## Rule
- Spreads: bet HOME if D >= tau_s, AWAY if D <= -tau_s (against the team in more trouble). Totals: bet UNDER if S >= tau_t (hypothesis: lost minutes of scorers lower the total; direction fixed here, no over bet).
- tau = max(70th percentile of the signal among FIT games at that break, 0.5 points).
- Prices, one bet per game and market (first break where the rule fires and a quote exists), split (fit before 2026-12-01, test from 2026-12-01), books, 10-180 s window: exactly as in the shot-quality registration.

## Pass bar
As the shot-quality test: per market, ROI lower bound (one-sided 97.5%) above 0 with at least 100 bets on at least 30 games, beating the 95th percentile of 200 placebo runs (signal shuffled among test games at the same break), and both halves of the test dates above the placebo median; Holm over the two markets. Fewer than 100 bets = UNREADABLE (not a pass). Secondary and descriptive only: slope of (final margin + home line) on D (expected positive) and of (final total - line) on S (expected negative), game-clustered 95%, all test game-breaks with a quote, plus the fit-period slopes.

## Descriptive check of the mechanism (no prices): at the half, for rotation players with 3+ fouls vs rotation players with fewer than 3, the ratio of final minutes to his 10-game average, game-clustered mean difference. Report the number of players in each group. If trouble does not cost minutes, the price test has no mechanism to find.

Script: `scripts/nba_foul_trouble_live_test.py` (committed with this file before it is run).
