# NFL scouting notes: grading rules for coaching tendency and teammate absent (fixed before any result)

Dated by the git commit time of this file. Written before the laptop run. The coaching file (nfl_coaching_coach_game.csv.gz, prior_* columns only) and the with/without file (nfl_teammate_onoff.csv.gz, latest asof_week before the game) were built and look-ahead tested; no result from either has been read for these rules.

Common rules
- Two grades, in order. A: did the claim come true, against BOTH baselines named per note. B: was it already in the price. C (a bet) is not considered until A and B pass, and then only on forward games.
- Splits: fit any shrinkage constant on 2016-2020, choose on 2021, test on 2022-2025 untouched, no refit. 2026 weeks 1-16 are reported separately (data exists today, so it is NOT forward). Forward = week 17 (first game after this commit) to the end of the 2026 season.
- Intervals: clustered by game (and by team-season for team-level stats). Holm correction within each note type. THIN is a valid verdict and is reported, not rescued.
- Every cut tried is listed in the output, including ones that failed.

## N1 Coaching tendency
Claim, per team-game, from the coach's prior games only (prior_* columns; shrunk toward the league mean with a fixed k fitted on 2016-2020; a coach with fewer than 8 prior games as head coach gets no note):
1. Pass rate over expectation: this game's pass rate (passes / (passes + rushes), no kneels or spikes) vs prior.
2. Pace: offensive plays in the game.
3. Fourth-down go rate in the same situation bucket (distance 1, 2-3, 4-6, 7+; own side, midfield zone, opponent 40 to 21, inside the 20).
4. Pace when ahead: plays per game minute while leading by 8+.
Baselines (a note must beat BOTH): (a) the league average for that season; (b) the team's own last 8 games.
Grade A pass: for stats 1, 2 and 4, MAE at least 3% below both baselines, lower 95% bound of the improvement above 0, at least 1,500 team-games (stat 4: 800 team-games with 8+ minutes ahead). For stat 3, log loss below both bucket baselines, interval above 0, at least 3,000 fourth-down situations. Four stats, Holm.
Grade B (is it in the closing total): per game, the claimed pace and pass-rate effect is turned into points with fixed league constants (points per play 0.37 pooled, fitted on 2016-2020; no refit). Then, leave-one-season-out over 2016-2025 with the nflverse closing total: does adding the claimed points shift to the closing total improve held-out squared error of the final total by more than 0.05 and in at least 60% of seasons? That is the same bar the angle fit used. If not, the line already has it.
Grade B for passing props: only 2025 recorded lines (2,022) exist; log loss of the price against the price tilted by the claim, bar 0.002, interval above 0, reported as THIN if n < 300 lines.

## N2 Teammate absent
Trigger: a main teammate T (top 3 in team target share among WR/TE/RB, or top 2 in carries) is Out on the final pregame injury report (or listed inactive before kickoff, with the report time shown). Player X gets a note only if the with/without file shows at least 3 games and 100 plays without T, and X's own sample is at least 100 routes (targets) or 60 carries on each side; otherwise no note.
Claim: X's share of team targets (or team carries) = the without-T rate, shrunk toward X's with-T rate with a fixed k fitted on 2016-2020.
Baselines (BOTH): (a) X's average over his last 4 games; (b) X's season-to-date average.
Grade A: error on target share (or carry share) in this game, using the ACTUAL team pass attempts (or carries) for every arm so that game script is not counted against the note. Pass: MAE at least 5% below both baselines, lower 95% bound above 0, at least 300 trigger player-games over at least 150 games, in 2022-2025. The note fires from the pregame report only; if T actually plays, the note stays in the sample as a miss.
2026 caveat: the with/without file has no 2026 on-field data, so 2026 notes describe last season. They are reported separately and never pooled with 2022-2025.
Grade B: 2025 recorded receiving and rushing lines only (n small): log loss of the price vs the price tilted by the claim, bar 0.002, interval above 0; THIN if fewer than 300 lines. Forward from week 17: pregame prop lines are recorded with book timestamps; B is re-read at 100 forward trigger lines and again at 300. A note whose B shows the line already moved at least 70% of the claimed shift has no room.
Grade C only after A and B pass: bet at the quotable pregame price after fees, edge at least +1.5 pp vs the closing no-vig price, lower bound above 0, at least 150 triggers over at least 60 games, forward only. NFL has about 16 games a week, so that takes the rest of this season and likely next.

## Not claimed
No note from these two types is shown as proven before its grades are written; each page line says "not graded yet" until then.
