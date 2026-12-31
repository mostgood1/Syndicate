# Top-five soccer: games and props graded per league (read-only) — 2026-12-24

Owner: soccer-top5. Research only; nothing on the fleet changed. Betting change: no.
Scripts: `scripts/soccer_top5_grade/`. Final scores from `api/schedule/schedule_2026.json` (status post), prop outcomes
from `history/player_match_log_2026.csv` (goal totals in the log are 96-97% of schedule goals per league; the gap is own goals).
Intervals are 95% bootstrap over GAMES (one mean per game, games resampled), so repeated snapshots of one game do not inflate n.

## Holiday fixtures (schedule_2026.json, 2026-12-24 onward)

- EPL: 12-26 (7), 12-27 (3), 12-29 (3), 12-30 (7), 01-01 (1), 01-02 (7), 01-03 (2).
- La Liga: winter break, next 01-02 (4), 01-03 (5). Serie A: next 01-02 (5), 01-03 (5). Ligue 1: next 01-02 (5), 01-03 (4).
- Bundesliga: break until 01-08 (1), 01-09 (6).
- So only EPL produces new games before 01-01. The other four have nothing to grade until 01-02, Bundesliga 01-08.

## 1. Live game lines (live_gameline_ledger, 12-12..12-22, full-match markets, half-lines only, vs the market fair at the same moment)

