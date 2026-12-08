# NCAAB live totals: a time-dependent bias the calibration already absorbs; the engine has no bonus (2026-12-08)

Research only, read-only (lane college-basketball-owner). Betting change: no.

**Data:**
- Fleet `ncaab_source/data/live_gameline_ledger` 11-20..12-07, full-game totals rows.
- The first row per game per 2-minute bucket of each half, graded on the fleet scoreboard finals (~470 games).
- Script: `C:\tmp\cbbowner_bonus\live_rem.py`.

**Remaining points, model minus actual** (95% game-bootstrap CI):

| state | model | line |
|---|---|---|
| H1, 20-14 min left | +1.6 to +1.8 [+0.1, +3.3] | +0.5 to +0.9 |
| H2, 20-14 min left | +1.1 to +0.1 | +0.2 to +0.4 |
| H2, 12-2 min left | **-0.8 to -1.7** (8-6: -1.39 [-2.18, -0.53]; 2-0: -1.72 [-2.42, -1.06]) | +0.4 to +0.8 |
| H2, last 2 min, margin <= 10 | **-2.57** (n 228) | -- |

**Reading:**
- The early overshoot is the tip overshoot: the pregame sim sits +1.1 over its own exact target.
- The late shortfall starts around 12 minutes left in H2, at every margin. That is about when college teams reach the bonus. The engine carries `team_fouls_for_bonus` as a HOOK with no bonus mechanism (`basketball_engine/league.py:43`).
- It is deepest in close games in the last two minutes, where production's end-game foul fields (window 120 s, p [0.25, 0.5, 0.6]) act.

**Served numbers already absorb it.** `C:\tmp\cbbowner_bonus\bucket_level.py` re-runs the live totals calibration walk-forward (11-14..12-07, 805 game-weights) with time-left buckets H1 / H2 > 12 min / H2 12-2 min / last 2 min:

| fit | Brier | minus today's spread-only |
|---|---|---|
| market | 0.23753 | |
| spread-only c (served, NCAAB) | 0.23595 | |
| spread + level | 0.23677 | +0.00082 [-0.00074, +0.00227] |
| per-bucket c | 0.23573 | -0.00022 [-0.00056, +0.00015] |
| per-bucket a + c | 0.23671 | +0.00076 [-0.00080, +0.00228] |

- Per-bucket levels fit near 0 (H1 +0.016, H2-late +0.025): the market term carries the level, and c is low (0.17 in H1, 0.43 late).
- No estimator change is supported. Per-bucket c is not significant.
- **WNCAAB** (154 game-weights): spread-only 0.23853 beats the served spread + level 0.24033 by 0.0018 [-0.0025, +0.0058]. That is not significant, so nothing is queued.

**What would fix the mechanism:** a college bonus free-throw mechanism in the engine, then a re-fit of the exact-target / end-game fields that were absorbing it (engine standard section 4.4), gated on the 2025-26 corpus harness (`scripts/ncaab_live_resim_backtest.py`). The engine file belongs to basketball-owner, so this goes to them as a lead.

## PRE-REGISTRATION: WNCAAB live totals, spread-only vs served spread + level (written 2026-12-08 ~9:35 AM CST, before any 12-08 game)

- **Test window:** WNCAAB game dates 2026-12-08..2026-12-21.
- **Grade:** on or after 12-22, read by the college-basketball owner. The coordinator wakes me.
- **Grader:** `C:\SyndicateProd\research\cbb_prereg_1208\bucket_level.py` (sha256 2a04a252060dcdd7...), run with `wncaab` and its date range moved to 11-14..12-21. Only steps dated 12-08..12-21 are scored.
- **Arms:** A_spread_only (level=False) against A2_spread+level (level=True, served today), each refit walk-forward on every earlier date.
- **Primary:** Brier(spread-only) - Brier(spread+level) on the scored steps, game-cluster bootstrap 2000 resamples, seed 20261208.
  - **PASS iff the upper bound is < 0 AND at least 100 scored game-weights.**
  - FAIL or too few games: nothing changes.
- **On PASS:** the candidate is adding `wncaab` to `SYNDICATE_COLLEGE_TOTAL_SPREAD_ONLY_LEAGUES` (env list, refresh-worker refit). That is a BETTING change for a window and needs the user's LOAD YES.
- **Baseline (11-14..12-07, 154 game-weights):** -0.0018 [-0.0058, +0.0025], not significant.
