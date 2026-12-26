# Registered test: does the signal score rank bets by hit rate, and does the top tier pay? (written 2026-12-26 before any score is computed; NOT RUN until the coordinator replies on the design)

Two results, kept apart. Nothing below is changed after a number is seen; amendments are dated and committed before the result they touch.

**Population and split.** Pregame Suggested picks first seen from 2026-10-14 (graded from `suggested_set_state.json`), then the same for each of the four models as data allows. Fit on picks whose game started BEFORE 2026-12-01; test on games from 2026-12-01 on; no refit on the test side. Start with the model and sport with the most graded history (NBA pregame props, count printed first); the other cells follow.

**Signals tried.** Only signals with a recorded as-of value for the pick: sim and skill fields, scouting notes where stamped, availability flags, live state where recorded. Price, consensus gap, book, fee and time to start are excluded from points (Amyn's rule). Every signal x cell x model combination tried is counted in `tries.json` and Holm-adjusted; the number goes in the write-up.

**Result 1: does the score rank by hit rate?** On the test games: calibration slope and intercept of P(right); log loss of P(right) against the prior (fair probability, used as prior only); hit rate of top vs bottom tercile by P(right), difference with a game-clustered 95% interval. PASS = log loss improvement lower bound > 0 AND top-tercile hit rate above bottom-tercile with the interval above 0, in at least half of the cells that have >= 150 test picks.

**Result 2: does the top tier pay?** Place-tier picks (>= 3 families, mix record rule) at the DraftKings/Fanatics price the pick would have been taken at, net of fee: ROI and game-clustered 95% interval, n picks, n games. PASS = ROI lower bound > 0 with >= 100 picks on >= 30 games. If fewer picks reach the tier, the result is UNREADABLE and says so (not a pass).

**What counts as nothing.** If neither passes, the write-up says "no signal improves the chance beyond the market prior at these sample sizes" and the funnel ships as a labelled shadow with Place This Bet empty.

**Read:** after the coordinator's reply; run at low priority after 09:00Z.
