# Live rail for NFL and college football before the weekend (live-rail owner, 2026-12-24, read-only, betting change no)

Sources: fleet `evaluation/cell_grades/cell_grades_latest.json` (12:45Z, mode SHADOW), `strict_live_cells.json` (11-26..12-23), the 12-08..12-21 ledgers graded on ESPN finals.

**NFL.** Live NFL rows can show a model-vs-line gap only on MONEYLINE: spreads and totals are not priced live (12-20: 1,606 of 2,214 full-game rows `no_distribution_for_this_market`, 321 more `prob_interval_swamps_edge`).
The strict live cells have 0 games for NFL totals, spreads and h2h (`< 20 games`), and the 28-day scorecard cells are PARITY with `coverage_limited` (h2h: 44 games over 2 dates). No NFL live green exists in the rule lists, and none can earn one yet:
a NFL live row has NO track record to show. State age on the 49 graded NFL flags: median 92 s, 31% older than 120 s. What the rail should say about a NFL moneyline gap is "no graded record", which the tier already reads as not green; nothing to change before Sunday except not to read a NFL gap as proven.

**College football.** The one live green is G5 (NCAAF totals, gap 10+, quote 30 s or less; record on the rail: Brier -0.040 over 112 games, 11-05..12-02, "short record"). Where the grades disagree:
- strict live (11-26..12-23): totals Brier diff -0.0196 [-0.0338, -0.0049], 41 games / 5 dates (the pass needs 60 games), so UNPROVEN, pointing the right way.
- scorecard (28 d): PARITY (Brier skill -0.008 [-0.024, +0.008], 65 games, `overstated`).
- registry static table: **PROVEN_LOSES** for ncaaf|totals|full|live. This is a hand-kept table, not a measurement, and it contradicts the other two. If the rail's shared grade is switched to ON (it is SHADOW), G5 would be revoked on this alone.
- my 12-15..12-21 re-grade on ESPN finals (10 bowl and playoff games; flags at gap 10+, quote 30 s or less): hit minus fair +13.4 pp [+3.7, +23.9], 150 flags. Same direction as G5, on 10 games, so only a consistency check.
- State age on NCAAF flags: median 93 s, 38% 120 s or older (same shape as college basketball).
Recommendation: leave G5 as it is for the bowl weekend (it is labelled short-record and small), tell the evaluation owner the registry's static PROVEN_LOSES row for NCAAF live totals is stale against 41 strict games, and do not switch the shared grade to ON before that row is reconciled. NCAAF spreads: no green, no edge (-2.5 pp, 10 games).
