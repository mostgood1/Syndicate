# NHL on-ice leads: plan (written 2027-01-02 before the script is run)

Each lead starts from something on the ice, not from a price. Data: cached play-by-play of all 2026-27 regular-season games through 2026-12-13 (`ingestion_cache/playbyplay_*`, read-only copy). 2026-12-14 on is never read. CHOOSE = games to 2026-11-15, JUDGE = 2026-11-16..2026-12-13. Script `scripts/nhl_ice_leads.py`. These are ice-only tests; any lead that survives becomes a PRICE test next, using the quote available about 40 seconds after the event.

Already tested, not repeated: third game in four nights with travel (rest/travel test: 3-in-4, rest-day gap, miles and time zone all "cannot tell" in 5,720 games, `findings_2027-01-01_nhl_rebuild_1_rest_travel.md`); back-to-back (real, in the package); shot quality (no sign); overtime (package).

Rules fixed now:
- **L1 Goalie pull.** Pull time = first play of the third period where the trailing club's goalie digit in `situationCode` is 0 while it trails by exactly 1 (or 2). Report mean seconds left at the pull, spread across clubs, and whether a club's mean in CHOOSE predicts its mean in JUDGE (clubs with 3+ pulls in both). Early pullers = top third of down-1 means in CHOOSE (4+ pulls). JUDGE: games where an early puller trails by 1 with 6:00 left: goals in the last 6:00 and tie-at-end, against all other clubs in the same spot.
- **L2 Goalie after a heavy night.** Heavy = the goalie's previous start allowed 5+ or faced 3.5+ xG. Outcome: goals allowed minus xG faced (frozen xG). JUDGE window only (CHOOSE only warms the prior-start history). Also report a start on back-to-back days.
- **L3 Second period after a penalty run.** Heavy = 5+ minor penalties in the first period, both clubs. Outcome: second-period goals, against games with fewer.
- **O3 Period edges (own).** Goals per minute in the first 2 and last 2 minutes of periods against the middle 16; a late bump would mean a live total priced on a flat clock is wrong at the edges.
- **O4 Goal clustering (own).** Chance the next goal comes within 2 minutes in the same period, against what the game's own goal rate predicts.
- **EN Empty-net (needed for the switch).** Among games decided by exactly one goal before empty-net goals, the share that got an empty-net goal by the leader; model value 0.3006.
A lead is "alive" only if its JUDGE interval excludes no-effect AND the CHOOSE sign agrees. With ~190 JUDGE games most will read "cannot tell"; that is recorded as such.

## RESULTS (2027-01-02, 530 regular-season games to 12-13: CHOOSE 330, JUDGE 200; `scripts/nhl_ice_leads.py`)
Ranked by how much is behind each.
1. **EN, empty-net goals: ALIVE, biggest.** Of games decided by one goal before empty-net goals, the leader got an empty-net goal in 43.1% (44 of 102, CHOOSE) and 40.5% (32 of 79, JUDGE); the model uses 0.3006. Both windows agree. A higher rate means more goals in the total and more one-goal wins turned into two (puck line). Not a drop-in: the 0.3006 was fitted together with the tie weight (model_engine_standard 4.4), so the rate and the tie weight must be re-fit together. Next test.
2. **O3 period edges: ALIVE.** Goals per minute in the last 2 minutes of a period run 1.36x (CHOOSE) and 1.46x (JUDGE) the middle 16; the first 2 minutes run 0.83x and 0.87x. Same in both windows. Last-2 in the third includes empty-net goals. Next: does our live sim and the live book line move with that shape? Needs the price at +40 s.
3. **L3 penalty run: alive on paper, thin.** 5+ first-period minors: second-period goals 2.83 vs 2.09 in JUDGE (12 games; difference +0.74 [+0.09,+1.46]); CHOOSE agrees in sign but small (2.30 vs 2.14, 23 games). 12 games is not enough to act on; collect until 40+ heavy games.
4. **L1 goalie pull: no stable coach trait.** Down one the average pull is at 155s left (CHOOSE) and 160s (JUDGE), down two 257s and 292s. Clubs' CHOOSE means do not predict their JUDGE means (correlation -0.14 on 12 clubs). The top-third early pullers (DET, NYR, OTT, TOR, VAN): 11 JUDGE games, last-6-minute goals 0.64 vs 0.97 for others (diff -0.33 [-0.76,+0.10]): cannot tell, and the wrong sign for the idea. Parked.
5. **L2 goalie after a heavy night: cannot tell.** 126 starts after 5+ allowed or 3.5+ xG: goals minus xG +0.06 [-0.23,+0.35] vs -0.00 in 274 other starts (diff +0.06 [-0.28,+0.41]). Back-to-back starts: 6 games, no read.
6. **O4 goal clustering: dead.** The next goal comes within 2 minutes in 17.6% / 20.7% of cases vs 21.0% / 21.8% from the game's own rate: no clustering.
7. **L4 three games in four nights with travel:** already tested, "cannot tell".
Next idea under test: re-fit empty-net rate and tie weight together (lead 1) and write it as a sixth switch, default off.
