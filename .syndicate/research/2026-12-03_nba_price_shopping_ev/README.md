# NBA live price-shopping EV vs realised ROI (read-only study, 2026-12-03)

These scripts were written by the oversight thread as idle work. They moved here from
`C:\tmp\oversight_nba_anchor\` because C:\tmp is not durable: it was wiped on 2026-11-17.
The coordinator forwarded the finding to the evaluation owner. The question came from
basketball-owner's 2026-12-02 CAUSE line ("not yet measured on settled orders").

The scripts are READ-ONLY. They load `execution_ledger.full_history_orders()` (the keyvalue
document plus the disk archive) and write nothing. Betting change: no.

## Run (fleet, nice 19, fleet venv; refuses with exit 4 if the keyvalue read is empty)

    wsl -- bash /mnt/c/Users/tempadmin/Coding/Syndicate/.syndicate/research/2026-12-03_nba_price_shopping_ev/run.sh census.py

Run `run.sh` with `keys.py` (field survey), `census.py` (family x phase x model view),
`split.py` (pregame game lines by sim_view / model-edge bucket / market / venue / month), or
`pooled.py` (pooled ROI vs claimed EV). `split.py` and `pooled.py` import `census.py`, so they
print its table first.

## Result, 2026-12-03 (live filled NBA orders 10-20..12-02, n=896)

- Pregame game lines: 582 settled orders across 218 games. **All 582** are `side_picked_by=price_shopping`.
  379 carry model_edge 0, meaning they are anchored with model == market. The other 203 carry a model view.
  So the anchored rows do produce live stakes, but through price shopping, not through a model edge.
- **Pooled, the stake-weighted claimed `ev_pct` is +3.86% gross. Realised ROI is -7.5%, with a
  game-bootstrap 95% CI of [-17.1%, +1.4%].** The upper bound is below the claim, so the EV is
  overstated. Fees are 2.4% of stake, which explains part of the gap but not all of it. `ev_net_pct`
  is absent on all 582 rows.
- ROI by group:
  - anchored: -2.7% [-13.1, +7.4]
  - model edge +0.1-2 pp: -20.6% [-45.8, +3.7]
  - model edge -0.1-2 pp: -13.6% [-39.6, +13.3]
  - None of these is significant on its own. The model-view rows did no better than the anchored ones.
- By venue: Kalshi -4.8% (n=294), Polymarket -12.8% (n=288). By month: October -13.0%, November -4.0%,
  December +54.8% (n=7).
- In-play game lines: 239 orders at -3.4% [-14.5, +7.7]. They carry no model field.
