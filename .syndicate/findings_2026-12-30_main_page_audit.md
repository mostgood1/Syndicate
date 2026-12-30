# Main page audit and layout-A build plan (2026-12-30)

Lane: project thread "Syndicate Oversight", coordinator-assigned audit of `/` (the Betting Board: `home.home` -> `intelligence_home` -> `templates/intelligence.html`).
Read-only audit. Nothing loaded, restarted or changed live. Mock-up (private to Amyn, no balances): https://claude.ai/artifact/Dhrx2K17oXEeLvVW6vfvvF
Evidence read: the fleet data root through `syndicate-ro` (game chips 12-30 19:08Z, bet-slip files 19:10Z, `reports/live_edge_accuracy/latest.md`, `reports/evaluation/fair_tier_live.json`), main at `5f27b4015`, and Amyn's screenshot. The live page needs a sign-in, so it was not rendered.

## Ranked list

### A. Wrong or misleading

| # | Finding | Evidence | Fix | Size | Owner | Type |
|---|---|---|---|---|---|---|
| A1 | "Top plays > Top by sport" has no positive-edge floor, so a sport's least-bad play shows as "top", still marked "✓ sim". | `intelligence.html` `topRailRows` (`tab === "sport"` takes the best `board_score` per sport, never tests edge > 0). Screenshot: -4.9%, -6.5%, -6.4%. | Require edge > 0 and a sport reason; say "no play" for the rest. | S | Ask and pages (surfaces); file is held open by Live | display-only |
| A2 | One live card prints two different "our totals" (154.2 in the table, 150.3 in the projection block). The 2H line (74.2 + 76 scored = 150.2) backs 150.3. | Screenshot, Chattanooga @ Western Carolina. | Trace which feeds the table; show one number. | S-M | Live | display-only if a label, betting change if the sim input is wrong |
| A3 | Creighton card: projection says Creighton by 1.1, our winner column says Seton Hall 69%. | Screenshot. | Same trace as A2. | S-M | Live | as A2 |
| A4 | CORRECTED 12-30: "All games 113" is exactly today's games across sports (43 men's college, 48 women's, 8 soccer, 6 NBA, 5 NHL, 3 college football; 12 live, 2 final, 99 not started). It does NOT include finals or fixtures from other days (the feed also holds 62 old soccer finals and 210 soccer fixtures out to 2027-01-28, but they are outside the 113). The real issue: "All games" beside the live-edge filters reads as "every game we hold". | `game_chips_2026_12_30.json`, counted by start time on the Central day. | Label it "Today's games", show live first. | S | Live (rail) | display-only |
| A5 | Prices show with no book named. | `topRailCard` prints `displayOdds` only. The slip text says "DraftKings and Fanatics", DraftKings first. | Name the book on every price, Fanatics first. | S | Ask and pages | display-only |
| A6 | Labels promise more than the record supports. Today the tested-rule slips had 0 picks in NCAAB, NCAAF, NBA, NHL (`bet_slip/slip_*_2026-12-30.json`; NCAAB 3,938 pregame rows "not proven"), but "Top plays" shows +2.8% to +4.8% plays. Graded record behind the claimed edges: 49 bets since 11-30, consensus +17.8% [-6.7, +40.3], sharp-anchor -33.2% [-76, +11] (`fair_tier_live.json`). | Files named. | Show a "what's tested" line on every play; keep "top" for plays a rule backs. | M | Ask and pages + Bet scoring | display-only |
| A7 | Live moneyline for men's college is coloured as a borderline edge, but the graded live moneyline shows no edge (324 games, hit - fair -0.2 pp) and over-confidence (-5.9 pp). | `live_edge_accuracy/latest.md`. | Show the number, no colour or suggestion. | S | Live | display-only |
| A8 | Stuck state: Louisville @ Auburn (NCAAF) kicked off 16:30Z, still "pregame" with no score at 19:08Z. "H1 0:00" and "Halftime" on one card. | Chips feed. | Rail thread already tracing. | S | Live | display-only |

Caveat on A6 and A7: the "+4.9 points over the book's number" in `live_edge_accuracy` is hit rate against the fair price, not ROI at a bettable price, and the quote log is change-only. Do not quote it as an edge. The price-based grade is in `findings_2026-12-25_strategy_hunt.md` (men's live totals HOLD to 01-07, leaning no; women's live totals W1 promising, unproven; slate 12-22 onward unread until 01-05).

