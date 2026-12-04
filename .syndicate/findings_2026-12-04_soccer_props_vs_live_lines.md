# Soccer: why props beat the market and live game lines lose (read-only) — 2026-12-04

Soccer owner (lane `soccer-owner`, session 965e2b26). Asked by the coordinator 13:02Z 12-04, against
the projection-accuracy plan. Read-only: no sim, no benchmark (the host was short of RAM). Nothing is armed.

## Source

The fleet optimizer, `~/syndicate-prod/data/reports/model_scorecard/model_scorecard_optimizer.json`,
generated 2026-12-04 11:30Z. Every priced line is graded, not only published ones.

- `w*` is the share of the model's lean away from the market that is real.
- `gap` is the model's Brier minus the market's Brier (negative = model better).
- Reproduce with `C:/tmp/soccer_props_vs_live/cells.py` (runs in WSL with system python3).

| cell | phase | w* [95% CI] | gap | games |
|---|---|---|---|---|
| assists | pregame | 1.02 [0.92, 1.11] | -0.0077 | 147 |
| shots on target | pregame | 0.88 [0.78, 0.98] | -0.0058 | 217 |
| shots | pregame | 0.83 [0.72, 0.94] | -0.0053 | 218 |
| anytime scorer | pregame | 0.82 [0.71, 0.93] | -0.0052 | 217 |
| assists | live | 0.93 [0.80, 1.06] | -0.0055 | 122 |
| shots on target | live | 0.69 [0.54, 0.84] | -0.0021 | 186 |
| shots | live | 0.53 [0.36, 0.70] | -0.0004 | 187 |
| **h2h (3-way)** | **pregame** | **0.06 [-0.59, 0.70]** | +0.0112 | 110 |
| **spreads** | **pregame** | **-0.13 [-0.59, 0.38]** | +0.0169 | 295 |
| totals | pregame | 0.55 [-0.01, 1.09] | -0.0009 | 300 |
| **h2h** | **live** | **-0.24 [-0.81, 0.35]** | +0.0126 | 184 |
| spreads | live | 0.40 [0.19, 0.61] | +0.0100 | 269 |
| totals | live | 0.35 [0.10, 0.62] | +0.0112 | 271 |

## What separates them

1. **The props' edge is player SHARE.** A prop prices how a team's volume splits among its players:
   usage, starters and penalty takers. That information is the sim's own, and the prop books price it
   loosely. A team-level error scales a whole team up or down. Over many players and both sides, much
   of that cancels, which is why props keep w* near 1 even while the side rating is weak.
2. **Game lines are pure team strength, and the sim's SIDE strength carries no information beyond the
   market.**
   - Pregame h2h has w* 0.06 and spreads have w* -0.13; both lose.
   - This matches the 10-16 and 10-19 findings: favourites are underrated by about 4-5 points whoever
     the club, and a global scale or removing the clamp did not fix it.
   - The sim's TOTAL does carry some signal (w* 0.55, gap slightly negative).
3. **The live lens inherits that prior and adds nothing the book lacks.**
   - `simulate_live_paths` (`features/live_lens.py`) resumes the match from the same history ratings
     (`poll_soccer_live_state.py` around line 434).
   - It adds only score, clock, stoppage and red cards. It reads no in-game shots, xG or possession, and
     the book does.
   - So live h2h leans exactly where the side prior is wrong, and it loses most (w* -0.24).
   - Live totals and spreads lose less, because score and clock dominate as the match runs down.
   - Live props stay positive because they add the player's own observed shots so far.
4. **The market anchor exists and is off.** `SYNDICATE_SOCCER_MARKET_ANCHOR_WEIGHT` defaults to 0.0
   (`scripts/build_soccer_artifacts.py:_soccer_anchor_weight`), and the fleet env does not set it (read
   12-04). It anchors team ratings in the PREGAME producer. Turning it on is a mechanism change that
   needs the dependent rates re-fit (model_engine_standard §4.4). It would also move the prop team
   volumes that currently win.

## Proposal (one, default-off): anchor the LIVE lens's side strength to the pregame market

- **Switch:** `SYNDICATE_SOCCER_LIVE_SIDE_ANCHOR` (absent = off = byte-identical).
- **What it does:** at the first live tick of a match, solve one supremacy shift, in effect home
  attack up and away attack down by the same amount. Choose the shift so that the lens's own kickoff
  state (0-0, full clock) reproduces the de-vigged pregame consensus h2h.
  - Take that consensus from the odds the board already holds, frozen at kickoff.
  - Keep the sim's own total; that is where its pregame signal is.
  - Cache the shift per match.
  - Every later tick resumes from the anchored ratings, so score, clock, stoppage and red cards still
    move the numbers.
- **Why live first, not the pregame anchor:**
  - It touches no prop volume, so the cells that win are untouched.
  - It runs one 1-D solve per match per day, not a league re-fit.
  - It gives the h2h/spreads/totals rows a kickoff prior the market agrees with. Any lean that is left
    is the in-play mechanism's own, which is the only part the sim can win on.
- **Expected:** live h2h and spreads move from losing to about parity. Real edge then appears only
  where the in-play mechanics beat the book; the stoppage fix and red cards are the candidates. Parity
  is not edge, but it removes a known drag on every live soccer line.
- **Pre-registered test, before any code goes on:**
  - Replay every graded live soccer h2h/spreads/totals row from 11-05 to 12-03 with the anchor off and
    on, using the existing `scripts/backtest_soccer_live_lens.py` path with frozen closes.
  - Score on the same rows with a game-clustered bootstrap.
  - **Pass:** the live h2h Brier gap moves toward 0 with a 95% CI that excludes the off arm's value,
    and live spreads and totals do not get worse.
  - **Falsified:** the h2h gap does not improve. That would mean the live loss is in-game information
    (shots, xG), not the prior, and the next lever is an in-game xG feed instead.
- **Scope:** paper-only (soccer), so not a betting change.
- **Cost:** heavy enough (a sim replay) that it waits for the host to be cleared for sims.
