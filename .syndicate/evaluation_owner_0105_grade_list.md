# Evaluation owner: the 01-05 grade list (registered 2026-12-25, before any 12-22+ slate is read for these rules)

1. G5 interim and NCAAB 30-120 s interim (earlier registration).
2. B1F and S2F forward grades (`findings_2026-12-24_college_s2_b1_forward_and_tradability.md`): ledgers 12-22..01-04, scripts live_edge_accuracy / live_edge_prereg_1222 / _spread.
3. NEW, from the strategy-hunt thread (`prereg_2026-12-25_strategy_hunt_batch2.md`, branch claude/project-thread-j3jd6b), graded as they define them, on their scripts as written, same run:
   - S2X (ncaab spreads) and B1X (wncaab totals): the S2/B1 flag, then DraftKings or Fanatics at the first recorder poll >= 30 s later shows the flagged line or better; bet that price; slates 12-22..01-04; PASS/FAIL/OPEN rule as registered there.
   - W1-DK (the strategy thread's rule, called W1 there; the college basketball owner's separate W1 of 12-11 is graded on its own) (wncaab full totals, start-from-the-price): first ledger row per 4-minute block with state age <= 120 s, |x| >= 0.5, DraftKings at the first poll >= 30 s later, only if fresh (<= 20 s) or named in `books_key` within -20..+75 s; slates from 12-22; PASS/FAIL/OPEN as registered; repeat weekly to 02-01.
   Inputs checked present on the laptop: `book_quotes_heartbeat` for ncaab and wncaab through 12-23 (polls), `book_quotes` per-book rows with `book_updated_at`, `books_key` and `quote_age_seconds` in the ledger code. NOT yet checked by me: the ledger's model-mean and state-age field names W1 reads (their `college_price_anchor.py` reads them; I will run it unchanged and report if it errors).
4. Owed reads: 01-12 NHL moneyline and NCAAB final; 01-20 G5 final; finals_unmatched counts after the next fleet load carrying PR 394.
Rule for all of the above: an in-play price counts only if it is fresh (re-recorded within 20 s of the poll) or named in `books_key`; the quote log is change-only and a closed market can look open.

## Graders on main for each 01-05 grade `[2026-12-27, coordinator check]`
| grade | script | run |
|---|---|---|
| B1F | `scripts/live_edge_prereg_1222.py` | as registered (`--count-only` exists) |
| S2F | `scripts/live_edge_prereg_1222_spread.py` (+ `live_edge_prereg_1224_spread_stateage.py`) | as registered |
| G5 interim | `scripts/evaluation_feeds/forward_reads_0105.py --rule g5` | `--pull-from-fleet <dir> --start 2026-12-24 --end 2027-01-04`; `--count-only` reads no outcome |
| NCAAB 30-120 s interim | same, `--rule q120` (NHL 01-12: `--rule nhl`) | same |
| S2X, B1X, W1-DK | `scripts/evaluation_feeds/strategy_hunt/college_forward_0105.py` | `pull <dir>`, then `count` or `grade <dir>` |

Built from the written rules before any counted game was read; tested only on 12-19..12-21 slates. Graded mode is refused before 2027-01-05 without `--allow-early`.
Assumptions to state when reading: G5 KEEP's "leave-one-date-out OK on both" is read as the worst leave-one-date-out keeping the point estimate's sign on both statistics; the college script's interval is 95% (2.5/97.5) at seed 20270105, where the strategy script used 1.25/98.75; `finals_unmatched` for the G5/q120 read counts every event the ledger rows touch, so it is conservative.
Run under `ulimit -v 1200000`, one job at a time.
