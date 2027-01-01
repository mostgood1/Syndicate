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

---
## RESULTS (written after scoring; the section above is unchanged)

Code: `scripts/soccer_shotq_backtest/backtest.py` (scores) and `analyse.py` (bootstrap). Inputs: football-data 2627 and 2526 files, the fleet's Understat team history (read-only copies). 306 matches 2026-11-01..12-30 (EPL 92, La Liga 54, Bundesliga 43, Serie A 67, Ligue 1 50; the 2.5 line and 1X2 have a close for all 306, the handicap grade uses the 150 half-line closes). Link fitted per league on 1,774 matches before 11-01 (Understat ratings).
Note: this scores the ratings-to-Poisson link, not the full engine (stage B of the 11-18 work was not re-run).

Pooled, 1X2 log loss vs outcome (lower is better), match-bootstrap 95% CI:
| comparison | diff |
|---|---|
| FDXG − FROZEN | −0.0036 [−0.0099, +0.0025] |
| FDXG − GOALS | −0.0036 [−0.0090, +0.0014] |
| GOALS − FROZEN | −0.0000 [−0.0068, +0.0070] |
| PROXY − FROZEN | −0.0032 [−0.0092, +0.0027] |
| FDXG − PROXY | −0.0004 [−0.0028, +0.0018] |

Totals (mean of 1.5, 2.0, 2.5, 3.0, 3.5): FDXG − FROZEN −0.0015 [−0.0064, +0.0035]; FDXG − GOALS −0.0021 [−0.0057, +0.0016].
Asian handicap at the closing half line (n=150): FDXG − FROZEN −0.0029 [−0.0117, +0.0053].
Per league FDXG − FROZEN, 1X2: EPL −0.0068 [−0.0138, +0.0002]; La Liga −0.0024; Bundesliga −0.0179 [−0.0396, +0.0043] (and −0.0196 [−0.0347, −0.0064] vs GOALS); Serie A +0.0051; Ligue 1 +0.0014 (all CIs span 0).

Against the closing market (model − market log loss, 1X2): FROZEN +0.0262 [+0.0037, +0.0464]; GOALS +0.0261; FDXG +0.0226 [+0.0028, +0.0415]. Totals 2.5: FROZEN +0.0059, FDXG +0.0036 (CIs span 0). Handicap: FROZEN +0.0234, FDXG +0.0205 (span 0).
So: the source makes us less wrong by about 0.004 on 1X2, and we are still behind the close by about 0.023. It does not make us better than the market.

### Verdict against the pre-registered rule: NOT RESOLVED (not passed)
1. CI upper bound below 0: FAILS (+0.0025). 2. FDXG below GOALS: passes (−0.0036). 3. totals not worse: passes (−0.0015). 4. no league significantly worse: passes.
The direction and size match the 11-18 backtest (−0.005 for the shots splice at k=8), and the real source is not distinguishable from the shots proxy (−0.0004), which is also what that backtest's weights would predict with r 0.80 vs 0.94. With 306 matches the CI cannot resolve an effect of this size (half-width about 0.006). The sample roughly doubles by late January.
Read: no evidence the source hurts; weak, consistent evidence it helps; nothing here supports loading it on its own, and the ESPN-box proxy is about as good at r 0.80, but only for matches the live poller saw.

---
## PRE-REGISTRATION 2 (written 2027-01-01 before any replay arm was scored; coordinator asked for a bigger sample)

**Deciding read for the live FDXG test: 2027-01-31, the rule above unchanged, matches 11-01 through 01-31.** The 01-15 read is a progress check only and changes nothing. The 01-01 read above is the first look, also progress only.

**xG history:** football-data's 2025-26 and 2024-25 files carry NO `HxG/AxG` (checked: 0 of 380 EPL rows in 2025-26; the 2024-25 header has no xG columns). The real-xG source exists for 2026-27 only, so it cannot be replayed. The shots proxy can: football-data shots and shots on target exist for every past season, and Understat is the reference xG for 2024-25 and 2025-26.

