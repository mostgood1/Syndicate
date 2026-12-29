# Findings 2026-12-28: NBA late-Out news lag (as registered), W1 recording and flag counts, live reads

Scripts: `scripts/basketball_hunt/` (news_counts.py, espn_box.py, news_test.py, pull.sh; w1_counts.py; rem.py and w2h.py for the late-game and halftime lookups; build_* for the lookup CSVs). Rules: `.syndicate/prereg_2026-12-28_nba_news_lag.md` (pushed before the run), `.syndicate/prereg_2026-12-28_live_stretch_markets.md` (S1-S5, counts not yet run).

## NBA late "Out" news (ESPN injury log, DraftKings, 10-13..12-27)
- 2,539 Out reports; 87 regulars (DK points line >= 14.5 before the report) reported 30 min to 3 h before tip; 42 had teammate props quoted before and within 20 min after the report: 512 affected prop-lines, 4,224 control lines.
- P-A CLV affected minus control: -0.09 probability points [-0.31, +0.13], 38 events (pass needs +1.0). Over hit 46.8% vs price 50.1% (-3.3 pts [-9.5, +2.4], 506 lines); return at the over price -12.3% [-23.2, -1.9].
- Game lines: news team's spread move after the report +0.02 points [-0.24, +0.32] (42 events; needs +0.5); total move -0.03 [-0.34, +0.27] (37 events, below the 40 minimum: not enough data). Bets at the price at the report: other side of spread +0.7% [-29.7, +32.0] (40), under -23.0% [-53.8, +11.2] (37).
- Verdict: NO EVIDENCE of a lag at the 10-minute scale. A lag under about 10 minutes, or news priced before ESPN's capture, cannot be seen. Note status values in the log are Out / Day-To-Day (no "Doubtful"), so only Out was tested.

## W1-DK recording and counts (12-22, 12-23, 12-27, 12-28 so far; counts only, no outcomes)
- No recording gap: 12-24..12-26 had no women's games. Fanatics has never appeared in the women's quote log (men's: 966 rows on 12-28); DraftKings in play for women's: 9 of 25 recorded games on 12-22.
- Flags 75 over four slates; 26 (35%) had the price open (fresh <= 20 s or in books_key); games with an open flag 13. Read at 100 games: about 01-25 to 02-01.

## Live late-game lookups (saved to `/home/syndicate-dev/basketball_lookups/`)
Men's 2025-26 regular season, margin 0-5 at 5:08 of the 2nd half: 1,687 games, mean 24.85 more points (OT included), P(>= 20) 0.686. Women's 2026-27 (11-03..12-21, regulation-only): second halves average 3 to 6 points MORE than first halves even after a big halftime lead; halftime lead 17-26 with 56-68 first-half points: P(total < 126.5) 0.458, P(< 129.5) 0.547 (201 games).

## Stretch rules S1-S5 (prereg_2026-12-28_live_stretch_markets.md): counts, and the one DEV read
- Men's second half (DK h2 totals, DEV 12-08..12-14, CONFIRM 12-15..12-21): 213 spots with a DK pair within 120 s. S1 (a team with 7+ fouls in H2 at 10:00 left, over): 105 (DEV 49, CONFIRM 56). DEV read: 23 wins, 26 losses, return -13.2% [-39.4, +13.5]; wrong sign, so S1 is dropped and CONFIRM is not read. S2 (10+ point run in the last 5:00, under): 18 (DEV 13, CONFIRM 5), too few.
- NBA (ESPN play-by-play, 458 games 10-20..12-25): S3 (Q4 at 6:00, lead 20+): 98 games meet the condition, 43 priced (DEV 29, CONFIRM 14); S4: 41 meet, 16 priced (9/7); S5: 31 meet, 16 priced (10/6). None reaches 30 in CONFIRM, so none is read.
- Deviation to note: the NBA ledger has no game-clock field, so the NBA spot uses the play-by-play clock and its wallclock stamp (the price is the first DK pair at or after that time, within 120 s). The men's spots use the ledger tick as registered.
- Forward reading: S2 about 1.3 priced games a day (60 by about 02-12), S3 about 0.7 a day (60 by about late March), S4 and S5 about 0.25 a day (read by season end only).

## W6 and W2 reads (registered in amendments 1 and 2 before reading)

- W6 men's full-game total under, margin 20+ with 5:00 left, bet only when line minus score is 21 or more (best line across all bettable books, fresh pair).
  - Discovery 11-05..12-07: 218 games, under won 74.8%, mean price -111, return +37.2% [+26.9, +47.5]. Mean implied remaining points 23.3, actual 19.8.
  - 12-08..12-21: 80 games, +44.1% [+26.8, +60.5]. Already read for B4, so descriptive only, not confirmation.
  - By book (discovery): BetMGM 106 games +34.6%, BetRivers 55 +37.6%, FanDuel 21 +54.2%, DraftKings 14 +46.3%, Bovada 12 +39.4%.
  - Not a bet yet: confirmation is forward games from 12-29 at 60 priced games. Family tries now 10.
- W2 men's H2 total, 10-point run in last 5:00, under: discovery 58 games +12.6% [-11.3, +34.3] THIN; 12-08..12-21 27 games not read.
- NBA W3-W5 not read (counts too small).
Betting change: no.
