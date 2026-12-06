# Sim accuracy program: green list v1 (lane sim-accuracy-scorecard)

> **RETRACTION 2026-12-04 ~12:20 PM CST: every SPREADS result below was graded in the wrong frame.**
> `live_served_grade.py` / `live_lag_check.py` scored spreads as `H - A + L > 0`; the ledger's `L` is the
> away-frame line, so home covers when `H - A > L` (`live_gameline_join.py` ~1610; caught by the college
> basketball owner: market Brier 0.229 right vs 0.261 wrong). Fixed in both scripts. Regraded (28d / since 11-19):
> - G2 NCAAB spreads repeat period>=2: +0.0024 [-0.006, +0.011] / -0.0005 -- PARITY, NOT GREEN.
> - G3 NBA spreads repeat period>=2: +0.016 [-0.007, +0.038] / +0.017 -- NOT GREEN; NBA spreads ALL LOSE +0.006 [+0.000, +0.011].
> - G4 WNCAAB spreads repeat period>=2: +0.018 [-0.003, +0.038] / +0.014 -- NOT GREEN; ALL LOSE +0.009.
> - NCAAB spreads first sighting >=10 pp q<=120: -0.0088 [-0.0136, -0.0043] 999 g / -0.0064 [-0.0120, -0.0007] 518 g -- passes,
>   but small and not at q<=30 (-0.0075 [-0.016, +0.001]). Probation at most.
> - NCAAF spreads (previously "LOSE"): first >=10 pp q<=120 -0.040 [-0.055, -0.025] 114 g / 10 d, since 11-19 -0.034 [-0.051, -0.016]
>   71 g / 5 d; repeat period>=2 -0.036 [-0.055, -0.016] 71 g / 7 d. Passes the bar; q<=30 too few games (34). Season ending.
> - NCAAF spreads WITHDRAWN 12-04 ~12:25 PM CST: only the first-sighting cut passes (10 dates); all >=10 pp rows -0.017 [-0.038, +0.003], 5-10 pp +0.002, q<=30 first -0.026 [-0.063, +0.017] 34 g; the football owner's broader grade (437 g, scorecard prob, alt lines) is +0.020 [+0.005, +0.036]. Not green or yellow; hold for a forward grade.
> - The spreads executability lines below are void. Totals and h2h used `H + A > L` / `H > A` and are unaffected
>   (G1 NCAAB totals, G5 NCAAF totals, WNCAAB totals probation stand).

Written 2026-12-04 ~00:45 CST. Betting change: no (a measurement; the rail owner decides any display rule).

## Success metric (Amyn, 2026-12-03)

"The point of our app is to actually create an edge via an accurate sim engine." A cell is GREEN only
when the sim's SERVED probability beats the market's fair on the result: Brier(model) - Brier(market) < 0
with the 95% game-bootstrap upper bound < 0, leave-one-date-out max < 0, >= 60 games, >= 5 dates, in
BOTH windows 11-05..12-02 (28d) and 11-19..12-02. Price-shopping gains do not count.

## Why not the model scorecard for live cells

`scripts/bucket_search.py grade_population` keeps the EARLIEST sighting per (sport, key, phase) and sets
p_model = fp + me/100 (lines 564-566). `mp` is null on 100% of NCAAB live totals rows and `me` is present on
~3-10% of rows (college basketball owner, matched-key test 12-04), so a key whose first live sighting
lacks `me` drops out, and the rest are early-game states. Its live verdicts are therefore not a read of
what the rail serves. Pregame (one board commit per key) is unaffected.

## Live grade on the served number

`scripts/sim_accuracy/live_served_grade.py <sport>`: fleet `<sport>_source/data/live_gameline_ledger`,
segment full, game_state live; p = model_home_win_prob, fair = market_fair_prob; finals from
`/api/board/game-chips`; push dropped; deduped per (event, market, line, score state).
"first" = first sighting of (event, market, side) at |p - fair| >= 10 pp; "repeat" = later, state_period >= 2.

| id | cell (all: full game, live, quote_age <= 30 s, |p-fair| >= 10 pp) | 28d | since 11-19 |
|---|---|---|---|
| G1 | NCAAB totals, first sighting | -0.033 [-0.042, -0.024] 406 g | -0.041 [-0.050, -0.031] 281 g |
| G1 | NCAAB totals, repeat period >= 2 | -0.029 [-0.039, -0.018] 487 g | -0.030 [-0.043, -0.018] 404 g |
| G2 | NCAAB spreads, repeat period >= 2 | -0.058 [-0.065, -0.051] 603 g | -0.059 [-0.067, -0.052] 503 g |
| G3 | NBA spreads, repeat period >= 2 | -0.046 [-0.063, -0.025] 112 g | -0.042 [-0.062, -0.021] 95 g |
| G4 | WNCAAB spreads, repeat period >= 2 | -0.053 [-0.069, -0.035] 139 g | -0.049 [-0.067, -0.030] 114 g |
| G5 | NCAAF totals, any sighting | -0.040 [-0.065, -0.014] 112 g / 10 d | -0.059 [-0.087, -0.030] 69 g / 5 d |

Probation: WNCAAB totals (since 11-19 -0.050 [-0.069, -0.028] 83 g; 28d parity); NHL h2h at q <= 120
(-0.028 [-0.053, -0.004] 95 g; not significant at q <= 30).

Never green (model loses): NBA totals (+0.025 [+0.002, +0.046] at q <= 30); live h2h in NBA, NCAAB,
NCAAF; NCAAF spreads (+0.053); soccer live totals, spreads, h2h; first sightings of any spread
(NCAAB +0.019 [+0.010, +0.028]).

### Executability (`scripts/sim_accuracy/live_lag_check.py`)

The model at t graded against the same line's next fresh fair 45-180 s later:
- Spreads hold: NCAAB -0.076 [-0.085, -0.066] 460 g, NBA -0.043 [-0.064, -0.021] 105 g, WNCAAB -0.046
  [-0.080, -0.010] 68 g; the fair does not drift toward the model. Not quote lag.
- Spread rows with p < 0.10 or > 0.90 LOSE (NCAAB +0.074 [+0.025, +0.127]); NBA spreads in the last 5
  min of Q4 are parity (+0.014); before that -0.059 [-0.076, -0.038].
- NCAAB totals is a SPEED edge: the fair moves 2-3 pp toward the model within ~2 min (+2.6 [+1.2, +4.3])
  and against that later fair the edge is gone (-0.011, CI spans 0). Real only if bet on that quote.

## Pregame (model scorecard state, both windows pass)

Soccer pregame props (paper-only for the live book): assists, shots, shots on target, anytime scorer;
strongest at disagreement 10+ (assists -0.0166 [-0.020, -0.013] 143 g). NHL pregame spreads -0.008
[-0.016, -0.000] 147 g (since 11-19 -0.012). Nothing else in NBA, NCAAB, NCAAF, NFL pregame passes.

## Revocation

Re-read nightly; a cell turns off when its rolling 14-day CI upper bound reaches 0.
