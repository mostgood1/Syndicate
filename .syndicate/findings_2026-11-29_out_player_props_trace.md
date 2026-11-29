# Why the in-game out flag never reaches the out player's own prop cards (lane live-player-exit-gate, todo #814)

Code trace, 2026-11-29, from the Tyler Shough reading (deploys.md 19:43Z). The user asked for it ("Yes, trace it"). Read only: nothing changed, nothing loaded.

## Findings

1. **The out marker on props is written in one place**, `live_projection_join.attach_live_projections` (`syndicate/features/shared/live_projection_join.py:762-774`). It sets `projection.live_player_out=True` and `edge_unavailable_reason="player_out"` only for a grid row that MATCHES the sport's live re-sim prop index on (player, market, line).
   - A line the re-sim did not price gets no marker, even in a wired sport.
2. **NFL and NHL never run that join.** `board_enrichment.py:2265-2266` sends a sport in `_LIVE_PLAYER_ACTUAL_SPORTS = {nhl, nfl}` (`:2344`) that is not in `_live_prop_sports()` (`{mlb, wnba, soccer}` + nba when `_nba_live_priced()`, `:2619`, `:2713`) to `_live_player_actuals_for_sport` (`:2347`). That function writes box-score actuals and never reads `playersOut` (`live_player_actuals.py` has 0 `player_out` references).
   - So for NFL and NHL the out marker cannot exist, which explains Shough's 2 cards.
3. **The served card has no out field in ANY sport.** The marker lives in the row's `projection`. The `book_grid_inplay_*.json` `cards` carry neither `projection` nor `live_player_out` (key list read on the 11-28 NBA grid).
   - My probes and `grid_outlog.py` read `card["live_player_out"]`, a field that does not exist. The `lpo=None` in every earlier reading (NBA 11-27/28, NFL 11-29) is therefore NOT evidence that a card was unmarked.
   - The NBA conclusions still stand, because they rest on card ABSENCE (0 Turner cards) and the books' `last_seen_at`, not on `lpo`.
4. **Layer 2 seats them anyway.** The seating filter `layer2_board.py:6303-6321` drops a prop only when the INJURY feed's `player_availability.status` is OUT/SUSPENDED/INACTIVE. It never reads the live `playersOut` / exit hold.
   - So an in-game exit's props stay on the board in the opportunity lane, with live book prices. Shough's Interceptions 1.5 +130 and Passing TDs 0.5 -167 were seated at 19:42:06Z.
5. **The money path IS covered.** `portfolio_commit._refuses_key_player_out` (`portfolio_commit.py:533-565`) refuses a live prop row whose `player_name` is one the exit hold names (`NO:Tyler Shough:injured_in_play`). It uses the same `ExitHold` snapshot as the board.
   - So a positive-EV Shough prop would have been refused at commit. The gap is display and seating, not a bet.
   - Not yet read live: a `key_player_out` refusal of a PROP row (every one counted so far was a gameline).

## Fix shape (not done; seating changes what is Suggested, so treat as a betting change and load it in a window)
- Have Layer 2's seat filter also refuse a live prop whose player the `ExitHold` names (one check, the same source as the commit backstop).
- And/or run the exit-hold marking for NFL and NHL in `_live_player_actuals_for_sport`.
- Instrument: count `rows_player_out_live_seated` beside `rows_player_out_on_feed`, so the gap is readable from a log line rather than a hand probe.
