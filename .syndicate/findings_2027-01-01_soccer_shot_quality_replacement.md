# Findings — replacing the frozen Understat shot-quality history for the big five (lane soccer-owner, 2027-01-01)

Status: PRE-REGISTRATION. Written before any arm was scored. Results go in a later section; this section is not edited after.

## Source found
football-data.co.uk season files (`mmz4281/2627/{E0,SP1,D1,I1,F1}.csv`) now carry per-match expected goals
(`HxG`, `AxG`), shots, shots on target, and closing prices (`AvgC*`, `AvgC>2.5`, `AHCh`/`AvgCAHH`). Fetched 2027-01-01
with a browser-style user agent, one request per 4 s, five files. Through 12-13 (Ligue 1) .. 12-30 (EPL), every finished match has xG.
Terms: the site's disclaimer page contains no restriction on reuse of the data (only liability and gambling notices); the files are
offered as free downloads and the repo already pulls them. Overlap check, Aug..Oct 2026, same match joined on date and score:
FD xG vs the frozen Understat xG, r 0.93-0.95 per league (51/81/52/57/44 matches), FD mean about 8% lower. The old shots proxy was r 0.80.

## Arms (ratings source for matches played 2026-11-01 through the last finished day)
- FROZEN: Understat rows to 10-31 only (what production runs now).
- GOALS: FROZEN plus one goals-as-xG row per club for each match after 10-31 (the existing splice).
- FDXG: FROZEN plus one row per club per match after 10-31 with xg_for/xg_against from football-data HxG/AxG, goals from FTHG/FTAG.
- PROXY: FROZEN plus the shots proxy (-0.142 + 0.075 shots + 0.070 SOT + 0.296 goals) from football-data shots (upper bound for the ESPN-box version).
Ratings through production's `compute_team_ratings` (window 45, as_of = the match day, strictly before). Same gating as production.

## Scoring rule (fixed now)
- Link: per-league Poisson, log lambda_home = mu + eta + k(att_h - def_a), log lambda_away = mu + k(att_a - def_h), fitted ONCE on matches up to 10-31 with Understat ratings; the same fit scores every arm (fixed map: a source swapped in with no re-fit, as production runs it).
- Unit: the match. CIs: 2,000 bootstrap resamples of matches, pooled and per league.
- Markets: 1X2; totals at 1.5, 2.5, 3.5 (half) and 2.0, 3.0 (whole; pushes excluded from the log loss); Asian handicap at the closing AHCh line (pushes excluded).
- Primary metric: 1X2 log loss vs outcome. Secondary: totals log loss (averaged over the five lines), Brier.
- Against the market: model log loss minus the no-vig closing average (`AvgC*`) on 1X2, totals 2.5 and the closing handicap. Reported so we learn whether an arm is better than the market or only less wrong.
- Leak-free: a match never informs its own rating or its own fit.

## Pass mark (fixed now)
FDXG passes if, pooled over the big five:
1. FDXG minus FROZEN on 1X2 log loss has its 95% CI upper bound below 0; AND
2. FDXG minus GOALS on 1X2 log loss has a point estimate below 0; AND
3. totals log loss (mean over five lines) for FDXG is not worse than FROZEN (point estimate at or below 0); AND
4. no league has FDXG worse than FROZEN on 1X2 with its own CI entirely above 0.
Anything else is reported as not passed. Beating the market is NOT a pass condition (the served sim trails the close by about +0.026 already); it is reported.
Sample: about 313+ outage matches through 12-30, so the CI may be too wide to pass even if the source is right; a fail by width is reported as "not resolved", not as "no help".
