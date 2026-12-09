# Findings 2026-11-29 — why a live NHL game has a model in one board build and not the next (rail monitor I-30)

Lane `nhl-live-lane-flicker`, todo `#875`. Read-only on the fleet at nice 19. Measured 2026-11-29 ~1:30-2:00 PM CST.
Nothing loaded.

## 1. The answer

**It is not two writers. It is one producer refusing.** The `pregame_only` lanes between the `live_resim` ones are
the NHL live re-sim's own refusals, `in_intermission` and `budget_exhausted`.

- In the 14 slates 11-13..11-28, `live_resim` lanes covered **71.9%** of **17,706** live NHL game-minutes.
  Of the rest:
  - **`in_intermission` took 19.4%**: two ~16.5-minute intermissions per game, refused by design.
  - **`budget_exhausted` took 8.3%**: the 25 s tick budget, spent by sims that took 3 s per game at p50 and up to 36 s
    under contention.
  - `key_player_out` took 0.4%.
- Games that start together hit intermission together. That is why the rail could show 1 of 7 games with a model
  (6:55-6:58 PM CST on 11-19, 6 of 7 in their first intermission).
- The brief's hypothesis, stated before measuring, was two producers writing one key (R8's NFL shape). It is
  **falsified** (section 2).

**The denominators the brief asked for.** These are CST slate dates. Rail monitor reading 15 (7:06 PM CST) is the
11-19 slate, i.e. UTC 11-20 00:07-01:03Z, not 11-19 00:07Z.

| slate (CST) | NHL games | live game-minutes | with a model | in_intermission | budget_exhausted |
|---|---|---|---|---|---|
| 11-18 | 3 | 426.1 | **82.6%** | 15.2% | 2.2% |
| 11-19 | 12 | 1,851.5 | **69.5%** | 20.6% | 9.9% |

Every slate, `scripts/nhl_live_lane_coverage.py --from 2026-11-13 --to 2026-11-28`. `gap_after_resim` (the
reconstruction check, section 3) was 0 on every date. 11-20 and 11-26 had no NHL games: the producer's scoreboard has
0 rows, while the evidence collector ran for other sports on both dates.

| slate | games | live min | model | interm. | budget | other |
|---|---|---|---|---|---|---|
| 11-13 | 2 | 282.8 | 88.7% | 11.3% | 0.0% | 0.0% |
| 11-14 | 14 | 2,146.6 | 74.4% | 19.7% | 5.9% | 0.0% |
| 11-15 | 5 | 753.1 | 74.9% | 20.2% | 5.0% | 0.0% |
| 11-16 | 2 | 294.4 | 88.1% | 11.9% | 0.0% | 0.0% |
| 11-17 | 11 | 1,666.5 | 62.1% | 21.7% | 16.2% | 0.0% |
| 11-18 | 3 | 426.1 | 82.6% | 15.2% | 2.2% | 0.0% |
| 11-19 | 12 | 1,851.5 | 69.5% | 20.6% | 9.9% | 0.0% |
| 11-21 | 14 | 2,134.6 | 71.3% | 18.3% | 10.4% | 0.0% |
| 11-22 | 5 | 704.0 | 86.2% | 13.2% | 0.7% | 0.0% |
| 11-23 | 7 | 1,066.5 | 71.5% | 21.9% | 6.5% | 0.0% |
| 11-24 | 1 | 89.7 | 88.8% | 5.6% | 0.0% | 5.6% (key_player_out) |
| 11-25 | 14 | 2,144.8 | 71.0% | 20.9% | 8.1% | 0.0% |
| 11-27 | 15 | 2,205.5 | 69.9% | 19.5% | 8.0% | 2.6% (key_player_out) |
| 11-28 | 13 | 1,939.7 | 69.9% | 20.0% | 10.1% | 0.0% |
| **all** | | **17,705.8** | **71.9%** | **19.4%** | **8.3%** | 0.4% |

## 2. The lens path, its one writer, and the two-writer hypothesis

- **Path:** `syndicate/features/nhl/live_resim.py:877-894` `live_lens_snapshot_path()` = `data_root()/live/nhl_live_lens.json`,
  a keyvalue key (`syndicate:refresh-state:/home/amyn/syndicate-prod/data/live/nhl_live_lens.json`). The file on
  disk is a stale 2026-09-30 copy.
- **Reader (the join):** `syndicate/features/shared/board_enrichment.py:2986`
  `_LIVE_GAMELINE_SNAPSHOT_PATHS.get(sport, f"{sport}_live_lens.json")`. NHL is not in that map (2728-2737), so it
  reads `nhl_live_lens.json`.
