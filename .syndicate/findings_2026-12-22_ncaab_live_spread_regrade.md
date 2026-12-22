# NCAAB live full-game main-spread rules S1-S4: independent regrade, 12-22 (evaluation owner, read-only, betting change no)

Asked by the coordinator for an independent grade, not reusing `live_edge_prereg_1208_college.py` / `live_edge_accuracy.py` outcome code or the
college owner's results. Own code: `scripts/college_spread_regrade_1222.py` (copy of `C:\SyndicateProd\research\college_regrade\regrade.py`, diag.py/diag2.py beside it).
Inputs: this PC's fleet-data copy of `ncaab_source/data/live_gameline_ledger/` (rows end ~12-22 08:38Z; window 12-08..12-21 complete) and ESPN men's college basketball
scoreboards fetched fresh. Bootstrap by game, 2,000 draws, seed 20261222.

**Frame and sign.** The ledger `line` is graded as home covers iff (home - away) > line (frame A). Test of the frame on the BOOK's own fair over ALL
95,737 graded quotes (431 games): frame A mean hit - fair -0.006 pp [-3.65, +3.67]; Brier fair 0.2461 vs coin-flip 0.2500; ten bins track (fair .49 -> hit .47,
.51 -> .52). Frame B (home - away + line > 0): +21.6 pp [+17.7, +25.7], Brier 0.2516 (worse than a coin): the book's fair is not in frame B. Frame A is right.
`edge_pp` = (model - fair) x 100 reproduced on every row (0 mismatches). Coverage: 527 ledger games, 431 matched to an ESPN final (96 name mismatches, not
outcome-related, listed in the run output); 117,305 spread quotes, 95,898 with a final.

**Result (flag = first sighting per event x line x side that meets the rule; hit - fair, pp, [95% CI]):**
| rule | flags / games | hit / fair | hit - fair | at the NEXT quote (median +74 s), same flags | next quote, only if still flagged |
|---|---|---|---|---|---|
| S1 period>=2 | 942 / 264 | 66.5 / 51.6 | +14.9 [10.4, 19.3] | +10.4 [5.4, 15.4] (755 / 224) | +17.7 [11.2, 24.1] (426 / 154) |
| S2 any period | 1,240 / 279 | 66.3 / 51.4 | +14.9 [10.8, 18.9] | +10.8 [5.8, 15.3] (1,033 / 242) | +18.1 [12.1, 23.7] (551 / 165) |
| S3 strict | 924 / 261 | 66.7 / 51.6 | +15.1 [10.6, 19.5] | +10.8 [5.6, 16.0] | +18.3 [11.7, 24.6] |
| S4 strict | 1,219 / 276 | 66.5 / 51.4 | +15.1 [10.8, 19.4] | +11.2 [6.3, 15.8] | +18.5 [12.4, 24.3] |
Every rule clears the registered bar (lower bound > 0, point >= +2.4). A stricter reading (flags are only those the page would have shown: edge >= 3,
age <= 120 s first, then the rule) gives 173-290 flags / 102-142 games and +14.8 to +17.2 [lower 8.8 to 9.4], also PASS. Hit minus MODEL is +1.0 to +3.8 [-4, +11]: on the flagged side the model is calibrated.
The book's fair moves only 1.0-1.6 pp toward the model by the next quote, so the gap is not closed in about a minute.

**Does it hold up?** Both halves (period 1 66.3%, period 2 66.3%), both sides (home 66.2, away 66.5), main line (+13.3 [7.6, 19.1], 162 games) and non-main
lines (+15.5 [11.3, 19.8]), one flag per game only (279 games +17.7 [12.2, 22.7]), 13 of 14 slates positive (12-17 30%, n 10). Larger gaps do slightly better
(10-15 pp 64.4%, 15-25 pp 73.3%). Where the flagged side already covers by > 10 pts it hits 83% (fair 56%): not just a leaning-on-the-score effect, rows within +-3 pts hit 62.5% (fair 50.1%).

**Why I still would not stake on it yet.**
1. It is large, +15 pp = a hit rate of 66% at a ~51% fair, while over ALL quotes the model beats the book's fair by only 0.002-0.003 Brier (period 1 0.2457 vs 0.2479, period 2 0.2405 vs 0.2439; main line only 0.2478 vs 0.2496). A pocket of 1,240 flags in 279 games, drawn from a 12-08..12-21 window that is also the first unseen window after the in-sample finding (11-19..12-07 strict -0.0321 Brier), is exactly where a real edge and a quiet artifact look alike.
2. Concentrated in flags: 12-12 alone is 685 of 1,240 (74 games). TESTED: dropping 12-12 gives +19.0 [13.8, 24.1] (555 flags / 205 games); dropping 12-11 and 12-12 gives +20.7 [15.2, 26.0] (417 / 194). The edge is not that slate; it is larger without it.
3. Not tested: tradable price (the flag is vs the no-vig fair of the consensus; a taker pays the vig and a quote 74 s later is the optimistic case), which book/venue fills it, liquidity at that size, and whether the flagged quote is still on the board when an order lands.
4. Grading rests on ESPN finals matched by team name (82% of games matched; the unmatched are name differences, not outcome-dependent).
So: **reproduced, not an artifact of the sign or frame, but still one two-week window.** If anyone moves money, small, paper-first, with the forward window starting now, and the gap between flag and executed price recorded.
