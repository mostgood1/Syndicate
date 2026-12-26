# NBA late-game totals by lead and minute from ESPN play-by-play, 10-20..12-25, 458 games (basketball owner; read only, betting change no)

Registered before any result in prereg_2026-12-26_nba_late_totals_blowout_under.md (+ amendment 1). Collector scripts/collect_espn_nba_pbp.py (public ESPN feed, scratch folder, 2 requests/s, idle priority); analysis scripts/nba_late_totals_pbp.py. 12-26 excluded. Spot = state at the last play before the clock reaches T in period 4; price = the first DraftKings over/under pair captured after that play's wall clock (gap in each row). Penalty = 4+ team fouls in period 4 by the team (the next foul sends the opponent to the line).
```
games with play-by-play 458  spots 1832  with a DraftKings pair after the spot 1729

== Q1 FLOOR by lead and minute (period 4, all dates)
9:00 left, lead 10-14  games   84  to-go   42.3  clock-only   42.9  diff  -0.6 [-2.5,+1.4]  lead falls to <=10:  77% (65)  pts/min shrank 4.63 / held 4.61  OT 2
9:00 left, lead 15-19  games   52  to-go   42.4  clock-only   43.7  diff  -1.3 [-3.8,+1.1]  lead falls to <=10:  37% (19)  pts/min shrank 4.93 / held 4.47  OT 0
9:00 left, lead 20-24  games   32  to-go   41.3  clock-only   44.0  diff  -2.6 [-5.7,+0.4]  lead falls to <=10:   9% (3)  pts/min shrank 5.76 / held 4.41  OT 0
9:00 left, lead 25+    games   56  to-go   41.4  clock-only   43.6  diff  -2.1 [-4.0,-0.3]  lead falls to <=10:   0% (0)  pts/min shrank - / held 4.53  OT 0
7:00 left, lead 10-14  games   83  to-go   34.4  clock-only   33.7  diff  +0.7 [-1.1,+2.5]  lead falls to <=10:  78% (65)  pts/min shrank 4.85 / held 4.71  OT 1
7:00 left, lead 15-19  games   58  to-go   32.9  clock-only   33.4  diff  -0.5 [-2.7,+1.8]  lead falls to <=10:  28% (16)  pts/min shrank 4.96 / held 4.49  OT 0
7:00 left, lead 20-24  games   37  to-go   32.4  clock-only   34.3  diff  -1.9 [-4.6,+0.8]  lead falls to <=10:   3% (1)  pts/min shrank 5.72 / held 4.50  OT 0
7:00 left, lead 25+    games   55  to-go   31.0  clock-only   34.2  diff  -3.1 [-4.6,-1.7]  lead falls to <=10:   0% (0)  pts/min shrank - / held 4.36  OT 0
5:00 left, lead 10-14  games   92  to-go   24.8  clock-only   23.8  diff  +1.0 [-0.5,+2.6]  lead falls to <=10:  74% (68)  pts/min shrank 4.89 / held 4.70  OT 1
5:00 left, lead 15-19  games   51  to-go   24.2  clock-only   24.2  diff  -0.0 [-2.0,+1.9]  lead falls to <=10:  24% (12)  pts/min shrank 5.12 / held 4.56  OT 0
5:00 left, lead 20-24  games   50  to-go   22.0  clock-only   24.7  diff  -2.7 [-4.5,-0.8]  lead falls to <=10:   0% (0)  pts/min shrank - / held 4.28  OT 0
5:00 left, lead 25+    games   50  to-go   21.3  clock-only   24.5  diff  -3.2 [-4.6,-1.9]  lead falls to <=10:   0% (0)  pts/min shrank - / held 4.15  OT 0
3:00 left, lead 10-14  games   84  to-go   16.4  clock-only   14.4  diff  +2.0 [+0.6,+3.4]  lead falls to <=10:  65% (55)  pts/min shrank 5.65 / held 4.46  OT 0
3:00 left, lead 15-19  games   57  to-go   14.0  clock-only   14.5  diff  -0.5 [-2.0,+1.1]  lead falls to <=10:   7% (4)  pts/min shrank 7.47 / held 4.29  OT 0
3:00 left, lead 20-24  games   46  to-go   13.7  clock-only   15.2  diff  -1.4 [-2.7,-0.1]  lead falls to <=10:   0% (0)  pts/min shrank - / held 4.36  OT 0
3:00 left, lead 25+    games   54  to-go   13.4  clock-only   15.0  diff  -1.6 [-2.8,-0.4]  lead falls to <=10:   0% (0)  pts/min shrank - / held 4.26  OT 0

== Q1 FLOOR, close games (lead <= 5) by BOTH teams with 4+ team fouls in period 4
9:00 left, close, not both         games  146  diff  +1.9 [+0.2,+3.5]  OT 10
7:00 left, close, not both         games  135  diff  +2.8 [+1.2,+4.5]  OT 12
5:00 left, close, both in penalty  games   15  diff  +6.9 [+1.2,+13.8]  OT 2
5:00 left, close, not both         games  117  diff  +3.5 [+1.8,+5.4]  OT 13
3:00 left, close, both in penalty  games   36  diff  +5.7 [+2.4,+9.8]  OT 5
3:00 left, close, not both         games  104  diff  +3.9 [+2.2,+5.6]  OT 11

== Q2 PRICE: UNDER by lead (DEV 10-20..11-30 | CONFIRM 12-01..12-25)
9:00 left, lead 10-14      | DEV :  52 games, under wins  54%, ROI  +0.5% [-27,+25], gap 88s THIN | CONFIRM :  28 games (under 30, not read)
9:00 left, lead 15-19      | DEV :  33 games, under wins  55%, ROI  +2.2% [-31,+35], gap 123s THIN | CONFIRM :  15 games (under 30, not read)
9:00 left, lead 20-24      | DEV :  21 games (under 30, not read) | CONFIRM :   9 games (under 30, not read)
9:00 left, lead 25+        | DEV :  34 games, under wins  65%, ROI +21.0% [-7,+49], gap 67s THIN | CONFIRM :  19 games (under 30, not read)
9:00 left, lead 15+ pooled | DEV :  88 games, under wins  57%, ROI  +6.4% [-13,+26], gap 97s | CONFIRM :  43 games, under wins  49%, ROI  -8.3% [-38,+18], gap 45s THIN
7:00 left, lead 10-14      | DEV :  58 games, under wins  50%, ROI  -6.5% [-31,+19], gap 117s THIN | CONFIRM :  22 games (under 30, not read)
7:00 left, lead 15-19      | DEV :  36 games, under wins  53%, ROI  -1.7% [-33,+30], gap 96s THIN | CONFIRM :  18 games (under 30, not read)
7:00 left, lead 20-24      | DEV :  24 games (under 30, not read) | CONFIRM :  11 games (under 30, not read)
7:00 left, lead 25+        | DEV :  36 games, under wins  64%, ROI +19.4% [-8,+49], gap 109s THIN | CONFIRM :  18 games (under 30, not read)
7:00 left, lead 15+ pooled | DEV :  96 games, under wins  54%, ROI  +1.2% [-17,+20], gap 100s | CONFIRM :  47 games, under wins  51%, ROI  -4.6% [-32,+22], gap 41s THIN
5:00 left, lead 10-14      | DEV :  62 games, under wins  44%, ROI -18.8% [-43,+5], gap 70s | CONFIRM :  27 games (under 30, not read)
5:00 left, lead 15-19      | DEV :  34 games, under wins  50%, ROI  -6.6% [-39,+26], gap 80s THIN | CONFIRM :  13 games (under 30, not read)
5:00 left, lead 20-24      | DEV :  33 games, under wins  48%, ROI  -8.2% [-42,+26], gap 90s THIN | CONFIRM :  15 games (under 30, not read)
5:00 left, lead 25+        | DEV :  32 games, under wins  62%, ROI +16.7% [-14,+46], gap 131s THIN | CONFIRM :  18 games (under 30, not read)
5:00 left, lead 15+ pooled | DEV :  99 games, under wins  54%, ROI  +0.4% [-18,+18], gap 91s | CONFIRM :  46 games, under wins  57%, ROI  +5.9% [-22,+33], gap 42s THIN
3:00 left, lead 10-14      | DEV :  54 games, under wins  52%, ROI  -3.0% [-28,+22], gap 70s THIN | CONFIRM :  25 games (under 30, not read)
3:00 left, lead 15-19      | DEV :  38 games, under wins  63%, ROI +17.4% [-12,+44], gap 99s THIN | CONFIRM :  16 games (under 30, not read)
3:00 left, lead 20-24      | DEV :  26 games (under 30, not read) | CONFIRM :  13 games (under 30, not read)
3:00 left, lead 25+        | DEV :  33 games, under wins  61%, ROI +12.2% [-19,+42], gap 89s THIN | CONFIRM :  19 games (under 30, not read)
3:00 left, lead 15+ pooled | DEV :  97 games, under wins  62%, ROI +16.3% [-3,+34], gap 94s | CONFIRM :  48 games, under wins  46%, ROI -14.3% [-42,+11], gap 41s THIN

== Q2 PRICE: close-game (<=5) OVER by both teams in the penalty
9:00 left CLOSE_BOTH      | DEV :   0 games (under 30, not read) | CONFIRM :   0 games (under 30, not read)
9:00 left CLOSE_NOT_BOTH  | DEV :  84 games, over wins  44%, ROI -17.9% [-38,+0], gap 81s | CONFIRM :  52 games, over wins  52%, ROI  -3.0% [-28,+22], gap 47s THIN
7:00 left CLOSE_BOTH      | DEV :   2 games (under 30, not read) | CONFIRM :   0 games (under 30, not read)
7:00 left CLOSE_NOT_BOTH  | DEV :  80 games, over wins  50%, ROI  -6.1% [-28,+13], gap 107s | CONFIRM :  49 games, over wins  49%, ROI  -8.0% [-35,+18], gap 36s THIN
5:00 left CLOSE_BOTH      | DEV :  11 games (under 30, not read) | CONFIRM :   4 games (under 30, not read)
5:00 left CLOSE_NOT_BOTH  | DEV :  66 games, over wins  53%, ROI  -0.3% [-21,+23], gap 66s | CONFIRM :  42 games, over wins  48%, ROI -11.7% [-39,+18], gap 33s THIN
3:00 left CLOSE_BOTH      | DEV :  22 games (under 30, not read) | CONFIRM :  11 games (under 30, not read)
3:00 left CLOSE_NOT_BOTH  | DEV :  51 games, over wins  55%, ROI  +1.7% [-23,+27], gap 67s THIN | CONFIRM :  41 games, over wins  59%, ROI  +9.5% [-18,+37], gap 38s THIN
```