**Replay of the shots proxy (PROXY) on 2025-26.** It bounds, from below, what football-data xG would do (r 0.80 vs 0.94 against Understat), so a PROXY pass is a pass for FDXG and a PROXY fail is not a fail for FDXG.
- Freeze Understat history at 2025-10-31. Blocks of matches: **A** = 11-01..12-30 (primary, the same horizon as today's outage), **B** = 01-01..02-28 (secondary; a longer gap, the outage's path by late February).
- Arms: FROZEN, GOALS, PROXY (weights unchanged from the splice: -0.142, 0.075, 0.070, 0.296; fit on football-data 2024-25, so 2025-26 is out of sample), ORACLE (live Understat, the best any source can do).
- Link fitted per league on 2024-25 matches only (skipping a match where either club has under 5 prior rows); same fixed map for every arm and block. Everything else as in the first registration (45-row window, strictly before the day, match bootstrap, 1X2 primary, totals 1.5/2.0/2.5/3.0/3.5, Asian handicap at closing half lines, closes from football-data `AvgC*`).
- **Pass mark:** in block A pooled, PROXY minus FROZEN on 1X2 log loss has its 95% CI upper bound below 0; AND totals (mean of the five lines) PROXY minus FROZEN point estimate at or below 0; AND no league has PROXY worse than FROZEN with its own CI entirely above 0. Block B is reported on the same three conditions as a secondary read; a block-A pass with a block-B fail is reported as "passes at the current horizon, not at the longer one".
- The ORACLE row is reported to show the ceiling: how much of the oracle's gain over FROZEN each arm recovers.
- Expect about 1,100 matches in block A (5 leagues, 60 days), so the CI half-width should be near 0.004 (this replay answers the width problem only for the proxy).

---
## RESULTS 2 — 2025-26 replay of the shots proxy (pre-registration 2 above; code `scripts/soccer_shotq_backtest/replay.py`, `analyse_replay.py`)

Freeze 2025-10-31. Link fitted per league on 2024-25 (230-330 matches per league). Block A (11-01..12-30) has 337 scored matches, not the ~1,100 I forecast (2025-26 had fewer played days in the window than I assumed); block B (01-01..02-28) has 390.

Pooled 1X2 log loss, minus FROZEN [95% CI]:
| arm | block A | block B |
|---|---|---|
| PROXY | +0.0031 [−0.0018, +0.0080] | −0.0036 [−0.0115, +0.0038] |
| GOALS | +0.0032 [−0.0032, +0.0094] | −0.0027 [−0.0117, +0.0069] |
| ORACLE (live Understat) | +0.0042 [−0.0019, +0.0100] | −0.0044 [−0.0128, +0.0035] |

Totals (five lines) PROXY − FROZEN: A −0.0007 [−0.0046, +0.0029], B −0.0030 [−0.0098, +0.0041]. Handicap: A +0.0039, B −0.0079 (CIs span 0).
Versus the close (1X2): block A all arms +0.039..+0.043 behind; block B FROZEN +0.025, PROXY +0.022, ORACLE +0.021.

**Verdict against the registered rule: block A FAILS (upper bound +0.0080, not below 0); block B would meet the totals and league conditions but not the CI condition; neither block passes.**
**The read that matters: the ORACLE does not beat FROZEN in block A either (+0.0042).** Live Understat itself gave no gain in Nov-Dec 2025, so this window cannot show any source helping; a fail here is a fail of the test's power, not of the proxy. In block B the proxy recovers about 80% of the oracle's gain (−0.0036 of −0.0044), the same shape as the live test.
One league stands out in block B: Bundesliga PROXY −0.0148 [−0.0296, −0.0008] (and GOALS −0.0269), the same league that leads the live FDXG read; it is also the league where PROXY beats GOALS in block A (−0.0059 [−0.0105, −0.0013]) and loses to it in block B (+0.0122), so I read it as noise, not as a lead.
What this adds: the live and the replayed effect sizes agree in sign and size (−0.004) with the 11-18 result at k=8 (−0.0067 on 1,818 matches), and the only powered evidence remains that one. Nothing here supports or contradicts loading.

