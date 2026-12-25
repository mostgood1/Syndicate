# NBA scouting-note combinations: results (rules in PREREG.md, written before any result)

Run: `python scripts/scouting_nba_combos.py --out-dir <dir>`; output `combos.csv`, `run_log.txt`. Fit 2023-24, choose 2024-25 before 2025-02-01, test 2025-02-01 on (2024-25), by date. Measured only on player-games where both flags are on.
Injury names matched to player ids for 70% of OUT rows (exact normalized name; the rest are unmatched and count as present). 91-96% of team-dates had a report row.

| combination | affected player-games (test) | games | error single notes | error with product | improvement (lower bound) | verdict |
|---|---|---|---|---|---|---|
| 1 teammate out x back-to-back | 790 | 111 | 5.505 | 5.504 | +0.02% (-0.12%) | THIN (games), effect about 0 |
| 2 teammate out x close game | 1,182 | 129 | 5.688 | 5.688 | +0.01% (+0.002%), Holm p 0.016 | THIN (games), effect about 0 |
| 3 short rotation (<=8) x close | 89 | 13 | | | no fit rows | THIN |
| 4 short rotation (<=8) x back-to-back | 60 | 9 | | | no fit rows | THIN |
| 5 early-pull coach x big favourite | 163 | 50 | 4.574 | 4.560 | +0.3% (-0.5%) | THIN |
| 6 early-pull coach x big underdog | 211 | 91 | 4.608 | 4.604 | +0.1% (+0.02%), Holm p 0.010 | THIN |
| 7 foul-prone x short rotation (<=8) | 8 | 7 | | | no fit rows | THIN |
| 8 travel x back-to-back | 292 | 36 | 5.253 | 5.255 | -0.02% (-0.13%) | THIN |
| X3 short rotation (bottom quintile) x close | 693 | 79 | 5.958 | 5.959 | -0.02% | THIN |
| X4 short rotation (bottom quintile) x back-to-back | 373 | 55 | 5.618 | 5.616 | +0.04% | THIN |
| X7 foul-prone x short rotation (bottom quintile) | 254 | 161 | 5.946 | 5.965 | -0.3% | THIN |

Reading: no product term helps. The best single improvement is 0.3% (the bar was 2%), and the two with a bounded-above-zero interval and Holm p under 0.05 (2 and 6) move the error by about 0.01% and 0.1% of minutes, which is nothing a bettor could use. Most rows are THIN by the count rules (600 player-games and 150 games in half a season), so the honest statement is: with this data and the additive-shift model, there is no sign of an interaction, and the sample cannot rule out a small one.
Single notes do help on their own where they apply (1: base error 5.61 to 5.50 with the two notes, 2%; combination 2's singles are no better than the base), consistent with what the thread already found.

Not done: the closing-line question (minutes are not posted; the points-prop log exists only from 2026-27) and the model that finds combinations (it only runs if a hand-picked one passes; none did). 2025-26 and 2026-27 not run (id mapping, Amendment 1).
