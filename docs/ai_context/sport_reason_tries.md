# Sport reasons: running count of tests (tries)

A pass means more when we say how many tests it came from. Counts are by sport, of primary and secondary cells actually read against outcomes on the training file. Holdout reads are listed separately. Updated 2027-01-01 (rough count, rebuilt from the plan doc).

| Sport | Reason-kind family | Follow-ups | History | Matchup by position | Combined score | Holdout reads | Total tries |
|---|---|---|---|---|---|---|---|
| NBA | 6 | 14 cells + 1 injury-news primary | 4 | 1 | 2 (all inputs; line_history removed) | 0 | ~28 |
| NHL | 6 | 0 | 2 (l5, l10; pass on registered rule, price-matched ~0) | not run | 2 | 2 | ~10 (+2 holdout) |
| NFL | 6 | 0 | 2 (l5, l10; can't tell) | not run | 2 | 2 | ~10 (+2 holdout) |

How to read a pass: NHL role/line_history passes came from a family of 6, so a single p under .05 there is about a 1-in-4 chance by luck alone; Holm is applied inside each family but not across families. The NBA combined pass (p .049, 28 tries) should be treated as not passed once the price-matched audit (+0.05) is included.

Next to add: the forward holdout read (one per combined score). NHL and NFL history are counted above.

Caution on NHL: the registered-rule passes there (role family, combined score, history l5 and l10) are mostly low-line unders. The price-matched audit takes the history pass to about 0, and the combined score to +1.2, so count an NHL pass as "moves with the price mix" until a forward read says otherwise.