### B. Confusing

| # | Finding | Fix | Size | Owner | Type |
|---|---|---|---|---|---|
| B1 | Raw field names on cards: `player_assists`, `player_shots_on_target`, `h2h`, "Receiving Yards" (`propLine()` prints `item.market`). | Map to words. | S | Ask and pages | display-only |
| B2 | "ours -6.4 vs book -3.5" next to "sim 53% vs book 51%" on one line: points and percent look inconsistent. | Show one basis, or label which is calibrated. | S | Live | display-only |
| B3 | 13 filter groups, "Sim edge 0" and "Price edge 0" shown as choices. | Hide zero-count filters; collapse to the 4 a bettor uses. | M | Ask and pages | display-only |
| B4 | Jargon: "sim", "ML", "h2h", "cells", "OUR READ". | Plain words (done in the mock-up). | S | Ask and pages | display-only |
| B5 | Page weight: `intelligence.html` is 477 KB of source before the embedded board JSON; the first screen is a filter bar and a rail of 113 cards. | Open on the live desk; load the board lazily. | L | Ask and pages + Platform | display-only |
| B6 | The first five seconds show filters and colour keys, not what needs a decision. | Layout A. | L | Ask and pages | display-only |

### C. Nice to have
- Live props strip (player, stat so far, minutes, fouls, pace to the line), once a sport has live player data (NBA and WNBA have `live_prop_*` and `live_player_box` code; college, NHL and soccer are pregame only. Unconfirmed on a live day).
- Day's total staked beside the desk (sums saved bets).
- Ask quick questions and a "my screen shows" form (line, price, score, clock) with the break-even chance.

## Build plan for layout A (plan only; waits for Amyn's pick)

Standing rules for every piece: display-only or default-off, no betting change; Fanatics first; our data before the books; a play needs a sport reason; say what is tested; no manual entry on open.

Order, fastest value first:

1. **Honest basics (A1, A4, A5, B1)**. Reuses the existing rail and Top plays code. Owner: Live (rail, `intelligence.html`, `live_rail_rows.py`, `layer1_board.html`, `board_cards.css`) for the files it holds; Ask and pages for `home.py` and templates it holds. Load: one small web-only bundle (no worker restart), like `rail-book-lines-1230`.
2. **Live desk list (new top section)**. Data: the existing game-card feed and the live rail rows, filtered to games on now and ordered by what needs a decision (rule fired, then line gap, then clock). Owner: Live. Load: web-only bundle behind a switch whose absent value is off.
3. **In-place game read**. Reuse Ask's live college card (`syndicate/features/scenario/our_read.py`, the question engine's OUR READ and THE BOOKS panels, `/scenario`, `/api/scenario/*`). Owner: Ask and pages (question engine); the desk only embeds the panel. Needs the engine's four parts (this game, teams, similar games, our range against the books) and its price-at-Fanatics step. Load: web-only bundle, default-off.
4. **My live bets strip**. Reuse the saved bets the Bet slip already writes (`POST /api/bet-slip/placed` -> manual-portfolio ledger, `bet_slip.record_placed`) and the live rules' states in `rail_watch`. Needs a read endpoint per open bet: chance, points still allowed against points normally still to come, fair cash-out, next check. Owner: Bet scoring (Bet slip) with Betting accounts for the ledger read. Account balances stay out. Load: web-only, default-off.
5. **Alerts at the top**. Reuse the live rail's rule states (`rail_watch`, `bet_slip` live rules) and the slip picks (book, line, price, stake). Owner: Live + Bet scoring. A stake appears only when a tested rule fires. Load: web-only, default-off.
6. **Props the same way**. Owner: Basketball (NBA, WNBA live), then others as data arrives. Show which sports have live data today.
7. **Pregame below, everything else behind a tap**. Reuse today's board. Owner: Ask and pages.
8. **Phone pass (390 px) and weight cut (B5)**. Owner: Ask and pages with Platform.

Fastest live path: steps 1, 2 and 3 as three small web-only bundles, in that order; 4 and 5 next. None changes which bets are placed, sized, held or exited, so none needs a betting-change window. A load is still Amyn's yes, and an ff ships all of main.

Open before building: Amyn's A or B; the live rail thread's fixes for A1-A3 and A8 landing first (they hold the files steps 1 and 2 touch).
