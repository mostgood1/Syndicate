# NBA fourth-quarter minutes and points by lead (2026-12-26)

Why: a live ticket had one leg left (a starter needing 3 points after three quarters). The model rated it 68% from his minutes and rate; his team trailed by 15, he sat from 10:33 to 6:50 and did not score in the fourth. The model gave him minutes from his game share and ignored the lead.

Source: recorded play-by-play, `data/nba_source/data/processed/pbp_events` on the fleet, 1,913 games (2026 and 2027 season files), 18,852 starter-games. A starter is someone on the floor at the tip. Reproduce: `zcat <games> | python scripts/nba_q4_reach_study.py --out rows.csv`. Fourth-quarter points exclude overtime. "On floor at Q4 tip" comes from rebuilding the lineup from substitutions, so treat it as approximate.

## All starters, by the team's lead after three quarters (the leading and the trailing side sit their starters)

| Lead after Q3 | Starter-games | Avg Q4 min | On floor at Q4 tip | P(>=2 pts) | P(>=3) | P(>=4) | P(>=5) |
|---|---|---|---|---|---|---|---|
| trail 15+ | 3097 | 4.4 | 33% | 47% | 34% | 27% | 21% |
| trail 9-14 | 2108 | 6.5 | 39% | 62% | 49% | 40% | 33% |
| trail 4-8 | 2347 | 7.1 | 40% | 65% | 51% | 42% | 33% |
| within 3 | 3698 | 7.2 | 40% | 66% | 51% | 42% | 34% |
| lead 4-8 | 2342 | 7.1 | 40% | 68% | 53% | 44% | 34% |
| lead 9-14 | 2128 | 6.5 | 39% | 66% | 50% | 41% | 32% |
| lead 15+ | 3132 | 4.3 | 33% | 49% | 36% | 27% | 20% |

## By side (P of 3+ in the fourth)

| Side | Lead after Q3 | n | P(>=3) | Avg Q4 min |
|---|---|---|---|---|
| home | trail 15+ | 1291 | 34% | 4.6 |
| home | within 3 | 1844 | 52% | 7.2 |
| home | lead 15+ | 1825 | 35% | 4.2 |
| away | trail 15+ | 1806 | 34% | 4.3 |
| away | within 3 | 1854 | 50% | 7.1 |
| away | lead 15+ | 1307 | 37% | 4.5 |

No home/away difference beyond noise.

## By how much he scored in Q1-3 (a scoring-rate proxy)

| Q1-3 points | Lead | n | P(>=3) |
|---|---|---|---|
| 5 or fewer | trail 15+ | 711 | 27% |
| 5 or fewer | within 3 | 580 | 31% |
| 5 or fewer | lead 15+ | 368 | 29% |
| 6-11 | trail 15+ | 1141 | 33% |
| 6-11 | within 3 | 1285 | 43% |
| 6-11 | lead 15+ | 947 | 32% |
| 12+ | trail 15+ | 1245 | 39% |
| 12+ | within 3 | 1833 | 63% |
| 12+ | lead 15+ | 1817 | 39% |

A starter who has been on the bench at the fourth-quarter tip and trails by 15+ (n=2,081): 30% to get 3.

## What changed in the model (`live_nba_talk.py`)

- `Q4_LEAD_FACTOR`: remaining fourth-quarter minutes scale by the size of the lead, either side (1.0 up to 8, 0.91 at 11.5, 0.62 at 15, 0.55 at 22+); in the third quarter the lead counts half. A starter on the bench with 6+ minutes left gets x0.92 (6.6 vs 7.2 average minutes).
- Check on the 18,852 rows (assumed share .75, rate = Q1-3 points / 26 minutes): mean chance of 3+ against what happened: trail 15+ 53% before, 34% after, 35% actual; lead 15+ 63% before, 42% after, 34% actual; within 3 58% vs 50% actual (the rate-based chance is still about 8 points optimistic in close games). Brier 0.271 before, 0.247 after.

## Calibration of the points chance (fit on the earlier 70% of games, checked on the later 30%)

Rows: starters with 6+ minutes in the first three quarters (12,951 fit, 5,869 test; games in file order, which is season order). Rate this game alone was too sure of itself for high scorers and too low for low scorers (regression to the mean), and the fourth quarter runs below the first three quarters' pace.

- Points per minute is pulled toward the starters' average (0.532 a minute) with the weight of 45 minutes (used only when the card has no history of his own).
- Fourth-quarter pace multiplier fitted at 0.825 within 8 points and 0.936 otherwise.

Out of sample (later 30%), Brier before to after: 3+ points 0.245 to 0.226; 2+ 0.248 to 0.229; 4+ 0.225 to 0.211; 5+ 0.200 to 0.189. Mean chance of 3+ by lead after the fix, against actual: trail 15+ 32% vs 31%, trail 9-14 50% vs 46%, trail 4-8 51% vs 50%, within 3 51% vs 50%, lead 4-8 52% vs 53%, lead 9-14 51% vs 49%, lead 15+ 35% vs 36%.

Tonight's case restated at the end of the third (down 8, 16 points, 25 minutes, 2 fouls, needs 3): 75.5% with the old minutes and raw rate, 61.5% now. Recorded starters with 14-18 points and 22-28 minutes, trailing 4-8: 61.9% got 3+ (n=307); within 3: 62.2%.
