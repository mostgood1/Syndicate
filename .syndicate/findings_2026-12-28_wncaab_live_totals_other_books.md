# W1 rule at the other books: first read (2026-12-28) -- result of `prereg_2026-12-28_wncaab_live_totals_other_books.md`
Script `scripts/evaluation_feeds/strategy_hunt/wncaab_other_books.py` (committed before its first outcome read); one run, 5 tests, nothing re-cut.
Data: fleet ledger and quote log read over `ssh syndicate-ro`, ESPN finals; women's slates 11-02..12-28. Projection = the ledger's `model_total_mean` AS SERVED (the daily total-probability calibration changes only the probability, not the mean the rule reads; engine rates fitted on earlier outcomes were not audited, so a pass would still be "supporting evidence").
Sets: 643 ledger games; clean (no DraftKings in-play quote, 11-08..12-21) 283; final (12-22..12-28) 43. Finals unmatched 10 of 326.
| book | clean bets | clean games | return | 99% interval | verdict |
|---|---|---|---|---|---|
| betrivers | 250 | 113 | -2.5% | -25.1, +18.3 | OPEN |
| betmgm | 248 | 115 | +8.4% | -11.2, +28.8 | OPEN |
| fanduel | 114 | 50 | -5.0% | -30.7, +23.8 | OPEN |
| bovada | 117 | 64 | +19.6% | -5.7, +42.4 | OPEN |
| caesars | 8 | 5 | -5.5% | -100, +89 | OPEN |
No book passed, so the final set was not read. The intervals are +-20 points wide at about 115 games: this sample cannot tell +5% from -5%. A +2% edge needs roughly 40x the games for an interval of +-3 points.
