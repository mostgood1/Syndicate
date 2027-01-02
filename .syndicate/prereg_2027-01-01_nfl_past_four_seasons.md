# Pass marks for NFL seasons 2021-2024 (written 2027-01-01, before any of this data exists)
Authority: Amyn picked "One season first, then the rest" (relayed by the coordinator). Nothing is bought until Amyn types the confirmation himself.
Purchase: scripts/state_gap_hunt/nfl_past_buy4.sh, 826 snapshots, 8,260 credits (2024 2,080; 2023 2,050; 2022 1,790; 2021 2,340).
Grader: grade_nfl_past.py SEASON, run ONCE per season, unchanged, and pooled with the 2025 result already graded.

## 2025 result that this follows (graded once)
17+ all: 90 games +1.1% [-14.2, +17.5]. 17-23: 64 games -18.8%. 24+: 26 games +50.3% [+23.3, +74.7]. 10-16: 85 games -15.6%. Fanatics 17+: +1.9% on 86.

## Test 1 (MAIN): all leads of 17+, Q4 first trigger, median-line book, one game one bet
Pooled 2021-2024 (new seasons only, 2025 kept separate and shown beside it). Need about 340 new triggered games.
- PROVEN: point at or above +5% and range entirely above 0 on the 2021-2024 pool, and the 2025 point not below -10%.
- LEAD STAYS: point above 0, range crosses 0.
- DEAD: point at or below 0, or range entirely below +5%.
Fanatics is reported beside it; it does not decide the result.

## Test 2 (SECONDARY): lead 24+ only
The 24+ band was picked AFTER seeing 2025, so 2025 cannot count for it. It is judged on 2021-2024 alone (about 100 games expected).
- PROVEN needs 150+ games, so it cannot be PROVEN on these four seasons: the best it can be is LEAD (point above +5%, 60+ games) or DEAD (point at or below 0).
- One extra try is added to the running count.

## Also reported, not decisive
17-23 band, the 10-16 comparison band, last 5 minutes, within 180 s, each book. The 17-23 band LOST in 2025 (-18.8% on 64 games); the paper logger must keep reporting 17-23 and 24+ separately.

## What the 251 s delay means
In 2025 the median price was 251 s after the trigger, and only 23% were within 180 s. A price this late is the quote after the line has had time to move toward the game state, so a PASS here means an edge exists at a later price (a lower bound on what the trigger price would show if the line drifts toward the under), and it does not prove a bettor gets that price in real time. A FAIL does not kill the idea: a faster price might still win, as the paper logger (next-poll price, about 2 minutes) measures. The within-180 s slice is reported but has about 20 games a season, too few to judge alone.
Also: the 2021-2022 history may differ in book list and in-play coverage; the grader's cleanliness check (80% usable, 6 books median, Fanatics in half) runs first, and a season failing it is reported but left out of the pool.

## Probe (added before purchase, 2027-01-01)
Newest season first. For each season the script first buys 5 of its planned snapshots spread across the season, checks that at least 60% of the triggered games they cover (5 or more) are listed with a totals quote AFTER kickoff (pregame-only history drops started games), and if not, skips the rest of that season and says so. The probe snapshots count inside the plan and cap, so the maximum stays 8,260; a skipped season costs 50. Tested on a fake server in three modes (all live: 826 bought; all pregame: 20 bought, 4 skips; 2021-22 pregame: 423 bought, 2 skips). Limit: presence after kickoff shows live listing, not that every price is a true live quote; the grader's cleanliness check still runs on what was bought.

## Exhibition games excluded (added before the four seasons' data arrives)
The grader now skips any game whose home or away team is not a franchise (no city name, or AFC/NFC). Checked across the five trigger files: exactly one such game exists, the 2021 file's AFC v NFC Pro Bowl of 2022-02-06 (id 401326637, it had a Q4 and a 10-16 trigger). 2025 has none; regrading 2025 with the new grader gives output identical to the first run. The Pro Bowl's snapshot is still bought (pinned files stay unchanged) but is never graded.
