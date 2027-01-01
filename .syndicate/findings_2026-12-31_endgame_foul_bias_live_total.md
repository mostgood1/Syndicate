# End-game fouling bias of our live total (2026-12-31)

betting change: no. Measurement only; nothing turned on. Reserved dates (from 2026-12-22) not read.

Method: for every finished regulation game (ESPN final, no overtime), readings of the live re-sim (`live_evidence`, source live_resim, not carried, not a lagging score, reading lag under 90 s) in the last period within 45 s of 6, 4, 3, 2 and 1 minutes left. Diff = final game total minus our live `proj.total`, by the margin at the reading. Positive = more points than our number expected. Fit on earlier dates, checked on later dates. Script `scripts/basketball_hunt/endgame_foul_bias.py`.

Fit dates: men's and women's 2026-11-09..12-01, check 12-02..12-21. NBA fit 12-08..12-14, check 12-15..12-21 (after the exact-target calibration). Each cell: mean +/- SD (n games).

## Men's college (2nd half)

| min left | set | margin 0-3 | 4-8 | 9-12 | 13-19 | 20+ |
|---|---|---|---|---|---|---|
| 6 | fit | -1.2 ± 6.5 (n125) | -0.1 ± 7.0 (n174) | +1.3 ± 8.1 (n122) | +0.5 ± 6.1 (n152) | -0.3 ± 5.5 (n185) |
| 6 | check | -2.2 ± 6.3 (n79) | -0.1 ± 8.5 (n110) | +1.9 ± 7.1 (n73) | +1.4 ± 6.0 (n104) | -0.9 ± 5.6 (n121) |
| 4 | fit | -1.3 ± 5.9 (n134) | +0.5 ± 6.1 (n180) | +1.6 ± 6.2 (n135) | +0.6 ± 5.7 (n146) | -0.2 ± 4.7 (n226) |
| 4 | check | -2.0 ± 5.4 (n74) | +0.7 ± 8.0 (n137) | +2.3 ± 6.0 (n66) | +1.4 ± 5.3 (n116) | -0.8 ± 4.2 (n152) |
| 3 | fit | -1.9 ± 5.3 (n137) | +1.0 ± 5.4 (n191) | +1.6 ± 6.0 (n122) | +0.4 ± 5.0 (n130) | -0.6 ± 4.2 (n224) |
| 3 | check | -2.2 ± 4.4 (n85) | +0.1 ± 5.5 (n114) | +2.5 ± 5.8 (n80) | +1.5 ± 5.6 (n105) | -0.5 ± 3.6 (n162) |
| 2 | fit | -2.1 ± 4.5 (n132) | +1.2 ± 5.2 (n164) | +1.7 ± 5.4 (n125) | +0.6 ± 4.0 (n138) | -0.5 ± 3.2 (n210) |
| 2 | check | -2.8 ± 3.9 (n85) | +0.4 ± 4.6 (n131) | +2.7 ± 5.6 (n78) | +0.6 ± 4.1 (n94) | -0.3 ± 3.0 (n152) |
| 1 | fit | -1.9 ± 3.9 (n136) | +2.3 ± 4.1 (n189) | +2.1 ± 4.8 (n127) | +0.2 ± 2.6 (n130) | -0.7 ± 2.1 (n221) |
| 1 | check | -2.0 ± 3.1 (n97) | +1.6 ± 3.6 (n127) | +2.1 ± 3.7 (n84) | +0.0 ± 2.6 (n91) | -0.6 ± 2.4 (n147) |

## Women's college (4th quarter)

| min left | set | margin 0-3 | 4-8 | 9-12 | 13-19 | 20+ |
|---|---|---|---|---|---|---|
| 6 | fit | -1.2 ± 5.8 (n18) | +1.3 ± 6.5 (n33) | -0.1 ± 5.7 (n23) | +2.2 ± 4.9 (n33) | -0.8 ± 5.4 (n110) |
| 6 | check | +0.9 ± 6.2 (n55) | +1.4 ± 6.5 (n80) | +2.8 ± 6.7 (n55) | +2.3 ± 5.5 (n73) | +0.2 ± 5.8 (n150) |
| 4 | fit | -0.0 ± 3.3 (n16) | +0.9 ± 4.5 (n34) | +1.4 ± 5.8 (n26) | +1.5 ± 4.6 (n29) | -1.0 ± 4.5 (n118) |
| 4 | check | +1.0 ± 4.2 (n45) | +1.8 ± 5.2 (n59) | +3.1 ± 6.1 (n59) | +1.5 ± 5.0 (n88) | +0.1 ± 5.1 (n155) |
| 3 | fit | -0.3 ± 3.6 (n16) | +1.5 ± 4.8 (n26) | +1.1 ± 5.2 (n24) | +1.1 ± 4.0 (n41) | -0.6 ± 3.6 (n119) |
| 3 | check | -0.0 ± 4.2 (n52) | +2.6 ± 4.6 (n67) | +4.6 ± 6.4 (n51) | +0.8 ± 4.1 (n84) | +0.3 ± 4.1 (n146) |
| 2 | fit | +0.2 ± 3.3 (n16) | +2.1 ± 4.6 (n32) | +0.8 ± 4.0 (n20) | +0.8 ± 3.1 (n32) | -0.9 ± 3.0 (n119) |
| 2 | check | +0.5 ± 4.0 (n57) | +3.4 ± 4.5 (n73) | +3.4 ± 5.2 (n50) | +1.0 ± 4.0 (n80) | -0.3 ± 3.1 (n150) |
| 1 | fit | +0.2 ± 3.2 (n20) | +2.1 ± 3.6 (n29) | +1.6 ± 4.0 (n30) | -0.0 ± 2.1 (n29) | -0.7 ± 2.1 (n119) |
| 1 | check | +0.9 ± 4.2 (n57) | +3.6 ± 3.7 (n92) | +1.8 ± 3.4 (n52) | +0.6 ± 2.9 (n78) | -0.4 ± 2.2 (n167) |

