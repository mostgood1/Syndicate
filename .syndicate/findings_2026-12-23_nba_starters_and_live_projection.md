# NBA starter flags and the live star under-projection, 2026-12-23 -- area `nba-games`

## 1. build_starters bug: confirmed
`build_starters` divided a player's starts by the team's last 5 games, so games he missed counted as non-starts.
Measured on 11-18..12-20 (ESPN `player_checks`, 215 games, 2,132 actual starters with a flag row): 326 (15%) were flagged
non-starter (the owner's 467/2,389 = 20% counted starters with no row too). Curry 12-10: 0.2 (he played 1 of the last 5).
Fix (OFF by default, `SYNDICATE_NBA_STARTER_PLAYED_DENOM=1`): starts / games he PLAYED in the same window. Fewer than
STARTER_MIN_PLAYED appearances falls back to the team-window share. MIN_PLAYED picked from {1,2,3} on the same window (small selection).
Starter-flag Brier vs actual starter, as-of every date 11-18..12-20 (no fitting; a rule): old .0814, new .0723; difference
-0.0091, 95% CI [-0.0112, -0.0070], bootstrap clustered by game. Starters flagged non: 326 -> 263. Non-starters flagged starter: 106 -> 120 (the cost).
`scripts/eval_nba_starter_denominator.py <processed_root>` reproduces it.
NOT measured: the effect on game-sim or props accuracy against closing lines. That needs a historical re-sim per date.

## 2. The live "10-13 points low" is NOT a live mechanism
Replayed the persisted pregame `engine_inputs` (12-10 MIA_CLE) through `simulate_pbp_game_boxscore(state=None)`, no live state at all:
Giannis 13.7 pts (live first tick that night: 13.94; pregame props mean_pts 25.9; pred_pts 28.1). So live minutes, lineup
sampling after tip, foul/blowout rules are exonerated for this gap; it is in the engine's own tip-off output.
Across 4 games (12-10): scorers with pred_pts >= 20 sit -4.5 pts below the pred_pts scaled to the team target; mid scorers (10-20) sit +1.4 to +1.9.
Two parts:
 a) minutes: `_sim_min` shrinks with starter_prob (Curry 6.4 min at starter_prob 0.2; Giannis 27.1 vs roll10 32.0 at 0.6). Item 1 feeds this.
 b) usage flattening even at right minutes (SGA -6.2, Mitchell -4.9; Jokic +1.7): shot share is 0.8x(0.75 log1p(rate)+0.25 minutes)+0.2 log1p(pred_pts)
    (`engine._player_usage_weights`, `_loop_shot_share`). Removing log1p and going rate-only moved Giannis 13.7 -> 13.3 (no help), so the compression is not the whole story; cause of (b) NOT found.
Not changed: mechanism changes need a refit (model_engine_standard).

## 3. Anchor test (pre-registered, `prereg_2026-12-23_nba_sim_anchor.md`): FAILS part 1, so no pass
Replay of all 215 games 11-18..12-20 (`scripts/replay_nba_sim_anchor.py`, scored by `scripts/score_nba_sim_anchor.py`). Held-out 12-04..12-20, 100 games.
- Player points MAE vs actual: A 5.72, C-A -0.14 [-0.26, -0.04] (better).
- Game lines vs the pregame consensus in game_odds (NOT a confirmed close): |total-line| A 3.60, C-A +4.78 [+3.80, +5.74]; |margin-line| A 2.07, C-A +2.27 [+1.56, +3.03]. The anchor breaks the team total (mean -7.2 points, 80% of games move more than 5)
  (scaling per-player shot weights moves the sim's team total by up to 29-36 points on some games although the targets are unchanged), so part 1 fails.
- Part 2 (live props vs books) and the starter-fix arm were NOT built. Result: not a pass; anchor stays off.

## 4. Anchor v2 development, 2026-12-24 (dev dates < 12-04 only; 3 games of 11-20)
Two attempts to hold the team total: (a) rescale the engine's team target each iteration (ANCHOR_V2=1); (b) normalise the per-player multipliers to a minutes-weighted mean of 1 (ANCHOR_NORM=1).
Both still leave the team total ~10-14 points below the original target (e.g. ATL_CHA 116.7/108.1 -> 105.6/90.7 with (b)), and stars do not converge (Davis 17.7 -> 14.3 vs pred 22.7).
Conclusion: reweighting shot volume inside the engine fights its exact-target solver; shot weights also feed the make-rate and efficiency solve. v2 as pre-registered would fail rule B.1 on current evidence; not run on the fresh window.
Proposed alternative (not built): leave the engine alone and rescale each player's projected REMAINDER at read time by (pregame prop projection / engine pregame mean), team-total preserving; it changes live display only.
