# NCAAF lined props: the under side at the best available price -- PRE-REGISTRATION (2026-12-23)

Owner: ncaaf-props-owner. Written BEFORE any under-side outcome was read. Betting change: no (research; no code loads).

## Why
Over side lost to the de-vigged consensus in all five lined markets by 1-5 points
(`findings_2026-12-23_ncaaf_lined_props_vs_market.md`). That is a lead, not a result: the under side's true gap is probably larger,
because DNP voids drop would-be unders. Amyn bets by hand at DraftKings and Fanatics, so the price is what a person could
actually take, not the consensus.

## Population and unit
- Markets: Receiving Yards, Rushing Yards, Receptions, Passing Yards, Passing TDs (Passing Attempts only if the shards carry it).
- Unit: one quoted player-game-line (player, game, market, line). Source: the old fleet book_quotes shards + reconcile
  parts for weeks 1-15 (frozen 12-22 08:38Z), outcomes from ESPN box scores as in `study_lined.py`.
- Price: the BEST under price across all books quoting that exact line at the LAST snapshot before kickoff (per unit, one price).
  Also report the price at the FIRST snapshot as a sensitivity. DraftKings / Fanatics-only prices reported separately.
- Push (stat == line): refunded, excluded from ROI, counted.
- Voids: a quoted player with no box row in any category is a DNP. Primary: DNP unit is excluded (books void it). Sensitivity:
  count it as a LOSS for the under (worst case). Both reported, with void counts per cell. A cell qualifies only if it does so under BOTH.

## Statistics
- ROI per unit staked at the best price, with a game-clustered bootstrap 95% CI (10,000 resamples, seed 20261223).
- Paired difference vs fair: (under outcome - de-vigged consensus under probability), same clustering.
- Cells: market x price band (<= -130, -129..-111, -110..+110, >= +111). Every cell is its own decision; no market is dropped wholesale.

## This season only SHAPES the rule
Weeks 1-15 decide a frozen candidate rule (market, price band, any line filter). It is not graded on those weeks. The rule is committed
to this file as an addendum before the test is read. TEST = the bowls (12-19 onward, read after the last bowl) and the 2027 regular
season. A rule is `eligible` only if ROI lower CI > 0 on the test under both void rules and at least 100 units. Nothing eligible means
nothing changes and the market stays the anchor.

## What it can change
Only a displayed signal (an under lean in cheat sheets) or a skill entry on PR 328. Either is a betting change: a window and Amyn's LOAD YES.
## Credits
No new odds pulls: old-fleet shards only.