## Plain answers
- **Is a blowout under worth betting in the NBA?** Not proven. At 20+ the floor leans under by 2 to 3 points over the clock (lead 25+: -3.1 [-4.6, -1.7] at 7:00, -3.2 [-4.6, -1.9] at 5:00; lead 20-24: -2.7 [-4.5, -0.8] at 5:00; 32 to 56 games a cell). But in the price test no cell passes: lead 25+ under returned +12% to +21% at all four times in the first half of the season (32 to 36 games each, intervals include 0, THIN) and the second half has fewer than 30 games per cell, so it can't confirm. Pooled 15+ is a wash (first half +0% to +16%, second half -14% to +6%, 43-48 games).
- **From what lead and time?** The lead matters more than the clock. At 15 to 19 points the lead falls to 10 or less in 37% of games from 9:00 left, 28% from 7:00 and 24% from 5:00 (and 7% from 3:00), and scoring then runs about 5.0 to 5.8 points a minute against 4.5 when it holds. 20 to 24: 9%, 3%, 0%, 0%. 25+: never in this sample. So a 15 to 19 lead is not a safe under at any of these times; 20+ is where the floor turns.
- **Today's Portland-Washington** (18-point lead at about 8:17 left): in this sample a 15 to 19 lead at 9:00 left shrank to 10 or less in 19 of 52 games (37%), so the lead going to 7 was an ordinary outcome, about one game in three. The under from a 15 to 19 lead returned about break-even at best (first half of the season +2% over 33 games at 9:00; second half too few games to read). Not a freak, and not a proven edge.
- **Close games (lead 5 or less) and the penalty:** floor +1.9 to +3.9 points over the clock. Both teams in the penalty at 3:00 left: +5.7 [+2.4, +9.8] over 36 games against +3.9 for the rest (104 games); at 5:00, +6.9 [+1.2, +13.8] over 15 games. So the penalty adds about 2 points, with wide intervals. At prices: close overs are break-even or worse in nearly every cell (ROI -18% to +10%, intervals about +-25%); the CLOSE_BOTH cells have 0 to 22 priced games, not read.
- **Quote timing** is the weak link: the next DraftKings pair came a median 33 to 131 seconds after the spot.
