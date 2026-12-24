# NHL pregame sim vs the pregame close: graded read `[2026-12-24, lane nhl-games-pregame-vs-close]`

Exploratory (no prereg; the NFL totals prereg rule applied by analogy). Script: `scripts/read_nhl_pregame_vs_close.py`; closing table
from `scripts/build_nhl_pregame_close_from_quotes.py`. Inputs are read-only copies of fleet artifacts plus api-web finals.

**Close = the last book quote at or before puck drop, no older than 3 h** (tracking/book_quotes), de-vigged per book, median across books.
`settlement_inputs/closing_lines` was checked and is NOT in-play contaminated (`closing_quotes` keeps only quotes strictly before commence; 0.8% of
NHL rows sit after commence by captured_at). It is a different object, though: the BEST price across books at each book's last capture
(median age 44 min, a quarter older than 5 h), not a consensus close, and its totals file mixes period lines under `full`. Fine for CLV, wrong
for grading a model's level. (An earlier draft of this file said 23% were in-play; that came from comparing to api-web start times and was wrong.)

**Vintage trap (re-measured, already known from `nhl_anchor_weight_grade.py`):** `predictions_<date>.csv` is rewritten ~05:00Z after the
games and the odds stored in it see the result. The odds in those files score Brier 0.162 against 0.231 for the true close (n=595), so the
SERVED `p_home_ml` (anchored 0.35 to them) "beats the close" by 0.024 Brier, w* +3.3. That is leakage, not skill. Never grade the served
columns of that file. Used here instead: `p_home_ml_raw` (unanchored), `model_total` (the anchor preserves the total), and the first-write
freeze files (`.period_freeze.csv`, 12-08 on, frozen_at before puck drop) for served ML and the puck line.

## Results (595 games, 82 dates 09-30..12-22, game bootstrap CI95, 2000)
| cell | n | reading |
|---|---|---|
| ML raw vs close | 595 | dBrier(sim-close) +0.0036 [+0.0001, +0.0073]; w* -0.20 [-0.90, +0.48]; held out (later half) +0.0014 |
| ML raw, home fav / home dog | 376 / 219 | +0.0034 [-0.0019, +0.0083] / +0.0041 [-0.0016, +0.0096] |
| TOTAL level, sim vs close line | 595 | dMAE -0.007 [-0.034, +0.019]; w* +0.66 [+0.09, +1.22]; bias vs final sim -0.09, close -0.12 |
| TOTAL by close line 5.5 / 6.0 / 6.5 | 113 / 187 / 287 | dMAE -0.048 / +0.018 / -0.006, all CIs span 0 |
| freeze ML served / raw | 115 (15 dates) | +0.0046 [-0.0048, +0.0136] / +0.0051 [-0.0044, +0.0139] |
| freeze puck line, home -1.5 side | 82 | served +0.0067 [-0.0086, +0.0224], raw +0.0075 |

**Verdict.** Moneyline: the sim adds nothing beyond the close and is, if anything, slightly worse. Puck line: no edge (small n; matches the
earlier finding). Total: ties the close on level error; w* has a wide CI and is not decision-grade, so no anchor is justified and no edge
either. None of the three is proven better than the close.

**Caveats.** (1) `p_home_ml_raw` and `model_total` come from the rewritten file, so same-day rating updates can leak slightly, which flatters the sim; it
still does not beat the close. (2) Freeze sanity check is imperfect: freeze odds Brier 0.207 vs close 0.239 on 115 games (noise-sized but not equal).
(3) Total graded without the shootout goal; `--so-credit` flips it. (4) Per-cell puck line only covers games where the books' -1.5 side is home.

**Built (display only, betting change no):** `nhl_game_line_label` in cheat sheets puts "Not proven yet. Don't bet this on our number alone."
first on every NHL full-game ML / spread / total row (build and read time, idempotent). On by default, `SYNDICATE_CHEATSHEET_NHL_GAME_LINE_LABEL=off`
turns it off. The bet slip already has no NHL pregame game-line rule, so nothing there. `/nhl/cards` still shows Sim EV with no caveat: lead filed
for surface-consistency-oversight (its lane holds those files).

## Leakage audit: who reads `predictions_<date>.csv` (12-24, by reading the code, not by re-running each)
| reader | what it takes from the file | result changes? |
|---|---|---|
| `scripts/grade_nhl_predictions_vs_market.py` | raw model AND the file's own market odds, scored vs finals | YES: the market side was result-aware, so "market wins" was inflated. Fixed here: reads the first-write freeze for every date that has one and warns for the rest |
| `scripts/self_tune/nhl_rows.py` | `.history.csv` or the freeze, never the plain file | no (already safe) |
| `nhl_tie_weight_fit`, `nhl_period_draw_fit`, `nhl_period_level_read`, `nhl_period_draw_vs_book`, `nhl_ot_vs_kalshi_read` | period lambdas only, no probability or odds | no, except a same-day-rating leak that flatters the sim a little |
| `nhl_anchor_weight_grade.py` | freeze only | no |
| `syndicate/features/nhl/archive.py`, `cards.py` | display of past slates | shows post-game odds and EV on archived days; not a grade |
| `prediction_reconciliation` / `emit_settlement_inputs` (`closing_lines`) | `closing_quotes` cuts at commence | no; it is the best price at each book's last capture, not a consensus close |
| `measured_market_skill` NHL entry | goalie saves only | no |
Not traced (too wide for one read): `scripts/refresh_odds_sources.py`, `syndicate/features/intelligence_audit.py`, `layer2_shortlist.py`. Other sports that rewrite
after the games (from existing notes, for their owners): NBA sims "rewritten after tip" (15 of 133 on 12-07), NCAAF/NFL week sim files rewritten after kickoff
(each week's last write on its Saturday), MLB `daily_summary` post-first-pitch re-sims.

## Live moneyline green re-grade by era (2026-12-24, scripts/nhl_live_ml_cell_regrade.py)
Rule: full-game live h2h, |model-fair| >= 10 pp, quote <=120 s, strict producer, one row per (game,line,score), api-web finals. dBrier = model minus market fair (negative = model better).
- All 388 rows: -0.0117 [-0.0292,+0.0069]. Before 12-08: -0.0248 [-0.0441,-0.0049] (225 rows/126 games, worst LODO -0.0201). From 12-08: +0.0065 [-0.0268,+0.0398] (163 rows/85 games, LODO +0.0133). 11-24..12-07: -0.0365 [-0.0568,-0.0141].
- Post minus pre: +0.0313 [-0.0056,+0.0716] (game bootstrap). Gap size and rows per game unchanged, so the cell did not change shape.
- Intermission-resume rows after 12-08: 3 (2% of cell). Item P is not the explanation. Not tested: rail shown-edge shrink / green fresh-quote switch (12-07/12-08), model coverage rise.
- Reading: the edge was real-looking before 12-08 and is gone after, but the drop itself is not significant. Registered 12-23 FAIL stands.
