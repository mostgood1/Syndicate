# Hand-off: Bet slip shadow rule "sheet Value at DraftKings / Fanatics" (cheat-sheets -> decision engine)

`[2026-12-08 ~11:40 PM CST 12-07, from lane cheat-sheets; user Amyn "Yes we need to do a better job of unifying the app instead of siloing everyy" (cmsg_01JycxHQqWUEqfm81EsgUmRTSEdtteYe9mdT1fMBBkQd68), answering the coordinator's "Should the cheat sheet and decision engine owners build that test rule?"]`

Owner of the code: the decision engine (`syndicate/features/shared/bet_slip.py`, its `RULES` list). The cheat-sheets
lane supplies the row filter, the record and the data; it does not edit `bet_slip.py`.

## The row filter (one row = one primary line of a sheet; all names from `syndicate.features.shared.cheat_sheets as cs`)

A sheet row is a candidate when ALL hold:

1. It is a primary line: `i in cs.primary_lines(rows, rules=cs.sheet_rules(sheet))`.
2. Its verdict is not `one_sided_fair` or `suspect_price` (`row["check"]["verdict"]`).
3. The sim backs its side: `cs.sim_backs(row)` (the Value section's own v2 rule).
4. `p = row["check"]["p_market"]` (the no-vig fair, the board's) is a number.
5. DraftKings or Fanatics ITSELF carries the edge:
   `cs.VALUE_EV_PCT (2.0) <= cs.ev_pct(p, row["book_prices"][book]) <= cs.SUSPECT_EV_PCT`
   for `book in ("draftkings", "fanatics")`. Take the better of the two.

Not required: the board's Suggested flag (v4 `board_judgement`). The Value section requires it. Requiring it here too
would cut most of an already small population. The engine can add it as a second arm.

The reference implementation of 1-5, read-only over the fleet sheets, is
`.syndicate/research/2026-12-07_cross_ticket_legs/cs_dkfan_value.py`. Its grade uses the sheet's reconcile
(`<sport>/<date>.reconciled.json`, `props[cs.prop_result_key(row)]["y"]`) at the DK/Fanatics price.

## What the record says today (sheets 11-13..12-07, fleet, read 2026-12-08 05:3xZ)

| sport | book | rows | games | days | graded | hit vs fair | ROI at that price |
|---|---|---|---|---|---|---|---|
| NBA | DraftKings | 29 | 23 | 11 | 28 | 53.6% vs 55.5% | -0.7% |
| NBA | Fanatics | 1 | 1 | 1 | 1 | 0 of 1 | -100% |
| NFL | DraftKings | 12 | 9 | 5 | 12 | 41.7% vs 59.6% | -28.1% |
| NFL | Fanatics | 3 | 3 | 3 | 3 | 1 of 3 | -34.9% |
| NHL | DraftKings | 10 | 10 | 7 | 8 | 62.5% vs 58.1% | +13.5% |

**About 55 rows in 25 days, about 2 a day across sports, nearly all DraftKings.** Every cell is within noise. At this
rate the Bet slip's promotion bar (100 graded picks over 30+ games, ROI lower bound > 0) is roughly 7 weeks away for
the pooled rule, and longer per sport. The section's +3.4% / +2.2% close edge (NBA / NHL) is measured at the BEST book
across ~6, which is rarely DraftKings or Fanatics. So expect the shadow rule to be a small, slow test, not a volume
source. That is still the honest way to learn whether the edge survives at the two books the slip places at.

## Suggested shape (the engine owner decides)

- A `RULES` entry at level `lean`, sports nba / nhl / nfl, pregame only, frozen like the others, logged and graded by
  the slip's own `picks_*.jsonl` / `track_*.json` / `record.json` path. Display only, like the rest of the slip.
- Source: the slip reads the book grid, not the sheets. Either the slip reads `<data root>/cheatsheets/<sport>/<date>.json`
  (web-safe: a file read), or the filter's three inputs (`p_market`, `sim_backs`, `primary_lines`) are recomputed on
  the grid row. The first matches the sheet exactly; the second avoids a cross-file join.
- Close record: add the pick's DraftKings / Fanatics close to `track_*.json` like every slip pick, so its EV at the
  close is measured at the book it would be placed at.
