# NBA data-led leg model: plan, written BEFORE the final test is opened (2026-12-25)

Goal: does our own data (no price in the model) give P(player stat clears the MAIN line) better than the no-vig book price, and where?

- Training: ESPN public box scores 2023-24, 2024-25, 2025-26 (`scripts/pull_espn_nba_boxscores.py`), plus this season's recon files up to 2026-11-30.
- Validation (choosing features/params): time-ordered folds inside training; 2026-12-01..2026-12-10 for the picky rule.
- FINAL TEST (opened once): priced sheet rows dated 2026-12-11 .. 2026-12-24 (14 days). Nothing is tuned on them.
- Model: gradient-boosted trees (shallow, early-stopped) and a regularised logistic, on rolling form, minutes/role, starter, rest, home/away, opponent allowed (by stat), team pace, teammates-out (from past box scores, with a leak check), referees, season level. Output = a distribution (mean+spread) -> P(over line).
- Price comparison: Brier/log-loss of ours vs no-vig price on the same rows; then price+ours.
- Leak check: teammates-out from the box score of the SAME game is NOT allowed. Allowed only: who was out in prior games, plus pregame_expected_minutes/starter files (69 days) where timestamped before the quote. Report with and without.
- Sim without the market: report the model with and without the sim projection (sim is 70-95% market-anchored).
- Picky rule (fixed now): legs where |ours - price| >= 0.05 AND the sign agrees across the boosted and logistic models; choose thresholds on the validation window only. Every cut tried is reported.

## Addendum, written before the final test (2026-12-25 ~02:30Z); everything below used only legs dated 2026-11-08 .. 2026-12-10, mean model retrained at each cut (walk-forward)

Cuts tried (all of them): (a) boosted model vs price, choose window 12-01..10: ours Brier .2539 vs price .2454; leaky teammates-out .2536. (b) walk-forward, 31 days, 6,846 half-point legs:
ours .2537 vs price .2458; price + z (our mean - line, in spreads) .2456 (leave-one-block-out) = no gain. (c) z buckets, 7 buckets. (d) z <= -0.3/-0.4/-0.5/-0.7. (e) 8 situations x 2 sides (16 tests).
Why it misses: the model's gap to the line is small next to the noise (|mean - line| ~1.2 pts on points vs RMSE 6.7), and where it disagrees with the line, the line is mostly right.

Hypotheses fixed for the FINAL test (2026-12-11..24, closed):
- H1 (warning flag): legs with z <= -0.5 (our data leans against the side) hit at least 5 points BELOW the no-vig price. Pre-test: n=206, hit .345 vs price .464, date-bootstrap CI [-18.3, -4.8] pts, same sign in all 3 blocks and both sides. The -0.5 cut was picked among 4 (so treat the size as optimistic).
- H2 (over tax): over legs hit about 3 points below the no-vig price, unders at the price. Pre-test: overs .474 vs .504 (n=3,526); unders .503 vs .500.
- H3: no positive situation is claimed. Weakest: overs with key teammate out last game (-4.4, CI [-9.3,-0.3] before 16-test correction), overs after 4+ days rest (-5.7). Corrected for 16 tests, none passes; they stay as a watch list, not rules.
- Not claimed: any edge to the OVER or any leg our model likes more than the price (z > 0.2 buckets: hit .553 vs price .539, n=1,176 = nothing).

## Addendum 2 (before the final window): the "-12 points" signal does NOT survive on all priced lines

The 206 flagged legs were rows of the cheat sheet's own pool (the sheet picks a side per player; only 1,004 of 5,842 lines had both sides in it), so they were
"sheet picks our model dislikes", not an unselected population. Re-run on EVERY priced NBA main line (`pull_nba_prop_quotes.py` + `nba_universe.py`: both sides,
median de-vigged over 2+ books, one pregame quote >= 5 min before tip, 39,964 legs, 2,910 player-games, 31 days, same walk-forward model):
- z <= -0.5 (side we dislike): n=984, hit .449 vs price .463, gap -1.4 pts, date-bootstrap CI [-6.3, +3.3]; one leg per player-game n=531: gap -1.0 [-4.9, +3.1].
- z >= +0.5 (side we like = the opposite side): n=984, hit .551 vs .537, gap +1.4 [-3.5, +6.3]; ROI at the best recorded price -0.9%. Dedup n=531: +1.0 [-3.2, +4.8], ROI -1.7%.
- z <= -0.7 / >= +0.7: +3.1 / -3.1 pts, intervals +-9 to 14 pts, signs flip between the two tails: noise.
- Overs hit .489 vs priced .498 (n=19,982), unders .511 vs .502; ROI at best price: overs -4.8%, unders -1.5%. A small over tax (-0.9 pts, about 2.6 SE), not the -3 pts of the sheet pool.
Cuts tried in this step: z thresholds -0.3/-0.5/-0.7 (and mirrors) x 3 time blocks x dedup; plus the 4 thresholds and 8 situations earlier = about 40 looks in all.
Verdict: H1 (warning) is WITHDRAWN as a general rule; it was a property of the sheet's own picks. The page now only flags and no longer drops legs on it.
Claims left for the closed final window (2026-12-11..24, all priced lines, one leg per player-game): (A) back the side our data likes: expect no gap (null); (B) overs about 1 point under price.
Anything else found there is reported as exploratory.

