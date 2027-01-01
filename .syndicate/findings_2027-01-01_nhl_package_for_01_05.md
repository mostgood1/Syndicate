# NHL hockey package for the 01-05 window (three switches, all OFF)

Lane `nhl-live-period-state`. Betting change: **yes, when turned on** (it changes our served win chance and so which bets clear our bar). Nothing is loaded by this PR: all three switches default off and the served number is byte-identical with them off (`tests/test_nhl_package_switches.py`).

## What Amyn is asked to decide
A typed LOAD YES or NO for the package in the 01-05 window (2027-01-05 08:00Z-13:00Z), or for any of the three on their own. Each is a separate env key, so each can also be loaded alone.

## The three switches, in plain words
1. **Back-to-back terms** (`SYNDICATE_NHL_REST_B2B_TERMS`). A club that played yesterday scores about a third of a goal less against a rested opponent; the home club's tired version is worth -0.32 goals of margin, the away club's +0.33 to the home side. Taken from 5,720 games over five seasons. Who played yesterday is read from yesterday's predictions file, so a postponed game would be misread as played (rare). Travel, time zone, three-in-four and rest-day gap did not show a clear effect, so they are not in.
2. **Tie rate** (`SYNDICATE_NHL_TIE_RATE_MULTISEASON`). Our model sends 25.5% of 2026-27 games to extra time; five seasons say 22.3% (2025-26 alone was 24.9%, 2026-27 so far 21.1%). The switch moves the model's regulation-tie weight from 0.7539 to 0.47, which gives a model rate of 22.3%. It lowers totals by about 0.006 goals and moves win chance by 0.06 points on average.
3. **Overtime winner** (`SYNDICATE_NHL_OT_WINNER_STRENGTH`). Today extra time is a coin flip. In 853 real 3-on-3 overtimes the stronger side wins more often (slope +0.479 per goal of strength, home edge +0.162 logit); shootouts (about a third of extra time) are a coin flip. The switch uses the served goal margin as strength, with the shootout share held at 50%. About +1 point on a moderate favourite's moneyline.

## Combined test on the 459 games (2026-10-07..2026-12-13; 12-14 onward never read)
Method: rebuild each game's un-anchored goal rates from the saved row so the switches-off run reproduces the saved raw number (max miss 0.6 points), then run the producer's own `predict_game` with the switches off and on, same seed. Script `scripts/nhl_package_combined_test.py`. Coefficients were fit on 2021-22..2025-26 (overtime on <= 2025-26), so 2026-27 is out of sample. No pass mark was written for the combined test in advance; the pre-registered per-part results below still stand and are the honest ones.

- **Win chance, our raw number:** average +1.0 points toward the home side (home win chance 51.9% -> 52.9%; the close averages 53.2%, actual 50.8%). 120 of 459 games move 2 points or more, 263 move 1 point or more. Back-to-back alone: 73 games, all 2 points or more, none smaller. Overtime winner alone: 42 games at 2+. Tie rate alone: none.
- **Brier vs results (raw):** off 0.2313, all three 0.2288, close 0.2281. Change vs off -0.0025 [-0.0045, -0.0003]; vs the close +0.0007 [-0.0028, +0.0041] (cannot tell apart from the close). Each alone vs off: back-to-back -0.0008 [-0.0023, +0.0007] (cannot tell, as in Stage C), tie -0.0004 [-0.0006, -0.0002], overtime winner -0.0014 [-0.0024, -0.0004]. Back-to-back games only (94): -0.0059 [-0.0152, +0.0034].
- **Served number (35% blended to the book):** 131 of 459 games move 2+ points, mean +0.85. Brier vs results is NOT reported: the saved rows carry late odds, so anything blended with them looks better than the close by construction.
- **Totals:** the package moves the model's mean total by -0.007 goals (6.202 -> 6.195; actual 6.355, bias -0.15 [-0.36, +0.06] either way). Over/under log loss 0.6959 -> 0.6969 (no change). The package is a win-chance change, not a totals change.
- **Today (2027-01-01, 5 games):** 1 of 5 moves 2+ points: Minnesota at Pittsburgh, Pittsburgh on a back-to-back, served Pittsburgh win chance 39.5% -> 34.9%. The other four move under 1 point.

## Way back
Unset the env keys (they are read each build; an env change needs the fleet's drained restart, so say which keys in `deploys.md`), then the next build returns the saved number. Revert rule: read at 150 back-to-back games or 2027-03-01. Turn the back-to-back terms off if Brier on back-to-back games is not better than without; turn the tie rate and overtime winner off if overall Brier vs results is worse than off. Log each load with `betting_change.py add --kind yes`.

## Not in the package
Empty-net goals (test not done), top skaters out, backup goalies (wait for the goalie log, ~02-10).
