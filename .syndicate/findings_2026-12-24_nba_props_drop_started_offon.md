# PR 375 (SYNDICATE_BASKETBALL_PROPS_DROP_STARTED) off vs on, on real files -- area `nba-props`. Betting change: no (read-only replay).

Method: `_compute_props_edges_file_only_local` from PR 375's branch run in-process on copies of the fleet's own
`oddsapi_player_props_<D>.csv` + `props_predictions_<D>.csv` (read via syndicate-ro), env key absent / `off` / `on`, same code and
calibration files (`nba_prop_book_blend.json`, `nba_prop_calibration.json`).

## 2026-12-23 raw file read at 00:22Z (mixed: some games started, some not) -- the usable replay
| | rows | in-play rows (snapshot_ts >= commence_time) | top 25 by edge in-play | max edge |
|---|---|---|---|---|
| key absent | 30,055 | 5,354 (17.8%) | 12 | 0.300 |
| `off` | identical to absent (DataFrame.equals True) | | | |
| `on` | 24,701 (11,926 raw quote rows dropped, 60,186 kept) | 0 | 0 | 0.173 |
- Off is byte-identical to today. On removes every in-play row and no other row's identity: 0 `on` rows missing from `off`.
- Edges on surviving rows move by up to 0.026 (the de-vigged consensus changes when in-play quotes leave it). That is the intended effect.
- 12 of today's top 25 edges were in-play quotes; with on, none, and the best edge falls 0.300 -> 0.173.

## 2026-12-21: the file cannot replay a mixed day
The raw CSV on disk is the LAST capture (snapshot_ts 02:33Z..05:49Z 12-22, all after the 00:10Z first tip): all 2,082 rows are in-play, so `on` drops all of them.

## RISK to fix before loading
With `on`, once every game of the date has tipped the raw file has no pregame quote, `odds` is empty and the function raises
`ValueError: No edges computed ... (missing odds or predictions)` (basketball_props_edges.py ~L212; reproduced on 12-21). Off keeps producing
edges from those same quotes. A late refresh would therefore error where it used to write a file. Check the caller's handling (does a failed
run keep the earlier edges/top-plays file?) and prefer returning an empty edges frame for this case before the window.
