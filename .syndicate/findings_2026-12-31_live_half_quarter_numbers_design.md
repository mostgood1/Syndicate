# Live half and quarter numbers for alerts (design note, 2026-12-31)

betting change: no. Read-only audit of what the live re-sim already saves; nothing changed.

## What already exists
`live_evidence/<sport>/<date>.jsonl` on the fleet data root (one row per live re-sim reading, about every 3 minutes per game) carries, for `source: live_resim` rows:
- `proj.total` (full-game mean), `proj.homeMargin` (null for women's today), `simsRun` (100 NBA, 200 college).
- `segments.<seg>` with `total_mean`, `total_dist`, `margin_dist`, `sims`, `settled`: **men's h1, h2; women's h1, h2, q1-q4; NBA h1, h2, q1-q4.** College men's rows also carry `remainingFraction`, `marginAnchored`, `marginAnchorOffset`.
- `state` (score, period, clock, `scoreSource`; `pbp_lagging_header` marks a score that may be behind), `as_of`, `observed_at`, `carried`.
These come from the same draws as the full-game number, so saving them costs no extra run time. `scripts/evaluation_feeds/basketball_gap_alert_grade.py` already grades h1 and quarters from this file.

## Read contract for an alert
1. Use rows with `source == "live_resim"`, not `carried`, `scoreSource != "pbp_lagging_header"`, and `observed_at - as_of <= 90 s`.
2. Pick the segment: the current period's quarter (NBA, women's) or h1/h2 (men's, and as a second view for all). Skip `settled` segments.
3. Compare `segments.<seg>.total_mean` with the books' middle main line for the SAME segment (median of US books, at least 3, quotes at most 300 s old, no Kalshi, Polymarket or Pinnacle). Alert when the gap is at least the threshold and the quote was seen after the reading.
4. Margin: `margin_dist` is present per segment, but the men's file marks margins as market-anchored and the women's full-game `homeMargin` is null. A margin alert needs the anchoring read first; start with totals.
5. Age: a reading is 2-3 minutes old on average; an alert should show our reading's age beside the book quote's age.

## Cost
No extra run time or memory in the re-sim, because the segments are already written. The file grows about 1 MB per 100 readings for college (12-31: men's 1.0 MB, women's 3.7 MB, NBA 0.24 MB at mid-afternoon), well inside the data root budget. Reading it is a tail of the day file.

## Known gaps to close before relying on it
- Men's first-half lines exist at books; women's have none in the quote log today, so women's alerts are quarter or full-game only.
- Readings are every ~3 minutes, so a gap seen at the reading can be gone when the alert is read (51% of lines unchanged at +90 s in the evaluation).
- Noise: 100 NBA runs give about 1.2 points of SE on a half total and more on a quarter; 200 college runs about 1.0. Alert thresholds of 3 points sit at 2-3 SE for NBA quarters.

## Games that can grade it
`live_evidence` days on disk: 12-29, 12-30, 12-31 for women's (5.1, 9.0, 3.7+ MB); the evaluation script's inputs go back to 2026-11-09 for the gap tests. Finals come from ESPN quarter scores (`womens_quarter_scores.csv` for women's, ESPN summary for the rest).
