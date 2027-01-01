# The ten reason kinds, by sport: what is tested, what is not, and what would settle it (2027-01-01)

Source of every number: `sport_reason_fitting_plan.md` (plans written before the results; holdouts opened once). Unit is a play (one bet side); "added" is win rate minus the 3 h no-vig chance, in points.
Sizes: NBA training 37,022 plays / 369 games, holdout 13,305 / 127. NHL training 42,285 / 522, holdout 7,257 / 111. NFL training 6,598 / 159, holdout 1,402 / 33.
Verdicts: PASSED (Holm on training, same sign, holdout kept it) / NOT PASSED (tested, no edge seen at the size we could see) / CAN'T TELL (too few fires or games to see an effect of a useful size) / NOT TESTABLE (no past data).
Every kind stays on the page as context with its track record; only PASSED kinds move a play to Watch.

| Kind | NBA | NHL | NFL |
|---|---|---|---|
| **role** (minutes / ice time / snaps, expected stat past the line) | NOT PASSED. Train +1.4 (p .066), holdout -1.5. | **PASSED.** Train +2.5 (Holm <.001), holdout +4.1 (p .001, 1,529 plays). Price-matched +1.3 / +4.5. DK +1.5%, best +3.1% in the holdout. Forward test registered (1,500 plays / 100 games). | CAN'T TELL. Train +1.0 (381 plays), holdout +0.7 (158 plays, smallest visible +11). |
| **matchup** (team allowed, top/bottom quarter) | NOT PASSED (team level only). Train no, holdout +0.5. Position level never built. | NOT PASSED. Train +0.2, holdout -2.9 (opposite sign). Position level (F/D) never tested. | CAN'T TELL. Train +0.7, holdout +5.1 (p .021, one of six secondary kinds, not counted). |
| **teammates_out** (with/without) | NOT PASSED on training; holdout 27 games. News-timing test closed: books reprice within 45 s, slope ~0 (+0.5 training, +0.1 holdout). Not an edge; keep as an explanation. | NOT TESTABLE then (2.6% of rows). The with/without table now exists, so it can be rebuilt over the season. | NOT TESTABLE (no with/without columns). Inactives history exists (nflverse). |
| **script** (blowout / pace minutes shift) | CAN'T TELL, leaning same sign. Train +1.3 (Holm .12), holdout +1.5 (p .12). The closest second NBA reason. | NOT PASSED. Holdout -0.6. | NOT TESTABLE. 0 fires (blowout snap columns filled on 327 of 6,598 rows). |
| **rest_travel** | NOT PASSED. Holdout +0.9. | NOT PASSED. Holdout +1.3 (p .18). | CAN'T TELL. Holdout +2.6 on 14 games. |
| **line_history** (line moved from his prior five) | **PASSED**, unders only really. Train +2.7 (Holm .027), holdout +2.5 (p .068). Unders +4.6 train. But DK -5.0%, best +0.3% in the holdout. Forward test from 01-01 (600 plays / 60 games). | OPEN. Primary (unders, steady) failed training (-2.6, 433 plays), holdout +8.6 on 85 plays (p .048, reversed direction). Too small. No forward log registered. | CAN'T TELL. Unders steady: train +6.2 (Holm .060, narrow miss), holdout +4.8 on 83 plays (smallest visible +17). Forward test "early lead" registered (150 plays / 40 games). |
| **history** (his hit rate at this line; vs this opponent) | NOT PASSED on the part we can build (hit rate at the line: holdout 0.0). The vs-opponent part and L5/L10/L20 never built. | NOT PASSED so far: L10 hit rate +2.1 train, +1.3 holdout (p .10), outside the Holm family, unfit. | NOT PASSED: holdout -2.2. |
| **number** (our sim's chance) | NOT TESTABLE on past data: no stored past values. Graded cheat-sheet rows from late December are the only source. | Same. | Same; it exists on only 17 of 81 NFL bets tonight (none on yardage or catches). |
| **weather** | n/a (indoors). | n/a (indoors). | NOT TESTABLE: the feed records game-time weather, not a forecast known at decision time. |
| **one_on_one** (player vs his defender) | NOT TESTABLE: no feed. | NOT TESTABLE: no feed. | NOT TESTABLE: no feed. |

## What would settle each, in the order I would do them
1. **history (vs this opponent, and L5/L10/L20), all three sports.** Amyn asked for it by name (10-12 minutes after the first reasons). It needs no new feed: box history is held (NBA and NHL lookups, nflverse pack), built as of each game, then the same fit and holdout method against the props we already hold. Cheapest to settle. Risk: a player faces one opponent only a few times a year, so the vs-opponent piece may be too thin and the L5/L10/L20 piece may just restate form.
2. **matchup at position level** (NBA DvP, NHL forward/defence), using the DvP files the sheets already carry. The team-level version failed or flipped sign, which is the expected result if the real effect is by position.
3. **teammates_out for NHL and NFL**: the with/without tables now exist (NHL tonight), so facts can be rebuilt over the season. NBA's news-timing test says the price already moves, so expect "not an edge".
4. **script (NBA)**: two samples, same sign, Holm .12 and p .12. Only more games settle it. Waits for the forward window; I would register a forward test with a size.
5. **line_history NHL (unders, steady)**: needs a forward log like the role one. Logger is frozen; adding a line_history reader to it is an installer change.
6. **number** (our own chance): needs graded cheat-sheet rows, which started late December. About six weeks of NBA should be enough to see an effect of a few points.
7. **NFL role and line_history**: the season has about two weeks left, so these are data-starved until next season unless past-season NFL prop lines are bought. Current detectable size is +11 to +17 points.
8. **weather (NFL)**: needs a forecast feed stamped before decision time. **one_on_one**: needs a defender-assignment feed. Both are gaps on the page.
