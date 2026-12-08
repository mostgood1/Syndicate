# Unify the app, items 1 and 2: the stale-quote filter on every live green, and the shared cell grade's readers

Lane `product-optimization-program` (evaluation owner), 2026-12-08. Amyn 12-08 1:23 PM CST approved the ranked
"unify the app" list ("lets proceed"). The coordinator added: default-off, and the designs go back to Amyn first.
Nothing below is built yet. Evidence: `.syndicate/findings_2026-11-18_product_optimization_program.md` §22b and §23a.

## Part 1: a live green only on a quote that saw the game state the model saw

### The problem

A live green compares our sim's number with a book's quote. The sim's number is built from a game state taken at
one instant, and the quote was taken at another. When the state is newer, the sim knows a score the quote had not
seen. The "edge" is then against a price that was already gone, and no bettor could take it.

Today only college basketball checks this order, and only when pricing (`live_gameline_join.quote_behind_score_verdict`,
NCAAB / WNCAAB, 30 s). The rail does not check it at all: a row the join refused keeps its sim number for display, and
the rail colours that number. The grades now check it: a live cell reaches PROVEN only on the strict read, which drops
these rows. So today the display and the grade use different populations.

### Measured (fleet ledgers 11-19..12-07, full-game live rows with a quote 120 s old or less)

| sport | rows | quote older than the state | median / p90 lead of the state |
|---|---|---|---|
| NBA | 95,919 | 25% | 31 s / 75 s |
| NCAAB | 517,763 | 19% | 25 s / 64 s |
| WNCAAB | 52,413 | 19% | 14 s / 27 s |
| NCAAF | 88,573 | 24% | 13 s / 45 s |
| NFL | 2,523 | 14% | 30 s / 66 s |
| NHL | 8,729 | 28% | 26 s / 74 s |

On those rows the sim "beats" the stale price by more than it beats a fresh one (NCAAB totals at 10+ points: Brier
-0.039 behind vs -0.022 fresh; WNCAAB totals -0.037 vs -0.009). That is the artifact the filter exists to remove: the
edge is the score the book had not seen yet.

Every current green rule still passes on fresh quotes alone (findings §22b): G1 NCAAB totals first sighting -0.045
(429 games), G1 second half -0.032 (543), G5 NCAAF totals -0.056 (73), and the NHL moneyline probation rule -0.028
(91). The WNCAAB totals probation rule does not (-0.019, CI crosses 0), so it would stay yellow.

### The rule

A live line may be green (any green: a certified sim rule, a group grade, or a Bet slip live pick) only when its
quote was taken at or after the game state the sim used: `quote_updated_at >= live_state_as_of`. This is exactly the
row the grade keeps. Yellow, red and the plain three-point callout are unchanged. A line that fails shows its normal
colour minus green, with the reason "price older than the game state" on hover.

- **No grace window.** This matches the grade. A tolerance would need its own grade.
- **Unknown is not green.** A row without both times cannot pass. Today every row in the six sports above carries
  both times. MLB, WNBA and soccer lanes carry no state time, so they would get no live green until their producers
  stamp one. As far as I can find, none has a live game-line green today. I will confirm this in shadow before
  anything turns on.
- **One definition, three readers.**
  - The join stamps `quote_state_lead_s` (state time minus quote time) on every live row, priced or display-only.
  - The rail, the Bet slip's live rules and the shared grade's strict read all test `quote_state_lead_s <= 0`.
  - The join already holds both times when it builds the row, so this adds no new reads.

### Switch and rollout

`SYNDICATE_LIVE_GREEN_FRESH_QUOTE` controls the filter:

- **Absent or `off`:** today's behaviour, exactly.
- **`shadow`:** nothing changes on screen. The rail feed counts the greens it would remove, per sport and rule.
- **`on`:** the filter applies.

Display only: the rail and the Bet slip place nothing, so this is not a betting change. Plan:

1. Land default-off.
2. Run shadow for 3 nights.
3. I report the counts.
4. You decide on `on`.

Out of scope, and would be a betting change: applying the same test to live in-game ORDERS. That would load only in a
betting-change window, with your LOAD YES.

## Part 2: one per-cell grade that the Bet slip, decision engine and cheat sheets read

### Today

Each surface carries its own frozen proof:

- **Bet slip:** a proof sentence typed into each rule (`bet_slip.RULES`), for example "Brier -0.033 over 406 games,
  11-05..12-02". It moves a rule's level on its own record.
- **Decision engine:** reads its own pre-registered looks. From today it can also read the price-EV calibration
  (§23a) as a veto before a market goes back to live money.
- **Cheat sheets:** show each section's record from `cheatsheets/record.json` and the scorecard.
- **Rail:** colours from `/api/model-scorecard/rail-cells` plus a hand-kept green list in the page.

The shared grade (`evaluation/cell_grades/cell_grades_latest.json`, design approved 12-08 "Yes do it") already holds
one row per cell with a status and the reason behind it. Its shadow week runs 12-11..12-18.

### The change

Each reader asks the shared grade one question, through one helper (`cell_grades.grade_for(cell_key, rule)`), and
shows the grade's own status and reason line instead of frozen text:

- **Bet slip:**
  - A rule shows its cell's status and the grade's reason line, in place of the typed proof sentence.
  - A rule can reach `bet` (full stake) only when its cell is PROVEN_BEATS.
  - A cell that is PROVEN_LOSES moves the rule to `shadow`.
  - Its own-record promotion is unchanged, so the grade is a ceiling, never a push upward.
- **Decision engine:** the paper-first live gate reads two things before a market goes back to live:
  - the cell's status: PROVEN_LOSES blocks;
  - the price-EV calibration: OVERSTATED blocks.

  I will co-design the decision engine's part with that owner.
- **Cheat sheets:** each section's badge reads its `sheet:<section>@v<rules>` grade row. Where CLV and ROI disagree
  (`clv_roi_diverge`), the badge says so instead of showing one of them.
- **Rail:** green comes from PROVEN_BEATS (plus Part 1's fresh-quote test), yellow from PARITY, and nothing else is
  coloured. The hand-kept list in the page is retired.

A grade older than 72 hours reads as "no grade". Each surface then shows the cell as unproven; it never falls back
to the frozen text.

### Switch and rollout

`SYNDICATE_CELL_GRADE_READERS` takes one value per surface, for example `bet_slip=shadow,rail=off`:

- **`off` (absent):** today's behaviour.
- **`shadow`:** the surface logs where it would differ.
- **`on`:** the surface reads the shared grade.

Display surfaces carry no betting change. The decision engine's veto does, because it changes which live bets are
placed, so it loads only in a window with your LOAD YES.

Order:

1. Read the shadow week's disagreement list (12-18). It currently has 108 rail colour changes, 8 prop badges,
   31 registry-vs-scorecard rows, 4 conflicts and 9 stake changes.
2. Then shadow each reader.
3. Then you choose which to turn on.
