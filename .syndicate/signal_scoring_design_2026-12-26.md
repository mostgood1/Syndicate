# One shared signal score: design (decision-engine owner, 2026-12-26, step 2 of 3). Docs only; nothing is built or on.

## Idea in one paragraph
Like lead scoring: every bet gets a **setup** (is this the kind of bet that wins at real prices?) and **signals** (fresh facts that say it is right now). A bet is an **Opportunity** when it has a good setup and at least one fresh signal. It becomes **Place This Bet** only when several independent signals agree, that mix has a winning record at real DraftKings/Fanatics prices, and the price passes a last check. One worker-side module computes the score and stamps it on the board row; everything else only reads the stamp.

## Two scores per bet (kept apart)
1. **P(right)**: probability the side wins. Start from the market's no-vig fair probability (with the favourite-longshot correction), then add each signal's learned log-odds, faded by age. This picks the bet.
2. **Caught up?**: honest edge at the current best price (PR 413 line, net of exchange fee) against P(right). Price never picks a bet; it only gates placing.

## Signals and fade
Each signal has a family, a direction on a named side, a strength, and a read time. Weight = learned points x exp(-age / tau). Starting tau (a prior, refit from graded data): live game state 2 min (the state was usable up to 120 s in the college test); availability news 60 min; consensus move 3 h; time-to-start and book/cell record do not fade (they are state, not events). A signal older than 3 tau does not count as "fresh".

## Overlap counts once
Signals share a **family**: market (price vs consensus, consensus move, line-jump alert), availability (out, scratch, lineup), situation (rest, travel, coach), model (sim edge, likelihood), live state (score, clock, drive). Inside a family only the strongest counts; across families points add. Per game, a cap on total adjustment. A signal known to be priced in (news that already moved the line) gets 0 points toward edge; it may raise P(right) only through the price it already moved (so it is not double counted).

## Points come only from graded results
Per cell (sport x market family x phase), per signal: log-odds contribution estimated on older games with shrinkage to 0 (empirical Bayes), validated on newer games, game-clustered intervals, Holm-adjusted for the number of signal x cell tries (counted and written down). No graded evidence means 0 points; the signal may still be shown as context, labelled "no points". Refit weekly; the fit and its date are stamped on the row.

## Tier rules
- **Opportunity**: setup passes (cell not a graded loser per `cell_grades`; a bettable book exists; market open; not a disqualifier) AND at least one fresh signal with points above 0.
- **Place This Bet**: Opportunity AND at least 3 independent families agree on the side AND that exact mix (the set of families) has a graded record at DraftKings/Fanatics prices with ROI lower bound > 0 over at least 100 graded picks on at least 30 games AND the price gate: honest edge after fee >= 0, quote age within limit, price still there. Below the sample bar it stays Opportunity (shadow, graded, counted).
- **Disqualifiers (any one removes both)**: unclear injury (questionable/doubtful/unknown on the player the bet needs), stale data (quote or game state past its limit, collector state dead), blowout risk (live margin past a per-sport limit; pregame spread past a limit for props), price gone (best price no longer quoted), settled or started (pregame), cell tripped by `live_cell_gate`.

## How it feeds each surface from one score
- Worker (`layer2_board` build) computes `signal_score = {p_right, caught_up, tier, signals:[{name, family, points, age}], disqualifiers:[...]}` and stamps it on each row. Default OFF; absent = no stamp = nothing changes. First as SHADOW (stamped, graded, shown nowhere).
- Bet slip: a rule becomes "tier = Place and mix qualifies"; the frozen RULES keep working beside it.
- Ask: reads the stamp and says in plain English which signals fired and which are blocking ("injury unclear", "price gone"); no compute in the web process.
- Parlay page: legs must be Opportunity or better; correlation uses the family tags.
- Rail (live): the live-state family is the same stamp, refreshed per tick by the live worker; the line-jump alert from the swings thread plugs in as a market-family signal.

## Registered test (step 3, not started)
Sport with the most graded history at DraftKings/Fanatics-class prices is the pregame Suggested population (24,492 graded picks, NBA the largest; to be counted before I start). Rule written first: fit points on games before 12-01, test on 12-01 on with no refit. Questions: do higher P(right) scores win more often on unseen games (calibration slope and game-clustered lift, top vs bottom tercile), and does the top tier return > 0 at the DraftKings/Fanatics price (lower bound, clustered). Every signal x cell combination tried is counted and Holm-adjusted. If nothing holds, the write-up says so. No heavy job before 09:00Z.

## Known limits
Almost every matchup signal tested so far is "not supported" and Suggested overall realizes about 0, so expect most points from market, availability and the cell record. The design can honestly end with a score that mostly says "no".
