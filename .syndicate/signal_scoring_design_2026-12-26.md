# One shared signal score, version 2: design (decision-engine owner, 2026-12-26). Docs only; nothing is built or on.

Revised after Amyn's four additions (use all data and sims; a funnel page; the standing rule that price is never the reason; four models) and the coordinator's corrections. Companion files: `signal_scoring_inventory_2026-12-26.md` (what we record; version 2 below adds used/unused), `signal_scoring_gaps_2026-12-26.md` (data we lack), `signal_scoring_prereg_2026-12-26.md` (the test, registered, NOT run).

## The funnel
ALL POSSIBLE BETS -> OPPORTUNITY FOR BETTING -> PLACE THIS BET. Every priced line with a quotable book is in stage 1. Each stage is a stamp on the board row written by the worker; the web only reads it.

## Two scores, never mixed (Amyn's standing rule)
1. **Likely to be right** (a calibrated chance, not an edge). Built ONLY from the matchup, role, sims, scouting, availability and game state. **Price, consensus gap, book identity, fees and time to start earn no points here and cannot move a bet to Opportunity.** The market's no-vig fair may serve as the starting prior only where the prior is the sole way to keep the chance calibrated; it then earns no points and is labelled "prior".
2. **Has the price caught up?** The honest edge at the best bettable price, net of fee and normal closing drift (PR 413), against score 1. It gates Place This Bet (worst price to take); it never picks a bet.

Each signal is fitted on one question: **does it improve the chance on unseen games (log loss against the prior)?** That is separate from whether it makes money. A signal closed as "priced in" can still earn points here: the NBA minutes notes cut error 20-28%, foul trouble and blowouts improved live minutes, the NFL next-drive counts help.

## Four models, same output
**Pregame games, pregame props, live games, live props**, each with its own signals, fade times, points and record, fitted per sport where there is enough data, otherwise sport-pooled with shrinkage (stamped "borrowed from <sports>"). All four output the same two scores and the same stages, so the funnel shows them together or filtered. Pregame hands its setup score to live as the starting point; live signals then move it. If Amyn meant something different from these four, say so; this is my reading.

**One game script per game.** Game-line models write one script for the game (expected pace, total, margin, minutes by role). Prop models read it, they do not invent their own. Bets in the same game are tagged `game_group`; the funnel shows "same game" and flags a contradiction (e.g. a player-points over beside a game-total under, or two bets that need opposite blowout outcomes). Place This Bet allows one bet per game axis (the existing concentration rule R1) and refuses a bet that contradicts a placed one.

| Model | Sport | Have today | History | Missing | Build order |
|---|---|---|---|---|---|
| Pregame props | NBA | sim, scouting minutes notes (A pass, 20-28% error cut), NBA props 2025-26 backfill (370k lines graded), starters flag fix (off) | 2019-20..2025-26 box scores; props 2025-26 | pre-tip confirmed starters/inactives with timestamps, referee crew | **1st**: most graded history, the only signals that improved the chance (minutes) |
| Pregame props | NFL, NHL, MLB, NCAAF | NFL model loses on pass TDs and rush attempts; NFL props closes 2023-25; MLB props 2026 (90k lines); NHL props only since 2026-09-30 | thin except MLB, NFL | inactives, weather use, lineup | after NBA |
| Live games | NBA, NCAAB, NCAAF | live gameline model ties the market in NBA/NCAAB/NCAAF spreads and beats it in NCAAF totals (11-29); college men's spreads 36-40 min left; game clock on quotes (off) | live ledger since Oct | game state stamped on every quote (PR 477 off) | **2nd**: model has measured skill cells; time test exists |
| Live games | NFL | next-drive model (PR 477, off) beats yardage-only; graded on 149 games at DK/Fanatics prices, no edge | 2021-26 | in-game form adds nothing beyond pregame | later; helps the chance, not the price |
| Live games | NHL | puckline engine passes replay grade (upper bound, leaky inputs) | Oct-Nov | same-instant market grade | later |
| Pregame games | all | sims: model loses to market (NFL) or is unmeasured (NBA); soccer parity | pregame_lines since Oct | game-script outputs stamped | **3rd**: setup is mostly market + sim; hardest to add chance |
| Live props | NBA | live recorder from 12-25 (PRs 451/452), foul trouble and blowouts improve live minutes | 1 day | everything is new | **4th**: no history yet; record forward |

