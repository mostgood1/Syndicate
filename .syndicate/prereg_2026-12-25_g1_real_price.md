# Pre-registration: G1 (men's college live totals, first sighting) at DraftKings/Fanatics prices (written 2026-12-25 before any 12-11..12-24 G1 result was computed here; betting change: no, read-only)
**This is the real-price version, not the registered grade.** The registered read (3d3f613e2) uses `g1_ledger_shadow.py` and its nightly output, which exist only on the retired PC.
Already seen, and it leans against G1: batch 2 test A (men's live totals, one snapshot per 4 minutes, 12-08..12-21) had b -0.09 and no gain over the price; small-conference totals the same. The 12-14 interim for the registered version (114 flags / 52 games, [+9.6, +29.5]) is also public.
Slates 12-22..12-24 were held back for the men's SPREAD and women's TOTALS rules; only men's totals are read here, so those reads stay unseen.

## Flags (rebuilt from the written description)
ncaab, `totals`, segment full, slates 12-11..12-24. In each `recorded_at` batch keep the main line (fair nearest 0.5). Flag = first sighting per (game, line, side) with |edge_pp| >= 10, priceable, quote_age_seconds <= 120.
Known or possible differences from the PC version, to be reported: finals from ESPN by team name and running score, not the railmon chips; ties in "nearest 0.5" broken by first row; the PC script cannot be compared line by line. Check: rebuild 12-01..12-10 and compare the count with the published 755 flags / 222 games.
## Price
First recorder poll >= 30 s after the flag, on the flagged side at the line then shown; better of DraftKings and Fanatics (line first, then price); the price must have been re-recorded within 20 s of the poll. Looser version (any row within 180 s) reported beside it.
## Verdict (registered thresholds, 90% interval, bootstrap by game, 2,000 draws, seed 20261225)
On hit minus the no-vig chance at the price taken: PASS = at least 150 games and lower bound > 0; FAIL = upper bound < +0.03; otherwise HOLD to 01-07.
"Pays" is separate: return per unit with lower bound > 0. Reported beside: hit minus the ledger's fair at the flag (closest to the registered measure), win rate, the model's stated chance, both halves of the dates, one bet per game, and the opposite side as a control.
