# Hand-off: Bet slip shadow PARLAY rule from the cheat sheets' cross-game tickets (cheat-sheets -> decision engine)

`[2026-12-08 ~11:45 PM CST 12-07, lane cheat-sheets; user Amyn "Yes we need to do a better job of unifying the app instead of siloing everyy" (cmsg_01JycxHQqWUEqfm81EsgUmRTSEdtteYe9mdT1fMBBkQd68); coordinator: "Do #1 first, the parlay ticket feed and grader"]`

## The feed and the grader already exist (no new code needed to read them)

- **Tickets:** `<data root>/cheatsheets_cross/<date>.json`, written by `scripts/build_cheat_sheets.py` through
  `syndicate/features/shared/cross_game_parlays.py` (`tickets()`). Keys: `date`, `generated_at`, `sports`,
  `kinds` (cross-sport lists by kind), `by_sport` (`{sport: {kind: [ticket]}}`). Each ticket has `xg_id`, `kind`
  (`value` | `hit_rate`), `size`, `book`, `decimal`, `price` (American), `p_joint`, `ev_pct`, `worth_it_odds`,
  `sports` and `legs` (`sport, kind, event_id, player, market, side, line, bet, price, p, result_key`).
- **Grades:** `<data root>/cheatsheets_cross/<date>.graded.json` = `{date, graded_at, tickets: {xg_id: {status,
  units, legs: [{bet, result, actual}]}}}`. Written by `reconcile_cheat_sheets.grade_cross` (the nightly reconcile
  task) from each sport's `<date>.reconciled.json`. `status` is won / lost / pending; `units` at a 1-unit stake.
- Web-safe to read: plain files, no computation.

## What the record says, by the book each ticket is priced at (48 graded slates to 12-06, fleet, read 12-08 ~05:40Z)

Script: `.syndicate/research/2026-12-07_cross_ticket_legs/cs_cross_books.py`. Tickets share legs, so the
effective sample is smaller than the ticket count. Read these as directions, not verdicts.

| kind | book | tickets | days | won vs p_joint | ROI |
|---|---|---|---|---|---|
| value | ALL | 382 | 49 | 37.4% vs 35.9% | **+9.2%** |
| value | **BetMGM** | 179 | 43 | 45.8% vs 39.4% | **+27.2%** |
| value | DraftKings | 59 | 32 | 32.2% vs 35.0% | -2.6% |
| value | Fanatics | 2 | 2 | 0 of 2 | -100% |
| value | DraftKings + Fanatics | 61 | 32 | 31.1% vs 34.8% | **-5.8%** |
| hit_rate | DraftKings | 133 | 20 | 51.1% vs 51.3% | +1.5% |
| hit_rate | ALL | 231 | 29 | 47.6% vs 50.4% | -5.3% |

**The value tickets' profit is BetMGM's, not the slip's books'.** At DraftKings + Fanatics, value tickets are -5.8% on
61 (within noise). Hit-rate tickets at DraftKings are about break-even (+1.5% on 133), as designed: they carry the
book's margin on every leg.

## So, for the engine owner (who decides)

- A DK/Fanatics-only shadow parlay rule has **no demonstrated edge to test**. It would log about 1-2 value tickets a
  day and would mostly re-measure the -5.8%.
- The demonstrated population is **value tickets at BetMGM** (+27% on 179 over 43 days, leg-overlapped). If the slip
  ever adds BetMGM, that is the rule to shadow first. Until then, the honest options are: shadow DK value tickets
  as a reading only, or skip the parlay rule.
- If built, grade it from the `.graded.json` above (same tickets and same legs, so there is no second grader to drift)
  and add the book's own close per leg to the slip's `track_*.json`.
