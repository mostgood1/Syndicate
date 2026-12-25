# Pre-registration: do Suggested picks first seen within 3 hours of kickoff beat the close? (written 2026-12-24 17:25Z, before any 12-25 game; betting change: no)

Origin: `findings_2026-12-24_suggested_claimed_vs_realized.md` (picks first seen within 3 h keep ~90% of their claimed edge to the close, in both halves). That finding says the CLAIM survives; it does not say the picks make money. This test asks the second question forward, on games not yet played.

**Population.** Pregame Suggested picks whose earliest `sg=true` sighting is at or after 2026-12-25T00:00:00Z and within 180 minutes of kickoff, with a closing build (last pregame build, within 120 min of kickoff). Same join as `scripts/suggested_claim_vs_close/build.py`. Nothing is dropped for being a loss.

**Groups (fixed now).** exchange (kalshi, novig, polymarket, prophetx), DraftKings, Fanatics, other books; NFL props and NHL props are their own groups and are excluded from the book groups.

**Primary metric.** Per pick, EV at the CLOSING no-vig fair after the frozen shift `fair + (-0.0319 + 0.0418 * fair)` (the longshot correction from `honest_edge.py`), at the price first seen. Mean over picks, 95% interval clustered by game. Realized ROI is reported beside it and is NOT a pass criterion (its interval is about +/-5 points at these sizes).

**Pass rule, per group.** Mean >= +1.0% AND the lower 95% bound > 0 AND games >= the minimum: DraftKings 150, Fanatics 150, other books 150, NHL props 150, exchange 60, NFL props 60. Fewer games = UNREADABLE (not a pass, not a fail). Lower bound <= 0 = NO EDGE SHOWN.

**Size.** From 12-01..12-23 the within-3h population ran at about: other books 16 games/day, DraftKings 5.6, Fanatics 4.6, NHL props 4.2, NFL props 1.8 (season ends early January), exchange 1.7. So the 150-game groups need about 27-35 days and the 60-game groups about 35 days (exchange) or the end of the NFL season (NFL props).

**Dates.** Start: first sighting >= 2026-12-25T00:00:00Z. Read: 2027-01-26 (kickoff dates 12-25..01-25) with `forward_read.py --end 2027-01-25`; one read, no peeking earlier. If a group is UNREADABLE it gets one extension read on 2027-02-23 and then stops.

**Use of the result.** Only a PASS can support showing a group's picks without the honest-edge note; NO EDGE SHOWN supports `SYNDICATE_SUGGESTED_HONEST_MIN_EV_PCT` for that group's rows. Neither changes a bet by itself; both need Amyn's yes.

Script: `scripts/suggested_claim_vs_close/forward_read.py` (constants frozen above; do not edit after 12-25).

## Addendum 2026-12-24 17:35Z (reported beside the frozen rule, never in place of it)

For the exchange group the read also reports the edge NET of each row's own fee (Kalshi taker/maker, Polymarket, per the execution owner's fee table), split by price band (under .35, .35-.65, over .65). Execution's measure on past picks: claimed ~3.5, taker fee ~3.4, so ~+0.1 left; only favourites over .65 keep 0.7-0.9. The pass rule above is unchanged.
The honest-edge page line now subtracts the fee (gross minus net EV the board carries) on fee-charged rows.
