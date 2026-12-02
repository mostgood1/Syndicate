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
4. **RETRACTED `[12:05 PM CST]`: "NBA model probability collapsed onto the market today".** The 9 of 132 baseline was
   the 12-01 slate's FINAL build (05:58Z 12-02), which runs after the games and holds few pregame NBA rows, so it was
   compared with a midday pregame build. The like-for-like reading is the last pregame record per line
   (`<date>.pregame_lines.jsonl.gz`, `last`). On it, `nba game nba_smart_sim_draws` has model == market within 0.1 pp on
   1,745 of 2,179 (11-24), 1,703 of 2,169 (11-28), 2,793 of 3,539 (11-30), 3,111 of 4,052 (12-01) and 1,795 of 2,851
   (12-02 so far). `nba prop nba_smart_sim_ladder` is about 65% every slate (671 of 955 ... 610 of 922). The pattern is
   **structural since at least 11-24**, so the 11:41 AM CST web reload (#140) and the default-off basketball engine
   change are exonerated. `ncaab game college_pregame_sim` is at or near 100% on every slate read.
   **ALREADY KNOWN, by design `[12:15 PM CST]`.** `engine_experts.py:139-146` (measured 2026-11-10): "the pregame margin
   distribution is anchored on the market's spread, so P(cover) at the market's line IS the market". The engine learner
   already refuses such rows as `model_anchored_to_prior` (`ANCHOR_TOL` 1e-5, line 378). The basketball owner read the
   producers on 12-02 (0 of 11 raw totals on the market, the same back to 11-28), which fits: the sim's own centre is
   off-market, and the per-line probability is re-centred on the market line downstream. Nothing new happened.
   **Sized on it?** Not through the DecisionRecord: `model_shift_pp` is 0 on every anchored row (w_model 0 by
   `DEFAULT_MODEL_WEIGHT = 0.0` or an unearned w*), so `p_decision` = the market. Staking derives
   `model_probability = fair + model_edge_pct/100` (`staked_probability_profile.py:17`), and an anchored row's model edge
   is about 0, so it carries no model stake. The suggested set's EV on these rows is the sportsbook price against the
   fair (item 2). Not separately measured on settled orders in this read.
   The real gap is in the agreement report: F3 counts these anchored ties as "sim opposes" (item 1).
