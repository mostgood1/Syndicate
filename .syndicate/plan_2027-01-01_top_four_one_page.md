# Past-season purchases: top four with exact costs (2027-01-01)

Method for all: free ESPN play-by-play finds each trigger time. One Odds API snapshot per trigger, just after it
(D = ceil((T+45)/300)*300+300, 10 credits each, one market, one region). Triggers are counted from finished games; the
pace condition of the women's rule cannot be checked before buying, so its counts are upper bounds. Nothing is bought
until Amyn types the confirmation. Balance about 4,882,000, so none of this is a budget problem; the limit is trials.

| # | Idea | Games | Snapshots | Exact cost | Best case against |
|---|---|---|---|---|---|
| 1 | NFL blowout Q4 under, 2025 season (script, hash and grader ready; needs `YES 2140`) | 94 triggered (+87 comparison band) | 214 | **2,140** | 43 train games, one of about 385 tries, so luck is plausible; the line already drifts 0.3 points toward the under within one poll |
| 2 | Women's college blowout under, 2025-26 (Q4, lead 20+, 2-6 min left) | 2,092 all; 1,171 lead 20-29; 921 lead 30+ | 1,626 all; 1,015 for 20-29; 792 for 30+ | **16,260 all; 10,150 for 20-29 only; 7,920 for 30+ only** | This season already disagrees with history, so the old edge may have been priced out or was luck; more games will not fix a change in the books. Evaluation's own plan for the same games is 26,400, so do not buy both |
| 3 | Men's college blowout under, 2024-25 (older season, to check it holds) | 1,860 (20-24: 928, 25-29: 318, 30+: 614) | 1,517 | **15,170** | It already passed this season (+22.0% on 628 games, Fanatics +17.0% on 295); a second season can only confirm, and it may fade as books learn. The cheaper open question is Fanatics price by lead size from files already bought (free) |
| 4 | Soccer red card over, 5 big leagues 2025-26 (first red before minute 80) | 208 | 207 | **2,070** | Books reprice a red card within seconds, so the next-poll price may already hold it; 23 earlier games gave +6.2%, which is noise |
| 4b | NFL first turnover, total over, 2025 | 250 | 238 | **2,380** | +34% on 18 games is the kind of small-cell result a 385-try hunt throws up by luck; a turnover is priced in by the next poll |

Order by cost per clean answer: #1 (2,140), then #4 and #4b (about 2,100 to 2,400 each), then #2 in two pieces (20-29
first, 10,150), then #3 (15,170).

Tries: each purchase adds its registered cells to the running count (about 385 so far), so expect a few lucky winners
at random; only a rule that passes on games it was not picked from counts.