Decision rule for the record: the deciding read of the live FDXG test is 2027-01-31 (see pre-registration 2); 01-15 is a progress check.
Attribution: football-data.co.uk is named in this file and will be named in the fetch step's docstring (their disclaimer page asks for nothing else).

---
## STEP B DESIGN (approved as a design by the coordinator 2027-01-01; NOT built; PRE-REGISTRATION 3)

1. **Own switch** `SYNDICATE_SOCCER_FD_XG_SPLICE`, default off, separate from `SYNDICATE_SOCCER_UNDERSTAT_SPLICE`. It changes soccer ratings, so it is a betting change: it loads only in a window with Amyn's LOAD YES.
2. **What it does.** In `scripts/build_soccer_artifacts.py::_understat_splice_rows`, for big-five matches after the frozen Understat date it writes one row per club from `<league>/fd_xg/matches_<season>.csv` (step A), in place of the goals-as-xG row. Same fields the splice already writes (xg_for, xg_against, goals, points); no new engine-read field.
3. **Level ratio.** football-data xG runs about 8% below Understat's (overlap means 1.51/1.65 EPL, 1.48/1.61 La Liga, 1.72/1.85 Bundesliga, 1.62/1.80 Serie A, 1.81/1.84 Ligue 1). Each league's ratio r_l = mean(Understat xG) / mean(football-data xG) over the joined overlap matches dated BEFORE 2026-11-01 (the first graded date of the backtest, so the ratio never sees a scored match), shrunk toward the pooled ratio: r_l' = (n_l r_l + 40 r_pool) / (n_l + 40). The audit line prints r_l', n_l and r_pool. A league with under 10 overlap matches uses r_pool.
4. **Registered arm (counts as another try).** The scaled arm FDXG_S (football-data xG times r_l') is registered here before any result is read. At the 2027-01-31 deciding read it is reported beside the unscaled FDXG, and the PASS rule is unchanged and is judged on the unscaled FDXG (the primary). FDXG_S is a second arm on the same data: if only FDXG_S passes, the result is recorded as "not resolved", not as a pass, because it would be the second of two tries. FDXG_S is used only to decide whether the scaling is worth having if the primary passes.
5. **Fallbacks.** A league's file missing, older than 3 days, or with under 90% of its outage matches having a row: that league keeps the existing goals splice and logs one line. It never fails a build.
6. **What a club's rating does the day the switch goes on** (measured 2027-01-01 on the fleet's frozen history plus football-data rows through 12-30, production's `compute_team_ratings`, window 45, 121 big-five clubs):
   - Attack rating shift, new minus old: mean +0.004, sd 0.028, largest 0.122; defense: mean −0.002, sd 0.034, largest 0.138. The spread of attack ratings across clubs is sd 0.135, so a typical shift is about a fifth of a club's distance from average, the largest about one full spread.
   - With the level ratio applied (x 1.087): attack +0.005 / sd 0.031 / max 0.142; defense −0.002 / 0.036 / 0.129. The ratio barely matters at this gap because the 45-row window is still mostly Understat rows; it matters more as the gap grows.
   - So the jump is a step on the first build after the switch (every club gets its 5-8 new rows at once) of up to about one rating spread, typical a fifth. Any price that reads these ratings moves by the same amount that day.
   - Mitigation: load only in a window, read the fleet's per-club shift table BEFORE loading (a read-only replay, output compared against this one), and stage it with the switch on for one league first if the table shows any club shifting by more than 0.10.
7. **Before/after test before any load.** (a) Reachability: off gives byte-identical ratings to today, on gives different ones. (b) The deciding read on 2027-01-31 (rule as registered; 01-15 progress only). (c) The fleet read-only per-club shift table above. Nothing loads without all three and LOAD YES.

Tries counted so far on the live football-data xG test: 1 (01-01 progress read, unscaled). Reads to come: 01-15 (progress only, not counted toward the pass), 01-31 (deciding, unscaled primary, scaled secondary).
