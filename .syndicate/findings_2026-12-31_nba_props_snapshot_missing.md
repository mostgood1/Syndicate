# NBA `cards_props_snapshot_<d>.json` is never written on the fleet (2026-12-31, nba owner; written up only, nothing changed)

**Fact.** `data/nba_source/data/processed/` on the fleet has `props_recommendations_<d>.csv` and
`props_recommendations_top_by_game_<d>.json` for 12-31 but no `cards_props_snapshot_<d>.json` and no
`recommendations_slate_<d>.json`. (Same root cause as the 2026-12-09 lane note.)

**Which job.** refresh-worker, `scripts/refresh_nba_oddsapi_props.py`, the export block around line 4640 that calls
`_export_cards_props_snapshot` (line 4665, builder `_build_local_cards_props_snapshot_artifact`, line 1403) and
`_export_recommendations_slate_snapshot`. That whole block is inside `if not reuse_local_processed:`. On the fleet the
job writes straight into the processed root, so `reuse_local_processed` is True and the block never runs.
`top_by_game` escaped this because of the `elif _local_top_by_game_enabled()` branch (env `SYNDICATE_NBA_LOCAL_TOP_BY_GAME`,
default off, on in prod). The fix has the same shape: an `elif` branch, default off behind its own env key, that builds the
snapshot (and the slate) from `props_recommendations_<d>.csv` in place.

**What reads it.** `syndicate/features/nba/cards.py` (`_artifact_paths["props"]`; the /nba card's `prop_recommendations`, the
`props_index` handed to `build_basketball_market_board` at ~line 2703), `nba/archive.py`, and `home.py` / `ask` through the
card's `prop_recommendations`. So turning it on changes what the NBA props board and the home candidate list are built from.

**Does turning it on change a bet?** Not proven either way. It adds rows to display and board surfaces; I have not traced
whether any bet or stake path takes its props from the board or the home candidate list. Treat it as a possible betting
change until that is traced: land it default-off, and turn it on only in a betting-change window (next 01-05) with Amyn's
load yes. PR 630 meanwhile shows the `top_by_game` plays for games not yet started, display only.
