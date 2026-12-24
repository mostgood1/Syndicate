# G5 was earned by a pricing version that has been replaced; the reads are rewritten (evaluation owner, 2026-12-24, read-only, betting change no)
Supersedes the "G5 on NEW games" rule in `findings_2026-12-24_ncaaf_g5_regrade.md`, written BEFORE any game it now counts has been graded. Also supersedes that file's "cause not identified" (the college football owner's PR 402 named it; checked independently below).

## 1. PR 402's claim holds, from the raw ledger (`scale_check.py`)
Same population as PR 394 (strict, quote <= 30 s, gap >= 10, one row per game/line/score, game bootstrap, seed 7). The v7 ledger carries `prob_scale` and `model_home_win_prob_unscaled`.
| era (ledger evidence) | games | served prob | engine's own (unscaled) prob |
|---|---|---|---|
| before 11-14, nothing scaled | 239 | **+0.0569 [+0.0313, +0.0813]** | same |
| 11-14..12-05, `prob_scale` 2.48 | 188 | **-0.0290 [-0.0485, -0.0087]** | -0.0017 [-0.0433, +0.0401] |
| same era, gap picked on the UNSCALED prob | 193 | served -0.0142 [-0.0249, -0.0027] | unscaled **+0.0040 [-0.0196, +0.0293]** |
| 12-15 on, `prob_scale` 1.0 (current) | 16 | +0.0065 [-0.0271, +0.0383] | same |
The selection check matters: picking the gap on the unscaled number, the engine's own probability is at parity (+0.004), not better than the market. The record G5 carries (204 games, "beats the market") is the 2.48 shrink working out of sample on the over-confident engine, not skill. My earlier candidate list (alias join, lane-age gate, season phase) is withdrawn. NCAAF ledger rows show `prob_scale` 2.48 on 12-04 and 12-05 and 1.0 from 12-15; there are no NCAAF games between, so the ledger cannot date the switch. The register (BC-093, `SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION=on` + `SYNDICATE_LIVE_TOTALS_PROB_SCALE_NCAAF=1`, #835) says it loaded 2026-12-08 08:41:18Z; the coordinator's note says 12-12. Immaterial to the games, but one of them is wrong. I cannot tell from the `total_cal` field whether #835's calibration is visible (it is null on every row).

## 2. How many games the current pricing will have
Current version = rows with `prob_scale == 1.0` (12-15 on). 16 games are graded so far (12-15..12-23); I have SEEN their result (above), so they are excluded from the read: **only games dated 2026-12-24 on count**.
FBS games on ESPN's schedule 12-24..01-04: 26 (12-24: 2, 12-26: 5, 12-28: 2, 12-29: 3, 12-30: 3, 12-31: 4, 01-01: 3, 01-02: 4); the ledger priced 16 of the 18 completed 12-15..12-23 (89%). Expected counted games: **about 23 at the 01-05 read; about 25 to 28 at 01-20** (2 more listed in January, plus the semifinals and final, not yet on ESPN's schedule).
Power: with 188 games the interval half-width was 0.02; at 25 games it is about 0.055 Brier and about 15 points on hit - fair. So the new reads can only catch a large effect either way.

## 3. The rewritten rule (G5, NCAAF full-game live totals, gap >= 10, quote <= 30 s, strict)
- Population: ledger rows with `prob_scale` == 1.0 (or absent), games dated >= 2026-12-24; ESPN finals with the matching fix; report `finals_unmatched` (> 10% voids the read).
- Reads: interim **2027-01-05**, final **2027-01-20**. Numbers only at the interim.
- KEEP the green: >= 20 games AND Brier-gap CI upper < 0 AND hit - fair CI lower > 0 (both).
- REVOKE: >= 15 games AND (Brier-gap CI lower > 0 OR hit - fair CI upper < 0).
- Anything else is UNDETERMINED, which is the likely outcome at about 25 games, and the green stays unconfirmed for the rest of the season.
- **Recommendation to the live-rail owner (its call): do not show G5 green on today's evidence.** Its green is the old mechanism's record; the current mechanism has 16 games and no record. Show it yellow with "unproven under current pricing" until KEEP.
- Independent of the verdict: the 11-14..12-05 record must not be cited for current pricing.
`strict_live_cells.UNCONFIRMED` already forces G5 and the NCAAF totals cell to not-pass; its reason text now says this.

