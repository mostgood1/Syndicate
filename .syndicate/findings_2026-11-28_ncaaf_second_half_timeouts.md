# Findings 2026-11-28: second-half timeouts for the NCAAF end game (todo #859, item I of the 12-08 batch)

Lane `ncaaf-second-half-timeouts`, session 309b272a. It follows session 91b0c989's request, which relays the user's
"Fix it first". The hypothesis was pre-registered in the lane block before any candidate arm ran (main `4cbcac0f0`,
pushed 10:14:31 AM CST), and amendment 1 followed (main `575d4503d`, 10:20 AM CST). Kit: `C:/tmp/t859sh`.
Read-only toward the fleet. Every job ran at Idle priority. Times are CST.

## The defect, restated

- ESPN's college counter `situation.homeTimeouts` / `awayTimeouts` does not reset at halftime. It reads 3 minus
  every regulation timeout used, floored at 0 (`findings_2026-11-27_ncaaf_live_timeouts_reading.md`).
- `ncaaf/live_resim.py` feeds it to smartsim2's `initial_timeouts_*` in every period.
- The engine reads those as the CURRENT half's timeouts. It resets them to 3 itself at the half.
- So the feed is right in Q1-Q2 and too low after halftime.

## The 11-21 hold-out's CFBD timeouts: PER HALF, but noisy

- **Per half.** At each team's first Q3 play, CFBD's value is 3 in 1,367 of 1,370 team-halves, including 1,238
  team-halves whose first half had a timeout play (`cfbd_reset_check.py`). So the MET verdict was not taken on
  ESPN's carry-over.
- **Noisy.** CFBD's field drops on every play typed "Timeout", including the NCAA two-minute timeout and
  uncharged stoppages. It goes NEGATIVE in 308 of 1,096 hold-out first halves, down to -7 (`cfbd_h_check.py`).
- **The fix used here.** A CHARGED count rebuilt from the same plays (`build_fixed.py`): the two-minute timeout
  skipped, duplicates within 5 s dropped.
- **Clean games.** 166 of 548 games still have a team-half with more than 3 charged; 382 games are CLEAN.
- **On the clean games, CFBD's Q4 value equals the charged count** on 2,961 of 3,054 team-states.
- **The MET verdict holds on the corrected input.** Against h_pair on the 382 clean games, h_eg fed the charged
  count (FIX) passes all three gates:
  - C1 -0.0095 (se 0.0048)
  - C2 +0.0070 (se 0.0097)
  - C3 -0.1188 (se 0.0291)

  CFBD's own input reads the same: -0.0094 / +0.0067 / -0.1125.

## Candidates

Notation: v = ESPN's value now; h = the value at the end of the first half; t = true timeouts left this half.
ESPN's counter is rebuilt from the charged count as v = max(0, t - (3 - h)).

| candidate | Q3-Q4 value | input error on the clean Q4 states, mean absolute (Q4 3:00) |
|---|---|---|
| RAW (today) | v | 1.510 (1.391); 1,114 read 0 for a team with timeouts |
| A | None, so the engine's 3 | 0.477 (0.791); never low |
| B1 (halftime-anchored) | v > 0: v + 3 - h; v = 0: 3 - h | 0.174 (0.293); never low, and wrong only once the counter floors |

End-of-first-half charged values on the clean games are 0 / 1 / 2 / 3 for 181 / 259 / 226 / 98 teams. Floors are
common: 181 teams leave the first half with none.

## H1: the queued end game (h_eg) fed each candidate, 382 clean games, #835-calibrated, paired against FIX

Instrument: re-run with CFBD's input, the harness reproduces the 11-21 h_eg rows on 382 of 382 games.

| candidate - FIX | C1 overall Q4 15:00-6:00 | C2 17+ | C3 one-score Q4 3:00 |
|---|---|---|---|
| RAW | +0.0082 (0.0033) | +0.0091 (0.0062) | **+0.0389 (0.0182)** |
| A | -0.0014 (0.0026) | -0.0021 (0.0054) | **+0.0334 (0.0167)** |
| B1 | +0.0004 (0.0014) | +0.0002 (0.0026) | **+0.0181 (0.0077)** |
| CFBD (11-21 input) | -0.0000 (0.0003) | +0.0001 (0.0005) | +0.0040 (0.0054) |

The candidates against each other:

| | C1 | C2 | C3 |
|---|---|---|---|
| A - B1 | -0.0024 (0.0019) | -0.0035 (0.0039) | +0.0127 (0.0144) |
| RAW - B1 | +0.0091 (0.0035) | +0.0077 (0.0067) | +0.0375 (0.0189) |

**Verdict: H1 is FALSIFIED in part.**
- RAW's clause held.
- B1's clause FAILED at C3: +0.0181 against an SE of 0.0077.
- A also beats B1 at C1 by more than 1 SE.
- A is outside 1 SE at C3.

By the pre-registered rule, neither B1 nor A is built. For these candidates the verdict is "the fix cannot be made
sound by 12-05", and nothing is pushed: the user's yes ("Loan, push on pass") was conditional on the rule picking a
design.

## NOT GATED (said in advance as an added reading): item I's own load gates, clean games, against h_pair

| arm | C1 | C2 | C3 | R1, one-score last-2:00 points (real 3.09 [2.47, 3.73]) |
|---|---|---|---|---|
| FIX | -0.0095 PASS | +0.0070 (se 0.0097) PASS | -0.1188 PASS | 3.45 inside |
| B1 | -0.0089 PASS | +0.0071 (se 0.0092) PASS | -0.1088 PASS | 3.51 inside |
| A | -0.0095 PASS | +0.0057 (se 0.0089) PASS | -0.0925 PASS | 3.63 inside |
| **RAW (item I as built)** | **+0.0122 (se 0.0061) FAIL** | **+0.0286 (se 0.0137) FAIL** | -0.0655 PASS | 2.51 inside |
| h_pair | | | | 2.35 OUTSIDE |

**Item I as built FAILS its own condition 2 once its input is ESPN's real feed.** It must not load unfixed. With
B1 or A it passes all three gates, which is post hoc against the rule above. That choice is the user's.

## What the engine expects in overtime (#855)

- `live_resim.py` refuses period 5+ (`overtime_not_modelled`, `MAX_RESUMABLE_PERIOD = 4`), so no live overtime
  state reaches the engine. No change there.
- In a re-sim from regulation, #855's `_college_overtime` gives every overtime drive a full quarter clock. So the
  end-of-half clock, and with it timeouts, never act in overtime.
- ESPN's overtime values: no overtime read yet; 0 of 4,492 reads on 11-28 by 1:37 PM CST.

## Not done yet

- H2, the live 11-28 reads graded against tonight's play-by-play. It is owed after the finals.
- An "anything better in the feed" candidate: B1, plus ESPN's play-by-play count once the counter floors. It is
  not built or tested.
