# Men's NCAAB first-half total at ~10:00 left, spot A (A1-A6), real DraftKings h1 prices, 12-08..12-21 (basketball owner; read only, betting change no)

Registered in prereg_2026-12-26_ncaab_totals_timing.md amendment 3 before this ran. Script scripts/ncaab_h1_totals_price_test.py (DEV 12-08..12-14, CONFIRM 12-15..12-21; the 12-22 on window not read). Spot = first tick with <= 10:00 left in period 1, state age <= 120 s, quote age <= 60 s (median clock at the spot 9:11 left); price = first DraftKings h1 pair after it (median gap 78 s DEV, 126 s CONFIRM, coarse because first-half quotes come about every 225 s); settles on first-half points.
```
first-half finals 604  events with DK h1 totals 604  priced spots: DEV 128, CONFIRM 126; median clock 551s
A1 over, all | DEV                           games  128  over wins  45.3%  ROI  -15.8% [-31.7, +0.2]  median gap   78s
A1 over, all | CONFIRM                       games  126  over wins  50.0%  ROI   -7.2% [-24.2, +8.8]  median gap  126s
A2 under, all | DEV                          games  128  under wins  54.7%  ROI   +1.2% [-14.6, +16.9]  median gap   78s
A2 under, all | CONFIRM                      games  126  under wins  50.0%  ROI   -6.5% [-22.7, +11.2]  median gap  126s
A3 hot over (so far >= prorated line +4) | DEV games    9  over wins  66.7%  ROI  +24.8% [-37.6, +69.5]  median gap   78s
A3 hot over (so far >= prorated line +4) | CONFIRM games   10  over wins  70.0%  ROI  +29.1% [-26.9, +82.8]  median gap  152s
A4 hot under | DEV                           games    9  under wins  33.3%  ROI  -38.4% [-80.0, +23.2]  median gap   78s
A4 hot under | CONFIRM                       games   10  under wins  30.0%  ROI  -42.7% [-100.0, +15.1]  median gap  152s
A5 cold over (so far <= prorated line -4) | DEV games   24  over wins  33.3%  ROI  -37.1% [-69.1, +1.3]  median gap   81s
A5 cold over (so far <= prorated line -4) | CONFIRM games   21  over wins  47.6%  ROI  -10.4% [-47.2, +27.5]  median gap  150s
A6 cold under | DEV                          games   24  under wins  66.7%  ROI  +22.1% [-15.6, +53.5]  median gap   81s
A6 cold under | CONFIRM                      games   21  under wins  52.4%  ROI   -2.8% [-39.9, +33.8]  median gap  150s
-- mean (actual first-half total minus the DK h1 line), DEV / CONFIRM: -0.35 / +0.21
```

## Verdict
- No cell passes. A1 and A2 (over or under, all games): both weeks near or below break-even after the vig, and the first-half line is unbiased (actual minus line -0.35 and +0.21 points). A3-A6 (hot/cold pace) have only 9 to 24 games a cell, so they are THIN: hot-over and cold-under lean the right way, but 9 to 10 games say nothing.
- Missing for the first-half question as Amyn means it: shooting luck (FG% against pace), fouls and the bonus, and who is on the bench. The ledger holds none of them. Fouls for these games need ESPN play-by-play for about 600 games (scripts/build_ncaab_pbp_corpus.py, ~4 minutes at 3 requests/s at idle priority), not run yet.
- The first-half quote cadence (median gap about 225 s) is too coarse to say anything about "wait for the under-8 timeout"; that needs the faster book polling, which the probe nights give for the full game only.
