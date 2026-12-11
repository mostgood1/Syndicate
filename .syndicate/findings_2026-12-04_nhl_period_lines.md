# NHL period lines: capture, sim output, display, and the pre-registered grade (2026-12-04)

Lane `nhl-period-lines` (area nhl). User "Approved on all" (12-04, relayed by the coordinator) on steps 1-3 of the
interval plan (Claude Doc "Interval bets for every sport: inventory and plan"), including the OddsAPI credit cost.
**Betting change: no** for the code (inert on main: both keys absent). The LOAD is treated as a betting change
(see "Load plan"). Nothing loads until the env keys are set at a drained `down`/`up`.

## What was built (all default-off)

| step | switch (absent = off) | what it does |
|---|---|---|
| (a) capture | `SYNDICATE_NHL_SEGMENT_MARKETS=all` | `local_nhl_odds.collect_nhl_segment_rows` asks the per-event endpoint for h2h, h2h_3_way, spreads, totals x p1-p3 (12 keys) on regular-season games; pregame tier every 30 min over 6 h, live tier every 10 min over 2h45. Rows go to the book-quote log tagged p1-p3, not the team-odds CSV. `SYNDICATE_NHL_SEGMENT_LIVE_WINDOW_SECONDS=0` = pregame only. |
| (b) sim | `SYNDICATE_NHL_PERIOD_PMFS=1` | hockeysim's calibrated game sim adds `period_pmfs` (each period's total and home-margin pmf, same draws, late empty-net goals in P3) and `predictions_<date>.csv` gains a `period_pmfs` column. Every other output is byte-identical (tested). |
| (b') freeze | same key | `predictions_<date>.period_freeze.csv` keeps each game's FIRST row of the day with `frozen_at` (see "Why a freeze"). |
| (c) display | follows the column | each P1-P3 h2h / spreads / totals board row gets `display_prob_over` beside the de-vigged fair; `model_prob_over` and `edge_vs_market_pct` stay None, reason `nhl_period_display_only`. Nothing ranks or bets it. |

Cost (estimate, every requested market billed): pregame ~12 games x 12 pulls x 12 markets = ~1,700 credits a night;
live ~16 pulls x 12 markets = ~190 per live game, so ~2,300 more on a 12-game night. The approval named
1,500-3,000 a night "before live pulls"; turning the live tier on is the user's call (pregame only is one env key).
`SEGMENT_PLAN ... est_credits=` in the refresh log is the reading.

## Why a freeze: the day's predictions file is rewritten after the games

Measured 2026-12-04 ~12:30 AM CST: 12-02's 12:03 PM copy (`C:\tmp\nhl751\predictions_2026-12-02.pre.csv`) vs the
fleet file at end of day: MTL-TBL p_home_ml 0.490 -> 0.416 and total line 6.0 -> 5.5; UTA-WPG 0.570 -> 0.536. The
fleet's 12-03 file was last written 11:48 PM CST, after every game. So any grade read off
`predictions_<date>.csv` grades numbers anchored to markets that had seen more than a pregame bettor could.
The daily optimizer is NOT affected (it grades the opportunity-population recorder's rows as served).
This is also the `#751` leakage check: it confirms the hazard; the any-line grade must use a pregame copy.

## PRE-REGISTERED 2026-12-04 ~12:45 AM CST, before any period line is captured

- Grader: `scripts/nhl_period_grade.py` exactly as on main at this lane's land, default flags.
- Window: the first 14 Central NHL slates that begin AFTER the load that sets both keys (load day L; slates
  L+1 .. L+14), read on or after L+15. Data: a read-only copy of the fleet's `nhl_source/tracking/book_quotes/`
  and `nhl_source/data/processed/predictions_*.period_freeze.csv`.
- Unit: one observation per (game, period, market) at the main line (most books at their last pregame capture).
  Model = the frozen first write, refused unless `frozen_at` < puck drop. Market = per-book de-vig, median over books.
  Actual = ESPN period linescores. Pushes (incl. a tied period on the 2-way ML) excluded.
- Score: Brier(model) - Brier(market), game-clustered bootstrap 2000 draws seed 7; w* reported beside it.
- Verdict on the pooled "all" cell: INSUFFICIENT if < 80 games; LOSES_TO_MARKET if CI lower > 0; NOT_LOSING if
  point <= 0 and CI upper < +0.005; else NOT_PROVEN. Per-market and per-period cells are descriptive only.
- Only NOT_LOSING takes a period-line betting proposal to the user (step 6 of the plan): a betting change,
  default off, a betting-change window and the user's LOAD YES. Anything else: report and keep display only.

## Load plan (a drained full down/up; treated as a BETTING CHANGE, see below)

**Why the load is treated as a betting change although no model number is priced.** Capture puts NHL P1-P3 rows
on the board, and Suggested admits a row on market EV alone (`layer2_board._suggested_reasons`: price shopping
against the consensus fair, no model needed), as it already does for other sports' period lines. So turning
capture on can change which lines Suggested lists, and the user bets by hand from Suggested. Conservative call:
the env load goes in a betting-change window with the user's LOAD YES. The code on main is inert (keys absent).

1. Land on main (this lane). An ff alone changes nothing: both keys are absent.
2. At the 12-08 betting-change window's drained `down`/`up` (2-7 AM CST), with the user's LOAD YES,
   add `SYNDICATE_NHL_SEGMENT_MARKETS=all` and `SYNDICATE_NHL_PERIOD_PMFS=1` to `~/syndicate-prod/local_production.env`
   (global), with the usual env reading before/after (`scripts/fleet_role_env_reading.py`).
3. Verify: the refresh log's `[local_nhl_odds] SEGMENT_PLAN` line (est_credits) and `NHL_SEGMENT_ROWS rows>0`; the
   NHL quote shard carries p1-p3 rows; the next `predictions_<date>.csv` has a non-empty `period_pmfs` and the
   freeze file exists; the NHL board payload carries `period_display.rows_shown > 0`.

## Handed off (leads)

- execution owner: Kalshi `KXNHL1P/2P/3P` (+SPREAD/TOTAL) registration and "period" in the catalogue's segment
  regex. Registering a venue for period lines IS a betting change (it makes them placeable).
- board owner: render `display_prob_over` in the pregame model cell for display-only rows (today the cell reads
  `model_prob_over` only), clearly marked unmeasured.

## 2026-12-10 ~11:45 PM CST: interim look (NOT the pre-registered read) + a grader fix

- **Grader fix.** `nhl_period_grade.py` read only `book_quotes/<date>.jsonl`. The fleet gzips past days to
  `.jsonl.gz`, so every older day graded as silently EMPTY. First run 12-08..12-10: 12-10 only (11 games). It now
  reads `.jsonl.gz` too and counts a `no_book_quotes_file` refusal when neither file exists. The test is in
  `tests/test_nhl_period_grade.py`. Scoring is unchanged. This IS the grader the pre-registered read uses; without
  the fix, the 12-23 read would have graded only its last day.
- **Load day.** L = 12-08 (LOAD YES 12-07, item Y). Pre-registered window: slates 12-09..12-22, read on or after
  **12-23**. A read on 12-11 is not a valid look.
- **Interim, descriptive only** (12-08..12-10, 24 games, 198 obs, fleet copy, frozen first writes):

  | cell | dBrier vs market | CI95 | w* |
  |---|---|---|---|
  | all | +0.0064 | [+0.0014, +0.0113] | -1.7 |
  | h2h | +0.0083 | [+0.0028, +0.0139] | |
  | spreads | +0.0072 | [-0.0002, +0.0153] | |
  | totals | +0.0041 | [-0.0063, +0.0138] | |
  | p1 | +0.0084 | | |
  | p2 | +0.0037 | | |
  | p3 | +0.0072 | | |

- **Reading.** Already losing to the market, and w* < 0: where the model disagrees with the books, the books are
  right. This matches the 12-09 under-bias read (model P(over) 3-7 pp below books in every period).
- Period lines stay display only. No betting proposal is in prospect unless the 12-23 read says NOT_LOSING.
