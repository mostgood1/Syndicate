# NFL pregame total vs the close: graded read `[2026-12-24, lane nfl-total-close-anchor]`

Pre-registered 12-22 (`prereg_2026-12-22_nfl_total_vs_close.md`, 94ba9249d) before any outcome was read. Rule applied as written.

**Step 0, coverage (fleet artifacts, read-only ssh, not the git mirror):** `smartsim2_projections_2026_wk1..18.csv` (272 games),
`tracking/nflverse/schedules_games.csv` (finals + closing `total_line`: 224 finals wk1-15, close present on all 224).
Intersection **n = 224** (wk1-15). The 120-game floor is met. Weeks 1-3 were generated 08-01 from prior-season ratings
(`prior_season_fallback`); wk4+ are in-season blends generated the Monday before the slate. Sim = the served
`total_mean` with level shrink 0.3. Script: `scripts/read_nfl_total_vs_close.py`.

**Result (game bootstrap, 2000 resamples, CI95):**

| slice | n | MAE sim | MAE close | A-B | w* |
|---|---|---|---|---|---|
| ALL (decision) | 224 | 11.63 | 10.39 | **+1.25 [+0.64, +1.82]** | **-0.20 [-0.54, +0.16]** |
| wk4-15 only | 176 | 11.57 | 10.19 | +1.38 [+0.68, +2.06] | -0.11 [-0.46, +0.28] |
| wk1-8 | 121 | 11.95 | 10.66 | +1.29 [+0.54, +2.10] | -0.45 [-0.89, +0.01] |
| wk9-15 | 103 | 11.26 | 10.07 | +1.19 [+0.29, +2.09] | +0.03 [-0.50, +0.51] |
| dome | 67 | 12.96 | 10.81 | +2.15 [+0.85, +3.42] | -0.43 [-0.93, +0.13] |
| outdoor | 157 | 11.07 | 10.21 | +0.86 [+0.20, +1.46] | -0.03 [-0.48, +0.47] |

Brier of P(over close) under Normal(total_mean, total_stdev): 0.2925 against 0.25 for no skill (worse than a coin).
Bias (sim - final): -1.93 overall, **-5.32 in domes** (close -2.08). Sim-minus-close SD 4.84.

**Verdict under the written rule: PASS.** w* upper bound 0.16 < 0.5 and the sim does not beat the close (A-B lower bound
+0.64 > 0); w* lower bound is not > 0.2, so the do-not-anchor branch does not fire. Same picture as NCAAF 12-04. The sim
total carries no information the close lacks. The wk4-15 slice (in-season ratings only) agrees.

**Caveats.** The close is graded here; the anchor at generation time uses whatever line is posted Monday, which is earlier
than the close. The 224 games are one season, so the dome split (-5.3 bias, an engine level problem) is a lead, not a result.

**Built (default off, nothing loaded):** `syndicate/features/nfl/total_anchor.py`, `SYNDICATE_NFL_TOTAL_MARKET_ANCHOR` = alpha
(absent = 0 = off; the study supports 1.0 since w* < 0), same pilot/secant mechanism as the NCAAF anchor, market total from
`schedule_{season}.csv`. `tests/test_nfl_total_anchor.py` (off is byte-identical, on moves the total to the market, margin intact).
Betting change if loaded: yes (pregame prices change). Load condition: Amyn's LOAD YES in a window, plus a forward grade of
served anchored totals against the close on the first slate.

## Follow-ups read the same day (same 224 games, same fleet files)

**Dome total bias.** The engine has no roof term (grep of the sim and generator: none). Sim minus close: dome -3.24, outdoor +0.56;
final minus close: dome +2.08, outdoor +1.04. So the market prices domes about 3.8 points above the sim. But the market itself
under-prices domes: REG 2012-2026 (1,087 dome / 2,800 other games) final minus close is +1.28 higher in domes, CI95 [+0.38, +2.20],
and decaying by season (2020 +3.9, 2021 +2.7, 2022 +2.6, 2023 +1.3, 2024 +0.05, 2025 +0.5, 2026 +1.0). Verdict: **no build.** A
sim roof term would only restate what the close already carries, and the market anchor above removes the sim's dome miss. The
residual dome edge is about a point and shrinking: a lead, not a bet.

**Margin and moneyline vs the close** (2026 wk1-15, n=224): margin MAE sim 9.60 vs close 9.34, A-B +0.25 [-0.20, +0.71], w* +0.07
[-0.36, +0.50]; home-win Brier sim 0.2182 vs devigged moneyline 0.2125, diff +0.0057 [-0.0089, +0.0198]. Not worse than the close
at this n, and also no information beyond it (w* near 0). The cheat sheets' NFL spread rows still print "model 61-63% vs market 50-55%";
that gap is probably as unreal as the totals' one. A "Not proven yet" label there is a lead for the cheat-sheets owner, not done here.
