# Scouting lens v1: dated, gradable notes before bets (draft, 2026-12-25)

Idea (Amyn): use the analytics as a scout, not a bettor. Each game gets notes that say what is different tonight and why it matters. A note is a dated claim with a number. It is useful with no bet attached.

## What our data already says about this lens (so v1 is not the same averages renamed)
- NFL pregame totals (5,423 games): only wind, division game, new starting QB and the total's own level add anything beyond the closing line, about 0.3-0.5 pts per sd. Night, Thursday, short rest, bye, dome, turf, cold, referee, coach history: nothing. Live: no angle helps. (findings_2026-12-25_scenario_angles)
- NBA player legs: our model is worse than the no-vig price (Brier .2537 vs .2458), BUT as a warning flag it showed signal before the final test: where our data leans against a side (z <= -0.5), legs hit about 5 pts below price (n=206, CI -18 to -5, optimistic, one cut of 4). Overs hit about 3 pts below price. That is a scouting-style "avoid" note. (findings_2026-12-25_nba_data_model_plan)
- Blending our sim into the price helps in no cell. So v1 must not claim a better probability; it claims a better description of tonight.

## Two grades, in order
A. Did the note come true? Numeric claim vs result, scored against TWO naive baselines: the season average AND the last-10 average (beating a season average alone is too easy). Needs no price.
B. Was it already in the price? Compare the line (prop line, spread, total) with the player's or team's prior-line average, and with the note's claim. Only if A passes and the line did NOT move toward the claim by >= 70% of the claimed shift is there room for a bet.
C. Bet test (only for note types passing A and B): pre-registered rule, forward dates only.

