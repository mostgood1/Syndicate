---
name: cheat-sheet-review
description: Read the cheat sheets' daily review -- pipeline health (published, reconciled, graded share, actual-stat tap, void reasons, faces) and each featured section's season and 7-day record, sliced by price band, EV band and sport, with flags only beyond noise. Use when asked how the cheat sheets or a section are doing, whether the reconcile ran, why bets went unsettled, or what to tune.
---

# Cheat-sheet review

Lane `cheat-sheets`. User 2026-10-15: "consider any kind of monitoring/optimizations that should happen via a daily
skill run based on section trends".

## What runs, and where

| when (CT) | what | writes |
|---|---|---|
| 6:45 AM, 10:50 PM CST (7:45 / 11:50 in CDT) | Windows task `SyndicateCheatSheetsReconcile`: `scripts/reconcile_cheat_sheets.py`, then `scripts/review_cheat_sheets.py`, then (since 2026-11-27, user "Yes, schedule it") `scripts/cheat_sheet_scorecard.py` (WSL, nice 19; ~13 s) | `<data root>/cheatsheets/<sport>/<date>.reconciled.json`, `record.json`, `reviews/<date>.md|json`, `reviews/latest.*`, and a mirror in `C:\Users\tempadmin\.claude\scheduled-tasks\cheat-sheet-review\latest.*`; the scorecard writes `scorecard/latest.md|json` and a copy beside the mirror, `scorecard.md` |
| ~8:05 AM | Claude scheduled task `cheat-sheet-review` | nothing: it READS the mirror (`latest.md`, and since 2026-11-28, user "Yes, add it", `scorecard.md`) with the Read tool and sends one notification, at most 5 lines: the review's health, sections and flags, then one scorecard line (record check, the current rules version's All featured picks, its cells beyond noise) |

The task needs no shell command, so it never stops on a permission prompt. Log: `~/syndicate-prod/logs/cheat_sheets_reconcile.log`
(each run starts with `RECONCILE_RUN start`; the review reads only the last run; the scorecard writes one line, `SCORECARD days=.. sheets=.. bets=.. record_check=<equal>/<checked>[ MISMATCH n] closes=<with a close>/<bets>`).

Read it by hand:

```bash
wsl -d Ubuntu-24.04 -- cat ~/syndicate-prod/data/cheatsheets/reviews/latest.md
wsl -d Ubuntu-24.04 -- cat ~/syndicate-prod/data/cheatsheets/scorecard/latest.md
```

The SCORECARD (`scripts/cheat_sheet_scorecard.py`) is the deeper read: every featured bet by sport x section x
section-rules version, ROI and the excess over the shown fair with 95% intervals by GAME, and a verdict only when that
interval excludes 0. It grades each rules change forward on the sheets the new rules built, and checks itself against
`record.json` day by day (exit 3 on a difference). `--replay N` adds an in-sample replay of a rules version.

**Against the close** (since 2026-12-01, user "Yes, build it"; pre-registered in lanes.md `6f0136979`): every bet is
joined by card id to the close the reconcile measured for it (`<date>.postmortem.jsonl`), and each cell carries EV
shown, the fair's move, **EV at the close** and hits vs the close, with 95% intervals by game. "Beats / trails the close"
means the EV-at-close interval excludes 0. The pre-registered decision cells are each section pooled over all sports
since 11-13: a section still featured that trails the close beyond noise is proposed for a trend display; one that
beats it is kept and watched, never sized up. "Hits vs the close" is the instrument check: near 0 when the close is
calibrated for a section's bets. A section the rules in force no longer feature is marked "(retired MM-DD)" in the
pooled table and listed after the decision cells: a reading, never a proposal. "Game lines: value" carries a close from
the first reconcile on code with the 2026-12-01 ledger fix (stored sheets carry no `lines_value`; the ledger now derives
it as the record does). That code reached the fleet on 2026-12-02 (`5e865ad81`), and the
ledgers of 11-13..11-30 were re-written with it that morning (user "Yes, re-run them"); the nightly
run writes every later day.

## What it checks

