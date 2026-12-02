# Suggested-set forks F3 / F1: what they actually measure (2026-12-02)

Lane `syndicate-decision-engine` (owner), session 3ad51ed8, project thread "Syndicate Oversight"; user "proceed"
(12-02 11:32 AM CST) on the owner-view follow-up. Read-only: fleet `reports/intelligence/decision_records/<date>.json.gz`
(the latest build of each date; copies in `C:\tmp\de_f13`, scripts `an2.py` / `an3.py` there). Betting change: no.

## Definitions (code, `syndicate/features/shared/decision_agreement.py`)

- F3 `_sim_opposes` (line 55): `p_model < p_market` on a suggested row. Any strict inequality counts, with no tolerance.
- F1 (line 128): a venue quote's `ev_net_pct_at_market < 0`. That EV is priced at **p_market**, the consensus fair
  (`decision_record._quote_for`), not at `p_decision`.

## Readings (latest build per date)

| date (build) | suggested | with model | model == market (<0.1 pp) | F3 count | F3 of them model==market | F3 real | non-zero model shift | best book is a venue | venue quotes EV >= 0 |
|---|---|---|---|---|---|---|---|---|---|
| 11-27 | 32 | 21 | 2 | 10 | 2 | 8 | 0 | 0 | K 1/10, P 2/11 |
| 11-29 | 8 | 2 | 0 | 1 | 0 | 1 | 0 | 0 | K 0/2, P 0/5 |
| 12-01 (12-02 05:58Z) | 53 | 34 | 8 | 17 | 2 | 15 | 11 | 0 | K 0/11, P 0/13 |
| 12-02 (17:36Z) | 144 | 117 | 77 | 68 | 44 | 24 | 0 | 0 | K 0/12, P 0/13 |

## What it means

1. **F3 is inflated by ties.** On 12-02, 44 of 68 "sim opposes" rows have a calibrated model probability equal to the
   market fair to within 0.1 pp, so the strict `<` is a coin flip. Real opposition is 24 of 117 (20.5%), not 5 of 9 / 55%.
   Fix shape (agreement report only, not a betting change): give `_sim_opposes` a tolerance and report ties separately.
2. **The suggested set carries no model input.** `blend.model_shift_pp` is 0 on every suggested row on 3 of the 4 dates
   (11 of 53 on 12-01). `DEFAULT_MODEL_WEIGHT = 0.0`, and the model gets weight only from an earned optimizer w*. The
   suggested set is therefore line shopping: the best sportsbook's price against the consensus fair. This is by design
   (record agrees with the board 98.6%), but it is what the F3 column is really reporting.
3. **F1 at 100% is expected, not a money leak.** The best bettable book was never Kalshi or Polymarket (0 of 237
   suggested rows). Because the edge is a sportsbook's price, the same line at a venue is at or below the fair, so EV at
   the venue is >= 0 on 0 of 49 venue quotes on 12-01/12-02 (3 of 21 on 11-27). The suggested set cannot be
   traded at +EV on our venues; live venue orders do not come from it (`plan_requires_suggested` on every venue
   destination).
4. **New today, unexplained: NBA model probability collapsed onto the market.** Rows whose `p_model` equals `p_market`
   to within 0.1 pp: `nba game nba_smart_sim_draws` 9 of 132 (12-01 build) -> **834 of 1,124** (12-02 17:36Z);
   `nba prop nba_smart_sim_ladder` 207 of 320 today. `ncaab game college_pregame_sim` is 429 of 429 / 103 of 109 on both
   days (looks structural). No NBA game cell for full-game pregame is in `model_cell_calibration.json`, so the display
   calibration does not explain it. No code under `syndicate/` or `pipeline/` loaded between the two builds (the 14:09Z
   ff was ff-only: no role restart, so the refresh-worker that builds the records runs the same code). NOT root-caused. Next: read `model_probability_raw` / `calibration_method` /
   `projection.model_probability` on the NBA board rows for 12-02 vs 12-01, starting at
   `layer2_board.py:2840` (`p_raw = explicit if explicit is not None else fair + edge`). A row with no explicit
   probability and a 0 edge reads as model == fair.
