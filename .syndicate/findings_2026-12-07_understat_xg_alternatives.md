# Findings: an xG source to replace Understat in the #845 splice (soccer-owner, 2026-12-07)

The coordinator asked on 12-07: "Understat has been down three weeks; find an alternative xG or shot-data source,
compare it with Understat's history, propose how to swap it into the splice." This is research only. Nothing was
loaded, and betting change is no.

## Bottom line

| Proxy for Understat team-match xG (big 5) | r | MAE | Available now? |
|---|---|---|---|
| FotMob shotmap xG (raw sum) | 0.934 | 0.261 | NO. The API now returns HTTP 401 (signed requests) |
| football-data shots + shots on target + goals (fit 2024, scored on 2025) | 0.802 | 0.422 | YES. It is the feed the splice already reads |
| football-data shots + shots on target (fit 2024, scored on 2025) | 0.739 | 0.484 | YES |
| goals, fitted (fit 2024, scored on 2025) | 0.614 | 0.564 | YES |
| goals as xG, raw: what the #845 splice uses today | 0.632 | 0.786 | YES |

1. **FotMob matches Understat closely.** On 2,859 big-5 matches (5,718 team-matches, 2024-08..2026-08), FotMob's xG
   correlates at r=0.93 with Understat's, fit `us = 0.101 + 1.013*x`. In every league Understat reads about 0.10-0.13
   xG higher per club, a near-constant offset. Source: the repo's own harvest,
   `reports/soccer_backtest/fotmob_2y.json.gz`.
2. **But FotMob is closed to us now.** `/api/data/matches` returned HTTP 401 on 12-07; it served unsigned on 08-22.
   Getting past it would mean forging their request signature. That is defeating an access control, so I did not try,
   and I recommend against it.
3. **FBref is gone as an xG source.** Opta ended its advanced data there on 2026-01-20; only basic results remain.
   Sofascore has no public API, and its terms forbid scraping. Licensed paid feeds exist, for example Sportmonks' xG
   add-on (about EUR 29 a month and up). Choosing one is a purchase decision for Amyn.
4. **The free improvement in hand: fit an xG proxy on football-data's shots, shots on target and goals.** This is
   the same source and refresh the splice already reads. On held-out 2025-26 it tracks Understat at r=0.80 with
   MAE 0.42, against 0.63 and 0.79 for the raw goals row the splice writes today. The weights, fit on the 2024
   season:
   `xg = -0.142 + 0.075*shots + 0.070*shots_on_target + 0.296*goals`.

## Proposal

- **A. (do now)** Add the fitted shots proxy to the splice as a second, default-off mode, so each missed match
  writes the proxy instead of goals. Re-run the #845 backtest arm (1X2 log loss on the outage matches, leak-free)
  and compare that mode with today's goals splice. Load it only if it beats goals: through a window, with a LOAD
  YES, because it moves big-5 ratings.
- **B. (Amyn's call)** A licensed xG feed, so the big 5 stop depending on scraped sites at all.
- **Not recommended:** forging FotMob's signed requests.

## Scripts

These are read-only and were run on the fleet's own CSVs, at nice 19.
- `C:/SyndicateProd/soccer_owner/xg_alt/compare_fotmob_understat.py`
- `C:/SyndicateProd/soccer_owner/xg_alt/shots_proxy.py`

Joins: same league, same calendar date, same final score, and unique. 653 FotMob matches were ambiguous and 665 had
no partner; both groups were dropped.

## Side finding: the soccer live moneyline cell

Soccer live moneyline rows priced at a 10 pp or larger gap lose to the market. Each game is counted once per bucket,
using its first priced row there; ledgers 10-01..12-06, finals from match_box.

| gap bucket | games | Brier, model minus market (95% CI) |
|---|---|---|
| under 10 pp | — | −0.0015 / −0.0024, both CIs span 0 |
| 10-20 pp | 768 | +0.0131 ± 0.0090 |
| 20 pp and up | 495 | +0.0348 ± 0.0224 |

Script: `C:/SyndicateProd/soccer_owner/h2h_gap_cells.py`.
