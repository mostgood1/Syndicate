# sport_reason fitting plan (NBA first, then NHL and NFL)

Written 2026-12-31 BEFORE any result was read. Inputs: the missing-data thread's past fact table (`facts_props_nba`: facts as they stood
3 h before the start, prices at that time and at close, injuries from 10-13). Slates from 12-14 on are the held-out file and stay
unopened until the weights are frozen. Weights in `signal_rules_registry.json` `sport_reason_score` are a STARTING GUESS until this runs.

## Unit and outcome
- One play = one `bet_group_id` (game|market|player) on the 3 h consensus line, one side. Over and under of the same group are never both counted.
- Outcome y = 1 if the supported side won on the 3 h consensus line, 0 if lost; pushes and voids (did not play) are dropped.
- Baseline = the consensus no-vig chance of that side at 3 h (`p_over_t3h`, or 1 - it). Every test measures y - baseline: what the kind adds
  beyond the market price at decision time. A kind that only agrees with the market adds 0.
- Return: profit per unit at DraftKings' own price on the consensus line and at the best price on the consensus line (both at 3 h); losses -1, pushes 0.

## Kinds, rebuilt from columns known before the game (never `result_*`)
- role: minutes_l5 at/above minutes_season by 0.5 min on the play's side (over) / below (under) AND expected stat (stat_season/minutes_season x minutes_l5, and x minutes_season) past the line by 15% on the side.
- matchup: opposing TEAM allowed (`opp_team_allowed_stat_season`) in the top or bottom quarter of that market on that slate (limit: team level, not position).
- teammates_out: `ww_*_diff_sum` (ready pairs only, rows with `injury_log_observed` = 1) at least 15% of the line on the side (minutes: 4.5).
- script: blowout minutes shift = bucket_blowout_rate_asof x (mean blowout change for his side - close change), needs 3+ own blowouts, at least 1.0 minute on the side.
- rest_travel: back_to_back or rest_adv <= -1 (tired) / rest_adv >= 1 without back-to-back (rested).
- line_history: today's line against the median of his previous five lines for this market, moved at least 25% and at least 0.5 in the play's favour, role not against.
- history: only what the table carries (hit rate at the line); the vs-opponent form is not in the table, so history is UNFIT and keeps its starting weight, flagged.
- number, weather, one_on_one: no past data (number is our model's, weather and one-on-one have no NBA feed): unfit, starting weights kept, flagged.

## Tests, in order
1. Marginal: for each testable kind, rows where it fires "for" a side: mean(y - baseline) with a 95% interval from a cluster bootstrap resampling GAMES (2,000 draws, seed 20261231). Sensitivity: cluster by player. Also the "against" firings (the added rate should be negative).
2. Multiplicity: the family is the testable kinds (role, matchup, teammates_out, script, rest_travel, line_history); one-sided test that added rate > 0; Holm correction over the family at 0.05. A kind passes only if Holm-adjusted p < 0.05, it fired at least 300 times over at least 100 games, and the added rate is the same sign in both halves of the training period.
3. Joint: OLS of (y - baseline) on the kinds' stances (+1/0/-1) with game-clustered errors, to set relative weights where kinds overlap.
4. Score levels: Watch (guard and score >= 1.0) and Opportunity (guard and score >= 2.0) tested like a kind, with the weights as fitted. Historical Opportunity cannot use "price our own number clears" (no past model number), so it is tested without that clause, plus the slice where the best price beats the consensus fair by 2 points.

## Fitting and freezing
- Kinds that fail get weight 0 (shown, never counted). Kinds that pass get a weight proportional to their joint coefficient, scaled so the strongest is 1.0 and rounded to 0.25. Unfit kinds keep the starting guess and are labelled unfit.
- Refit on a fixed schedule (first Tuesday of the month), not after a good or bad night.

## What counts as a pass on the held-out file (opened once, after freezing)
- Each kind that passed training: same sign and a one-sided p < 0.10 for added rate > 0 (one pre-stated hypothesis each, so no correction).
- Watch and Opportunity: added rate > 0 with the 90% interval's lower end above 0 for Opportunity; Watch needs the point estimate above 0 and above the all-lines baseline. Report return at DK and best price either way; a positive added rate with negative return at DK is reported as that.
- If no kind passes, the answer is that none adds beyond the price, and the funnel's reason gate cannot rest on these facts.

## NBA training result and frozen weights (written before the holdout was opened)
Training: 37,022 plays, 369 games, slates 10-20 to 12-13 (`scripts/sport_reason_fit_nba.py`). Only line_history passed (added +2.7 points over the consensus chance,
95% interval +0.7 to +4.8, Holm p 0.027, same sign in both halves). role (+1.4, p .066), script (+1.3, Holm .12), teammates_out, matchup and rest_travel did not pass.
Side bias to remember: overs finish 1.6 points under the no-vig chance on this file, so unders look better than they are; line_history survives removing it (about +2.2).
Frozen NBA weights: line_history 1.0; role, matchup, teammates_out, script, rest_travel 0 (shown, never counted); history 0.5, number/weather/one_on_one starting guess, all unfit.
Holdout test (once): line_history same sign with one-sided p < 0.10; Watch (fitted) added rate above 0.

## NBA holdout result (opened once, slates 12-14 to 12-30, 13,305 plays, 127 games)
line_history: 1,419 plays, win 58.1%, added +2.5 points [-0.7, +5.9], one-sided p 0.068: PASSES the pre-stated test (same sign, p < 0.10). Return at DraftKings -5.0%, at the best price +0.3%.
Others (none had weight): role -1.5 (p .80), script +1.5 (.12), matchup +0.5, rest_travel +0.9, teammates_out -0.5 (27 games only), history 0.0.
Watch with the frozen weights: 1,376 plays, added +2.1 [-1.2, +5.5], p .11, return DK -6.3%, best -0.6%. Opportunity: none possible (max fitted score 1.5).
Starting weights, for comparison: Watch +0.8 (p .19), Opportunity +0.3 (p .45), returns -5.3% / -7.0% at DK.

## Follow-up tests registered 2026-12-31 (after the holdout was spent; training file only; confirming data = games from 1-1 on)
Three families, Holm-corrected together over every cell reported (each cell is one hypothesis: added rate > 0):
a. line_history split by direction (line moved down for overs / up for unders), size of move (<50%, >=50% of the prior median), stat (points, rebounds, assists, threes, combos), minutes steady (minutes_l5 within 1.0 of minutes_season) vs not, and over vs under.
b. line_history return at the best price across books and at Fanatics where it quotes the exact consensus line (return and added rate against that book's own no-vig chance), and at DraftKings.
c. teammates_out by the time the price was taken: the 3 h reading vs the first reading after the teammate's status change, from `quotes_long_nba` and the injury log (only where the status change is dated). Not run if status changes are not dated in the table.
A cell counts only with >= 300 plays over >= 100 games (c: >= 100 over >= 30), the same sign in both halves of training, Holm p < 0.05.
Forward paper test: line_history on NBA props from 2027-01-01, at the best available price at first sighting; minimum 600 graded plays over 60 games set now, graded once, percentages only.

### Follow-up result (training file, `scripts/sport_reason_fit_nba_followup.py`)
a/b. line_history 3,084 plays: all +2.7 (Holm over the 14 cells .045; after taking out the side bias +2.4, Holm .099). By side: UNDERS 1,865 plays, added +4.6 [+1.8, +7.3] (Holm <.001; bias-adjusted +3.0, Holm .16), return DK +2.7%, best price +3.8%, expected at market prices -3.7%; OVERS 1,219 plays, -0.2 (adjusted +1.4, not significant), return DK -6.0%.
Move size, minutes steady and stat cells all share the sign and none is separable from the rest after correction (steady +3.7 vs not +2.0; assists +4.1; steals +4.3 over 440 plays). Fanatics quotes the consensus line on only 143 plays: added +2.1 vs its own no-vig, return -3.7%, too few to say anything.
c. not run: the fact table dates no teammate status change, only the status at 3 h, so "first reading after the news" cannot be built from it.

## Forward paper test: NBA line_history (registered 2026-12-31, before any 2027-01-01 result)
PRIMARY hypothesis: NBA player-prop UNDERS where the consensus line is at least max(0.5, 25% of the median) above his previous five lines and his work is steady (|minutes_l5 - minutes_season| <= 1.0). Everything else (overs, steady not met, other stats) is secondary and reported as such.
Measure: win rate minus the first-sighting no-vig chance, and return at the best price and at DraftKings at first sight and at the 3 h reading. Minimum 600 graded primary plays over 60 games, graded once at that point.
Early stop, checked weekly from 150 graded primary plays over 25 games: stop and report if the upper 95% bound (games resampled) of the added rate is below 0, or the return at the best price is below -10%.
Logger: `scripts/line_history_paper_logger.py` (every 30 minutes on game days, reads live files read-only, writes only ~/syndicate_private/paper). Slate 2027-01-01 on only. Proxies: opening-quote lines for the prior lines, steady joined at grading from the fact table.

# NHL props (plan written 2026-12-31 BEFORE the NHL table was opened)
Inputs: `facts_props_nhl` (44,466 props, 522 games, 10-01 to 12-13; holdout 12-14 on, 7,623 rows, unopened until weights are frozen). Same unit, outcome, baseline, intervals, Holm rule and holdout rule as the NBA section above.
PRIMARY test (stated after the NBA result, before any NHL look): line_history UNDERS, i.e. the 3 h consensus line at least max(0.5, 25% of the median) ABOVE his previous five lines, time on ice steady (|minutes_l5 - minutes_season| <= 1.0), supported side = under. One pre-stated hypothesis. SECONDARY (counted in the Holm family with the primary): line_history overs, role (TOI at/above usual by 0.5 min and expected stat 15% past the line on both windows), matchup (team-level allowed, top/bottom quarter per slate and market), script (blowout minutes shift >= 1.0 min with 3+ own blowouts), rest_travel (back-to-back / rest_adv). 
Untestable and marked so: power-play minutes (filled on 2.4% of rows), teammates_out / with-without (2.6%), weather, one_on_one, number (our model has no past values). Fanatics (3% of rows) is reported but not tested; DraftKings (66%) and best price are.
NHL-specific cautions: lines sit on a 0.5 grid (0.5, 1.5, 2.5), so line moves are rare and big; SAVES and SOG have different base rates, so cells are reported by market (points, assists, goals, shots, saves) with the 300-play / 100-game minimum; goalies are excluded from role. Side bias (overs vs unders against the no-vig chance) is reported next to every result and the bias-adjusted figure is shown.
Freeze: kinds that pass Holm at 0.05 with the same sign in both halves get weight proportional to the joint coefficient; the rest get 0. Then the holdout once; pass = same sign and one-sided p < 0.10 for the primary.

## NHL training result and frozen weights (written before the NHL holdout was opened)
Training: 42,285 plays, 522 games, 10-01 to 12-13 (`scripts/sport_reason_fit_nhl.py`). PRIMARY (line_history unders, steady TOI) FAILED: 433 plays, added -2.6 [-7.9, +2.6], return at DraftKings -11.1%. line_history overall +0.5 (p .36), overs-steady +2.1 (n.s.).
Passed: role: 9,213 plays over 496 games, added +2.5 [+1.4, +3.6], Holm <.001, same sign both halves; both sides (over +1.7, under +3.1 raw; bias-adjusted +3.2 / +1.6), by market assists +3.7, goals +3.4, points +1.8, shots +0.2 (exploratory split). Returns: DraftKings -3.6%, best price -1.0%. matchup, script, rest_travel did not pass. history (L10 hit rate, not in the family) +2.1.
Side bias: overs finish 1.5 points under the no-vig chance on this file.
Frozen NHL weights: role 1.0; matchup, script, rest_travel, line_history 0 (context); teammates_out, power-play: untestable; history 0.5 unfit; number/weather/one_on_one starting guess, unfit.
Holdout test (once): role same sign with one-sided p < 0.10; primary reported as failed unless it reverses with p < 0.10.

## NHL holdout result (opened once; slates 12-14 to 12-30; 7,257 plays, 111 games)
role CONFIRMED: 1,529 plays, win 64.6%, added +4.1 [+1.4, +6.8], one-sided p .001; return DraftKings +1.5%, best price +3.1%. Both sides positive (over +4.4 raw / +5.1 bias-adjusted, under +3.9 / +3.2).
PRIMARY (line_history unders, steady TOI): training -2.6 (433 plays); holdout 85 plays over 52 games, win 68.2%, added +8.6 [-1.5, +17.6], p .048, DK +5.3%, best +10.7%. Direction reversed from training on a small sample: by the rule written above it is "reversed", but 85 plays is too few to call it a finding; it stays an open hypothesis and needs forward data. (All line_history, both sides, holdout: 291 plays, +5.1, p .026.)
Not confirmed (weight 0): matchup -2.9 (sign opposite to training's +0.2), script -0.6, rest_travel +1.3 (p .18), history +1.3 (p .10, unfit).

## NHL role audit (same data, `scripts/sport_reason_nhl_role_audit.py`; run 2026-12-31)
1. Price control (same market, side, line and chance bucket, role plays vs non-role plays that bet the same side): training +2.5 falls to +1.3 [+0.1, +2.4] (about half was price mix, mostly goals/assists favourites); holdout stays +4.5 [+1.6, +7.3].
2. No look-ahead: for every player-game in the table, `minutes_l5` equals the mean of his previous five games' minutes in the same table (median difference 0.00; 87% of the time it is closer to the previous five than to a window that includes the game itself); `stat_l5` likewise (87% exact, median difference 0.00 vs 0.20 including the same day). The 20 plays hand-checked against prior games in the table: 17 of 19 comparable within 0.5 minute (the rest are games not in the table).
3. Real prices: restricting to plays where both sides are quoted, 3+ books are on the line and the DraftKings quote is under 6 hours old: training added +2.1, best price +0.8%, DK -3.5%; holdout added +5.7, best price +6.5%, DK +1.8%. Median quote age at 3 h is about 3 hours; 11-13% of DK quotes are older than 6 hours. The best price is on average 2-3 points better than the consensus chance, i.e. it leans on the single most generous book; with the single book dropped we only have DraftKings, which is positive only on the holdout.
4. Voids: scratched players ("void") and unplayed/blank results are dropped, never counted as under wins.
5. Concentration: training, 646 players, top 10 carry 34% of the summed edge, +1.7 without them; holdout, 326 players, top 10 carry 57%, +1.9 without them. Resampling by game, by player or by date gives the same interval (+4.1 [+1.4, +6.8] / [+1.2, +7.0] / [+1.4, +7.7] on the holdout). 25 of 32 teams positive in training, 19 of 32 in the holdout. By market the holdout is assists +7.1, points +3.7, shots +3.6, goals -4.5 (106 plays).
Reading: it survives, smaller on training once price mix is removed (about +1.3), and noticeably more concentrated in the holdout.

## NHL role forward paper test (registered 2026-12-31, before any 2027-01-01 result)
PRIMARY: NHL role plays (time on ice at or above usual by 0.5 minute for overs, below for unders, expected stat past the line by 15% on both windows), GOALS, ASSISTS and POINTS together, at the best available price at first sight. SOG is logged and graded separately (secondary). Measure: win rate minus the consensus no-vig chance at first sight, and return at the best price and at DraftKings. Minimum 1,500 graded primary plays over 100 games, graded once. At that size the smallest effect detectable with 80% power is about +3.7 points, so a result between 0 and +3.7 reads "can't tell", not "failed".
Early stop checked weekly from 400 plays / 30 games: stop and report if the upper 95% bound (games resampled) of the added rate is below 0, or the return at the best price is below -10%.
Logger: the same script as NBA (second log `role_nhl_forward.jsonl`): every GOALS/ASSISTS/POINTS/SOG prop group for games from 2027-01-01 12:00Z on, at first sight and the first run within 3 h of the start, both sides, best price and book, DraftKings, Fanatics. Role stance is joined at grading from the fact table (known before the game).

# NFL props (plan written 2026-12-31 BEFORE the NFL table was opened; only its column list was read)
Inputs: `facts_props_nfl` (7,199 training props, 159 games; holdout 1,502 props, 33 games, unopened until the weights are frozen). Same unit, outcome (win minus the 3 h no-vig chance), game-clustered bootstrap, Holm correction and side-bias report as NBA/NHL. The price-bucket control from the NHL audit is part of every result from the start: market x side x line x chance bucket (0.05), role/line_history plays vs non-role plays betting the same side.
PRIMARY tests, stated before any NFL look: (1) role (the NHL finding): snap share last 5 above his season share by 0.03 (over) / below by 0.03 (under) AND expected stat (stat_season x snap_l5 / snap_season, and stat_season) past the line by 15% on both; (2) line_history UNDERS (the NBA finding): line at least max(0.5, 25% of the median) above his previous five lines, snap share steady (|snap_l5 - snap_season| <= 0.03), supported side under. The other kinds are SECONDARY and count in the Holm family: line_history overs, matchup (opposing team allowed, top/bottom quarter within market and week), script (blowout snap shift >= 3 snaps with 3+ own blowouts), rest_travel (short_week / rest_adv <= -1 tired; rest_adv >= 1 rested).
Untestable: teammates_out (no with/without columns), anytime TD (not priced), weather is NOT decision-time here (observed at game time, not a forecast), so it is reported only and never counted or weighted.
Power: the holdout has 33 games, so most answers will be "can't tell". For each holdout result I report the smallest effect the holdout could detect (2.8 x the game-clustered standard error, 80% power at one-sided 5%); an interval that contains zero AND that effect reads "can't tell", not "failed". A kind passes if same sign with one-sided p < 0.10; fails only if the sign is the other way with p < 0.10.
Freeze: kinds that pass Holm at 0.05 on training with the same sign in both halves get weight 1.0 / proportional to the joint coefficient; the rest 0 (context). Then the holdout once. The forward logger stays frozen at 71eaf5b4c; an NFL forward test, if wanted, needs a new installer review.

## NFL training result and frozen weights (written before the NFL holdout was opened)
Training: 6,598 plays, 159 games (`scripts/sport_reason_fit_nfl.py`). Primary 1, role: 381 plays over 90 games, added +1.0 [-5.0, +6.7], p .37: can't tell (too few fires). Primary 2, line_history UNDERS with steady snap share: 440 plays over 113 games, win 58.4%, added +6.2 [+0.9, +11.3], raw one-sided p .010, Holm over the whole family .060 (misses the 0.05 rule narrowly), same sign in both halves (+7.2, +5.5), side bias -0.4 so adjusted +5.8, price-bucket matched against other unders +4.7, return at DraftKings +4.5%, best price +8.3%. By stat (exploratory): receiving yards +11.2 (157 plays), receptions +5.1, rushing yards +4.5, passing TDs +8.5 (26), rushing attempts -18.3 (24). line_history overs steady +0.7; matchup +0.7, rest_travel +0.1: nothing. script: zero fires (the blowout snap-shift columns are filled on 327 of 6,598 rows and never with 3+ own blowouts), so untestable.
By the rule written above NOTHING passes Holm 0.05 on NFL training. Frozen NFL weights: every kind 0 (context). The holdout is opened once, to test the two pre-stated primaries, with the smallest detectable effect reported.

## NFL holdout result (opened once; slates 12-14 to 12-28; 1,402 plays, 33 games)
Primary 1, role: 158 plays over 32 games, +0.7 [-7.9, +8.1], p .44; smallest effect this holdout could detect +11.1 points: can't tell. Primary 2, line_history unders steady: 83 plays over 26 games, win 57.8%, +4.8 [-7.1, +16.1], p .23, smallest detectable +17.3, DK +4.2%, best +5.3%: same sign as training, can't tell (price-matched +0.7 on 60 plays). Others: line_history overall -0.2, rest_travel +2.6 (14 games), history -2.2, matchup +5.1 [+0.2, +10.4], p .021 (training +0.7; a secondary kind among six, no correction clears it, not counted).
Reading: the NFL training result for line_history unders (+6.2, price-matched +4.7, Holm .06) is not confirmed or contradicted: the holdout is far too small (it could only see effects above +17). Weights stay 0 for NFL. The NFL fact table needs the rest of the season's games before this can be called.

## NFL forward test (registered 2027-01-01, before any result after the week-17 Thursday game)
PRIMARY: NFL player-prop UNDERS where the consensus line is at least max(0.5, 25% of the median) above his previous five lines and his snap share is steady (|snap_pct_l5 - snap_pct_season| <= 0.03), for every game after the 2026-12-31 game. Label: "early lead" (training +6.2, holdout can't tell). Graded from the saved quotes (the same fact-table rebuild as the fit, first price at 3 hours and at first sight, best and DraftKings), so the frozen paper logger does not change. Minimum 150 graded plays over 40 games; at that size the smallest effect detectable at 80% power is about +8 points, so a smaller result reads "can't tell". Early stop from 60 plays / 20 games if the upper 95% bound of the added rate is below 0. Percentages only.

## Funnel gate proposal inputs (tonight's sheets, 2026-12-31)
Lines checked / live board Suggested flag / starting-guess score Watch / fitted Watch / fitted Opportunity: NBA 168 / 25 / 30 / 1 / 0; NHL 42 / 5 / 4 / 7 / 3 (2 with the posterior chance and the market-grade exclusion); NFL 117 / 0 / 29 / 3 ("early lead", Watch only) / 0. Starting-guess Opportunity 0 everywhere.


### 2027-01-01 (UTC) note: paper-logger day window fixed BEFORE the first reading
The forward logger (frozen at 71eaf5b4c) read the raw files for UTC today and tomorrow. Those files are named by the CENTRAL slate date, and from 6 PM CT the UTC date is already tomorrow's, so a tip from about 7 PM CT on (for example the 2027-01-01T02:11Z NBA game in the 2026-12-31 file) was never read. That would have skewed the sample toward early tips. Fix: the NBA quote reader, the NHL props reader and the NHL schedule fetch now read yesterday, today and tomorrow; NHL also skips a group whose game has already started, so an in-play quote is never logged as a first sighting. No logger reading existed when this changed (the log starts with games from 2027-01-01T12:00Z), so no result changes. The frozen copy stays at 71eaf5b4c for the record; the corrected file replaces it in the Friday installer. Tests: tests/test_line_history_paper_logger.py (real rows from the 12-31 file).

## NBA `history` kind: registered 2027-01-01 ~01:35Z, BEFORE any outcome was read for it
(Features were built first and counted; the script `scripts/sport_reason_history_features_nba.py` reads no outcome column. 99.9% of its 5-game means equal the fact table's own `stat_l5`, 38,464 of 38,505, so it sees only games before the slate.)
Why a new test: the earlier `history` (his hit rate at the line) was the only piece the table carried; "vs this team" and the 5/10/20-game rates were never built. Amyn asked for them (12-31 22:22Z). The last 5, 10 and 20 games are surely in the line already, so the test is what the book MISSED: the gap between his recent rate and the line, with short samples pulled toward his own level.
Data: training file only (slates 2026-10-20 to 12-13; the 12-14..12-30 holdout is spent and is NOT touched). Player logs from production (2025-26 and 2026-27). This file has been used for the other NBA kinds, so these four tests are additional tries on it. Forward holdout: every game from 2027-01-01, read once.
Unit, outcome, intervals, Holm rule and bias report: as the NBA section (win minus the 3 h no-vig chance of the side; game-clustered bootstrap, 2,000 draws, seed 20270101; price-bucket control; over/under split with the side bias beside it).
Four kinds, each with its own fire rule and one pre-named sign. Sign for all four: POSITIVE, the side the gap points to (over when the shrunk recent rate is above the line, under when below) beats the no-vig chance. A negative result is logged as a lead, never counted as a finding.
- history_l5 / history_l10 / history_l20: m_N = (n_N r_N + 10 s) / (n_N + 10), r_N = mean of his last N games (any season in the logs, at least 5 games), s = this season's mean if at least 8 games this season, else his last 40 games; z_N = (m_N - line) / sd, sd = std of his last 20 games (at least 5, floor 0.5). Fires when |z_N| >= 0.25; the side is the sign of z_N.
- history_opp: his games against tonight's opponent in both logs, at least 3 of them; m_opp = (n_opp mean_opp + 5 s) / (n_opp + 5); z_opp = (m_opp - s) / sd. Fires when |z_opp| >= 0.25. The line is left out on purpose: the line already contains his level, so this asks only whether the opponent moves it.
Family: 4 tests, Holm at 0.05, one-sided positive. PASS on training: Holm p < 0.05, at least 300 fires over at least 100 games, same sign in both halves (split by slate date at the median). A pass is then read once on the forward holdout: same sign and one-sided p < 0.10, at least 1,500 fires over at least 60 game days. FAIL: the game-clustered 95% interval on training excludes +1.0 point in the positive direction; otherwise CAN'T TELL.
What it could see (stated from the fire counts, before any outcome): fires on training (features only) l5 16,809, l10 17,054, l20 17,088, opp 7,017 (of 38,505 plays with enough history; 19,407 have 3+ meetings). At the earlier NBA fit's spread (line_history, 3,084 plays, interval +-2.1), the standard error scales to about 0.5 points for the three rate kinds and 0.8 for opp, so the smallest effect seen at the Holm level with 80% power is about +1.5 (rates) and +2.5 (opp). The forward holdout at about 70 fires a day over 60 days (4,200) sees about +2.8. An effect of +1 point (about 2% return) is invisible in either.
The three rate kinds are one idea at three windows and their fires overlap; if one passes the others are reported beside it and none is counted as an extra reason. Weights if one passes: 1.0 on that kind in the fitted NBA score, recorded default off like the others.

### NBA `history` result (training file, 37,422 plays, 369 games, slates 10-20 to 12-13; `scripts/sport_reason_fit_history_nba.py`; run 2027-01-01 ~01:50Z)
Side bias on this file: overs finish -1.57 points under the no-vig chance (unders look better than they are).
| kind | fires | games | win | added (points) | 95% interval | one-sided p | Holm p | half 1 / half 2 | return DK / best | verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| history_l5 | 16,198 | 369 | 54.2% | +0.90 | -0.18 to +2.05 | .060 | .18 | -0.02 / +1.86 | -4.6% / -2.4% | CAN'T TELL |
| history_l10 | 16,405 | 369 | 54.4% | +1.09 | +0.01 to +2.21 | .025 | .10 | +0.56 / +1.65 | -4.2% / -2.1% | CAN'T TELL (Holm .10 misses) |
| history_l20 | 16,425 | 369 | 54.2% | +0.72 | -0.40 to +1.83 | .102 | .20 | -0.09 / +1.62 | -5.2% / -2.9% | CAN'T TELL |
| history_opp | 6,817 | 329 | 49.1% | -1.01 | -2.92 to +0.95 | .86 | .86 | -0.97 / -1.04 | -8.4% / -5.8% | FAIL (interval excludes +1.0) |
By side (bias-adjusted in brackets): l5 overs -0.81 (+0.75), unders +3.46 (+1.89); l10 overs -0.50 (+1.07), unders +3.42 (+1.85); l20 overs -0.74 (+0.83), unders +2.84 (+1.28); opp overs -1.65 (-0.08), unders -0.25 (-1.82).
Reading: nothing passes. The recent-rate gap is not an edge that the books missed, at the size this file could see (about +1.5). The point estimates are small and positive (+0.7 to +1.1), all three windows move together, the first half is near zero and the second half +1.6 to +1.9, and after taking out the side bias the whole effect sits in the UNDERS (+1.3 to +1.9 adjusted), which is the same direction as the line_history finding (the line moved up against his recent games) and partly the same plays. Against opponent: meetings carry nothing (the interval rules out +1.0; it leans slightly negative). Because the three windows are one idea the result is one CAN'T TELL, not three. No weight, no forward test registered for the rates (a forward read of their unders would repeat line_history's). `history_opp` is closed for NBA at this size.

## NBA `matchup_pos` (position-level matchup): registered 2027-01-01 ~02:05Z, BEFORE any outcome was read for it
Why: the team-level matchup (opposing team allowed, top/bottom quarter) failed on training and flipped sign on NHL; the real effect, if any, is by position (a team can be soft on centres and tough on guards).
Features (script `scripts/sport_reason_matchup_pos_features_nba.py`, reads no outcome): position group = first letter of the roster position (G, F, C; 567 of 37,480 log rows have no roster position and 624 plays are skipped). For the opponent, group and stat: the mean per game of the group's total of that stat produced against the opponent THIS SEASON in games before the slate (at least 8 games); teams ranked on that as-of table; bottom 8 of 30 = tough, top 8 = soft (same quarter rule as the team-level kind).
Fire rule and sign (named now): OVER against a soft matchup, UNDER against a tough one; expected sign POSITIVE (the side the matchup points to beats the no-vig chance). A negative result is a lead, not counted.
Data: training file, slates 2026-10-20 to 12-13; the spent 12-14..12-30 holdout is untouched; forward holdout from 2027-01-01 read once. Same outcome, clustered bootstrap (2,000 draws, seed 20270101), over/under split and side-bias report as the other NBA sections. One test, so Holm is trivial; it is counted as one more try on this file.
PASS on training: one-sided p < 0.05, at least 300 fires over at least 100 games, same sign in both halves. Forward: same sign and one-sided p < 0.10, at least 1,500 fires over 60 game days. FAIL: the interval excludes +1.0 in the positive direction; else CAN'T TELL.
What it could see (stated from the fire counts before any outcome): 14,308 fires (7,045 over soft, 7,263 under tough) of 26,353 plays with a rank. At the spread of the earlier fits the standard error is about 0.6 points, so the smallest visible effect is about +1.7 (80% power, one-sided 5%); the forward holdout at about 60 fires a day over 60 days sees about +3.

### NBA `matchup_pos` result (training file, 37,022 plays; `scripts/sport_reason_fit_matchup_pos_nba.py`; run ~02:10Z)
13,441 fires over 247 games (fewer games than the file: the first weeks have no 8-game table), win 50.5%, added +0.45 points [-0.78, +1.72], one-sided p .26, halves +1.04 / +0.25, return DraftKings -5.5%, best price -2.8%. Side bias on the file: overs -1.59. By side (bias-adjusted): over against a soft matchup -0.26 (+1.33, 6,667 fires); under against a tough one +1.14 (-0.45, 6,774 fires).
Reading: CAN'T TELL. The interval reaches +1.7 and includes 0; the smallest effect this could see was about +1.7. Position-level is no better than team-level (which was +0 to +0.5). Weight 0, context only. No forward test registered for it alone; it enters the combined score below.

## ONE combined score per sport: registered 2027-01-01 ~02:25Z, BEFORE any outcome was read for it
Question (the only one): do the plays with the top fifth of scores beat the no-vig chance, and at what return? Each kind alone may be too small to see; Amyn's point is that they count together.
Inputs, fixed now, nothing added or dropped afterward (each is a stance: +1 supports the over, -1 the under, 0 none or unknown; a missing input is 0, a gap, never a guess):
- NBA (10): role, matchup (team), teammates_out, script, rest_travel, line_history, history_hit (his hit rate at the line, the old one), history_l10 (shrunk 10-game rate vs the line, |z| >= 0.25), history_opp, matchup_pos. (history_l5 and l20 are the same idea as l10 and are left out to avoid triple counting.) The list above is final.
- NHL: role, matchup, script, rest_travel, line_history, history_hit. (teammates_out untestable: 2.6% filled; power play 2.4%; number, weather, one_on_one: no past data.)
- NFL: role, matchup, script, rest_travel, line_history, history_hit. (script has zero fires; it stays in and gets weight 0.)
Weights: one non-negative weight per input (a stance never counts AGAINST its own side), ridge-shrunk toward 0, fitted on the training dates only by blocked cross-validation: five contiguous blocks of slate dates, each block scored by the weights fitted on the other four, lambda chosen on a fixed grid (10, 30, 100, 300, 1000, 3000 per 1,000 plays) by the one-standard-error rule (the LARGEST lambda whose out-of-fold squared error is within one SE of the best), which is the heaviest shrinkage consistent with the data. The target is (result - no-vig chance of the over); a free intercept absorbs the side bias and is not part of the score.
Score = sum of weight x stance. The top fifth = the 20% of plays with the largest |score| among plays with a nonzero score (ties at the cut are all in); the side is the sign of the score.
The test (per sport): on the OUT-OF-FOLD scores of the training file, those plays' added rate (win minus the 3 h no-vig chance of the side), 95% game-clustered bootstrap interval (2,000 draws, seed 20270101), one-sided p for a positive effect, halves, and return at DraftKings and at the best price. Bias-adjusted figures shown beside. PASS: one-sided p < 0.05, at least 300 plays over at least 100 games (NFL: 100 over 40), same sign in both halves. FAIL: the interval excludes +1.0. Else CAN'T TELL.
Guard against "it is just line_history": the whole procedure is run a second time with line_history removed (weights re-fitted). Its top fifth is reported next to the full one and the overlap in plays is counted.
Forward: the final weights (fitted on all training dates) are recorded default off in the registry and read ONCE on games from 2027-01-01 on (same rule, one-sided p < 0.10, at least 1,500 plays for NBA and NHL over 60 game days; NFL at least 150 over 40 games).
What it could see (stated from the sizes before any outcome): the top fifth of NBA training is about 7,400 plays over 369 games, standard error about 0.75 points, smallest visible effect about +2.0 (80% power, one-sided 5%). NHL about 8,400 plays, about +2.0. NFL about 1,300 plays over 159 games, about +4.5. Forward holdouts see about +3.7 (NBA, about 1,900 plays) and are far weaker for NFL. An effect of +1 point is invisible in all three.
Tries so far (running count; every hypothesis declared in a family, as registered): see docs/ai_context/sport_reason_tries.md. This adds 1 per sport and 1 more per sport for the line_history-removed run.

### Result: ONE combined score per sport (2027-01-01, training file only)

Script `scripts/sport_reason_combined.py`. Non-negative ridge, blocked 5-fold CV, one-SE rule (lambda 3,000 per 1,000 plays in all three sports; the CV curve is nearly flat, so the weights are tiny). Test set is the top fifth of out-of-fold |score|. The forward holdout (games from 2027-01-01) has NOT been read.

| Sport | Top fifth | Added vs no-vig | Registered verdict | Price-matched audit | Without line_history (overlap) |
|---|---|---|---|---|---|
| NBA | 6,352 plays / 353 games | +1.33 [-0.26, +2.99], p .049; halves +1.36/+1.31; DK -4.6%, best -1.9% | PASS by the letter, borderline | +0.05 [-1.55, +1.78], p .49 (gone) | +1.34, p .070, can't tell (93%) |
| NHL | 8,069 plays / 504 games | +2.98 [+1.79, +4.17], p ~0; halves +4.34/+2.24; DK -2.9%, best -1.4% | PASS | +1.21 [+0.04, +2.43], p .025 | identical (100%; line_history weight is about 0) |
| NFL | 1,294 plays / 130 games | +1.32 [-2.28, +4.79], p .23; halves -1.77/+2.88; DK -3.4%, best -0.1% | CAN'T TELL | -0.07 | -0.19 (73%) |

Reading: the NBA pass is marginal and is explained by the mix of prices in the top fifth (same market, line, side and chance bucket gives +0.05). The NHL result survives the price match but is essentially the role finding plus history_hit (weights role .0015, history_hit .0018, rest_travel .0009, matchup .0003). NFL can't tell. No sport has a money edge at training prices. Nothing here changes a stake, order or plan; the fitted weights are recorded default off in the registry.

## NHL and NFL `history` kind: registered 2027-01-01 ~06:40Z, BEFORE any outcome was read for it
Same question as NBA: the book has the last 5 and 10 games in the line, so the test is what it MISSED, the gap between his shrunk recent rate and the line.
Data: the tables already built (`facts_props_nhl.csv.gz`, `facts_props_nfl.csv.gz`, training files; the NHL and NFL holdouts are spent and are NOT touched). No new table is built. The fact table carries `stat_l5`, `stat_l10`, `stat_season`, `stat_std_l10`, `games_prior_total`, `games_prior_season`. There are no NHL or NFL player logs in the tables, so the 20-game window and the "vs this opponent" kind are NOT tested: a gap, not a zero. These are extra tries on files already used.
Kinds: history_l5 and history_l10. s = `stat_season` if `games_prior_season` >= 8 (NHL) or >= 4 (NFL), else `stat_l10`. m_N = (n r_N + 10 s) / (n + 10) with n = min(N, `games_prior_total`), needs n >= 5; r_N = `stat_lN`. z_N = (m_N - line) / max(`stat_std_l10`, 0.25). Fires when |z_N| >= 0.25; the side is the sign of z_N. Sign named in advance: POSITIVE (the side the gap points to beats the no-vig chance). A negative result is a lead, never a finding.
Family: 2 tests per sport, Holm at 0.05 within the sport, one-sided positive. Unit, outcome, bootstrap (2,000 draws, game-clustered, seed 20270101), halves, side-bias report and PASS/FAIL rules: as the NBA `history` section. A pass is read once on the forward holdout (games from 2027-01-01).
Smallest visible effect is stated from the fire counts when the features are counted, before any outcome (the fit script prints counts first, then outcomes).
Tries: NHL +2, NFL +2 (ledger updated).

### NHL and NFL `history` result (training files; `scripts/sport_reason_fit_history_nhl_nfl.py`; run 2027-01-01 ~06:50Z)
Fire counts printed before outcomes: NHL l5 26,777 and l10 26,513 of 42,285 plays; NFL l5 2,671 and l10 2,691 of 6,598. Side bias: NHL overs finish -1.51 points, NFL -0.38.
| sport / kind | fires | games | win | added | 95% interval | p | Holm p | halves | DK / best | registered verdict | price-matched (audit) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| NHL l5 | 26,777 | 512 | 69.6% | +1.98 | +1.35 to +2.57 | .000 | .000 | +2.48/+1.50 | -4.8% / -2.4% | PASS | -0.05 [-0.70, +0.56] |
| NHL l10 | 26,513 | 512 | 69.9% | +2.02 | +1.39 to +2.63 | .000 | .000 | +2.70/+1.39 | -4.7% / -2.3% | PASS | +0.18 [-0.44, +0.79] |
| NFL l5 | 2,671 | 128 | 51.3% | -0.13 | -2.34 to +2.00 | .54 | .57 | -3.73/+1.47 | -6.0% / -3.1% | CAN'T TELL | -2.43 |
| NFL l10 | 2,691 | 128 | 52.1% | +0.57 | -1.64 to +2.77 | .29 | .57 | -4.14/+2.63 | -4.7% / -1.8% | CAN'T TELL | -0.60 |
By side (bias-adjusted): NHL unders +1.1 (l5) and +1.2 (l10), overs +1.9; NFL unders +1.4 (l5) and +2.6 (l10), overs -0.7 and -0.3.
Reading: NHL passes the registered rule, but it is not a finding. About 72% of the fires are unders, mostly on low lines, and the price-matched audit (same market, line, side and chance bucket, against plays that did not fire) is about zero (-0.05 and +0.18). The pass is the price mix of the fires, the same trap as the NBA combined score. The audit was added after the registered result was read, so it is disclosed as an audit and not as part of the rule. Returns are negative at the books (-4.7% DK, -2.3% best). NFL: can't tell, the two halves disagree in sign and the audit is negative. No weight is recorded and no forward test is registered for either. Windows 20 and "vs opponent" are untested for NHL and NFL (no logs in the tables): a gap.

## AUDIT of the three reasons that move a prop up (coordinator ask; written 2027-01-01 ~07:00Z, BEFORE the audit was run)
Counted as audits, not new tries. Leads: NHL `role` on goals/assists/points; NFL `line_history` under with steady snaps (|snap_pct_l5 - snap_pct_season| <= 0.03); NBA `line_history` under with steady minutes (|minutes_l5 - minutes_season| <= 1.0). Fire rules are the ones in the fitting scripts (the gate's rule text in the registry is the same idea; the fire rule here is the scripts').
Method: price-matched. For each fire, the comparison is the mean outcome (win minus the 3 h no-vig chance of the SAME side) of plays that did NOT fire that lead, taken on the same side in the same market, same line and same 5-point chance bucket. The fire's added value is its own mean minus that reference, over the fires that have a comparison. Game-clustered bootstrap, 2,000 draws, seed 20270101.
Read twice: (1) training file (slates to 12-13), (2) the later games already read for each sport (12-14 to 12-28/30 holdout file), with the line-history stance computed on training plus holdout together, read by slate.
What counts as SURVIVING, fixed before any number is seen: price-matched added >= +1.0 point with one-sided p < .10 on training, AND price-matched added > 0 on the later games. MOSTLY PRICE MIX: price-matched added < +0.5 on training, or less than half the unmatched added. Anything between is UNCLEAR. The NFL later read is only 33 games (it can see effects above about +17), so an NFL later result can only contradict (a negative), never confirm.

### AUDIT result (`scripts/sport_reason_audit_leads.py`, run 2027-01-01 ~07:15Z; audits, not tries)
The unmatched numbers reproduce the registry's (NHL +2.5, NFL +6.2 on 440 plays, NBA +4.6 on the under cell), so the fire rules are the same plays.
| lead | window | fires / games | unmatched | price-matched | verdict against the rule fixed above |
|---|---|---|---|---|---|
| NHL role (goals, assists, points) | training | 7,795 / 495 | +2.94 [+1.79, +4.08] | +1.16 [+0.01, +2.30], p .024 | SURVIVES (matched >= +1.0, p < .10), but under half of the unmatched edge is left |
| | later games | 1,200 / 111 | +4.30 [+1.23, +7.38] | +4.31 [+1.18, +7.38], p .002 | agrees, larger |
| NFL under after a line jump, steady snaps | training | 440 / 113 | +6.16 [+0.72, +11.43] | +4.73 [-0.53, +9.64], p .043 | meets the letter (p < .10) |
| | later games | 83 / 26 | +4.78 [-8.00, +16.50] | +0.01 [-14.51, +13.00] | no support; this window could only contradict |
| NBA under after a line jump, steady minutes | training | 723 / 249 | +4.34 [-0.38, +8.63] | +1.32 [-3.46, +5.74], p .28 | MOSTLY PRICE MIX (under half of the unmatched edge; p fails) |
| | later games | 230 / 74 | +0.92 [-8.05, +9.97] | -1.95 [-10.97, +7.29] | contradicts |
Reading: NHL role is the only lead that holds at the same price, in both windows. NBA's lead is mostly price mix and does not hold later. NFL is an early lead (Watch only) with a training signal that is thin (interval touches zero) and nothing on the later games.
