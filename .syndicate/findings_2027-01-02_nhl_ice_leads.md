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
