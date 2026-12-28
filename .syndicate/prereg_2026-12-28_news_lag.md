# Pre-registration: does the DraftKings line lag football news? (written 2026-12-28 BEFORE any result was computed)

Question (coordinator, 2026-12-28): is there a window when the line has not caught up with football news, so that a bet at that moment beats the price? No new spending: only captures we already hold.

## What we hold, and whether it is frequent enough (checked by counting files and timestamps, no outcomes read)

| need | capture | cadence | verdict |
|---|---|---|---|
| prop prices over time | `nfl_source/tracking/book_quotes/<day>.jsonl.gz`, DraftKings / FanDuel / Fanatics, change-only rows with `snapshot_ts` | per event a snapshot every ~40 s before kickoff (median; 1,200-1,600 snapshots per game over ~160 h) and ~19 s in play (about 3 h after kickoff), since 2026-09-30 | enough for both tests |
| timed injury news | `data/news/nfl/injuries/<day>.jsonl` (ESPN: event new / changed / cleared, status, `captured_at`, `source_updated_at`) | polled every 5 minutes, since 2026-10-13 (weeks 6-16) | enough for the PRE-GAME test; the time resolution of "news seen" is 5 minutes, and ESPN itself may lag the team |
| game-day inactives with a time | none: the pack's inactives are not timed; our status file only began 12-28 | n/a | NOT answerable on past data |
| in-game player stats against the clock | `nfl_source/live_prop_capture/<day>.jsonl` (stats + `period`, `clock_seconds_at`, score) | checkpoints by game state, no wall-clock time | cannot be joined to the timed quotes (the quotes carry no game clock) |
| game clock against wall time | the live feed recording (from 12-28, `recordings/mon`) | per tick, from tonight only | too short for a test today |

So: the PRE-GAME news test can be run now. The IN-GAME role-change test cannot be run on past data; what to record for it is at the end.

## Test 1 (run now): a starter is ruled Out / Doubtful; do teammates' props lag?

Population (fixed now): ESPN injury events with status Out or Doubtful, `event` new or changed, previous status not already Out/Doubtful/IR, `captured_at` T at least 90 minutes before kickoff and at most 7 days before, game weeks 6-16 of 2026, player a regular (at least 4 targets a game over his last 3 games for a WR/TE, or at least 10 carries a game for an RB; QBs are not events). If the same player has several qualifying events in a week, the first counts.
Affected props: DraftKings Receptions, Receiving Yards (WR/TE/RB teammates of a WR/TE event) and Rushing Attempts, Rushing Yards (RB teammates of an RB event), both over and under quoted, same team, not the news player. One affected prop-line = player x market x line (lines within 1 of the main line only).
Action tested: buy the OVER at the first DraftKings snapshot at or after T (price p_T, no-vig q_T from the over/under pair at that snapshot). Closing = the last snapshot before kickoff (q_close).
Control: the same measures for every other over in the same game at the same T (players not on the news player's team, same markets), to net out any drift that is not about the news.
Metrics: (A) CLV = q_close - q_T in points, affected minus control; (B) over hit rate minus q_T; (C) return per unit staked at p_T. Confidence intervals: bootstrap by game (events can share a game).
**Pass mark** (all three, fixed now): at least 150 affected prop-lines from at least 40 distinct news events; (A) mean affected CLV minus control >= +1.0 point with the 95% interval above 0; (B) and (C) point estimates above 0. If the sample is smaller than that, the answer is "not enough data", not a pass. Anything between is "no evidence the line lags". Descriptive splits only (no tuning): Out vs Doubtful, report time (Wed-Fri vs Saturday vs game day), market.
No parameter above is changed after the first result is seen; any other cut I run is labelled exploratory.

## Test 2 (cannot run on past data): an early role change in play
Rule fixed now, for when data exists: at the end of Q1 and at halftime, a receiver whose pregame Receptions line was 3.5 or higher with 0 targets so far, or a RB whose Rushing Attempts line was 12.5 or higher with 3 or fewer carries so far (the two events are separate); action: buy the UNDER of that player's live prop at the first live quote after the checkpoint; pass mark: at least 150 events, under hit rate above the live no-vig under probability and return above 0 with the 95% interval (by game) above 0.
**What we would need to record** (append-only, no new paid calls): every 30 s while an NFL game is live, one line per player with wall-clock time, ESPN game id, period, game clock, both scores, and the player's targets / receptions / carries / attempts / yards (the same numbers the live box file already holds, which is overwritten each tick today), kept as `live_box_timeline_nfl_<date>.jsonl.gz`. About 4 Sundays (40+ games) give the sample. The 12-28 live feed recording already supplies score and clock against wall time, so it can serve as the clock join for the games it covers.
