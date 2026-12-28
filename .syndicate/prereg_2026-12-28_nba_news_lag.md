# Pre-registration: does DraftKings lag a late NBA "Out"? (basketball owner, 2026-12-28)

Written before any NBA result was computed. Saved data only; no spending; nothing loaded on the live side. Pattern: `.syndicate/prereg_2026-12-28_news_lag.md` (NFL). Request: Amyn via coordinator, "NBA and college basketball should be the priority. We need edges."

## What we hold (checked by counting files and timestamps, no outcomes read)
- News: `data/news/nba/injuries/<day>.jsonl`, ESPN injury changes (new / changed / cleared), `captured_at` every ~10 minutes since 2026-10-13, with `source_updated_at` on new rows. Time resolution of "news seen" is therefore up to 10 minutes late, and ESPN itself may lag the team and the beat writers.
- Prices: `nba_source/tracking/book_quotes/<day>.jsonl[.gz]`, DraftKings per-player points / rebounds / assists / PRA props and full-game spread, total and moneyline, `captured_at` and `book_updated_at`, change-only rows. Fanatics lists full game only and no NBA player props, so DraftKings is the price.

## Population (fixed now)
ESPN NBA injury events with `event` new or changed, `status` Out (Doubtful is a separate, descriptive row), previous status not Out, Doubtful or Injured Reserve, `captured_at` T between 30 minutes and 3 hours before tip, 2026-10-13..12-27 games. The player is a regular: his highest DraftKings points line in the game's quote log before T is 14.5 or more. One event per player per game; first event counts. The 12-26 Portland-Washington game is excluded from every NBA window in this lane.

## Rules
**P (teammates' props).** Affected = same-team teammates (not the news player) with a DraftKings points, rebounds, assists or points+rebounds+assists line quoted both before T and within 20 minutes after T. Action: buy the OVER at the first DraftKings quote at or after T (price p_T, no-vig over chance q_T from the pair at that moment). Close = last quote before tip (q_close). Control = every same-market over in OTHER games at the same hours-to-tip, to net out drift that is not about the news.
**G (game lines).** At the first DraftKings full-game quote at or after T: the news team's spread, and the game total. Metrics: the spread move against the news team from that quote to the last quote before tip (points, positive = the line had not caught up), and the total move (negative = the line fell, i.e. an under was available); each against the same measure for all other games at the same hours-to-tip (random side for the spread). Bets: the other side of the spread at p_T, and the under at p_T.

## Metrics and pass mark (fixed now)
For P: (A) CLV = q_close - q_T in points, affected minus control; (B) over hit rate minus q_T; (C) return per unit at p_T (outcomes from ESPN box scores; a player who did not play is a void). For G: (A) the move above; (C) return at p_T. Intervals: bootstrap by game, 2,000 draws, seed 20281228.
**Pass** needs all of: at least 150 affected prop-lines from at least 40 news events (P) or at least 40 events (G); mean CLV difference at least +1.0 probability point (P) or +0.5 points (G) with the 95% interval above 0; (B) and (C) point estimates above 0; Benjamini-Hochberg q = 0.10 over the 3 primary reads (P-A, G-spread-A, G-total-A). Fewer events than the minimum is "not enough data", never a pass. Anything between is "no evidence the line lags". Splits (Out vs Doubtful, hours to tip, market) are descriptive only; any other cut is labelled exploratory.

## What it cannot rule out
News seen up to 10 minutes after ESPN posted it, and ESPN itself may be minutes behind the team or the beat writers. A lag under about 10 minutes, or a move that happened before ESPN's capture, is invisible here. A pass would only show a lag longer than that, and a failure only shows no lag at the 10-minute scale. Game-day inactive lists with a time are not recorded, so only the Out reports ESPN posts are tested.
