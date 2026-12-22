# Execution ledger at its 3,000-row cap: what reads the archive, what does not `[2026-12-22 ~4:30 AM CST, session a9fdc75f, evaluation owner; read-only]`

Coordinator ask (12-22 09:43Z): the live document is 2,907 live rows + 93 paper rows; new paper rows push older ones to
`reports/intelligence/execution_ledger_archive/orders_YYYY-MM.jsonl`. Answered from the code at origin/main plus one
read-only scan of the archive shards on this PC (data stops 12-22 08:38Z; the laptop was not read). Betting change: no.
Scripts: `C:\SyndicateProd\research\ledger_cap\scan.py scan2.py scan3.py`.

## 1. Who reads the archive
- `_trim_to_cap` (`execution_ledger.py:1370`) drops PAPER rows only, settled first then oldest ungraded; live rows are never
  dropped, so with 2,907 live rows the paper share of the cap is 93 rows, i.e. well under a day of paper (600/day).
- Grading: `settle_orders` grades the live document only. Archive-only rows are graded by `paper_settlement.settle_archived_orders`
  (appends a graded copy; last copy per identity wins). It runs hourly on the refresh-worker ONLY when
  `SYNDICATE_PAPER_ARCHIVED_GRADING=on` (fleet env since 10-27, live since the 11-?? down/up per deploys.md; NOT verified on the
  laptop), and only for the newest 6 slate dates inside a 14-day window (`_ARCHIVED_MAX_DATES=6`, `_ARCHIVED_MAX_AGE_DAYS=14`).
  So yes, a row archived ungraded does get its outcome, if that flag is on and its slate is < 14 days old.
- Readers on `full_history_orders()` (archive + document): the paper-first live cell gate (`live_cell_gate._read_orders`),
  min_ev_tuner, the price_ev_calibration / fair_tier / ev_overstatement feeds, execution_watchdog, paper_settlement audits.
  The shared cell grade does NOT read the ledger itself (its sources are scorecard, registry, tournament, sheets, slip, strict-live).

## 2. What is skewed, and since when (archive scan, 430,123 paper rows)
- **Rows older than the 14-day window that never got graded:** 1,374 filled paper rows (Oct 325, Nov 806, Dec 243), mostly NBA (1,007)
  then NCAAF 200 and NFL 103. They are outside the archived-grading window and will stay ungraded.
- **Repeated placement (the real defect).** The duplicate check is `_record_into_state` -> `idempotency_key` over the LIVE document
  only, so a paper bet whose row has rolled off is placed again on the next tick, under the same key. Measured as keys with >= 2
  ungraded copies carrying different `settled_at` (fill stamp): 0 per slate to 10-20, 63 on 11-01, 275 on 11-17, 538 on 11-21,
  1,360 on 11-25, 541-618 on 12-03..12-07, 889 on 12-11, 1,117 on 12-15, 732 on 12-19. Copies per key rose from 1.2 (10-28) to 16.5
  (12-11) and 13.8 (12-15). 31% of re-placed keys re-entered at a DIFFERENT fill price (mean last-minus-first +5.1 price units).
  Consumers collapse by identity (last copy wins), so counts hide it, but the paper entry price and entry time become the LAST
  placement's, not the first: CLV vs entry and paper ROI on affected rows are measured from a later, closer-to-game price.
- **Budget:** `execution_guard.spent_today` also reads the live document only, so a paper book's per-slate spend/order count
  under-reads once its rows roll off and its daily cap stops binding. (Not measured in dollars here.)
- **Open-position / cross-slate checks:** `held_position_for` and the venue-contract check are LIVE-mode only, so they are not
  affected; the per-slate paper dedupe and `spent_today` are.
- Onset: re-placement begins ~11-01 and scales with the live row count crowding the cap (the 10-08 cap comment assumed 552 live
  rows and ~4 days of paper).

## 3. Recommendation (nothing loaded; fix is a betting change for paper sizing, window + LOAD YES)
1. Dedupe against the archive too: `status_of` / `_record_into_state` consult an in-memory set of archived idempotency keys for
   the open slates (cheap; keys only), default-off then shadow-count what it would refuse.