- **The only writer in code:** `live_lens_loop._run_live_lens_tick_for_sport` (builder `:905`, path `:907`, write
  `write_json_file(path_fn(), snapshot)` `:956`). Its builder is `nhl/live_resim.build_live_lens_snapshot`, registered
  at `:254/:264/:273/:282`.
  - `git grep` finds no other writer: `run_refresh_worker.py:2517/2918` write the NFL and NCAAF snapshots.
  - `nhl_live_generation` (`odds_refresh_with_sim`) writes `predictions_<date>.csv`, not the lens.
- **The only process that runs it** (`/proc/<pid>/environ`, 2026-11-29 19:33Z, allowlisted keys only):
  `SYNDICATE_ENABLE_LIVE_LENS_LOOP` is `true` on live-odds-worker, `false` on refresh-worker and its board child,
  and absent on web (default False, `live_lens_loop.py:491-492`).
- The fleet's NHL code equals `origin/main` (`git diff ad43edc61 origin/main` over `nhl/`, `live_lens_loop.py`,
  `live_gameline_join.py`, `board_enrichment.py`: empty).
- **A lane is NEVER produced, not lost on a write.** Each `pregame_only` lane carries the producer's own token
  (`liveResimRefusal`). The refusals:
  - `in_intermission`: `live_resim.py:540-544`.
  - `budget_exhausted`: `:1096-1100`. The check is `elapsed >= 25 s`, made before each game in scoreboard order
    (`_DEFAULT_BUDGET_SECONDS` `:134`).

## 3. Per-game lane history across builds

Source: `~/syndicate-prod/data/live_evidence/nhl/<date>.jsonl` (`live_evidence_log.py`). The log has one row per lane
per producer tick:
- a `live_resim` lane writes a row every tick;
- a refusal writes a row only when its signature changes.

So a game's lane at tick `t` is its last row at or before `t`. The check: no game ever lacks a row on the tick after a
`live_resim` one (`gap_after_resim` 0 on all 14 dates).

**One game, DAL @ VGK 11-19.** The lane is `live_resim` every ~90 s through P1 (period 1, clock 1200 -> 16). Then
`in_intermission` from 21:41:06 to 21:56:43 CST. Then `live_resim` again at P2 1200. The same at 22:39:21-22:55:49
before P3.

**Every live game per tick, 11-19 6:05-7:10 PM CST:**

```
tick   live  resim  budget  intermission
18:07    3     3      0       0
18:21    6     2      4       0      <- one game took 34 s; four refused at 41 s
18:28    4     2      2       0      <- the first sim took 24 s
18:35    3     1      2       0
18:41    6     2      4       0      <- 20 s, then refused at 30 s
18:49    7     1      1       5
18:55    7     1      0       6      <- six of seven in their first intermission
19:01    7     4      0       3
19:08    8     7      0       1
```

The rail monitor's `lgbidx` counts on the same builds were 3, 6, 4, 6, 4, 3, 6, 4, 2, 1, 4, which is this sequence.

**Where the budget goes** (each lane's `liveStateAsOf` minus the snapshot's `generatedAt`, 35 ticks):
- The scoreboard fetch plus slate features take 0-2 s (p50 0), so the budget is spent on sims.
- One game's 200 sims took p50 3 s, max 36 s (n=103).
- The budget refusal fired at p50 30 s, max 51 s (n=21; the check runs before a game, so one long sim overruns it).
- The live-lens loop on the 11-27 and 11-28 evenings (00-05Z, live-odds-worker log memory stages):
  - NHL tick p50 2.8 / 7.7 s, p90 32.3 / 36.1 s, max 77.3 / 84.6 s;
  - full cycle p50 107 / 88 s, p90 190 / 135 s.

**Intermissions by the period they follow** (14 slates): 117 after P1 (p50 16.4 min), 117 after P2 (p50 16.5 min),
none after P3 or in OT, and 2 with no earlier lane (the first live row was already in intermission).

## 4. The fix (on main, DEFAULT OFF)

Two switches in `nhl/live_resim.py`, both read by live-odds-worker's live-lens loop. Absent = today's behaviour.

