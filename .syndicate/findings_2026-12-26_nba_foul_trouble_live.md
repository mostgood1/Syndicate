# NBA foul trouble vs the live line: minutes really are lost, but the price test is too small to read and shows no edge (run 2026-12-26; betting change: no)

Rules: `prereg_2026-12-26_nba_foul_trouble_live.md`, committed (60f8933e5) before the run. Script `scripts/nba_foul_trouble_live_test.py`, raw `data_2026-12-26_nba_foul_trouble_live_result.json`. Same 272 games (153 fit, 119 test) and same price rule as the shot-quality test (PR 501). One run, nothing changed after reading it.

**Result: NO on the bet test (UNREADABLE, 82 and 77 bets against the required 100, nothing near a pass). The mechanism is real: players in foul trouble at the half lose minutes. A faint, same-signed spread slope in both periods is a lead for more data, not a finding.**

## Mechanism (descriptive, no prices)
At the half, rotation players (10-game average 20+ minutes) with 3+ fouls: 244 players; without: 3,244. Final minutes as a share of their normal: 0.921 vs 0.994, difference -0.073 [-0.099, -0.048] (game-clustered). So about 7% of a normal night is lost on average when in trouble at the half (confounded by blowouts, which also pull starters). The registered flat guess of 30% lost minutes was far too large; the true average loss is about 7% across all such players.

## Primary: ROI at the quoted price (test games, 12-01 on)
| market | bets | games | ROI | one-sided 97.5% lower bound | placebo 95th pct | verdict |
|---|---|---|---|---|---|---|
| Totals, UNDER when scorers are in trouble | 82 | 82 | -3.4% | -24.1% | -1.8% | UNREADABLE (82 < 100) |
| Spreads, back the team with fewer lost points | 77 | 77 | +6.7% | -14.8% | +7.1% | UNREADABLE (77 < 100); below the placebo 95th percentile |
Halves: totals -5.7% then -1.8%; spreads -20.5% then +27.0% (placebo medians about -10%): a swing between halves, not a stable edge.

## Secondary: slope of the result against the live line on the signal (all game-breaks with a quote)
| | test (n 351, 119 games) | fit (n 403, 151 games) |
|---|---|---|
| Spreads, per point of lost-points difference (expected positive) | +0.62 [-0.09, +1.44] | +0.36 [-0.19, +0.89] |
| Totals, per point of lost points (expected negative) | +0.20 [-0.45, +0.81] | -0.19 [-0.82, +0.50] |
The spread slope has the expected sign in both periods and in 5 of 6 break cuts, but no interval excludes 0 and the two totals slopes disagree in sign. The flat 0.30 lost-minute share is also known to be too high, so the signal's scale is off even if its direction is right.

## Reading
- Consistent with 484 A2, which found foul trouble already in the market. This test does not overturn that: it cannot see a gap smaller than roughly 0.6 points per point of signal at these sample sizes.
- The one thing worth more data is the spread direction. It is a hypothesis from reading these results, so it needs a fresh pre-registration with the signal rescaled (the measured 7% loss, not 30%), tested only on games after 12-23 (not yet recorded). Not counted as a find.
- Counted tries on live NBA game lines: 484 A2, shot quality (PR 501), this one.
