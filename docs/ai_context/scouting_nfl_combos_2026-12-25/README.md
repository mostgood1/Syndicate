# NFL scouting-note combinations: results (rules in PREREG.md, written before any result)

Run: `python scripts/scouting_nfl_combos.py --out-dir <dir>`; 189,705 regular-season player-weeks 2016-2026, 2,785 games with lines; peak memory 390 MB, 41 s.
Fit 2016-2021, choose 2022, secondary 2023-2025 (seen), primary 2026 weeks 1-16 (fresh). Out = final pregame injury report only.

| combination (primary outcome) | cases fit / seen / fresh | fresh games | improvement over singles or line (fresh, seen) | verdict |
|---|---|---|---|---|
| 1 two or more top-5 receivers out (receiving yards) | 113 / 66 / 24 | 9 | +0.2%, +0.05% | THIN |
| 2 top RB out x favourite by 7+ (next RB rushing yards) | 20 / 7 / 6 | 4 | not estimable | THIN |
| 3 top-2 WR/TE out x underdog by 7+ (QB pass attempts) | 22 / 10 / 5 | 5 | -2.5%, -2.1% | THIN |
| 4 both teams missing a top-2 receiver (total vs closing total) | 9 / 5 / 3 games | 3 | not estimable | THIN |
| 5 home QB1 out, away not (margin vs closing spread) | 42 / 27 / 12 games | 12 | +6.0%, +0.3%; lower bound -4.5% | THIN |
| 6 two or more OL out (QB sacks suffered) | 89 / 51 / 23 | 22 | +0.05%, +0.12% | THIN |

Every combination is THIN: the NFL has 17 games a season, so a combination of two rare conditions leaves tens of cases, not the hundreds the minimums need (300 player-games and 100 games, or 60 games for team-level). The point estimates are about zero or noise, and no test could confirm anything. This is a data-size limit, not evidence of absence.
Closing NFL combinations on this method. What would change it: play-level data (each snap with who was on the field and what happened) instead of game-level outcomes, which gives thousands of cases per combination. That is a different test and needs its own pre-registration.
Disclosure: 2025 appears in the seen set (it was in the N2 teammate-absent grade in PR 455); 2026 weeks 1-16 has not been used for these outcomes. Absence assumes the final injury report was known before kick; no inactives were used.
