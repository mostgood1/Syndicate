# Which paths act on our model edge in NFL / NHL / NBA / NCAAF game lines, and a default-off cell switch (decision-engine, 2026-12-24; betting change: no, default off)

## Evidence
Pregame number adds nothing beyond the close: NFL totals (PR 389), NHL ML/total/puck line (PR 393), NBA (PR 397 findings), NCAAF spread/total/ML n=578, worse than the close (PR 402). NBA live props add nothing to the book price (nba props findings 12-23).

## Paths that act on model edge (all in `syndicate/features/shared/portfolio_commit.py`)
1. SIZING: `_sizing_model_edge` feeds `sizing_inputs_from_row`; basis recorded as `sizing_basis=model_edge`.
2. RANKING: sim term in the Layer 2 score (`_SCORE_SIM_WEIGHT` 0.125, capped 1.5 EV pts) decides which side ranks, so Suggested picks and the Bet slip can rest on it. The switch below does NOT change ranking; a ranking hold is a separate betting change (not built).
3. Live orders: takers are paused (`SYNDICATE_LIVE_MAKER_ONLY=on`); only the Kalshi maker pilot and exits place live orders. The pilot posts on existing live-plan positions, so it inherits (1) and (2).

## 14-day paper ledger (12-10..12-24, `execution_ledger_archive/orders_2026-12.jsonl`, 301,917 rows, ALL paper; 31,918 `suggested_only`)
Rows / $ staked, pregame, `sizing_basis=model_edge` (rows with `market_fair` are already price-based):
nba spreads 2314 / $9,666; nba totals 2949 / $13,639; nba h2h 137 / $969; nfl h2h 304 / $2,169; nfl spreads 97 / $266; nfl totals 68 / $226;
nhl h2h 35 / $163; nhl totals 17 / $53; nhl spreads 6 / $19; ncaaf h2h 38 / $437, spreads 126 / $421, totals 12 / $43 (still being created on 12-23/12-24, bowls included).
NBA in-play props: 689 / $2,196. Pregame props are NOT in this switch (separate evidence).
**Live (real-money) rows are not on disk**: the live ledger is the Redis document, which this session cannot read. Live counts and stakes need a dump from fleet-ops.

## Switch
`SYNDICATE_PORTFOLIO_MODEL_EDGE_OFF_CELLS=<sport:family,...>` (families prop/totals/spreads/h2h). Absent = byte-identical. A listed cell sizes on market fair (price difference), still admitted pregame, refused in play. Tests: `tests/test_model_edge_off_cells.py` (off identical, off != on, other cells untouched, garbage admits nothing, in-play refused).

## 01-05 LOAD YES entry (needs Amyn's typed LOAD YES, window 08:00Z-13:00Z)
- Role: `REFRESH_WORKER__` and `LIVE_ODDS_WORKER__` (wherever portfolio_commit runs); code PR required first.
- Key: `SYNDICATE_PORTFOLIO_MODEL_EDGE_OFF_CELLS=nfl:totals,nfl:spreads,nfl:h2h,nhl:h2h,nhl:totals,nhl:spreads,nba:spreads,nba:totals,nba:h2h,ncaaf:spreads,ncaaf:totals,ncaaf:h2h`
- Expect: `sizing_basis=model_edge` rows in those cells go to 0; stakes there follow price difference only; paper stake in cells drops.
- Undo: remove the key and restart the role (or set it empty).
- Betting change: yes at load.