- **A. `SYNDICATE_NHL_LIVE_INTERMISSION_RESUME=on`.** An intermission after P1 or P2 resumes at the start of the next
  period (20:00) with the score as it stands. One after P3, an OT or a non-REG period type still refuses.
  - The state is not new: it equals the end of the period just played (`regulation_seconds_left` already treats
    them as one). The puck-line backtest grades it at its `P2 20:00` / `P3 20:00` cutoffs
    (`backtest_nhl_live_puckline.py:85-96`, `CUTOFFS` at `:87`).
  - **The scoreboard semantics, verified on a live game.** MIN @ CHI (2026020428), polled 2026-11-29 19:50:27Z:
    `periodDescriptor {number 1, REG}`, `clock {timeRemaining 16:27, running false, inIntermission true}`. So
    `number` is the period just completed, which `bet_status_nhl.py:841` already relies on. The countdown is never
    read as game time.
  - **Order:** when on, games in play are simmed before intermission games. A game in play therefore has the same claim
    on the budget as before. The snapshot keeps the scoreboard's order (`_attach_live_player_stats` zips rows with
    games).
  - **Memo:** an intermission state is frozen, so it is simmed once and reused for the rest of the break.
    - The key: date, game, resume period, score, sims, and a signature of every slate input the re-sim reads.
    - It expires after 30 min.
    - The seed is fixed per game (`hash(game_pk)`), so reuse publishes exactly the number a re-sim would.
    - A memo hit is served even after the budget is spent.
  - **Lane:** gains `liveIntermission {afterPeriod, resumedAtPeriod, reused}`; `coverage` gains
    `intermissionResume {resumed, reused}`. Both appear only when on.
- **B. `SYNDICATE_NHL_LIVE_RESIM_BUDGET_SECONDS=<s>`.** The tick budget. Absent, or not a positive finite number, it
  is 25 s; it is capped at 120 s. The snapshot's `budgetSeconds` says which value loaded.
  - **What a bigger budget buys**, estimated from the 414 budget-refused game-ticks 11-13..11-28: each refused game is
    taken to have started at its refusal offset and to cost its tick's median sim.

    | budget | refused game-ticks recovered | extra NHL tick seconds, all 14 slates |
    |---|---|---|
    | 35 s | 148 (36%) | 1,128 |
    | 45 s | 233 (56%) | 2,138 |
    | 60 s | 304 (73%) | 3,184 |
    | 90 s | 366 (88%) | 4,472 |

  - **What it costs:** only a longer live-lens cycle in contended ticks. NHL is the last sport in the loop. The other
    lenses the loop writes are display lenses or soccer's, which is paper-only. NBA pricing reads its own re-sim file
    (`board_enrichment.py:2732`).
- **Not done, and why:**
  - **Carrying the last lane over a refusal:** NHL is not in the join's lane-age table (`live_gameline_join.py:735-799`, table at `:792`),
    so a carried lane would be priced at an unbounded age. College's unbounded carry is the measured stale-model
    signature.
  - **Moving NHL sims into the re-sim process pool:** the root cure for contention, but its two children are shared
    with NCAAB on the same evenings. That is a larger change.
- **Tests:**
  - `tests/test_nhl_live_intermission_resume.py` (38). Switch parsing; off refuses as before, with no new keys and a
    25 s budget. On, the real intermission row resumes at P2 20:00, and P2 resumes at P3. P3/OT still refuse.
    - Reachability: off != on through `build_live_lens_snapshot` on the real engine.
    - The on number equals `resim_live_game` at (P2 20:00, 2-1).
    - In-play first; scoreboard order kept.
    - Memo: once, keyed on state and inputs, served past the budget, expiring.
    - The budget env reaches the snapshot and changes what is refused; an explicit argument wins.
  - `tests/test_nhl_live_lane_coverage.py` (4), for the reconstruction.
  - The existing NHL live suites: 129 passed.
  - A/B, origin/main's module against this one, switches absent, real engine, six rows (in play, P1 intermission,
    P3 intermission, final, not started, late P3): byte-identical apart from timestamps. On: only the P1-intermission
    game changes.
- **Betting change:** the code is not one (absent = byte-identical). Turning either switch on IS one: more live NHL
  game-time carries a priced moneyline. The live book placed 5 of its 43 post-11-24 live bets on NHL
  (`findings_2026-11-28_portfolio_monitor.md`). It loads only in a betting-change window; the next is 2026-12-08
  2-7 AM CST.

## 5. The load, and the pre-registered prediction

