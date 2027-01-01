# NFL big-lead Q4 under: past-season proof, 2025 season first (written 2027-01-01 BEFORE any data is bought)
Background: the coordinator relayed at 17:54Z on 2027-01-01 that Amyn answered a decision card with "one season first, then the rest" (2025 about 7,600 credits estimated, at most 38,000 in all). That is a relay, not my own evidence of approval: nothing is bought until Amyn types the confirmation in `nfl_past_buy.sh` on the laptop. The exact cost below is lower than the estimate because the trigger list needs only the snapshots after actual triggers.
Discovery set (already read, not part of the test): 2026 games before 12-15 (findings Part 17). Test set: the 2025 NFL season (regular season and playoffs), untouched.

## The rule (as registered for the paper record)
For each game, the first Q4 play at which one team leads by 17 or more (score after the play; state lag 30 s) is the trigger: UNDER the full-game total. A second trigger is the first Q4 play with 5:00 or less left at a 17+ lead (E4). Comparison set: the first Q4 play at a 10-16 lead (no bet claimed; it shows whether the effect builds with the lead). Entry price = the live total standing in the first stored snapshot at least 45 s after the trigger.

## How the snapshot is picked, and stale prices
Trigger times come from free ESPN play-by-play wallclock (2025: 285 games, 131 with a lead of 10+ after Q3, 94 trigger the Q4 rule, 82 the E4 rule, 87 the comparison). For a trigger at T (= play time + 30 s) the script asks the Odds API for date D = ceil((T+45)/300)*300 + 300. The API returns the latest stored snapshot at or before D; snapshots are about 5 minutes apart, so the one returned is later than D-300, which is at least T+45. The snapshot actually returned is saved and its timestamp is used: a trigger whose returned snapshot is earlier than T+45 is dropped and counted as unusable. Price age: the time from the trigger to the snapshot is 45 s to about 6 min (mean about 3.5 min), not the 45 s of the recorded 2026 audit; every result is also shown for snapshots within 3 minutes. A book counts only if its totals market shows last_update at or after kickoff (in play) and within 10 minutes before the snapshot; pulled or suspended lines are simply absent.
Main number: the UNDER at the book whose line is nearest the median of the eligible books (4+ books needed), price as shown. Each book separately, Fanatics separately if listed. Result by game (one bet per game per cell); bootstrap over games, 90% range. A push is a 0 return.

## What counts as clean data (decided before buying, checked right after the 2025 pull, before any other season is bought)
Clean = all of:
1. At least 80% of the triggered games (Q4 rule) have a usable live total: in the returned snapshot, live, 4+ eligible books, snapshot 45 s to 6 min after the trigger.
2. The median usable game has 6 or more books.
3. Fanatics is listed in at least half of the usable games. If not, the test is run on the other books, Fanatics is reported as not testable in the past, and this criterion is marked failed but does not block the rest.
4. Internal sense: in the 17+ blowouts the median live total in the snapshot is below the same game's first in-play total of the day on average (the live line falls as the game runs); no own-recorder comparison is possible for 2025.
If criteria 1 and 2 fail the other seasons are not bought and the proof is called not testable with this history.

## Pass mark (the 2025 result can kill the lead)
- DEAD: the 17+ Q4 under at the median-line book is 0% or worse at the point estimate, or its 90% range is entirely below +10% on 60 or more triggered games.
- LEAD SURVIVES, not proven: point above 0 but the range crosses 0 (expected with about 90 games).
- STRONG SUPPORT: point at or above +5% and the 90% range above 0 on 60 or more games, and the 10-16 comparison band is not positive by a similar amount.
Only if 2025 is clean and not DEAD are the other four seasons proposed (2021-2024, about 1,500-2,200 credits each by the same method, each purchase confirmed again by Amyn) and the pooled result judged at 150+ games: PROVEN if the pooled 90% range is above 0 with at least 150 triggered games and the point estimate is at least +5%.
Tries counted: the 2025 test is 1 rule x 3 cells (Q4, E4, comparison) = 3 reads, plus per-book splits reported as splits.

## Cost
Exact, from the trigger list: main rule 149 snapshots = 1,490 credits; with the 10-16 comparison 214 snapshots = 2,140 credits; hard cap 2,200. Script `nfl_past_buy.sh` (hash-pinned with its trigger file, typed `YES 2140`, resumable, never buys a snapshot twice).
