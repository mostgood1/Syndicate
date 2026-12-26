# A4: do projected minutes add to the market for NBA pregame props? (registered 2026-12-26) — FAIL, final for this feature
Betting change: no. Script `scripts/signal_score_test_nba_minutes_a4.py`; data `data_2026-12-26_signal_score_nba_minutes_a4_result.json`.

**Population.** 42,181 of the 45,792 A1 lines matched a `min_mean` (from `cards_sim_detail` files last written before 12:00Z on game day; 11-10 and 11-30 excluded) and a player with at least 5 prior games. Only 29 of the 75 clean dates have quoted prop lines in the quote ledger. Fit 22,493 lines (before 12-01); test 19,688 lines on 124 games.

**Result.** Log loss on test games: market 0.6864; market + first-test signals 0.6878; plus minutes 0.6880. Gain from adding minutes over the first-test signals: -0.0003, 98.75% interval [-0.0025, +0.0018] (95%: [-0.0020, +0.0013]). Market + signals + minutes against the market alone: -0.0016 [-0.0043, +0.0010].

**Guards, all four fail.**
1. Lower bound of the 98.75% interval above 0: no.
2. Beats the 95th percentile of 200 within-date shuffles of the minutes (+0.0003): no (real gain -0.0003; placebo mean +0.0001, max +0.0006).
3. Same sign in both halves of the test period (split 12-14): no (+0.0005 first, -0.0008 second).
4. Expected coefficient sign (`dmin` positive for the over): no (`dmin` -0.32 with `rmin` +0.32, the two nearly cancelling).

**Verdict.** Projected minutes, as the sim saved them before tip, add nothing to the market for NBA pregame props. Not a candidate for a forward test. Per the registration, no second variant on these games. Fourth failed try on the same games (A1, A2, A3, A4); the market's own chance stays the best single number.
