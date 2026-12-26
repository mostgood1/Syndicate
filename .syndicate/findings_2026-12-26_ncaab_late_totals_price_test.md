# Men's NCAAB 5:00-left rules B2, B3, B4 at REAL DraftKings full-game total prices, 12-08..12-21 (basketball owner; read only, betting change no)

Registered in prereg_2026-12-26_ncaab_totals_timing.md (amendments 1 and 2) before this ran. Script scripts/ncaab_late_totals_price_test.py. One spot per game: first ledger tick with clock <= T in period 2, state age <= 120 s, quote age <= 60 s. Price = first DraftKings over/under pair captured AFTER that tick (median gap about 55 s; this is the real next line, NOT 15-45 s). DEV 12-08..12-14, CONFIRM 12-15..12-21. Finals include OT. ROI uses the actual American prices (vig included). B1 was not run: the floor rule failed. Bonus not testable here (no fouls in the ledger). The window 12-22 on is not read.

```
finals 604  events with DraftKings full totals 618  ledger events 491

===== spot: first tick with <= 7:00 left (games with a priced spot: DEV 121, CONFIRM 149, OT 16)
B2 close (<=5) over | DEV                    games   35  over wins  34.3%  ROI  -35.9% [-62.8, -8.3]  median gap   53s
B2 close (<=5) over | CONFIRM                games   40  over wins  50.0%  ROI   -6.2% [-34.7, +23.1]  median gap   53s
B3 margin 6-14 over (exploratory) | DEV      games   35  over wins  51.4%  ROI   -3.7% [-35.8, +27.1]  median gap   75s
B3 margin 6-14 over (exploratory) | CONFIRM  games   56  over wins  60.7%  ROI  +13.1% [-10.7, +37.3]  median gap   56s
B4 margin 20+ under (exploratory) | DEV      games   34  under wins  64.7%  ROI  +22.0% [-11.0, +51.5]  median gap   54s
B4 margin 20+ under (exploratory) | CONFIRM  games   40  under wins  62.5%  ROI  +15.8% [-12.5, +42.9]  median gap   62s
all games over | DEV                         games  121  over wins  39.7%  ROI  -25.7% [-41.7, -9.1]  median gap   54s
all games over | CONFIRM                     games  149  over wins  51.0%  ROI   -4.7% [-19.7, +10.3]  median gap   57s
all games under | DEV                        games  121  under wins  60.3%  ROI  +13.3% [-3.2, +29.6]  median gap   54s
all games under | CONFIRM                    games  149  under wins  49.0%  ROI   -8.6% [-23.5, +6.4]  median gap   57s

===== spot: first tick with <= 6:00 left (games with a priced spot: DEV 121, CONFIRM 148, OT 16)
B2 close (<=5) over | DEV                    games   35  over wins  37.1%  ROI  -30.4% [-61.4, +1.3]  median gap   53s
B2 close (<=5) over | CONFIRM                games   41  over wins  53.7%  ROI   +0.6% [-27.3, +28.7]  median gap   54s
B3 margin 6-14 over (exploratory) | DEV      games   38  over wins  47.4%  ROI  -10.7% [-40.6, +19.0]  median gap   56s
B3 margin 6-14 over (exploratory) | CONFIRM  games   51  over wins  58.8%  ROI  +10.0% [-14.7, +35.8]  median gap   50s
B4 margin 20+ under (exploratory) | DEV      games   31  under wins  67.7%  ROI  +27.0% [-3.3, +57.3]  median gap   53s
B4 margin 20+ under (exploratory) | CONFIRM  games   40  under wins  65.0%  ROI  +19.9% [-9.1, +46.1]  median gap   58s
all games over | DEV                         games  121  over wins  42.1%  ROI  -20.9% [-37.2, -4.0]  median gap   53s
all games over | CONFIRM                     games  148  over wins  49.3%  ROI   -7.9% [-23.4, +7.3]  median gap   53s
all games under | DEV                        games  121  under wins  57.9%  ROI   +8.1% [-8.6, +24.4]  median gap   53s
all games under | CONFIRM                    games  148  under wins  50.7%  ROI   -5.7% [-20.7, +9.7]  median gap   53s

===== spot: first tick with <= 5:00 left (games with a priced spot: DEV 120, CONFIRM 136, OT 16)
B2 close (<=5) over | DEV                    games   34  over wins  41.2%  ROI  -22.7% [-52.2, +9.0]  median gap   51s
B2 close (<=5) over | CONFIRM                games   40  over wins  55.0%  ROI   +3.5% [-24.9, +31.5]  median gap   73s
B3 margin 6-14 over (exploratory) | DEV      games   37  over wins  45.9%  ROI  -12.4% [-43.2, +18.6]  median gap   65s
B3 margin 6-14 over (exploratory) | CONFIRM  games   46  over wins  52.2%  ROI   -1.5% [-29.7, +23.9]  median gap   47s
B4 margin 20+ under (exploratory) | DEV      games   33  under wins  72.7%  ROI  +35.4% [+5.8, +62.4]  median gap   56s
B4 margin 20+ under (exploratory) | CONFIRM  games   32  under wins  62.5%  ROI  +14.6% [-15.9, +44.8]  median gap   63s
all games over | DEV                         games  120  over wins  41.7%  ROI  -21.8% [-38.5, -4.9]  median gap   56s
all games over | CONFIRM                     games  136  over wins  46.3%  ROI  -12.5% [-28.4, +3.2]  median gap   53s
all games under | DEV                        games  120  under wins  58.3%  ROI   +9.6% [-7.2, +26.2]  median gap   56s
all games under | CONFIRM                    games  136  under wins  53.7%  ROI   -0.5% [-15.7, +15.2]  median gap   53s

===== spot: first tick with <= 4:00 left (games with a priced spot: DEV 113, CONFIRM 123, OT 15)
B2 close (<=5) over | DEV                    games   32  over wins  40.6%  ROI  -22.8% [-53.2, +12.2]  median gap   56s
B2 close (<=5) over | CONFIRM                games   37  over wins  51.4%  ROI   -2.8% [-33.7, +26.8]  median gap   80s
B3 margin 6-14 over (exploratory) | DEV      games   34  over wins  38.2%  ROI  -28.9% [-61.3, +1.3]  median gap   72s
B3 margin 6-14 over (exploratory) | CONFIRM  games   40  over wins  52.5%  ROI   -1.6% [-30.1, +26.6]  median gap   60s
B4 margin 20+ under (exploratory) | DEV      games   31  under wins  67.7%  ROI  +27.3% [-3.3, +57.7]  median gap   65s
B4 margin 20+ under (exploratory) | CONFIRM  games   27  under wins  63.0%  ROI  +18.3% [-17.7, +50.1]  median gap   65s
all games over | DEV                         games  113  over wins  38.9%  ROI  -27.4% [-44.1, -10.4]  median gap   65s
all games over | CONFIRM                     games  123  over wins  47.2%  ROI  -11.8% [-27.2, +3.5]  median gap   65s
all games under | DEV                        games  113  under wins  61.1%  ROI  +14.5% [-2.5, +31.8]  median gap   65s
all games under | CONFIRM                    games  123  under wins  52.8%  ROI   -0.7% [-16.3, +15.1]  median gap   65s

===== B4 at bigger margins, 5:00 spot (exploratory), all dates
margin >= 15 under                           games   99  under wins  63.6%  ROI  +17.4% [-0.0, +35.4]  median gap   57s
margin >= 18 under                           games   78  under wins  65.4%  ROI  +20.7% [+1.5, +41.1]  median gap   58s
margin >= 20 under                           games   65  under wins  67.7%  ROI  +25.1% [+3.7, +46.0]  median gap   57s
margin >= 25 under                           games   44  under wins  65.9%  ROI  +21.8% [-3.6, +47.1]  median gap   60s
```

