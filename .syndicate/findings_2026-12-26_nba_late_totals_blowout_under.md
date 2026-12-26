# NBA late-game blowout under: floor and real DraftKings prices, 10-20..12-25 (basketball owner; read only, betting change no)

Registered in prereg_2026-12-26_nba_late_totals_blowout_under.md before it ran. Script scripts/nba_late_totals_blowout_under.py. 12-26 (Portland-Washington, today) is excluded. Spots from ledger ticks (about 1 a minute; no NBA play-by-play on disk), finals incl. OT from games_nba_api.csv. DEV 10-20..11-30, CONFIRM 12-01..12-25.
```
games with ledger ticks 223, finals 456, spots built 828

== Q1 FLOOR: points from the spot to the end vs the clock alone (all dates), and how often the lead shrinks to <=10 with >60 s left (tick-sampled)
9:00 left, lead 10-14  games   48  to-go   39.1  clock-only   38.9  diff  +0.2 [-2.1, +2.5]  lead shrinks to <=10:   60% (29)  pts/min shrank 4.66 / held 4.73  OT 0
9:00 left, lead 15-19  games   17  to-go   34.2  clock-only   36.5  diff  -2.3 [-5.9, +1.3]  lead shrinks to <=10:   18% (3)  pts/min shrank 4.28 / held 4.30  OT 0
9:00 left, lead 20-24  games   14  to-go   34.3  clock-only   38.3  diff  -4.0 [-7.2, -0.6]  lead shrinks to <=10:    7% (1)  pts/min shrank 5.79 / held 4.26  OT 0
9:00 left, lead 25+    games   22  to-go   40.7  clock-only   40.6  diff  +0.1 [-2.4, +2.8]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.81  OT 0
7:00 left, lead 10-14  games   35  to-go   30.2  clock-only   28.7  diff  +1.5 [-1.2, +4.1]  lead shrinks to <=10:   57% (20)  pts/min shrank 4.70 / held 4.97  OT 0
7:00 left, lead 15-19  games   24  to-go   29.1  clock-only   30.1  diff  -1.0 [-3.8, +2.2]  lead shrinks to <=10:   12% (3)  pts/min shrank 4.52 / held 4.41  OT 0
7:00 left, lead 20-24  games   16  to-go   28.4  clock-only   29.8  diff  -1.3 [-5.4, +2.6]  lead shrinks to <=10:    6% (1)  pts/min shrank 6.95 / held 4.50  OT 0
7:00 left, lead 25+    games   20  to-go   29.1  clock-only   31.1  diff  -2.0 [-4.4, +0.2]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.55  OT 0
5:00 left, lead 10-14  games   40  to-go   19.8  clock-only   19.4  diff  +0.4 [-1.4, +2.2]  lead shrinks to <=10:   57% (23)  pts/min shrank 4.63 / held 4.62  OT 0
5:00 left, lead 15-19  games   19  to-go   21.7  clock-only   20.8  diff  +1.0 [-1.5, +3.5]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.87  OT 0
5:00 left, lead 20-24  games   20  to-go   19.6  clock-only   21.3  diff  -1.7 [-3.8, +0.4]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.52  OT 0
5:00 left, lead 25+    games   18  to-go   18.4  clock-only   21.2  diff  -2.8 [-4.8, -0.7]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.16  OT 0
3:00 left, lead 10-14  games   41  to-go   11.8  clock-only   10.3  diff  +1.5 [+0.2, +2.9]  lead shrinks to <=10:   41% (17)  pts/min shrank 5.96 / held 4.65  OT 0
3:00 left, lead 15-19  games   19  to-go   11.3  clock-only   11.4  diff  -0.1 [-1.7, +1.6]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.49  OT 0
3:00 left, lead 20-24  games   21  to-go   10.7  clock-only   11.5  diff  -0.8 [-2.1, +0.7]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.50  OT 0
3:00 left, lead 25+    games   19  to-go   11.1  clock-only   12.0  diff  -0.9 [-2.8, +0.7]  lead shrinks to <=10:    0% (0)  pts/min shrank - / held 4.40  OT 0

== Q2 PRICE: the UNDER at the real next DraftKings price after the vig (DEV 10-20..11-30 | CONFIRM 12-01..12-25)
9:00 left, lead 10-14      | DEV:  21 games (under 30, not read) | CONFIRM:  26 games (under 30, not read)
9:00 left, lead 15-19      | DEV:   8 games (under 30, not read) | CONFIRM:   9 games (under 30, not read)
9:00 left, lead 20-24      | DEV:   5 games (under 30, not read) | CONFIRM:   9 games (under 30, not read)
9:00 left, lead 25+        | DEV:   7 games (under 30, not read) | CONFIRM:  15 games (under 30, not read)
9:00 left, lead 15+ pooled | DEV:  20 games (under 30, not read) | CONFIRM:  33 games, under wins  42%, ROI -20.9% [-50,+8], gap 45s THIN
7:00 left, lead 10-14      | DEV:  16 games (under 30, not read) | CONFIRM:  17 games (under 30, not read)
7:00 left, lead 15-19      | DEV:  10 games (under 30, not read) | CONFIRM:  13 games (under 30, not read)
7:00 left, lead 20-24      | DEV:   6 games (under 30, not read) | CONFIRM:  10 games (under 30, not read)
7:00 left, lead 25+        | DEV:   5 games (under 30, not read) | CONFIRM:  14 games (under 30, not read)
7:00 left, lead 15+ pooled | DEV:  21 games (under 30, not read) | CONFIRM:  37 games, under wins  46%, ROI -15.6% [-46,+14], gap 50s THIN
5:00 left, lead 10-14      | DEV:  17 games (under 30, not read) | CONFIRM:  20 games (under 30, not read)
5:00 left, lead 15-19      | DEV:   9 games (under 30, not read) | CONFIRM:  10 games (under 30, not read)
5:00 left, lead 20-24      | DEV:   5 games (under 30, not read) | CONFIRM:  14 games (under 30, not read)
5:00 left, lead 25+        | DEV:   5 games (under 30, not read) | CONFIRM:  13 games (under 30, not read)
5:00 left, lead 15+ pooled | DEV:  19 games (under 30, not read) | CONFIRM:  37 games, under wins  43%, ROI -20.0% [-49,+10], gap 46s THIN
3:00 left, lead 10-14      | DEV:  22 games (under 30, not read) | CONFIRM:  17 games (under 30, not read)
3:00 left, lead 15-19      | DEV:   6 games (under 30, not read) | CONFIRM:   9 games (under 30, not read)
3:00 left, lead 20-24      | DEV:   8 games (under 30, not read) | CONFIRM:  12 games (under 30, not read)
3:00 left, lead 25+        | DEV:   5 games (under 30, not read) | CONFIRM:  13 games (under 30, not read)
3:00 left, lead 15+ pooled | DEV:  19 games (under 30, not read) | CONFIRM:  34 games, under wins  44%, ROI -17.0% [-49,+15], gap 46s THIN
```

