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

## Follow-up (coordinator, 16:06Z): which CLV feeds decisions, and is its close in-play?
**Two different closes exist. Only one is contaminated, and no decision reads it.**

| path | close comes from | timestamp the pregame test checks |
|---|---|---|
| Live-order and paper-order `closing_mark` (clv_join, quote-log path; feeds `live_book_edge_readout`, the scale-up gate, `cell_tournament`) | per-book quote log, last quote before the start | OUR `captured_at` of the quote against the scheduled `commence_time` (`close_captured_at`, source `book_quotes_last_pregame`) |
| clv_join history path | history point | `captured_at` (else `snapshot_ts`) `>= commence` refused. The `observed_transition` stamp (`closing_price`) is used with NO check against the start, only the side check |
| Paper book `clv_sharp_pct` (`decision_policy_paper.collect_closes`) | Pinnacle and consensus from the quote log | `captured_at` `> commence` skipped (equal allowed), commence = the event's latest quoted start |
| `closing_lines_<date>.csv` (`closing_quotes`, `emit_settlement_inputs`) | quote log | `snapshot_ts` (the book feed's own `last_update`), string-compared, NOT `captured_at` or `book_updated_at` |

The CSV is the contaminated one (27.5% of NBA rows have `book_updated_at` after the scheduled start). Its readers: `prediction_reconciliation` (portfolio `avg_clv`, display in `portfolio_summary`), the NBA/WNBA live ticks and the recent-form bars. No cell grade, scale-up gate, tournament, veto or stake reads it. I could not count settled predictions on it: the prediction ledger is not on the read-only disk (it lives in the key-value store).

**Settled NBA bets that used an in-play close, on the path decisions DO read** (`scripts/evaluation_feeds/nba_close_vs_tip_probe.py`; execution ledger archive 10..12, 216,437 NBA orders):
- There are NO live NBA orders. All 216,437 are paper (`paper_alongside_live`); 30,145 have a resolved close, all `book_quotes_last_pregame`; 15,994 had no close for the market; the rest are unmarked.
- Close stamped at or after the SCHEDULED start: 2,189 of 30,145 (7.3%). Not in-play: NBA tips 3-10 minutes after the scheduled time and the quote log's own start can differ for a moved game.
- Close stamped at or after ESTIMATED ACTUAL TIP-OFF (first live ledger row with the clock under 715 s, minus 60 s; available for 18,826 events' rows, 62%): **128 bets (0.7% of those with an estimate)**. Another 794 are at or after the scheduled start with no tip estimate, so they cannot be classed.
- CLV (probability points, mean per bet, event-clustered SE), by market:

| market | all | excl. at/after scheduled start | excl. at/after tip-60 s | n excluded (sched / tip) |
|---|---|---|---|---|
| ALL | +2.270 (0.047) | +2.255 (0.050) | +2.261 (0.047) | 2,189 / 128 |
| spreads_alt | +2.469 (0.089) | +2.467 (0.094) | +2.469 (0.089) | 891 / 41 |
| totals_alt | +2.601 (0.087) | +2.599 (0.093) | +2.580 (0.086) | 927 / 75 |
| player_threes | +1.381 (0.085) | +1.362 (0.089) | +1.374 (0.086) | 72 / 2 |
| player_rebounds | +1.535 (0.107) | +1.512 (0.109) | +1.526 (0.107) | 25 / 5 |
| player_assists | +1.570 (0.109) | +1.547 (0.111) | +1.570 (0.109) | 42 / 0 |
| player_points | +1.686 (0.118) | +1.687 (0.123) | +1.685 (0.118) | 50 / 2 |

Dropping the questionable closes moves NBA paper CLV by at most 0.02 pp, far inside one standard error. **No cell's CLV status or sign changes. Nothing to restate for the cell grades, the size gate or the cell tournament.**
Caveats: the tip-off estimate is a clock-moved time on the ledger's state feed (up to a minute late, only 62% coverage); NBA paper CLV here is mostly alternate lines (20,652 of 30,145), where "CLV" is against the close of that exact line; 10-01 to 10-23 NBA games may not be in the archive window I read (Oct file 6,919 rows).
**Proposed fix, NOT made** (display and portfolio only, so low value): `closing_quotes` should compare the parsed `book_updated_at` (falling back to `captured_at`) with the start, not a string `snapshot_ts`. It changes the portfolio `avg_clv` display; if wanted, default-off and listed for 01-05.

## Follow-up 2 (coordinator, 16:09Z): do the NBA/WNBA live ticks use an in-play price, and who reads predictions files?
**Ticks.** The tick's line baseline is `game_odds_<date>.csv` in `<sport>_source/data/processed`; `closing_lines_<date>.csv` there is only a FALLBACK name in `_find_game_odds_for_date` (`nba/live_tick/tick.py:4898`, `wnba/live_tick/tick.py:4873`), and it is a different directory from `settlement_inputs/`. On the fleet that directory holds 79 NBA / 16 WNBA `game_odds_*` files and 0 `closing_lines_*`, `odds_*` or `market_*`, so the fallback has never been reached. **No in-play closing_lines price reaches a live projection, probability or edge.**
Is the `game_odds_*` baseline itself pregame? Its file times are 05:40-06:43Z the NEXT day (rewritten after games), so I tested the values: NBA totals in `game_odds_<D>` vs the live ledger's lines for the same 79 games (12-15..12-23): median distance from the FIRST live line 1.0 pt (21 exact matches), from the LAST live line 12.0 pts (0 matches). It holds a pregame consensus, not an in-play one. The NBA 01-03 live-projection test is not affected by this.
**Predictions files.** `predictions_<date>.csv` (NBA) carries the same next-day file times. Does it leak the result? Against ESPN finals, 92 games 12-08..12-22: Brier 0.269 (a coin flip is 0.250; the market's fair price 0.228, the live model's first row 0.225), margin MAE 12.2, total MAE 13.8. A file that had seen the result would score far better, so there is no sign of leakage; it is a weak pregame model.
Readers (excluding NHL): WNBA `game_calibration._load_prediction_recon_rows` (merges `predictions_<D>` with `recon_games_<D>` results to CALIBRATE game margins: the one place a rewritten file would matter; WNBA is out of season, so nothing is affected before May, and it should read an as-of copy); NBA `nba_sim_minutes_audit.py`, `basketball_posttip_rebuilds.py` (audit/rebuild, post-tip by design); `backtest_nba_lines_props.py` and `backtest_wnba_lines_props.py` (as-of output directories per date, built to avoid this); `basketball_props_features._ASOF_SLATE_FILES_LOCAL` and `nba_no_history_standins` (use the file only for the slate's team list); live ticks (`nba/live_tick/tick.py:5001,5331`, `wnba/live_tick/tick.py:4857`: the day's pregame prior); `refresh_nba_oddsapi_props` / `refresh_wnba_oddsapi_props` (rebuild `game_cards` forward); `nba/features.py` (a catalog of the latest file, display); NCAAB `mirror_export.py` and `export_ncaab_source_mirror.py` (display mirror); `intelligence_audit` (a different `predictions/` json). NFL, NCAAF, MLB and soccer have no `predictions_<date>.csv` reader in the repo.
**Portfolio `avg_clv` fix (few lines):** written and saved as `.syndicate/proposed_closing_quotes_book_clock.patch` (default-off env `SYNDICATE_CLOSING_QUOTES_BOOK_CLOCK`; refuses a close whose parsed `book_updated_at` is at or after the start). NOT applied: `odds_book_quotes.py` is claimed by the open lane `nba-live-projection`, and the protocol says do not edit across lanes. It needs that lane's go-ahead or a handoff. No test written yet.