## Fixed short list (8, no more; each fixed before any result; 7 and 8 added 12-25 before any result was read)
1. Minutes shift: player projected minutes change >= 4 vs his last-10 average, from a teammate out or back, a starter change, or rest. Claim: the number.
2. Starter or role change: starting-five change and the minutes and usage range it implies.
3. (REMOVED 12-25: back-to-back added nothing in the NBA scout run, PR 450.)
4. Pace mismatch: the two teams' pace and the game's possessions vs the posted total.
5. NFL new starting QB, wind forecast (forecast, not actual) and division game: the claimed total shift.
6. (REMOVED 12-25: the "avoid" flag did not hold on the final test: hit 44.7% vs 46.8% price on 593 legs, interval -8.5 to +4.0.)
7. Teammate with/without: a player's minutes, usage or targets with a named teammate out or on the field, from NBA stints and NFL participation. Claim = the shift in his stat vs his last-10 average. Needs 3+ games both ways; otherwise no note.
8. Coaching tendency: measured from play by play only (NFL: fourth-down go rate, run share when ahead, pace when trailing; NBA: rotation length, blowout pull time, benching in foul trouble). Claim = the coach's rate in tonight's game state vs the league rate, as a number on a tonight stat (e.g. starters' minutes, pass attempts).

## Data and splits
- NBA: box scores 2023-24..2025-26, injury reports 2024-25 and 2025-26, lineup stints, prop price history. NFL: play-by-play, participation, schedule, weather forecast (not actuals).
- Fit and tune: through 2026-11-30. Validate: 12-01..12-10. 12-11..12-24 was used by the NBA leg-model final test, so it is spent for new hypotheses. The only clean test is forward: dates from 12-26 on.
- Multiplicity: 8 pregame note types (and 5 live, tested separately), Holm-corrected within each group; the correction is wider for the longer list, so a pass is harder; report every cut tried.

## Pass rules (fixed now)
- A passes: note error below BOTH baselines' error by >= 10% (MAE), CI clustered by game excludes 0, n >= 300 notes over >= 100 games.
- B room: line moved toward the claim by < 70% of the claimed shift, median over the same notes.
- C passes: bet at the quotable price after fees; edge vs closing no-vig >= +1.5 pp, lower 95% bound > 0, n >= 300 over >= 150 games, forward dates only.

## Product value now (no bet needed)
Per-game page and /ask answers (PRs 431 and 447) open on "what is different tonight" with each note's number and its A-grade track record ("minutes notes: within 3 min 71% of the time, n=...").

## Laptop runs requested (read-only)
1. NBA, 2025-26 season to date (Oct 21..12-24): join injury reports, box scores and prop line history; compute note types 1, 2, 3 and 6; output grade A (MAE vs baseline) and the raw B reading (line vs claim). No outcomes of 12-26+ games.
2. NFL: grade A and B for note type 5 using forecast wind where stored; say if forecasts were not recorded.

## Live notes (short fixed list of 5; pregame notes above stay 6)
Can our recordings grade it? Live ledger has score and quotes but NO game clock on every row (NFL clock is estimated from wall time; NBA ledger has state_period/state_clock_seconds). Box scores and play-by-play exist after the game.
L1. Starter in foul trouble or off the floor early (NBA): claim = minutes lost vs his usual. Grade A: yes. The coming stints pull keeps fouls, timeouts and substitutions with clock and players; the 2019-20 to 2022-23 files and the live app's stored event log (this season and last) already hold them. Grade B: live prop quotes exist in the ledger for some games; thin.
L2. Shortened rotation (NBA, e.g. 8 players in a close game): claim = starters' remaining minutes. Grade A: yes from stints once the 2 missing seasons land. Grade B: live props only.
L3. Pass-heavy or run-heavy script (NFL): claim = remaining pass share given score and time. Grade A: yes from play-by-play, any season. Grade B: live total and prop quotes in the ledger, clock estimated.
L4. Star minutes cap or return from injury (NBA/NFL): claim = reduced minutes or snaps. Grade A: yes (box minutes, participation). Grade B: needs the live quote near the news time; the news collector cadence is ~8 min (NFL), so timing is coarse.
L5. Pace of the game so far vs pregame total (all): claim = points still to come. Grade A: yes. Grade B: the live total is the price; this is the same test as the scenario engine, which so far fails the lean rule (NFL, NBA).
None of L1-L5 may bet until A and B pass on forward dates.

## Map from Amyn's list to data held (12-25)
| Angle | Data held or arriving | Status |
|---|---|---|
| News | ESPN injury change logs since 10-13 (about 10 weeks, each change stamped with OUR capture time, and most rows ALSO carry ESPN's own update time (source_updated_at), so grading against the reported time is possible; NFL article archive since 09-30 with published times and player ids; collector ~8-min cadence), NBA injury history 2025-26 (13,624 rows; 2024-25 and 2023-24 pulling), daily injury and weather collector (first run 10:15 UTC) | Price-follow reads found no stale-price edge (NFL game lines, 27 h; Kalshi E5 KILLED over 13 days; Kalshi moved before our collector saw it). News is a NOTE source, not a bet source |
| Trends | question-engine factors, rolling form, prop price history | Averages already priced (NBA leg model worse than price) |
| Game shapes | NBA score timelines 2019-20+, NFL play-by-play 2016-21 (more pulling), game context 15,096 team-games since 1999 | Scenario engine; leans fail the rule so far; angle fit: wind, division, new QB only |
| Coaching decisions | pbp derives 4th down, timeouts, fouling, pace; per-coach drive data NOT built | Not tested. Candidate for v2 note types |
| Players together | NFL participation 2016-2025 (who was on the field), NBA stints (2 seasons queued) | Not tested. Highest-value new data |
| Players against | NFL FTN charting 2022+, NGS, PFR defence; NBA matchup data NOT held | Partial; NBA defender matchups missing |

## UPDATE 12-25 06:35Z: NBA scout run (PR 450) and what it changes
- Minutes-shift notes come true: error 20% below the last-10 average in 2025-26 (398 notes) and 28% in 2026-27 (456 notes). They earn a place in the report with their real record shown.
- Role-change notes improved 3-6%, short of the bar: shown with that record, not as proven. Back-to-back: nothing; removed. "Avoid" flag: failed; removed.
- The line already knows: 73% of the minutes shift was in the first prop line we stored, 81% in the check window. No bet room under the rule. So pregame news notes are information, not bets.
- The bet search moves to LIVE. Rules fixed before today's NBA games: see scouting_live_nba_prereg_2026-12-25.md (written 06:40Z, before the 17:00Z first tip).

## RESULTS so far (12-25 07:26Z; PR 455 and thread findings)
- NFL coaching tendency (N1): FAIL. Pass rate 2.4% better than league and 0.4% better than the last 8 games (3% needed); plays and fourth-down choice worse than the league average; pace when ahead THIN (470 of 800); Grade B on the closing total fails (better in 2 of 10 seasons). Coaching is shown as DESCRIPTION only, never as a claim.
- NFL teammate absent (N2): THIN (86 target and 160 carry player-games vs 300 needed). A looser cut shows carries better, interval touches zero, labelled not a grade. 2026 not run (no 2026 on-field data). Prop-line grade deferred.
- NBA minutes shift: true, already priced (earlier). NBA avoid flag and back-to-back: dropped.
- NBA injury news to teammate prop lines: thin but interesting. 335 teammate lines, 85 games: the line held 43% of the claimed shift at the news, 50% after 30 min, 59% after an hour. Betting DraftKings' first quote after the news: -0.2 points (interval -7.5 to +6.9), no edge shown. Now measured against the close and logged forward.
