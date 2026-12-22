# Pre-registered B1 / B2 live totals rules: graded once, 2026-12-22

Lane `layer2-rail-monitor` (live-rail owner). Read only, betting change no. Rules, population and verdict logic are exactly as registered in `scripts/live_edge_prereg_1208.py` on 12-08, before any outcome was read. Window 2026-12-08..12-21, graded once on 12-22.

Data: this PC's frozen fleet ledgers (12-21 ledgers present for both sports) plus ESPN finals; `live_edge_accuracy.py` -> `live_edge_context.py` -> `live_edge_prereg_1208.py`. Output and context are in `C:\SyndicateProd\research\b1b2_1222\`.

| rule | flags | games | hit - fair | 95% CI (games) | verdict |
|---|---|---|---|---|---|
| **B1** WNCAAB full totals, gap >= 12 pp, quote <= 30 s | 382 | 145 | **+9.48 pp** | [+1.59, +17.08] | **PASS** (lower bound > 0 and point >= +2.4) |
| **B2** NBA full totals, same rule | 6 | 5 | -15.57 pp | [-49.2, +31.6] | **THIN** (needs 40 games) |

**B1 detail.** The model is over-confident here: hit 0.597 vs fair 0.502 vs the model's 0.675 (hit - model -7.85 [-15.79, -0.19]). So the edge is real but about half of what the model claims, and a displayed gap overstates it. A split of the window into halves reads 12-08..12-14 +11.77 [-0.17, +25.29] on 57 games and 12-15..12-21 +7.92 [-0.99, +16.88] on 88 games, which are not separately significant, but both are positive. The two-sided share is 0.5%, so the CI is not understated by paired hits.

**B2.** There were only 6 qualifying flags in 14 days. The reason is that the NBA totals cell has priced about 0 since the per-cell k stamp (evaluation 51a3d2027), so there were almost no rows at a gap >= 12 pp to grade. The rule cannot be judged, and under the current k the cell would not show greens anyway. Nothing to decide for NBA.

**Proposal for Amyn's approval (nothing switched on).** The 12-04 rule "never green without a forward-graded cell" is now met for WNCAAB full totals with a gap >= 12 pp and a quote <= 30 s. I propose a green on the rail for exactly that cell, shown with the cap-shrunk gap (k from `/api/model-scorecard/live-cell-k`), not the raw gap, given the over-confidence above. This is display-only (no staking), and the same tier rules apply as for G1. Recommend leaving it off until Amyn says go; I would write it default-off in the intelligence.html tier table. Whether any bet should follow is execution's decision, not live rail's.

## Exploratory (NOT pre-registered): B1 replayed with the WNCAAB quarter offset (12-22 ~10:30 AM CST)
Asked by the coordinator: production loaded `SYNDICATE_WNCAAB_LIVE_TOTAL_QUARTER_OFFSET=2:1.9,3:2.2` at 09:39Z on 12-22 (live_resim.py, 42d2313ae). B1 was graded on the model without it. Scripts: `C:\SyndicateProd\research\b1b2_1222\offset_replay.py`, `split.py`.

**Method (an approximation, not the served sim).** The ledger has no sim histogram, so for each WNCAAB full-totals row in Q2/Q3 I estimate the remaining-total sd from the row itself (median of (model_total_mean - line) / z(p_uncalibrated) per period and 2-minute clock bucket; median sd about 10 points). I then shift the raw probit by offset / sd, re-apply the row's served total_cal (a, c), scale the change by the cell-k stamp where one exists, and re-run the unchanged grading pipeline on the modified ledgers. Reconstructing the served probability from the stamp reproduces it exactly (median error 0.0000 on 17,829 rows), so only the sd step is approximated.

| set | flags | games | hit - fair (pp) | 95% CI |
|---|---|---|---|---|
| ORIGINAL B1 (registered, no offset) | 382 | 145 | +9.48 | [+1.59, +17.08] |
| REPLAY with the offset | 402 | 145 | +9.28 | [+2.14, +16.32] |
| survivors (in both sets) | 292 | 120 | +9.43 | [+0.90, +17.77] |
| dropped by the offset | 90 | 58 | +9.65 | [-3.68, +22.63] |
| new in the replay | 110 | 72 | +8.88 | [-1.02, +19.19] |

292 of the 382 original flags (76%) survive. The offset trades 90 flags for 110 new ones, and the edge is the same size in every piece, so it does not depend on the old model. The replay is still over-confident (hit - model -7.7).

**By first-sighting quarter x side (hit - fair, pp; n flags / games).** Cells are small; only Q2 under reaches significance.

