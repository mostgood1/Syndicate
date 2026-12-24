# Why Suggested claims +3.2% and returns about 0 (all sports, pregame; decision-engine, 2026-12-24; betting change: no, nothing loaded)

Data: 24,492 graded pregame Suggested picks (earliest `sg=true` sighting per line, 10-14..12-23, 2,698 games), joined to the CLOSING consensus (last pregame build before start, kept only when within 120 min of kickoff: 15,757 picks). Scripts: `scripts/suggested_claim_vs_close/`. Train = kickoff before 12-01 (10,316), test = 12-01..12-23 (14,176). Intervals cluster by game. Realized ROI is flat 1 unit at the recorded price, fees not netted. Only pregame is read; in-play is the rail owner's.

## 1. Claimed vs realized vs the close (pooled)
| | claimed EV | same price vs CLOSE fair | realized ROI |
|---|---|---|---|
| all | +3.21 | +2.22 [2.08, 2.36] | -0.71 [-2.87, +1.55] |
| NBA | +3.19 | +2.63 | -1.86 [-4.67, +1.15] |
| NHL | +3.20 | +1.16 | +4.91 [+0.93, +8.57] |
| NFL | +3.18 | +1.12 | +2.18 [-3.40, +6.51] |
| NCAAF | +3.66 | +2.59 | -2.32 [-8.73, +4.50] |
| NCAAB | +3.05 | +1.85 | -6.48 [-12.68, +0.43] |
| soccer | +3.23 | +1.64 | +0.93 [-7.54, +10.49] |
| DraftKings + Fanatics | +3.18 | +1.79 | -4.27 [-9.48, +1.34] (DK -2.57, Fanatics -6.41) |
| other books | +3.21 | +2.32 | +0.10 [-2.21, +2.20] |
Two separate losses: (a) 31% of the claim is gone by the close (price vs a consensus that moves), (b) even against the close fair the picks win 0.75 points less than fair says [-1.61, 0.00]; at the sighting 1.23 points [-2.00, -0.49]. Realized minus edge-at-close, test half: -4.26 +/- 1.75 pp (DK+FD -9.7 +/- 4.8).

