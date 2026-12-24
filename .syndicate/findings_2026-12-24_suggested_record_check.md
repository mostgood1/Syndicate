# Suggested record, rebuilt from raw rows (evaluation owner, 2026-12-24; betting change: no, nothing loaded)

Question (coordinator, from the decision-engine owner's PR 413): Suggested claims about +3.2% and returns about zero. Is that right, built without their script? Scripts: `scripts/evaluation_feeds/suggested_record_check/`.

## 1. Counting and settling
- Source: opportunity-population ledger, first `sg=true` pregame sighting per line (k = event|market|player|segment|side|line), kickoff 10-14..12-24. 25,333 unique lines; 24,510 settled in `suggested_set_state.json`; 71 pushes and 320 `extra_dnp_void` and 69 other ungradable are left out; 177 are too recent to settle; 185 kick off after 12-24.
- My price (first sighting) equals the stored price on all but 26 picks. Return computed by me from y and price: **-0.74% [-2.88, +1.33]**, 24,510 picks, 2,701 games (game-clustered bootstrap). PR 413: -0.71% [-2.87, +1.55] on 24,492.
- DraftKings + Fanatics (best-price book): -4.24% [-9.62, +1.27], 4,574 picks (DK -2.52, Fanatics -6.41). PR 413: -4.27%.
- Independent settlement: 5,972 full-game h2h/spread/total/alternate picks from ESPN finals, 0 disagreements. 7,567 NBA player props from ESPN box scores, 2 disagreements (Caleb Martin R+A over 6.5, ESPN 7, stored loss; Domantas Sabonis assists under 3.5, ESPN 4, stored win). NOT re-settled by me: NHL/NFL/NCAAF/soccer props and period markets (about 45% of picks), which rest on the shared settler.
- Voids: NBA player voids checked against box scores: 64 confirmed did-not-play, 141 absent from the box score, 0 voided for a player who played. Pushes left out is the right treatment (counting 71 pushes as 0-return bets gives -0.739%).
- Missing losers: if all 69 other-ungradable lost, the return would be -1.02%; if all 177 unsettled recent picks lost, -1.45%. They cannot move it past that.
- Duplicates: lines are unique. 1,161 lines (2,328 picks) have both sides suggested (return -0.10%, noise). Ladders counted once: -0.11% [-1.75, +1.52] over 17,941 ladders.
- Coverage: only 2,035 of the 24,510 picks kick off before 11-19 (8%). The recorder held about half the suggested lines before 11-19 (findings 11-18), and pregame Suggested was rare early, so the window reads mostly 11-19..12-23. By half: kickoff before 12-01 +1.24% [-2.32, +4.96] (9,908), 12-01 on -2.08% [-4.76, +0.67] (14,602).
- By type: main lines -3.85% [-7.54, +0.70] (3,317), alternates -2.14% [-7.41, +3.61] (8,163), props +0.93% [-1.21, +2.98] (13,030).

## 2. Edge at the close and the 3-hour result
Close = last pregame consensus fair in `decision_records/*.pregame_lines` (`last.market.p_market`), kept when within 120 minutes of kickoff: 15,392 picks (20,941 joined at any gap).
| | claimed | same price vs close fair | realized |
|---|---|---|---|
| within 120 min of close | +3.17 | +2.23 [2.09, 2.37] | -1.24 [-3.72, +1.27] |
| first seen within 3 h (5,446) | +3.18 | +2.65 [2.53, 2.77] | -1.09 [-4.99, +3.12] |
| first seen 3-12 h (6,491) | +3.13 | +2.20 | -1.53 |
| first seen over 12 h (3,344) | +3.25 | +1.61 | -0.93 |
PR 413 close edge +2.22 [2.08, 2.36] matches. Its shortfall within 3 h (0.52-0.58) matches mine (0.53), but that is 83% of the claim kept, not "89-91%". Direction holds: the closer to kickoff, the more of the claim survives. Realized is below zero in every slice, with intervals of about +-4 points. Caveat: a line that moved away has a different key and drops out of the close join, so the close edge is read only on lines that survived to the close (15,392 of 24,510).

## 3. Surfaces quoting a Suggested record
- No web template or blueprint reads a Suggested record. The board shows each row's claimed EV only.
- `reports/suggested_set/suggested_set_latest.json` (daily, 28d, all sports, earliest sighting per day, live included): 88,078 bets, -1.31% [-2.34, -0.24], ladders once -1.15%. Worse than the pregame-only number, and it excludes nothing the pregame set has.
- Cheat sheets "Syndicate picks" (scorecard 10-15..12-23): v9 +9.3% [-14.8, +33.4] over 52 games, v10 +6.1% [-16.5, +30.8] over 56 games, "within noise". Pooled over all versions: -1.5% over 645 bets (-9.4 units). "Price plays" pooled: -0.5% over 2,322 bets. These sheets promote a subset at the price shown at publication.
- The 11-02 grade's "ladders once +1.8%" is stale; the same measure is -0.11% now.
