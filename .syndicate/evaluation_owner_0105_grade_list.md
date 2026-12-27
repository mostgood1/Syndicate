# Evaluation owner: the 01-05 grade list (registered 2026-12-25, before any 12-22+ slate is read for these rules)

1. G5 interim and NCAAB 30-120 s interim (earlier registration).
2. B1F and S2F forward grades (`findings_2026-12-24_college_s2_b1_forward_and_tradability.md`): ledgers 12-22..01-04, scripts live_edge_accuracy / live_edge_prereg_1222 / _spread.
3. NEW, from the strategy-hunt thread (`prereg_2026-12-25_strategy_hunt_batch2.md`, branch claude/project-thread-j3jd6b), graded as they define them, on their scripts as written, same run:
   - S2X (ncaab spreads) and B1X (wncaab totals): the S2/B1 flag, then DraftKings or Fanatics at the first recorder poll >= 30 s later shows the flagged line or better; bet that price; slates 12-22..01-04; PASS/FAIL/OPEN rule as registered there.
   - W1-DK (the strategy thread's rule, called W1 there; the college basketball owner's separate W1 of 12-11 is graded on its own) (wncaab full totals, start-from-the-price): first ledger row per 4-minute block with state age <= 120 s, |x| >= 0.5, DraftKings at the first poll >= 30 s later, only if fresh (<= 20 s) or named in `books_key` within -20..+75 s; slates from 12-22; PASS/FAIL/OPEN as registered; repeat weekly to 02-01.
   Inputs checked present on the laptop: `book_quotes_heartbeat` for ncaab and wncaab through 12-23 (polls), `book_quotes` per-book rows with `book_updated_at`, `books_key` and `quote_age_seconds` in the ledger code. NOT yet checked by me: the ledger's model-mean and state-age field names W1 reads (their `college_price_anchor.py` reads them; I will run it unchanged and report if it errors).
4. Owed reads: 01-12 NHL moneyline and NCAAB final; 01-20 G5 final; finals_unmatched counts after the next fleet load carrying PR 394.
Rule for all of the above: an in-play price counts only if it is fresh (re-recorded within 20 s of the poll) or named in `books_key`; the quote log is change-only and a closed market can look open.
