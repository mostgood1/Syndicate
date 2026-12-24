# Time of game x accuracy vs the market: NBA, NHL, NFL, 12-08..12-21 (live-rail owner, 2026-12-24)

Betting change: no. Read-only. Used the college owner's `scripts/live_time_accuracy.py` (PR 390 branch, registered rules: state <= 120 s, quote <= 30 s, BH q=0.10 in
discovery, confirmation on the second half of dates) on flags from `live_edge_accuracy.py --min-edge-pp 0`. Slates up to 12-21 only; 12-22+ outcomes (including the 12-23 NBA late-game ROI) not read.

**NBA: no time effect survives.** 3 discovery cells tested, 0 patterns. Last 10% of regulation (about the last 4.8 min): spread 0-4 min left +9.2 pp [se 6.6], 59 flags / 37 games,
ROI at fair +21%, but Brier skill -0.011 (the model was not the better forecast) and the adjacent 4-8 min block reads -5.6. Pooled first vs second half: spreads +3.9 vs +6.1 (z -0.3),
alt spreads -2.5 vs +0.6, totals -4.7 vs -13.1 (z +0.5). On 12-08..12-21 only 59 fresh-state fresh-quote flags sit in that last block, so the 12-23 reading (+30% ROI, 14 fresh-quote bets) cannot be
confirmed or refuted here; it needs the forward window. Alt lines are mostly negative in every block (alt spreads 24-28 min left -24 pp).
**NHL:** 54 fresh moneyline flags, 0 tested cells; second half +28.6 on 10 flags vs first half -5.3 on 44 (z -3.1) is the only signal and is far too thin. **NFL:** 0 qualifying flags (48 flags, none with state <= 120 s and quote <= 30 s).
**NCAAF and soccer: not gradable from this ledger** (NCAAF 723 of 723 failed the ESPN team join; soccer finals need `--soccer-finals`, not available here).
**College late-game totals: not read** (the college owner registers them on new games).
