# NFL live player props: rest-of-game model vs the in-play market (2026-12-11, football-owner)

Read-only research on the fleet's data. Scripts and outputs in `C:\SyndicateProd\research\nfl_liveprops\`
(`quotes.py`, `fit.py`, `fit2.py`, `fit.out`, `fit2.out`). Betting change: no. Nothing loaded.

## Population (stated, per CLAUDE.md coverage rule)
- States: `nfl_source/live_prop_capture/*.jsonl`, quarter-boundary player lines, 10-02..12-08: 17,566 rows, 145 events.
- Finals: `reports/nfl_source/api/player_box_final/player_box_e*.json` (242 events). 12,257 capture rows have no final.
  The archive carries pass/rush/rec yards and TDs but NOT receptions, so receptions are not graded.
- Lines: the prop quote log `nfl_source/tracking/book_quotes/2026_wk4..wk14.jsonl` (Over side, full game). The
  pregame close is each book's last quote before kickoff, median across books. The in-play line is the median per
  5-minute bucket after kickoff.
- Joined: 4,808 player-stat-quarter states. Halftime with an in-play quote: 2,019 (114 events).

## Pregame-only check: the weekly props CSV is NOT a pregame line
`fetch_nfl_oddsapi_props_local.py` keeps games in scope for 4.5 h after kickoff (`ODDS_API_LIVE_LOOKBACK_HOURS`),
and the week CSV is rewritten every refresh. Same game, CSV median against the quote-log close: n=358, mean |diff|
3.18 yd, and 20.7% differ by 5 yd or more. **Anything that uses `oddsapi_player_props_<s>_wk<w>.csv` as a pregame
line is partly on in-play lines.** The first fit (`fit.out`) used it, so it is superseded by `fit2.out`.

## Result: the in-play market beats every candidate; no build
1. Rescale R0 = actual + close x remaining fraction. At halftime against the in-play line, MAE R0 18.24 vs
   market 13.25, d +4.99 [+4.27, +5.70] (game-clustered bootstrap). Every stat is worse:
   pass +11.28, rush +3.96, rec +4.35. R0 is biased low (final - R0 +2..+12 yd).
   When R0 disagrees with the market by 5 yd or more, its side hits 46.6% [43.5%, 49.7%] (n 1,209), below the coin.
2. A fitted R1 (OLS on line, pace, |gap|, leave-one-week-out; first fit) never beat R0. The pace weight is about 0.
3. First-half surprise against the close (more than +/-25%) does not predict the final against the in-play line.
   Hot: 47.2% over [42.6, 51.8]. Cold: 46.5% [42.0, 50.9]. corr +0.013. The market absorbs it.
4. Over the in-play line hits about 47% while mean(final - live) is +5.3: the right skew is priced.

## Decision
- No display build of the rescale. It would show a number 5 yd worse than the market quote next to it.
  `syndicate/features/nfl/live_prop_projection.py` stays parked.
- NFL live yard props have no sim cell, and pricing stays off.
- Reusable harness: quote log x capture x final archive. Any future NFL live prop model grades against the
  in-play line here first.
- Owed elsewhere: have the final archive carry receptions, or no receptions cell can be graded.