## NBA (4th quarter)

| min left | set | margin 0-3 | 4-8 | 9-12 | 13-19 | 20+ |
|---|---|---|---|---|---|---|
| 6 | fit | -3.4 ± 1.0 (n2) | -3.2 ± 5.5 (n9) | +1.6 ± 3.5 (n2) | +1.9 ± 6.7 (n4) | -0.3 ± 3.9 (n6) |
| 6 | check | -2.4 ± 6.1 (n8) | +0.2 ± 4.7 (n12) | +1.8 ± 5.2 (n3) | -0.4 ± 6.8 (n6) | +3.2 ± 5.0 (n9) |
| 4 | fit | -2.6 ± 3.2 (n6) | -0.0 ± 4.0 (n6) | +1.0 ± 2.9 (n5) | +1.5 ± 4.5 (n4) | +1.2 ± 2.7 (n8) |
| 4 | check | -1.3 ± 4.8 (n9) | +0.5 ± 4.0 (n7) | -0.2 ± 3.8 (n7) | -1.4 ± 4.3 (n3) | +3.8 ± 5.3 (n5) |
| 3 | fit | -1.9 ± 2.2 (n5) | -0.2 ± 5.0 (n4) | +0.4 ± 2.0 (n6) | -0.9 ± 2.0 (n5) | +0.1 ± 2.5 (n6) |
| 3 | check | -0.7 ± 3.0 (n4) | -1.4 ± 5.1 (n7) | +1.1 ± 3.3 (n5) | +4.9 ± 7.2 (n3) | -0.4 ± 3.1 (n8) |
| 2 | fit | +1.2 ± 2.9 (n8) | +0.3 ± 0.8 (n4) | +2.2 ± 0.5 (n2) | +0.3 ± 1.9 (n3) | -0.5 ± 2.5 (n5) |
| 2 | check | -2.6 ± 3.5 (n9) | +0.1 ± 1.4 (n2) | +0.9 ± 4.7 (n6) | +2.3 ± 7.2 (n5) | -0.7 ± 2.6 (n9) |
| 1 | fit | +0.4 ± 2.2 (n4) | +2.1 ± 2.7 (n9) | -0.3 ± 2.1 (n2) | -0.3 ± 2.9 (n5) | -2.3 ± 2.4 (n5) |
| 1 | check | -2.2 ± 2.4 (n8) | -0.2 ± 2.1 (n7) | +1.2 ± 4.4 (n8) | +1.4 ± 4.6 (n5) | -1.9 ± 2.6 (n5) |

## Reading

- Men's and women's college both show the same shape, in fit and in check: **margin 4-12 scores 1 to 3.6 points MORE than our number** from 4 minutes on (fouling to stop the clock), **20+ scores about 0.5 FEWER** (starters out, clock running), and **margin 0-3 is a wash or a little fewer in men's (-2) and about zero in women's**. Effects are largest at 2 and 1 minute left (+2 to +3.6 in women's 4-12, +1.6 to +2.7 in men's 4-12).
- The check set (later dates) is the same sign as the fit in every 4-12 cell for both sports; its size differs, women's check is larger than its fit (+3.4 to +4.6 against +0.8 to +2.1 at 3-2 minutes), so the table should be treated as +/- 1.5 points, not exact.
- Spread: SD of final minus our number is 2.2-2.6 at one minute (20+ bucket) up to 6-8 points at 6 minutes; an alert gap of 3 is inside the noise before the 3-minute mark.
- NBA: only two weeks and fewer saved readings (single-digit cells), so **no usable NBA table yet**; signs are mixed. Do not apply a correction there on this evidence.
- **Suggested use:** add the men's/women's fit-plus-check mean for the game's margin bucket and time left to our number before comparing with the market (for 4-12 margins at 3-1 minutes left about +1 to +3; for 20+ about -0.5), and raise the alert threshold rather than apply a correction before 4 minutes left.

## Engine mechanisms (`SYNDICATE_NCAAB_LIVE_MECHANISMS`)
Not compared. No saved reading carries the mechanisms flag (`live_evidence.inputs` has no `mechanisms` key on any day I sampled: 11-15, 12-05, 12-31), so there are no saved games produced with it on. Comparing it would need a replay of the engine on stored game states with the flag set, which is a separate run; not done and nothing turned on.
