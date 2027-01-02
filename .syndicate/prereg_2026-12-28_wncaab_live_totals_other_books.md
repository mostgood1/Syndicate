# Pre-registration: W1 rule at the other books' women's live totals (W1-ALT)
Written 2026-12-28 evening, BEFORE any result for it was read. Owner: evaluation (Grading). Research-only, betting change: no. Requested by Amyn via the coordinator 12-28 ("why can't we test on older games").

## Was the data read before? (checked from the strategy scripts, 12-28)
- W1's price statistics (`college_price_anchor.py`, `college_exec.py`) priced a snapshot only if DraftKings (or Fanatics, which quotes no women's games) had an in-play price at the first poll >= 30 s later. A women's game with no DraftKings in-play quote contributed NO price-based number to W1: not to its fit (b, z, the 13 x sqrt(left/40) scale), not to its thresholds (|x| >= 0.5, 4-minute blocks), not to any result.
- NOT unread: the same games' ledger rows, finals and consensus fair prices were read by the B1 / B1F / G5-style readings (model versus consensus-fair hit rate and Brier) and by the total-calibration fit. Those readings never used any book's price at a bet, so they set no betting threshold that W1-ALT uses, but the games' OUTCOMES are not new. Said plainly in the result.
- So "clean" = women's games with NO DraftKings in-play totals quote at all, slates 2026-11-08..2026-12-21. "Final" = every women's game on slates 2026-12-22..2026-12-28, any book, never read by W1-ALT; W1-DK reads the DK ones on 01-05 for its own rule.

## Rule (fixed now; nothing is fitted)
Exactly W1-DK (`.syndicate/prereg_2026-12-25_strategy_hunt_batch2.md`, "Forward rule W1") with DraftKings replaced by book B, for each B in {betrivers, betmgm, fanduel, bovada, caesars}: first ledger row per 4-minute block (minutes left // 4; 0.5 < left <= 40) with state age <= 120 s; x = (model total - B's line) / (13 x sqrt(minutes left / 40)), clipped +-3, |x| >= 0.5; bet the model's side (over if x > 0) at B at the first poll >= 30 s later. B's price counts only if FRESH (re-recorded <= 20 s before that poll) or NAMED for that line in `books_key` of a ledger row from 20 s before to 75 s after the poll. Return per bet at B's decimal price; push = 0. Women's full game only. Overtime games count with their final score.
Statistic: mean return per bet, game-clustered bootstrap, 2,000 draws, seed 20261229.
## Pass mark, sample size, tries
- Tests: 5 (one per book). Intervals are 99% (2.5%-> 0.5% each tail; Bonferroni over 5 at 5%).
- PASS on the clean set for book B: >= 100 distinct games AND lower 99% bound > 0. FAIL: >= 100 games and upper 99% bound < +2%. Otherwise OPEN (not enough games or too wide).
- CONFIRMED only if B also PASSES-direction on the final set (point return > 0 on >= 40 games); the final set is read once, only for a book that passed on the clean set. A book that is OPEN on the clean set is not confirmed on the final set; its final games wait for more slates.
- Every try is counted in the result (5 tests on the clean set; final set read only for passers). No second rule, no re-cut by period, line or book group.
- Caveat to state with any pass: the log is change-only, so freshness is the guard; a book Amyn holds no account at is a research result, not a bet.
Script: `scripts/evaluation_feeds/strategy_hunt/wncaab_other_books.py` (written after this file).
