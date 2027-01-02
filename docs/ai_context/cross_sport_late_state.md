# Cross-sport late-game state: one mechanism, tested where it hasn't been (registered 2027-01-02 ~05:30Z, BEFORE any result)

Mechanism (starts from the game, never the price): late in a game the LEADING side protects the lead (runs the clock, sits starters, kicks or passes less, shoots late) and the TRAILING side presses (hurry-up, pulled goalie, fouling, onside kicks). The first cuts the leader's scoring; the second raises the trailer's. A live total that extrapolates the game's earlier pace keeps both flat. It shows up in the leads already found: NFL Q4 under with a 24+ lead, men's college blowout under, NBA under after a big halftime lead, NHL trailer late (+1.5 / under when one goal apart). Not yet tested for: college football. Free saved data covers it: FBS games 2023, 2024, 2025 with points by quarter (`ncaaf_source/historical_truth/games_<year>.json.gz`, 874 games for 2024). No prices are read (none are saved for these seasons), so this is the GAME half of the test only; a price half needs live totals and is a later step.

Choose on 2023 and 2024, judge on 2025 (read once). Regular season and postseason both in; FBS home or away both FBS (classification "fbs" for both). Unit: the game (bootstrap by game, 2,000 draws, seed 20270102).

T1 (leader protects). After three quarters the margin is M. Flat extrapolation of Q4 total points = (points in Q1..Q3)/3. Q4 surprise S = actual Q4 total points minus that. Group A = M >= 24, group C (control, removes the natural shape of Q4) = M <= 9. Result = mean S in A minus mean S in C. Expected sign: NEGATIVE. PASS: the judging interval (95%) on 2025 lies below 0 AND the choosing difference is also below 0. FAIL: the judging interval excludes -1.0 points on the low side, i.e. lies entirely above -1.0. Otherwise CAN'T TELL. The smallest effect visible is stated from the group sizes when counted, before the outcome is read.
T2 (trailer presses). Games after Q3 with 1 <= M <= 8. Trailer's Q4 surprise = trailer's Q4 points minus its (Q1..Q3 points)/3; leader's the same. Result = mean trailer surprise minus mean leader surprise. Expected sign: POSITIVE. PASS: the judging interval lies above 0 and the choosing difference is above 0. FAIL: the judging interval lies entirely below +1.0. Otherwise CAN'T TELL.

Tries: 2 tests (T1, T2), one sport, one choose and one judge read each. Counted as 2 tries in the cross-sport ledger. Anything else looked at afterwards is labelled a descriptive table, not a test.

## Result (run ~05:45Z; `scripts/cross_sport_late_state_cfb.py`; note: the script printed group sizes and results together, so the "smallest visible effect" was not stated before the outcome was seen; the interval widths are in the rows below)
FBS vs FBS games with points by quarter: 1,501 (2023-24, choose) and 762 (2025, judge).
| test | window | groups | result (points) | verdict |
|---|---|---|---|---|
| T1 leader protects (lead >= 24 after Q3 vs margin <= 9) | choose | 304 vs 616 | -6.81 [-8.01, -5.60] | |
| | judge | 161 vs 309 | -5.85 [-7.48, -4.24] | PASS (both windows negative, judge interval below 0) |
| T2 trailer presses (margin 1-8; trailer surprise minus leader surprise) | choose | 522 | +1.64 [+0.96, +2.34] | |
| | judge | 253 | +0.91 [-0.22, +2.00] | CAN'T TELL (interval includes 0) |
Reading: in college football the game does what the mechanism says for the leader: Q4 scoring falls about 6 points below the flat extrapolation, against the games that are still close. This is the game half only; the books' live Q4 total (price half) is not read, and the NFL version showed the books already leave most of this out (11-12 points left, 8-11 scored).
Descriptive (not a test; 2023-25, 465 lead>=24 games vs 924 close): Q4 drives 4.80 vs 5.91, seconds per drive 193 vs 154, share of drives that score 29.2% vs 33.5%, Q4 points 11.6 vs 14.4. So the drop is mostly the CLOCK (about 19% fewer drives, each longer) and a little lower scoring per drive. The clock, not only the margin, is the live quantity to watch.
Tries: 2 (T1, T2).
