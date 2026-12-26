# Handover: strategy hunt to Bet scoring (decision engine owner), 2026-12-26
Results: `findings_2026-12-25_strategy_hunt.md`. Rules: the three `prereg_2026-12-25_*` files on this branch (college live at book prices; strategy hunt batch 2; G1 real price). Scripts: `scripts/evaluation_feeds/strategy_hunt/`. Nothing here changes the app or a bet.

## Forward tests
| test | rule | read | bar |
|---|---|---|---|
| **W1-DK** women's live totals | first ledger row per 4-minute block, state <= 120 s old, abs(x) >= 0.5 with x = (model total - DraftKings line) / (13 x sqrt(minutes left / 40)); model's side at DraftKings, first poll >= 30 s later, price fresh or named in `books_key` | 01-05, weekly to 02-01 | return lower 95% > 0 on >= 100 games; FAIL if upper < +2% |
| S2X men's spreads / B1X women's totals | S2 / B1 flag where DraftKings or Fanatics still shows the flagged line or better 30+ s later | 01-05, weekly to 02-01 | return lower 95% > 0 on >= 60 games; FAIL if upper < +2% |
| G1 men's totals, real-price version | `prereg_2026-12-25_g1_real_price.md` | 01-07 | HOLD now (42 of 150 games); no flags since 12-16, so expect HOLD |
H2L (second-half line lag) failed; its forward read is cancelled.

## To run 01-05
- No forward grader for W1-DK, S2X or B1X is on this branch. The coordinator said the evaluation owner is adding them; not checked.
- `pull_college.py`, `college_exec.py` stop at 12-21 on purpose (LAST and an assert). Move those only on 01-05. Do not read men's spread or women's totals outcomes from 12-22 on before then. (Men's totals were read to 12-24 for G1.)
- `college_exec.py` holds a whole ledger in memory (about 1.4 GB for men's). One job at a time, `ulimit -v 1200000`, by day as in `g1_real_price.py`.
- The extracts were in a session scratch folder and may be gone; the pull scripts rebuild them.
- "W1" is also the college-basketball owner's 12-11 rule. This one is W1-DK.