## 4. Other rail greens and Bet slip rules graded on a pricing version that has since changed
Method: `rules_by_pricing_version.py` re-grades each rule from the raw ledger (strict, quote <= 120 s, loose finals; one row per game/line/score; game bootstrap) before and after the changes in `.syndicate/betting_changes.md`. Approximate rule filters (the "first sighting" part of G1 is not reproduced): a proxy, not the feed's number.
| rule | split at | before | after | verdict |
|---|---|---|---|---|
| G1 NCAAB totals (gap 10, quote <= 30 s) | 12-08 (BC-101 #816 spread-only refit, BC-124 totals without anchor, BC-123, BC-095) | -0.0101 [-0.020, -0.000], 913 games | -0.0225 [-0.038, -0.004], 282 | holds, stronger. BC-017/030/048 (11-17/18) are before both |
| Y NCAAB totals (30 < quote <= 120 s) | 12-08 | +0.0060 [-0.006, +0.017], 933 | -0.0151 [-0.032, +0.002], 261 | before did NOT beat the market; after leans better but not yet significant. It was labelled on the earlier record |
| Y WNCAAB totals (gap 10, quote <= 30 s) | 12-08, 12-22 (BC-097 anchor, BC-129 venue anchor, BC-130 quarter offset) | -0.0040 [-0.026, +0.019], 212 | 12-08..12-21 -0.0189 [-0.040, +0.003], 180; 12-22..12-23 -0.0577 (29 games) | the green's own record is older than what prices it now; the current mechanism is better, not worse |
| **Y NHL moneyline (gap 10, quote <= 120 s)** | 11-24 (BC-067/069), 12-08 (BC-096 intermission resume, BC-103 period lines) | 11-24..12-07 **-0.0285 [-0.051, -0.002], 63** | 12-08..12-23 **+0.0201 [-0.009, +0.052], 78** | **the one that does not carry over:** its pass sits in the old window, the version since 12-08 is at parity or worse |
Bet slip rules: the Bet slip reads the same strict cells and rail rules (`bet_slip.py` -> `cell_grades.grade_for`, reader default off), so the same list applies. I did not enumerate Bet slip's own static rules.
Caveats: unmatched finals (NCAAB 224 of 1,815 events, WNCAAB 65 of 555, NHL 23 of 308) are not random; the NHL read is 78 games; before/after splits are by date, so any slate effect rides along. Not checked: the rule windows the rail text quotes, only the 28-day strict windows; soccer and NBA rail rules.

## 5. Follow-ups (coordinator 16:48Z and 16:57Z)

### 5a. When did #835 (G5's pricing change) load: 12-08 or 12-12? **12-08.**
`todo.md` #835: "LOADED 2026-12-08 08:41:18Z (2:41 AM CST) as 12-08 window item H (#835 alone)"; `betting_changes.md` BC-093 says the same; `deploys.md` 2026-12-08 08:39:54Z. **12-12 is the date of the post-load CHECK** (Army-Navy, task `ncaaf835-postload-armynavy-1212`, "MET: anchored on 101 of 101 live ticks", all three roles on `SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION=on` + `SYNDICATE_LIVE_TOTALS_PROB_SCALE_NCAAF=1`). The wrong record is "replaced in the 12-12 load" (the coordinator's relay, from PR 402's text); PR 402 and any note repeating it should read 12-08. The ledger agrees but cannot date it (no NCAAF games 12-06..12-14).

### 5b. Forward reads, written before any counted game is graded
Common rules: STRICT rows (state not newer than quote), one row per game x line x score, ESPN finals with the matching fix (`finals_unmatched` > 10% voids a read), game-clustered bootstrap (2,000, seed 7), ledger dates >= 2026-12-24 only. The games I have already seen (through 12-23) are excluded. PASS bar = the registered strict bar: Brier-gap CI upper < 0, leave-one-date-out < 0, >= 60 games, >= 5 dates.
- **NHL moneyline (`Y_nhl_h2h`: gap >= 10, quote <= 120 s).** Take the NHL owner's grade as the baseline (before 12-08 -0.0248 [-0.0441, -0.0049] over 126 games; since +0.0065 [-0.0268, +0.0398] over 85; the drop is not significant, +0.031 [-0.006, +0.072]). NHL plays no games 12-24..12-26 (break), so the first counted game is 12-27. The rule yielded 85 games in 16 days (about 5 a day), so 60 games arrive around **01-08**. **Read 2027-01-12** (or the first day with >= 60 games on >= 5 dates, whichever is later). PASS = the bar; DROP the trial = CI lower > 0 at >= 60 games; otherwise it stays "on trial". Untested causes of the drop (the NHL owner's list): the 12-07 shown-edge shrink, the 12-08 fresh-quote switch, higher model coverage: a forward read cannot separate them; it only says whether the rule works now.
- **NCAAB totals, 30 < quote <= 120 s (`Y_ncaab_totals_q120`: gap >= 10).** Before 12-08 +0.0060 [-0.006, +0.017] (933 games: it did not beat the market); since -0.0151 [-0.032, +0.002] (261). About 16 games a day, lighter over Christmas week, so 60 games by about **12-31**. **Interim read 2027-01-05, final 2027-01-12** (the date the college basketball owner registered for its new-game rules). PASS = the bar; DROP = CI lower > 0 at >= 60 games; otherwise it stays "not certified".

