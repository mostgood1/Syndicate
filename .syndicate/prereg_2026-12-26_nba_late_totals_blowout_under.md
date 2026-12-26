PRE-REGISTERED 2026-12-26 (~2:45 PM CST), before any NBA late-game total outcome was read. Basketball owner. Read only, betting change no. Prompted by Amyn's loss on Portland-Washington (under 229.5 with 8:17 left and an 18-point lead; the game is today, 12-26, and is EXCLUDED from every window below).
QUESTION (Amyn): is a blowout under worth betting in the NBA, and from what lead and time? Two separate answers, as for college: (Q1) on the floor, (Q2) at real DraftKings prices after the vig.

DATA. NBA live ledger (state_period, state_clock_seconds, state_home/away_score per ~1 minute tick; ledger name `live_gameline_ledger_<date>.jsonl` under nba_source), DraftKings full-game total quotes (`tracking/book_quotes`, with capture time, line, American price),
finals including OT from `raw/games_nba_api.csv`. No NBA play-by-play is on disk, so the floor uses the ledger ticks (about one a minute): "lead at that moment" and "lead later" are read from ticks, not every play.
Windows: DEV 10-20..11-30, CONFIRM 12-01..12-25. 12-26 on is not opened (forward, graded once after the 01-05 list is settled).

SPOTS (one per game per time T; T in {9:00, 7:00, 5:00, 3:00} left in period 4): the first tick in period 4 with clock <= T, state age <= 120 s. LEAD = |home - away| at that tick, bins 10-14, 15-19, 20-24, 25+.
Q1 FLOOR, per T and bin: points scored from the spot to the end of the game (incl. OT) vs the clock-alone expectation (points per second so far x seconds left); games; game-clustered bootstrap interval (2,000, seed 20270112).
   SHRINK: the share of games in the bin whose lead falls to 10 or less at some later tick with more than 60 s left (tick-sampled, so a lower bound on how often it happens), and points per minute from the spot for games that did vs did not.
Q2 PRICE, under side only (the question is the blowout under): at the spot, the first DraftKings full-game over/under pair (same line) captured after the tick; the under bought at its own American price; settles on the final total incl. OT; pushes dropped; ROI after the vig; one bet per game per cell; bootstrap by game.
   Cells: 4 times x 4 lead bins = 16, plus pooled lead >= 15 at each time = 4. 20 hypotheses, Benjamini-Hochberg q = 0.10 on DEV picks which go to CONFIRM; PASS = CONFIRM lower bound > 0 AND >= 60 games AND same sign in DEV. Under 60 games is THIN; under 30 is not read.
   A PASS only earns a phase-2 check on faster book polling and a forward read. Nothing here is called a bet; Ask says "Not proven yet".
LIMITS written down now: quote cadence (median gap to the next DraftKings pair can be a minute or more, reported per cell); today's live line moves fastest late in blowouts, so a stale quote flatters the under (the quote moves toward the lower total as the clock runs) and the gap is reported so that bias can be seen.
ERRATUM (same hour, before any result): the LIMITS line above has the direction wrong. The price used is the first quote AFTER the tick, so a long gap means the bettor faces a LATER, lower total (harder for the under). A long gap therefore works AGAINST the under in this test, not for it. The gap is still reported per cell.

AMENDMENT 1 (2026-12-26 ~2:50 PM CST, coordinator go-ahead; before any play-by-play result was read): the read by lead and minute from ESPN NBA play-by-play, and the close-game bonus split.
  Source: ESPN's public scoreboard + summary feed for every NBA game 10-20..12-25 (new script scripts/collect_espn_nba_pbp.py, 2 requests/s, written to the owner's scratch folder only).
  Spots now come from the plays themselves: the state is the last play before the clock reaches T (9:00, 7:00, 5:00, 3:00 left in period 4), the lead is read there, the spot time is that play's wall clock, and the shrink question
  uses every later play ("the lead fell to 10 or less at some point with more than 60 s left"). The floor uses all games with play-by-play; the price test uses the first DraftKings over/under pair captured after that wall clock (same line).
  Windows, bins, pass rules, one bet per game per cell, the 12-26 exclusion: unchanged from the original registration.
  NEW CELLS (price test, side fixed): close games (lead <= 5) at each T split by BOTH teams with 4 or more team fouls in period 4 at the spot (the next foul sends the opponent to the line): CLOSE_BOTH over, CLOSE_NOT_BOTH over. 4 times x 2 = 8 cells.
  Team fouls counted: ESPN play types containing "Foul" except "Offensive" and "Technical", by the committing team.
  Hypothesis count: 20 + 8 = 28 for the Benjamini-Hochberg run. The floor also reports points to go for the close-game cells with and without both teams in the penalty.
