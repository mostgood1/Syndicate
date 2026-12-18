# In-play Suggested rows by book-price age — 2026-12-03

Lane `inplay-suggested-age` (area decision-engine), the #861 lead routed by board-memory-owner 12-02
("in-play rows Suggested on prices the market has left": 11-29 22:49Z, 99 of 203 Suggested rows in play,
36 with `book_age_seconds` > 300 s, `suspect_stale` False on all). Read-only. Betting change no.

## Hypothesis (written to the lane before the run, `81823a375`)

In-play Suggested rows whose priced book's number had not moved for over 300 s realise worse flat ROI
than those at <= 120 s, and worse than their own market EV. Falsified if ROI at ba > 300 is not below
ROI at ba <= 120, or the CIs overlap by more than half, on >= 150 graded games per band.

## Method

`scripts/inplay_suggested_age_grade.py` (this lane), run on the fleet host under nice 19,
2026-12-03 ~11:30 AM CST. Graded rows: `reports/suggested_set/suggested_set_state.json`, phase `live`,
board dates 2026-10-15..2026-12-02 (grade_suggested_set's own grader: flat 1 unit at the recorded price,
no venue fee). `ba` joined back from the opportunity_population recorder on (date, sport, k, t):
58,478 graded rows, 58,415 joined, 63 not. 95% CI: 1,000 bootstrap resamples over games.
Population caveat (the grader's own): the recorder keeps each line's FIRST Suggested sighting per board
date and phase, so this is the first in-play moment each line was Suggested, not every build.

## Result: FALSIFIED, and the sign is the other way

| ba band (all sports) | bets | games | ROI % | market EV % | ROI 95% CI |
|---|---:|---:|---:|---:|---|
| 0-30 s | 1,566 | 624 | -2.48 | +3.49 | [-8.88, +4.32] |
| 31-120 s | 15,121 | 1,898 | -4.13 | +3.47 | [-6.53, -1.91] |
| 121-300 s | 30,390 | 2,190 | -2.20 | +3.46 | [-3.88, -0.53] |
| 301-600 s | 9,144 | 1,462 | **+3.65** | +3.49 | [+1.01, +6.39] |
| 601-900 s | 2,194 | 624 | **+7.16** | +3.47 | [+2.04, +12.46] |
| all | 58,415 | 2,729 | -1.44 | +3.47 | [-2.56, -0.34] |

NBA carries the set (43,654 bets, 330 games): 31-120 s -4.23 [-6.83, -1.37], 121-300 s -3.24
[-5.19, -1.22], 301-600 s +3.98 [+0.57, +7.37], 601-900 s +6.21 [-0.08, +12.55]. NCAAB: 31-120 s
-6.44 [-10.51, -2.39], 601-900 s +17.23 [+2.07, +32.88]. NCAAF is positive in every band (+6.76 overall
[+2.65, +10.74], 376 games). Other sports are too thin to read per band.

## What it means

- A rule that drops in-play Suggested rows at book age > 300 s would remove the only in-play Suggested
  rows that won. No build. The lead's premise (an unmoved book number is a price the market has left)
  does not hold on graded outcomes: an unmoved number that the grid still SEES each pass (seen-age
  <= 300 s, which the live lane already enforces) is a real, current quote.
- The in-play Suggested set as a whole LOSES (-1.44% against a promised +3.47%), and the loss sits in
  the freshly moved prices (31-300 s). That agrees with #882's reading (in-play model over-confident;
  NBA no edge except the closing phase). It is a calibration question for the in-play fair, not a
  staleness one.
- No money effect today: the plan buyer refuses entries at or after commence on both venues
  (execution's 11-29 result, `a5f5e5451`). In-play Suggested is display (board, cheat sheets, Ask,
  paper ladder).

## Not tested / owed

- A recorded price is not a fill; a slow book's price may be unexecutable in play. Nothing here says
  the +3.65% is collectable.
