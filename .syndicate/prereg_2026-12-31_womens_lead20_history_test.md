# Pre-registration: women's lead-20 under on LAST season (2025-26), stand-in for our number (registered 2026-12-31, before any price)

Owner: Evaluation. Written before any 2025-26 women's price is pulled or read. Amyn approved up to 39,500 odds credits for past prices ("yes to both", 12-31 16:11Z) for this and the baseball pull together. This pull is capped at 24,870 and its slot list costs 23,120.
It REPLACES the pull in `prereg_2026-12-31_womens_blowout_history_test.md` (whose script and slot file stay in place, cleared, as the alternative). Run one of the two, never both.

## What this tests, plainly
It tests a **stand-in**, not our own number. Our re-sim number cannot be rebuilt for past seasons (the women's engine replay is not built). The stand-in is the rest-of-game pace the line implies: (line - combined score) / minutes left. On this season's 140 games, lead 20+ with that pace >= 3.6 points a minute gave +21.3% [+5.4, +37.3] (129 games), against +20.8% for our number 3+ under. Three thresholds were tried on that season, so 3.6 is counted as a try. A pass here supports the stand-in, not our number.
It covers the **4th quarter only** (saved timelines hold Q4 only), with 6:00 or less left. The live rule also fires in Q1-Q3 (this season Q4 alone was +32.1%).

## Rule at a historical snapshot S (frozen)
- Games: every completed ESPN women's college regular-season game 2025-11-03..2026-03-15 (5,885), whatever its final margin.
- State at S from the last play at or before S (no older than 120 s): 4th quarter, left = clock at that play minus wall seconds since it (floored at 0), 1 to 360 s left, lead >= 20, no overtime.
- Book line at S: live full-game total with Over and Under at the same line, update age (S minus market last_update) <= 120 s, last update after tip-off, under priced -125 or better, and (line - combined score) / (minutes left) >= 3.6.
- Verdict books: **BetRivers and BetMGM**. **Fanatics is its own line** (games, return, interval), never mixed in. Others not counted.
- One row per game: the FIRST qualifying snapshot; the verdict book with the HIGHEST total (ties: best under price, then name). Fanatics: its first qualifying snapshot at Fanatics.
- Bet: under at the snapshot price (trigger-snapshot price; the live rule enters 45 s later, which cost 3.4 points on this season's log, so the bar below is 5 points above the usual +5%), 1 unit, push void, graded on ESPN's official final including overtime.
- Slot list: every 5-minute mark that holds a 30+ lead with 105-375 s left, plus each game's first mark with lead 20+ and <=375 s left: 2,312 slots, 23,120 credits (`.syndicate/data_2026-12-31_wb_slots_lead20_wncaab_2025-26.json`, builder `wb_slots_lead20.py`).

## Pass bar (main claim = lead 20+ at the trigger, pooled)
- At least **60 games** on verdict books. Under that = UNDERPOWERED (no pass, no fail).
- 95% game-clustered bootstrap lower bound (2,000 draws, seed 20261231) **above 0**, and return **at least +10%**. PASS = both, else FAIL.
- Printed for information, no verdict: lead 30+ (the older frozen claim, min 40 games) and lead 20-29, each verdict book alone, Fanatics (a verdict line only if it reaches 40 games).
- Every try counted: ONE run of `wb_lead20_grade.py` on this pull. 2024-25 is not pulled or read.

## Notes
- Women's 2025-26 quote history may lack some books; fewer games on the verdict books is read as UNDERPOWERED, not as a fail.
- A pass changes nothing by itself: the forward tests (women's big-lead under, registered 12-31) and Amyn's yes decide any use.
- Grader: `scripts/evaluation_feeds/basketball_history/wb_lead20_grade.py` (tested on a synthetic snapshot set only, no real price).

## AMENDMENT 1 (2026-12-31 ~21:20Z, before any price): ONE pull, the frozen one, graded twice
Check of the 2,312-slot list against the frozen 2,640: 2,216 are the same; only **96 are new** (they hold 134 extra games, all first marks with under 105 s left), and 424 frozen slots are not in the new list. So the new list added almost nothing and gave up 20-29 coverage for nothing.
- **Superseded:** the 2,312-slot list, `wncaab_lead20_history.sh` and the "replaces the frozen pull" line above. The new script and slot file are retired (renamed `RETIRED_*.txt` in the scout folder, not executable). The pull is the frozen one unchanged: `wncaab_blowout_history.sh`, `wb_slots_2025-26.json` (sha256 edf9d062... and bc5998fb...), 2,640 slots, 26,400 credits.
- **Two readings of the same prices**, each run once: (1) the frozen test in `prereg_2026-12-31_womens_blowout_history_test.md` (3.8 pts/min, 120-360 s left); (2) this stand-in test with the grader below, with the window set to **120-360 s left** (the frozen window, since that is what the slots cover) and the 3.6 pace. Both readings count as tries on the same games; neither is a separate sample.
- Coverage: 30+ leads all season; 20-29 leads only before 2026-03-05T19:40Z. The grader's main claim pools lead 20+ on that coverage (20-29 rows after the cutoff are dropped, 30+ rows kept). Pass bar unchanged: 60+ games, 95% lower bound > 0, return >= +10%, trigger-snapshot price, BetRivers+BetMGM, Fanatics own line.
- The grader is run with the frozen slot file as its slot argument.
- Q1-Q3: an all-periods ESPN timeline (free) is being built (`wb_timelines_allq.py`) so a later pull can test the any-quarter rule. Not part of this test.
