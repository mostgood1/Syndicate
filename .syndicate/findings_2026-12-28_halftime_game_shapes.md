# Halftime game shapes (rules: `prereg_2026-12-28_halftime_shape_tables.md`, committed before any table; tables built once)
Table A (ESPN line scores, regular season, regulation only; 2023-24, 2024-25, 2025-26 complete, 2026-27 partial): `data_2026-12-28_halftime_table_a.txt`. Table B (our model's total at the start of the second half vs the final, this season's ledger): `data_2026-12-28_halftime_table_b.txt`. Scripts `scripts/evaluation_feeds/basketball_history/halftime_shape_table_{a,b}.py`.
## A. After halftime (second-half total minus first-half total)
- Women's: +5 to +7.5 points in every lead bin below 20, the same in all three seasons, intervals well off 0 (steady). 20+ lead: +1.5 to +1.8 each season, intervals exclude 0 but under the registered 2.0 line, so NOT "steady" by the rule. Tight games (lead 0-4): about +6.5.
- Men's: +8 (lead 0-4), +7.5-8 (5-14), +5.8-7.6 (15-19), +4-5.7 (20+): steady in every bin and season.
- NBA: second half totals run about 1-4 points LOWER than first halves; sign flips between seasons in several bins (20+: -3.2, +0.6, -2.7), so nothing is steady. NBA games run ~5% of the college sample, intervals +-3.
- The trailing team gains +8 (women's, men's) and +7 to +12 (NBA) points second half over first half in every bin.
## B. Our model at the start of the second half (this season, regulation games, game-bootstrap 95%)
- Men's college: 1,074 games. Tight games (lead 0-4, 282 games): model total runs **+3.2 above** the final [+1.8, +4.5], and all six weekly blocks are positive (+1.1 to +5.1): large and steady by the registered rule. Leads 5-9, 10-14, 15-19, 20+: errors +0.1 to +0.5, intervals include 0 (no bias; weekly blocks swing both ways).
- Women's college: only 47 games have a start-of-second-half row (the women's quote cadence rarely lands in the first 20 s of Q3). 20+ lead: -4.7 on 16 games [-10.3, +2.0]. Too thin to say anything; do not read as "the model runs low on blowouts".
- NBA: the live ledger carries no model total (`total_mean` is null, no state fields in the rows), so no table is possible from it.
## What this says
- The model is not low on big men's leads (error +0.1). The one steady men's error is HIGH on tight games, about 3 points, so it favours unders there; that is a candidate fix and a candidate bet, both needing prices (not tested here).
- The "second halves score about 3 more than first halves" figure is closer to +6 to +8 in college and negative in the NBA. A model that treats a 20-point women's halftime lead as normal pace is not obviously wrong by that fact alone: 20+ leads give only +1.6 in women's. Whether our women's model at halftime is low needs more halftime rows than the ledger holds.
Tries: Table A and B once each, no other cuts.