- Why fresh in-play prices lose: candidate, the median-of-books fair lags a fast move, so the freshest
  mover looks +EV against a consensus that has not caught up (the 10-15 Knicks note's mirror image).
  Test: grade by `bq` and by the priced book's age relative to the consensus books' ages. Not started.

## Follow-up: why fresh in-play prices lose (lane `inplay-fresh-price-loss`, hypothesis `91ac06116`)

Same graded set and join, `--slice ev|bq|book`, 500 game resamples, run ~12:05 PM CST. Fresh = ba <= 300 s
(47,077 bets), old = ba > 300 s (11,338).

- **EV tercile** (cuts 2.83 / 4.00 % EV): fresh low -4.07 [-5.69, -2.37], mid -2.38, high -2.02
  [-4.09, +0.35]; old low +1.03 [-2.69, +4.24], mid +3.57, high +8.32 [+3.88, +13.01]. Top minus bottom:
  fresh +2.05 pp, old +7.29 pp. On old prices the recorded EV ranks the outcomes; on fresh ones it
  barely does.
- **Priced book, fresh band:** CIs below 0 at betrivers -6.11 [-11.99, -0.99], fanatics -5.49
  [-10.56, -1.20], fanduel -3.52 [-6.27, -1.03], draftkings -2.30 [-4.72, -0.04]; betmgm -1.92, bovada
  -0.18, pinnacle +1.52 and the exchanges (kalshi, polymarket, prophetx, novig) straddle 0. On old prices
  pinnacle +13.86 [+6.09, +21.47], betmgm +8.76, bovada +6.78 lead.
- **Books quoting, fresh band:** 2-3 books -3.65 [-5.60, -1.61], 4-6 -2.96, 7+ -1.37 [-3.46, +0.51].

**Verdict: PARTLY SUPPORTED.** Not falsified on either registered clause (fresh EV slope 5.2 pp below old's;
the fresh loss sits in four books with CIs below 0 and none above). The strict prediction "top EV tercile
<= bottom" did NOT hold (+2.05 pp). The lagging-consensus MECHANISM is not proven: the recorder keeps
the priced book's age but not the consensus books' ages, so the lag itself is unmeasured.

**Per-line signal named (not built):** an in-play Suggested row on a FRESHLY moved price at a US retail
book (FanDuel, DraftKings, BetRivers, Fanatics), worst with 2-3 books quoting. Changing which rows are
Suggested is a betting change (board-memory-owner's 12-02 routing note) and betting changes are frozen
after 12-08, so any rule is the user's call as a freeze exception. Money today: none (no in-play plan
entries). Several slices were read, so treat each single cell as a lead, not a result.

**Next (owed, read-only first):** record each consensus book's own age beside the priced book's on the
recorder, so the lag can be measured directly instead of inferred.

## Hypothesis 2: the consensus lag, rebuilt from the quote change log (NBA)

`scripts/inplay_consensus_lag_grade.py`, run on the fleet host under nice 19, finished ~12:20 PM CST.
43,654 graded NBA in-play Suggested rows; 37,055 joined to a consensus clock (4,534 no change-log key,
2,065 no other book with a clock <= 900 s). **Rebuild check passed:** change-log age of the priced book vs
the recorded `ba`, |diff| p50 10 s, p90 67 s (n 39,114; registered bar p50 <= 30 s).
`gap` = consensus median age - priced book age (> 60 s: the priced book moved after the others).

| NBA in-play Suggested | bets | games | ROI % | ROI 95% CI |
|---|---:|---:|---:|---|
| fresh, priced book moved after consensus (gap > 60) | 13,666 | 311 | **-4.41** | [-7.03, -2.17] |
| fresh, together (abs gap <= 60) | 13,842 | 308 | -2.12 | [-4.40, -0.15] |
| fresh, consensus moved after priced book (gap < -60) | 2,301 | 255 | -0.93 | [-5.94, +3.77] |
| fresh, consensus quiet > 300 s | 9,657 | 310 | **-6.40** | [-9.32, -3.51] |
| old, consensus moved after priced book (gap < -60) | 4,810 | 279 | **+6.00** | [+2.14, +9.70] |
| old, priced book moved after consensus (gap > 60) | 1,315 | 224 | -5.11 | [-11.09, +0.94] |

**Verdict: SUPPORTED, directionally.** The registered cells order as predicted (B-leads -4.41 below together
-2.12, both >= 100 games), though their CIs overlap. The whole table is one pattern: betting the book that
moved AHEAD of a still consensus loses (-4.4 to -6.4%); betting the book that has NOT followed a consensus
move wins (+6.0%), whatever the age band. The fair is the consensus; when the consensus lags, the "+EV" of
the book that moved first is the lag, not an edge.

**Per-line signal (not built):** an in-play row whose priced book moved more than 60 s after the other
books' median clock is not Suggested (or is shown with that reason). A Suggested change is a betting
change, frozen after 12-08: the user's call as a freeze exception. No money today (no in-play plan entries).
Not tested: other sports (NBA only here; NCAAB is the next largest).

## NCAAB replication (same script, `--sport ncaab`, ~12:45 PM CST)

6,692 rows, 5,875 joined; rebuild check |diff| p50 6 s, p90 12 s. Fresh: priced book ahead of consensus
(gap > 60 s) **-6.62% [-11.16, -2.31], 764 games**; together -2.01% [-6.26, +2.37]; consensus quiet > 300 s
-6.02% [-11.02, -0.83]; consensus moved after the priced book +5.97% [-3.21, +14.80]. Old prices: consensus
moved after the priced book **+11.14% [+3.31, +20.90]**; priced book ahead -15.98% [-30.10, -1.96]. Same
pattern as NBA, independently.

## Built default-off: draft PR https://github.com/mostgood1/Syndicate/pull/162

`SYNDICATE_SUGGESTED_CONSENSUS_LEAD_GUARD` (absent = off). Reason `priced_book_ahead_of_consensus` when
`consensus_age_seconds - book_age_seconds > 60`. Merge = betting change no; switch on = betting change yes.

## PRE-REGISTERED FORWARD TEST (written 2026-12-03 ~12:55 PM CST, before any forward data)

- **Population:** in-play Suggested rows (recorder `sg` true, phase live, NBA + NCAAB) from the first board
  date after `ca` is recorded on the fleet (the PR's merge reaching the roles) for 14 days, or to the first
  date with >= 200 graded games in each cell if later. Graded by `grade_suggested_set`'s grader.
- **Cells:** A = `ca - ba > 60` (the guard would refuse), B = `abs(ca - ba) <= 60`.
- **PASS:** A's ROI below B's, and A's ROI 95% game-bootstrap CI upper bound < 0, pooled NBA + NCAAB.
- **FAIL:** A's ROI >= B's, or A's CI includes 0 with A's point >= -1%. Anything between: HOLD, extend 14 days.
- With the switch ON, `sg` is false on A rows, so the forward cells are read from the recorder's unsuggested
  in-play records carrying reason `priced_book_ahead_of_consensus` (the reason is recorded in the board, not
  the recorder; read via the decision records) -- simpler: grade with the switch OFF, so A rows stay `sg` true.
  **Therefore the forward test runs with the switch OFF**, and the switch is a load decision AFTER it reads.

## FORWARD TEST RESULT `[2026-12-18 ~9:35 AM CST]` -- PASS

Run: `scripts/inplay_consensus_lead_forward.py` on the fleet data root (`~/syndicate-prod/data`), slates 2026-12-04..2026-12-17, graded in-play Suggested rows (switch OFF), NBA + NCAAB, 2,000 game-bootstrap resamples. Read-only; nothing on the fleet changed.

| cell | bets | games | ROI | CI95 |
|---|---|---|---|---|
| pooled A (`ca-ba` > 60, guard would refuse) | 9,767 | 573 | -7.05% | [-10.06, -3.91] |
| pooled B (`abs(ca-ba)` <= 60) | 11,638 | 558 | -0.96% | [-3.53, +1.55] |
| pooled C (book behind consensus) | 4,913 | 434 | +5.35% | [+1.70, +8.71] |
| NBA A / B | 7,887 / 10,013 | 74 | -6.48% / -1.42% | A [-10.19, -2.49] |
| NCAAB A / B | 1,880 / 1,625 | 499 / 484 | -9.43% / +1.84% | A [-13.77, -4.83] |

PASS rule met: A below B and A's CI upper bound (-3.91) < 0; both pooled cells exceed the 200-game floor. Both sports agree in sign. 1,188 graded rows had no `ca`/`ba` clock (nba 1,131, ncaab 57) and are excluded. The switch-on (`SYNDICATE_SUGGESTED_CONSENSUS_LEAD_GUARD`) is a betting change: window + Amyn's LOAD YES only. Betting change: no.

