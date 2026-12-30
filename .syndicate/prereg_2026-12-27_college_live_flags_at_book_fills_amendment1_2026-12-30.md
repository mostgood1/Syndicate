# Amendment 1 to the pre-registration "survivor live flags at real DraftKings / Fanatics fills"

Written 2026-12-30 (live-rail owner), at the coordinator's request. Docs only; betting change: no. Nothing is loaded, no schedule is changed, no credits are spent.
Original: `.syndicate/prereg_2026-12-27_college_live_flags_at_book_fills.md` (it stays as written; this file amends it).

## What happened that triggers this amendment
The prereg said: if the first night joins fewer than 70% of flags, report that first and repair the join rule BEFORE any ROI is read.
Night 1 (12-29; recorder ran 17:01Z to 05:49Z, 1,510 calls, 4,530 credits) joined **19 of 90** flagged bets in groups A, B and C (21%; A 12 of 48, B 4 of 31, C 3 of 11) at the 15 s fill delay.
The cause is not team names (books and ledger names match; only the ESPN-final join needed a "St" / "State" normalisation). It is the LINE:
- 58 of 90 (64%) of these flags were on a number that neither DraftKings nor Fanatics showed as its MAIN line within 75 s before the flag
  (the flag was on an alternate line). The recorder asks OddsAPI for the base `totals` and `spreads` markets only, so alternate lines are not recorded and cannot be joined.
- 4 flags had their line move in the 15 s after the flag; 10 had no quote within 60 s.
- Over all 2,656 men's full-game totals and spreads first-sightings that night, 34% were on a main line at flag time (totals 26%, spreads 42%).

## The disclosure the prereg required, and did not get
**The night-1 return WAS read before this amendment was written.** The same analysis pass that measured the join rate also printed the mean return
(about +30% on 19 bets in 16 games, standard error about 18%). It is therefore not blind, and it was not used to choose anything below.
**Night 1 does not count toward the amended test.** Its 19 bets are reported as a feasibility reading only and are excluded from the pass bar.

## Amendment (applies to nights 12-30 and 01-02 and anything after)
1. **Flags tested: main-line flags only.** A flag counts only if at flag time (the latest recorder quote at or before `recorded_at`, no older than 75 s) DraftKings or Fanatics quoted that
   exact number as the market's line for that side. Alternate-line flags are reported as a count and a separate descriptive line, never in a group.
   Reason: the recorder can only observe main lines, so an alternate-line flag has no measured fill. The result applies to main-line flags only.
2. Groups A, B and C, the 15 s fill rule, the price rule, the returns and the Bonferroni over 3 are unchanged.
3. The stage 1 join bar becomes: joined / main-line flags >= 70%. The rule "continue if pooled mean return > 0 AND joined >= 70%" is unchanged but now reads on main-line flags. Stage 1 still decides nothing about stakes.
4. Stage 2 (>= 100 games with a fill per group, mean return >= +3%, one-sided cluster p < 0.0167) is unchanged. Honest sizing: at night 1's rate (12, 4 and 3 joined games, all flags) only A could reach 100 games in about 8 nights, B in about 25 and C in about 33. Main-line-only will be smaller, not larger, so a verdict on B or C is out of reach with this recorder.
5. **No women's games are added** (measured cost about 2,850 credits a night from 7.9 live hours at 360 credits an hour; men's real 4,530 was within 5% of the hours-times-360 estimate). **No nights are added** beyond the two already approved.

## What this amendment does not decide
Whether to record alternate lines (OddsAPI event-level alternate markets, a much higher credit cost) is a separate decision for Amyn, and depends on whether the rail and Bet slip show alternate-line flags (see the live-rail owner's note of 2026-12-30).
