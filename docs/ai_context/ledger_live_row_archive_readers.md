# Readers of live ledger rows, for "archive settled live rows older than ~30 days"
2026-12-22, read-only, from origin/main code. Nothing built for item 2 yet.

## S8 question
`kalshi_lip_pilot.py` (S8) writes NO ledger row: header says "No row in `execution_ledger`", own state doc
`kalshi_lip_pilot/state.json`. So S8 does not add live rows. (The older `kalshi_maker_pilot.py` does write rows,
`execution_style=maker_pilot`.) Item 2 need not precede S8 going live.

## Readers of the live document that would lose archived live rows (`_load()` only)
| Reader | What it needs | Impact of a 30-day archive |
|---|---|---|
| `blueprints/intelligence.py` ~6494 `/api/portfolio/live` (live P&L page, periods, venue options) | all live rows | Loses history older than 30 d; also feeds `live_book_edge_readout.fetch_live_orders`, so ROI/CLV windows and the scale-up gate's event counts would shrink. MUST switch to document + archive for live rows. |
| `execution_ledger.ledger_summary(selected_date)` | per-date, already archive-aware | OK |
| `held_position_for`, `held_venue_contract_for`, `find_order`, `_blocking_record_for`, `unreconciled_orders`, `reconcile_live_orders` | open / unsettled rows only | OK if open, unsettled, `submitted` or unreconciled rows are never archived |
| `execution_guard.spent_today` (live), `execution_exits.py` (open positions), `execution_exits_fast.py`, `kalshi_maker_pilot._ledger_orders`, `inplay_entries_live` | today / open rows | OK (rows < 30 d, open) |
| `pipeline/execute_portfolio.py` ~1129 (held live orders for event) | open rows | OK |
| `venue_settlement.py`, `venue_ledger_rebuild.py`, `paper_settlement.py`, `decision_record.py`, `live_verdict.py` | settle / join recent + some history | Needs reading per file before deciding; venue rebuild must see archived rows if it rebuilds history |
| `scripts/*` using `el._load()` (compounding_bankroll_paper, fair_tier_feed, exit_sell_once, kalshi_fractional_repair, operator_fill_from_venue, apply_segment_regrade, nba_price_shop_audit) | mostly one-off or full-history already | Most are manual tools; compounding_bankroll_paper (bankroll) reads live rows from `_load()` and would shrink |
| `run_live_odds_refresh_worker.py` 2483 / 2595 | live rows (caps) | Day-scoped; OK |

## Readers already on `full_history_orders()` / `archived_orders()` (see archived live rows once they are written)
ops.py, live_cell_gate, min_ev_tuner, paper_settlement, execution_watchdog, publish_model_scorecard, fit_staked_probability*,
live_cell_scorecard, price_ev_calibration, fair_tier_feed, ev_overstatement_decomp, exit_* reports, and others (list in
`git grep full_history_orders`). BUT: `_with_archive` takes `present` identities from the document and appends archived rows
before them; it does not filter by mode, so archived LIVE rows would reach every one of these. Each must be checked for paper-only
assumptions before live rows enter the archive.

## Rules for the build (when approved)
- Archive only live rows that are settled (outcome set), reconciled with the venue, not `submitted`/unreconciled, and older than N days
  (env, default 30); never archive a row any open-position or exit check could need.
- Write-ahead to the archive as today; keep `_trim_to_cap`'s paper-first order; archive live rows only when the document is OVER the cap and paper rows are exhausted.
- Switch the `/api/portfolio/live` read, `compounding_bankroll_paper` and any venue-rebuild read to document + archive for live rows in the same change.
- Default off: `SYNDICATE_LEDGER_ARCHIVE_SETTLED_LIVE_DAYS` absent = off. Betting change: no for the archive itself, but it changes what the live P&L page and the gate counts read, so it needs a window and the user's LOAD YES.

## Status 2026-12-22 (build on a local branch, DEFAULT OFF)
- `SYNDICATE_LEDGER_ARCHIVE_SETTLED_LIVE_DAYS=N` (absent = off). `_trim_to_cap` passes: settled paper, old graded live (only when on), ungraded paper.
- Archivable = live, filled, outcome and pnl set, not venue_open / resting, selected_date older than N days. Nothing else.
- `execution_ledger.live_orders_full()` = live rows of the document + archive. `/api/portfolio/live` now reads it (cross-lane edit of
  `syndicate/blueprints/intelligence.py`, claimed by layer2-rail-monitor / past-date-chips-latency / surface-consistency-oversight: one hunk, the whole-book `orders` list only).
  `live_book_edge_readout` and the scale-up gate read that route, so they follow.
- `scripts/compounding_bankroll_paper.py` reads are date-scoped to recent slates (`_replay_orders`, the replay dates), so they are unchanged.
- Test `tests/test_ledger_archive_settled_live.py::test_whole_book_readers_see_identical_totals_after_archiving`: the readout's summary over
  document + archive equals the summary before archiving; the document alone does not.
- STILL TO CHECK before any LOAD: the other `full_history_orders()` readers for paper-only assumptions (min_ev_tuner, live_cell_gate,
  execution_watchdog, publish_model_scorecard, fit_staked_probability*), venue_settlement / venue_ledger_rebuild / decision_record / live_verdict.
