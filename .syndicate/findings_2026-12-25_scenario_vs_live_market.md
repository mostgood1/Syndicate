# Scenario engine: similar-games totals vs recorded live quotes (2026-12-25, lane scenario-engine)

Script: `scripts/backtest_scenario_vs_live_market.py`. Rule written in its docstring BEFORE the run. Data: live gameline ledger
(NFL full-game totals, fresh quotes <=120 s, 53 dates Oct 1..Dec 24), finals from nflverse pbp, one decision per game per checkpoint,
leave-one-game-out, OT dropped. The ledger carries NO game clock: it is estimated from wall time since kickoff and clipped into the
interval the recorded score allows on the real score timeline (error: a few game-minutes).

| checkpoint | games | log loss market | model | 50/50 blend | lean subset (gap 5-12 pts) hit / market-implied |
|---|---|---|---|---|---|
| ~20 min | 80 | 0.6782 | 0.6876 | 0.6774 | 46.2% / 50.0% (n=26) |
| ~40 min | 79 | 0.6841 | 0.6321 | 0.6451 | 50.0% / 49.9% (n=18) |

Verdict: LEANS_ALLOWED = false (rule b needs n>=30 and +3 points). Leans are off in `syndicate/features/scenario/answer.py`
(`LEANS_ENABLED`). First run (67 games, before the remaining ledger dates were pulled) read: blend beat market at both checkpoints,
lean subset still failed. The late-game model-alone advantage (0.632 vs 0.684, n=79) is worth a re-test on more games and a clock
that is recorded, not estimated: the ledger should store period and clock on every row.
Props: pregame model vs 2,022 recorded 2025 lines: log loss 0.7995 vs market 0.6854, bet-the-model ROI -1.9% to -3.1%. Props never lean.