## What it says (plainly: the data is too thin to answer "from what lead and when")
- **Coverage:** only 223 games have period-4 ledger ticks in this window (456 finals exist), so each lead bin at each time holds 5 to 26 games for the price test, 14 to 48 for the floor. Every single price cell is under the registered 30-game floor and is NOT read. Only the pooled lead >= 15 cells reach 33-37 games (CONFIRM only), and they are THIN.
- **Floor (descriptive):** from 5:00 left, NBA blowouts score slightly BELOW the clock alone: lead 25+ -2.8 [-4.8, -0.7] over 18 games; lead 20-24 -1.7 [-3.8, +0.4]; lead 15-19 +1.0 [-1.5, +3.5] (19 games); lead 10-14 +0.4. That is the opposite sign to college, where blowouts scored above the clock. From 3:00 left the effect is -0.8 to -0.9 in the 20+ bins, inside the intervals. So the floor leans toward an under at a 20+ lead but by one to three points, not a big mover.
- **Shrink:** from a 10-14 lead, 57-60% of games dip to a 10-point lead or less at some later minute (tick-sampled, so at least that many). From 15-19 it was 18% at 9:00 and 12% at 7:00 left (3 of 17, 3 of 24 games) and 0% from 5:00; from 20+ it was 0 to 7% (1 game). Points per minute when the lead shrank vs held: about the same for 10-14 (4.7 vs 4.7); the small shrink cells have too few games to say.
- **Price:** pooled lead >= 15, CONFIRM only: under won 42-46% and lost 16-21% after the vig at all four times, on 33-37 games (intervals about [-50%, +10%]). DEV cells are 19-21 games each, not read. No sign that the book misprices the blowout under; the one place with a sample says the opposite.
- **Today's loss in this frame:** a lead of 15-19 at 8:17 left in the fourth is in the 9:00 / 7:00 15-19 bins. In those bins the lead shrank to 10 or less in 3 of 17 and 3 of 24 games. That the lead went to 7 and the total passed the line is a roughly 1-in-6 to 1-in-8 event in this sample, not a freak; but the sample is tiny.
