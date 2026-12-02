# PRE-REGISTRATION: NCAAB live totals, fresh quote, |edge| >= 20 pp (todo #780)

Registered 2026-11-13 by lane `ncaab-live-edge20-prereg`, session 8062940b. The registration time is when the commit
that adds this file reached `origin/main`. Nothing in the registered window existed at that time: the clock read
14:38Z, and `PREREG_780=count` found 0 priced NCAAB totals states on dates >= 11-13.

**Do not edit the rule below after that commit.** A changed rule is a new registration with a new name.

## Hypothesis

- **H1:** the rule below wins more than the -110 break-even, 0.5238, on games it has not been tuned on.
- **Origin:** `.syndicate/findings_2026-11-10_live_totals_grade.md`, result 1. The cell hit 0.590 +- 0.083 over 134
  games (ledger dates 11-02..11-09).
  - It was the best of about 12 cells read, so it is a hypothesis, not a result.
  - The same cell read 0.484 in NBA (31 games) and 0.520 in NCAAF (196). Those are not registered.

## The rule

Code: `scripts/live_totals_grade.py`, `PREREG_780`, with the constants `PREREG_*`.

- **Population:**
  - Source: the fleet's `ncaab_source/data/live_gameline_ledger/live_gameline_ledger_*.jsonl`.
  - Rows: `market` totals, `segment` full, `priceable` true, with model P(over), market fair P(over) and line present.
  - Ledger `date` >= **2026-11-13**.
- **State:** `(event_id, live_state_as_of or recorded_at, line)`. The first ledger row is kept.
- **Grading against finals:** each game is matched to its ESPN final with the script's own `finals()` / `match()`.
  - A game with no match is dropped and counted.
  - A push (final == line) is dropped.
  - A state whose score already exceeds the final is dropped.
- **Side and edge:** the side is over when model P(over) > market fair P(over), otherwise under. The edge is
  |model - fair| x 100, in pp.
- **Bet:** each game's FIRST state, in `live_state_as_of` order (UTC), with edge >= **20** pp and `quote_age_seconds`
  <= **30**.
- **Sample:** the first **200** such games, in time order.

## Decision

- **hit** = the share of the 200 bets that win.
- **PASS:** the one-sided 95% lower bound, hit - 1.645 x sqrt(hit(1-hit)/200), is above 0.5238. That needs hit >= 0.5813.
- **KILL:** hit <= 0.5238.
- **INCONCLUSIVE** otherwise. The test then extends ONCE to the first 400 games under the same tests, and
  INCONCLUSIVE at 400 counts as KILL.
- **Deadline 2026-12-15.** If fewer than 200 games qualify by then, grade on what exists, provided it is >= 100.
  Otherwise the registration expires with no verdict.
- **What a verdict licenses:**
  - PASS licenses only the next step: a paper track of this rule at real taken prices. It does not license stakes.
  - KILL closes the cell.
- **Reported alongside, not deciding:** realised edge against the market fair, the model's claim, ROI at -110, and the
  over / under split.
- **Power at n = 200** (normal approximation):

  | true hit | P(PASS) | P(KILL) |
  |---|---|---|
  | 0.524, no edge | 0.052 | 0.498 |
  | 0.55 | 0.187 | 0.228 |
  | 0.59, the discovery rate | 0.599 | 0.029 |

- **For scale:** the discovery sample itself reads INCONCLUSIVE under this test: 0.590, lower bound 0.520 at n = 134.
  This was the code check below.

## What was seen before registering

- **The discovery sample,** 11-02..11-09.
- **A peek at 11-10..11-12.** A default-mode run of `live_totals_grade.py`, before 14:38Z 11-13, printed this cell over
  ledger dates 11-02..11-12: 151 games, hit 0.596.
  - So about 17 games from 11-10..11-12 were seen in aggregate.
  - That is why the window starts at 11-13 rather than 11-10.
- **The guard against a repeat.** The script's default mode now holds out NCAAB rows on dates >= 11-13, and prints how
  many it held out. `PREREG_780_INCLUDE=1` reads them, but only after the registered grade has run.

## Code check (seen data only)

`PREREG_780=grade PREREG_DATE_FROM=2026-11-02 PREREG_DATE_TO=2026-11-09` reproduces the published cell exactly:

- 134 games, hit 0.590, market fair 0.525, model claimed 0.793.
- Realised edge +0.064 +- 0.080. Over 43 / under 91.

On the registered window:

