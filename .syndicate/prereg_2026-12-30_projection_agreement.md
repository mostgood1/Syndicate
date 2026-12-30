# Pre-registration: does the board's own projection matter for its suggested props?
Written 2026-12-30 before any outcome of the joined rows was read. Requested via the coordinator (PR 583 audit, section "Suggested bets that go against our own projection"). Owner: Evaluation. Read-only; changes nothing.

## What I found before registering (coverage only, no outcome field read)
- The board's candidate files (`layer2/order_candidates/order_candidates_<date>.json`, 12-07..12-21) hold no NBA or NHL rows at all (the saved copy carries NFL, NCAAF and soccer), and only 102 NFL props flagged suggested. So the board's own `projection.projected` is not stored for NBA/NHL on those days.
- The stored projection that exists for all three sports is the cheat-sheet row's `projected` (`cheatsheets/<sport>/<date>.json`, as saved that day; each row carries event_id, player, market, side, line). I use it and say so: it is the sheet's projection, not read off the board's file. Where both exist (NFL) I report how often they agree before using it.
- Of the grader's graded player-prop rows 12-07..12-21, pregame rows with a stored numeric projection on the same date, event, market, player, side and line: NBA 983 of 3,562, NFL 324 of 740, NHL 239 of 718. Live rows: 401, 143, 7 (secondary only: the stored projection is pre-game).

## Rule (fixed now)
- Rows: the suggested-set grader's per-bet rows (`suggested_set_state.json`), board dates 2026-12-07..2026-12-21 only; 12-22 onward never read. NBA, NHL, NFL; player props with a numeric line (anytime-TD style yes/no markets excluded, counted).
- Projection: the sheet row's `projected`, same date/event/market/player/side/line. Gap = (projected - line) x (+1 over, -1 under). AGREE: gap > 0. AGAINST: gap < 0. Gap = 0 or none: excluded and counted.
- Size, in share of the line (line under 1 counts as 1): under 5%, 5-10%, over 10% of the gap, inside AGREE and inside AGAINST.
- Grade: 1 unit flat at the row's recorded price (the grader's pnl). Second grade at Fanatics' price: only rows where the quote log has Fanatics quoted for the same bet at the sighting (price in force, any age; age <=120 s also shown); NHL and NFL props are not in the quote log, so this record is NBA-mostly and says so.
- Primary: pregame rows. Live rows secondary.
- Interval: game-clustered bootstrap, 2,000 draws, seed 20261231, 95%.
- Verdict on the difference (AGREE return minus AGAINST return, bootstrapped over games): "DIFFERENCE" if the 95% interval excludes 0 with at least 100 games on each side; "NO DIFFERENCE" if it includes 0 with at least 100 games on each side; otherwise "TOO FEW" (said plainly). Size splits and by-sport cuts are descriptive, with no verdicts.
- Seen-data note: 12-07..12-21 is inside the month whose cells were already read for the board-record check; this is a different split of the same rows, one primary comparison, and the size splits are exploratory.
