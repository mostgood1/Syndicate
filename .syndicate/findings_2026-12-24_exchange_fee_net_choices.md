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