2. Raise the cap or stop counting live rows against the paper allowance: keep `_MAX_RECORDS` for paper rows only (live rows are
   few and never trimmed), so ~2,400 paper rows stay in the document again.
3. Archived grading window: widen `_ARCHIVED_MAX_AGE_DAYS` once (one-off backfill `scripts/backfill_archived_paper_grades.py`
   dry-run first) for the 1,374 stale rows.
4. Owed readings: confirm `SYNDICATE_PAPER_ARCHIVED_GRADING=on` and the live row count in the laptop's document (needs a laptop read:
   `python -c` over `execution_ledger._load()` counts by mode, and `grep ARCHIVED_SETTLE` in the refresh-worker log).

## Addendum 12-22 ~5:15 AM CST: first-vs-last re-grade, the 158 line scores, the backfill dry run (read-only, nothing written to production)
Scripts and outputs: `C:\SyndicateProd\research\ledger_cap\` (`regrade.py`, `nba_ls.py`, `backfill_dryrun_redis.py`, `backfill_dryrun_redis.json`).
- **Do the re-placed copies change any decision? No.** Population LAST (what readers serve) vs FIRST (entry price/stake/fees from each
  bet's first placement, outcome re-graded through `paper_settlement.grade_order`), 112,422 paper bets, 109,856 settled:
  `min_ev_tuner` 111 cells, cell-CLV verdicts identical both ways (1 beats, 4 loses, 6 unclear, 100 insufficient), 0 flips; tuner
  raise/lower/hold actions 0 flips; paper-first gate re-arm test over 118 paper-twin cells (assumed tripped 10-24) 0 flips (1 qualifies
  either way). Largest per-cell shift in average CLV 0.33 pt; paper flat ROI -2.54% -> -2.61% ($205). 12,321 of 67,562 re-graded
  bets had a different entry. Caveats: archive only (the 93 live-document paper rows are today's slates); closing marks from the last copy.
  So repeated placement is an exposure / budget / count defect, not a CLV or ROI one.
- **158 `no_nba_linescore_for_date` at 09:44Z = the finished 12-21 slate.** The `basketball-linescores` job (`fetch_basketball_linescores.py`,
  10:35Z daily) fetches only yesterday (Central), so the 12-21 file lands at 10:35Z 12-22. Only 11-05 (5 rows) and 11-25 (8 rows)
  are missing among past slates; the job never backfills a skipped day (small default-on fix for the basketball owner).
- **Backfill dry run (existing `scripts/backfill_archived_paper_grades.py`, dry-run guard on, against a throwaway copy of this PC's Redis
  dump, window 10-02..12-22):** 1,764 stale archive-only filled paper rows; 246 would grade now (134 won, 112 lost): NFL 94, NCAAF 147,
  soccer 5. Verdict per the pre-registered rule: FALSIFIED as "eviction is the dominant cause" (14%): the rest need their own fix:
  - NBA 1,053 `no_live_box_for_date` on 12 slates (10-27 212, 11-10 203, 12-01 173, 11-17 169, 12-02 60, 12-10 59, 11-06 44, 11-04 41,
    10-28 89, 3 singles): the NBA live box was never captured on those dates; fix = `scripts/backfill_nba_paper_grades.py boxes --dates <those>`
    (ESPN scoreboard + final summaries, preview first, `--commit` is a fleet write), then the hourly archived pass grades them.
  - NBA 242 `not_decided_yet` on 12-15: the box exists but a game was last captured mid-game; the same `boxes` step re-captures it.
  - NCAAF 101 `game_not_in_ncaaf_live_state`, 12 `player_not_in_final_box`; NHL 15 ambiguous + 7 unmatched + 4 DNP; NFL 11 not on roster;
    soccer 9 not in live state; NBA 14 overtime-rule-unread (Polymarket 9, Kalshi 5), 13 missing line scores. Small, listed in the json.
  - 524 rows are not started yet (future slates), not stale.
- **Owed / for the owners:** fleet decision to run the NBA `boxes` backfill (user, deploy locks); widen `_ARCHIVED_MAX_AGE_DAYS` only
  after that. Betting change no.
