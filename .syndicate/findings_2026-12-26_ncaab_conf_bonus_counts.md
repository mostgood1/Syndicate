# Men's NCAAB priced spots 12-08..12-21 by conference flag and bonus state (amendments 4 and 5; basketball owner; read only, betting change no)

ESPN play-by-play for 12-08..12-21 pulled once (scripts/build_ncaab_pbp_corpus.py --season 2027, rate 2, idle priority, into the owner's scratch folder; the live data root untouched). Script scripts/ncaab_late_totals_conf_bonus.py. Cells under 30 games are not read, 30-59 are THIN, 60+ read (as registered).
```
5:00 priced spots joined to ESPN play-by-play: 256  ({k: n} below)
  CONF: 34
  NONCONF: 222
  CONFT: 0
  POST: 0

COUNTS BY SPOT x CONFERENCE (games with a priced 5:00 spot)
  close (<=5)                {'CONF': 12, 'NONCONF': 62, 'CONFT': 0}
  margin 6-14                {'CONF': 8, 'NONCONF': 75, 'CONFT': 0}
  margin 20+                 {'CONF': 9, 'NONCONF': 56, 'CONFT': 0}
  close, neither in bonus    {'CONF': 1, 'NONCONF': 13, 'CONFT': 0}
  close, one in bonus        {'CONF': 4, 'NONCONF': 24, 'CONFT': 0}
  close, both in bonus       {'CONF': 7, 'NONCONF': 25, 'CONFT': 0}

BONUS SPLIT (amendment 4), all dates pooled, DEV and CONFIRM
B2a close over, neither in bonus | DEV             games   6  (under 30: not read)
B2a close over, neither in bonus | CONFIRM         games   8  (under 30: not read)
B2b close over, one in bonus | DEV                 games  12  (under 30: not read)
B2b close over, one in bonus | CONFIRM             games  16  (under 30: not read)
B2c close over, both in bonus | DEV                games  16  (under 30: not read)
B2c close over, both in bonus | CONFIRM            games  16  (under 30: not read)
B3a 6-14 over, both in bonus | DEV                 games  13  (under 30: not read)
B3a 6-14 over, both in bonus | CONFIRM             games  23  (under 30: not read)
B3b 6-14 over, not both | DEV                      games  24  (under 30: not read)
B3b 6-14 over, not both | CONFIRM                  games  23  (under 30: not read)

CONFERENCE SPLIT (amendment 5), DEV+CONFIRM pooled per cell (only >= 60 games is read)
B2 close over | CONF                               games  12  (under 60: not read)
B2 close over | NONCONF                      games   62  over wins  45.2%  ROI  -14.9% [-36.4, +9.1]  median gap   55s
B3 6-14 over | CONF                                games   8  (under 60: not read)
B3 6-14 over | NONCONF                       games   75  over wins  50.7%  ROI   -4.0% [-25.1, +18.1]  median gap   51s
B4 20+ under | CONF                                games   9  (under 60: not read)
B4 20+ under | NONCONF                             games  56  (under 60: not read)

FIRST-HALF spots joined: 251 {'CONF': 31, 'NONCONF': 220, 'CONFT': 0}
A1 over | CONF                                     games  31  (under 60: not read)
A1 over | NONCONF                            games  220  over wins  47.3%  ROI  -12.2% [-24.6, +0.4]  median gap  114s
A2 under | CONF                                    games  31  (under 60: not read)
A2 under | NONCONF                           games  220  under wins  52.7%  ROI   -2.0% [-14.4, +10.3]  median gap  114s
```

## Verdict
- Only 34 of the 256 priced 5:00 spots (13%) and 31 of 251 first-half spots are conference games. By cell: close 12, margin 6-14 8, margin 20+ 9. Nothing for Amyn's conference question can be read from this window; every conference cell is under the registered floor.
- The bonus cells are all under 30 games (the largest, close with both in the bonus, has 32 over both weeks). Not read. The "especially with teams in the bonus" version stays untested at prices until the forward window.
- Non-conference only, the cells that reach 60 games: close over -14.9% [-36.4, +9.1] (62 games), 6-14 over -4.0% [-25.1, +18.1] (75), first-half over -12.2% [-24.6, +0.4] (220), first-half under -2.0% [-14.4, +10.3] (220). None passes; none is conclusive.
