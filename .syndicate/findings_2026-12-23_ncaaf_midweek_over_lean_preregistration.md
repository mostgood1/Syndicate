# NCAAF prop midweek over-lean: forward PRE-REGISTRATION (written 2026-12-23 before the first bowl of 12-23 kicks off)

Lane ncaaf-props-owner. RECORD-ONLY: no code, no board change, no env, no odds pull. Source: `findings_2026-11-29_fair_price_v2_football_overlean.md` section 3 (NCAAF overs trail their fair by -8.4 pts [-13.2, -3.2] in the 11-13..11-27 holdout, concentrated in midweek games; overs -18.1% ROI, unders +11.7%; holdout 85 games).

## Hypothesis (H-mid)
On NCAAF lined player props (yards, receptions, passing TDs/attempts; two-sided primary rows) in non-Saturday games, the OVER side underperforms its fair/model probability, the UNDER side beats it; Saturday games show no such gap.

## Why the bowls are the forward test
The weeks the lean was found in (11-13..11-27) are seen. Bowls are almost all midweek: 12-23, 12-24, 12-26..12-28 (14 listed games) plus the 1-01/1-19 slate. Nothing from them has been read.

## Read (after the last bowl of 12-28, one time; a second look only after the 1-01 slate)
- Population: official NCAAF cheat-sheet reconcile rows (`cheatsheets/.reconcile_cache/parts/<date>__ncaaf__*.jsonl`, graded, `kind=prop`, `fm`/`mp` present) with kickoff 12-23..12-28; MIDWEEK = kickoff not Saturday (Central). Control = the Saturday 12-26 and 12-27? games, if any.
- Statistic per side: (actual hit rate) - (mean `fp`, the fair prob of that side); and ROI at the shown price. Game-clustered bootstrap 95% CI, 2,000 reps. Voids (DNP) excluded, counted.
- Pre-stated bar: H-mid is CONFIRMED only if overs' excess is < 0 with CI upper < 0 AND unders' excess > 0 with CI lower > 0 on >= 40 midweek games. If midweek games < 40, "no verdict, carry to the 1-01 slate".
- If confirmed: propose a midweek over adjustment, default off, to the NCAAF props lane and the fair-price owner (it is a betting change: window + LOAD YES). If not: close the lead.
- Per cell only: by market, never a market-wide drop.

## Access
Parts before 12-06 are permission-denied on the laptop; the 12-23..12-28 parts will be written after the move and are readable. Same files exist on the frozen old fleet copy only through 12-21, so this read uses the laptop.
