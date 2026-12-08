# College live half lines, RE-GRADE on nights 11-13 .. 12-06 — PRE-REGISTRATION (todo #763 + #736)

Written 2026-11-16 ~6:30 PM CST, before any outcome in the window below is read. User, 2026-11-16: "do the NCAAB
segment re-grade too", after the NFL (#752), NCAAF (#805) and NBA (#818) segment grades were registered. Run date:
**Tuesday 2026-12-08, 1:00 PM CST**, by a scheduled task.

## What is being re-graded

The registered grade of lane `college-segment-grade` (`.syndicate/findings_2026-11-13_college_segment_grade.md`,
registered `50d20adcd`, grader `scripts/college_segment_grade.py`, blob **`dbcdcce69a22`**).
- **What it scores:** every OPINED row of the live segment expert (`live_segment/1`) on NCAAB h1/h2 x totals/spreads:
  the engine's live probability beside the books' de-vigged median at the same instant, by the newest book quote's
  age.
- **Its rule:** eight primary tests, (h1, h2) x (totals, spreads) x quote age <= 30 s and <= 120 s. A test PASSES
  with >= 30 games AND the family-wise (Bonferroni over 8) interval's upper bound below 0.
- **Its result** on 162 games, nights 11-09 .. 11-12: all eight `no_edge`, so `#763`'s college live segment pricing
  stays OFF. At <= 120 s the engine sits within ~0.01 Brier of the books (95% half-widths 0.008-0.014). Against
  quotes 5-15 min old it wins big, the game having outrun the quote (#780's pattern on halves).
- **Why re-grade:** four nights cannot rule out an edge smaller than ~0.01 Brier. 24 more nights, at roughly
  40-50 graded games a night, should shrink the half-widths by more than half.

## Population

Exactly the registered grade's, with one change: **`PREREG["dates"]` = every ESPN NCAAB scoreboard date 2026-11-13
.. 2026-12-06 (24 dates).**
- The span is therefore 11-12 .. 12-07: one enumeration over every evidence file and quote shard in it.
- Everything else in `PREREG` is unchanged: expert version, segments, markets, ceilings, age buckets, min_games 30,
  alpha 0.05, n_tests 8, 20,000 bootstrap draws, **seed 763**, edge_pp 0.05.
- Read 2026-11-17 00:3xZ (fleet, read-only, no score):
  - `live_evidence/ncaab/` holds 11-09 .. 11-16 (4-8 MB a night, 39 MB in all). `artifact_retention` has no rule
    for it.
  - Scoreboards are present for 11-08 .. 11-16.
  - The fleet checkout (`69bd95177`) carries the registered grader blob.

**Conditions:**
- **(a) Every date's evidence file and scoreboard exists at run time.** A missing date is excluded BY NAME and
  reported. It is never back-filled from a mirror.
- **(b) Same estimator over the window.**
  - `#816`'s college total calibration loaded 2026-11-17 00:04:20Z, mid-window. It is scoped to college FULL-GAME
    totals; at run time, `tests/test_college_total_calibration.py::test_only_college_full_game_totals_are_calibrated`
    must pass on the run's checkout.
  - List every fleet load in the window (`.syndicate/deploys.md`) whose commits touch:
    - `syndicate/features/shared/engine_experts.py` (`live_segment_expert` / `live_segment_opinions`);
    - the segment path of `syndicate/features/shared/live_gameline_join.py`;
    - `syndicate/features/college_basketball/total_prob_calibration.py`;
    - the college live re-sim's segment blocks.
  - **If the scope test fails, or such a load changes the segment p,** the window is split at that load time.
    - The eight tests run on each part.
    - The verdict of record is the LATER part (the code that would be switched on), provided every primary cell has
      >= 30 games. If not, the later part reads `insufficient` and the earlier part is reported as descriptive.
- **(c) The college segment pricing switch** (`SYNDICATE_COLLEGE_LIVE_SEGMENT_PRICING`) is irrelevant to the expert,
  which opines either way. Record its fleet state for context only.

## Method — the registered grader, unchanged

Run the blob `dbcdcce69a22` through this wrapper, and nothing else. It mutates `PREREG` in place, so `grade()`'s
default argument sees the same dict:

```python
import sys
sys.path.insert(0, sys.argv[1])
import scripts.college_segment_grade as g
assert g.PREREG["seed"] == 763 and g.PREREG["n_tests"] == 8
g.PREREG["id"] = "college_segment_grade/2"
g.PREREG["registered"] = "2026-11-16, todo #763 re-grade, before any outcome was read"
g.PREREG["dates"] = tuple(f"2026-11-{d:02d}" for d in range(13, 31)) + tuple(f"2026-12-{d:02d}" for d in range(1, 7))
raise SystemExit(g.main(sys.argv[2:]))
```

- **Where:** on the fleet, read-only, at nice 19, under refresh-worker's environment, as the original ran.
  - Execute `python3 <wrapper> <checkout> --count-only` first, then `--grade --json <out>`, ONCE.
  - `<checkout>` = the fleet's `~/Syndicate` if its `scripts/college_segment_grade.py` is blob `dbcdcce69a22`.
    Otherwise use a checkout holding that blob.
  - The environment is read from refresh-worker's `/proc/<pid>/environ`, never printed.
- **Count-only first** (no score is read); record its tables. Then the grade.

## Gates

**The eight registered tests, unchanged:** the verdict of record.
- No test passes: `#763` stays off, now on this sample.
- A test passes: its smallest passing ceiling is a candidate quote-age ceiling for `#763`. A candidate, not a switch.

**Beside it, never a decision:**
- The registered by-age buckets and claimed-vs-realised edges.
- **A pool of nights 11-09 .. 12-06** (the original 162 games plus these): descriptive only, run by the same wrapper
  with `dates` 11-09 .. 12-06.

## Predictions, registered now

| # | prediction |
|---|---|
| P1 | No primary test passes. |
| P2 | Every <= 120 s cell's 95% half-width is below 0.008. |
| P3 | In every pair, d in the 300-900 s bucket is below d in the 0-30 s bucket, with the 300-900 s interval below 0. |
| P4 | At <= 120 s the realised edge on rows the engine and books differ by >= 5 pp is below half the claimed edge in every pair. |
| P5 | More than 70% of opined rows sit on quotes older than 120 s. |

**Falsification of the 11-13 verdict:** any primary test PASSES.

## What the result is allowed to change

- **Nothing is changed by the run itself.** It writes results here, plus the todo, the log and a deploys.md READING.
- **If a test passes,** turning college live segment pricing on at that ceiling (`SYNDICATE_COLLEGE_LIVE_SEGMENT_PRICING`
  plus a ceiling) is the user's call, with the numbers. That is a fleet env change: the #763 owner's recipe, never
  done by the run.
- **Out of scope:** WNCAAB (no segment quotes), full-game lines (#816 owns college totals), and pregame halves.

## Data

Read in place on the fleet (`~/syndicate-prod/data`: `live_evidence/ncaab/`, `ncaab_source/tracking/book_quotes/`
shards via the grader's own reader, `ncaab_source/data/scoreboard/`). Nothing is written to the fleet. The output
JSON goes to `/mnt/c/tmp/ncaab_seg_regrade/` (a new directory).

## RESULTS `[2026-12-08 1:11 PM CST]` -- the hypothesis HOLDS on 1,105 games: no primary test passes, so `#763` stays off

Scheduled task `ncaab-segment-regrade-763`, lane `ncaab-segment-regrade-763`, session 2bef2e05. Read-only on the
fleet; nothing was written to the fleet, nothing was loaded or set. Output: `C:\tmp\ncaab_seg_regrade\`
(`count_only.txt`, `grade.txt`, `result.json`, `pooled.txt`, `pooled.json`, the wrapper `regrade.py` and its pool copy
`pooled.py`, which differs in the `dates` line only).

### Conditions, read before any score

- **Checkout:** the fleet's `~/Syndicate` at `6d73b7cc2efc`, clean; `scripts/college_segment_grade.py` is blob
  `dbcdcce69a22` (`git ls-tree HEAD` and `git hash-object` of the working file agree).
- **(a) Data:** every date 11-13 .. 12-06 has its `live_evidence/ncaab/<date>.jsonl` (1.3-11.4 MB) and its
  `ncaab_source/data/scoreboard/scoreboard_<date>.json`, and so do the span days 11-12 and 12-07. **No date was
  excluded**: the wrapper's date tuple is the registered one, unchanged. (The pool's 11-09 .. 11-12 are present too.)
- **(b) Same estimator:**
  - `tests/test_college_total_calibration.py -k test_only_college_full_game_totals_are_calibrated` on the fleet checkout,
    at nice 19, no bytecode or cache written: **4 passed**, 45 deselected.
  - The grader computes p at grade time with the checkout's `engine_experts.live_segment_opinions`. So the expert's
    own code is the same for every night. Only a change to what the evidence rows CARRY (the college re-sim's segment
    blocks) could split the window.
  - Commits on the fleet HEAD since 11-12 touching the four registered paths: 33. Every college-total or join commit
    among them is scoped to FULL-GAME segments by its own code (`_FULL_GAME_SEGMENTS` / `FULL_GAME_SEGMENTS` gates in
    `69588d3b3`, `d7c183d8d`, `3dbe53df0`, `75ff08ce2`, `923869cf3`; `36a9f5501` / `d78a448c4` name no segment).
  - The one commit that writes the re-sim's segment blocks, `75d36a3b3` (totals-only lanes mark every segment
    unanchored for a game with no margin anchor), is default-off behind `SYNDICATE_COLLEGE_LIVE_TOTALS_WITHOUT_ANCHOR`.
    It reached the fleet in the 2026-12-07 13:04Z (7:04 AM CST) ff, after the last game in the span had finished.
    Refresh-worker's environment carries that key (presence 1; its value was not read). Even on, it could not touch
    a row in the window.
  - **No split.** The window is graded whole, as registered.
- **(c) Switch:** `SYNDICATE_COLLEGE_LIVE_SEGMENT_PRICING` is present in **0** of the 4 role processes read (web x3,
  refresh-worker), in 0 lines of `local_production.env`, and in no `fleet_env/*.json` or the role spec. It is absent,
  i.e. off.

### The run

- **Attempt 1 (1:06-1:07 PM CST) aborted before any score.** My launcher ran `readlink /proc/<pid>/exe`, which
  resolves past refresh-worker's venv to the base `/usr/bin/python3.11`, so `numpy` was missing. `grade()` died at
  its first `import numpy`, in `cluster_bootstrap` of the first cell. No d, interval or verdict was computed or
  printed; the log holds only the counts and the traceback (`attempt1_grade.*`). The fix was the launcher's
  interpreter (refresh-worker's own argv[0], `~/.venvs/syndicate/bin/python`), nothing in the wrapper, grader, data
  or seed.
- **The grade (1:09-1:11 PM CST), once**, at nice 19, under refresh-worker's environment (328 keys, none printed).
- **Population:** 1,230 games quoted, 1,105 matched to a final scoreboard game (125 unmatched, 0 ambiguous, 0 by alias).
  436,975 opined rows -> 416,633 graded (1,440 duplicates, 17,729 outside a final window game, 291 orientation
  unresolved, 882 pushes dropped). Count-only's kept 417,515 = 416,633 + 882.

### The eight registered tests, beside the 11-13 grade

d = engine Brier minus books Brier; negative means the engine was better. FW = family-wise (Bonferroni over 8,
level 0.99375). A test passes with >= 30 games and FW upper < 0.

| half | market | age | games (11-13) | d now | 95% now | FW now | half-width now | d 11-13 | 95% 11-13 | status |
|---|---|---|---|---|---|---|---|---|---|---|
| first | totals | <= 30 s | 636 (110) | +0.0109 | +0.0035..+0.0186 | +0.0004..+0.0216 | 0.0075 | +0.0108 | -0.0100..+0.0332 | no_edge |
| first | totals | <= 120 s | 1,057 (157) | +0.0054 | +0.0010..+0.0100 | -0.0007..+0.0119 | 0.0045 | +0.0074 | -0.0055..+0.0207 | no_edge |
| first | spreads | <= 30 s | 632 (107) | +0.0040 | -0.0017..+0.0097 | -0.0039..+0.0119 | 0.0057 | +0.0024 | -0.0115..+0.0169 | no_edge |
| first | spreads | <= 120 s | 1,055 (157) | -0.0020 | -0.0049..+0.0009 | -0.0060..+0.0020 | 0.0029 | -0.0016 | -0.0094..+0.0062 | no_edge |
| second | totals | <= 30 s | 654 (99) | +0.0095 | +0.0004..+0.0187 | -0.0031..+0.0223 | 0.0091 | -0.0113 | -0.0279..+0.0065 | no_edge |
| second | totals | <= 120 s | 1,045 (155) | +0.0079 | +0.0028..+0.0129 | +0.0009..+0.0147 | 0.0051 | +0.0073 | -0.0066..+0.0218 | no_edge |
| second | spreads | <= 30 s | 607 (94) | +0.0080 | +0.0000..+0.0160 | -0.0032..+0.0192 | 0.0080 | -0.0011 | -0.0174..+0.0155 | no_edge |
| second | spreads | <= 120 s | 1,045 (155) | +0.0055 | +0.0007..+0.0104 | -0.0013..+0.0122 | 0.0048 | +0.0051 | -0.0061..+0.0163 | no_edge |

Rows now (11-13): 1,612 (235); 18,725 (2,880); 1,478 (201); 16,065 (2,513); 1,467 (191); 17,161 (2,885); 1,211 (174);
14,639 (2,477). Brier engine / books now: 0.2600/0.2490; 0.2536/0.2481; 0.2543/0.2503; 0.2475/0.2495; 0.2593/0.2498;
0.2575/0.2497; 0.2575/0.2496; 0.2552/0.2497.

**Verdict of record (`VERDICT`): hypothesis HOLDS, passing [], insufficient [].** Against books 2 minutes old or
younger, the engine is WORSE on seven of eight cells. In two (first-half totals <= 30 s, second-half totals <= 120 s)
it is worse beyond the family-wise interval, and in six beyond the nominal 95%. The one cell where it is better,
first-half spreads <= 120 s (d -0.0020), has a FW interval spanning 0 (-0.0060..+0.0020). With half-widths now
0.003-0.005 at <= 120 s, an engine edge against fresh books larger than about 0.003-0.005 Brier is ruled out.

### Beside it (not decisions)

**By disjoint quote age**, d (95%):

| half / market | 0-30 s | 30-120 s | 120-300 s | 300-900 s |
|---|---|---|---|---|
| first / totals | +0.0095 (+0.002..+0.017) | +0.0054 (+0.001..+0.010) | **-0.0168 (-0.021..-0.013)** | **-0.0669 (-0.072..-0.062)** |
| first / spreads | +0.0038 (-0.002..+0.010) | -0.0026 (-0.005..+0.000) | **-0.0224 (-0.026..-0.019)** | **-0.0681 (-0.073..-0.063)** |
| second / totals | +0.0105 (+0.001..+0.020) | +0.0076 (+0.003..+0.013) | -0.0031 (-0.008..+0.002) | **-0.0310 (-0.036..-0.026)** |
| second / spreads | +0.0067 (-0.001..+0.015) | +0.0055 (+0.001..+0.010) | -0.0021 (-0.007..+0.002) | **-0.0297 (-0.034..-0.025)** |

Rows by bucket: first/totals 1,473 / 17,054 / 31,365 / 58,474; first/spreads 1,356 / 14,536 / 27,121 / 51,638;
second/totals 1,342 / 15,619 / 32,036 / 68,533; second/spreads 1,120 / 13,348 / 26,171 / 55,447.

**Claimed vs realised edge** where engine and books differ by >= 5 pp, betting the engine's side at the books' fair:

| half / market | <= 120 s: rows, claimed, realised (95%) | 11-13 <= 120 s | all ages: rows, claimed, realised (95%) |
|---|---|---|---|
| first / totals | 12,569, 13.04 pp, 4.34 pp (+2.27..+6.43) | 13.7 / 3.6 | 88,518, 20.68 pp, 18.83 pp (+17.67..+19.96) |
| first / spreads | 9,107, 11.25 pp, 6.68 pp (+4.78..+8.57) | 11.5 / 5.3 | 75,538, 20.84 pp, 20.19 pp (+19.17..+21.19) |
| second / totals | 11,536, 13.09 pp, 2.73 pp (+0.27..+5.21) | 13.3 / 3.9 | 88,990, 17.79 pp, 12.51 pp (+10.92..+14.05) |
| second / spreads | 9,640, 11.60 pp, 2.35 pp (-0.46..+5.17) | 11.1 / 2.2 | 70,836, 17.08 pp, 11.50 pp (+9.75..+13.26) |

Read with care: the realised edge on big-gap rows is positive at <= 120 s in three pairs while the cell's Brier is
worse. These are the rows where the engine disagrees most; the Brier test scores every row. Both are the
registered secondaries, not decisions.

### Pool, nights 11-09 .. 12-06 (DESCRIPTIVE ONLY, never a decision)

Same wrapper with `dates` 11-09 .. 12-06 (28 dates; `pooled.py`, 1:11-1:14 PM CST, same launcher and environment).
1,238 games matched, 484,618 rows graded (964 pushes dropped). The span's lead-in day 11-08 has no evidence file, the
same as the 11-13 grade's own span. Its `VERDICT` is HOLDS too, passing [] (it is descriptive, so that verdict decides
nothing).

| half | market | age | games | rows | d | 95% | FW | status |
|---|---|---|---|---|---|---|---|---|
| first | totals | <= 30 s | 746 | 1,847 | +0.0109 | +0.0038..+0.0181 | +0.0009..+0.0210 | no_edge |
| first | totals | <= 120 s | 1,214 | 21,605 | +0.0057 | +0.0014..+0.0101 | -0.0001..+0.0118 | no_edge |
| first | spreads | <= 30 s | 739 | 1,679 | +0.0038 | -0.0014..+0.0090 | -0.0035..+0.0113 | no_edge |
| first | spreads | <= 120 s | 1,212 | 18,578 | -0.0020 | -0.0047..+0.0008 | -0.0057..+0.0018 | no_edge |
| second | totals | <= 30 s | 753 | 1,658 | +0.0071 | -0.0011..+0.0156 | -0.0042..+0.0191 | no_edge |
| second | totals | <= 120 s | 1,200 | 20,046 | +0.0078 | +0.0030..+0.0126 | +0.0013..+0.0144 | no_edge |
| second | spreads | <= 30 s | 701 | 1,385 | +0.0068 | -0.0005..+0.0140 | -0.0035..+0.0169 | no_edge |
| second | spreads | <= 120 s | 1,200 | 17,116 | +0.0055 | +0.0011..+0.0099 | -0.0008..+0.0117 | no_edge |

300-900 s bucket in the pool: -0.0659, -0.0684, -0.0314, -0.0291 (every interval below 0). The pool reads like the
registered window, since 84% of its games are the window's.

### Predictions

| # | prediction | result | reading |
|---|---|---|---|
| P1 | No primary test passes. | **HELD** | passing [] |
| P2 | Every <= 120 s cell's 95% half-width is below 0.008. | **HELD** | 0.0045, 0.0029, 0.0051, 0.0048 |
| P3 | In every pair, d(300-900 s) < d(0-30 s), with the 300-900 s interval below 0. | **HELD** | -0.067 < +0.009; -0.068 < +0.004; -0.031 < +0.011; -0.030 < +0.007; all four 300-900 s uppers <= -0.025 |
| P4 | At <= 120 s the realised edge on >= 5 pp rows is below half the claimed edge in every pair. | **FAILED** | first/spreads realised 6.68 pp vs half-claimed 5.63 pp. The other three held: 4.34 < 6.52, 2.73 < 6.55, 2.35 < 5.80 |
| P4 detail | | | the failing pair's realised edge sits beside a Brier d of -0.0020 (FW -0.0060..+0.0020): the same cell, no pass |
| P5 | More than 70% of opined rows sit on quotes older than 120 s. | **HELD** | 350,785 of 416,633 graded rows (84.2%) |

**Falsification of the 11-13 verdict** (any primary test passes): **not met.** The 11-13 verdict stands, now on
1,105 games and 24 nights.

### What it says

1. **No edge against fresh books, now with the power to see a small one.** The half-widths shrank from 0.008-0.014 to
   0.003-0.005 at <= 120 s. On totals the engine is measurably WORSE than fresh books in both halves (d +0.005 to
   +0.011). On spreads it is level in the first half and slightly worse in the second.
2. **The advantage is still the quote's age.** Against quotes 5-15 minutes old the engine wins by 0.030-0.068 Brier
   in every pair. In the first half it already wins at 2-5 minutes (-0.017, -0.022). That is what a quote the game
   has outrun looks like, not model skill. Whether any venue would fill at a price that stale is still not in this
   data.
3. **84% of opinion rows sit on quotes older than 120 s**, the same share as 11-13. Fresher segment capture remains
   the precondition `#763` names; even where the quotes were fresh there was no edge.
4. **The only reading that leans the other way** is first-half spreads: a big-gap realised edge of 6.7 pp (P4 failed
   there) with a cell d of -0.002 inside its FW interval. That is one secondary reading out of eight, not a ceiling.

**What this changes:** nothing. `#763`'s college live segment pricing stays off. No ceiling is a candidate, and
there is no decision owed.
