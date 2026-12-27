# Test 3: exchange price bands, maker favourites (evaluation owner, 2026-12-25; betting change: no, read-only)
Rules: `.syndicate/prereg_2026-12-25_profit_tests_1_3_2.md` (addendum: main question = buying the >= 0.70 side as a maker). Scripts: `scripts/evaluation_feeds/profit_tests/exch_*.py`. Fees: taker 0.07 p(1-p) (Kalshi) and 0.0695 p(1-p) (Polymarket), per contract; maker shown as free (the one verified Kalshi case) and as 25% of taker (unverified). **A paper ledger cannot show whether a maker order at the recorded price would have filled, or filled before the price moved; every maker number here is the return IF filled at that price.**
## Data
168,262 exchange contracts (last quote before start, kickoff 10-13..12-23; Kalshi 100,679, Polymarket 67,583). Settled from ESPN finals (game lines: nba, ncaab, ncaaf, nfl, wncaab) and NBA box scores (player props): 83,393. Not settled (counted, not guessed): NHL props 42,558, soccer 13,708, NFL props 5,969, NHL game lines 4,236, MLB, WNBA, 12,524 with no finals match, and small groups.
## A data artifact found by reading contracts by hand
Unfiltered, the >= 0.70 band shows win rate 37 points BELOW price (19,793 contracts, mostly college football spread and total rungs). Reading them: price -9900 (a 99-cent placeholder on rungs with no real offer). Win rates of 40-60% at a "99%" price. So the band was an artifact of empty books, not a bias. Adopted filter (after seeing it, so labelled): keep a contract only if the SAME venue quoted the opposite side within 10 minutes and the two prices sum to 1.00-1.12. That keeps 20,903 of the 83,393.
## Result (after the filter; intervals clustered by game, 1,000 draws, seed 7)
| band | contracts | games | win rate minus price (pts) | net return, maker free | maker 25% | taker |
|---|---|---|---|---|---|---|
| **>= 0.70 (main)** | 651 | 534 | +1.84 [-1.17, +4.89] | +2.49% [-1.22, +6.43] | +2.20% | +1.33% |
| 0.50-0.70 | 12,701 | 2,448 | -0.30 [-1.03, +0.42] | -0.62% [-1.91, +0.70] | -1.42% | -3.75% [-5.00, -2.46] |
| 0.25-0.50 | 7,104 | 2,212 | -1.89 [-3.21, -0.58] | -4.40% | -5.30% | -7.89% |
| < 0.25 (longshots) | 447 | 376 | -1.60 [-4.81, +1.63] | -25.3% | -26.4% | -29.4% |
- **Main question: UNREADABLE.** 651 contracts over 534 games against a pass line of 2,000 and 300. The point estimate (+1.8 points, +2.5% net as a maker) has the sign of the Kalshi study's favourite-side maker result but its interval includes zero, and both date halves are positive but not significant (+1.2, +2.8).
- 0.70-0.85: +3.34 [-2.02, +8.61] over 364; 0.85-0.95: -1.14 over 167; 0.95+: +1.43 [-0.36, +2.50] over 120.
- Taker side is negative in every middle band (-3.8% at 0.50-0.70, -7.9% at 0.25-0.50), which fits the study (takers lose).
- Longshots win about 1.6 points less than their price (not significant, 447 contracts) but lose 25-29% after fee because the fee is large against a small price.
- By sport (0.50-0.70): nba +0.49, ncaab -0.66, ncaaf -0.02, wncaab -2.79 [-5.18, -0.70] (452).
## Limits
Most contracts have no real two-sided quote, so only about 25% survive the filter and the favourite band is thin. NHL props and soccer, where exchange quotes are plentiful, were not settled here. The filter was chosen after seeing the artifact. Maker fills are not observable.
