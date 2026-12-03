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

## H2 pre-registration (2026-12-03 10:05 AM CST, session 617b553b, lane `ncaaf-margin-aware-endgame`; user "proceed")

Written before any 11-28 play-by-play was fetched and before any 11-28 read was graded. It gates nothing on the fleet:
#859 is out of 12-08, and a later design is the user's call. Kit `C:/tmp/t859h2` (copies; `C:/tmp/ncaaf859to` and
`C:/tmp/t859sh` are not edited). Read-only toward the fleet; ESPN's public summary endpoint only; Idle priority.

**Data.** `C:/tmp/ncaaf859to/sb3_reads_1128.jsonl`: ESPN's college scoreboard every 30 s, 11-28 11:03 AM to 7:04 PM
CST, 47 games, 16,163 reads (6,708 in Q3-Q4). Truth: each game's ESPN play-by-play (`summary?event=<id>`), fetched
now, with the 11-27 grader's corrections (the first Q2/Q4 timeout play at 1:45-2:00 is the official two-minute
timeout and is skipped; duplicate plays dropped; a game with more than 3 in a half is unusable and left out). Truth
for a Q3-Q4 read = 3 minus that team's second-half timeouts up to the read. Reads within 180 s of that team's timeout
play are `boundary` and not graded. Games still live at the 7:04 PM cut are graded on the reads taken.

**Candidates** (v = ESPN's value now; h = its value at the end of the first half):
- RAW `v` (fed today); A `None`, so the engine's 3; B1 and Bx exactly as `C:/tmp/ncaaf859to/cand_eval.py` (h from the
  last first-half read, voided when the play-by-play shows a later first-half timeout; Bx falls back to A).
- **BxR** (realistic: no play-by-play at all): h = the last read in Q1-Q2, else the first Q3 read; then B1's rule.
- **BL** (new): BxR while v > 0. Once v = 0, count the team's distinct second-half `lastPlay` texts "Timeout <team>,
  clock M:SS" seen in the reads so far (same two-minute skip in Q4), and read 3 - max(h, that count), floored at 0.

**Instrument.** P0: the kit's copy, with the new candidates added, reproduces `C:/tmp/ncaaf859to/cand_1127.out`'s
RAW / A / B0 / B1 / B0o / B1o / Bx rows exactly on the 11-27 reads. If not, nothing below is read.

