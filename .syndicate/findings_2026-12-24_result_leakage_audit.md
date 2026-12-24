# Result-leakage audit: closing_lines and predictions files vs the shared grade and scorecards (evaluation owner, 2026-12-24, read-only, betting change no)

Ask (coordinator, from the NHL owner's PR 393 finding): predictions_<date>.csv are rewritten after games and closing_lines mix in in-play quotes. Check every sport, the shared cell grade and the scorecards; restate any published grade that changes.

## Does the shared grade or a scorecard read either file? No.
- `cell_grades` sources: the model scorecard (`opportunity_population_ledger`: first sighting of each priced row, written at pricing time, never rewritten), the static registry table, the strict live cells (`live_gameline_ledger`, append-only rows stamped `recorded_at`), the rail rules and `live_cell_scorecard` (execution ledger). `grep` over `model_scorecard.py`, `model_scorecard_v2.py`, `publish_cell_grades.py`, `live_cell_scorecard.py`, `strict_live_cells.py`: no read of `predictions_*` or `closing_lines_*`.
- Scorecard CLV comes from `clv_join`, which refuses a close stamped at or after `commence_time` (`stamp >= commence`, line 481) and counts `opened_in_play` / `not_started` apart. It states it never reads `closing_lines`.
- So no published cell grade or scorecard number changes from this leak. Nothing to restate. (Per-sport tables in the NHL owner's lane are its to restate.)

## Who DOES read closing_lines (and is affected)
`prediction_reconciliation` (settles tracked predictions and fills their `avg_clv`; portfolio summary), the NBA and WNBA live ticks (`tick.py:4910 / 4885`), and `closing_line_history` (display only: recent-form bars). These are portfolio CLV and display, not the cell grades.

## Measured: in-play contamination of `settlement_inputs/closing_lines_<date>.csv`
`scripts/evaluation_feeds/closing_lines_inplay_probe.py`: fleet files 12-15..12-22 (210,013 rows), each row's `book_updated_at` and `captured_at` against ESPN's scheduled start of the same game (name containment match, both teams).

| sport | matched rows | `book_updated_at` >= scheduled start | `captured_at` >= scheduled start |
|---|---|---|---|
| NBA | 118,694 | 32,695 (27.5%) | 33,847 (28.5%) |
| NHL | 22,225 | n/a (column empty) | 2,638 (11.9%) |
| NFL | 14,941 | 458 (3.1%) | 557 (3.7%) |
| NCAAF | 6,222 | 539 (8.7%) | 602 (9.7%) |
| NCAAB | 6,049 | 0 | 0 |

Caveats, so nobody over-reads it: ESPN's time is the SCHEDULED start (NBA/NFL start 3-10 minutes late, so a book update a minute after the scheduled start can still be pregame); `captured_at` after the start is expected for a row whose price is unchanged, so only `book_updated_at` is a contamination signal; 7-11% of rows could not be matched to a game (NCAAB 3,831 of 9,880), so those are unread. Examples: CLE h2h close -150 with `book_updated_at` 01:10:42Z against a 01:00Z start; NFL Anytime TD books updating at 01:15:27Z for a 01:15Z kickoff (a 27 s overlap, probably noise).
Why `closing_quotes` lets them through: it compares `snapshot_ts` (a string compare of mixed `...Z` and `+00:00` forms) rather than `book_updated_at`, so a book's in-play re-price can ride in on a pregame `snapshot_ts`. I have not proven that mechanism row by row; the contamination itself is measured.

## Not checked
- `predictions_<date>.csv` per-sport readers (the NHL owner is listing them for NHL; the others are `nba/features.py`, `wnba/cards.py`, `mlb/cards.py`, `ncaaf/cards.py`, `basketball_props_*`; the props edge path already drops in-play quotes, #375).
- What fraction of tracked predictions' CLV moved because of the contaminated closes. That needs the prediction ledger.
