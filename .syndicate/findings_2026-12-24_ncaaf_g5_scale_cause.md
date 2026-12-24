# Why NCAAF live totals (G5) flipped from losing to beating the market: the #780 probability scale, not the model (owner ncaaf-games, 2026-12-24, read-only, betting change no)

Task: the evaluation owner (PR 394) found G5 lost to the market until 11-08 and beat it from 11-09, cause unknown. It listed the #791 alias join as the strongest candidate.

## Cause
**`#780`'s NCAAF totals probability scale, k = 2.48, loaded 11-13 (first scaled ledger rows 11-14), not 11-09.** `live_gameline_join._TOTALS_PROB_SCALE_BY_SPORT["ncaaf"]` shrinks the engine's P(over) toward 50% (logit / k). Its comment says it was fitted 11-13 on the over-confident pre-load ledger (94,505 states / 325 games, walk-forward gain -0.015 Brier). From then the ledger (v7) carries `prob_scale` and `model_home_win_prob_unscaled`, so the engine's own number can be recovered.

## Evidence (same population and rule as PR 394: strict, quote <= 30 s, gap >= 10, one row per game/line/score, game-clustered bootstrap, 2,000 draws, seed 7)
| rows | games | Brier gap, model - market, served prob | same rows, UNSCALED prob |
|---|---|---|---|
| before 11-14 (no scale in the ledger) | 239 | +0.0569 [+0.0313, +0.0813] | same (nothing scaled) |
| 11-14 on, prob scaled (k 2.48) | 188 | **-0.0290 [-0.0485, -0.0087]** | **-0.0017 [-0.0433, +0.0401]** |
| 11-14 on, all strict rows, no gap filter | 193 | -0.0100 [-0.0176, -0.0018] | +0.0021 [-0.0143, +0.0200] |
| 11-14 on, prob UNSCALED (the 16 games where the field is absent) | 16 | +0.0065 [-0.0271, +0.0383] | same |

Read: the break is on 11-14, the first scaled day (the evaluation owner's "11-07 bad, 11-14 good" Saturdays). On the identical games and rows, the engine's own probability is at parity with the market (-0.0017, interval spans 0); the scaled one beats it. So the post-11-09 record is the scale doing its job on out-of-sample games, not a change in the model's skill. The alias join (#791) is NOT the cause: it adds games, and the same rows flip when only the probability is unscaled. Season phase is not needed either.

## What it means for G5
1. G5's green rests on the scale. The scale was REPLACED at the 12-12 load (#835: `SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION=on`, `SYNDICATE_LIVE_TOTALS_PROB_SCALE_NCAAF=1`, todo.md line 1076): ledger rows from 12-15 carry `prob_scale` 1.0 and a different probability. So the 204-game post-11-09 record is the OLD mechanism's, and the bowl games are priced by the new one. The pre-registered bowl read (PR 394, interim 01-05) is the first evidence for #835's numbers; it must not borrow the 11-09-on record.
2. The scale was fitted on the very rows the pre-11-14 loss comes from, so 'lost before, wins after' is a fit then an out-of-sample hold, which is the good outcome for the scale, and says nothing about the raw engine (parity at best).
3. The evaluation owner's fragility note still applies: the scaled rows rest on a handful of Saturdays (11-14, 11-21, 11-28), and I did not recount the date weights.

## Not measured
- #835's own 12-15+ rows: too few graded games (bowls only) for an interval; read on 01-05.
- The fleet env was not read (secrets file); the 12-12 load comes from todo.md and the ledger's `prob_scale`.

## Today's bowls: can G5 show green, and what does the new pricing score (added 2026-12-24 ~17:15Z)
- G5 is a browser rule (`LIVE_RAIL_SIM_RULES`, copy of `bet_slip.RULES` `L_ncaaf_totals`): gap >= 10, quote <= 30 s. Nothing in the live path blocks bowls: `apply_postseason_display_guard` runs on the pregame book grid only. Bowl live rows were priced and qualifying on every bowl ledger day 12-15..12-23.
- The #835 pricing (scale 1.0 + calibration, loaded 12-12) on its own games: ledger has 16 graded bowl games, 12-15..12-23 (no ledger file for 12-12..12-14). G5 rows, strict, quote <= 30 s, gap >= 10: **+0.0065 [-0.0271, +0.0383]**, 622 rows; non-strict +0.0033 [-0.0295, +0.0351]. All strict rows: +0.0039 [-0.0137, +0.0221]. A tie with the market, no proof.
- Hold built, default off: `SYNDICATE_NCAAF_TOTALS_GREEN_HOLD=on` drops the rule from `bet_slip.active_rules()` and `/api/rail-watch/sim-rules` adds `held_rules`, which the page removes from its list (hand copy included). Test: `tests/test_ncaaf_totals_green_hold.py`. It is a betting-surface change only when turned on (display + slip; no order, stake or grade moves). Turning it on needs a web reload (env at `up` for a role; page picks it up within 10 min).
