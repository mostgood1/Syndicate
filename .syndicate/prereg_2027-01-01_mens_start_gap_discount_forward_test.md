# Pre-registration: men's 5-point alert with the start gap discounted, forward paper test (registered 2027-01-01 ~02:00Z)

Paper only. Records two numbers per alert; nothing is loaded, no alert or bet changes. Owner: Evaluation.

## Found looking back (NOT proof)
`data_2027-01-01_start_gap_test.txt`, `data_2027-01-01_start_discount_triggers.txt`. Men's live full-game readings, 11-09..12-30. The start gap g0 = our total at the game's first live reading minus the line then. It has no link to the final miss (correlation -0.013 on 1,589 games). Early in the game our gap is mostly g0 decaying with the clock. Removing it (gap_b = gap - g0 x minutes_left/40):
- alerts that still read 5+ after the discount: fit (11-09..12-05) +16.8% on 241 games [+6.0, +27.2]; check (12-06..12-30) +15.3% on 118 games [-0.3, +31.4].
- alerts that fall under 5 after the discount (start-driven): fit -0.2% (589 g); check -20.5% on 305 games [-31.5, -9.8].
- (b) all 5+ after discount: fit +12.1%, check +3.4% (159 g); today's rule (a): fit +1.6%, check -10.2% (355 g).
Women's and NBA showed no such effect (women's start gap seems to carry some information, corr +0.14 on 198 games; the discount made it worse), so this is men's only. The discount was fitted in form (share still in number ~ clock share left) on the fit set and checked on the check set once; thresholds and the proportional form are fixed here.

## Rule (frozen)
Men's college, full game. For each alert game record g0 at its first live reading (our total minus the median main line of >=3 US books at that reading, first reading with >=37 minutes left). At every reading, (a) gap as today; (b) gap_b = gap - g0 x (minutes left / 40). The (b) rule triggers at |gap_b| >= 5, first trigger per game and direction; the (a) rule as already registered. Entry at the quote standing 45 s after the trigger, middle book, flat unit, push void, quote age <= 120 s. Games from 2027-01-01 00:49Z on.
Records: (b) triggers, (a) triggers, and (a) triggers that (b) does not (start-driven), each with games, hit rate, return, 95% range; Fanatics as its own line.
Read at 200 games of (b) triggers, not before 2027-01-31. PASS: (b) middle-book return >= +3% with 95% lower bound > 0 AND above (a)'s return on the same window. Otherwise the look-back is a lead only. Stop: (b) below -10% over its first 100 games.

## Smallest change, if it passes (NOT built, NOT loaded)
Alert layer only, no engine change: keep the first-live-reading gap per game and subtract g0 x (minutes left / 40) before the 5-point test, behind a default-OFF switch (name to be set by the alerts owner, e.g. a men's-only start-discount flag). It changes which bets Amyn sees, so it is a betting change: default-off on main, loaded only in a betting-change window (next 2027-01-05, then every second Tuesday) and only with Amyn's LOAD YES. An engine-level version (seed the live total from the closing line with a fading weight) is larger and would need the replay code the NBA games owner holds; not proposed now.

## AMENDMENT 1 (2027-01-01 ~01:45Z, before any forward game is read): the main rule is the phone rule, BOTH gaps
Supersedes the "Rule (frozen)" main test. **Main rule = today's gap 5+ AND discounted gap 5+, same sign** (see `spec_2027-01-01_mens_start_gap_discount.md`, amendment 1). No start reading = no alert of this kind.
- **Records (all from games at or after 2027-01-01 00:49Z):** the BOTH rule (main); today's rule alone; the **created-only** triggers (today's gap under 5, discounted gap 5+), paper only; and the BOTH rule at Fanatics as its own line.
- Look-back for the main rule: +16.2% on 353 games [+6.5, +25.2] over 11-09..12-30 (check set alone +15.3% on 118 games [-1.7, +31.5]); all seen data.
- **Read** at 150 games of the BOTH rule (about 3 weeks at 7 games a day), not before 2027-01-21. **PASS:** return >= +3% with 95% lower bound > 0 AND above today's rule's return on the same window. FAIL: >= 150 games and upper bound < +2%. Otherwise CAN'T TELL. Then monthly.
- **Stop:** the BOTH rule below -10% over its first 100 games is flagged at once.
- Created-only triggers are read beside it; the look-back says they lose, and a forward result near zero or better than the main rule would change nothing.

## AMENDMENT 2 (2027-01-01 ~01:50Z, before any forward game is read): the live version includes the 8-minute hold
The graded main rule is the version that goes live: **both gaps 5+ (same sign), first trigger at or after 8:00 played (<= 32.0 minutes left)**. Records beside it: the same rule with no hold (first 8 minutes included), the first-8-minutes triggers alone, today's rule alone, and the created-only triggers (paper). Look-back for the main rule with the hold: 419 games, middle book +14.3% [+4.3, +24.7]. Pass, read size (150 games, not before 2027-01-21) and stop are unchanged. Fanatics and each named book remain their own lines.
