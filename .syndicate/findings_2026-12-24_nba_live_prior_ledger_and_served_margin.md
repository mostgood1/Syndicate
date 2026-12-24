# NBA live prior vs the logged live quotes, and what the served margin's 0.19 blend weight is -- area `nba-games`

## 1. Live prior vs REAL live quotes (live_gameline_ledger h2h full rows, quote age <= 120 s, one tick per minute per game, 242 games 11-18..12-23)
Signal = the cards page's live ML (1-w)*prior + w*scoreProb, w = elapsed/48; benchmark = the ledger's `market_fair_prob` at the same tick. Brier(signal) - Brier(market), CI by game, positive = worse than the market.
Check half (Dec 12-01..12-23, 149 games), by quarter: Q1 file +0.029 [+0.002,+0.057], shrunk +0.020 [-0.005,+0.045], served +0.013 [-0.007,+0.033]; Q2 +0.030 / +0.027 / +0.022 [+0.000,+0.043]; Q3 +0.035 / +0.036 / +0.033 [+0.017,+0.050]; Q4 +0.034 / +0.035 / +0.034.
By minutes left: 36-48 left: file +0.029, shrunk +0.020 [-0.007,+0.046], served +0.013 [-0.008,+0.034]; last 12 min all three +0.034 [+0.023,+0.044].
Answer: the served prior never beats the market, in any quarter or minutes-left bucket (every point estimate is positive). It only stops doing harm EARLY (first ~12-24 minutes, interval includes 0). From the 3rd quarter on, all three priors are
equally worse than the market by about +0.03: the prior has faded out and the page's own score-state probability (scale 6+0.35*minutes_left) is what loses. The native re-sim lane is level with the market: +0.0017 [-0.0034,+0.0074] (242 games).
Script: scripts/nba_live_prior_vs_ledger.py.

## 2. The served margin's "0.19 blend weight" is not model skill
smart_sim `score.margin_mean` (what the cards serve) is a heavily compressed number: std 1.87 vs the line's 6.85, slope on the line 0.225 (corr 0.83), residual std 1.05 points.
So (served - line) is mostly -0.78 x line, and its "weight" 0.19 mostly measures how actual margins relate to the line itself: actual ~ line slope 0.89 [0.73,1.05] overall, Oct-Nov 0.995 [0.80,1.20], Dec 0.60 [0.31,0.87] (December favourites covered less than the line implies).
Beyond the line, the sim's own residual has coefficient 0.62 [-0.50,+1.74] (Oct-Nov 0.78 [-0.51,+2.12]; Dec 0.19 [-1.98,+2.49]): nothing detectable, with a residual that moves the margin by about +-1 point.
Pre-registered decomposition (`.syndicate/prereg_2026-12-24_nba_served_margin_skill.md`), fit on Oct-Nov, 359 games: late line move -0.73 [-1.81,+0.18], injuries diff +0.16 [-0.84,+1.17], b2b diff -3.09 [-7.50,+0.94], raw model margin vs line -0.12 [-0.39,+0.16], served-line +0.16 [-0.24,+0.56].
No candidate's interval excluded 0, so by the rule nothing was frozen and the December check was NOT run. Conclusion: no carrier found; there is no pregame skill hint in the served margin. One deviation from the rule: I also regressed on the line itself (needed to read the 0.19).
Limits: the odds file is the last pregame snapshot, not a verified close; injuries_out and b2b are the sim's own context counts (no lineup-confirmation or late-news timestamp). Script: scripts/nba_served_margin_decompose.py.