- `PREREG_780=count` prints counts only.
- `PREREG_780=grade` refuses below 200, outside the deadline rule.

## Reads allowed before the grade

- **`PREREG_780=count`:** game counts per ledger date. No outcomes.
- **The `#780` Brier re-grade** (`scripts/live_gameline_age_grade.py`, owed from 11-17). It reads a superset at state
  level (every edge, by quote age), and it does not print this cell, so it is allowed. Do not add an |edge| >= 20
  split to it for these dates.

## Changes since the discovery window

The test is of the rule as the fleet serves it, not of a frozen model. Known changes:

- **`#768`, the NCAAB live total bias fix,** loaded 05:13Z 11-09. Most of the discovery sample predates it: the model
  ran ~2 points low, and the cell leaned under, 91 / 43. Expect the side mix to shift.
- **The 120 s quote ceiling,** 18:11Z 11-11. It does not touch rows with quotes <= 30 s.
- **Price-on-pull (`#786`),** 20:45Z 11-11. It produces more fresh-quote rows.
- **`#774` / `#792`, midnight carryover,** which adds post-midnight states for late games.
- **`#795`, college team names,** 22:03Z 11-12. It anchors more games.
- **Any NCAAB live-engine change that loads before the grade**, e.g. `#780` candidate fix 2, a spread-width fit. It
  changes which edges this rule selects. Record it here, with its load time, before grading.
- **Loaded 17:55:57Z 11-13 (refresh-worker, `89e2d2a0c`), before the window's first NCAAB ledger row** (at 17:56:38Z the
  newest NCAAB ledger file on the fleet was 11-12's):
  - `#780` candidate fix 2, the totals probability scale. NCAAB's k is 1, so NCAAB probabilities, edges and the
    precision gate are unchanged. Ledger rows become v7 and carry `prob_scale` 1.0.
  - `#790` (`019b5d15d` + `b681f2891`): the in-play overlay no longer starves the book-grid tick, and a sport whose
    build took >= 45 s is built every other tick. That changes how often NCAAB lines are re-priced, so it can change
    `quote_age_seconds` on NCAAB rows. It does not change any probability.
- **Loaded 19:53:10Z 11-13 (refresh-worker, `754d5f3e4`):** `#790`'s NBA grid season-phase fix (`3422cb018`). It
  touches no NCAAB probability.
- **Loaded 20:18:40Z 11-13 (refresh-worker, `273a4a599`):** `#780` fix 2b, the SPREADS probability scale. NCAAB
  spreads are tempered at k 1.34. NCAAB TOTALS are untouched, both probability and gate, so the cell's selection and
  its outcome are unchanged.

## Amendments

Both were made 2026-11-13, before any game in the window existed. `PREREG_780=count` read 0 states after each.

1. **The registered grade reads the engine's own probability.**
   - It reads `model_home_win_prob_unscaled` whenever the join tempered P(over); ledger v7, todo `#780` candidate
     fix 2, lane `live-totals-prob-scale`. Otherwise it reads `model_home_win_prob`.
   - The cell was found on untempered probabilities, so a later scale must not change which games it selects.
   - NCAAB's scale is 1, so today this changes nothing.
   - One residual effect: if NCAAB is ever scaled, the precision gate judges the tempered edge. That would move a few
     rows between `priceable` true and false. If that happens before the grade, record it here.
2. **Finals are re-fetched until a date is over.**
   - The grade's `finals()` trusted an ESPN scoreboard cached at any time. A file cached before that date's games
     ended dropped every one of them as unmatched.
   - Measured: the 11-10 / 11-11 NCAAB files, cached 11-10 ~17:00 CST, unmatched 16,631 states of the width fit.
     The 11-13 file had been cached that morning, before its games, so the registered grade would have lost all of
     11-13.
   - Now a cached scoreboard is reused only once it was written after noon UTC on the following day
     (`final_cutoff`). This is a bug fix, not a rule change.
