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
