# NCAAF pregame spread, total and moneyline vs the close (owner ncaaf-games, 2026-12-24, read-only, betting change no)

Question: does our pregame number carry information the close does not, and is a page edge built on it supported?

## Coverage (printed before any statistic)
- Closes: the LAST DraftKings and Pinnacle quote captured before kickoff, per event, from the fleet's `ncaaf_source/tracking/book_quotes/*.jsonl.gz`, 2026-10-01..12-23 (the fleet only holds quotes from 09-30, so weeks 2-4 are absent). 589 events with a close, all 589 matched to a final (`games_2026*.json.gz`), 578 with a pregame sim.
- Sims: `sim_history` snapshots stamped before kickoff where they exist (165 games, weeks 11+), else the weekly `smartsim2_projections_2026_wk<N>.csv` (rating_source is "through wk N-1" in the files read, so no result enters a week-N number; a weekly file may have been rewritten after kickoff, which is the one leak I could not exclude).
- Population: FBS vs FBS, n=578, weeks 1 and 5-15 (week 1 is a few early games) plus 18 postseason games. Bowls are **18 games**, too few to read on their own: the bowl read below is the regular season's.
- Script: `scripts/read_ncaaf_pregame_vs_close.py` (extract, then grade). Game bootstrap, 2,000 draws, seed 7.

## Result (close = DraftKings; Pinnacle within 0.05 on every figure)
| market | n | MAE sim | MAE close | sim - close [95%] | w* (final = close + w*(sim - close)) [95%] |
|---|---|---|---|---|---|
| margin | 578 | 12.77 | 11.86 | **+0.90 [+0.49, +1.31]** | +0.05 [-0.20, +0.28] |
| total | 578 | 13.97 | 12.33 | **+1.64 [+1.12, +2.13]** | -0.10 [-0.25, +0.06] |
| home win (Brier) | 576 | 0.2041 | 0.1923 | **+0.0118 [+0.0030, +0.0206]** | +0.07 [-0.24, +0.39] |

- Our number is worse than the close on all three, with intervals that exclude zero, and the weight it earns beyond the close is zero within noise (every w* interval spans 0 and sits below 0.4). Same verdict as the NFL total read (PR 389) and the 10-02 NCAAF backtest, now on the 2026 season's own closes.
- Home win: sim mean 0.531 vs close 0.562 vs home actually won 0.569. We under-rate the home side.
- Splits (not decision-bearing): weeks <=8 margin +1.53 [+0.86, +2.19], total +1.52; weeks 9+ margin +0.37 [-0.12, +0.85], total +1.86 [+1.22, +2.54]. The margin gap is closing late in the season; the total gap is not. Neutral-site 23 games: too few.

## What changed
`ncaaf_game_line_label` (cheat sheets): "Not a bet. Our college football lines have been worse than the closing line this season." on every NCAAF full-game spread, total and moneyline row, at build and read time. Display only, on by default, `SYNDICATE_CHEATSHEET_NCAAF_GAME_LINE_LABEL=off` restores. No row, EV, stake or pick moves. Same shape as the NFL label in PR 389.

## Not done
- The /ncaaf cards page and the board's Suggested rows show the model edge too (shared `game_cards_board.html` + `board_game_picks`). Not touched: that page is shared with NFL, and its edge is already capped at 15 points and sized on price (`[ncaaf-sim-view-coverage]`). A hold on those rows would be a betting change; left for Amyn's window.
- The 01-05 forward read can test whether the late-season margin improvement holds on bowls.