| | original | replay |
|---|---|---|
| Q1 over | +14.9 (43/27) | same |
| Q1 under | +9.1 (67/30) | same |
| Q2 over | -2.3 (23/15) | -0.2 (52/32) |
| Q2 under | **+20.2 [+3.3, +33.7]** (60/37) | **+35.7 [+19.3, +50.5]** (27/17) |
| Q3 over | +8.7 (20/15) | +9.1 (67/43) |
| Q3 under | +8.3 (79/40) | +17.3 (40/22) |
| Q4 over | +7.0 (42/32) | +1.7 (37/28) |
| Q4 under | +3.0 (47/37) | +3.1 (68/54) |

The offset moves flags from unders to overs in Q2/Q3, as intended (it raises the model's total). The edge sits mostly in Q1 and in Q2/Q3 unders, and is thin in Q4 and in Q2 overs. Q4 counts also move because first sightings are re-assigned across quarters.

**Recommendation.** Define the green's gap as the one production now serves (offset on), not the gap without it: the registered B1 pass and the replay agree within 0.2 pp, and a gap defined without the offset would no longer be what the rail shows. The replay is an approximation (normal sd, scaled cell k), so I would not call the offset-on cell certified. Keep the green default-off and start a forward read on flags first sighted on or after 12-22 (the true served numbers), graded on the same B1 rule on or after 01-05, then show the green. If Amyn wants it earlier, the registered B1 pass plus this replay is the evidence; a Q4 exclusion is not supported by anything pre-registered, so I would not add one.

## REGISTERED 12-22 ~11 AM CST: forward read B1F (before any outcome of a post-offset flag)
`scripts/live_edge_prereg_1222.py` (tests/test_live_edge_prereg_1222.py). Flags first sighted at or after 09:39Z on 12-22 (the served gap, offset on), slate dates 12-22..01-04, WNCAAB full totals, gap >= 12 pp, quote <= 30 s. **Floor: 100 games** (the first read had 145 in 14 days). Same verdict bar as B1: PASS = CI95 lower bound > 0 and point >= +2.4; FAIL = upper bound < +2.4; THIN below the floor (repeat weekly to 02-01). Graded once, on or after **2027-01-05** (`--count-only` is allowed before). Display: `LIVE_RAIL_B1_GREEN_ON` in intelligence.html, **default off**, first sighting only, rule `B1_wncaab_totals_first` (12+ pts, 30 s); it rides the existing shown-gap shrink (`LIVE_RAIL_EDGE_CAP_ON`, per-cell k) so the displayed gap is the shrunk one. 9 new JS assertions pass; nothing loads until the coordinator and Amyn say so. Betting change: no.

## S2 spread green: EXACT DEFINITION, for the college-basketball owner to check (12-22 ~12:45 PM CST)
Built default-off (`LIVE_RAIL_S2_GREEN_ON` / `setLiveRailS2Green`, intelligence.html), rule id `S2_ncaab_spreads_first`, at the coordinator's request after S1-S4 (77f921354, sign proof abafbd6d6) and evaluation's regrade (b74878b05).
- **Shows green when ALL of:** sport ncaab; market exactly `spreads` (main line; `spreads_alt` never); segment full; the SERVED gap `found.edge` >= 10 points (the same gap the rail shows today, with the 12-04 gap-k shrink in place); the quote's age at pricing `found.priced` <= 30 s; any period; **first sighting by TEAM**; and, only where `SYNDICATE_LIVE_GREEN_FRESH_QUOTE` is on (`RAIL_GREEN_FRESH_QUOTE_ON`), the quote is not behind the game state (`quote_state_lead_s <= 0`), which is the S3/S4 strict read.
- **First sighting by team:** the key is (slate date, sport, market, event, the flagged side's team key, the line stated for that team: the row's line, negated for an away side). The browser records the first board build that saw the key, so a home/away label flip inside one event_id (7 of 529 neutral-site games) cannot count one flag twice. The forward grader keys the same way (`scripts/live_edge_prereg_1222_spread.py`, earliest flag per (game, team, team-line)). This differs slightly from the registered S2 (per event x line x side); the number of flags the team key removes is printed with the read.
- **Not in the rule:** no sim-P band (the old G2's [0.10, 0.90] was for the flipped-sign grade and is not carried), no period floor, no exclusion of quotes under 10 s (that corner read +0.7 pp on 28 games and is only RECORDED), no swapped-score guard (not needed: the owner traced the defect to self-consistent label flips).
- **Card text:** "NCAAB live main spreads, 10+ points, quote 30 s or less, first sighting: beats the no-vig fair by +14.4 points [+8.9, +19.9] over 175 games, 12-08..12-21 (pre-registered, reproduced independently; still +10 at the next quote; the book holds the line, it does not chase)". No "act now" (spreads hold 45-180 s with no drift).
- **Forward read, registered before tonight's games** (`scripts/live_edge_prereg_1222_spread.py`, 5 tests): NCAAB full main spreads, gap >= 10 pp, quote <= 30 s, any period, flags with `recorded_at` >= 2026-12-22 21:00Z, slate dates 12-22..01-04, team-keyed first sighting; floor **100 games** (the first read had 175 in 14 days); S2 bar (PASS = CI95 lower > 0 and point >= +2.4; FAIL = upper < +2.4; THIN under the floor, repeated weekly to 02-01); bootstrap 2,000 by game, seed 20270105; graded once on or after **2027-01-05**. Recorded beside it, not in the verdict: the price at the flag (model P, fair P, gap), hit - fair at the NEXT quote on the same event x line (home-frame `market_fair_prob`, side-corrected; median delay printed), and the under-10-s quotes as their own line.
- 9 JS assertions for S2 (off by default, on, 9-pt gap, 60 s quote, non-first, alt, any period, team key across a label flip, other team is its own first, scores play no part, NCAAB only) pass; betting change no; both B1 and S2 switches are off.

## 12-22 ~11:50 AM CST: Amyn "show new signals as green" -> patch for fleet ops (NOT loaded; betting change no)
Patch: `C:\SyndicateProd\research\b1b2_1222\b1_s2_greens_on_062cc8562.diff` (2 files: `syndicate/templates/intelligence.html`, `tests/js/games_rail_live_lines.test.mjs`; 99 insertions, 1 deletion; against the laptop's 062cc8562). It is b09e420c6 + 10e26cded (only those two touched these files since 062cc8562; nothing else is a dependency) plus the switch-on edit.
- **Checked:** `git apply --check` + apply on a clean detached 062cc8562 copy; `node tests/js/games_rail_live_lines.test.mjs` all passed there. Four other JS tests fail identically on the pristine 062cc8562 (board_movement_display, board_today_freshness_chip, game_chip_flipped_orientation, game_rail_prior_date_live): not from this patch.
- **Env lines: none.** The two switches are constants in the template (`LIVE_RAIL_B1_GREEN_ON = true`, `LIVE_RAIL_S2_GREEN_ON = true` in the patch). S2 also honours the existing `SYNDICATE_LIVE_GREEN_FRESH_QUOTE` mode if set (unchanged). The web role needs `reload-web` to serve the new template; no worker, no env change, no restart of refresh-worker/live-odds-worker.
- **Nothing in the betting path reads these greens.** The greens are computed only in the browser (`liveRailSimRule`, `liveRailTeamFirst`: no fetch/POST/beacon inside either; their only state is a localStorage first-sighting key). Outside the template and its tests, nothing references `LIVE_RAIL_FORWARD_RULES`, `B1_wncaab_totals_first`, `S2_ncaab_spreads_first` or the two switches (`git grep`). The server-side `rail_tier_today` / cell-grade reports use their own tier function. Execution reads the ledger and `bet_slip` rules, not the page. Mind that `SYNDICATE_RAIL_RULES_FROM_BET_SLIP` replaces only `LIVE_RAIL_SIM_RULES`; the forward rules are a separate list and are unaffected.
- **Rail text (in the patch):** B1: "...beat the no-vig fair by +9.5 points [+1.6, +17.1] over 145 games, 12-08..12-21 -- ONE two-week window, graded once (pre-registered); the model overstates its own gap by about 8 points, and the edge is mostly in the first 2 minutes, so it fades fast as the price ages. Forward read 01-05; if it fails, this green comes off". S2: "...beat the no-vig fair by +14.4 points [+8.9, +19.9] over 175 games, 12-08..12-21 -- ONE two-week window (pre-registered, reproduced independently). Still about +10 at the next quote (about 80 s later) but it fades as the price ages. Quotes under 10 s old showed almost no edge (+0.7 over 28 games). Forward read 01-05; if it fails, this green comes off".
- **Test change worth knowing:** the 12-04 "G2 spread first sighting is not green" assertions now run with the S2 switch off (S2 is the registered replacement for the pulled G2), and the off-by-default checks switch the new greens off explicitly.
- **Not in the patch:** the prereg scripts (not needed to show the greens; on main at b09e420c6 / 10e26cded). The 01-05 forward grade is unchanged.