**Predictions** (11-28, non-boundary graded team-reads):
- P1 the defect repeats: RAW's Q4 bias <= -0.8, and RAW reads 0 for a team with timeouts at least once.
- P2 Bx beats RAW and A on Q4 mean absolute error.
- P3 the floor still costs Bx late: Bx's Q4 <= 2:00 MAE > 0.8 (11-27: 1.22, RAW 1.00).
- P4 BL fixes the floor: at Q4 <= 2:00, BL's MAE <= 0.5, |bias| <= 0.3, and BL beats Bx there by >= 0.3.
- P5 the lastPlay stream sees the timeouts: >= 90% of second-half charged timeouts in the play-by-play show as a
  `lastPlay` in some 30-s read (also reported for every 4th read, about the fleet's 120 s, as a reading only).

**Rule.** A candidate is fit to feed a later #859 design if, on 11-28, at Q4 and at Q4 <= 2:00 its MAE is below
RAW's and A's, |bias| <= 0.3, and it reads 0 for a team with timeouts in <= 1% of its graded reads. If BL is fit, the
design input is BL (it needs per-game state kept across ticks). If no candidate is fit, a sound input needs ESPN's live
play-by-play, which is not tested here. Either way, the end game itself must then be re-scored on that input (H1's
C1-C3) before any load is asked.

## H2 results (2026-12-03 10:12 AM CST): RAW confirmed wrong; B1's arithmetic and BL both pass the rule, but the truth is weaker than assumed

Pre-registered at `578c7d4a7` (10:06 AM CST 12-03), before the 11-28 play-by-play was fetched. Kit `C:/tmp/t859h2`:
`cand_eval_h2.py` (a copy of `cand_eval.py` with BxR, BL and the P5 tally added), `pbp_1128/` (47 summaries, all
final), `h2_1128.out` / `.json`, `p0_1127.out`. Idle priority; read-only toward the fleet.

**Coverage.** 47 games read. 20 are left out by the registered rule (the play-by-play shows more than 3 timeouts in a
half). 27 are graded, 23 of them with Q3-Q4 reads before the 7:04 PM cut. B1 = Bx = BxR on 11-28: every graded game
had a first-half read.

**As registered.**
- **P0 PASS.** On the 11-27 input (`all_reads_tmp.jsonl`, the original run's), the kit reproduces all 37 lines of
  `cand_1127.out` byte for byte.
- **P1 HOLDS.** RAW's Q4 bias is -1.46. In 1,387 of 3,757 Q4 team-reads it says 0 for a team that has timeouts.
- **P2 HOLDS.** Q4 mean absolute error: Bx 0.17, A 0.43, RAW 1.46.
- **P3 FAILS.** At Q4 <= 2:00, Bx's MAE is 0.30, not above 0.8. The floor cost far less here than on 11-27's six games
  (1.22).
- **P4 FAILS on its margin.** At Q4 <= 2:00, BL's MAE is 0.07 and its bias -0.07, but it beats Bx by 0.23, not by
  0.3 or more.
- **P5 HOLDS.** 52 of 54 second-half charged timeouts in the captured window show up as a `lastPlay` in some 30-s read.
  In every 4th read (about the fleet's 120 s), only 13 of 54 do.
- **Rule.** Both B1's arithmetic (Bx/BxR: 0.17 / 0.30, bias +0.16 / +0.27, 0 zero-reads) and BL (0.02 / 0.07, bias
  -0.02 / -0.07, 0 zero-reads) are FIT. So, as written, the design input is BL.

| cand | Q4 n | Q4 MAE | Q4 bias | Q4<=2:00 n | MAE | bias | reads 0 with timeouts left (Q4) |
|---|---|---|---|---|---|---|---|
| RAW | 3,757 | 1.46 | -1.46 | 856 | 1.46 | -1.46 | 1,387 |
| A | 3,757 | 0.43 | +0.43 | 856 | 0.74 | +0.74 | 0 |
| Bx = BxR | 3,757 | 0.17 | +0.16 | 856 | 0.30 | +0.27 | 0 |
| BL | 3,757 | 0.02 | -0.02 | 856 | 0.07 | -0.07 | 0 |

**Post hoc. Not registered, and it limits what the verdict can carry.**

- **The truth over-counts.** ESPN's counter is self-consistent: 57 of 59 Q3-Q4 drops come with a same-team "Timeout"
  `lastPlay` in that read or the two before. The texts are not.
  - Of 103 distinct second-half "Timeout <team>" texts seen while that team's counter was above 0, 46 never moved it
    within 90 s, and 32 never moved it within 20 minutes (`diag_lag.out`).
  - Those uncharged texts are why 20 of 47 games read more than 3 in a half.
  - The rule does not remove all of them: in graded games, 13 of the 44 texts that could be checked were uncharged (`diag_uncharged.out`).
- **BL reads the same texts the truth is built from.** So where the truth over-counts, BL agrees with it by
  construction, and BL's lead is partly the instrument.
  - Re-graded on the 24 games with no uncharged text (17 graded; `h2_1128_cleantext.out`), BL still leads at
    Q4 <= 2:00: 0.13 vs Bx 0.47 (Bx bias +0.41, the floor's upper bound reading high).
- **All of BL's low reads come from two games** (64 at Q4 <= 2:00, 68 in Q4).
  - **KENN @ WKU (49):** ESPN re-timed one Kennesaw State timeout text from 2:05 to 2:07, and BL counted both.
  - **MICH @ OSU (19):** Ohio State's charged Q4 timeout reads "clock 02:00" in a read at 6:40. The grader skipped it
    as the official two-minute timeout, so the TRUTH is wrong there. Bx's 19 Q4 low reads are the same ones.

**What it means for a later #859 design** (#859 is out of 12-08; the user's call):
- **Replace RAW.** B1's arithmetic is exact while ESPN's counter is above 0 (t = v + 3 - h) and needs only the
  halftime value. RAW reads 1.46 timeouts low on average in Q4.
- **After the floor, BL is promising but not ready.** It needs:
  - a clock-tolerant dedupe (same team, texts within about 15 s are one timeout);
  - a guard against uncharged texts (about a third to nearly half of them never move the counter);
  - a capture at 30 s or from the summary play-by-play. At the fleet's ~120 s cadence the lastPlay stream sees about
    a quarter of the timeouts.
- **A clean ground truth is still owed** to grade any after-floor input. The play-by-play cannot be it.
- **Either input must re-score the end game on H1's C1-C3 before any load is asked.** H1 on the 11-21 hold-out had B1
  failing C3 (+0.0181, se 0.0077 vs FIX).
