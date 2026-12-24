# Pre-registered pass rule, written 2026-12-23 BEFORE any held-out date is scored -- area `nba-games`

Arms (per date, same seeds): A = today's sim; B = starter fix (SYNDICATE_NBA_STARTER_PLAYED_DENOM=1); C = B + anchor
(each player's minutes and shot share set so the sim's per-player mean matches the pregame props projection; team total unchanged).
Split: the anchor has no fitted parameters, but any choice (blend weight, minutes vs shot share) is made on dates 11-18..12-03 only;
held-out = 12-04..12-20, scored once.
Metrics, 95% bootstrap CI clustered by game:
 1. Pregame game lines vs the close: Brier of home win prob and MAE of total/margin vs the CLOSING line. PASS = C not worse than A
    (CI of C-A includes 0 or is negative on both).
 2. Live props vs the books' price at the same moment (first sighting, as scripts/nba_live_prop_grade.py): d = Brier(model) - Brier(books).
    PASS = C closes at least half of A's gap (A's gap is +0.036..+0.049) with CI of C-A below 0.
 3. Pregame player points MAE vs actual: C not worse than A.
Fail on any -> anchor stays off; report. Nothing loads without Amyn's LOAD YES.