**The load (the user's decision):**
- Two role-scoped lines in `~/syndicate-prod/local_production.env`:
  - `LIVE_ODDS_WORKER__SYNDICATE_NHL_LIVE_INTERMISSION_RESUME=on`
  - `LIVE_ODDS_WORKER__SYNDICATE_NHL_LIVE_RESIM_BUDGET_SECONDS=60`
- A fleet ff to a SHA that carries this.
- A drained full `down`/`up` (env is built only at `up`).

In the 12-08 window this would be one more item in `window_2026-12-08_batch.md` (lane `window-1208-batch`, which
adds an item only on the user's own yes).

**Prediction, written before any load**, for the first slate after it with at least 7 NHL games, read with
`nice -n 19 python3 scripts/nhl_live_lane_coverage.py --date <slate>` on the fleet.

| reading | baseline (11-13..11-28, busy slates) | prediction (both on) |
|---|---|---|
| with a model | 62.1-74.4% (pooled 71.9%) | **>= 90%** |
| `in_intermission` | 18.3-21.7% | **<= 1%** |
| `intermission_resumed` | 0 | **>= 15%** |
| `budget_exhausted` | 5.9-16.2% | **<= 5%** |
| `gap_after_resim` | 0 | 0 |
| NHL live-lens tick p90 (live-odds-worker log, 00-05Z) | 32-36 s | <= 70 s |
| live-lens cycle p50 | 88-107 s | <= 125 s |

- **FALSIFIED** if "with a model" < 85% or `in_intermission` > 2%.
- **A cost failure** if the cycle p50 exceeds 125 s.
- **Only A on:** with a model >= 85%; `budget_exhausted` may rise up to ~2 pp (first-tick intermission sims).
- **Only B on:** with a model >= 76%.
- **The ceiling:** 71.9 + 19.4 + 0.73 x 8.3 ≈ 97%. The 90% bar leaves room for first-tick intermission sims landing
  after the budget is spent.

## 6. Not measured

- Whether the extra live NHL coverage makes money. The intermission states are graded in the cutoff replay, but
  no live NHL moneyline bet placed during an intermission exists yet to grade.
- The memo's CPU saving on the fleet; the tests show the re-sim runs once per intermission.
- The budget what-if is an estimate (section 4), not a replay.

Scripts (read-only, scratchpad): `ev_cover.py`, `ev_budget.py`, `ev_budget_whatif.py`, `ev_int.py`, `lens_cycle.py`,
`nhlapi/watch.sh`. Session db579b68.

## 7. Post-load reading (2026-12-08)

Read 2026-12-09T15:58Z (9:58 AM CST), read-only at nice 19 (scheduled task nhl875-postload-reading). Slate 2026-12-08, 10 live games, 1427.4 live game-minutes, gap_after_resim 0. LOAD_UTC 2026-12-08T08:39:54Z (deploys.md window entry, P_LOADED_MET).

| reading | baseline 11-13..11-28 busy slates | predicted (both on) | measured 12-08 | holds? |
|---|---|---|---|---|
| with a model (`with_model_share`) | 62.1-74.4% (pooled 71.9%) | >= 90% | **77.9%** | NO (< 85%: FALSIFIED) |
| `in_intermission` | 18.3-21.7% | <= 1% | 0% (no such minutes) | yes |
| `intermission_resumed` | 0 | >= 15% | 17.5% (250.4 min) | yes |
| `budget_exhausted` | 5.9-16.2% | <= 5% | 10.0% (143.2 min) | NO |
| `gap_after_resim` | 0 | 0 | 0 | yes (not BLIND) |
| NHL live-lens tick p90 (W) | 32-36 s | <= 70 s | 71.1 s (n 174, p50 5.8, max 148.4) | NO (by 1.1 s) |
| live-lens cycle p50 (W) | 88-107 s | <= 125 s | 86.5 s (n 174, p90 155.6, max 235.8) | yes (no COST_FAILURE) |

Other categories: key_player_out 12.1% (12-01: 2.4%), live_resim 77.9%.

**Verdict: FALSIFIED** -- with a model 77.9% < 85% (prediction >= 90%). A worked as designed (in_intermission 21.4% -> 0, resumed 17.5%); budget_exhausted 10.0% (> 5%) and key_player_out 12.1% absorbed the freed minutes. Cycle p50 86.5 s: no cost failure. Tick p90 71.1 s misses <= 70 s by 1.1 s. Deploys.md: `2026-12-09T15:58Z (9:58 AM CST) -- READING (no deploy): #875 POST-LOAD READING, NHL slate 2026-12-08 (10 games; lane nhl-live-lane-flicker; read-only, nice 19) -- **FALSIFIED**`.
