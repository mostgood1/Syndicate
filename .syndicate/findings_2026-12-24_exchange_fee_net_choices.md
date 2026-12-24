# Exchange fee: three default-off settings for 01-05 (decision-engine owner, 2026-12-24)

Source of the gaps: execution owner's fee audit (relayed 2026-12-24 17:31Z). Paper exchange orders claimed 4.0 points before a 2.5 point fee and graded -6.6 +/- 4.0 after fees over 645 bets. On the 12-25 build an exchange was "best" on 207 of 5,316 lines; 187 of those are negative after the fee.

| # | Key (default off, absent = off) | Role | What it does |
|---|---|---|---|
| 1 | `SYNDICATE_BOARD_BEST_PRICE_FEE_NET=on` | refresh-worker (board build) | `book_shortlist.best_bettable` picks the row's book by implied probability PLUS the venue's fee per contract (`venue_fees.taker_fee_per_contract`), so a slightly worse sportsbook price can beat an exchange. Stamps `quote.fee_net_runner_up` {bookmaker, price} so the effect is measurable. A fee lookup that errors falls back to the raw best. |
| 2 | `SYNDICATE_SCORE_FEE_NET=on` (exists) | refresh-worker | Ranks on edge after fees. Execution measured +0.71 points of fee-net CLV in the top 25. **Not re-checked on newer games by me yet**: that needs the score-ranked top-25 per day joined to closes, which I have not built. Recommend it stays off the 01-05 list until that read is done on games from 12-01 on. |
| 3 | `SYNDICATE_PORTFOLIO_REQUIRE_NET_OF_FEE=on` | refresh-worker (plan gate) | `portfolio_commit` refuses an exchange row (kalshi, polymarket, novig, prophetx) whose after-fee EV is missing: reason `missing_net_of_fee_ev`, and prints a `PORTFOLIO_REFUSE missing_net_of_fee_ev` line. 4 of 7,259 rows on the 12-25 build. |

Each changes which bets rank or place: **betting change: yes**, each needing Amyn's own LOAD YES, window 2027-01-05 08:00Z-13:00Z. Land default-off on main now (nothing changes while absent). Undo for each: unset the key (or set `off`) and restart the refresh-worker.

Not touched: the grid's own `best` (`book_grid._better`) still compares raw prices. The board re-picks the row's book from the grid's per-book cells, so setting 1 changes the row; the grid view itself is unchanged.

Tests: `tests/test_exchange_fee_net_choice.py` (off equals old behaviour; on picks the sportsbook when the fee outweighs the gap; the exchange stays when it still wins; fee error falls back; board reachability off != on; plan gate refuses only when on).

## Re-check of `SYNDICATE_SCORE_FEE_NET` on games from 12-01 on (written 17:45Z)

**Question fixed before looking:** for pregame candidates from 2026-12-01 on, does the top 25 per date x sport, ranked after fees, have a higher edge at the CLOSING no-vig price after the fee, with intervals clustered by game?
**Method** (`scripts/fee_net_rank_check.py`): the `opportunity_population` pregame rows (1,032,465 rows, 171 date x sport slates). Per slate and key, the best-scored row. Current rank = `sc`. Fee-net rank = the same score with the fee (`ev - n2` points, fee-charging venues only) taken out of the value term, a re-derivation, not the board's own switched-on number. Edge = EV at the key's last pre-start fair (two-sided, close within 120 min) at the pick's price, minus the fee. Data: population rows on the fleet disk; closes from `pregame_lines`.
**Results**
- 4,150 top-25 slots; **317 (7.6%) change** (the key leaves the top 25). Only 4 keys stay and change book. The 317 dropped picks are exchanges: Polymarket 189, Kalshi 94, Novig 23, ProphetX 11. What replaces them: BetMGM 98, FanDuel 38, William Hill 34, BetRivers 30, DraftKings 28, BetOnline 27, Fanatics 23, Polymarket 22.
- Mean net close edge of the whole top 25: current +1.84 (1,668 with a close), fee-net +1.90 (1,771). **Difference +0.07 [-0.02, +0.15]: indistinguishable from zero.** Both halves of the period agree (12-01..11: 1.76 vs 1.84; 12-12..24: 1.93 vs 1.98).
- On the changed picks only: dropped picks with a close **-1.46 (66 of 317)**, added **+1.26 (169 of 317)**, added minus dropped **+2.72 [+1.17, +4.22]**. Caveat: 80% of the dropped exchange picks have no usable close (exchange keys are thin in `pregame_lines`), so the dropped side rests on 66 picks.
- The levels are close-fair edges before the longshot correction; the honest number in PR 413 is lower. The comparison between rankings is unaffected.

**Verdict:** the change is real where it can be measured (it swaps fee-losing exchange picks for sportsbook picks) but moves only 7.6% of slots, and the effect on the top 25 as a whole is too small to tell from zero. It overlaps setting 1 above (best-price pick). **Recommend it stays OFF the 01-05 list**; revisit with the first 2027 forward data and the exchange closes the execution owner is adding. If Amyn wants one fee-net ranking, setting 1 already picks the book after fees.