### 5c. The rest of the audit
- **My NHL/NCAAB proxies were the feed's own filters** (gap >= 10 and the quote cap; the feed's `first`/`repeat` sighting logic only matters for G1, which I did not re-grade by sighting). The NHL owner's real-rule grade (+0.0065, 85 games, vs my +0.0201, 78) agrees in sign and in "not significant"; theirs is the number to use. My 78 vs 85 games is the matching difference.
- **Bet slip static rules** (`bet_slip.RULES`, with the slip's own forward record `record.json`, picks logged from 12-08 (NHL), 12-11 (NBA) and 12-15 (NCAAF), so already on the current version):
  | rule | record cited | pricing version since | forward record (slip, 12-24 16:49Z) | state |
  |---|---|---|---|---|
  | L_ncaab_totals_first / _2h | Brier -0.033 / -0.029, 11-05..12-02 | 12-08 batch (BC-101, 123, 124) | holds or improves (section 4, -0.0225 after) | leave |
  | L_ncaaf_totals | Brier -0.040 over 112 games (11-05..12-02) | **#835 replaced the k 2.48 scale on 12-08** | no record under current pricing | the G5 hold (live rail owner's switch) |
  | P_ncaaf_ev5_8 | CLV +1.34 pts, z 3.5, 32 bets (tournament discovery to 12-06) | BC-084 (12-05 neutral-site pregame average), BC-090/091 (12-08 cell calibration) | **21 picks, 15 games: CLV +0.02 [-0.74, +0.77], ROI +18% [-35, +71] on 13 graded** | **proof not confirming**; still `lean`. The cell tournament drops a survivor after 28 days without confirmation (about 01-03); the slip's own leave rule is "loses beyond noise", which this has not. Flag for the decision engine |
  | P_nhl_assists | CLV +2.78, 85 bets (11-06..12-05) | **BC-104 (12-08 NHL props season-average blend)** | 619 picks, 89 games: CLV +1.08 [+0.76, +1.40], **ROI -12.3% [-21.2, -3.4] on 609 graded** | already `dropped` by the slip. The new version kept some CLV, lost money |
  | S_/M_ sheet value (NBA, NHL, NFL) | sheets 11-13..12-07 | NBA BC-028 (11-17), BC-098 (12-08 exact-target calibration); NHL BC-104 | NBA S: 65 graded, ROI -3.9% [-28, +20], CLV +1.68 [+0.55, +2.81]; NHL M (paper): 47, +14.2% [-13, +42], CLV +4.16; NFL S: 26, -5.7%, CLV +0.91 [-1.4, +3.2] | all shadow/paper or lean on a record that is on the current version already |
- **Soccer and NBA:** neither has a live rail green or a live Bet slip rule, so there is no live record graded on a replaced version. NBA has pregame sheet rules (row above) and one pricing change on the live side (BC-060 live total anchor, 11-24) with no rule to carry it; soccer has none. Rail greens are only NCAAB totals, NCAAF totals, and the probation list (NCAAB q120, WNCAAB totals, NHL moneyline).
- **Not done:** I did not read the rail text's own windows ("since 11-19"), only the 28-day strict windows; G1 was not re-graded by first/repeat sighting.