**Health**: the record was rebuilt within 26 h; every sheet published yesterday was reconciled; the share of its props
the grader settled (warn under 80%); values on graded props (warn under 90% outside soccer: a settler moved under the
tap); "not in the box score" voids (3+ is a name-matching gap -- a nickname like "Zack" / "Zachary" Bolduc); faces;
and the last run's log for `value hooks MISSING` or a failed pull.

**Trends**: each featured section, season and last 7 days, W-L, units, ROI; and slices of its bets by price band, EV
band and sport. Scope is the official record (from `play_cards.OFFICIAL_START`), or the beta until an official day
has graded.

## The flag rule -- and what a flag is NOT

A record is FLAGGED only with **30+ bets AND |z| >= 2** on ROI (z = ROI / its standard error from the win rate and
the average payout). Below that it is printed as a reading. One day, or one week, of results is mostly noise: the
beta day's 20-5 consistency and 3-11 skater-vs-goalie are readings, not findings.

**Flags judge the rules in force** (since 2026-12-03, todo #862). A flag, and an "Against the price" call, is computed
on bets since **11-13** (section rules v2 and the picks' +250 cap; the same era as the scorecard's decision cells,
`FLAG_FROM` = `CLOSE_POOLED_FROM`, pinned by a test), and only for sections the rules in force still feature. A retired
section is listed last, "(retired MM-DD)", as a reading. The season line stays, as a reading, with no "FLAG". Why: on
12-03, 8 of 9 flags sat on retired sections, and the 9th (Price plays at +200 or longer, 36-154 for the season) on
prices the cap has excluded since 11-13 (13-33 over 46 since, within noise; every bet above +250 since then is from
11-13, built before the cap loaded).

A flag is a **proposal for a person**, never an automatic change:
- tighten that section's own entry rule (e.g. the value threshold, the consistency rate, a pvp minimum sample, the
  featured price band) where a SLICE shows the losses concentrate;
- re-order or re-label a section ("already in the price");
- fix a name-matching or coverage gap the health checks name.

Never propose removing a sport, a market or a market family: accuracy ranks and stakes, it never hides (2026-10-05).
And never size up a section on results alone: a winning flag says keep it and keep watching.

## Against the price (since 2026-11-13)

Under each section the review prints **vs its fair** (hits minus the `p_market` the bet was shown with, in points) and
**vs matched non-members** (the same sheets' graded primary rows the section did NOT feature, same sport, side, price
band and fair method), each with a 95% interval from a bootstrap over GAMES. "## Against the price" lists every section
of 30+ bets whose interval excludes 0. That is the stronger reading: it asks whether the section's SELECTION beats the
price, which W-L cannot. First replay (official 10-15..11-12): Hot streaks +3.0 [+0.3, +5.8], Consistency +2.4
[+0.1, +4.8] and Matchups +3.9 [+0.6, +6.9] beat matched non-members; Value trails its own fair -4.0 [-7.3, -0.7].
Since 2026-12-03 both readings use the bets since 11-13 and the pool those sheets chose from (see the flag rule).

## Section rules are versioned

A sheet carries `section_rules` (stamped by the builder). Every reader re-derives that day's sections under the
sheet's own version, so a rule change never rewrites a past day. Version 2 (2026-11-13, user-approved, evidence in
`.syndicate/findings_2026-11-13_cheat_sheet_section_assessment.md`):
- **Sim vs the line** (new): the main line, the side SmartSim projects 5%+ beyond it. It runs on every sport, and its
  header prints the sport's pre-launch record (NBA +8.0% over 1,251; NFL -5.7% over 924).
- **Value** needs the sim on its side.
- **Hot form, one-sided** is retired (record label "(retired 11/13)").
- **Matchups** admit on the same-line vs-opponent record only.
- **Player-vs-player** sections need their history to point to the bet's side. They are ON PROBATION: judge each at
  30+ bets.
- **Picks** are capped at the featured price band.

Version 3 (2026-11-13, user "Yes, cap at 2"): **Sim vs the line** keeps at most 2 picks per player per game. One
player's picks move together: a 2nd pick hit 73% when the 1st won and 34% when it lost. In the replay, 3rd-and-later
picks showed no edge.

Better than results, when it exists: the price at the close. `scripts/grade_play_cards.py` already measures EV at the
closing line for play cards; extending it to every featured bet is the next step for this review.
