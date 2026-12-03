# Soccer pace input screen (H-PACE): FALSIFIED

Lane `soccer-pace-input-screen` (soccer-owner, session 965e2b26), 2026-12-03. The hypothesis and falsifier were pre-registered in the lane block (`a1c674573`) before any number below was computed.

## Question

The sim's `tempo_metrics.pace_seconds_per_event` is one of the soccer input gate's two standing alarms. It is consumed and never fed, so every match runs at the constant 12.0 (`possession_priors._pace_values`). It also sets the clock each event consumes (`event_simulator.py:160`). A team-level tempo could add resolution to O/U 2.5, where the model loses to the close mostly on resolution (71% of the gap, `findings_2026-10-05_soccer_ou_loss_source.md`).

Before any engine work: does a team tempo proxy carry over-2.5 information beyond what goal ratings already hold?

## Data

- Source: football-data `matches_<season>.csv` from the fleet (`~/syndicate-prod/data/soccer_source/*/history/`), copied 2026-12-03.
  - 9 leagues, seasons 2023/2024/2025 (3,228 / 3,226 / 3,227 rows) plus 566 rows from 2026.
- Features: each team's rolling mean over its prior matches in the same league-season, requiring at least 5 prior matches per team.
- Train: 2023+2024, n 5,566. Test: 2025 (2025-08-30..2026-05-24), n 2,783. All arms are scored on the same rows.
- Market: the CSV's `odds_over_2_5` / `odds_under_2_5`, de-vigged. 2,783 of 2,783 test rows have it.
- Tempo = home + away rolling mean of match events (shots + corners + fouls, both sides).

## Result (held-out log loss, 2,000-rep match bootstrap)

| comparison | diff (lower = better) | 95% CI |
|---|---|---|
| **PRIMARY: goals baseline + tempo vs goals baseline** | **+0.00006** | **[-0.00105, +0.00117]** |
| goals+shots baseline + tempo vs goals+shots | -0.00001 | [-0.00006, +0.00004] |
| goals+shots + fouls + corners vs goals+shots | +0.00058 | [-0.00034, +0.00152] |
| market + tempo vs market | 0.00000 | (fitted tempo coefficient -0.0000) |
| goals+shots proxy vs market | +0.00565 | [+0.00068, +0.01045] |

Other readings:
- corr(tempo, total goals) on test = 0.023.
- corr(tempo, market logit) = 0.068.

## Verdict

**FALSIFIED as registered.** The CI includes 0, and the point estimate slightly favours the baseline.
- Tempo carries no over-2.5 information beyond goal ratings.
- The market does not price it either.
- Shots add a little; fouls and corners add nothing.

**What it means for the engine:**
- Feeding `pace_seconds_per_event` from these sources would add a mechanism with nothing to drive it.
- It would also force a re-fit of the calibrated rates (`model_engine_standard.md`: mechanism vs estimator).
- Leave it unfed. The gate alarm stays, because the field really is unfed. This screen says a football-data tempo is the wrong feed for it, not that pace cannot matter.
- What the O/U gap is missing is not tempo. The remaining candidates are the ones the 10-05 finding named: lineup and news timing, and team-specific scoring tendencies beyond goals and shots.

**Scope limits:**
- This screens a PROXY, using logistic regression on rolling features. It does not run the sim with pace fed.
- It cannot rule out tempo from a richer source, such as passes or possessions per match, which the fleet does not hold.

Reproduce: `py -3 C:/tmp/soccer_pace/screen.py` (data `C:/tmp/soccer_pace/data/`, copied by `copy.sh`).
