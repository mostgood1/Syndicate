# Signal score test, NBA pregame props (registered 04:40Z in `signal_scoring_prereg_2026-12-26.md` A1; run 2026-12-26 04:13Z; betting change: no)

Script `scripts/signal_score_test_nba_props.py`; raw result `data_2026-12-26_signal_score_nba_props_result.json`. 45,792 lines (25,738 fit before 12-01; 20,054 test from 12-01 on, 124 games), 2 min, 167 MB, nice 19. Tries counted: 3 predictors x 5 market groups x 1 tier rule.

## Result 1: does the score rank by hit rate? NO.
| | log loss (test) | gain over market [95% CI, by game] | top-minus-bottom tercile hit rate [95% CI] |
|---|---|---|---|
| Market only (the no-vig fair) | 0.6864 | n/a | +6.6 pp [+5.0, +8.0] |
| Signals only, no price | 0.6929 | -0.0065 [-0.0091, -0.0041] (worse) | +1.7 pp [-1.3, +4.8] |
| Market + signals | 0.6877 | -0.0013 [-0.0031, +0.0004] (no gain) | +5.4 pp [+3.7, +7.3] |

By group (points, rebounds, assists, threes, combos) the market + signals gain is negative or zero in all five, every interval includes 0. The price-free score is clearly worse than the market's own chance; adding the market's chance back, the signals add nothing. PASS rule not met.

## Result 2: does the top tier pay? UNREADABLE.
5 picks on 5 games met the tier rule (ROI +39% [-32, +79%] means nothing at n=5).

## What this does and does not say
- The signals here are only what the box scores give as-of: form, minutes trend, back-to-back/rest/home, starter share. NOT included: the scouting minutes projection (which cuts MINUTES error 20-28%), teammates out, injury status, foul trouble, game script. A minutes projection that improves minutes does not show up here as a better over/under chance, because the book already prices expected minutes.
- So: the simple as-of features do not improve the chance beyond the market on NBA pregame props over three weeks of test (124 games). That agrees with the 10-13 NBA signal test (none supported). It is not a test of the richer signals.
- The market's own tercile ranking is already strong (+6.6 pp), which is the honest yardstick the score has to beat.
