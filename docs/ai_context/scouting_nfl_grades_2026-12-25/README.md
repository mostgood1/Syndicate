# NFL scouting notes: grades (rules fixed in PR 453 before any result)

Run: `python scripts/scouting_nfl_grades.py --out-dir <dir>` on the nflverse pack (play-by-play 2016-2026, participation 2016-2025, injuries, stats, schedules).
Fit on 2016-2020, shrinkage chosen on 2021 (best 3 on the fit years, then best on 2021), tested on 2022-2025 with no refit, 2026 weeks 1-16 reported apart.
Intervals are cluster bootstraps by game (1,000 draws; "lower bound" = 2.5th percentile of the improvement); Holm over the four N1 stats. Every cut that was run is in the CSVs and `run_log.txt`.

## N1 coaching tendency: Grade A on 2022-2025 (must beat BOTH the league season average and the team's last 8 games)

| stat | n | improvement vs league | lower bound | vs last 8 | lower bound | verdict |
|---|---|---|---|---|---|---|
| 1 pass rate (MAE) | 1,979 team-games | +2.4% | +0.0006 | +0.4% | -0.0014 | FAIL (needs 3% on both, bound above 0 on both) |
| 2 offensive plays (MAE) | 1,979 | -0.9% | -0.126 | +3.3% | +0.099 | FAIL (worse than the league average) |
| 3 fourth-down go, same situation (log loss) | 14,068 situations | -2.0% | -0.0100 | +0.3% | +0.00007 | FAIL (worse than the league bucket rate) |
| 4 plays per minute leading by 8+ (MAE) | 470 | +0.6% | -0.0007 | +9.4% | +0.0105 | THIN (needs 800) and fails the league bar anyway |

Constants: chosen k = 8 (pass rate), 16 (plays), 64 (pace ahead), 64 (fourth down). A coach with fewer than 8 earlier games in the data gets no note.
2026 weeks 1-16 (separate, not pooled): none beats the league average (pass rate +0.2%, plays -0.7%, fourth down -1.1%, pace ahead +1.6%; none clears its own bound against the league average).

Grade B (does the implied points shift add to the closing total, leave-one-season-out 2016-2025): constants fitted on 2016-2020 were 0.369 points per play (0.37 pre-registered, used) and -0.55 points per play per unit of pass rate. The shift improved held-out squared error in 2 of 10 seasons with a mean change of -0.125 (bar: more than +0.05 and 6 of 10). FAIL, so the line already has it, or there is nothing there. Grade C is not considered.

## N2 teammate absent (pre-registered thresholds, 2022-2025)

The final pregame report is the `report_status` in the nflverse injury feed (the official Friday/Saturday designation); the actual inactives are never used. For every season 2016-2025 the same field is used, with its `date_modified` stamp kept in the trigger file (that column does not exist in the 2016-2017 files, so those carry no stamp). Main teammates are ranked on earlier weeks of the same season only.
Trigger player-games: 86 for targets (15 games) and 160 for carries (27 games) against the 300 over 150 games required. Verdict: **THIN** for both; the pre-registered 3 games and 100 plays without the teammate, inside one season, almost only holds after a long absence. Point estimates on this sample: targets +7.7% vs season average but -7.6% vs last 4 (not beating both); carries +20.3% vs last 4 but -0.8% vs season average. Neither beats both.
Exploratory only (labelled so, not a grade): relaxing the sample rules to 1 game and 30 plays without gives 599 target and 545 carry player-games over 76 and 61 games in 2022-2025. Targets: +4.7% vs last 4 and +4.8% vs season average (bounds about -0.0001 on both), both just under the 5% bar; carries: +13.4% vs last 4 (bound +0.0006), +9.2% vs season average (bound -0.0001). On 2021 (choose year) the same relaxed rule lost to both baselines for targets and to last 4 for carries, and 2016-2020 shows no gain either, so none of this is a graded pass.
2026: NOT RUN. The with/without file has no 2026 on-field data (participation is not published for 2026), so there is nothing honest to grade yet.
Grade B (recorded 2025 lines) and the prop-line part: NOT RUN (lines not in this pack); the accuracy part comes first, as agreed.

## Reading this
No note type here is proven. "Not graded yet" stays on the page for N2; N1 failed its pre-registered bar and should show "not supported" rather than a tendency claim.