## 2. Causes tested (shortfall = claimed minus edge at close; Holm over 19 groups on the TEST half, same sign in TRAIN)
- STALE / ALREADY-GONE best price: NOT supported by the quote's age (age 0-60 s: close edge +2.07; 1,800 s+: +2.32). TIME TO START IS: picks first seen within 3 h of kickoff keep 83% of the claim (pooled: claimed +3.18, same price at the close fair +2.65, 5,644 picks; evaluation's independent rebuild agrees). CORRECTION 12-24 17:50Z: an earlier draft said 89-91%, which was the per-half shortfall read against a smaller claim base, not the pooled ratio. The test itself is unchanged (shortfall 0.58 train / 0.52 test, Holm p 0.007, HOLDS); 12 h+ keep 19-78%.
- SLOW BOOKS in the consensus / a leading book: DraftKings loses most of its claim (shortfall +2.15 train, +1.51 test, Holm p 0.051, borderline; close edge +1.0/+1.6 on a claimed +3.1); BetOnline +3.3/+2.05 (HOLDS); Bovada keeps all of it (0.27/0.08, HOLDS); Fanatics keeps most. Pregame `consensus_age` is not recorded, so the existing consensus-lead guard cannot be tested pregame.
- ONE-SIDED NO-VIG: all joined rows were two-sided; not testable, and `one_sided_fair` rows are already refused from Suggested.
- OUTLIER PICKS (winner's curse): the best-of-many-books pick is an outlier the consensus then moves toward (DK, BetOnline, early sightings, NFL/NHL props). NFL props keep 33% (train 33%, test 32%; claimed +3.1 -> +1.0 at close); NHL props 12% -> 62% (sign holds, size does not); NBA props keep 88% in both halves (HOLDS).
- FAVOURITE-LONGSHOT BIAS in the fair: win minus close fair by closing fair prob (pp, train | test): <0.25 -1.7 | -2.7; 0.25-0.40 -2.6 | -2.1; 0.40-0.50 -0.6 | -2.0; 0.50-0.60 +1.6 | -0.8; 0.60-0.75 -1.3 | +2.0; 0.75+ +6.2 | +2.2 (each cell is noisy; the slope is the pooled signal). With a train-fitted correction the edge at the close falls from +2.0 / +2.4 (train / test) to +0.5 / +0.7, and test realized (-1.9 +/- 3.4) sits beside it.

## 3. Rule chosen on the older games, tested on the newer
Per-cell retention factors do NOT beat one global factor out of sample (test RMSE vs edge-at-close 5.03 sport-family, 5.02 book, 5.05 global 0.62, raw 5.09, bias +0.77 raw -> -0.42 global); NHL props alone moved 12% -> 62%. Cells that hold up (Holm p < 0.05, same sign in both halves): NFL props and NHL props and BetOnline keep little of their claim; NBA props, picks within 3 h of kickoff, and Bovada keep most. NOTHING shows a positive realized edge: realized is -0.7 [-2.9, +1.6] pooled and every cell interval includes 0 except NHL (+4.9 [+0.9, +8.6], whose edge at close is only +1.2 and which retains an unstable share).
The honest displayed edge: fair at sighting shifted by `-0.0319 + 0.0418 * fair` (fit on all 24,492; fit on train only gave a=-0.0237, b=0.0345). Tested on 12-01..12-23: claimed +3.18 -> honest +0.26 (bucketed fit +0.92); realized -1.98 +/- 2.8. So the Suggested claim is about 3 points too high; the defensible number is +0 to +1.

## 3b. Is the honest number honest? (paired, per pick)
Per-pick honest EV (full-sample linear shift) averages -0.9 over all picks and -1.06 on the test half; the bucketed train fit gave +0.9 on test and the linear train fit +0.3. Realized on the test half is -1.98 +/- 2.78, so realized minus honest is -0.93 +/- 2.77 (all dates +0.18 +/- 2.16): the gap IS within noise, and fees do not explain it (sportsbook rows carry no fee; exchange rows are 341 of 24,492). The honest number depends on the fit by about +/-1 point, so the page shows a whole-point figure with +/-2 and says "-5% or worse" at long odds, where the shift is multiplied by a large payout and the fit is thin.
## 3c. DraftKings and Fanatics, each on its own (all dates; the picks where that book was the BEST price)
| book | picks | games | claimed | vs close | honest | realized | win minus close fair |
|---|---|---|---|---|---|---|---|
| DraftKings | 2,547 | 791 | +3.14 | +1.30 | -2.81 | -2.57 +/- 5.86 | -0.12 +/- 2.60 |
| Fanatics | 2,025 | 503 | +3.23 | +2.54 | -3.71 | -6.41 +/- 10.52 | -1.47 +/- 3.59 |
| both | 4,572 | 992 | +3.18 | +1.79 | -3.21 | -4.27 +/- 5.65 | |
| every other book | 19,920 | 2,514 | +3.21 | +2.32 | -0.36 | +0.10 +/- 2.22 | |
DK+FD minus the rest, realized: -4.5 [-10.3, +1.6] (not significant). By half: train +2.6 +/- 8.2, test -9.6 +/- 7.7. By sport (DK+FD): NBA -5.8 +/- 7.7 (3,161 picks), NHL +5.7 +/- 9.1, NFL -0.2 +/- 12.0 (365), NCAAB -15.5 +/- 14.5 (198). Other books: BetRivers -4.7 +/- 4.7, Bovada -0.4, BetMGM +3.4. DK and Fanatics are where the honest edge is most negative (-2.8 / -3.7) but realized does not separate them from the rest at these sizes.
## 4. What I built (all default off; PR 'Suggested: honest pregame edge')
- `honest_edge.py`: `SYNDICATE_BOARD_HONEST_EDGE=on` stamps `ev_pct_honest` on pregame rows (display field; no page shows it yet).
- `SYNDICATE_SUGGESTED_HONEST_MIN_EV_PCT=<x>` (needs the first key): a pregame row whose honest EV is below x is not Suggested (`honest_ev_below_min`). Share of the test picks with honest EV < 0 / < 1 / < 2: 23% / 37% / 66%. Only removes rows; price-difference picks above x stay.
- THE PAGE (web only, read time, no worker load): with `SYNDICATE_BOARD_HONEST_EDGE=on` on the web role, each pregame Suggested row's EV cell shows a second line "after normal closing drift: about +1% (+/-2)" computed in the browser from the row's own price and fair; "-5% or worse" at long odds. Off = no change. Today's/tomorrow's Suggested rows would read: Brissett pass TDs under +1.6, Brooks receptions over +1.2, Warren rushing att over +1.2, Johnson receptions over 0 (+0.1), Allen rushing att over +1.6, Nix rushing att under +1.4, Watson receiving yds over +0.2, Swift ATD +0.7, Charbonnet ATD 0, UNC/Illinois over 47.5 +1.2, Burden ATD -2.6, Williams ATD (+450) -8 so '-5% or worse', Man United corners over 13.5 (+520) '-5% or worse'.
- Two SEPARATE 01-05 items: (1) display key `SYNDICATE_BOARD_HONEST_EDGE=on` on the WEB role only (display only, betting change: no); (2) the hiding key `SYNDICATE_SUGGESTED_HONEST_MIN_EV_PCT=<x>` on refresh-worker (betting change: yes, own LOAD YES). Undo: remove the key, restart the role.
- Forward test: `.syndicate/prereg_2026-12-24_suggested_first_3h.md` (written 12-24 17:25Z).
## Limits
Realized ROI has SE about 2 points, so no cell proves or disproves a profit; fees and limits are not netted; DK/Fanatics rows are the picks where that book was the BEST price (not every DK quote); the close is the last pregame build within 120 min, not a settled closing line; pregame only.
