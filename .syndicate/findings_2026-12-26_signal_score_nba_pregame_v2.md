# Signal score test, NBA pregame props version 2 (registered A3 and A3.1 in `signal_scoring_prereg_2026-12-26.md` before the run; betting change: no)

Script `scripts/signal_score_test_nba_pregame_v2.py`; raw `data_2026-12-26_signal_score_nba_pregame_v2_result.json`. Second try on pregame props (A1 was the first). Inputs saved before tip: the sim's probability (`opportunity_population`), own injury status and teammates out (collector event log), matchup (opponent points allowed, pace), referee crew tendencies (missing-data thread's tables). Dropped: the minutes projection (no timestamped artifact exists). Closing total and spread NOT used (price).

35,575 of the 45,792 A1 lines have a sim probability, injury and matchup context and a referee crew; fit 19,337 (before 12-01), test 16,238 on 124 games.

| Predictor (test) | log loss | gain over market [95% CI by game] | top-minus-bottom tercile hit rate |
|---|---|---|---|
| Market only | 0.6861 | n/a | +6.8 pp [+4.9, +8.7] |
| The sim's probability alone | 0.6913 | worse | n/a |
| Signals only, no price (all inputs) | 0.6935 | -0.0074 [-0.0105, -0.0047] | +0.2 pp [-3.4, +3.5] |
| Market + first-test signals | 0.6881 | -0.0020 [-0.0038, -0.0004] | +4.8 pp |
| Market + all inputs | 0.6886 | -0.0025 [-0.0046, -0.0007] | +5.3 pp [+2.9, +7.5] |
| Gain of the new inputs over the first-test signals | | -0.0005 [-0.0023, +0.0011] | |

**Result 1: FAIL.** Adding sims, injury status, teammates out, matchup and referees to the market makes the chance slightly WORSE out of sample (the interval is below 0), and the new inputs add nothing over the first-test signals. Every market group (points, rebounds, assists, threes, combos) is negative or zero. The sim coefficient is about 0 (-0.003): given the market, the sim's pregame prop probability carries no information on these lines.
**Result 2: UNREADABLE.** 15 picks on 14 games (ROI +8% [-36%, +56%]).

**Injury input check (registered A3.1): FAILED.** My event-log out count equals the coordinator's table count on only 58.9% of 248 team-games (rule: unreliable above 20% disagreement). The definitions probably differ (my Out/Injured Reserve/Suspension vs their out flag); the injury features should not be trusted until the two are reconciled. Because the injury and teammates-out coefficients are tiny either way, a reconciled input is unlikely to change the verdict, but this test cannot rule it out.

**Reading:** with two registered tries (A1, A3) the market's own chance beats every price-free score we can build for NBA pregame props over this period. Not tested: the minutes projection (not saved), starters/lineup confirmed at tip, touches.