## NFL (same method; written before opening the NFL closed window)
Data: nflverse weekly player stats, snap counts, injury reports (pregame status), schedules (roof/surface/rest; the file's spread/total are CLOSING lines and are not used;
temp/wind are actual weather and only exist as `leak_` columns, unused), 2018-2026. Prices: fleet book quotes, one pregame quote >= 5 min before kickoff per book/line/side, both sides,
2+ books, half-point main lines (8 markets; Anytime TD not yet). 9,766 legs, 1,770 player-games, 26 game days (2026-10-11 .. 2026-12-03), walk-forward cuts 10-11 / 11-01 / 11-22.
CLOSED FINAL WINDOW: games on or after 2026-12-04. Not scored.
Pre-test result: Brier ours .2616 vs price .2468 (blend 25%: .2477, no gain). Where we say 70%+ (727 legs) they hit 53.9% (price 52.1%). z <= -0.5 side: gap -1.3 pts CI [-5.7, +2.9]; z >= +0.5: +1.3 [-2.7, +5.5];
z tails at 0.8 flip sign across blocks. Overs hit .478 vs priced .496. Same conclusion as NBA: nothing beats the price.

## Live props (NFL): rule written BEFORE any live result is looked at (2026-12-25 ~02:35Z)
Question: are LIVE main-line player props on fresh quotes easier to beat than pregame ones? "Beat" means the same two tests as pregame: (A) our chance vs the books' de-vigged
consensus on the same legs, Brier, game-clustered; (B) hit rate of the side we like (|ours - books| >= 10 pts) vs its price, with a game-clustered interval. Fresh = quote age <= 120 s.
Decision points: one per game at each of three checkpoints (about end of Q1, about halftime, about end of Q3), main line only (nearest 50/50 over 2+ books), both sides, one leg per player-market.
Our live chance = Gamma-Poisson (prior worth 2 games of the player's last-6 average, plus what he has done this game) for counts; the scenario engine's similar-spot distribution, calibrated, for yardage. No price in it.
Data, in order of quality: (1) the recorder `scripts/record_live_nfl.py` (every 60 s from 2026-12-25: grid cards with quote ages + ESPN box + state; exact clock). (2) Past games: `book_quotes` holds ~20k player-prop quotes per game day captured after kickoff, but
`live_prop_capture` stores only ~3 box checkpoints per game WITHOUT a wall-clock stamp, so past games can only be aligned approximately (clock estimated from wall time since kickoff, clipped to the score timeline, error a few game-minutes).
Verdict rules: a live edge is claimed only if (A) ours beats price with the interval excluding 0 on at least 300 legs in at least 15 games, or (B) the liked side beats its price by >= 3 pts with the interval excluding 0 on >= 300 legs. Otherwise: no live edge.
Until then every live ticket is shown as price-based with the verdict line (pays vs fair payout) and tracked, not placed.

## NBA CLOSED FINAL TEST: result (run once, 2026-12-25 ~03:00Z; legs 2026-12-11..24)
18,544 legs (all priced main lines, both sides, 2+ books), 1,313 player-games, 13 days. Mean model trained on box scores before 12-11; "inj" variant adds pregame injury inputs (2025-26 reports; 2026-27
daily snapshots, checked: 0 of 5,992 players listed OUT on a date then played that date, so the join is pregame-valid).
- Brier: price .2484; ours clean .2593; ours + injuries .2561; 25% blend into price .2489 (clean) / .2484 (inj). Injury inputs help our model a little and it still loses to the price.
- Claim A (back the side our data likes, z >= 0.5, one leg per player-game): clean n=277 hit .563 vs price .554, gap +0.9 pts CI [-3.7, +6.4], ROI at best recorded price -3.0%; inj n=247 gap +2.8 [-2.3, +8.2], ROI +0.6%. NOT confirmed (interval spans 0).
- Claim B (overs ~1 pt under price): overs n=9,272 hit .483 vs .497, gap -1.4 [-3.0, +0.5], ROI -5.6%; unders +1.4 [-0.5, +3.0], ROI -0.3%. Direction as expected, NOT significant.
- Calibration: where we say 70%+ (827 legs) they hit 52.1% (price 52.6%): our confidence carries no information at the top.
- Exploratory (not claims): disliked side z <= -0.5 gap -2.1 [-6.2, +3.1]; teams with a regular OUT: gap 0.0.
Conclusion: no data edge over the no-vig price on NBA main lines, on a test that was closed, fixed in writing, and run once. The builder keeps using the price as the chance.

## NFL CLOSED FINAL TEST: result (run once; games 2026-12-04..24; model trained on games before 12-04)
3,784 legs, 688 player-games, 9 game days. Brier: price .2449, ours .2606 (still worse). Where we say 70%+ (262 legs): hit 59.5% vs price 53.0%.
Liked side (z >= 0.5, n=284): hit .588 vs price .527, gap +6.1 pts, game-clustered CI [-0.8, +12.5]: suggestive, NOT confirmed (and was +1.3 in the pre-test blocks).
Overs +2.9 [+0.4, +5.3] (the pre-test said -1.8): the sign flipped, so no claim. No NFL claim was registered beyond "no edge", so this is exploratory.
FORWARD CLAIM registered now for NFL games after 2026-12-25 (not yet played): the liked side (z >= 0.5) beats its no-vig price by >= 3 pts with a game-clustered interval excluding 0 on >= 400 legs. Until that is met the builder stays price-based.