3. **The registered grade reads the engine's number before the #816 calibration too** (2026-11-29, 5:10 PM CST,
   session 4015c490 for lane `college-basketball-owner`, the user's "procceed with your recos").
   - The #816 college totals calibration (todo `#816`, loaded from the 11-16/17 slates) moves the served P(over) after
     the k scale and records the number before it as `model_home_win_prob_uncalibrated`. Amendment 1 read only
     `_unscaled`, so the cell had selected on the CALIBRATED number since then: 110 games 11-16..11-28, against 499
     on the engine's number (todo `#780` lead (1)).
   - Now: `_unscaled`, else `_uncalibrated`, else `model_home_win_prob`. This is amendment 1's own stated intent ("a
     later scale must not change which games it selects"), not a new rule. Test: `tests/test_prereg_780_engine_number.py`.
   - Made before any outcome in the window was read; only counts had been printed. `PREREG_780=count` after it
     (5:06 PM CST 11-29): 549 games; per date 11-13 37, 11-14 22, 11-15 28, 11-16 17, 11-17 35, 11-18 51, 11-19 22,
     11-20 36, 11-21 38, 11-22 16, 11-23 22, 11-24 63, 11-25 37, 11-26 16, 11-27 39, 11-28 46, 11-29 24 (partial).
   - Residual: the `priceable` gate judges the calibrated edge and error since the #816 load, so a few rows may sit on
     the other side of it, the same residual amendment 1 named for k.

## Runs

```
wsl -d Ubuntu-24.04 -- env PREREG_780=count nice -n 19 python3 /mnt/c/<repo>/scripts/live_totals_grade.py /mnt/c/tmp/livegrade/espn </dev/null
wsl -d Ubuntu-24.04 -- env PREREG_780=grade nice -n 19 python3 /mnt/c/<repo>/scripts/live_totals_grade.py /mnt/c/tmp/livegrade/espn </dev/null   # ONCE
```

## The registered grade (2026-12-02)

Run 2026-12-02 9:21 AM CST (15:21Z) by the weekly scheduled task `ncaab-edge20-prereg-grade`, ONCE, with `PREREG_780=grade`, from
`scripts/live_totals_grade.py` as on origin/main (no window override). Printed lines, verbatim:

```

## ncaab: ledger dates 2026-11-13..2026-12-01 (19), priced states 48351, games 789; matched to an ESPN final 695, unmatched 94, score>final dropped 0; graded states 43374 / 695 games; direction check 41640/43365
  PREREG_780 cell: 613 qualifying games on ledger dates 2026-11-13.. (registered sample: the first 200); per date {'2026-11-13': 37, '2026-11-14': 22, '2026-11-15': 28, '2026-11-16': 17, '2026-11-17': 35, '2026-11-18': 51, '2026-11-19': 22, '2026-11-20': 36, '2026-11-21': 38, '2026-11-22': 16, '2026-11-23': 22, '2026-11-24': 63, '2026-11-25': 37, '2026-11-26': 16, '2026-11-27': 39, '2026-11-28': 46, '2026-11-29': 32, '2026-11-30': 9, '2026-12-01': 47}
  FIRST 200 GAMES (2026-11-13..2026-11-19): hit 0.640, one-sided 95% lower bound 0.584 vs break-even 0.524 -> PASS; market fair 0.522, model claimed 0.775, realised edge +0.118 +- 0.066, ROI at -110 +0.222; over 39 / under 161
```

- **N_DONE: 613** qualifying games on completed ledger dates 11-13..12-01 (today, 12-02, excluded). Per date: 11-13 37, 11-14 22, 11-15 28, 11-16 17, 11-17 35, 11-18 51, 11-19 22, 11-20 36, 11-21 38, 11-22 16, 11-23 22, 11-24 63, 11-25 37, 11-26 16, 11-27 39, 11-28 46, 11-29 32, 11-30 9, 12-01 47.
- **Graded sample:** the first 200 games, ledger dates 11-13..11-19.
- **Verdict: PASS.** hit 0.640, one-sided 95% lower bound 0.584 > 0.5238.
- **Reported alongside, not deciding:** market fair 0.522, model claimed 0.775, realised edge vs market fair +0.118 +- 0.066, ROI at -110 +0.222, over 39 / under 161 (the side mix leans under, as the discovery sample did).
- **What it licenses:** only the next step, a paper track of this rule at real taken prices. It does not license stakes.
- **Loads recorded since registration** ("Changes since the discovery window" above): `89e2d2a0c` 17:55:57Z 11-13 (#780 fix 2 + #790), `754d5f3e4` 19:53:10Z 11-13 (#790 NBA), `273a4a599` 20:18:40Z 11-13 (#780 fix 2b, spreads only); and amendment 3's #816 college totals calibration (loaded from the 11-16/17 slates), which the grade reads around.
- Lane `ncaab-live-edge20-prereg` CLOSED 2026-12-02 PASS (GOAL MET: the grade ran).
