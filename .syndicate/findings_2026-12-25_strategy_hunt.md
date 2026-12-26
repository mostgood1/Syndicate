# Strategy hunt, 12-25: what is right, what pays (read-only; betting change: no)
Rules: `prereg_2026-12-25_college_live_at_book_prices.md`, `prereg_2026-12-25_strategy_hunt_batch2.md`. Scripts: `scripts/evaluation_feeds/strategy_hunt/`. No slate after 12-21 was read (NBA props: none after 12-10).
Returns are flat 1 unit at DraftKings/Fanatics prices; intervals are 97.5%, by game. "Fresh" = the price was re-recorded within 20 s of the poll we bet at.

## 1. College live greens at prices that could be bet
| rule | window | bets / games | win | book's chance | model's chance | return |
|---|---|---|---|---|---|---|
| S2 men's spreads, registered primary | 12-08..12-21 | 1,432 / 323 | .559 | .498 | .648 | +4.8% [-4.4, +14.2] |
| same, fresh prices only | 12-08..12-21 | 1,137 / 285 | .543 | .499 | .647 | +1.6% [-8.6, +12.0] |
| S2 primary | 11-08..12-07 | 10,176 / 1,123 | .528 | .499 | .654 | -1.0% [-4.8, +2.7] |
| same, fresh | 11-08..12-07 | 6,978 / 1,094 | .521 | .499 | .654 | -2.3% [-6.7, +2.1] |
| B1 women's totals, primary | 12-08..12-21 | 459 / 84 | .575 | .500 | .684 | +7.6% [-12.1, +29.0] |
| B1 primary | 11-08..12-07 | 602 / 99 | .537 | .499 | .706 | +0.8% [-17.0, +17.3] |
- **S2: does not pass** (EARLIER is negative, so by the registered rule it cannot; MAIN alone is OPEN). **B1: OPEN.**
- **Why the published +14.9 points is not real money.** I reproduce it (+14.9 on 1,473 flags). But the flagged line is often not one DraftKings offers: 474 of 1,408 flags (34%) sit more than 3 points better than DraftKings' line at that moment, and those carry hit-minus-fair +24.7. Where the lines agree it is +9.2. The consensus row is a stale line from another book.
- Controls: betting both sides at DraftKings returns -6.1% (men) and -6.5% (women), so grading is not one-sided. Joined 2,016 of 2,081 men's and 598 of 608 women's games; 18 dropped because the running score contradicted the final.
- **Second trap, found here:** the quote log records only changes, so a market the book has closed still looks open. Prices "unchanged" at the poll win far too often (women's totals .68-.78). Any live test on this log needs the fresh or `books_key` check. PR 458's live tables should be read with this in mind.
- Correction: per-book NCAAB/WNCAAB live quotes DO exist (`tracking/book_quotes`), so the proposed paid recorder run is not needed.

## 2. Start from the book's price, let our model move it only as far as it has earned (test A, A2, A3)
b = how far to move from the book's number toward ours (0 = ignore ours, about 1.6 = fully trust ours).
| model | train b (z) | test b (z) | verdict |
|---|---|---|---|
| **women's live totals** | +0.88 (4.0) | +0.66 (3.1) | adds information in both halves; log-loss gain interval includes 0, so OPEN |
| men's live spreads | +0.21 (2.2) | +0.36 (2.9) | adds a little; gain [-0.08, +3.74] x1000; does not cover the vig at fresh prices (-0.1%) |
| men's live totals | +0.20 (2.3) | -0.09 (-0.8) | no |
| women's live spreads | +0.01 | -0.04 | no |
| NBA live spreads / totals | -0.16 / -1.10 | +0.07 / -0.06 | no |
| college football live spreads / totals | -0.45 / +0.16 | +0.16 / +0.55 (1.9) | no / not confirmed |
| men's PREGAME spreads (full) | -0.31 (-2.1) | -0.38 (-1.6) | our side LOSES: win .461 and .456 when we differ |
| men's pregame totals, first half; women's pregame | about 0 | about 0 or worse | no |
- Women's live totals, model side when |x| >= 0.5: DraftKings line confirmed open: 369 bets, +10.7% [-3.5, +24.2]; fresh only 336 bets, .580, +8.3% [-6.6, +23.4]; one bet per game +4.4% [-10.2, +18.6] on 201 games (stale prices not removed). DraftKings only; Fanatics lists none. **Best lead; forward rule W1 registered.**
- Men's pregame: the site should show the book's chance, not our sim's, for college games. Fading the sim (|x| >= 0.25, both windows): 891 bets, +3.4% [-4.0, +10.3]; exploratory, not claimed.
- NFL live could not be tested: the NFL ledger rows carry no quarter or clock (the score is there; see 8b).

## 3. Where are picks most often right?
- **Pregame moneyline favourites** (3,511 games, 5 sports): 90%+ favourites stated 95.9%, won 98.1% (771 games), return +0.1% [-1.2, +1.1]. 80-90%: 86.3% vs 85.0%, -2.3%. 50-60%: 51.9% vs 54.8%, -9.1%. 70-80%: -6.3%. The 90%+ band is mostly men's college (640).
- **NBA alternate over lines** (335,509 rungs, 352 games): every band loses. Under 20% chance -40.9%; 20-40% -17.7%; 40-60% -10.4%; 60-75% -7.8%; 75-85% -6.2% (hits .750 at a .799 price); 85-92% -4.9%; 92%+ -3.3%. These are the usual "safe leg" parlay pieces: each leg costs 3 to 6%, and it compounds.
## 4. College lines off the consensus (test C)
First half: 23 and 49 men's bets, 0 women's; too few. Full game: 106-110 men's, 56-60 women's, returns -9.3% to +1.8%, none positive with margin. Small-conference split no better. Closed at DraftKings/Fanatics.
## 5. Profit boosts (arithmetic, not a measurement)
With standard -110 legs (book keeps 4.5% a leg) and independent legs, a boost on winnings breaks even at: 1 leg 10%, 2 legs 13%, 3 legs 17%, 4 legs 22%, 6 legs 32%. A 30% boost is worth about +9%, +11%, +9.5%, +6%, -2% of the stake. Same-game parlays carry an unknown extra margin, so these do not apply to them.

## 6. Data: what each lead uses, what is unused, what is missing
(Holdings measured by the missing-data thread, `~/scout/data_inventory_and_gaps_2026-12-25.md`, plus my listing of the live disk.)
| data | used by | unused so far |
|---|---|---|
| Per-book odds log, 14 books, pregame and live (from 10-13; college 11-01) | everything above | in-play halves and quarters |
| Live model-vs-market ledgers | live tests | NHL, soccer against real book prices |
| Alternate lines (NBA, NFL, NHL, MLB) | NBA here | NFL, NHL, MLB rungs |
| College play-by-play, who was on court, box scores (2025-26 on) | inside the live model | fouls, bonus and lineup now on court as direct inputs to women's totals |
| NBA play-by-play, rotations, injuries, coaching, rest (2019-20 on) | scouting tests (true but priced) | as accuracy inputs to a start-from-the-price prop model |
| NFL charting, snaps, tracking summaries, officials, depth charts | scouting tests | officials, pressure, separation |
| Weather, officials (NBA box scores name the referees) | none here | both |
| Kalshi/Polymarket quote history | exchange tests | NHL, soccer and NFL prop settlement |
Missing, ranked by the lead it unlocks:
1. **An "is this price still open?" mark on every live poll.** Free, a recorder change. Without it every live test is too rosy. Unlocks W1.
2. **Women's college history before 2025-26** (free, ESPN play-by-play). More games to fit the live totals model on. Unlocks W1.
3. **Quarter and clock in the NFL live ledger.** Free; already written, needs loading (8b). Makes NFL live testable at all.
4. **Same-game parlay prices and boost terms.** Only from Amyn's screen; about 30 quarterback + receiver quotes would show whether the book already charges for the link.
5. NBA referee assignments and shot quality (free). Accuracy inputs; low odds of beating the price.
6. College closing-line history (paid, not priced). Only if W1 passes.

## 7. What else behaves like women's live totals? (batches 4 and 5) Nothing so far
Women's in-play prices exist for the full game only, at DraftKings, so women's halves, quarters and team totals are untestable. No team totals are recorded for men in play either.
| market (DraftKings, fresh prices) | train b (z) | test b (z) | verdict |
|---|---|---|---|
| men's 2nd half spreads / totals | +0.21 (1.1) / +0.13 (0.7) | +0.39 (1.7) / +0.14 (0.5) | no (needs z > 2 in both) |
| men's 1st half spreads / totals | -0.18 / +0.15 | +0.02 / -0.07 | no |
| small-conference men's full spreads / totals | +0.25 (1.9) / +0.13 (1.2) | +0.11 (0.6) / -0.15 | no |
| NHL live totals | +0.31 (0.6) | +0.03 (0.1) | no |
**A false lead, caught.** At one snapshot per 4 minutes, DraftKings' second-half line looked behind its own full-game line (totals 112 bets, .652). Written as a rule with a 30 s delay and every poll used (H2L), it lost: 2,068 bets, .494, -8.2% [-12.2, -4.2], negative in both halves of the dates; BetMGM totals -12.0% [-18.4, -6.1]. The other books and the NBA were not run, because the DraftKings condition had already failed. Dropped; the forward read registered for it is cancelled.
Total ideas scored today: 2 flag rules, 18 model-against-price tests, 5 favourite bands, 7 alternate-line bands, 4 off-consensus cells, 2 no-model tests and H2L. With that many looks, one result at z about 2 is expected by luck; women's totals is z 4.7 pooled, which is why it is the one kept.

## 8. What to record (for the 01-05 load; logged only, default off, betting change: no)
### 8a. "Was this market open?" on every poll
- **Why:** `append_book_quotes` writes a row only when a price changes, and the heartbeat lists events and books separately, so a book that has pulled ONE market still looks open at its old price. Women's totals bets on such prices "won" .68 to .78.
- **Where:** `syndicate/features/shared/odds_book_quotes.py`: `_heartbeat_note` (called for every normalized row in the payload, before the change filter, so it already sees unchanged prices) and `_append_heartbeat`.
- **What:** add one key to the heartbeat line, `"open": {event_id: {bookmaker: ["totals.full", "spreads.full", "totals.h2", ...]}}`, the `market.segment` pairs with a priced row in this payload. Game markets only (`kind == "game"`), and only events past `commence_time`. Props: a count per event and book, not names.
- **Reading it:** present = open at `captured_at`; book listed in `books` but pair absent = closed or withdrawn; no heartbeat line = unknown, never closed. A payload that did not ask for a market must not read as closed, so also write `"asked": [...]`, the market keys requested, if the caller can supply them; otherwise leave it out and treat absence as unknown for markets the caller never fetches.
- **Switch:** `SYNDICATE_QUOTE_HEARTBEAT_OPEN` (absent = off, line byte-identical to today). Existing readers (`read_fetch_heartbeats`, `scripts/momentum_lag_study.py`, `scripts/owner_watch/football_panel.py`) ignore unknown keys; check the first one's callers in the PR.
- **Size:** a guess of about 10 MB on the busiest men's college day, against 1.9 MB now; measure on the first night.
- **Proof it works:** on one live slate, for each (event, DraftKings, totals) the share of polls marked open is between 50% and 99%, and a halftime or timeout gap is visible in at least one game.
### 8b. NFL score, quarter and clock in the live ledger
- **State now (12-20 slate, 2,214 rows with a model mean):** `home_score` / `away_score` ARE filled; `state_home_score`, `state_period`, `state_clock_seconds` are empty. So the score is there and only the quarter and clock are missing. My earlier note said the score was missing too; that was wrong.
- **Already written:** commit 2b03c39e6 (PR 438, on main since 12-24) adds `game_period` and `game_clock_seconds` from the same read as the score. The live checkout does not have it. Nothing new to build: it needs loading, and it is logged only.
- **Still worth adding:** `state_home_score` / `state_away_score` for NFL, the score the model itself started from, so a model that is behind the board can be told apart from one that disagrees with it. Same place, `live_gameline_from_lens` in `live_gameline_join.py`, from the lane's `live_state`; check that lane carries it first.
- **Proof it works:** on the first NFL slate after the load, at least 95% of in-play full-game rows have both fields, and the clock falls between consecutive rows of the same quarter.

## 9. G1, men's live totals, at DraftKings/Fanatics prices: HOLD to 01-07, leaning no (run 12-26 03:40Z)
Rule: `prereg_2026-12-25_g1_real_price.md`; script `g1_real_price.py`, run once, unchanged. Real-price version, NOT the registered grade. 90% intervals, by game.
| measure, slates 12-11..12-24 | flags / games | result |
|---|---|---|
| hit minus the ledger's fair at the flag (closest to the registered measure) | 207 / 87 | +11.6 points [+3.0, +20.9] |
| **hit minus the price's own chance, fresh price 30+ s later (verdict)** | 85 / 42 | **-3.4 [-16.0, +9.5]** (won .471, price .504, model .624) |
| return at that price | 85 / 42 | -12.8% [-36.3, +11.1] |
| looser price rule (any row within 180 s) | 145 / 69 | -0.1 points [-9.9, +9.7]; return -6.1% [-24.5, +12.1] |
- **Verdict HOLD:** 42 games against a floor of 150, and the upper bound is above +0.03. The gap at the flag again does not survive to a price that can be bet, as with S2.
- **Waiting will not settle it.** 213 of 217 flags are from 12-11..12-13; 4 from 12-14..12-16; none from 12-17 on. The model still opens 10+ point gaps (20 on 12-18, 61 on 12-22) but the ledger marks them not priceable, so the rule cannot fire. The cause was not traced; it is not the cell k stamp, which is absent on these rows. At this rate 01-07 will also read HOLD.
- **How the rebuilt flags differ from the PC ledger:** 12-01..12-10 rebuilds to 1,175 flags / 347 games against the published 755 / 222; by day 99, 85, 26 against 69, 46, 13 on 12-08..12-10. The published count may hold only flags with a final on the PC; that cannot be checked without the PC. So this is a wider set, not the same one.
- 10 of the 217 flags had no safe match to a final. Both date halves could not be compared (no later flags).
