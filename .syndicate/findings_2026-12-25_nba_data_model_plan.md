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


## Addendum 2026-12-25 (06:30Z): scout test, "notes" before bets (WRITTEN BEFORE ANY RESULT IS READ)

Asked by the strategy thread (Amyn's idea: data as scout first, bet second). NBA, dates as stored (2026-10-21 .. 2026-12-24).

**Avoid-flag answer (descriptive; 12-11..24 is a used window).** On the 18,544 closed-test legs, z<=-0.5 (ours, no injuries): n 593 legs, 89 games, hit 44.7% vs price 46.8%, gap -2.1 pts, game-clustered 95% [-8.5, +4.0]. With injury inputs (z_inj): n 479, 42.8% vs 46.4%, gap -3.6 [-9.8, +2.8]. The earlier 34.5% vs 46.4% on 206 legs (a cheat-sheet pool) did NOT hold. The file holds both sides of every line, so "avoid" is the mirror of "liked".

**Notes (what a note claims), all from facts known before tip:**
1. Minutes shift: projected minutes differ from the player's last-10 average by >=4, cause tagged (teammate out / teammate back / rest / starter change).
2. Role change: the player's last-game starter status differs from his last-10 starter share, or the team's top-minute starter is OUT and he is the next bench player by last-10 minutes; claim = projected minutes and projected points/rebounds/assists = projected minutes x his last-10 per-minute rate.
3. Back-to-back or 3 games in 4 nights (nba_rest_travel), claim = starter minutes lower than last-10 average.

**Knowable rule.** Injury rows only if `tip_utc` minus report time >= 30 minutes (use `report_et`, `tip_utc`, `knowable_when`; a report after that is not used). Starting fives are NOT known pre-tip in the stored data, so the box-score "starter" flag of the game being predicted is never used; only prior games' starter flags. Last-10 = the player's previous 10 games he played, before the date. Season average = prior games this season.

**Projection.** Ridge regression on pre-tip features (last-10 min, last-5 min, season min, last-game starter, starter share last-10, teammates OUT count and their summed last-10 minutes, teammates back vs last game, b2b, 3-in-4, home), fit on all box dates before the test date (2023-24 on, refit weekly, walk-forward). No test row ever in its own fit.

**Windows.** Walk-forward development 2026-11-01..11-30 (fit through 11-30, thresholds fixed from this text); CHECK 12-01..12-10 run once; 12-11..12-24 shown labelled "already used"; 12-26 onward untouched.

**Grade A (did it come true).** Per note: error = |actual - claim| for minutes (and for the implied stat). Compare mean absolute error with (a) the player's season average, (b) his last-10 average (the fair one). PASS = MAE at least 10% lower than last-10, game-clustered bootstrap 95% interval of the difference excludes 0, and at least 300 notes over at least 100 games. A window with fewer notes/games is "not enough to tell", not a pass.

**Grade B (room for a bet).** Needs the prop line history (local quotes cover only to 12-10, so B is read on dev and CHECK only). Claimed stat shift = (projected minutes - last-10 minutes) x last-10 per-minute rate. Primary: moved share = (consensus line of the day's last capture before tip - player's last-10 average of that stat) / claimed shift, using points, rebounds, assists lines with both sides present. Secondary: first-to-last capture move on the day. Room exists only if the primary share is under 0.70 (median over notes, with game-clustered interval) AND the note passed Grade A. Notes with |claimed shift| < 0.5 of the stat are left out of B (division noise); the count dropped is reported.

**Verdict wording fixed:** "scout works" only if A passes and B shows room; "scout is right but the line already knows" if A passes and B does not; otherwise "no".

### Scout test results (07:50Z) — script `scripts/nba_scout_notes.py`; outputs `~/scout_A_2025-26_run2.txt`, `~/scout_2026-27.txt`

Deviations, stated plainly: (1) the stored prop lines (`quotes_*.csv`) begin 2026-10-25, so Grade B can only be read on SEASON 2026-27 (dev 11-01..11-30, check 12-01..10); Grade A was read on both 2025-26 (injury reports with report times, >=30 min before tip) and 2026-27 (the fleet's daily snapshot, which has a date but no report time). (2) The first run of 2025-26 joined the rest file by team name and got zeros (the rest file uses full names, the box uses codes), so there were no rest notes and the model had no rest inputs; the check window was read once like that (all-notes 7.5% less error than last-10, minutes-shift 28.5%), then I switched to the box's own schedule and re-ran; the second run is the one reported, and the check window was therefore read twice. No threshold was changed.

Grade A (MAE of minutes, note vs the player's last-10 mean; PASS needs >=10% less, interval above 0, >=300 notes over >=100 games):
- Minutes shift (|projection - last-10| >= 4): 2025-26 dev 398 notes/170 games, 20.1% less error, PASS; check 66 notes/40 games, 27.2% less, interval above 0 but too few notes to pass the count rule. 2026-27 dev 456/168, 27.6% less, PASS; check 62/32, 14.4% less, interval includes 0 (too few).
- Role change: 3-6% less error, interval above 0 on dev, not near 10%. Rest load (back-to-back / 3 in 4): no better than last-10 (-1.7%, -3.7%).
- Points that follow from the minutes: only slightly better (shift notes: 5.06 vs 5.31 in 2025-26 dev; 4.62 vs 5.01 in 2026-27 dev).

Grade B (2026-27; share of the claimed stat shift already in the consensus line, relative to the player's last-10 average; room only if the upper end is under 0.70):
- Minutes shift: dev 0.73 [0.64, 0.84], check 0.81 [0.53, 1.11]. All notes: dev 0.64 [0.56, 0.73], check 0.75. Role change dev 0.57 [0.43, 0.71], check 0.84. The line moves only 0.04-0.14 of the claim during the day, so the news is in the line before the first capture.
- Verdict: **the scout is right about minutes shifts, and the line already knows**. No kind of note has shown room for a bet.


## Addendum 2026-12-25 (07:20Z): live notes tested on past games (WRITTEN BEFORE ANY RESULT IS READ)

Data: `~/nba_history/events/nba_events_<season>.csv.gz` (play-by-play: kind, sec_elapsed, players, score; fouls carry `(P<n>.T<m>)` = the player's own foul count), `stints_bulk/stints_<season>.csv.gz` (lineup of five per team stint with start/end second), `coaching/nba_coaching_team_game.csv.gz` (prior_* columns only). Regular season only (`phase == reg`); regulation seconds only (0..2880; overtime minutes are not part of any claim). Fit seasons 2019-20..2022-23; TEST 2023-24 and 2024-25 with no refit; 2025-26 reported as a labelled extra; 2026-27 untouched.

**Expected minutes** = the player's average over his previous 10 games (stint minutes, any season, at least 5 games). No expected-minutes feed exists in the history, so this is both "expected minutes" and the fallback.

**Baselines** at trigger second t, for the minutes a player has left in regulation: (A) expected minutes x (2880 - t) / 2880; (B) pace so far = minutes so far x (2880 - t) / t.

**Triggers (first time per game, team or player):**
- F foul trouble, per starter (in the first stint of the game): his 2nd foul if it falls in Q1 (second <= 720); his 3rd foul if before halftime (second < 1440); his 4th foul if before the end of Q3 (second < 2160). Trigger second = that foul. If a player meets more than one, the earliest. Claim: his remaining regulation minutes = baseline A x ratio fitted per foul count on the fit seasons (ratio = sum actual / sum baseline A). Foul 2, 3, 4 are also shown separately (labelled extra).
- R short rotation, per team at second 1440: 8 or fewer players with 4+ minutes so far. Claim: the sum of the starters' second-half minutes = baseline A x fitted ratio.
- I early injury proxy, per player: expected minutes >= 15, leaves the floor before second 2160, has been out 300 seconds without returning (trigger second = exit + 300), has fewer than 4 fouls, and the lead is under 20. (Injury exits are not marked in the play-by-play; this is the stated proxy and it also catches ordinary long rests, which is part of what is being tested.) Claim: each teammate with expected >= 15 gets baseline A + alpha x (the exited player's baseline A left) x (teammate's expected / sum of eligible teammates' expected), alpha fitted on the fit seasons by least squares. The on/off file (`nba_teammate_onoff.csv.gz`) holds rates, not minutes, so it is NOT used for the minutes claim.
- B blowout, per team: lead of 20 or more (either side) with 9:00 or less left in Q4 (second >= 2340), first time. Claim: the sum of the starters' remaining minutes = baseline A x fitted ratio.

**Error and pass rule.** Per trigger: absolute error of the claim, of baseline A, of baseline B (for F per player; for R and B on the starters' summed minutes; for I the mean absolute error over the eligible teammates). A claim PASSES only if its MAE is at least 10% below BOTH baselines, the game-clustered bootstrap interval of each difference (corrected for 4 tests: 98.75% interval) is above 0, and there are at least 300 triggers over at least 100 games in the test seasons. Fewer triggers/games = "not enough to tell". Every cut tried is reported (seasons, foul counts, extras).

**Labelled extra (not the main test):** does the team's own prior habit (`prior_f2_bench_rate`, `prior_f3_bench_rate`, only where `n_prior_games` >= 10) improve the foul note over the league ratio? A least-squares ratio = a + b x rate fitted on the fit seasons for foul 2 and 3, compared on the same test triggers.


## Addendum 2026-12-25 (07:05Z): how fast do props react to injury news (WRITTEN BEFORE ANY RESULT IS READ)

**Events.** ESPN's injury snapshot (`~/injury_snapshots/nba/espn_injuries_2026-12-25.csv`, the only snapshot there is; each player carries only his LATEST status and `espn_status_date`) rows with status Out and `espn_status_date` from 2026-10-25 to 2026-12-24 (74 rows). Players who came back are not listed, so "back" news cannot be tested; this is stated. An event is kept when the player's last-10 minutes were >= 15 (stored box scores) and his team has a game whose tip is within 48 h after the news time T in which he did not play, and a pre-news quote exists. T = ESPN's own status time.
**Teammates the note names.** The scout test's minutes-shift notes (|projection - last-10| >= 4, same ridge model, injuries from the fleet snapshot) in that game whose cause is "teammate out", positive shift only, for points, rebounds and assists.
**Reads.** From the fleet's change-only quote log (`tracking/book_quotes/<date>.jsonl.gz`, read one day at a time, streamed, rows kept only for those players): the book's main line (the line whose no-vig over chance is nearest 0.5) as of the last quote before T and as of T + 5, 15, 30, 60, 120 minutes (by our capture time), by book, DraftKings and Fanatics separately and all books pooled.
**Main measures.** (1) Share of the claimed stat shift in the line at each lag = (line - player's last-10 average of the stat) / claimed shift, claim = (projected minutes - last-10 minutes) x his last-10 per-minute rate; leave out |claim| < 0.5. (2) Settled bet: the first quote we captured after T, on the side of the claim, at its own price, settled with the box score; edge = hit rate minus the price's break-even chance (vig included), pushes dropped, game-clustered 95% interval.
**Pass.** Edge >= +1.5 points with lower 95% bound above 0, at least 300 bets over at least 100 games. Fewer = "thin" (reported as such, not as a pass or fail). Reported separately: DraftKings, Fanatics, all books.
**Timing.** For each event, the first time any book's main line for a named teammate moved >= 0.5 points toward the claim relative to the last quote before T-6h (by the book's own `book_updated_at`), minus T. If lines usually move before ESPN's time, the idea is dead for us; the share of events with a move before T is reported.
Memory cap 1.2 GB (ulimit), one day file at a time.

### News-reaction results (07:30Z) — `scripts/nba_news_reaction.py`, output `~/news_reaction.txt`
Events kept: 22 of 67 Out rows with 15+ expected minutes (named teammate lines: 22, from 30 notes); 6 games for the settled bets. Share of the claimed shift already in the line: before the news 0.79 (all books; DraftKings 0.76, Fanatics 0.89), 0.79 at +5 and +15 min, 0.81 at +30 and +60, 1.04 at +120 (intervals very wide, 0.3 to 1.6). First move of 0.5 or more in the claimed direction came a median 104 minutes after ESPN's time; 37% of lines had moved BEFORE ESPN's time. Settled bet on the first quote after the news (claim side, its own price): all books 22 bets, 6 games, edge +1.7 [-15.7, +13.0]; DraftKings 22 bets, -9.3 [-24.0, +8.7]; Fanatics 18 bets, -4.5 [-29.5, +29.5]. All "thin" (needs 300 bets over 100 games); the snapshot holds only each player's latest status, so there are few events and no "back" news. Sorting audit: every sort in the NBA scripts is by date first (then game id); nothing sorts by game id alone.

### News-reaction SECOND READ (08:10Z), the app's injury change log (`news/nba/injuries/`, 10-25..12-24), output `~/news_reaction_log.txt`; the first read (snapshot, 22 lines) stays above
Same rules, but the clock is OUR capture time (the soonest we could act); ESPN's own time is reported for OUT rows. Flaps/re-announcements within 12 h dropped; BACK news = a cleared row for a player Out more than 24 h and not Out again within 12 h (it has no ESPN time). Events: 1,010 changes, 407 with 15+ expected minutes and a named teammate note (381 out, 26 back); unique teammate lines 335 (325 out, 10 back) in 85 games.
Share of the claimed shift in the line (all books, mean [95%]): before the news 0.43 [0.31, 0.56]; +5 min 0.43; +15 min 0.46; +30 min 0.50; +60 min 0.59 [0.46, 0.72]; +120 min 0.57. DraftKings 0.45 before, 0.65 at +120; Fanatics 0.61 before, 0.50 at +120 (n 39-64).
First move of >= 0.5 toward the claim: median 102 minutes after our capture; before our capture in 15% of lines; within 15 minutes after in 5%.
Settled bet on the first quote after our capture, claim side: DraftKings 306 bets / 80 games: hit 52.3% vs break-even 52.5%, edge -0.2 pts [-7.5, +6.9]; Fanatics 46 bets / 25 games: -4.7 [-20.8, +12.5]; "any book (best price of the first 20 quotes)" 322 bets: +1.9 [-4.4, +7.9] (not comparable: picking the best price among quotes can pick a different line). None passes (needs +1.5 with lower bound above 0, 300 bets over 100 games); DraftKings is just under the game count: **thin**. Verdict: props react slowly (about half the claim is in the line at the news, 0.6 an hour later), which leaves room in principle, but the first-quote bet shows no edge yet, so leave it to collect forward.

### Live notes on past games: results (08:50Z), `scripts/nba_live_notes_test.py`, output `~/livenotes_result.txt`
Fit 2019-20..2022-23 (ratios and alpha), test 2023-24 and 2024-25, no refit. Order by date (rest-file dates; 5 games of 2024-25 had no date and were dropped); expected minutes = last-10 average. Claims vs A (expected minutes x time left) and B (pace so far); 98.75% game-clustered intervals (4 tests).
- **F foul trouble:** 3,347 triggers / 1,862 games: MAE 4.30 vs A 5.04 (+14.7% better) and B 12.33 (+65%): PASS in both seasons separately (+15.5%, +13.7%). Foul 2: +13.0% vs A, PASS; foul 3: +11.2%, PASS; foul 4: +23.6%, PASS (labelled extras).
- **B blowout:** 1,723 triggers / 863 games: MAE 7.06 vs A 12.49 (+43.5%) and B 12.90 (+45.3%): PASS in both seasons.
- **R short rotation:** 878 / 787: +2.6% vs A, -2.2% vs B: no.
- **I early injury proxy:** 28,633 teammate rows over 2,443 games; alpha fitted -0.20 (teammates do NOT gain the leaver's minutes, because the proxy mostly catches ordinary rests): -0.5% vs A: no.
- **Extra, team's own prior foul habit** (prior_f2/f3_bench_rate, n_prior_games >= 10): no gain over the league ratio (foul 2: +0.003 [-0.063, +0.072]; foul 3: +0.017 [-0.049, +0.082], MAE points).
- **2025-26 extra NOT done:** the events and stints for 2025-26 carry ESPN ids that do not match the stored box ids (and phase is named "regular"), so the games cannot be dated; reported as not done rather than guessed.
What passing means: the notes predict MINUTES better than the pre-game expectation. Whether a live prop line already prices the foul or the blowout is a separate test (the recorder's data).

## Addendum 2026-12-25 (14:50Z): are LIVE props already priced for foul trouble and blowouts? (rule written after the COUNT, before any result)

**Count first (no result read).** 2026-10-25..12-24: ESPN plays with wall-clock times cached for 417 games; in-play prop rows in the quote log: 3,882,633 over 567 tips (fanduel 752k, hardrockbet 612k, bovada 610k, draftkings 608k, espnbet 467k, williamhill_us 447k, betmgm 220k, kalshi 75k, fanatics 60k, betrivers 15k, polymarket 12k, pinnacle 5k). Foul-trouble triggers (starter's 2nd foul in Q1, 3rd before half, 4th before the end of Q3, first per player): 942 in 417 games; with a quote for that player captured 0-60 s after the trigger: 282 in 203 games (feed delay 0 s), 294 in 211 games (30 s), 282 in 204 games (60 s). Blowout triggers (lead of 20+ with 9:00 or less left in Q4): 130 games.
**Trigger time** = the foul/score play's own `wallclock` (ESPN's time) plus an assumed feed delay D (0, 30, 60 s reported; today's recorder measures the real one). A play with no wallclock is dropped. A quote counts only if captured at or after trigger + D.
**What is claimed.** F: the starter's remaining regulation minutes = baseline A x the fitted ratio for that foul count (ratio from the fit seasons, `nba_live_notes_test.py`); the claimed change in his final stat = (claim minutes - baseline A minutes) x his last-10 per-minute rate; side = under on points, rebounds, assists (and, for the line shape, over never). B: the same for the starters of both teams.
**Measure 1 (is it in the line?).** Share of the claimed stat change already in the line at trigger + D + 60 s: (the player's expected remaining stat from baseline A - the line's implied remaining stat) / the claimed stat change, where the line's implied remaining = the main in-play line (the line whose no-vig over chance is nearest 0.5, DraftKings and Fanatics separately and all books) minus the stat so far (from the plays). Clipped to [-2, 3].
**Measure 2 (the bet).** Bet the claim's side at the first quote captured at least 60 s after trigger + D, at its own price, ONLY if that exact line and price is still the book's latest record at the book's next capture for that player (a price that changed at the next record is counted as "gone", and the gone share is reported). Settled with the box score; edge = hit rate minus the price's break-even chance; game-clustered 95% interval. Pass: edge >= +1.5 points, lower bound above 0, at least 150 triggers over at least 60 games; below that = thin.
**Trap check.** The same bets on similar starters of the same game in the same minute with NO foul trouble (no foul count of 2+ in Q1, 3+ before half, 4+ before Q3's end, and not in a blowout), same side, same rule. If those win too, it is stale prices and not the note.
**Look-ahead guard.** Quotes before the trigger are only used for the "line before" read; "next capture" only for the fill test; the first 10 cases are read by hand end to end before any total is reported. Memory cap 1.2 GB per process; one table at a time.

## In-play results (2026-12-25 14:45Z), main case feed delay 30 s
Foul trouble (942 triggers): share of claimed change already in line 60 s later 0.62 [0.55,0.70]. Under bets at first quote >=60 s after: DraftKings 2,160 bets/358 games edge -3.3 [-5.5,-1.3]; Fanatics 447/239 -4.5 [-9.2,+0.5]; controls (starters without foul trouble) -2.6 / -3.3, i.e. vig, no stale-price edge. Labelled cut (quote within 180 s): DK -2.4 [-6.1,+1.3] (950 bets). Closed as a betting idea.
Blowouts: share 0.70 [0.58,0.82]; ANY +2.7 [-0.2,+5.5]; DK 293 bets thin. Watch list only: grade on recorder games under the same rule, no re-cutting old data.
Caveats: in-play log cadence is minutes, so the 15 s "gone" test is uninformative; hand check showed some first quotes up to 47 min after trigger. D=0 / D=60 checks pending.
Notes stay usable on the live parlay page to choose/warn on legs, marked "no proven edge".

### D=0 and D=60 checks (15:30Z): same answer as D=30
Foul trouble share 0.62/0.63; DraftKings -3.2 [-5.4,-1.1] (D0), -3.2 [-5.5,-1.1] (D60); Fanatics -4.4/-4.6; controls -2.8/-2.6 DK. Blowouts thin (DK +2.9 / +1.1, intervals include 0). Foul trouble closed as a betting idea; blowouts watch list only.

## Forward log, injury news (rule written 2026-12-25 15:35Z, before any forward result)
Why: the past read was thin (335 lines/85 games, DK edge -0.2 [-7.5,+6.9]); a forward test removes any chance that the past cuts were tuned.
Events: each new Out or Back in the app injury change log (`news/nba/injuries/<date>.jsonl`, events new/changed/cleared) captured from 2026-12-25 15:35Z on, for a player with 15+ minutes a game, game not yet tipped. No other filter.
Record per event: our capture time, player, claim (out = under, back = over on points/rebounds/assists), each book's first quote after capture, at +60 min and at the last pre-tip quote, and the settled result. Joined from the fleet quote log and box scores, read-only; no new pulls.
Bet rule: under (Out) or over (Back) at the first quote after capture, one unit per player-market-book, DraftKings and Fanatics reported separately, ANY as a labelled extra.
Sample: stop at 300 bets across 100 games. Grade once, at that point, game-clustered bootstrap 95% interval, no re-cutting. Also report edge vs own closing no-vig price. Pass = interval above 0 for DraftKings or Fanatics; otherwise closed.
Betting change: no (research only).

## NFL receptions/yards fallback chance, calibration on past sheets (2026-12-25 ~15:50Z)
Fallback = normal chance from the sheet's projection and the spread of the last 10 games. Checked on 9,971 past NFL sheet rows (33 dates, graded by production's reconciler). Weight on (ours - market): all -0.06 [-0.21,+0.10]; receptions -0.08 [-0.31,+0.15]; receiving yards +0.15 [-0.07,+0.37]; rushing yards -0.17 [-0.47,+0.17]. Brier ours 0.271 vs market 0.245. Where it said 80%+ (470 rows) legs hit 53.6% against a market 57.3%; where it said 15+ points above the market (1,885) legs hit 48.2% against 51.1%. No skill: weight 0.
Effect: the 15:35Z data-led set is revised (file `..._rev1_fallback_weight0.jsonl`, original kept). LAR @ SEA no longer clears: needs +365, legs multiply to +349. All data-led tickets dropped.

## Scoreboard: how often "called X%" hits, by band and market (rule written 2026-12-25 16:45Z, before any result)
Coordinator brief: widen the pool beyond main-line props (moneylines, alternate spreads and totals, team totals, alternate prop lines) and report hit rate and flat-bet return by chance band and market, to see where being right costs the least in vig.
Pool built here: (a) NBA full-game moneyline, spread, alternate spread, total and alternate total, from the fleet's per-day quote state (`book_quotes/<date>.state.json`, last change per key), games from the cheat sheet's game list, scores from ESPN box files; only quotes whose last change is 5+ minutes before tip are used (keys that changed later are dropped, which is a bias toward quiet lines and is stated on the page). (b) NBA and NFL main-line props from the closed universe files (called chance = no-vig consensus, price = best price at any book). Team totals and alternate PROP lines are NOT in this pool (no history file found for them yet).
Called chance = mean of each book's no-vig two-way chance at the same line, 2+ books. Price for game markets = better of DraftKings and Fanatics at that selection. Bands 50-60, 60-70, 70-80, 80-90, 90+. Per market group and band: legs, games, mean called chance, hit rate, flat 1-unit return at the listed price; pushes dropped; 95% intervals by game bootstrap (300 draws, seed 1). Report all cells, not only good ones; a cell under 100 legs is marked thin.

### Scoreboard result (2026-12-25 ~16:35Z). First build discarded: it used each quote's last change, and alternate rungs that never repriced after tip are the ones that went on to win (hit 100% at called 70-80%). Rebuilt from the last quote 5+ minutes before tip (77 days of daily logs, 396 NBA games 2026-10-25..12-23; four books for the chance, DK/Fanatics for the price).
Alternate spreads: called 55/65/75/85/91% -> hit 55.4/66.0/77.9/87.4/92.7%, flat return -3.6/-2.9/-0.9/-2.3/-2.6%. Alternate totals: 55/65/75/85% -> 56.0/66.9/76.8/87.1%, flat -2.5/-1.9/-2.3/-1.8%. Moneyline: 55/64/75/84% -> 54.3/63.3/70.5/88.2%, flat -5.3/-5.4/-9.3/+0.8% (thin above 80%). Main spread/total near 50%: about -1% to +3%, intervals include 0. Main props NBA 60-70%: -4.7% [-9.0,-0.7]; NFL 60-70%: +2.1% [-5.6,+9.8] (451 legs).
Reading: being right costs 1-3% of stake in vig on alternate spreads and totals at every band from 55% up, with no band clearly positive; the smallest losses are alternate spreads 70-80% (-0.9%), alternate totals 80-90% (-1.8%) and totals 60-70% (-1.9%). Hit rates run 0-2 points above the called chance on alternate lines at 70%+. Moneylines cost the most (5-9%) in the 50-80% bands.

## Does our sim agree-or-not help inside the 70-80% band? (rule written 2026-12-25 ~16:45Z, before any result)
Pool: the scoreboard's NBA alternate spread and alternate total legs called 70-80%, same prices, restricted to games with a sim line on that day's cheat sheet (sim total from the totals row, sim home margin from the spread/moneyline row). Agree = the sim's number is on the leg's side of the leg's line (total over L: sim total > L; spread for team T at line s: sim margin of T + s > 0); strong agree = by 3+ points (a labelled extra). Compare hit rate and flat return, agree vs disagree. Dates split: first 60% of dates = development, last 40% = check. Game-clustered bootstrap (300, seed 1). Pass = the hit-rate gap agree minus disagree has an interval above 0 in BOTH halves and agree's flat return beats disagree's. One test, all cells reported.
Parlay back-test rule (written now): per day, take the legs in the 70-80% band (alternate spreads and totals) with a DraftKings/Fanatics price, one leg per game; sort by called chance descending, tie by earlier tip; ticket = top 2 (or top 3) from different games, nothing else chosen after seeing results. Report hit rate, flat return, longest losing run and the worst drawdown, at no boost, +25% and +50% profit boosts (boost multiplies the profit on a win). Days with fewer than 2 (3) such games are skipped and counted.

### Results of the sim-agreement test and the parlay back-test (2026-12-25 ~16:50Z; rules above, run once)
Sim agreement inside the 70-80% band (alternate spreads and totals, 5,770 legs with a sim line, 392 games; cut date for the 60/40 split is in band_tests.json): 94% of legs agree with the sim (an alternate line at 70-80% is usually on the sim's side), so the comparison group is small. Development (3,582 legs/244 games): agree hit 79.0% flat +0.4%, disagree (251 legs) 81.7% flat +3.6%, hit gap -2.7 pts [-10.4,+7.6]. Check (2,188 legs/148 games): agree 78.1% flat -0.5%, disagree (118 legs) 57.6% flat -26.7%, hit gap +20.5 [+2.2,+39.4]. All: gap +4.7 [-2.7,+13.9]. FAIL by the rule (interval above 0 in only one half). Strong agree (3+ points) is 90% of legs and reads the same as agree.
Parlay back-test, one ticket per day, top by called chance, different games, 70-80% alternate legs: 2 legs, 60 tickets (2 days skipped): hit 71.7% vs 63.8% called, flat return +4.5% [-10.0,+21.8]; +25% boost +12.8% [-3.0,+31.5]; +50% boost +21.0% [+4.1,+41.1]; longest losing run 3, worst drawdown 6.6 units. 3 legs, 54 tickets (8 days skipped): hit 53.7% vs 50.9% called, flat -5.3% [-28.6,+16.2]; +25% boost +4.9% [-20.9,+28.8]; +50% +15.2% [-13.3,+41.4]; longest run 3, drawdown 7.8 units. Small samples: 54-60 tickets; the 2-leg hit rate 8 points above its called chance is within noise at that size.

## Parlay check at the called chance, and a smallest-vig leg rule (written 2026-12-25 ~16:40Z, before the run)
Check: for the back-tested 2- and 3-leg tickets, report the average payout (decimal), the expected return AT THE CALLED CHANCE (called chance x decimal - 1; with boost b: called x (1 + (decimal-1)(1+b)) - 1), next to the realised hit and return. The boost a ticket needs is computed from the called chance, never the realised hit rate.
New rule to test (labelled in-sample descriptive, because these games were already looked at; only forward results count): same pool (alternate spread/total legs called 70-80%, DraftKings/Fanatics price), one leg per game, but choose the legs with the SMALLEST VIG, vig = break-even chance of the price minus the called chance; ties by earlier tip; top 2 (and 3) per day from different games. Same back-test columns. The forward test starts with today's log.
Result (run once, in-sample, descriptive): the coordinator's arithmetic holds. 2-leg highest-called-chance tickets (60): average decimal 1.458, called chance 63.8%, return AT THE CALLED CHANCE -7.0% unboosted, +0.4% with a 25% boost, +7.7% with a 50% boost (realised: +4.5%, +12.8%, +21.0%, luck on a 71.7% hit rate). 3 legs (54): decimal 1.764, called 50.9%, called-chance return -10.2%, -0.5% (25% boost), +9.3% (50%). Smallest-vig rule: average leg vig 0.9-1.0% against 2.9-3.0%; 2 legs: decimal 1.687, called 58.2%, called-chance return -2.2% / +7.7% / +17.6%, realised -5.9% / +3.5% / +12.9% (hit 56.7%); 3 legs: decimal 2.177, called 44.4%, called-chance return -3.8% / +9.1% / +22.0%, realised -1.1% / +12.1% / +25.2% [-7.0,+65.2]. Boost needed is quoted from the called chance. The smallest-vig rule is a NEW rule to test forward only (today's log onward).

## Side split of alternate game lines (rule written 2026-12-25 ~16:40Z, before the run; prompted by the strategy thread's NBA alternate-over finding)
The strategy thread's finding (335,509 rungs / 352 games, 75-85% hit .750 at a .799 price, -6.2%) is about ALTERNATE OVER rungs, about 950 rungs a game, which can only be player-prop ladders. The scoreboard's pool is full-game alternate spreads and totals (about 30 rungs a game), a different pool, so both can hold.
Split here: alternate totals by side (over, under) and alternate spreads by role (favourite = line below 0, underdog = line above 0), bands 60-70, 70-80, 80-90, same legs and prices as the scoreboard, game-clustered 95% intervals. A side is left out of tickets if its flat return in the 70-90% bands has its 95% interval entirely below -2%. Everything is reported.
Result (396 NBA games, last quote 5+ min before tip; flat return at the DraftKings/Fanatics price, 95% game-clustered): 70-90% band: alternate TOTAL OVERS 4,999 legs, called 80.4%, hit 80.3%, return -4.5% [-8.9,-0.4]; alternate TOTAL UNDERS 5,378 legs, called 80.6%, hit 84.2%, return +0.2% [-3.9,+4.3]; alternate SPREAD FAVOURITES 460 legs, return -3.3% [-13.4,+6.3]; alternate SPREAD UNDERDOGS 9,057 legs, called 81.8%, hit 84.0%, return -1.7% [-4.0,+0.7]. By single band: overs 60-70 -6.3%, 70-80 -5.8% [-11.4,-0.8], 80-90 -3.4%; unders 60-70 +2.3%, 70-80 +0.9%, 80-90 -0.5%; underdogs 60-70 -1.6%, 70-80 -0.6%, 80-90 -2.3%.
By the rule as written (interval entirely below -2%) no side is left out: the overs' upper bound is -0.4%, not below -2%. They are the clear loser though and the strategy thread's independent finding (alternate over rungs lose in every band, -6.2% at 75-85%; that is a different pool, player-prop ladders at about 950 rungs a game) points the same way, so tickets leave the overs out as a judgment call, labelled. Unders hit 3.6 points above their called chance (a game-clustered interval that includes 0); keep them as the raw material and test forward.
