# MLB per-cell scorecard, 2026 season (lane mlb-owner, 2026-12-22)

Read-only run on the PC's WSL data root (~/syndicate-prod/data, nothing after 12-22 08:38Z), at nice 19. Script `scripts/mlb_cell_scorecard.py` over rows from `scripts/backtest_mlb_lines_props.py --dump-rows`.

**Coverage (corrected 12-22 23:10Z).** Regular season: **504 games on 41 dates (05-28..07-12)** with a pregame sim, a pre-first-pitch book quote and a final; all are the pregame-status sims in ``daily/sims`` (status Scheduled/Pre-Game/Warmup at sim time), none a true first-pitch freeze copy. The 10-01..10-28 dates (20 of the 61 in the script's coverage intersection) are **postseason only: 32 games**, scored separately (only 6 prop cells reach n=100, 0 raw hits). The 35 true freeze copies (``daily/sims_pregame``, 22 dates, 10-03..10-28) are all postseason. An earlier post said "536 regular-season games on 61 dates"; that mixed the 32 postseason games in and was wrong. **Missing: 07-13..09-30.** September has 4 sim files and no book quotes either: ``daily/snapshots`` odds, ``daily_hitter_props`` / ``daily_pitcher_props`` and ``market`` hold nothing for 07-13..09-30, and git holds none for Aug/Sep. CORRECTION (12-22 ~23:50Z): WSL ``~/asof_out_statsapi/daily/sims`` (74 dates, 985 games, 07-16..09-27) holds the as-of INPUT files only (date, starters, projected lineups, park, weather; no ``sim`` block), not sim outputs. The 10-09 backtest's sim outputs and book quotes were scratch; the outputs can be regenerated from those inputs with production's ``_sim_many`` at no credit cost, but are not on disk now. The 10-09 backtest's book quotes (OddsAPI historical, 186,984 credits) were scratch ``C:/tmp/mlb_hist_odds``, which no longer exists. So that window has sims and results but no prices. Counters: 627 sim files, 55 Final / 18 In Progress / 3 other dropped, 12 duplicate pks.
**Result (regular season, min n 150).** K = 23 cells tested; 6 raw p < 0.05 (about 1.15 expected by chance); **0 survive Holm**. No cell has the model alone beating the book; 11 cells show w* <= 0.05 (no information over the price), led by outs, hits allowed, strikeouts, HR, F5 and F1 totals. The closest: hitter hits/RBI/runs/total bases (w* 0.16-0.38, p_holm 0.32-0.40).

# MLB per-cell scorecard (split=none)

K = 23 cells tested (n >= 150). Raw p<0.05: 6; Holm survivors: 0; chance alone would give ~1.15 raw hits. 0 thin cells excluded.

| cell | n | games | dBrier vs book [CI] | w* [CI] | p_holm | verdict |
|---|---|---|---|---|---|---|
| batter_hits | 6824 | 433 | +0.0034 [+0.0016, +0.0051] | +0.1798 [+0.0219, +0.3461] | 0.321 | UNPROVEN |
| batter_rbis | 5423 | 422 | +0.0010 [-0.0005, +0.0026] | +0.3155 [+0.0191, +0.5932] | 0.321 | UNPROVEN |
| batter_runs_scored | 4596 | 290 | +0.0009 [-0.0014, +0.0033] | +0.3797 [+0.0477, +0.7145] | 0.377 | UNPROVEN |
| batter_total_bases | 6634 | 431 | +0.0042 [+0.0024, +0.0059] | +0.1571 [+0.0218, +0.3048] | 0.399 | UNPROVEN |
| full:run_line | 431 | 431 | -0.0011 [-0.0082, +0.0062] | +0.6005 [-0.0814, +1.2447] | 0.758 | UNPROVEN |
| first3:moneyline_3way | 156 | 156 | -0.0033 [-0.0119, +0.0053] | +0.9432 [-0.2290, +2.0000] | 0.826 | UNPROVEN |
| walks_allowed | 338 | 203 | -0.0005 [-0.0102, +0.0095] | +0.5365 [-0.1542, +1.2016] | 0.950 | UNPROVEN |
| full:moneyline | 431 | 431 | +0.0027 [-0.0056, +0.0113] | +0.3242 [-0.2211, +0.8766] | 1.000 | UNPROVEN |
| full:total | 415 | 415 | +0.0123 [+0.0020, +0.0226] | +0.0012 [-0.4453, +0.4145] | 1.000 | NO_INFORMATION |
| first5:run_line | 418 | 418 | +0.0080 [+0.0001, +0.0152] | -0.1369 [-0.6647, +0.4924] | 1.000 | NO_INFORMATION |
| first5:total | 423 | 423 | +0.0130 [+0.0042, +0.0230] | -0.2646 [-0.7854, +0.2435] | 1.000 | NO_INFORMATION |
| first3:moneyline | 212 | 212 | +0.0083 [-0.0021, +0.0193] | -0.2008 [-1.0000, +0.6753] | 1.000 | NO_INFORMATION |
| first3:run_line | 431 | 431 | +0.0042 [-0.0024, +0.0105] | +0.1146 [-0.4718, +0.7324] | 1.000 | UNPROVEN |
| first3:total | 275 | 275 | +0.0086 [-0.0006, +0.0180] | -0.2073 [-0.9838, +0.5558] | 1.000 | NO_INFORMATION |
| first1:moneyline_3way | 431 | 431 | +0.0016 [-0.0024, +0.0064] | +0.1838 [-0.7594, +0.9775] | 1.000 | UNPROVEN |
| first1:run_line | 419 | 419 | +0.0013 [-0.0035, +0.0063] | +0.3055 [-0.4108, +1.0005] | 1.000 | UNPROVEN |
| first1:total | 431 | 431 | +0.0095 [+0.0030, +0.0166] | -0.3921 [-1.0000, +0.2101] | 1.000 | NO_INFORMATION |
| first5:moneyline | 366 | 366 | +0.0097 [+0.0007, +0.0185] | -0.1831 [-0.7448, +0.4439] | 1.000 | NO_INFORMATION |
| batter_home_runs | 1221 | 186 | +0.0108 [+0.0061, +0.0156] | -0.1235 [-0.3865, +0.1481] | 1.000 | NO_INFORMATION |
| strikeouts | 849 | 418 | +0.0317 [+0.0178, +0.0465] | +0.0074 [-0.2042, +0.2217] | 1.000 | NO_INFORMATION |
| outs | 778 | 395 | +0.1362 [+0.1083, +0.1667] | -0.0607 [-0.1853, +0.0528] | 1.000 | NO_INFORMATION |
| earned_runs | 680 | 414 | +0.0039 [-0.0033, +0.0108] | +0.2217 [-0.3047, +0.7334] | 1.000 | UNPROVEN |
| hits_allowed | 713 | 409 | +0.0601 [+0.0406, +0.0792] | -0.0628 [-0.2396, +0.1169] | 1.000 | NO_INFORMATION |