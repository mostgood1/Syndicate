# Pre-registration: women's blowout under on LAST season (2025-26), paid historical prices
Written 2026-12-31, before any 2025-26 women's price was pulled or read. Owner: Evaluation. Amyn approved up to 39,500 odds credits for past prices ("yes to both", 12-31 16:11Z); this test is capped at 26,400.

## Why this season is out of sample
The rule (`prereg_2026-12-30_womens_blowout_under_forward_test.md`) was shaped on 2026-27 games (11-02..12-29, own quote log, +32.8% on 193 games at a 45 s entry). 2025-26 (2025-11-03..2026-03-15 regular season) was not looked at in shaping. It is the first test on games the rule never saw, from a different source (The Odds API historical snapshots).

## Rule at a historical snapshot S (frozen)
- Games: every completed ESPN women's college basketball regular-season game 2025-11-03..2026-03-15, whatever its final margin (no look-ahead: a lead that was given back is a game the slot list must keep, and a bet the grade must count).
- State at S from ESPN play-by-play (last play at or before S): 4th quarter, 120-360 s left, lead >= 20. Nothing in overtime.
- Book: a sportsbook's live full-game total at S with Over and Under at the same line, and the under priced -125 or better; the total is at least 3.8 x minutes-left above the combined score; the line's update age at S (S minus the market `last_update`) is 120 s or less. 60 s and 300 s are shown for information only.
- Verdict books: **BetRivers and BetMGM** (the only books with live totals in the women's check, amendment 1 of `prereg_2026-12-29_womens_clock_scaled_under.md`). **Fanatics is its own record** (games, return, interval), never mixed into the verdict. DraftKings, FanDuel and others shown, not counted.
- One row per game: the FIRST qualifying snapshot; at that snapshot the verdict book with the HIGHEST total (ties: best under price, then name alphabetical). Fanatics' row is its first qualifying snapshot at Fanatics itself.
- Bet: the under at the snapshot price, 1 unit, push void, graded on ESPN's official final including overtime.

## The entry price, stated plainly
The live forward rule enters at the first poll 45 s after the trigger. A 5-minute snapshot grid cannot see that. The historical headline is the **trigger-snapshot price**. In this season's own log the trigger-moment return ran +36.2% against +32.8% at the 45 s entry (-3.4 points). To allow for that delay the bar below is 5 points above the usual +5%.

## Two records, fixed now
1. **Lead 30+ at the trigger: the main claim.**
2. **Lead 20-29: separate**, and not able to carry the claim. A pooled 20+ line is printed, with no verdict.

## Pass bar (per record, on verdict books)
- At least **40 games** for 30+ and **60 games** for 20-29 in the pull.
- Lower 95% game-clustered bound (bootstrap, 2,000 draws, seed 20261231) **above 0**, and return **at least +10%** at the trigger-snapshot price.
- PASS = both. Under the minimum games = UNDERPOWERED (said so, no pass, no fail). Otherwise FAIL.
- Fanatics: same arithmetic, printed as its own line; it carries no verdict unless it reaches 40 games (30+), because its live totals were thinner in the check.
- Every try is counted: one run of the grader on this season's pull. 2024-25 is not pulled and not read.

## Adding it up
- Cost is 10 credits per snapshot (one market, one region), listed from the ESPN timelines before the pull. Hard cap 26,400. The script reads the real balance without spending, refuses to start unless the balance after the pull still covers live use to the next reset, and stops by itself at the cap.
- A pass changes nothing by itself: the forward test and Amyn's yes decide any use.

## Amendment 1 (2026-12-31, before any price): the slot list and the trim rule
Built from every 2025-26 women's regular-season game's 4th-quarter timeline (5,885 games, 5,866 with plays): 2,721 five-minute slots would cost 27,210, which is 810 over the 26,400 cap. Fixed trim rule, written now: keep every slot that holds a game with a 30+ lead (1,596 slots), then add the slots that hold only 20-29 leads in time order until 2,640 slots (26,400 credits); the latest 81 slots that hold only 20-29 leads are left out (the first left-out slot is 2026-03-05T19:40Z). So the **30+ record is complete**, and the **20-29 record covers games through 2026-03-05 only**; any game whose first qualifying snapshot falls in a left-out slot is not counted in either record. Slot list: `.syndicate/data_2026-12-31_wb_slots_wncaab_2025-26.json` (builder `scripts/evaluation_feeds/basketball_history/wb_slots.py ... 2640`). Nothing else in the rule changes.
