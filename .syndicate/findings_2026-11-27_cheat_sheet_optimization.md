# FINDINGS: cheat-sheet optimization program, reading 1 — where the sheets lose, and the one defect behind the best section's collapse

Lane `cheat-sheet-optimization` (session eda3ffd5), todo `#862`, 2026-11-27. User: "i need a session dedicated to
optimizing the cheat sheets across all sports and continuing to refine the data/cheat sheets for success. Most of them
are currently losing." Read-only on the fleet: every read ran `nice -n 19` on `~/syndicate-prod/data/cheatsheets`
(fleet checkout `8455f25c0`), and there was no odds fetch and no write. Scripts:
`C:\Users\tempadmin\AppData\Local\Temp\claude\759cfbca308a6e00\eda3ffd5-0d27-44c4-9c85-2b653a3fccfe\scratchpad\`
(`cs_study.py`, `cs_diag.py`, `cs_diag2.py`, `replay_nba_matchup.py`; outputs `*_out.txt`).

## What the numbers rest on

- **Featured bets:** `<sport>/<date>.postmortem.jsonl`, official days 2026-10-15..11-26, decided bets only: **7,639
  bet-lines**. Sections by the version each sheet was stamped with: v1 29 dates (10-15..11-12), v3 12 dates
  (11-13..11-24; 11-13 is mixed v1/v2/v3 by build), v4 2 dates (11-25..11-26).
- **Population:** every graded row of each day's final sheet (`rows`, graded via `<date>.reconciled.json`), **28,861
  rows**: fit window 10-15..11-12 20,564, holdout 11-13..11-26 8,297. The holdout is the window AFTER the 11-13 rule
  change, so the 11-13 assessment never saw it.
- ROI = 1 u at the sheet's best price. Excess = y − `check.p_market` (the fair the sheet shows). 95% intervals: bootstrap
  over GAMES (`review_cheat_sheets._boot_ci`).
- Per-sport coverage: NBA, NHL, NFL, NCAAF, NCAAB, soccer run through 11-26; WNBA (7 games) and MLB (10 games) ended in
  October and are readings only.

## 1. The record (official, featured)

Overall featured: 3,868-3,726, **−196.1 u, −2.6%** (`record.json` 11-27 06:55 CT). By section and rules version:

| section | v1 (10-15..11-12) | v3 (11-13..11-24) | v4 (11-25..26) |
|---|---|---|---|
| Consistency | +2.0% [−2.3, +6.5] (1,586) | −4.5% [−12.3, +2.9] (643) | −19.9% (76) |
| Hot streaks | +2.8% [−2.0, +8.2] (1,346) | −1.5% [−8.5, +6.6] (546) | −23.0% (63) |
| Matchups | +2.4% [−3.9, +8.1] (1,031) | −5.1% [−17.2, +8.2] (246) | −11.4% (33) |
| Value | −5.2% [−12.5, +2.3] (871) | +2.6% [−13.1, +17.9] (202) | +12.9% (27) |
| Sim vs the line | — | −3.5% [−10.0, +2.9] (822) | −13.8% (108) |
| Syndicate picks | −3.5% [−9.3, +2.1] (1,441) | −2.8% [−12.5, +6.4] (483) | −11.8% (75) |
| Skater vs goalie | −7.0% [−14.7, +1.1] (564) | −1.7% (65) | 0-4 |
| Defenders on his targets | −9.9% [−28.7, +4.8] (128) | −12.4% [−29.5, +5.3] (63) | −17.1% (22) |

(Picks and price plays are combined here; the review splits them.) Every section is within noise of ROI 0 in every era
except where noted below. The loss is broad and shallow, roughly the vig: the sections pick bets priced near their fair,
and outside a few signals their selection adds nothing beyond the price.

By sport since 11-13 the deepest holes are NFL (Consistency −16.5% on 97, Hot streaks −17.4% on 89, Sim vs the line
−30.0% on 45 in v4, Defenders on his targets −12.4% on 63) and NBA Syndicate picks −18.8% [−35.8, −1.7] (139), the one
cell beyond noise.

## 2. A DEFECT: NBA Matchups and NBA defender matchups lost their evidence

NBA Matchups was the one section that beat the price before 11-13: **+20.6% [+4.0, +37.7], 142 bets / 43 games**
(excess +10.2 pts); WNBA +18.6% [+8.3, +30.1]. Since 11-13 it has featured about 7 NBA bets in 12 days.

**Measured:** NBA primary sheet rows with 3+ meetings vs the opponent: **348 in the fit window, 14 in the holdout**. By
date: 30-62 a sheet on 10-23..11-10, then 2-10 a sheet from 11-13 (11-24: 0 of 228 rows carry `vs_opponent`). NBA
defender matchups (`pvp`): 172 rows on 11-10, 0 on 11-24.

**Cause** (code + data, both read 2026-11-27):

1. `prop_evidence/basketball._matchup` takes the opponent from the sim's player row when the player is found in
   `cards_sim_detail` (`opponent = _code(sport, player.get("opponent"))`), and from the box-score team codes otherwise.
2. **The NBA engine's `cards_sim_detail` player rows carry no `team` and no `opponent`**: every NBA file read, 10-03 /
   10-31 / 11-01..11-27 (32 keys a row, neither present). The WNBA engine's rows carry both (09-30, 10-09, 10-31), and
   so does the production-sliced WNBA fixture every basketball evidence test reads, so the tests stayed green.
3. So for every sim-found NBA player the opponent was `''`, the meetings filter ran on nothing, and with no opposing
   advanced-stats row either the WHOLE MATCHUP layer went absent. The sheet row's `opponent` then fell back to the
   card's full team name ("Philadelphia 76ers"), which `nba/defender_matchups.team_code` cannot match to a roster, so
   no defender line was built either.
4. Before ~11-11 most NBA players were NOT found in the sim (11-10: 67 of 300 sheet rows had a projection) and took the
   box-score path, which works. Lane `nba-prop-engine-name-join` (11-10..11-14, a correct fix) raised that to 218 of 224
   (11-11), and the evidence vanished with it. The pattern on the sheets is exact: on 11-10, rows with a projection have
   a full-name opponent and no `vs_opponent`; rows without one have a tricode and do.

**Fix** (`_matchup`, built 2026-11-27): when the sim row names no opponent, take the GAME's other tricode
(`away_tri` if the player's side is home, else `home_tri`), and his own team the same way; a row that names its opponent
keeps it (the WNBA engine). Tests `tests/test_prop_evidence_basketball_sim_opponent.py`: the real fixture's sim rows
with `team`/`opponent` stripped (the NBA shape) — 5 of 6 fail on the old code, all 6 pass on the fix; the 13 existing
basketball evidence tests pass. Display only: the MATCHUP layer feeds the sheet, the board's "Matchup:" sentence and
Ask's text; no pricing, staking or placement path reads it (`git grep` 11-27).

**Fleet replay, old vs fixed `_matchup` on served NBA sheets** (primary rows of each sheet, evidence rebuilt today
from the fleet's data root under each version; read-only, nice 19; finished ~1:20 PM CST 11-27):

| NBA sheet | old: MATCHUP layer filled | fixed: filled | fixed: 3+ meetings | fixed: strong (3+, >= 2/3 on this line) |
|---|---|---|---|---|
| 11-25 | 2 of 158 | 158 | 106 | 36 |
| 11-24 | 0 of 149 | 149 | 107 | 36 |
| 11-20 | 0 of 163 | 162 | 126 | 39 |
| 11-10 | 0 of 172 | 172 | 122 | 39 |

The falsification bar (fixed 3+ meetings at least ~10x the old code's 2 on 11-25) is MET: 106 vs 2. "Strong" is the
Matchups admission rule, so the section has ~36-39 candidates a sheet again (it shows the top 25). The 11-10 sheet as
BUILT had 174 rows with a record because its day's sim found few players then; rebuilt today, the sim finds them all,
so the old code now gives that sheet nothing either. The resolved opponent was one of the game's two teams on 641 of
642 rows; the one exception (11-10) is traced below.

**The exception, traced:** 11-10 Josh Hart points, MIL @ NYK (7:40 PM ET), resolved opponent CLE. `_find_player` tries
the board date, the tip's Eastern date, then the tip's UTC date (11-11). His game was not in the 11-10 sim file, so he
was found in the 11-11 file, in the Knicks' NEXT game vs CLE. The old code ignored that row's (absent) opponent, so the
wrong game never showed; the first fix would have printed "vs CLE" on a Bucks game. **Guard (second commit):** the sim
game lends its tricodes only when its two teams are this prop's two teams by canonical name (`_sim_game_is_this_game`;
an unplaceable game counts as NOT this game); otherwise the box-score path decides, as for a player with no sim row.
Test `test_a_sim_row_from_another_game_does_not_lend_its_opponent`. The same fallback also hands such a prop the next
game's projection, minutes and game sim in the other layers: recorded as a lead (`leads.md` 2026-11-27), not this lane's.

**Guarded replay** (same script, ~2:10 PM CST 11-27): 11-10 old 0 / fixed 172 of 172 filled, 3+ meetings 122, strong 39, wrong opponent **0** (Josh Hart now resolved by the box path); 11-25 old 2 / fixed 158 of 158, 106, 36, wrong opponent 0. The guard costs no coverage on either sheet.

## 3. What did and did not persist after the 11-13 rule change (population, primary featurable rows)

| reading | fit 10-15..11-12 | holdout 11-13..11-26 | persisted? |
|---|---|---|---|
| NBA fair lean, overs (excess) | −4.0 [−6.8, −1.5] (2,077) | −0.7 [−4.3, +2.7] (1,057) | **no** — the NBA over-lean is gone (matches lane `prop-fair-side-lean`'s forward read 11-27: −0.29 [−2.15, +1.59]) |
| NBA sim edge ≥ 5%, both sides (ROI) | +6.7% [−0.4, +13.6] (1,021) | +2.3% [−5.4, +9.7] (762) | shrank; its fit edge sat in the UNDERS (+12.0%), i.e. the over-lean |
| NBA sim edge, by size | 5-10% +7.6 / 10-20% +7.7 / 20%+ +5.0 | +6.6 / +1.5 / −2.2 | the section takes the BIGGEST edges first; those did worst in the holdout (a reading, all within noise) |
| NFL sim edge ≥ 5% (ROI) | −4.8% [−11.3, +1.8] (623) | **−12.7% [−22.5, −3.7]** (509) | negative in both; beyond noise in the holdout |
| NFL whole featurable pool (ROI) | −4.0% [−9.0, +1.2] (1,363) | **−11.8% [−19.7, −4.7]** (797 / 30 games) | the NFL fair over-states the shown side by 4.8 pts [−8.7, −1.4] since 11-13: a FAIR problem, not a section problem |
| NCAAF overs / unders (ROI) | +2.3% / −3.1% | **−18.1% [−30.9, −4.8] / +11.7% [+0.6, +23.7]** | a new football over-lean in the holdout |
| L10 hit rate as a predictor (excess, 0-0.3 → 0.8-1.0) | −6.8 → +2.6, monotone | −3.4 → +0.7, flat | **no** — the form signal behind Consistency / Hot streaks faded |
| EV at the best price as a predictor | none (<−5 +3.1 … 2-5 −2.8) | none | never: an off-consensus best price is mostly a stale or informed book |
| one-sided fair rows (ROI) | **−26.3% [−37.1, −14.6]** (424 / 182) | **−32.6% [−52.8, −12.6]** (113 / 39) | **yes, both windows** |
| sim side vs EV side where they disagree | NBA sim side +15.8% vs −19.8% (79) | 19 rows | rare (19 NBA / 14 NFL in the holdout); NOT the cause of NFL's fall |

## 4. Proposals (a person decides; display only — no cheat-sheet rule prices, stakes or places a bet)

1. **Load the NBA evidence fix** (section 2). Expected: NBA rows with 3+ meetings back toward the fit window's ~30-60 a
   sheet, NBA Matchups and NBA defender matchups featuring again; the board's NBA "Matchup:" sentence back on most rows.
   Its own record restarts from the load and is judged at 30+ bets (its prior: +20.6% on 142).
2. **One-sided fair rows never feature** (Consistency, Matchups, player-vs-player), as Sim vs the line already does.
   A line property (how its fair was made), losing −26% / −33% in both windows; today it touches mainly soccer
   (Consistency −19.8% on 18, Matchups −49.5% on 18) and is why soccer's featured record is −17.3% (335). The rows stay
   on "Every prop on the board".
3. **Sim vs the line prints its record since launch beside the pre-launch one.** The header says NBA "+8.0% before
   launch"; since launch it is −4.3% (315). Label, never hide.
4. **Probation verdict for two player-vs-player sections** that trail their fair in both windows: Skater vs goalie
   (−7.0% on 564, then −7.4% on 69) and Defenders on his targets (−9.9% on 128, then −13.6% on 85). Option: keep each
   history as the row's evidence line (it already is), stop featuring them as bet sections.
5. **For the fair owners, not this lane:** since 11-13 the NFL fair over-states the shown side (pool −11.8%), and NCAAF
   overs trail by 7.7 pts. Every NFL / NCAAF section inherits it; route to `fair-price-v2`.

## 5. Changes built in this reading — HELD on local branch `cso-nba-matchup-fix-held` (2 commits: the fix + the same-game guard), not on main

Not on main because an ff of the fleet ships all of main: the push is the user's decision. Both are display only
(`--betting-change no`): the cheat-sheet builder and the review are scripts and load at their next scheduled run after
an ff; the board's NBA "Matchup:" sentence loads at refresh-worker's next restart.

- `prop_evidence/basketball._matchup`: the opponent and team from the sim game when the sim row has none (section 2).
- `scripts/review_cheat_sheets.py`: every featured bet carries its sheet's rules version, and each section prints its
  record per rules version ("by section rules: v1 (from 10-15) …; v3 (from 11-13) …"). The season line mixed days built
  under retired rules: Consistency read season −0.5% while its v3 days were −4.5% and its v4 days −19.9%. Test
  `test_each_section_reports_its_record_under_each_rules_version`.

## 6. Section rules v5 — BUILT (proposals 2-4 of section 4; user 2026-11-27 "Build proposals 1-3 as v5 rules")

The user's 1-3 are this file's proposals 2-4 (the chat numbered them without the NBA fix, which loaded at 20:37:49Z).
Display only, `--betting-change no`. Nothing outside the sheet tools reads a sheet's sections: `cheat_sheet_record`
and the section study re-derive them; play cards select on each row's own verdict; the SGP pools, cross-game parlays
and board picks import only `prop_result_key` / `consistency_posterior` / `board_refusal_text`.

- **One-sided fairs never feature** in a bet section (`cs.sections`, rules >= 5: the bet sections draw from the primary
  lines minus `verdict == "one_sided_fair"`). "Every prop on the board" keeps every row. "Price shopping" keeps them:
  it is a price comparison, not graded as a pick. Hot form (v1 only) is unchanged on v1 days.
- **Sim vs the line prints its since-launch record.** The build reads `cheatsheets/record.json` once per run and stamps
  `sim_edge_record` (official `by_sport.<sport>.sim_edge`, first and last graded day) on each v5 sheet. The page appends
  "Since launch, official sheets Nov 13 - Nov 26: 315 bets (162-153), ROI -4.3% at the best price -- it has not beaten
  the price since launch." A v4 sheet never prints it.
- **Skater vs goalie and Defenders on his targets stop featuring** (`RETIRED_IN_V5`; `RETIRED_SECTIONS` dates them
  2026-11-28). The record keeps their rows as "(retired 11/28)" and drops their "no bets yet" placeholder, as with Hot
  form. The page says where they used to be, with both windows' numbers. The rows keep their `pvp` history, and a
  pick's evidence still cites it (`pvp_point`).
- **A day keeps its rules once a game on it has started** (`build_cheat_sheets.build_rules`). The builder used to stamp
  the current version on every rebuild, so a version loaded mid-day re-judged games already in play or graded. A
  start time it cannot read counts as started. The build prints `keeps section rules v4` when it pins.

**Replay** (fleet, ~3:05 PM CST 11-27). Every official sheet 11-13..11-26 (stamp >= 3; 64 graded sheets) was judged
under v4 and v5 with the worktree code, graded by its own reconciled file, with posted rows pinned as the record pins
them. "Featured" counts a bet once a day:

| scope | v4 | v5 | removed |
|---|---|---|---|
| all featured | 1141-1116, −86.1 u, −3.8% (2,257) | 1101-1068, −75.9 u, −3.5% (2,169) | 40-48, −10.2 u, −11.6% (88) |
| NFL featured | −9.0% (400) | −8.8% (345) | −10.5% (55) |
| NFL Defenders on his targets | 39-46, −13.6% (85) | — | the whole section |
| NHL featured | +2.4% (551) | +1.5% (533) | **+30.4% (18)** |
| NHL Skater vs goalie | 35-34, −7.4% (69) | — | the whole section |
| soccer featured | −44.3% (65) | −37.7% (50) | −66.1% (15) |
| soccer Consistency / Matchups | −84.7% (10) / −64.6% (10) | −100% (2) / −100% (3) | the one-sided rows |

NBA, NCAAF and NCAAB featured no one-sided row in the window, so they do not change. **Caveat: in sample.** This window
is the holdout that motivated the rules, so the replay shows what v5 removes, not a forward test. NHL is the exception:
the 18 bets only Skater vs goalie featured went 11-7 (+30.4%). The section lost overall because most of its rows were
featured elsewhere too. 18 bets is noise, and the retirement rests on both windows (−7.0% on 564, then −7.4% on 69).

**Tests:** `tests/test_cheat_sheet_section_rules_v5.py`, 9:
- v4 vs v5 on the same rows for each rule;
- the record labels;
- the since-launch text, both signs;
- the page prints it only under v5;
- `build_rules`;
- `main` stamps v5 and the record on a fresh day, and keeps v4 with no record on a started one.

Three older tests pinned the version or the retired sections' scorecard rows and were updated. One of them,
`tests/test_cheat_sheet_board_judgement.py::test_rules_version_is_four`, belongs to the OPEN lane
`surface-consistency-oversight`. It changes only by loan: the user picked "Borrow it" when asked, and the loan is noted in both lane blocks. That one assertion moves `== 4` -> `>= 4`. 333 tests pass across the cheat-sheet, evidence, review, reconcile and play-card suites.
The page script passes `node --check`. It was not rendered in a browser.

## 7. The scorecard — BUILT (`scripts/cheat_sheet_scorecard.py`, lane goal (2); user 2026-11-27 "Build the cheat sheet scorecard script")

A committed per sport x section x rules-version scorecard, with 95% intervals from a bootstrap over GAMES. Read-only.
Run on the fleet at 6:04 PM CST 11-27 (00:04Z 11-28): fleet venv, `nice -n 19`, worktree code against
`~/syndicate-prod/data`, `--replay 5`; 29 s, 60 MB RSS. Output: scratchpad `scorecard_fleet.md` / `.json`.

```powershell
wsl -- bash -lc "cd ~/Syndicate && nice -n 19 ~/.venvs/syndicate/bin/python scripts/cheat_sheet_scorecard.py --data-root ~/syndicate-prod/data --out /tmp/scorecard.md"
```

(`~/Syndicate` carries the script only after the fleet is fast-forwarded past it. Until then, run it from a checkout
of main against the same data root, as this reading did.)

**It counts what the record counts, and checks this.** `day_bets` mirrors `cheat_sheet_record.day_record` line for line:
- the sections come from the stamped rules;
- posted rows are pinned and graded at the posted price;
- "All featured picks" counts a bet once a day.

A test holds the two equal under rules v1/3/4/5. At run time the script compares each sport-day with `record.json`'s own
day and exits 3 on a difference. A day whose files changed after the record was built is skipped, not failed.
**Measured: 203 of 203 sport-days equal, 7,594 bets** (the record's 3,868-3,726).

**The verdict comes from the game interval, not from the review's per-bet z.** A cell is a reading until it has 30+ bets
on 5+ games. It is beyond noise only when its ROI interval excludes 0. On the first run, the per-bet z disagreed twice:
- it called NFL Sim vs the line v4 "losing beyond noise" on 45 bets from **4 games**;
- it called NFL Hot streaks v3 "within noise" while its game interval was [−32.0, −0.6].

**The cells beyond noise (official, 10-15..11-26):**

| cell | record | ROI [95%] | vs fair, pts [95%] |
|---|---|---|---|
| NBA Matchups v1 | 87-55 (142) | +20.6% [+4.0, +37.7] | +10.2 [+1.4, +18.4] |
| WNBA Matchups v1 | 74-37 (111) | +18.6% [+8.3, +30.1] (7 games) | +10.7 |
| Hot form, one-sided v1 (soccer) | 16-26 (42) | −36.1% [−58.1, −15.3] | −13.1 |
| NBA Price plays v3 | 54-82 (136) | −17.0% [−34.7, −0.2] | −9.9 [−18.3, −2.0] |
| NFL Hot streaks v3 | 40-49 (89) | −17.4% [−32.0, −0.6] | −7.9 [−16.3, +1.4] |
| soccer All featured v3 | 17-36 (53) | −35.2% [−58.8, −7.8] | −17.8 |
| Hot streaks v4, all sports | 27-36 (63) | −23.0% [−40.6, −7.5] | −9.9 |
| All featured v4, all sports | 129-152 (281) | −12.2% [−23.0, −2.3] | −6.0 [−11.3, −1.2] |

v4 covers 2 days, 52 games.

**CORRECTION to section 1:** "NBA Syndicate picks −18.8% [−35.8, −1.7] (139)" combined picks with price plays. Split the
record's way, the losing cell is **Price plays** (the price edge the sim does NOT back): 54-82, −17.0% (136). The
sim-backed NBA Syndicate picks are 3 bets in v3.

**The 11-13 rule change, graded forward** (v1 -> v3 on every v3 sheet, 11-13..11-24). v2 never built a final sheet, so
the comparison is with v1:
- what it **removed**, featured once a day: 194-206, +0.8% [−9.9, +12.1];
- what it **added**: 196-196, −5.1% [−16.2, +5.0];
- both within noise, so **the forward data does not show the 11-13 change helping**;
- the in-sample replay on the fit window (`--replay 5`, v1 days): +7.3% [+1.3, +13.1] for what it adds and −7.3% for
  what it removes. That gap did not carry forward;
- by sport, NCAAF's additions went 32-51, −28.9% [−49.5, −5.8]. Split by side (measured the same run): 74 of the 83
  are OVERS, 25-49 (−37.7%); the 9 unders went 7-2. That is the NCAAF over-lean of section 3 (proposal 5,
  `fair-price-v2`) reaching the sheets through the new sections, not a section rule of its own;
- NFL Matchups' removals went 22-35, −27.6% [−57.8, −2.1]: the removal is borne out there.

v3 -> v4 shows no change on its 9 sheets. v4 changed the "value" verdict stored on each row at build time, which a
re-derivation from the same rows cannot undo. The scorecard names it rather than leaving it out. The v4 -> v5 change
grades itself the same way from the 11-28 sheets on.

**Tests:** `tests/test_cheat_sheet_scorecard.py`, 10. They cover:
- parity with `day_record` under four rules versions, non-vacuous: every bet kind is present, the push is excluded, the
  posted price is used and a bet counts once;
- `check_day` names the differing section;
- `main` matches the record and exits 3 on a tampered one, and skips a day changed since the record;
- v5's removals graded on a v5 sheet, plus the replay mirror;
- the interval and verdict thresholds;
- v1 -> v3 labelling, the named no-change v3 -> v4 change, and the vN-1 fallback.

## 8. The form-section study (Consistency, Hot streaks) -- NO v6 entry rule passes (its engine reading was FALSIFIED 11-28: see the correction before the proposals)

User 2026-11-28 "Yes, run it" to "Run the form-section study first?". Hypotheses H1-H6 and the bar were written into the
lane and pushed (`60b324db6`) before the run. Read-only, nice 19, fleet checkout `4bfaa108a`, 16:01-16:03Z (1 min 53 s,
545 MB). Kit, durable: `C:\SyndicateProd\research\cheat_sheet_form_study_2026-11-28\` (`form_study.py`, `run_form_study.sh`, `form_study_out.txt`).

**Population.** Every official sheet 10-15..11-27: fit 139 sport-days / 29 dates (10-15..11-12), holdout 70 / 15
(11-13..11-27). Both sections were re-derived under rules v5 on every sheet, so one rule runs across both windows. The
selection is a replay, but the split being tested is out of sample. Rows were graded at their best price; posted pins
were not applied (a selection study, not the record).
- Consistency: 1,608 fit / 797 holdout bets.
- Hot streaks: 1,392 / 676.
- Union: 2,090 / 1,011.
- The whole two-sided primary population, for the engine read: 13,010 rows.

**The sections, before any split:**
- Consistency: fit +2.0% [-2.4, +6.2], holdout **-6.0% [-12.5, +0.5]**.
- Hot streaks: fit +3.7% [-1.1, +8.6] (excess +2.9 [+0.4, +5.5]), holdout **-4.4% [-11.1, +2.6]**.
- Both are within noise in the holdout. The featured record's v4 -16% (3 days) is the deep end of the same slide.

**The pre-registered splits, holdout (the bar: keep-minus-drop excess > 0 in BOTH windows; in the holdout either the
dropped rows' ROI interval below 0 or the difference's interval excluding 0; kept >= 30% of bets):**

| split | Consistency fit / holdout keep-drop excess | Hot streaks fit / holdout | bar |
|---|---|---|---|
| H1 the sim on this side (edge >= 0) vs the other side | +4.6 / +6.4 [-7.5, +19.8] | +6.6 / **-1.8** | fails (holdout interval spans 0; only 8-15% of rows have the sim against them) |
| H1b the sim backs it (edge >= 5%) vs the other side | +4.2 / +6.4 [-7.2, +19.9] | +6.9 / **-1.9** | fails |
| H2 nearer even (p_market < 0.60) vs a short price | **-0.3** / **-0.6** | +2.3 / **-4.0** | fails: a short price did not do worse |
| H3 "with room" (ev_posterior > 0) vs not | +7.3 / +3.3 [-9.6, +16.0] | +4.8 / **-6.8** | fails, as predicted (the 10-14 backtest) |
| H4 unders vs overs | +2.2 / +5.0 [-2.6, +12.5]; holdout overs **-11.5% [-21.4, -1.5]** | **-1.0** / +7.3 | **Consistency PASSES** (overs' ROI interval below 0); Hot streaks fails the fit window |
| H5 L5 holding (L5 >= L10) vs fading | **-0.8** / **-2.2** | +1.6 / **-3.3** | fails |
| H6 by sport, holdout | NFL -15.6% [-31.6, -1.9]; NBA -7.4%; NCAAF +4.9%; NHL -3.8% | NFL -15.8% [-26.9, -4.5]; NBA -3.9%; NCAAF +3.7%; NHL -1.3% | readings |

**The one pass is not a section rule.** H4's pass is the football fair's over-lean in another form. Overs vs unders on
the union, by sport (follow-up, exploratory):
- NFL holdout: overs **-23.8% [-39.8, -5.3]**, unders -4.1%.
- NCAAF holdout: overs -10.7%, unders +15.0% (excess +11.9 [+1.9, +21.8]).
- NBA holdout: overs -9.0%, unders -1.7% (both within noise).
- NHL holdout: flat (-3.1% / -2.6%).
- In the FIT window the side that did better flips by sport: MLB, NCAAF and NHL overs did better; NBA, WNBA and NFL unders
  did.

So "Consistency features unders only" is NOT proposed. It is a side-wide exclusion, which the standing rule forbids
(every line is its own decision; a display section is no exception, memory `feedback_every_line_its_own_decision`). And
its evidence is the NFL / NCAAF fair problem, which already belongs to `fair-price-v2` (proposal 5 of section 4).

**The betting read.** No per-line property tested here separates the form rows that win from the ones that lose in both
windows. Not the sim's agreement, the price, the "room" estimate or the L5 trend. Since 11-13 the form signal itself
predicts nothing beyond the price. Excess by the row side's L10 hit rate, whole population:
- fit: -7.3, -1.7, +0.8, +2.0 (monotone);
- holdout: -4.5, -0.8, -2.6, -2.0 (flat).
The sections show bets priced about at their fair, minus the vig. Neither meets the v5 retirement test (behind its fair
in BOTH windows). In the fit window both beat their fair slightly.

**The engine read (the lever).** The sim's error toward a row's side, (actual - projected) / max(line, 1), against that
side's L10 hit rate at the line. Two-sided primary rows, intervals by game:

| L10 on this side | 0-0.3 | 0.3-0.5 | 0.5-0.7 | 0.7-1.0 |
|---|---|---|---|---|
| all, fit | +3.2% [-3.9, +10.5] (428) | -0.7% (1,820) | -4.7% [-8.1, -0.9] (2,774) | **-8.7% [-13.2, -4.4]** (1,767) |
| all, holdout | **+15.2% [+3.2, +27.4]** (199) | +1.0% (1,084) | -8.8% [-12.4, -5.5] (1,814) | **-17.1% [-22.8, -11.3]** (978) |
| NBA, holdout | **+20.6% [+7.4, +33.9]** (142) | +6.7% [+2.3, +11.2] | -5.7% [-9.4, -1.9] | **-16.1% [-24.5, -8.4]** (370) |
| NCAAF, holdout | +9.8% (16) | -5.8% | -12.3% [-20.7, -3.9] | -21.1% [-35.1, -6.1] (177) |
| NFL, holdout | - | -18.0% | -15.2% | -27.6% [-39.5, -14.2] (250) |
| NHL, holdout | -9.1% | -3.1% | -9.1% | -0.8% (no slope) |

- **Monotone in both windows, beyond noise at both ends, in NBA, NCAAF and NFL.** When a player has cleared this line in
  7+ of his last 10, the actual came in short of the sim's projection by 8.7% (fit) / 17.1% (holdout) of the line. When
  he cleared it in 0-3 of 10, the actual came in beyond the projection. NHL shows no slope.
- The pattern does not depend on which side a row is: orienting both the error and the L10 rate to the over flips both
  signs together. So the sim's side choice cannot make it.
- Reading: **the projection follows a player's recent form further than his outcomes do.** Either the engines regress
  recent form too little, or they miss what the line moved on (minutes, role, injury) and recent form stands in for it.
  Both are engine inputs to check (`docs/ai_context/model_engine_standard.md`). It is not a reason to drop any market.
- It reaches every sim-driven section. On the form rows the sim is on the form side 71-73% of the time in the fit window
  and 85-88% in the holdout, so it adds little as a filter (H1). It is also a candidate cause of section 3's "Sim vs the line takes the BIGGEST edges first; those did
  worst in the holdout": a big edge on a hot player is partly this bias.
- Where form and the sim disagree, the form side did NOT beat the sim: fit excess -0.6 [-5.7, +4.4], holdout -3.0
  [-13.1, +7.5] (323 / 108 rows). The sim's projection is right about the side there, not form.
- Follow-up (exploratory, not pre-registered): sim-backed rows split by the side's L10 rate show no stable ROI pattern
  pooled (holdout -9.4% / -4.3% / -4.5% for L10 < 0.5 / 0.5-0.7 / >= 0.7). No per-line rule comes from it.

**CORRECTION 2026-11-28 ~10:45 AM CST: the engine READING above is FALSIFIED** (lane `sim-form-regression`,
`findings_2026-11-28_sim_form_regression.md`, todo #868). The table stands, reproduced to the decimal on the same 13,010
rows. Its reading does not.
- "The projection follows recent form further than outcomes do" is WRONG. Holding the projection and the line fixed,
  a player's L10 average predicts the actual POSITIVELY or not at all, never negatively beyond noise, in NBA, NFL and
  NCAAF and in both windows. Fitted in its simple form, a form-shrink comes out with the opposite sign and steepens the
  table.
- What the table shows is the LINE. The actual lands most of the way from the projection back to the line (share b_l,
  fit / holdout): NBA 0.54 / 0.59, NFL 0.80 / 0.75, NCAAF 0.50 / 0.76, NHL (the control) 0.30 / 0.31.
- "L10 hit rate at the line" contains the line. A side that cleared 7 of 10 is a side whose line sits below his
  recent games, and his projection sits above the line, so it reads as too high. This is the trap `learnings.md`
  2026-10-19 names; this section fell into it.
- NFL and NCAAF projections carry no recency weighting at all: equal-weighted season means.
- So proposal 1 below is SUPERSEDED. The lever is still the engines, but as INPUTS the line already prices (NBA
  minutes, NFL usage, NCAAF targets: todo #868), not a form-shrink. A fitted pull toward the line flattens this table
  and improves Brier, but it does not improve ROI on the sim-backed bets (-6.2% -> -7.0%). Building it is the user's
  decision in that lane.
- What stands from this section: the betting read (no form split passes; H4 is the football fair), proposal 2 (built
  and loaded 11-28, `3f50a330d`) and proposal 3.

**Proposals (a person decides):**
1. **SUPERSEDED 11-28 (see the correction above; todo #868).** ~~For the engine owners: shrink the prop projections' response to recent form, per sport (NBA, NCAAF, NFL).~~
   - The measured slope is the target: the holdout bucket error should flatten toward 0 across L10.
   - Per the model engine standard: a reachability test first, then a held-out fit. It is an estimator change, so the
     rates it absorbed must be re-fitted.
   - It changes the board's model numbers, so it is a BETTING change and loads only in a betting-change window.
   - Expected effect on the sheets: Sim vs the line and the sim-backed side choice stop leaning into hot players.
2. **This lane, display only: Consistency and Hot streaks print their own official record since launch in their
   headers, as Sim vs the line does since v5** (label, never hide). Their holdout record is about the price minus the
   vig, and the page should say so in numbers.
3. **For `fair-price-v2`, already proposal 5:** NFL form-row overs -23.8% in the holdout are the same over-lean.
Not proposed: any side, market or sport exclusion.

## 9. The price-drift study -- the market does move against the featured side before tip, by ~0.17 pp: real and predictable in aggregate, too small to explain the losses; NO v6 rule passes

User 2026-11-28 "Yes, run it" to "Run the price-drift study?". Hypotheses H1-H5, the parity guard and the engine read
were pushed (`87ca3b6f8`) BEFORE the run. Read-only, nice 19, fleet checkout `3f50a330d`, 19:50-20:00Z (1:50-2:00 PM
CST; 10 min 14 s, 130 MB). Kit, durable: `C:\SyndicateProd\research\cheat_sheet_price_drift_2026-11-28\` (`price_drift.py`, `run_price_drift.sh`,
`price_drift_out.txt`, `drift_rows.jsonl.gz`; exploratory follow-ups `followup_close_calibration.py` and
`followup_pick_fair.py`, each with its `_out.txt`).

**Why.** A probe of the grader's `clv_pp` (the closing fair minus the sheet's fair) on every featured bet read the
market moving against the featured side in every section and both windows: -0.49 / -0.47 pp, picks -1.17 / -1.32,
growing with the EV shown at the best price. The probe was not pre-registered.

**Method.**
- Each row's fair is rebuilt from the fleet's quote logs with the grader's own method (`grade_play_cards.closing_fair`:
  each book's last quote on both sides of the line, per-book Shin, median), at the sheet's final build and at the tip.
- `move` = close - build (one method at both ends). `gap` = build - the sheet's fair (the board's fair vs the grader's
  method, same moment). `clv` = move + gap. All in pp toward the row's side.
- Population: 13,618 two-sided primary rows (fit 9,035, holdout 4,583) and 8,095 featured bets (the record's own set).
  The move needs the game to start after the final build: population 7,299 / 3,667, featured 3,423 / 1,645.
- **Parity guard: PASS.** This study's close equals the postmortem's on 5,515 of 5,515 shared bets.

**Verdicts:**

| | result (fit / holdout) | verdict |
|---|---|---|
| H1 a real move | featured move -0.17 [-0.21, -0.13] (3,423 / 513 games) / -0.18 [-0.27, -0.09] (1,645 / 289) | **PASS** |
| H2 shape | by EV: <0 -0.13 / -0.08, 0-2 -0.24 / -0.30, 2-5 -0.31 / -0.26, 5+ -0.01 / -0.08. By books: 1-3 -0.14 / -0.05, 4-6 -0.15 / -0.14, 7+ -0.24 / -0.25 | **FAIL**: not monotone (5+ is flat), and MORE books move MORE, the opposite of the prediction |
| H3 predictable | holdout residual +0.02 [-0.04, +0.07]; slope of holdout cell means on fit cell means (10 cells) +0.61 [+0.17, +1.06] | **PASS** |
| H4 Value haircut | kept 65% in both windows; EV at the close kept - removed +1.26 [+0.54, +1.98] / +1.62 [+0.76, +2.55]; outcome excess kept - removed **-13.2 [-23.2, -2.6]** / -3.5 [-15.7, +8.6] (fit ROI: removed +19.0%, kept -3.6%) | **FAIL** on the outcome guard |
| H5 display | H1 and H3 pass, so it is eligible | not recommended (proposal 2) |

**Where the probe's number came from.**
- Section bets (props and game lines): clv -0.25 / -0.18 = move -0.18 / -0.19 + gap -0.04 / -0.01. Real movement, and
  small.
- Picks: clv -1.12 / -1.32, but the move from the sheet's final build is about 0 (exploratory, measured from
  `generated_at`: -0.04 [-0.13, +0.04] / -0.08 [-0.17, +0.01]), and the gap is -1.21 / -1.31.
  - A pick's fair is stamped when the pick is promoted, a median 14.7 h before the sheet's final build (p10 4.7 h,
    p90 26.1 h).
  - On the 500 of 1,419 prop picks that match a sheet row on the same line and side, the pick's fair sits +0.77 / +1.25
    pp (mean) above the row's fair at that build.
  - So the market moves against the board's picks between promotion and the build, not after it (exploratory,
    `followup_pick_fair.py`).
- The board's fair against the grader's method on consensus rows: gap -0.03 / -0.00. The method is not the cause.
- By section (featured, move):
  - Value -0.31 [-0.42, -0.22] / -0.40 [-0.63, -0.18], the largest.
  - Consistency -0.13 / -0.20.
  - Hot streaks -0.12 / -0.15.
  - Matchups -0.18 / -0.11 (the holdout is within noise).
  - Sim vs the line (holdout only) -0.16.
  - NBA bets -0.19 / -0.34, the deepest sport.

**Size.** -0.17 pp is about -0.35% of EV on a bet near even money. The featured bets measured here returned -1.5% /
-3.8%. The move is a small part of that; the rest is the price itself, as sections 1, 3 and 8 found.

**The closing line does not judge these bets** (exploratory, `followup_close_calibration.py`, written after the run).
- EV at the close, by section:
  - Value +2.81% [+2.58, +3.03] / +2.36% [+1.91, +2.79].
  - Price plays +1.08 / +0.67, and game-line value +3.3 / +3.3.
  - Consistency -1.16 / -1.44, Hot streaks -1.80 / -1.84, Matchups -1.67 / -0.61, Sim vs the line -1.61.
- Yet Value's outcomes hit **3.6 pts BELOW the closing fair** [-7.0, -0.2] in the fit window (holdout -0.8 [-8.3,
  +6.5]), with ROI -5.2% / +0.1%. The form sections hit above the close in the fit window (+2.0 / +2.6, within noise).
- Population rows with EV 0-5 at the best price hit 1.5-2.4 pts below the closing fair in both windows (within noise
  in each band).
- So a best price that beats the consensus still beats it at the close, and the outcomes side with the off-consensus
  book anyway. EV at the close is NOT a usable early verdict for these sheets. The idea of grading sections on the
  closing line (this session, 11-28) is withdrawn. This matches section 3 ("EV at the best price predicts nothing") and
  the 11-13 note that Value's close is circular.

**Engine read.** The market does not move toward the sim's side:
- population fit -0.01 [-0.04, +0.02] (5,886 rows), holdout -0.06 [-0.14, +0.01] (3,545);
- NBA holdout -0.12 [-0.24, -0.02], slightly AWAY;
- no pattern by edge size (fit 10-20% -0.07 is the only interval that excludes 0).

The market does not later price what the sim sees. That is consistent with todo #868: the sim's gap to the line is
mostly noise.

**Proposals (a person decides):**
1. **No v6 selection rule.** H4 fails: the Value rows a drift haircut would remove did better on outcomes (fit +19.0%
   against -3.6%).
2. **H5 is eligible, but not recommended.** The expected move is -0.04 to -0.46 pp a line (about 0.1-0.9% of EV), and
   the close itself over-states Value's side, so a "drift-adjusted edge" would print a second overstated number.
   Label instead: Value, Matchups and the picks print their own official record in their headers, as Sim vs the line
   and the form sections now do (display only, the `section_records` mechanism). Value would then show in numbers what
   this study found.
3. **For the Layer 2 board / pick owners (a lead, not this lane):** the board's picks are promoted about 15 h before
   the sheet's last build, and by that build the market has moved about 0.8-1.3 pp against the picked side (500 of
   1,419 matched; exploratory). `leads.md` 2026-11-28.
4. **For `fair-price-v2`, with proposal 5 of section 4 and proposal 8 of the 11-13 findings:** where one book's price
   beats the consensus, outcomes side with that book even against the CLOSING consensus (Value fit -3.6 [-7.0, -0.2]).
   The median consensus under-weights the off-consensus book. **WITHDRAWN 11-28 by section 10:** a book-weighted fair does not beat the median out of sample (dLL -0.00 [-0.01, +0.00], 752 holdout rows), and no book's outliers are stably informed. Not handed to `fair-price-v2`.

Not proposed: any market, side, sport or price-band exclusion.

## 10. The best-price-book study -- no book's outlier prices are stably informed or stale; a book-weighted fair does not predict better out of sample; ALL FOUR HYPOTHESES FAIL, and section 9's proposal 4 is withdrawn

User 2026-11-28 "Yes, run it" to "Run the best-price-book study?". Hypotheses H1-H4 and the engine read were pushed
(`ef3c11c85`) BEFORE the run. Read-only, nice 19, fleet checkout `ad43edc61`, 01:09-01:15Z 11-29 (7:09-7:15 PM CST;
5 min 46 s, 67 MB). Kit, durable: `C:\SyndicateProd\research\cheat_sheet_best_book_2026-11-28\` (`best_book.py`, `run_best_book.sh`, `best_book_out.txt`,
`best_book_rows.jsonl.gz`).

**Why.**
- Value's outcomes hit 3.6 pts below even the closing fair (section 9).
- An outcome-blind count found 94% of rows with EV >= 2 at the best price have exactly ONE book beating the fair by 2%+.
  In the NBA that book is Bovada on 56% of them.
- The 11-13 assessment had found EV >= 2 rows whose best price is Bovada hitting -4.2 pts [-8.3, -0.5] (10-15..11-12).

**Method.**
- Population: two-sided primary rows with EV >= 2.0 at the best price, graded: 2,280 (fit 1,433, holdout 847).
- LONE = exactly one book in `book_prices` at EV >= 2: 1,319 / 798 (92% / 94%). SHARED: 112 / 48.
- The outlier is always the row's best-price book (1,319 of 1,319, 798 of 798).
- At the cutoff min(final build, tip), from the quote logs with the grader's method:
  - p_cons = the median of per-book Shin fairs.
  - p_B = the outlier book's own two-sided fair. Available on 1,223 / 752 lone rows; BetRivers quotes both sides on
    only 51%.
  - w_B = sum(y - p_cons) / sum(p_B - p_cons): 0 means the consensus is right, 1 means the outlier book is right.
- **Parity guard: PASS.** The close rebuilt this way equals the postmortem's on 1,114 of 1,114 featured Value bets.
  The sheet's fair sits -0.05 / -0.04 pts from the rebuilt median at the cutoff.

**Verdicts:**

| | result (fit / holdout) | verdict |
|---|---|---|
| H1 Bovada replication | lone Bovada rows' excess -3.43 [-7.96, +1.44] (586) / **-1.84 [-8.14, +4.51]** (414); ROI -4.6% / -1.0% | **FAIL**: 11-13's -4.2 does not replicate beyond noise |
| H2 books differ, stably | w_B: Bovada +0.72 [-0.32, +1.69] / +0.38 [-0.94, +1.61]; BetMGM +0.23 / -0.68; Pinnacle -0.63 / +0.49; BetRivers -0.87 / +0.85. Slope of holdout per-book excess on fit (4 books) **+0.09 [-1.65, +1.72]** | **FAIL**: no book beyond noise in both windows; a book's fit record does not predict its holdout |
| H3 lone vs shared | lone - shared -1.21 [-10.19, +7.91] / +8.73 [-3.90, +21.60] | **FAIL** (48-112 shared rows) |
| H4 book-weighted fair | fit weights Bovada 0.72, BetMGM 0.23, pooled 0.36; holdout dLL **-0.00 [-0.01, +0.00]** on 752 rows, Brier the same | **FAIL** |

**What the numbers say.**
- **The outlier gap is the selection itself.** Every book's own fair sits 4.1-5.0 pts below the consensus on its lone
  rows (Bovada -4.78 / -4.81, BetMGM -4.89 / -4.82, Pinnacle -4.73 / -4.84). A lone price 2% beyond the fair implies
  about that much, whichever book it is. So `p_B` adds almost nothing the EV threshold did not already say.
- **Lone rows hit somewhat below the fair, within noise:** -2.67 [-5.54, +0.10] / -1.54 [-5.47, +2.48], ROI -2.8% /
  -0.6%. That is a pooled weight of about 0.36 on the outlier in the fit window. It does not hold up as a better fair
  on the holdout (H4), and it does not split by book (H2).
- **Applying the fit weights would empty Value.** 735 of the 752 holdout lone rows drop below EV 2, and they returned
  -0.9% (excess -1.63 [-6.04, +2.75]). The 17 that stay are noise.
- **The record's own featured Value bets:**
  - Fit: lone 784 bets, -5.6%; shared 87 bets, -1.6%.
  - Holdout: lone 242 bets, +4.3%; shared 15 bets, -67.5%.
  - By book, the holdout reverses the fit. Bovada went from -8.2% (293) to +16.0% (81); BetMGM from +1.6% to +7.2%.
    Every per-book interval spans 0.

**Engine read.**
- The sim's side among lone rows:
  - fit: agree +1.76 vs against -5.19 [-9.39, -0.67], difference +6.95 [-0.17, +13.83];
  - holdout: agree -1.79 vs against -1.17, difference **-0.63 [-8.74, +7.73]**.
- The fit-window separation did not persist. That matters for v2's "Value requires the sim to agree" (chosen on the
  fit window, 11-13): it shows no lift on this holdout population, within noise either way.
- The sim agrees with Bovada's outlier side least (41% / 41%) and with DraftKings / BetMGM / BetRivers most (51-64%).
  Neither pattern carries an outcome difference beyond noise.
- Consistent with todo #868: the sim's gap to the line is mostly noise.

**Proposals (a person decides):**
1. **No v6 rule and no per-book label.** A book's outlier record does not persist (H2 slope +0.09 [-1.65, +1.72]), so
   a label would print noise as a book's reputation.
2. **Section 9's proposal 4 is WITHDRAWN** as a hand-off to `fair-price-v2`. "The median consensus under-weights the
   off-consensus book" was a point estimate. A book-weighted fair does not beat the median out of sample (H4), and the
   lone rows' shortfall is within noise in both windows.
3. **What is left for Value is the price, and its own record now says so** (the header record, `ad43edc61`, loaded
   today). In the holdout, Value's lone rows return about the price (-0.6% on 798 population rows; featured +4.3% on
   242). Nothing here can be fixed book by book.
4. **For the engine owners (a reading, not a rule change):** v2's sim-agreement requirement for Value shows no
   out-of-sample lift on this population (-0.63 [-8.74, +7.73]). Judge it by Value's record as it accumulates; nothing
   is proposed now.

Not proposed: any market, side, sport, price-band or book exclusion.

## 11. The Sim vs the line forward verdict -- H1, H2 and H3 FAIL, so the decision rule proposes v6: Sim vs the line stops featuring as a bet section; the sim's number stopped carrying information around 11-13 (H4)

User 2026-11-29 "Yes, run it" to "Run the Sim vs the line verdict?". Hypotheses H1-H5 and the decision rule were pushed
(`98c8d946f`) BEFORE the run. Read-only, nice 19, fleet checkout `ad43edc61`, 18:23-18:25Z 11-29 (12:23-12:25 PM CST;
1 min 27 s, 63 MB). Kit, durable: `C:\SyndicateProd\research\cheat_sheet_sim_edge_2026-11-29\` (`sim_edge_verdict.py`, `run_sim_edge.sh`, `sim_edge_out.txt`,
`sim_edge_members.jsonl`).

**Why.**
- Since its 11-13 launch, Sim vs the line held 1,073 of the 2,635 featured bets (41%) and -58.6 of the -123.0 units
  (scorecard 05:03Z 11-29).
- Its launch case was NBA +8.0% on 1,251 bets, measured on the window that chose the rule (10-15..11-12).

**Method.**
- Members: the live featured `sim_edge` bets, official days 11-13..11-28, via `cheat_sheet_scorecard.day_bets` (each
  sheet's own stamp, posted items pinned). Sheets: 55 under v3, 15 under v4, 5 under v5.
- Population: every graded, two-sided, featurable primary row of the same sheets (4,692 forward; 8,655 in the fit window).
- excess = y - the fair the sheet showed (pts). lift = a member's excess minus the mean excess of the non-members in its
  stratum (sport, market, side, price band; 10+ controls; 860 of 1,101 members matched).
- Intervals: bootstrap over games, 2,000 draws.
- **Parity guard: PASS.** The members equal `record.json`'s since-launch tally in every sport (NBA 365 179-186 -31.30u,
  NCAAF 233 120-113 -16.78u, NFL 182 91-91 -12.39u, NHL 321 192-129 +5.08u).
- The launch measurement reproduces exactly in all six sports (NBA 1,251 +8.03% [+2.19, +14.13]).

**Verdicts (forward 11-13..11-28):**

| | result | verdict |
|---|---|---|
| H1 the launch claim | NBA ROI **-8.58% [-19.75, +1.98]** (365 bets); its upper bound is below +8.0% | **FAIL** |
| H2 beats its price | pooled excess **-2.07 [-5.57, +1.25]** (1,101 bets); ROI -5.03% [-11.50, +1.07] | **FAIL** |
| H3 adds over matched rows | pooled lift **+0.25 [-3.96, +4.16]** (860 matched); vs controls with a sim number +0.98 [-3.09, +5.30] | **FAIL** |
| H4 engine read, dose-response | slope of excess on the sim's edge, per 10% of edge: fit **+1.26 [+0.71, +1.82]** (7,196 rows), forward **+0.20 [-0.51, +0.98]** (4,506 rows) | **FAIL forward** (it held in the fit window) |
| H5 reading: Value's sim requirement | Value-verdict rows, backed minus short: fit +4.25 [-3.06, +11.22], forward **-1.96 [-10.44, +6.17]** | no forward support either way |

Per sport, forward (readings; no sport exclusions):

| sport | bets | ROI | excess | lift |
|---|---|---|---|---|
| NBA | 365 | -8.58% [-19.75, +1.98] | -4.80 [-10.67, +0.79] | -3.89 [-9.70, +2.27] |
| NCAAF | 233 | -7.20% [-21.15, +7.87] | -1.46 [-8.82, +6.79] | +1.35 [-6.57, +10.03] |
| NFL | 182 | -6.81% [-25.86, +8.85] | -2.08 [-11.72, +6.06] | +8.26 [-2.99, +19.31] |
| NHL | 321 | +1.58% [-8.42, +12.02] | +0.58 [-5.18, +6.49] | -0.32 [-8.59, +7.86] |

**What the numbers say.**
- **In the fit window the sim carried real information,** and the section was not only in-sample luck. Over every row,
  excess rose with the sim's edge (+1.26 per 10%, beyond noise; NBA +2.06, NCAAF +1.38). The rule-3 replay beat matched
  rows by +4.16 [+1.53, +7.00].
- **From 11-13 that information is gone, in every sport.** The forward slope is +0.20 [-0.51, +0.98] (NBA +0.21, NCAAF
  -0.40, NFL +0.64, NHL +0.61). Members do no better than matched rows at the same price.
- **POST-HOC (not pre-registered, added after H1-H5 were read):**
  - The slope by period: 10-15..10-28 +1.26 [+0.50, +2.04], 10-29..11-12 +1.23 [+0.36, +2.05], then 11-13..11-20
    -0.36 [-1.59, +0.79] and 11-21..11-28 +0.67 [-0.30, +1.77]. NBA: +1.85 and +2.22, then -0.20 and +0.66. It was steady
    for four weeks and near zero for the next two. With bins one to two weeks wide, this cannot tell a step from a fade.
  - It is NOT the NBA name join's new players. Players who already had a sim number in the fit window are 95% of the
    forward NBA rows (2,213 of 2,338), and they lost the slope too (+0.30 [-1.21, +1.89]).
  - The cheat sheet did not change how it reads the sim: rules v2 (`9cd7a15d2`, 11-13) only reads a row's `projected`.
    Whatever changed is upstream: the sims, what fills `projected`, or the market pricing the same information.
- **The retirement's effect is modest.** 420 of the 1,101 forward members sat in no other section; they went -5.68%
  [-15.32, +4.45]. All featured picks, forward: -4.42% [-8.23, -0.57] on 2,747 bets (-121.5 u). Without the sim-only
  bets: -4.20% [-8.36, -0.08] on 2,327 (-97.6 u). It removes about a fifth of the units lost. It does not make the sheet
  win.

**Proposals (a person decides):**
1. **v6 (the pre-registered decision rule): Sim vs the line stops featuring as a bet section, in every sport.** Each row
   keeps the sim's number and its "Our sim" line (label, never hide). The header keeps its record: pre-launch and since
   launch. Display only, not a betting change. Built only on the user's yes. **BUILT 2026-11-29 (user "Yes, build v6"), NOT LOADED:** `SECTION_RULES` 6; the page prints the retirement note with the record, and Every prop gains a "Sim projects" column. Replay on the fleet's 11-29 NBA + NFL sheets: Sim vs the line 25 -> 0 each, every other section identical.
2. **Value's "needs the sim" (v2) is NOT proposed for change.** H5 was pre-registered as a reading. Forward, the rows the
   requirement removes did about as well (excess +0.75 vs -1.21), within noise. Without the requirement, v1 Value trailed
   the price (-4.0 [-7.3, -0.7]).
3. **For the engine owners (a lead, not this lane):** the sim's number predicted props beyond the price through 11-12
   (beyond noise pooled and in both halves of 10-15..11-12; NBA and NCAAF beyond noise on their own, NFL and NHL not),
   and has not since 11-13, on the same players. Owed upstream:
   diff what fills a row's `projected` (NBA, NCAAF) before and after 11-12, against the engine changes loaded then. This
   sits beside todo #868 (closed GOAL NOT MET), whose "the sim's gap to the line is mostly noise" holds for the forward
   window only.

Not proposed: any market, side, sport, price-band or book exclusion.

## 12. The form-section forward verdict (Consistency, Hot streaks) -- H1 and H2 FAIL for BOTH sections, so the decision rule proposes v7: both stop featuring as bet sections and stay on the page as trend displays; the form signal stopped carrying information on 11-13, the same date as the sim's (H3)

User 2026-11-29 "Yes, run it" to "Run the forward verdict on Consistency and Hot streaks?". Hypotheses H1-H4 and the
decision rule were written into the lane and pushed (`cca4f9ef4`, 4:46 PM CST) before the run. Read-only, nice 19, fleet
checkout `fd18080c7`, 22:47:28-22:48:36Z (1 min 7 s, 66 MB). Kit, durable: `C:\SyndicateProd\research\cheat_sheet_form_verdict_2026-11-29\`
(`form_verdict.py`, `run_form_verdict.sh`, `form_verdict_out.txt`, `form_verdict_members.jsonl`; the post-hoc read is
`posthoc_fair_by_period.py` / `posthoc_out.txt`).

**What it rests on.**
- 214 official sheets. FIT is 10-15..11-12, 139 sheets, all stamped v1. FORWARD is 11-13..11-28: 55 v3, 15 v4 and 5 v5 sheets.
- Members are each section's live featured bets under each sheet's own stamp, with posted items pinned:
  - Consistency: 868 forward, 1,592 fit.
  - Hot streaks: 735 forward, 1,346 fit.
- Population: every graded, two-sided, featurable primary row, 4,692 forward and 8,655 fit.
- **Parity guard PASS.** For every section and sport, fit plus forward equal `cs.section_since_launch(record.json)` in count,
  W-L and units, within the record's rounding (14 of 14 cells).

**The verdict, forward (11-13..11-28):**

| section | bets | W-L | units | ROI [95%] | H1 excess, pts [95%] | H2 lift, pts [95%] |
|---|---|---|---|---|---|---|
| Consistency | 868 | 454-414 | -57.1 | -6.58% [-12.93, +0.07] | -2.62 [-6.25, +0.98] **FAIL** | -1.08 [-4.78, +2.72] **FAIL** |
| Hot streaks | 735 | 390-345 | -34.0 | -4.63% [-11.25, +2.15] | -1.31 [-4.96, +2.35] **FAIL** | +0.19 [-3.93, +4.22] **FAIL** |

- They do not beat their price, and they do no better than non-member rows at the same sport, market, side and price band.
  The lift is 750 and 654 members against 10+ controls each.
- **H4 (fit, a reading).** Before 11-13 neither beat its price beyond noise either:
  - Consistency: +2.01% [-2.59, +6.41], excess +1.78 [-0.69, +4.20], lift +2.23 [-0.59, +4.79].
  - Hot streaks: +2.83% [-2.17, +8.13], excess +2.41 [-0.25, +5.23], lift +2.80 [-0.21, +5.79].
- **Since launch (10-15..11-28):** Consistency -25.0 u on 2,460 bets (-1.0%); Hot streaks +4.1 u on 2,081 (+0.2%).
  About the price, before the forward slide.
- **By rules stamp, forward:**
  - v3 is within noise: -4.47% and -1.53%.
  - v4 lost beyond noise in both: -15.96% and -16.68%, over 3 days.
  - v5 is within noise: -3.93% and -6.73%.
- **Readings, forward (no exclusion follows):**
  - NFL lost beyond noise in both: Consistency -15.56% [-31.77, -1.35], Hot streaks -15.79% [-27.67, -4.05]. Its lift was
    within noise (-3.39, -0.55), so NFL's rows did as badly as NFL's other rows at the same price: the NFL fair's
    over-lean, `fair-price-v2`'s item (section 4, proposal 5).
  - NCAAF was positive in both windows (forward +3.64% / +3.88%), within noise.
  - Over and under were both within noise in both sections.
  - The bet's own L10 rate (< 80%, 80-89%, 90%+) shows no pattern beyond noise.

**H3 (a reading): the form signal over the whole population.** The slope of excess on the side's L10 hit rate (8+ games),
per 10 points of rate:
- **fit +1.32 [+0.65, +1.97] (beyond noise; NBA +1.22, NHL +1.51 beyond noise on their own).**
- **forward -0.15 [-1.08, +0.84].** Flat in every sport.
- From 11-13, a player's recent hit rate on the line says nothing beyond the price. Before, it did, weakly, and the
  sections did not turn it into a winning record even then (H4).

**POST-HOC (not pre-registered; written after H1-H4 were read).** The form signal and the sim's signal died on the same date:

| period | rows | L10 slope / 10 pts | sim-edge slope / 10% | books quoting | fair_method |
|---|---|---|---|---|---|
| 10-15..10-28 | 4,235 | +1.11 [+0.22, +2.07] | +1.27 [+0.55, +2.05] | 5.83 | consensus 100% |
| 10-29..11-12 | 4,420 | +1.54 [+0.66, +2.43] | +1.21 [+0.40, +2.05] | 6.20 | consensus 89%, sharp_anchor 468 |
| 11-13..11-20 | 2,222 | -0.38 [-1.75, +1.09] | -0.36 [-1.58, +0.69] | 6.16 | consensus 97%, sharp_anchor 60 |
| 11-21..11-28 | 2,470 | +0.08 [-1.19, +1.34] | +0.67 [-0.27, +1.73] | 6.25 | consensus 88%, sharp_anchor 294 |

- Two independent signals were positive beyond noise in both fit periods and near zero in both forward periods.
- **What this rules out as the cause:**
  - The fair's inputs did not step at 11-13. The books behind it held at 6.16-6.25 against 6.20 before, and the method mix
    moved both ways after 11-13.
  - The sport mix did not change: NBA, NCAAF, NFL and NHL in both late periods. MLB and WNBA left after 10-28, and the
    signal was still there in 10-29..11-12.
  - The rules did not cause it: the same table with rules v5 primaries on every sheet is identical to the decimal in the
    forward periods.
- **What it does not rule out:**
  - The market pricing what both signals carried (season phase). Lane `sim-projection-info-loss` read it this way for
    the sim: the books' NBA lines caught up with the season averages the projection mirrors.
  - A change in how the build fills `p_market` that leaves the book count and method alone.
- With bins one to two weeks wide, this cannot tell a step from a fade.

**The retirement's effect (forward).** Under v6, All featured picks without the bets only Sim vs the line featured: -97.6 u on
2,327 bets (-4.20% [-8.36, -0.08]).
- **Bets only the form sections featured** (no other live section): 853, -41.7 u, -4.89% [-11.48, +1.84].
  - Only Consistency: 234 bets, -12.4 u (-5.31%).
  - Only Hot streaks: 204 bets, +0.1 u (+0.03%).
- **Without them: 1,474 bets, -56.0 u, -3.80% [-9.09, +1.26].**
- It removes about 43% of the units lost since 11-13, and 37% of the bets. It does not make the sheet win.
- The two sections overlap heavily. 503 of Consistency's 868 forward bets also sat in Hot streaks, and 440 in Sim vs the line.

**Proposals (a person decides):**
1. **v7 (the pre-registered decision rule): Consistency and Hot streaks stop featuring as bet sections, in every sport.**
   - Their rows leave All featured picks and the season record from v7's first day. Past days keep theirs under their
     own stamp, as v5 and v6 did.
   - Each stays on the page as a trend display: the same rows, ordered by the record, with L5 / L10 and the price, under
     a note giving its record before and since 11-13 (label, never hide).
   - This keeps the hit-rate trends the user asked for on 10-15 ("a consistency section for every sport to show the
     recent hit rate trends"). They stop counting as picks.
   - Display only, not a betting change. Built only on the user's yes. **BUILT 2026-11-29 (user "Yes, build v7"), `07638b4b8`, NOT LOADED:** two trend displays (`consistency_trend`, `hot_streaks_trend`), keys the record does not hold. A replay on the fleet's 75 sheets 11-13..11-28 drops exactly the sections' own bets (868 and 735).
   - One design choice is the user's: trend displays (as proposed), or one merged "Form" display, since 503 of 868 rows
     sit in both sections.
2. **For the engine and evaluation owners (a lead, not this lane):** both of the sheet's predictive signals, the sim's
   edge and recent form, stopped predicting beyond the fair on 11-13 together, while the fair's book count and method
   did not step. That points at the market, not at either signal's code, and it is consistent with
   `sim-projection-info-loss`. A third signal there (for example Matchups' vs-opponent record) would test it.
3. **What is left on the sheet after v7** is Value, Matchups, the picks block and the player-vs-player sections. Since
   11-13 they went 1,474 bets at -3.80%. The next reading is which of those beat its price. Value is the only one that
   selects on the price at all, and section 10 found it returns about the price.

Not proposed: any market, side, sport, price-band or book exclusion. NFL's losses are the NFL fair's, not the sections'.

## 13. The side-rule forward test -- since 11-13 the sim's side LOST to the better-EV side on the same line, beyond noise (H1 FAILS), so the decision rule proposes v8: the main line's side is chosen by the EV rule again

User 2026-11-29 "Yes, run it" to "Run a forward test on the sim-first side rule next?". It was prompted by the
decision-engine owner's NFL decomposition (`findings_2026-11-29_fair_price_v2_football_overlean.md`, 85846ad6c): NFL's
chosen side was -4.8 pts since 11-13, mostly a selection term. Hypotheses H1-H5 and the decision rule were written into
the lane and pushed (`79e6ac347`, 5:53 PM CST) before the run. Read-only, nice 19, fleet checkout `ac0ef86ea`,
23:53:36-23:53:51Z (15 s, 50 MB). Kit, durable: `C:\SyndicateProd\research\cheat_sheet_side_rule_2026-11-29\` (`side_rule.py`, `run_side_rule.sh`, `side_rule_out.txt`,
`side_rule_pairs.jsonl`).

**What was tested.**
- Since rules v2, `cs.primary_lines` takes, on each player + stat's main line, the side SmartSim projects >= 5% beyond
  the line first (`side_score`), and the better-EV side only when the sim backs neither. v6 and v7 keep it.
- The two rules disagree only where the sim backs one side and the other side has the better EV. Each disagreement is one
  PAIRED item on the same line: units of the sim's side minus units of the EV side, each at its own best price.
- Rows' `primary_locked` was stripped, because a lock follows the rule in force at the day's first build.
- Population: every official sheet, both sides two-sided and featurable, both graded (77 groups dropped as ungraded, a
  push or without a fair).
- Checks: each pair's fairs sum to 1.0000 and the two sides' excess cancels to 0.000, so the pairing is right.

**H1 (decision), FORWARD 11-13..11-28: FAILS. The sim's side did worse than the EV side, beyond noise.**

| window | pairs | sim side W-L | sim minus EV, u per pair | sim side ROI | EV side ROI | sim side excess, pts |
|---|---|---|---|---|---|---|
| forward | 504 | 242-262 | **-0.19 [-0.37, -0.02]** | -11.72% [-19.75, -3.74] | +7.61% [-1.71, +16.87] | -4.35 [-8.62, -0.12] |
| fit (H2, in sample) | 1,182 | 670-512 | +0.18 [+0.06, +0.31] | +6.24% [+0.42, +12.19] | -12.25% [-18.53, -5.79] | +5.33 [+2.23, +8.42] |

- The rule earned its adoption in the fit window: beyond noise, and in NBA, NHL and WNBA on their own. Since 11-13 it
  has reversed. The sim's side now hits 4.35 points below its fair. The EV side also holds a price advantage of about
  2.3 EV points, and that cost is paid on every disagreement.
- **H3 (price):** the EV side's `ev_market` exceeds the sim side's by +2.28 on average. The sim side's own `ev_market`
  averages -3.65: the sim-first rule takes the worse price on purpose.
- **H4 (readings, forward):**
  - NBA -0.36 [-0.70, -0.01] (beyond noise, 118 pairs).
  - NCAAF -0.18 [-0.51, +0.19].
  - NFL -0.24 [-0.55, +0.06] (182 pairs; this is the decision-engine owner's selection term).
  - NHL +0.07 [-0.39, +0.46].
  - Sim side over -0.24, under -0.15.
  - The biggest sim edges did worst: 20%+ -0.34 [-0.60, -0.08], as in section 11.
- **H5 (what a revert changes on the record).** Forward, 60 of the 689 featured bets in the sections that survive v7 sat
  on a disagreement's sim side (Matchups 51, Value 8, QB vs this secondary 1). They went 28-32, -12.7 u, **-21.16%
  [-42.68, -0.11]**. The other 629 went -1.32% [-9.93, +7.09].

**The betting read.** This is the same collapse as sections 11 and 12, measured where it still costs money.
- Before 11-13 the sim's number was worth taking a worse price for. Since 11-13 it is not: the sheet gives up about 2.3
  EV points and gets less than nothing back.
- Nothing upstream is indicated beyond the leads already filed (the market caught up: `sim-projection-info-loss`,
  section 12's lead).

**Proposals (a person decides):**
1. **v8 (the pre-registered decision rule): `primary_lines` picks the main line's side by the EV rule again (the rules-1
   side choice), in every sport.**
   - Every row keeps the sim's number: the "Sim projects" column, and "Our sim" on the row (label, never hide).
   - Value keeps "needs the sim" (v2; section 11 proposal 2). Where the sim backs only the other side, Value cannot
     feature the line, and that is the point.
   - A v2-v7 sheet keeps its own side choice under its stamp.
   - Display only, not a betting change. Built only on the user's yes. **BUILT 2026-11-29 (user "Yes, build v8"), `f46de7e57`, NOT LOADED.** The day's lock now follows the day's rules. A replay with stored locks moves only 5 bets out and 4 in, because 479 side flips were held by locks set under v2-v7; a v8 day locks the EV side from its first build.
   - The build replays v8 against v7 on the forward sheets (`cheat_sheet_scorecard.py --replay 8`) to say what it adds
     as well as what it removes.
2. **For the engine owners (no new lead):** the reversal adds a third measurement of the 11-13 collapse to the lead
   already filed in section 12.

Not proposed: any market, side, sport, price-band or book exclusion. NHL's +0.07 is a reading, not an exception.

## 14. The Matchups forward test -- H1, H2 and H3 FAIL, so the decision rule proposes v9: Matchups stops featuring as a bet section and stays on the page as a trend display; the vs-opponent record beat the price as a threshold before 11-13 and has not since (POST-HOC)

User 2026-11-30 "Yes do it" to "Should I run the Matchups forward test, yes or not yet?".
- Hypotheses H1-H7 and the decision rule were written into the lane and pushed before the run: `3c29fb225`, committed
  2:42 PM CST. The line's own stamp says 2:45; the time was written ahead.
- Read-only, nice 19, fleet checkout `f72ad57a8`, 20:44:31-20:44:51Z (20 s, 64 MB).
- Kit, durable: `C:\SyndicateProd\research\cheat_sheet_matchups_2026-11-30\`:
  - the study: `matchups_verdict.py`, `run_matchups_verdict.sh`, `matchups_verdict_out.txt`, `matchups_members.jsonl`,
    `matchups_pop_vs.jsonl`;
  - the post-hoc reads: `posthoc_fit_admission.py` / `posthoc_out.txt`, `posthoc_threshold_step.py` /
    `posthoc_threshold_out.txt`.

**What it rests on.**
- 218 official sheets. FIT is 10-15..11-12: 139 sheets, all stamped v1. FORWARD is 11-13..11-29: 55 v3, 15 v4 and 9 v5
  sheets.
- Members are Matchups' (`matchup_spots`) live featured bets under each sheet's own stamp, with posted items pinned:
  - 413 forward over 148 games;
  - 1,031 fit.
- Population: every graded, two-sided, featurable primary row, 5,126 forward and 8,655 fit.
  - Rows with a vs-opponent rate (same line, 3+ meetings): 1,119 forward over 176 games, and 2,052 fit.
- **Parity guard PASS.** For each of 6 sports, fit plus forward equal `cs.section_since_launch(record.json)` in count,
  W-L and units, within the record's rounding.
- NBA's forward rows sit almost all on 11-27..11-29, after the evidence fix (section 2): 80 members over 23 games.

**The verdict, forward (11-13..11-29):**

| | bets | W-L | units | ROI [95%] | H1 excess, pts | H2 lift, pts |
|---|---|---|---|---|---|---|
| Matchups | 413 | 225-188 | -13.7 | -3.33% [-13.25, +6.51] | -1.69 [-7.06, +3.78] **FAIL** | +1.91 [-3.65, +7.46] **FAIL** |

- **H3, the signal:** the slope of excess on the vs-opponent rate, over 1,119 rows / 176 games, is +0.25 [-0.97, +1.49]
  per 10 points. **FAIL.**
- H2's lift rests on the 346 members with 10+ matched controls.
- All three fail, so the decision rule proposes v9.

**Readings (pre-registered, H4-H7):**
- **H6 (fit).**
  - The members: ROI +2.39% [-3.67, +8.31], excess +2.11 [-1.19, +5.25], and lift **+5.02 [+1.26, +8.35]**, beyond noise.
    The lift was NBA +12.14 [+3.04, +20.52], WNBA +24.36 [+12.52, +32.98] (7 games) and NHL +5.54 [-0.02, +10.82].
  - H3's slope in fit was flat too: +0.55 [-0.43, +1.55].
- **H4 (apart from form?)** corr(vs rate, L10 rate) is 0.16 forward and 0.23 fit. The vs slope given L10:
  - forward +0.23 [-0.95, +1.43];
  - fit +0.34 [-0.71, +1.38].

  So the vs rate carries nothing linear beyond form in either window. In fit, the L10 slope given vs was +1.19
  [+0.03, +2.38]: section 12's form signal.
- **H5 (the three signals by period, every population row):**

  | period | vs rows | vs-rate slope / 10 pts | L10 slope / 10 pts | sim-edge slope / 10% |
  |---|---|---|---|---|
  | 10-15..10-28 | 975 | +0.34 [-1.20, +1.90] | +1.11 [+0.14, +2.07] | +1.27 [+0.53, +2.05] |
  | 10-29..11-12 | 1,077 | +0.75 [-0.48, +2.00] | +1.54 [+0.63, +2.41] | +1.21 [+0.38, +2.05] |
  | 11-13..11-20 | 400 | -0.38 [-2.69, +1.75] | -0.38 [-1.83, +1.06] | -0.36 [-1.55, +0.83] |
  | 11-21..11-29 | 719 | +0.49 [-0.95, +1.86] | +0.36 [-0.86, +1.72] | +0.63 [-0.36, +1.64] |

  - The L10 and sim-edge columns reproduce section 12's POST-HOC table to the decimal in the first three periods. The
    fourth period adds 11-29.
  - As pre-registered, the linear vs rate cannot test the market lead, because it was never alive.
  - The members by period: lift +7.90 [+2.72, +13.02] in 10-15..10-28, then +2.48, -0.84 and +3.50, all within noise.
- **H7 (forward):**
  - By stamp: v3 -5.06%, v4 -12.62%, v5 +10.39%, all within noise.
  - By side: over lift +0.39, under +2.87.
  - By the member's own vs rate: 2/3-79% lift -2.04 (198), 80-99% **+13.83 [+5.01, +22.87]** (83), 100% -1.30 (65).
    That is not monotone, and the population's same bins run the other way in fit (80-99% -1.60, 100% +8.35). One cell in
    six, read as noise.
  - In fit, the first bin also holds the rows rules 1 admitted on the defense's rank (rate below 2/3).
- **Soccer (a reading):** 31 bets went 7-24 across both windows. Its excess was below its fair beyond noise in both:
  forward -28.88 [-52.09, -6.08] on 13, fit -24.49 [-43.80, -0.61] on 18. Soccer is paper-only. No exclusion follows:
  v9 moves soccer with every other sport.

**POST-HOC (not pre-registered; written after H1-H7 were read).**
1. **Where the season-wide lift came from.** This read is FIT only, so a later forward test of the defense rank stays
   clean. Rules 1 admitted a row on the defense's rank OR the vs record; rules 2 (11-13) kept only the vs record.
   - Members admitted on a strong vs record: 536 with controls, lift **+8.74 [+4.19, +13.04]**. NBA +12.14, WNBA +24.36
     (7 games), NHL +5.54.
   - Members admitted on the defense's rank only: 337, lift -0.90 [-6.86, +4.35] (NCAAF 213, NFL 124).
   - The defense rank over the whole fit population: lift +1.73 [-3.74, +7.27].
   - So rules 2 dropped the half that added nothing. Restoring the defense rank is not indicated.
2. **The section's own threshold.** The step is the mean excess at or above 2/3 minus the mean below it, over rows with
   3+ same-line meetings:

   | window / period | step, pts [95%] | rows >= 2/3 | rows < 2/3 |
   |---|---|---|---|
   | FIT | **+5.62 [+1.24, +9.87]** | 719 (+3.41) | 1,333 (-2.21) |
   | fit NBA / WNBA / NHL / NFL | **+16.45** / **+10.23** (7 games) / +3.58 / -7.13 | | |
   | FORWARD | -1.34 [-7.90, +4.85] | 456 (-2.27) | 663 (-0.93) |
   | forward NBA / NFL / NHL | +1.21 [-11.71, +13.26] (26 games) / +3.22 / -3.82 | | |
   | 10-15..10-28 | +5.75 [-1.09, +12.40] | 324 | 651 |
   | 10-29..11-12 | **+5.71 [+0.30, +11.30]** | 395 | 682 |
   | 11-13..11-20 | -2.90 [-14.61, +8.04] | 171 | 229 |
   | 11-21..11-29 | -0.48 [-7.99, +7.74] | 285 | 434 |

   - The vs record mattered as a threshold, not as a slope. Before 11-13, rows at 2/3+ beat rows below by about 5.7
     points in both fit periods. Since 11-13 they do not.
   - That is the 11-13 pattern of the sim's edge, recent form and the side rule (sections 11-13): a fourth
     measurement, consistent with the market-caught-up lead.
   - It is post-hoc, and the threshold was read only after the linear slope came back flat. Weight it accordingly.

**The betting read.**
- Matchups was the sheet's last selection that beat the price season-wide, and that edge sits in the fit window: NBA
  and WNBA rows with a strong same-line record against the opponent, before 11-13. WNBA's part ended with its season
  (10-31).
- Since 11-13 the members return about the price (-1.69 pts) and add nothing measurable over matched rows.

**What v9 would remove (forward, sections as stamped).** v8's side change is not re-derived here.
- Bets only Matchups featured among the sections still live under v8: 366, 199-167, -16.6 u, -4.53% [-14.97, +5.99].
- The v8 base, 1,478 bets at -2.53%, would without them be 1,112 at -1.87% [-8.21, +4.31]. That does not make the sheet
  win either.
- 254 of the 413 forward bets also sat in another section, mostly ones already retired: Sim vs the line 161,
  Consistency 129, Hot streaks 89.

**Proposals (a person decides):**
1. **v9 (the pre-registered decision rule): Matchups stops featuring as a bet section, in every sport.**
   - Its rows leave All featured picks and the season record from v9's first day. Past days keep theirs under their own
     stamp.
   - It stays on the page as a trend display: the same rows (a same-line record against today's opponent, 3+ meetings,
     2/3+) in the same order, with the meetings and the price. A note gives its record before and since 11-13 (label,
     never hide), as v7 did for the form sections.
   - Display only, not a betting change. Built only on the user's yes. **BUILT 2026-11-30 (user "Proceed" to "Should I build v9 now, or wait for the NBA re-check around 12-04?"), `829731554`, NOT LOADED:** the rows move to `matchup_spots_trend`, a key the record does not hold. A replay on the fleet's 79 sheets 11-13..11-29 removes exactly Matchups' 405 bets (358 from All featured picks) and adds none; record check 79/79.
   - **The caveat is NBA.** It is the sport whose fit edge was largest (step +16.45 over 47 games), and it has only 23-26
     forward games, because its evidence was missing until 11-27. Its forward interval (+1.21 [-11.71, +13.26]) excludes
     neither zero nor its fit edge.
   - The pooled rule does not wait for NBA, and the trend display keeps the rows on the page. This kit's population
     read needs no section, so it can re-measure NBA's step at about 60 forward NBA games (about 12-04), as a reading.
2. **After v9, the bet sections left** are Value, the board's picks (Syndicate picks, Price plays), Game lines: value and
   the player-vs-player sections.
   - None of them selects on a signal measured to beat the price since 11-13.
   - The open question is what the sheet should feature at all. The next measurement that can answer it is closing-line
     grading of every featured bet (the review skill's stated next step). It says whether a section beats the CLOSE
     while results are still noise.
3. **For the engine owners (no new lead):** a fourth measurement of the 11-13 collapse, post-hoc, added to section 12's
   lead.

Not proposed: any market, side, sport, price-band or book exclusion. Soccer's 7-24 is a reading.

## 15. The first v8 day (11-30), graded -- a reading: All featured picks 41-52, -13.9 u (within noise); the loss sits in NBA Matchups and NBA Value; v8's side change is within noise both ways

User 2026-12-01 "Yes, read it" to "Read Monday 11-30's graded record, the first v8 day, now?". Read-only, nice 19,
fleet `a4df9f09e`, 15:53-15:54Z (under 1 s, 34 MB).
- Graded by the 12-01 6:45 AM CST reconcile (06:56Z). Props graded: NBA 243/275, NFL 181/190, NHL 53/82, soccer 121/152;
  record check 224/224.
- Kit, durable: `C:\SyndicateProd\research\cheat_sheet_v8_day_2026-12-01\` (`v8_day_reading.py`, `v8_day_1130.txt`,
  `probe_lock_sim.py`).
- The record re-derived under v8 equals the record as shown, cell for cell.

**The record (one day, 15 games; every number is a reading):**

| section | W-L | units | ROI [95%, by game] | vs fair, pts |
|---|---|---|---|---|
| All featured picks | 41-52 | -13.9 | -14.9% [-37.8, +10.9] | -7.3 |
| Matchups | 15-29 | -17.0 | -38.6% [-61.8, -16.6] | -18.0 [-30.8, -6.5] |
| Value | 6-17 | -10.9 | -47.2% [-91.9, +17.1] | -23.9 |
| Defender matchups | 6-9 | -3.1 | -20.8% | -9.9 |
| Price plays | 13-9 | +3.5 | +16.1% | +7.2 |
| Syndicate picks | 4-3 | +1.4 | +20.0% | +8.5 |

- **By sport (All featured):** NBA 23-36, -14.7 u. NFL 9-9 (-0.6), NHL 8-6 (+1.5), NCAAB 1-0, soccer 0-1.
- **NBA Matchups went 7-18, -11.8 u** (-47.1% [-70.6, -3.9], 7 games). It was the last day Matchups counted; v9 took it
  off the record from 12-01. The same day under v9's rules is 27-34, -7.2 u (-11.7% [-43.3, +25.1]).
- **All 23 of Value's bets were NBA** (6-17). One day; Value's season reading is unchanged (it trails its own fair by
  -3.5 pts [-6.5, -0.4] over 1,177 bets, mostly v1).

**v8's side change** (the only thing v8 changed against v7):
- **Paired test.** The side the sheet showed (its locks) was paired against the side v7 would have shown. v7's side is
  the opposite side wherever the final build's sim backs it and not the shown side.
  - 25 graded pairs over 6 games: NBA 4, NFL 12, NHL 9.
  - The EV side went 13-12. EV minus sim: **+0.13 u a pair [-0.23, +0.78]**.
  - ROI: EV side +5.1%, sim side -7.6%. The fairs sum to 1.0000.
  - Same direction as section 13's H1 (sim minus EV -0.19 over 504 pairs), but within noise.
- **Featured bets it moved.** v7's counterfactual on the same day: All featured 41-48, -10.1 u.
  - v8 removed 4 sim-side entries (2-2, -0.2 u) and added 8 EV-side entries (2-6, -4.0 u).
  - Every moved entry was a Matchups bet, apart from one Defender matchups entry.
  - So on day one the side change cost about 3.8 u, all inside the section v9 has since retired.
  - Section 13's H5 had the forward sim-side bets at -21.2% over 60. Day one goes the other way, on 12 bets over 4 or
    fewer games: noise.
- **Where it still reaches.** With Matchups retired, the side rule now reaches featured bets mainly through the
  player-vs-player sections. Value cannot feature a line whose sim backs the other side (v2's rule).

**Instrument limit.** NBA's morning lock had 41 groups where v7 and v8 differ. The final sheet carries both sides for
only 64 of its 125 locked groups (61 have no other side on it). So only 4 NBA pairs can be graded, and the pairing reads
the final build's sim numbers, not the morning's.

**Proposal: none.** One day decides nothing, and v8 stays. The side rule's next reading is section 13's pair test on v8
days, once about two weeks have graded (about 12-14).

## 16. Closing-line grading of every featured bet -- BUILT (`09eed5677`): since 11-13 Value, Price plays and Defender matchups beat the close, while Skater vs goalie and Defenders on his targets trail it, so the pre-registered rule proposes v10 for those two; Game lines: value cannot be judged (it has no close)

User 2026-12-01 "Yes, build it" to "Build closing-line grading for every featured bet next?" (section 14, proposal 2).
- The measure and the decision rule were pre-registered in lanes.md `6f0136979` (10:20 AM CST), before any section's
  close was read.
- Read-only fleet run of the worktree's scorecard at 16:12Z (34 s, 61 MB).
- Record check 224/224. Closes on 7,726 of the 8,400 featured bets.
- Output: the scorecard's new "Against the close" tables (`scorecard/latest.md` from the first reconcile after a fleet ff).

**What it measures.** Each bet the record counts is joined by card id to the close the reconcile already measured for it
(`<date>.postmortem.jsonl`, `grade_play_cards.closing_fair`): the median per-book no-vig (Shin) fair from each book's
last pre-kickoff quotes on every side of the exact line.
- EV shown: the shown fair x the decimal price the record counts, minus 1.
- The fair's move: the closing fair minus the shown fair, in points.
- **EV at the close:** the closing fair x that price, minus 1. It equals EV shown + move x decimal.
- Intervals are bootstrapped over games. A cell beats or trails the close only when its EV-at-close interval excludes 0.

**The pre-registered decision cells (each section since 11-13, all sports):**

| section | bets with a close | EV shown | fair's move, pts [95%] | EV at the close [95%] | hits vs the close, pts [95%] | games | the rule says |
|---|---|---|---|---|---|---|---|
| Value | 306 of 306 | +3.16% | -0.39 [-0.63, -0.16] | **+2.48% [+2.00, +2.99]** | -1.46 [-8.08, +5.68] | 152 | keep and watch, never size up |
| Price plays | 624 of 624 | +3.25% | -1.17 [-1.43, -0.93] | **+0.92% [+0.38, +1.45]** | -0.65 [-4.67, +3.00] | 385 | keep and watch |
| Syndicate picks | 135 of 135 | +3.21% | -1.30 [-1.72, -0.92] | +0.57% [-0.23, +1.37] | -2.67 [-10.56, +5.03] | 98 | no proposal |
| Defender matchups | 74 of 74 | +1.76% | -0.06 [-0.31, +0.17] | **+1.68% [+1.02, +2.34]** | -2.28 [-11.50, +8.19] | 31 | keep and watch |
| Skater vs goalie | 78 of 78 | -0.86% | +0.07 [-0.26, +0.39] | **-0.82% [-1.61, -0.03]** | -4.65 [-15.11, +5.66] | 50 | propose a trend display |
| Defenders on his targets | 88 of 88 | -1.44% | -0.22 [-0.49, +0.06] | **-1.84% [-2.41, -1.23]** | -7.41 [-15.31, +0.04] | 26 | propose a trend display |
| QB vs this secondary | 11 of 11 | -3.11% | +0.15 | -2.83% | -9.26 | 8 | a reading |
| Game lines: value | 0 of 61 | – | – | – | – | 0 | cannot judge: no close |

**Readings (not decisions):**
- **The retired sections trail the close since 11-13.**
  - Sim vs the line -1.45% [-1.84, -1.03], Hot streaks -1.70% [-2.03, -1.34], Consistency -1.28% [-1.69, -0.87].
    Matchups is within noise at -0.37% [-0.82, +0.05].
  - Each was shown at about -1% EV, and the market did not move its way: it paid the vig without a price edge.
  - A separate instrument agrees with sections 11, 12 and 14.
- **Before 11-13 (v1), the form sections hit ABOVE their close.** Hot streaks +2.54 [-0.18, +5.29], Consistency +2.18
  [-0.32, +4.79], Matchups +2.65 [-0.63, +5.72]: the fit-window edge the earlier sections found. Since 11-13 they sit at
  -1.05, -1.79 and -2.73.
- **The board's picks lose about 1.2 pts of fair before kickoff** (Syndicate picks -1.30, Price plays -1.17), so +3.2%
  EV shown becomes +0.6 to +0.9% at the close. Rows move less (Value -0.39).
  - Part of the picks' move may be fair method: their shown fair is the board's, while the close is the median per-book
    Shin.
  - So the move is a reading. EV at the close does not use the shown fair.

**Instrument check (added after the pre-registration, a reading the rule does not use):** hits vs the close, the hit
rate minus the closing fair.
- **The close is calibrated overall:** -0.21 pts [-1.58, +1.07] over v1's 4,741 featured bets with a close.
- **Value is the one to watch:** -3.28 [-6.54, +0.16] in v1, and -1.46 [-8.08, +5.68] since 11-13.
  - v1 Value's ROI interval (-5.2% [-12.2, +1.9]) sits wholly below its EV-at-close interval (+2.83% [+2.59, +3.07]).
  - So the close may over-rate the outlier best prices Value takes, and Value's "beats the close" may overstate what it
    earns.

**The gap: "Game lines: value" carries no close** (0 of 191 bets: 130 v1, 40 v3, 7 v4, 14 v5).
- Cause: `play_card_results.sheet_postmortem` reads game-line bets from `sheet["sections"]["lines_value"]`, a key no
  sheet stores. Checked on the 11-27/11-28 NFL, NHL, NCAAB, NBA and soccer sheets. So the ledger's game-line branch has
  never written a record.
- The record derives that section with `cs.game_line_sections(lines)["value"]`. The fix is to read it the same way.
- The file is claimed by OPEN lane `result-cards` (session 9e18a0e7, gone; last entry 10-16), so it is not edited here.
- Other thin coverage, all said on the page:
  - Hot form, one-sided: 0 of 42 (a one-sided market has no two-sided close).
  - MLB player-vs-player (v1): 56-64%.
  - Defenders on his targets and QB vs this secondary (v1): 78-79%.

**Proposals (a person decides):**
1. **v10 (the pre-registered rule): Skater vs goalie and Defenders on his targets stop featuring** as bet sections and
   stay on the page as trend displays.
   - Both also lose in results: season -7.0% over 642 bets and -12.6% over 216.
   - Both trail their own shown fair: -3.9 [-7.9, -0.0] and -6.0 [-12.1, -0.2].
   - Skater vs goalie's interval only just excludes 0 (upper bound -0.03).
   - Display only, not a betting change.
2. **Fix the game-line close gap** in `play_card_results.sheet_postmortem`, on the user's word about lane
   `result-cards`'s file. From the next reconcile, game-line bets carry a close; past days' ledgers stay without one
   unless they are re-run.
3. **Value, Price plays and Defender matchups:** keep and watch them. Never size up on the close.

**Loading.** The nightly reconcile task runs the scorecard from `~/Syndicate`, so it takes effect at the next fleet ff
(and an ff ships all of main). Measurement only; betting change no.

Not proposed: any market, side, sport, price-band or book exclusion.

### 16a. CORRECTION (7:00 PM CST 2026-12-01): proposal 1 (v10) was wrong -- both sections already stopped featuring on 11-28 (rules v5); no v10 is built

User "Yes, build v10" to "Build v10, moving those two losing sections to trend displays?". Reading the code before
writing v10 showed the premise false:
- `RETIRED_IN_V5 = ("pvp_skaters", "pvp_receivers")`, and `RETIRED_SECTIONS` dates both 2026-11-28 (user 2026-11-27
  "Build proposals 1-3 as v5 rules").
- Their close cells end on 11-27 (Skater vs goalie 11-13..11-27, Defenders on his targets 11-15..11-27). The bets are
  from v3/v4 sheets, so the close reading CORROBORATES v5; it proposes nothing.
- The pre-registration (`6f0136979`) applied the rule to "the player-vs-player sections" still featured under v9. Read
  correctly, those are Batter / pitcher vs the lineup (MLB, no bets since 11-13), Goalie vs this team, Defender matchups
  and QB vs this secondary.

**The rule, applied as registered: no section the rules in force still feature trails the close beyond noise.**
- Value, Price plays and Defender matchups beat it: keep and watch them.
- Syndicate picks are within noise.
- QB vs this secondary is a reading (11 bets).
- Game lines: value has no close.
- **No v10 proposal.**

**Cause:** the pooled table printed retired sections beside featured ones with the same verdicts.
- Fixed in `a8ea9a4f1`: the scorecard marks each retired section "(retired MM-DD)" and lists it after the decision cells.
  Its verdict becomes "reading, retired: ...", never a proposal.
- Test: `test_main_prints_against_the_close...` (off != on). Fleet run 00:58Z (read-only, 40 s): record check
  224/224; the table shows the 6 retired sections after the 7 cells.
- Still a reading: "All featured picks" since 11-13 trails the close (-0.54% [-0.80, -0.26]), but most of its
  3,063 bets are in sections retired since.

Section 16's other findings stand: the instrument check, Value's watch, the game-line close gap (proposal 2) and the
readings.

## 17. The game-line close gap -- FIXED (`6d254d620`, not loaded): Game lines: value beats the close since 11-13 (+3.41% [+2.87, +3.91], 61 bets); the rule says keep and watch

User 2026-12-01 "Yes, take it" to "May I take play_card_results.py from the result-cards lane to fix the game-line close
gap?". The loan (`sheet_postmortem`'s game-line branch ONLY) is recorded in both lane blocks (`15ca5beca`).

**Measured first** (fleet, read-only, sheets 11-13..11-30):
- Stored sheets carry `sections` (85 of 85) but never `sections.lines_value`.
- The record derives 73 game-line value bets, 61 of them graded.
- 0 posted line entries, so the record's posted pins change nothing here.
- 0 game-line records in any ledger.

**The fix:** when a sheet does not carry `lines_value`, `sheet_postmortem` derives it as the record does
(`game_line_sections(lines)["value"]`). A sheet that stores the section is read as stored.
- The test helper that built "stored" sheets used to add `lines_value`, which no real sheet has. It hid the bug; it no
  longer adds it.
- New test: off != on (2 tests fail on the old code, pass on the new). 319 pass across 31 cheat-sheet, play-card and
  reconcile test files.

**Read-only replay of the fixed ledger** on those sheets: 61 game-line records, **61 with a close**
(`grade_play_cards.closing_fairs`, the reconcile's own call; spreads, totals and moneylines all close).

**The pre-registered cell, Game lines: value since 11-13** (scorecard math, intervals over games):

| bets with a close | games | EV shown | fair's move, pts [95%] | EV at the close [95%] | hits vs the close, pts [95%] | W-L, units |
|---|---|---|---|---|---|---|
| 61 of 61 | 60 | +3.56% | -0.08 [-0.36, +0.13] | **+3.41% [+2.87, +3.91]** | -6.23 [-18.84, +6.71] | 27-34, -5.12 u |

- **The rule says: beats the close, so keep and watch it, never size up on it.**
- By sport: NCAAF +4.11% [+3.79, +4.44] over 31 (beats). NCAAB +2.69% over 23, soccer 4, NBA 2 and NHL 1 are readings.
- **Same caveat as Value (section 16).**
  - The fair barely moves (-0.08). So "beats the close" here says the best price taken sat about 3.5% above the
    market's median fair, both when shown and at the close.
  - Hits run 6.2 points under the close, which is within noise but on the same side as Value's. If that persists, the
    close over-rates these outlier prices.

**With section 16a, the rule's full answer since 11-13:**
- Value, Price plays, Defender matchups and Game lines: value beat the close: keep and watch.
- Syndicate picks are within noise.
- QB vs this secondary is a reading.
- No proposal.

**Loading.** The reconcile runs from `~/Syndicate`, so the fix takes effect at the next fleet ff. Measurement only;
betting change no.
- Each nightly run rewrites the ledgers of the days it reconciles: today, the 2 days before, and catch-up days with an
  open featured bet.
- So 11-13..11-28 keep no game-line records unless they are re-run.
- Until then, the scorecard's pooled Game lines: value cell reads "close on X% of its bets".
- Re-running `write_postmortem` for past days is a fleet write: the user's call.
- The loan returns to `result-cards` once a fleet reconcile has written game-line records.

### 17a. LOADED and re-run (2026-12-02): every game-line value bet since 11-13 carries its close

User 2026-12-02 "Yes, re-run them" to "Re-run the ledger for 11-13 to 11-30 once the fleet carries the fix?".
- The fleet did not carry it, so this lane loaded it: fleet ff `7ca98e9e1` -> `5e865ad81` at 14:09:20Z (8:09 AM CST), ff
  only. The range's only code is this lane's two files (deploys.md 2026-12-02 14:09:20Z).
- The reconcile's own `write_postmortem` then re-wrote the ledger of every reconciled sheet 11-13..11-30 (85 sport-days,
  backed up first in `~/cheatsheet_ledger_backup_2026-12-02/`).
- **Measured against the backup:** +61 game-line value records, 61 with a close, 0 lost, 0 closes lost, 0 fields changed
  on any other record. The dry run had predicted exactly that.
- **The pooled cell now, on the fleet's own ledgers:** Game lines: value 61 of 63 bets with a close, EV at the close
  +3.41% [+2.88, +3.90], hits vs the close -6.23 [-18.24, +6.47]. It beats the close: keep and watch, never size up.
  Section 17's caveat stands.
- The 2 bets left are 12-01 NCAAB game lines: 12-01's ledger was written at 6:53 AM CST by the pre-fix code, and tonight's
  10:50 PM run (the first scheduled run on the fix) rewrites it. Owed: that run's `SCORECARD ... closes=` line and 63 of 63.
- The loan is returned to `result-cards`.

## 18. 2026-12-03: the owed reading MET; v9's first two days beat the close; the daily review's flags now judge the rules in force (`3dde73a12`)

User 2026-12-03 "proceed".

**Owed from 17a, MET.** The 10:50 PM CST 12-02 reconcile was the first scheduled run on the fix.
- 12-01's NCAAB ledger now carries its 2 game-line value records, both with a close, and 12-02 added 2 more (NCAAB 1,
  soccer 1).
- The log's scorecard line carries `closes=` (6:45 AM 12-03 run: `closes=7926/8539`).
- Game lines: value since 11-13: 65 of 65 bets with a close, EV at the close +3.22% [+2.63, +3.77], **beats the close**
  (hits vs the close -7.19 [-18.91, +5.24], the same caveat as section 17).

**v9's first two days (12-01..12-02), a reading.** All featured picks 76-63, +17.1 u, +12.3% [-3.7, +28.6] (within
noise, 59 games). Against the close: +2.01% [+1.32, +2.71], **beats the close**. That is the first rules version whose
whole sheet beats the close, but on 2 days. The pooled decision cells since 11-13 still propose nothing: Price plays
+1.00%, Value +2.58%, Defender matchups +1.85% and Game lines: value +3.22% beat the close; Syndicate picks are within
noise; QB vs this secondary is a reading (11 bets).

**The daily review's flags were stale.** Its 12-03 run listed 9 flags:
- 8 on sections the rules in force no longer feature (Sim vs the line x3, Hot form x3, Matchups x2, one of them
  winning).
- 1 on Price plays at +200 or longer: 36-154 for the season. That is the pre-cap era: before 11-13, 23-121, -45.5 u,
  prices up to +9,000. Since 11-13 (the +250 cap) it is 13-33 over 46 bets, -6.0% [-50.6, +43.2], vs fair -0.8, EV at
  the close +1.89% [-0.6, +4.7]: within noise.
- Every featured pick priced above +250 since 11-13 is from 11-13 itself (9 bets, built before the cap loaded); none
  since 11-14.
- Its "Against the price" list was season-long too: 4 of its 5 entries were retired sections, and the 5th (Value trails
  its own fair, -3.1) mixed in the pre-11-13 Value rule; since 11-13 Value reads -0.5 [-7.0, +6.0].
- **Correction:** `3dde73a12`'s commit message, code comment and skill text said "7 of 9" flags sat on retired sections.
  The count is 8 of 9 (Sim vs the line 3, Hot form 3, Matchups 2). The comment and the skill are corrected in `e08895c22`;
  the commit message stays as pushed.

**The change (`3dde73a12`, reporting only; betting change no).** `scripts/review_cheat_sheets.py`:
- Flags, and "Against the price", judge bets since `FLAG_FROM` = 11-13, the same era as the scorecard's pre-registered
  decision cells (a test pins `FLAG_FROM == CLOSE_POOLED_FROM`).
- Only sections the rules in force still feature can flag. A retired section is listed last, "(retired MM-DD)", as a
  reading.
- The season line stays, as a reading without "FLAG".
- Tests: 3 new, which fail on the old code; 48 pass across the review, scorecard, v7, v9 and reconcile tests.
- Dry run of the new code on the fleet's data (written to the scratchpad only): **0 flags, 0 price flags** (was 9 and
  5). Featured sections since 11-13: Syndicate picks -2.3%, Price plays -0.7%, Value +1.6%, Defender matchups +3.1%, all
  within noise; QB vs this secondary 11 bets, a reading.

**A reading, not a proposal (post-hoc, so it would need pre-registering first):** since 11-13, Price plays' close edge
sits in dogs (+101..+199): +1.84% [+1.2, +2.5] over 391 bets. Near even reads -0.51% [-1.5, +0.4] over 154, and
favourites -0.05% over 87. Syndicate picks show the same shape (dogs +1.03% [+0.0, +2.0] over 76). Neither band trails
the close beyond noise, so the rule proposes nothing.

**Loading.** Loaded on the fleet by an ff-only deploy to `e08895c22` at 16:18:22Z (10:18 AM CST; claimed web, CLEAR, `review_flag_from` 0 -> 1 MET; deploys.md 2026-12-03 16:18:22Z). The first scheduled review on it is tonight's 10:50 PM CST run.

## 19. 2026-12-04: the NBA Matchups re-read -- a reading: NBA's forward step is -0.47 [-9.39, +8.66] over 51 games; the forward interval no longer reaches NBA's fit edge (+16.45), so section 14's caveat resolves for v9; nothing proposed

User 2026-12-03 "Yes, tomorrow" (to "Should I run the NBA Matchups re-read tomorrow, once tonight's games are graded?").
Run 2026-12-04 at 8:20 AM CST, read-only, nice 19, fleet checkout `44a05e8ff`, 14:18:51-14:19:11Z (20 s, 64 MB).
- **What it is.** Section 14's caveat: NBA had the largest fit edge (step +16.45 over 47 games) and only 26 forward
  games, because its evidence was missing until 11-27. It said this kit could re-measure NBA's step at about 60
  forward NBA games, as a reading. One look, planned for 12-04; no decision rule is attached to it, and v9 (Matchups
  as a trend display, loaded from 12-01) stands either way.
- **What it rests on.** 55 graded NBA games since 11-27 (`reconciled.json` scores: 11-27 11, 11-28 5, 11-29 10,
  11-30 7, 12-01 8, 12-02 11, 12-03 3). 47 of them carry a row with a same-line vs-opponent record (3+ meetings), plus
  4 earlier forward games, so 51 forward NBA games and 591 rows. That is short of the ~60 aimed for: 12-03's slate
  had 3 games. The interval scales about as 1/sqrt(games), so 51 vs 60 widens it about 8%; I took the planned look
  on 12-04 rather than a second one later.
- The study is the 11-30 kit, unchanged (`matchups_verdict.py` a byte copy), with FORWARD extended to 11-13..12-03
  (`MV_FWD_TO=2026-12-03`). **Parity guard PASS**: Matchups' members for each of 6 sports equal `record.json` since
  launch (through 11-30, the last day it counted).
- Kit, durable: `C:\SyndicateProd\research\cheat_sheet_matchups_nba_reread_2026-12-04\` (`run_reread.sh`, `matchups_verdict.py`, `verdict_out.txt`, `threshold_step_reread.py`,
  `threshold_out.txt`, the two jsonl files).

**NBA's threshold step** (rows at or above 2/3 minus rows below, excess over the shown fair; bootstrap over games):

| window | step, pts [95%] | rows >= 2/3 / < 2/3 | games |
|---|---|---|---|
| fit 10-15..11-12 | **+16.45 [+4.69, +27.39]** | 142 / 194 | 47 |
| forward to 11-29 (the 11-30 read) | +1.21 [-11.71, +13.26] | 110 / 146 | 26 |
| forward 11-13..12-03 | **-0.47 [-9.39, +8.66]** | 244 / 347 | 51 |
| new days only, 11-30..12-03 | -1.63 [-14.31, +11.61] | 134 / 201 | 25 |

- The forward interval's top, +8.66, is now below NBA's fit point, +16.45. The forward data no longer fit NBA keeping
  its fit-size edge; a smaller one (up to about +8.7) is not excluded, and neither is 0. Section 14's caveat was that
  the forward interval excluded neither. It now excludes the fit edge, so the caveat resolves on v9's side.
- The step is near 0 because both sides sit about 4 points under their shown fair since 11-13 (rows at 2/3+ -4.44,
  below -3.97).
- NBA's linear slope (H3) forward -0.12 [-1.76, +1.48] over 51 games; fit +2.38 [-0.08, +4.70].
- Matchups' own NBA featured bets, forward (11-13..11-30, through v8): 105 bets, 47-58, -12.1 u, excess -6.54
  [-16.66, +4.59], lift -4.45 [-14.76, +7.48], 30 games: within noise, below 0.

**Pooled, every sport (a reading):** forward step -0.65 [-5.53, +4.54] over 235 games (11-30: -1.34 [-7.90, +4.85] over
176). The new days alone -0.68 [-9.41, +8.85] over 57 games. H3's forward slope -0.16 [-1.12, +0.78]. The members'
forward H1 excess -3.25 [-8.33, +1.78] and H2 lift -0.86 [-5.87, +4.46] (471 bets, 161 games). v8's one Matchups day
(11-30) reads 17-30, excess -16.75 [-30.13, -5.76] over 11 games: one day, section 15's NBA loss.

**Readings that do not move anything:**
- H7's member band with vs rate 80-99% reads lift +12.06 [+4.07, +19.94] (102 bets; 11-30: +13.83 over 83). It is the
  same cell section 14 read as noise: 1 of 6, not monotone (2/3-79% -4.81, 100% -5.21), the members' fit band reads
  +3.84, and the population's forward 80-99% bin is +6.53 [-1.60, +14.25] (135 rows), within noise. A band chosen after
  seeing it twice; testing it would need pre-registering it forward on the trend display's rows first. Not proposed.
- The kit's "What a v9 would remove" block now prints 0 bets: the fleet's `cs.RETIRED_SECTIONS` includes Matchups since
  v9, so the block is empty by construction. Section 14's numbers stand.

**The betting read.** Nothing proposed. v9 stays as loaded; the trend display keeps NBA's rows on the page, labelled.
NBA's fit-window threshold edge is not visible since 11-13: section 14's fourth measurement of the 11-13 pattern now
holds for NBA too.
