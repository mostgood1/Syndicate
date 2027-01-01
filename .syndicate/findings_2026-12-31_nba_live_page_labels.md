# /nba live-game page: five findings from the 12-31 UX walk (nba owner; display fixes in the PR, rest written up)

1. **Pregame sim block unlabelled on a live game.** Fixed (display): a started game now shows "Live projection: <rail read> (age)"
   above "Before the game: <pregame sim>". The live read is the native re-sim lane merged on `game.gameLens` (the rail's source),
   shown even when old, with "stale" past 180 s. No lane = "Live projection: none yet".
2. **Three win chances (rail 65%, lens 60%, home 40.3%).** The lens's "SAS ML model 60%" and its "home win 40.3%" are the same
   number (1 - 0.597): `liveMoneylineHomeProb(signals.ml)`, computed in the browser by `computeLiveGameLens`, the "page formula".
   The rail's 65% is the re-sim lane (`gameLens[0]`, source live_resim). So the gap is two different models, not timing.
   Display fix: the lens full-game row now says "Page estimate. Rail (re-sim): SAS 65% ... (Ns old)".
   NOT changed (would change the ML/ATS/total signals and their classes): the existing default-off switch
   `SYNDICATE_NBA_CARDS_RESIM_NUMBERS` (blueprints/nba.py) makes the page use the re-sim lane's numbers, which is the "one live win
   chance". Its docstring: the page formula scored ~0.03 Brier worse than the live market from Q3 on. Turning it on is a
   config change on the web role; it changes which live signals the page shows, so it needs Amyn's yes.
3. **"MARKET 0.0%" on a live game.** Fixed in 630 (a null baseline was read as 0). Live rows now show "-".
4. **"No board pick" while the board has live rows.** `board_game_picks.board_tile` reads only PREGAME lines (`_is_pregame`).
   Display fix: on a started game the tile says "No pregame pick for this game. Live rows are on the Betting Board."
5. **Board rows "SIM, PREGAME" / "NO SIM VIEW".** Read-only from `book_grid_inplay_2026-12-31.json` (18:16Z), SAS@CHA cards: the
   Q1 rows carry `projected` -2.79 / 51.47 and the 1H row 103.79, which equal the PREGAME smart-sim segment means (-2.79 / 51.47 in
   smart_sim_2026-12-31_CHA_SAS.json), with `sim_view: unpriced`, `sim_unpriced_reason: live`. 116 h1, 76 q1 rows for this game are
   like that. By design (#762) NBA segment rows are display-only and never priced. The live re-sim DOES publish segment
   histograms (`nba/live_resim._segments`, q1..q4, h1, h2) and `board_enrichment` builds per-segment indexes for NBA, so a live
   view exists in principle; the rows here still show the pregame means, so either the segment join found no live block or the
   snapshot was not current. I could not read which: the live re-sim file is not on disk (keyvalue store). There is no q1 moneyline
   row in the grid for this game at all (only totals and spreads), so "NO SIM VIEW" on the q1 h2h is a row the sim never offered a number for;
   the live segment blocks hold margin histograms from which a q1 win chance could be read, but no code does that today.
   Not changed. Next read: the live snapshot through the app's own API.
