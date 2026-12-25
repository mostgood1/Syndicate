# Scenario engine for the NBA (2026-12-25, lane scenario-engine)

Data: score timelines 2019-20..2026-27 (made shots and free throws, ESPN/NBA sources collected by the missing-data thread, in
~/nba_history/pbp/), closing lines: an UNLICENSED offline-only file for 2019-20..2024-25 (used for backtests and tuning ONLY, nothing
built from its rows is committed) and ESPN pickcenter closing lines for 2025-26..2026-27 (these build the SHIPPED index:
`syndicate/features/scenario/data/nba_similar_index.json`, 1,775 games, built by `scripts/build_scenario_nba_index.py --lines-kind espn`).

Similar-games distribution, leave-one-season-out, totals, five lines per clock (log loss, lower is better):
- offline index (6,817 games, 7 seasons): plain average 0.5158, pregame-pace normal 0.4988, similar-games 0.4954.
- shipped index (1,775 games, 2 seasons): plain 0.5195, pace 0.5026, similar 0.4981.
Beta (rescale remaining points by pregame total ratio) is what matters: with beta 0 the kernel is worse than pace; bandwidths hardly move it once beta is 1.
So the similar-games read beats the plain average clearly and the pace model by about 0.004.

Live-price test (`scripts/backtest_scenario_vs_live_market_nba.py`, rule in its docstring, written first): 241 games, fresh quotes (<=120 s), clock from the
ledger's own state_period/state_clock_seconds, one decision per game per checkpoint, trained on 2019-25 only (never the game it prices).
- 12 min played: market 0.6912, model 0.6975, blend 0.6885 (gain 0.0027 < 0.003); lean subset (gap 5-12 pts) n=85 won 49.4% vs 50.1% implied.
- 24 min played: market 0.6925, model 0.7061, blend 0.6934 (worse); lean subset n=94 won 51.1% vs 50.1% implied.
LEANS_ALLOWED=false. Rule failed on both parts. NBA totals show "Our view" with "Unproven: 179 past views ... 50% won (50% needed)" and never a recommendation.
First-half totals: the ledger holds no scored rows for the h1 total segment, so h1 is untested; numbers only.
Not tested: spreads/moneyline (shown as numbers only), props, lineup/foul-trouble/rest angles.
