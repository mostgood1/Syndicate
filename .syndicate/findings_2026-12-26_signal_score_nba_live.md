# Signal score test, NBA LIVE props and live game lines (registered as A2 in `signal_scoring_prereg_2026-12-26.md`; run 2026-12-26; betting change: no)

Script `scripts/signal_score_test_nba_live.py`; raw `data_2026-12-26_signal_score_nba_live_result.json`. 283 games (11-06..12-23); fit before 12-01, test from 12-01. 3.5 min, 373 MB peak, nice 19. Feed delay allowance 60 s (conservative; the swings thread's measured number is owed). Checkpoints 6..42 elapsed minutes.

## Live props: 56,881 lines (29,488 fit, 27,393 test, 118 test games)
| | log loss | gain over market [95% CI by game] | top-minus-bottom tercile hit rate |
|---|---|---|---|
| Market only | 0.6832 | n/a | +10.5 pp [+9.2, +12.2] |
| Signals only (no price) | 0.6906 | -0.0074 [-0.0093, -0.0053] | +5.8 pp [+3.8, +7.8] |
| Market + signals | 0.6826 | +0.0006 [-0.0006, +0.0019] | +10.3 pp [+8.6, +12.1] |
No checkpoint minute has a gain interval above 0. **Result 1: FAIL** (lower bound of the gain is below 0). **Result 2 (top tier at the next DK/Fanatics/FanDuel quote, one bet per game x player x market): 280 picks, 75 games, ROI +5.6% [-5.9, +17.3]. FAIL (readable, lower bound below 0).**

## Live game lines: 3,161 lines (1,648 fit, 1,513 test, 119 test games)
Market 0.6302; signals only 0.6400; market + signals 0.6363; gain -0.0060 [-0.0134, +0.0010]. Tercile gap: market +27.0, signals only +23.4, market + signals +30.4 pp (intervals wide). Tier: 30 picks on 29 games, UNREADABLE (below 100 picks). **Result 1: FAIL. Result 2: UNREADABLE.**

## Reading
- The market's own live chance ranks bets far better than any price-free score we can build from play-by-play state; adding the state signals back to the market adds nothing measurable.
- Foul trouble and blowout risk were in the score and add nothing beyond the market; not counted as new edge finds.
- Not tested: touches (no tracking data), a separate rotation-change signal, sharp line moves (a price signal; a separate later try). Feed delay not yet the measured one.
