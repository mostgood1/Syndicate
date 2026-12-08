# Pre-registration: NFL pregame QB-change strength adjustment (filed 2026-12-08 16:10Z)

- Lane: `nfl-closegame-study` (todo #879). Build owner: football-owner.
- Filed before any week-15 game has been played (week 15 starts Thu 2026-12-17).
- Nothing in this file changes the fleet. Betting change: no.
- Phase A evidence: `C:\SyndicateProd\research\nfl_strength\FINDINGS.md`, `qb_change.py` / `.out`,
  `qb_prereg_power.py` / `.out`.

## Hypothesis

When a team's announced pregame starting QB is not its usual starter, the engine's kickoff home margin E0
overrates that team. Applying a frozen shift of 2.86 points against that team moves E0 closer to both the closing
spread and the final margin.

## Frozen definitions (no refit on forward data)

- **q = 2.86 points.** This is the Phase A fit on weeks 5-12, 99 games.
- **The usual starter** is the QB with the most pass attempts in the most of the team's earlier 2026
  regular-season games, taken from the fleet's nflverse pbp. Ties go to the most recent starter.
- **The announced starter** is QB1 in the ESPN depth chart, overridden when ESPN lists that QB as Out or
  Doubtful. In that case the next QB on the depth chart is the starter.
  - The status must be captured before kickoff and written to the football owner's
    `nfl_source/qb_status_<date>.json`, with a capture timestamp.
  - The build sets the capture time. The grade uses the last capture before kickoff.
- **The flag per side** is set when the announced starter is not the usual starter. Then
  x = (−1 if the home side is flagged) + (+1 if the away side is flagged), so a game with both sides flagged has
  x = 0 and is unflagged.
- **The adjusted margin** is E0_adj = E0 + q · x.
  - In `shadow` it is recorded next to E0 and changes nothing served or bet.
  - Engine form: the build may apply the shift through team ratings. Graded against this prereg, E0_adj must
    equal E0 + 2.86 · x to within ±0.25 pts at the game level. A larger gap is a build defect, not a result.
- **E0** is the engine's kickoff home margin, from the same run the shadow writes.
- **M** is the closing home margin, the median of the books' last pregame lines, using the D4 `market.py` rule.
- **y** is the final home margin, from the nflverse pbp.

## Population

- NFL 2026 regular season, weeks 15-18 (12-17 through about 01-10), games with x ≠ 0.
- A game is in the population only if a pregame `qb_status` capture exists for both teams. Games with no capture
  are excluded and are never filled from the pbp.
- Expected size: about 4 flagged games a week, so about 16 games, but this is uncertain.
- **Extension:** the 2026 postseason (wild card to the Super Bowl) is pre-declared as look 2. Playoffs are a
  different season phase, so the playoff games are also reported on their own.

## Metrics and decision rule

The unit is the game, and the test is a paired one-sided z on game-level differences: mean / (sd / √n).

- **Primary.** The market-gap reduction per game is G = (M − E0)² − (M − E0_adj)². It passes if z(G) ≥ 1.875.
  - Two looks, one-sided α 0.05, Pocock boundary 1.875 at each look.
  - Look 1 is after week 18 is final (about 2027-01-12).
  - Look 2 is after the Super Bowl, cumulative.
  - A pass at look 1 ends the grade.
- **Secondary (reported, not gating).** The outcome reduction is O = (E0 − y)² − (E0_adj − y)². Phase A has
  O mean +29.6 and sd 84.6, which is underpowered at this n. If O's mean is negative at look 1 or 2 while G
  passes, the result is reported as "market-agreeing but not outcome-improving", and the recommendation stays
  shadow.
- **Feed check (reported).** Across every captured team-game, the report gives the rate at which the announced
  starter matches the actual starter (most pass attempts in the pbp). Below 85% agreement, the feed is the defect
  to fix before any `on` decision.
- **Futility.** If G's mean is ≤ 0 at look 1, the item stops: it stays off and is not rerun with a refit q.

**Expected power, stated so a miss is not a surprise.** Phase A has G mean +8.89 and sd 21.0 on n 29 (z 2.28).
At n 16 the expected z is 1.69, so a true effect of the Phase A size passes look 1 only about 40% of the time. A
null at look 1 alone does not show the effect is absent. Look 2 exists for this reason.

## What a pass allows

A pass allows football-owner to propose `SYNDICATE_NFL_QB_CHANGE_ADJ=on`. That is a betting change: it loads only
in a betting-change window with Amyn's LOAD YES. A pass does not by itself change any live bet. Shadow and `off`
are record-only.

## Owed

1. Football-owner builds the `qb_status` capture plus the switch (`off|shadow|on`, absent = off), and loads it in
   shadow before week 15 if possible. If shadow starts later, the population starts at the first fully captured
   week, and this file is not amended.
2. This lane runs look 1 on or after 2027-01-12, reading only the shadow records, `closes`, and pbp finals.
