# NFL pregame player props, 2026 in-season grade against the PREGAME close (2026-12-11, football-owner)

The harness is `scripts/backtest_nfl_lines_props.py --seasons 2026 --parts props`, run read-only on the fleet's data:
- nflverse pbp_2026 (12-10) and the fleet book_quotes log, weeks 4-14;
- production env: PPG ratings and segment distributions on, every other knob absent;
- the PR 273 branch, f80fd1a6d.

Full table: `C:\SyndicateProd\research\nfl_liveprops\bt_out\backtest_2026_props_pregame.md`.

**The quote fix was load-bearing.** The harness takes the LATEST snapshot as the close. The in-season log keeps
capturing after kickoff, so with no filter, 1,714,256 of 2,098,000 prop quotes (82%) were in-play. After the filter,
383,732 remain. Any 2026 run of this harness before f80fd1a6d graded against in-play lines.

## Population
- 10 weeks, 145 games.
- Drops are counted: game not completed 23,041; player unresolved 2,308; one-sided excluded 1,649; and others (in the .md).

## Result: every yard and count market LOSES to the de-vigged pregame book; nothing beats both baselines

| market | rows / games | dBrier vs book [95% CI] | model mean bias |
|---|---|---|---|
| passing_yards | 20,762 / 141 | +0.0546 [+0.0308, +0.0832] | -11.9 yd |
| rushing_yards | 23,580 / 145 | +0.0215 [+0.0095, +0.0341] | -3.4 yd |
| receiving_yards | 50,700 / 145 | +0.0139 [+0.0074, +0.0206] | -2.6 yd |
| receptions | 13,098 / 145 | +0.0144 [+0.0067, +0.0219] | -0.13 |
| passing_attempts | 3,263 / 141 | +0.0260 [+0.0036, +0.0468] | -1.2 |
| rushing_attempts | 4,180 / 144 | +0.0317 [+0.0168, +0.0484] | -0.76 |
| passing_tds | 2,288 / 141 | +0.0034 [-0.0081, +0.0150] (no difference) | |
| interceptions | 1,584 / 141 | +0.0033 [-0.0027, +0.0095] (no difference) | |
| anytime_td (two-sided rows only) | 736 / 100 | **-0.0105 [-0.0240, +0.0022]** (no difference, leans better) | |

- MAE against the book LINE is worse in every market, e.g. receiving yards +1.11 [+0.68, +1.59] and passing yards
  +12.0 [+7.4, +17.4].
- The model's game-context term is about 1.0 (dMAE vs own average is about 0), so the model is effectively the player's
  own as-of average.

## Decision
- No pregame NFL yard or count prop cell for Sunday, which confirms the 10-03 verdict (six of six lose) on 2026
  in-season data.
- The consistent low bias (-2.6 to -11.9 yd) is a level problem, but fixing the level alone cannot close gaps of
  +0.014 to +0.055 in Brier.
- Watch: anytime TD leans better than the two-sided book, CI just straddling 0, n 736 / 100 games. It is not a cell,
  and it is worth a re-read at the season end (weeks 15-18 add about 60 games).