## Signals, fade, overlap, points (unchanged in spirit)
- Each signal: family, side, strength, read time. Points x exp(-age/tau). Starting tau (a prior, refit): live state 2 min, availability news 60 min, scouting notes until tip. State signals (cell record, role) do not fade.
- Families: availability, situation (rest, travel, role, coach), model/sim, live state, matchup. Inside a family only the strongest counts; across families add; per-game cap. Price and book are not families here.
- Points: log-odds contribution fitted on older games, shrunk to 0, checked on newer games, game-clustered intervals, Holm for the number of signal x cell x model tries (counted and written down). No evidence = 0 points; the signal is still shown as context.
- Planned signal: **live line jumps and pulled markets** (swings thread, being tested). It joins the live state family when its alert timing and false-alarm rate are known.

## Tier rules
- **Opportunity**: setup passes (the sims, matchup, role and scouting say the side is likely; the cell is not a measured loser) AND at least one fresh signal with points > 0 AND no disqualifier.
- **Place This Bet**: Opportunity AND >= 3 independent families agree AND that mix has a graded record at DraftKings/Fanatics prices (ROI lower bound > 0, >= 100 picks, >= 30 games) AND the price gate (honest edge after fee >= 0, quote fresh, price quoted) AND no contradiction in the game group.
- **Disqualifiers**: unclear injury, stale data, blowout risk, price gone, started/settled, cell tripped by `live_cell_gate`.

## How many bets reach each stage (one day of saved data)
Source: `opportunity_population`, 12-25 (every distinct line the board saw that day). Stage 1 = 49,298 lines. **Under these rules today: Opportunity = 0, Place This Bet = 0**, because no signal yet has fitted points (the test is not run) and no model is measured as beating the market. What that is made of:

| Sport / phase | Stage 1 | has a sim | measured loses to market | parity | sim unmeasured | no sim |
|---|---|---|---|---|---|---|
| NBA live | 15,938 | 15,463 | 0 | 0 | 15,463 | 475 |
| NBA pregame | 10,937 | 9,930 | 0 | 0 | 9,930 | 1,007 |
| NFL pregame | 7,666 | 7,061 | 6,576 | 242 | 243 | 605 |
| NFL live | 5,867 | 0 | 0 | 0 | 0 | 5,867 |
| Soccer pregame | 7,528 | 5,064 | 2,292 | 2,676 | 96 | 2,464 |
| NCAAF pregame | 1,362 | 940 | 0 | 0 | 940 | 422 |

Zero lines have a sim measured as beating the market. Setup-eligible (a sim exists and its cell is not a measured loser) is 29,590 lines, so the stage-2 ceiling if every signal fired is about 60% of the board, which is why the points must come from graded fits. After the fit I expect Opportunity in the low hundreds a day and Place This Bet at zero to a handful; I will report the real number from the registered test, including zero. (Counts are distinct lines across all sightings that day; one bet may appear under several books.)

## Funnel page
Three stage boxes with today's counts by sport, pregame and live, each stage showing how it has done on graded results (hit rate, ROI at DK/Fanatics, CI, n) so the funnel proves itself. Tap a stage: its bets, each with a one-sentence reason, its signals (fresh/old, points), "missing to move down" and "would drop it". Place This Bet shows book, worst price to take (where the honest edge reaches 0 after fee), stake (existing sizer), and an exit plan (existing exit rules: cash-out line and what triggers it). Worker stamps `signal_score`; Ask, Bet slip, parlay page and rail read it. Default off; first as a shadow stamp.

## Limits
Most matchup signals tested so far are not supported, Suggested realizes about 0, and Place This Bet may honestly be empty. Whether any of this beats the price is the second registered result, separate from whether the score ranks by hit rate.

## v2.1 changes (2026-12-26, after the coordinator's 04:08Z note and the first test)
1. **Live moves up the build order.** Live history exists without a clock stamp: `~/ledgers/nba_q` holds 283 NBA games (11-06..12-23) with live game and live prop quotes (14.98 million rows after tip, each with the book's own time), and 276 ESPN play-by-play files carry wall-clock time, period, clock and score per play, so game state joins afterwards. NFL live quotes: `~/ledgers/nfl_q`, 26 days from 10-04. New order: (1) NBA live games and live props (283 games, join quotes to play-by-play); (2) NBA pregame props (tested, below: no gain from simple signals); (3) NFL live; (4) live NCAAB; (5) pregame games. The clock stamp (PR 477) only makes the join easier.
2. **Show few.** Opportunity is ranked by chance score minus its own uncertainty; the page shows the best 3 per game and the best 10 per sport and live/pregame, the rest one tap away. Never promoted on score alone: a stage needs its rule, and Place This Bet can be zero.
3. **Baseline reported both ways.** Every score is reported without price inputs and beside the market's own chance (market only; signals only; market + signals), as in the first test. The market chance is the yardstick to beat, not a source of points.
4. **First test result (NBA pregame props, registered, run):** simple as-of signals do not improve the chance beyond the market, and the price-free score is worse than the market. See `findings_2026-12-26_signal_score_nba_props.md`.