## Verdict by the registered rule (PASS = CONFIRM lower bound > 0 at -110-type ROI, >= 60 games, same sign in DEV)
- B2 close-game over: FAIL / not supported at real prices. DEV loses at every minute (-23% to -36%), CONFIRM is flat (-6% to +4%), 36 to 41 games each, intervals wide. The floor says +1 point for the bonus; the book already has it, or more.
- B3 margin 6-14 over (exploratory): not supported. Sign flips between DEV and CONFIRM at 4 of 4 minutes.
- B4 margin 20+ under (exploratory): THIN, leaning the right way. Under wins 62-73% at every minute in both halves; at 5:00 DEV +35% [+5.8, +62.4] over 33 games, CONFIRM +14.6% [-15.9, +44.8] over 32 games. CONFIRM is under the 60-game floor and its interval includes 0, so it does not pass. Pooled over all dates (not the registered test, so exploratory twice): margin >= 20 +25.1% [+3.7, +46.0] over 65 games; >= 18 +20.7%; >= 15 +17.4% [0.0, +35.4]. A bigger margin and an earlier minute both look no worse, so the effect is not squeezed into the 5:00 line.
- Warning on the pooled "all games over/under" rows: DEV over lost -22% and CONFIRM over -12% to -5%; the first week and second week behave differently, which is why nothing is called from one week.

## Coverage
Of 491 ledger events and 604 final scores, 256 to 270 games get a priced spot at 5:00 (the rest fail the state-age or quote-age filter, or have no DraftKings pair after the tick). That is why every cell is 30 to 60 games. Probe nights (30 s book polling) and the forward window (12-27 on, graded once on or after 01-12) are what can lift these to a verdict.
