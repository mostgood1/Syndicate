# NHL live model vs the line: the first graded reading (2026-12-03)

Read-only. No lane holds code here; this is idle work for the NHL area, written up for the
`nhl-owner` lane and the `live-rail` owner (who owns `scripts/live_edge_accuracy.py`, todo `#882`).
Betting change: no.

## What was run

- Fleet NHL ledgers `~/syndicate-prod/data/nhl_source/data/live_gameline_ledger/live_gameline_ledger_<date>.jsonl`,
  2026-11-17..12-02 (14 files; 11-20 and 11-26 do not exist), copied read-only to `C:\tmp\nhl_edge_1203\ledgers\nhl`.
- `scripts/live_edge_accuracy.py` at origin/main `24df16725` (PR #137 merged 12-02 added the NHL finals path):
  `--sports nhl --start 2026-11-17 --end 2026-12-02`. Outputs: `C:\tmp\nhl_edge_1203\out.md`, `out.json`, `flags.jsonl`.
- Before PR #137 every NHL flag read `ungraded:no_finals_source_for_sport` (findings_2026-12-01_live_edge_accuracy.md).

## Result

209 flags on 111 games, all 209 graded (moneyline only; the NHL live model publishes no totals or puck-line
distribution, by design, `nhl/live_resim.py:61-80`).

The tool's headline reads **MODEL BEATS LINE, OVER-CONFIDENT: hit - fair +3.8 pp [+1.8, +6.0]**. That headline
is an artifact of the flag unit and does not show skill:

- **98 of 111 games flagged BOTH sides** of the moneyline (home at one tick, away at another). For such a game the
  two hits sum to exactly 1, and the two fair probabilities, taken at different times, sum to 0.966 on average. So
  each pair contributes about +3.4 pp in total (about +1.7 pp per flag) of "hit - fair" with almost no variance.
  That is why the pooled CI is ~2 pp wide on 209 coin-flip outcomes (a binomial alone is about +-6.8 pp).
- Counted once per game (the first flag): **hit - fair +4.4 pp [-4.5, +13.2], n 111. No edge shown.**
- Model over-confidence is real: the flagged side's model probability averages 0.554 against a 0.522 hit rate
  (hit - model -3.2 pp [-5.1, -1.2]).
- Slices (game bootstrap, all flags): away +11.1 [+1.1, +20.3] (n 105), home -3.5 [-12.6, +6.2] (n 104);
  underdog +8.3 [+0.4, +16.1] (n 111), favourite -1.3 [-9.5, +7.7] (n 98). Each of these still carries the pairing
  problem in part, so none is a finding yet; they are candidates for a pre-registered forward test.
- The edge buckets: 12 pp+ reads +22.7 [+6.0, +39.2] on 23 flags / 22 games (calibrated). 3-5, 5-8 and 8-12 pp
  show no edge.

## Why both sides get flagged: the live model runs 200 sims

Every one of the 209 flags has `sims_run` 200. At p = 0.5 that is a Monte Carlo standard error of 3.5 pp, larger
than the 3 pp flag threshold. So most 3-8 pp "edges" are inside the sim's own noise, and the model's number
crosses the line in both directions as it re-draws. In the 98 paired games the median gap between the two
opposite flags was 26 min (p10 3.6 min), and 16 pairs had the same score and period at both flags.

## What follows (none of it is built)

1. **For `live_edge_accuracy.py` (live-rail owner, `#882`):** the ML cells understate their CI wherever both
   sides are flagged. Measured on the 11-17..12-01 flags: NBA ML early 75% of lines, NCAAB ML early 47%, WNCAAB ML
   early 48%, NBA spreads early 24%, NCAAB spreads early 33%. The NCAAB totals closing headline (+10.8 pp) is NOT
   affected: 4% of its lines are two-sided. Suggested fix: report a first-flag-per-line view (or bootstrap per
   line with the pair's net), and print the two-sided share per cell.
2. **For NHL (nhl-owner):** an NHL flag threshold below ~2 x the sim SE (7 pp at 200 sims) grades noise. Two
   options: raise the NHL live tick's sim count, or have the rail rule require |edge| > k x SE for the sims run.
   Either changes what the NHL rail flags; if NHL live bets follow the rail, it is a betting change (default off,
   window, LOAD YES).
3. Re-grade weekly per `#882`, first-flag-per-game, and pre-register the away / underdog lean before reading it again.
