# Data we need and do not have, ranked by how much it should help (decision-engine owner, 2026-12-26). Nothing is bought. For the missing-data thread.

Rank = my expectation of how much it improves the chance score (log loss on unseen games) per model. "Collector" is a proposal from `.syndicate/owners.md` areas; the missing-data thread decides.

| # | Gap | Helps | Free / paid | History | Proposed collector |
|---|---|---|---|---|---|
| 1 | Game state stamped on every saved live quote (score, clock, period) | all live models; every live test is blocked on it | free (worker already fetches it; PR 477, off) | none until loaded | live rail owner |
| 2 | Confirmed starters and inactive lists with a timestamp, 90 to 30 minutes before tip (NBA, NHL, NFL) | pregame props, game script (minutes, role) | free (official sources, ESPN) | NBA box scores back to 2019-20; timestamps only from 10-13 | the sport's games owner |
| 3 | Questionable/doubtful/probable status changes with timestamps | availability family | free (collector already runs, since 10-13) | 2.5 months | news collector owner |
| 4 | Live play-by-play with on-court players (foul trouble, blowouts, minutes) | live props and live games (NBA, NCAAB) | free (ESPN/NBA stats) | recent seasons available | nba-games owner |
| 5 | Live prop prices per tick with game state | live props model | free to record forward; paid to buy history | NBA from 12-25 only | live rail owner |
| 6 | Betting splits (ticket and money percent) | sharp-vs-public situation signal | paid (e.g. Action Network or Covers feeds) | paid history; none held | missing-data thread to price it |
| 7 | Officials/referee crews (NBA, NHL, NFL) | game script (pace, fouls, totals) | free (NHL gameinfo already collects officials) | NHL since 10-13; NBA/NFL history free from official sources | the sport's games owner |
| 8 | Weather use as a tested signal | NFL/CFB/MLB totals and passing props | free (collectors exist) | forecasts since collectors began; no outcomes joined | NFL/NCAAF owner |
| 9 | Prop closing lines for more seasons (NHL skaters, NFL, NCAAF) | pregame props fits where history is thin | paid (OddsAPI history; NHL skaters est. ~66k credits, NBA/WNBA/MLB 2025-26 and NFL 2023-25 already held) | see inventory | missing-data thread to price it |
| 10 | Soccer confirmed lineups and expected-goals data | soccer game lines | paid or free tiers vary | not held | soccer owner |
| 11 | Same-instant market grade for NHL live puckline | NHL live games | free (v6 recorder) | recorder window only | NHL owner |

## Which gaps can be filled free from sources we already use (for the missing-data thread)
- **#2 starters and inactives** (ESPN pregame and the NHL scratches already collected): free; timestamps need the collector to keep a snapshot per poll, not only the latest state.
- **#3 injury status changes with timestamps**: already collected every 10 minutes since 10-13; only the history keeping and a join are missing.
- **#4 live play-by-play**: ESPN play-by-play with wall-clock is already saved for 276 NBA games (`~/ledgers/nba_espn`); on-court lineups can be derived from the substitution text or the stints data in `~/nba_stints_root`.
- **#5 live prop prices**: already recorded (`~/ledgers/nba_q`, 15 million rows after tip); only the game-state join is missing.
- **#7 referees**: the NHL officials are already collected; NBA box scores already carry an `officials` column in `~/espn_nba_box`.
- **#8 weather**: collectors already run; needs outcomes joined and a test.
- **#1 game state on quotes**: the worker already fetches it (PR 477); needs the load.
Not free: #6 betting splits, #9 more prop-closing history, #10 soccer xG.
