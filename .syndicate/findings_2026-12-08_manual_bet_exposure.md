# Manual sportsbook bets as held exposure -- 2026-12-08 (lane portfolio-monitor; betting change yes when loaded)

Ask (coordinator 05:32Z, from Amyn's priority): the portfolio must read the decision engine's "I placed this" log
(Amyn's own DraftKings / Fanatics bets) as exposure so automation does not double the same game or side.

## Built (default-off)

- `syndicate/features/shared/manual_exposure.py`: each OPEN manual bet -> one held leg (`venue` = `manual_<book>`,
  `position_key` = `manual:<id>`, stake = `stake_dollars`) for `event_concentration.verdict_for`.
- `pipeline/execute_portfolio.py` (the #711 block, LIVE money only, only when `SYNDICATE_LIVE_EVENT_CONCENTRATION` is
  shadow/on -- on today on live-odds-worker, cap $50): manual legs join `ec_held` for that `event_id`.
  - R1: a manual bet on a game axis (margin = spread/ML, total, one club's total, one player's stat; per segment)
    refuses an automated leg on that axis `axis_held_live`, blocking_key `manual:<id>`.
  - R2: manual dollars count toward the per-game cap; automation gets only the room left (trim or refuse).
- Switch `SYNDICATE_EVENT_CONCENTRATION_MANUAL_EXPOSURE`: off (absent) | shadow (logs `MANUAL_EXPOSURE_SHADOW
  would=...`, order unchanged) | on. Unknown value = off.
- Tests `tests/test_manual_exposure.py` (10, incl. executor reachability off/on/shadow) + `test_event_concentration.py`.

## Contract the decision engine provides

ONE function, `syndicate.features.shared.decision_manual_bets.open_manual_bets() -> list[dict]`, storage theirs
(keyvalue list via `refresh_state_store` preferred: web writes, workers read). Until it exists the reader logs
`MANUAL_EXPOSURE_NO_SOURCE` once and counts nothing. Fields per bet:

| field | meaning |
|---|---|
| `id` | stable per bet |
| `book` | `draftkings` / `fanatics` |
| `event_id` | the BOARD's event id (no id = not counted; never guessed) |
| `sport`, `market`, `segment` | board vocabulary (`spreads`, `h2h`, `totals`, `team_totals`, `player_*`; `full`/`h1`/...) |
| `side`, `line`, `player_name` | as the board row |
| `stake_dollars` | dollars risked |
| `american_price` | optional |
| `status` | `open` counts; `settled` / `void` / `cashed_out` do not |

## Open

- Pregame plan budget (`bankroll_manager.apply_exposure_budgets`) does not read manual legs. The executor check above
  covers every LIVE-money order, pregame included, so it is not needed to stop a double; it would only re-size plans.
