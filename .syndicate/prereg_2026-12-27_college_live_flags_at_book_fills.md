# Pre-registration: do the survivor live flags pay at the real DraftKings / Fanatics price? (men's college, nights 12-29, 12-30, 01-02)

Written 2026-12-27 (live-rail owner), BEFORE any recorder data exists for these nights. Betting change: no (docs only; nothing is loaded,
the recorder is not changed, no credits beyond the already approved 18,000 / 6,000 a night are spent).

## Why
The 12-13..12-26 live-edge report (`data/reports/live_edge_accuracy/latest.md`, graded 2026-12-27) found MODEL != LINE groups that beat the
fair line. It has NO book price: the ledger holds the fair (no-vig) probability only. The strongest groups use the OLDEST quotes (60-120 s),
which is what a stale quote looks like: the real price may already have moved. This test settles that with the recorder's real DK/Fanatics quotes.
Recorded evidence so far (ROI at fair + a -110 style margin, flags priced 35%-65%, game-clustered, Holm over the 270 groups the report shows):
NCAAB totals closing <=30s +21.8% (313 flags, 185 games), NCAAB totals closing 60-120s +30.0% (302, 172), NCAAB spreads closing 60-120s +42.8% (105, 80),
WNCAAB spreads early 30-60s +36.5% (135, 69). Same 14 days, overlapping games: one stretch of evidence, not four.

## Groups tested (fixed now; nothing else is read as a result)
Men's NCAAB only (the recorder polls `--sports ncaab`). Flag definition identical to `scripts/live_edge_accuracy.py` (|model - fair| >= 3.0 pp on a quote
<= 120 s old, first sighting per game/segment/market/line/side, full game), phase `closing` (progress >= 0.90), fair probability of the flagged side 0.35..0.65.
- **A** NCAAB totals, closing, flag quote age <= 30 s
- **B** NCAAB totals, closing, flag quote age 60-120 s
- **C** NCAAB spreads, closing, flag quote age 60-120 s
A, B, C are the whole family: Bonferroni over 3.
**Women's spreads (WNCAAB early 30-60 s) are NOT tested by this recorder** (men's only) and stay untested. See "Cost of adding women's games".

## Price rule (fixed)
For each flag at time t (the ledger `recorded_at`), per book b in {DraftKings, Fanatics}:
1. Fill time = t + 15 s (the delay to see the flag and place the bet). Sensitivity only, reported but never the verdict: 5 s and 30 s.
2. Fill quote = the FIRST recorder `books` quote from b at or after the fill time for the same game (name match on date + home + away) and the same market.
   The recorder polls every 30 s, so this can be up to ~45 s after the flag: conservative, never a look-ahead.
3. Skip the bet (counted, reported) if b has no quote for that market within 60 s after the fill time, or the quoted line is not the flagged line
   (a spread or total that MOVED is a different bet), or the side's price is missing.
4. Fill price = the BEST decimal price of the two books for the flagged side on the same line; if only one book qualifies, that one.
   Secondary (reported, not the verdict): DraftKings only.
5. Return per bet = (price - 1) if the flagged side hit, else -1. Push = 0 (stake back). Hit/push from the same final scores the grader uses.
6. Staleness column (reported): fill price versus the flag's fair price (does the line move away in the first minute?).

## Test and pass bar
- Unit = game. Mean return per bet in a group, standard error by game cluster. One-sided.
- **Stage 1 (these three nights): feasibility, not a verdict.** Report per group: flags, joined flags (target >= 70%), skipped (line gone / moved / missing) and why,
  mean return with 95% interval, mean fill gap. Rules fixed now: continue collecting if pooled A+B+C mean return > 0 AND joined >= 70%;
  call it futile (stop, drop the groups) if pooled mean return < -10% with >= 30 games; otherwise continue. No rail change and no stake is decided on stage 1.
- **Stage 2 (verdict), only when a group has >= 100 games with a fill:** PASS = mean return >= +3% AND one-sided cluster p < 0.0167 (Bonferroni 3).
  Anything else is not passed. A passing group goes to Amyn as a proposal (a betting change, default off, in a betting-change window).

## Is three nights enough? No.
From the 11 ledger days (12-13..12-23): per-game standard deviation of the per-flag return is about 0.8 (A), 0.8 (B), 0.8 (C), games with a qualifying flag
average 16.8 (A), 15.6 (B), 7.3 (C) a day, with a range of 6 to 48 a day (the Dec 22 and Dec 19 slates were the large ones).
For nights 12-29 (Tue), 12-30 (Wed) and 01-02 (Sat) expect roughly 35-60 games for A and B and 15-25 for C.
- 45 games: standard error about 12%. If the true return after delay is +10%, power at one-sided 5% is about 20%; if it is +22% (the observed), about 55-60%.
- 100 games for 80% power needs a true return of about +20%; 400 games for +10%.
So three nights can say whether the join works, how often the line is gone, and whether the fill price is far below the fair price. It cannot prove a +10% edge.
A real verdict needs roughly 100+ games per group, about 6-8 nights of similar slates; more for a smaller edge. (Estimates from the ledger, not measured on recorder nights.)

## Cost of adding women's games
The recorder polls one OddsAPI call per sport per 30 s while a game of that sport is in play; with a bookmakers list that is 3 markets x 1 = 3 credits per call
(about 360 credits per hour per sport). It does not depend on how many games are in play. Women's college games are mostly afternoon and early evening.
Adding `wncaab` would add about 360 credits per hour of women's in-play time: roughly 6-8 hours, so about 2,200-2,900 credits a night, about 6,500-8,700 for the three nights.
That would not fit inside the 6,000-a-night cap if men's already use most of it (men's in-play hours of about 8-10 give 2,900-3,600). Estimate, not measured:
the first night's recorder log shows the real spend. Women's would take the 18,000 total to about 25,000-27,000 or require a second recorder with its own cap.
Nothing is changed or spent by this document.

## What would change this plan
If the recorder's first night shows < 70% of flags joinable by team name, stage 1 reports that first and the join rule is repaired (name map), recorded as an amendment BEFORE any ROI is read.