Draw counts as "not a home win" (the scorer's contract). Brier(model) - Brier(market); negative = model better. n = games.

| league | h2h n | h2h diff [CI] | totals n | totals diff [CI] |
|---|---|---|---|---|
| EPL | 16 | +0.0174 [+0.0016, +0.0363] WORSE | 16 | +0.0114 [-0.0133, +0.0348] |
| La Liga | 14 | +0.0220 [-0.0030, +0.0516] | 14 | +0.0204 [-0.0202, +0.0723] |
| Bundesliga | 13 | +0.0170 [-0.0140, +0.0503] | 9 | +0.0143 [-0.0102, +0.0456] |
| Serie A | 12 | -0.0026 [-0.0317, +0.0281] | 12 | +0.0218 [-0.0146, +0.0595] |
| Ligue 1 | 8 | -0.0195 [-0.0519, +0.0088] | 8 | -0.0176 [-0.0526, +0.0328] |

- Only EPL h2h is significantly worse than the market (late game 70+ min: +0.0146 [+0.0031, +0.0279]).
- Ligue 1 is the only league where the model is better on both markets, but no interval excludes zero except h2h at 45-70 min (-0.0454 [-0.0964, -0.0030], 8 games, one of 30 cells looked at, so treat as a lead, not a result).
- La Liga totals 45-70 min is worse (+0.0346 [+0.0023, +0.0716]).
- Ledger gaps: no 12-15..12-17 files. 8 days, 8-16 games per league. Spreads not graded (the home-cover line sign convention is not documented; needs the engine owner).

## 2. Pregame games (opportunity population, first sighting, 12 h+ before kickoff)

IMPORTANT: this is NOT the closing price. The population keeps one row per key at first sighting, and `odds_events` is an
unlabelled per-book drift stream. There is no stored pregame close for soccer. Compared against the market fair `fp` at first sighting.
Log loss model - market (negative = model better), n = games with all outcomes priced.

| league | h2h n | h2h logloss diff [CI] | totals n | totals diff [CI] |
|---|---|---|---|---|
| EPL | 76 | +0.0393 [-0.0040, +0.0806] | 97 | +0.0043 [-0.0188, +0.0289] |
| La Liga | 51 | +0.0483 [-0.0136, +0.1028] | 85 | +0.0486 [+0.0031, +0.0959] WORSE |
| Serie A | 78 | +0.0386 [-0.0096, +0.0849] | 103 | +0.0270 [-0.0173, +0.0719] |
| Bundesliga | 20 | +0.0483 [-0.0266, +0.1276] | 42 | +0.0031 [-0.0325, +0.0415] |
| Ligue 1 | 28 | +0.0024 [-0.0628, +0.0708] | 35 | +0.0217 [-0.0218, +0.0635] |

All ten cells have the model at or behind the market; none beats it. Worst: La Liga totals and La Liga/Bundesliga h2h (about +0.048). Closest to level: Ligue 1 h2h, EPL and Bundesliga totals.

## 3. Props (first sighting; yes/over rows, players who played; void = priced but did not play, excluded)

Realised rate vs model p (fp + me/100) vs market fair fp vs book implied (price px). Brier model - fair is negative everywhere
only because `fp` (one-sided de-vig) is far above reality, the 12-07 finding again, per league now: anytime scorer fair 0.14-0.18 vs realised 0.08-0.09; assists 0.13-0.14 vs 0.06-0.08.

| league / market (pregame) | games | rows | realised | model | fair | book implied | flat ROI at px [CI] |
|---|---|---|---|---|---|---|---|
| EPL anytime | 89 | 2165 | .082 | .072 | .155 | .169 | -57.9% [-65,-51] |
| EPL shots | 89 | 3682 | .240 | .244 | .317 | .342 | -41.2% [-48,-35] |
| EPL SOT | 89 | 3315 | .121 | .129 | .200 | .218 | -52.0% [-58,-45] |
| La Liga anytime | 58 | 1095 | .091 | .060 | .146 | .159 | -47.3% [-59,-36] |
| La Liga shots | 58 | 1771 | .219 | .208 | .293 | .316 | -44.8% [-55,-33] |
| Serie A anytime | 89 | 1994 | .081 | .053 | .139 | .152 | -54.4% [-62,-45] |
| Serie A shots | 89 | 3086 | .199 | .192 | .272 | .293 | -46.5% [-53,-39] |
| Ligue 1 shots | 34 | 1303 | .247 | .252 | .323 | .349 | -34.8% [-45,-23] |
| Bundesliga anytime | 23 | 511 | .092 | .085 | .180 | .196 | -57.3% [-68,-47] |

(full table with assists, SOT and live cells: run `props_grade.py`.)

- Best calibrated model cells: EPL shots/SOT, Ligue 1 shots, Bundesliga shots/anytime (model within 0.01 of realised).
- Worst: anytime scorer in La Liga (model .060 vs realised .091), Serie A (.053 vs .081) and Ligue 1 (.065 vs .081): the model UNDER-predicts goals by a third in three leagues.
- Rows where the model claims >5% edge at the book price lose in every cell with n >= 25: EPL SOT -45% [-76,-10], Serie A SOT -51% [-87,-9], Serie A live SOT -81% [-100,-57]. No prop cell is proven positive.
- Live shots/SOT: model p is ABOVE realised in Serie A (.435 vs .389; SOT .308 vs .260), La Liga (.414 vs .371) and Ligue 1 (.464 vs .425). Over-projection after kickoff in the three leagues.
- Caveat: the flat ROI (-35% to -60%) is the price paid on first-sighting quotes, which is not a real bet population. Read it as "price is far above reality", not as realised betting P&L.

## What this says

1. Nowhere in the top five is there a graded cell where our probability beats the market with an interval that excludes zero, except Ligue 1 live h2h 45-70 min (8 games, a lead only).
2. Worst: EPL live h2h (significant), La Liga totals pregame and live, and every pregame h2h (model +0.04 log loss behind first-sighting fair).
3. Measurement gap: no pregame closing fair is stored for soccer, so "vs the close" cannot be graded for pregame. First improvement: capture a closing fair per game (display/ledger only, off by default) so the next grade is against the close.

## 4. Follow-ups (same day)

- **Pregame close cannot be rebuilt.** `odds_events` is written 2-4 times a day (04-05 and 14-15 UTC) as an unlabelled ladder of
  book prices; the last one before a 15:00 kickoff is ~10 h old. No capture built. Proxy: the live ledger's first tick 5-9 min after
  kickoff (`kick.py`): model - market Brier -0.010..-0.043 in all five leagues, but n = 5-10 games each, so nothing proven.
- **Live game edges are already marked by the rail.** Shared cell grade for soccer live h2h is Brier skill -0.013 [-0.025, -0.003]
  (140 games) and totals -0.019 [-0.048, +0.007] (117 games): not PROVEN_BEATS, so the rail shows red "NO BET". No label built.
  Board live rows unchecked (no live soccer rows at the time). Soccer props: board suggested 1 of ~5,400 rows in 12-20..12-23; cheat
  sheets 1 of 851 prop rows (12-14..12-21), almost all "one-sided market, EV not comparable".
- **Anytime scorer** (`anytime.py`): the miss is a lineup effect. Starters realised 0.099-0.109 vs model 0.056-0.071 in
  La Liga/Serie A/EPL; subs 0.033-0.048 vs 0.047-0.074. PR 192 (Understat rate shrink, default off, replayed) is the existing fix.
- **Lineup-triggered re-price: not worth money.** December soccer prop orders (execution ledger archive, 12-01..12-24): 31, all PAPER, all
  anytime scorer; 4 within 75 min of kickoff ($4.32), 27 earlier ($75), 0 live-money. Value is grading/display only.
- **Spreads convention** (strict_live_cells.json): away-frame line, home covers when H - A > L. Not yet graded here.
- **Goal level** (`totbias.py`, `tm.py`, tiny n): model over-probability below realised in La Liga (0.496 vs 0.576) and Serie A (0.443 vs 0.544),
  above in EPL (0.542 vs 0.464); first-tick model total below actual goals in all five leagues (bias -0.1..-1.3, every CI but Bundesliga spans 0).
  Lead only; needs more games (EPL 12-26..12-30, others from 01-02).

## 5. EPL holiday window read (2026-12-31, `epl_window.py`, read-only)

All 20 EPL fixtures 12-26..12-30 have final scores (none missing; none scheduled 12-28). Games / snapshot rows (rows are repeated ledger
snapshots, not bets). Brier model - market, game-clustered 95% interval; no pre-registered rule for the goal-level read was found, so
the same method as section 1 was used. Spreads graded as away-frame (home covers when H - A > L), taken from strict_live_cells.json, not re-verified.

- Goal level, first live tick: window 20 games model 3.02 vs actual 2.75 (bias +0.28 [-0.49, +1.01]); earlier 10 games -0.12; all 30 games +0.14 [-0.49, +0.74]. No bias shown.
- Live h2h: window 20 games / 1,894 rows +0.0148 [+0.0060, +0.0241] (WORSE); pooled 36 games +0.0159 [+0.0066, +0.0259].
- Live totals: window 20 / 2,094 -0.0018 [-0.0084, +0.0063]; pooled 36 +0.0040 [-0.0071, +0.0161] (level).
- Live spreads: window 20 / 1,885 +0.0177 [-0.0164, +0.0507]; pooled 36 +0.0150 [-0.0070, +0.0368] (not proven either way).
- Strict rows only (quote age <= 120 s, live state not after the quote): same signs and sizes (h2h window +0.0151 [+0.0060, +0.0247], 1,403 rows).
