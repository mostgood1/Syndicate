# Layer 2 Games Rail monitor — Thu 12-03 (day 19)

Lane `layer2-rail-monitor`, session d58574cb. Lean mode: the Windows task SyndicateRailWatch reads every 20 min; the
nightly close (cron b0d262f9, fired 1:17 AM 12-04) writes the DAILY SUMMARY here.

## DAILY SUMMARY -- Thu 12-03 (day 19), closed 1:24 AM CST 12-04

The Windows task took **42 readings**, from 10:04 AM to 1:03 AM CST. **A midday hole:** the 11:03 and 11:23 AM ticks
logged nothing, the 12:03 PM probe failed (`_read_status`, 261 s) and the 12:23 PM probe timed out (302 s). The
board published nothing from 11:01 to 11:45 AM (2,608 s) and again to 12:16 PM (1,881 s), in the same window. The PC
ran out of disk space on 12-03, and the user compacted the WSL disk that afternoon (the deploys.md host-restart entry).
That is the likely cause, but it was not measured. Readings were OK from 12:43 PM to the end, through both host restarts.

POP_START is 16:00Z. The by-date finals were NBA 3, NCAAB 24, NHL 12, WNCAAB 60, soccer 87 and NFL 1, all scored.
Flags are graded on their first sighting (`C:\tmp\railmon\grade_2026-12-03_out.json`): **238 unique, 238 graded**.

### The grade

| bucket | flags | games | W-L | hit | fair | hit - fair, 90% CI (game-clustered) |
|---|---|---|---|---|---|---|
| **ALL** | 238 | 48 | 114-123-1 | **0.481** | 0.488 | [-0.074, +0.056] |
| P3 first reading: yes | 65 | 28 | 38-26-1 | 0.594 | 0.475 | **[+0.009, +0.224]** |
| P4 fair < 0.40 | 25 | 9 | 5-20 | 0.200 | 0.174 | [-0.115, +0.258] |
| P5 NCAAB full totals | 45 | 21 | 25-20 | 0.556 | 0.503 | [-0.103, +0.211] |
| sport: NBA | 48 | 3 | 18-30 | 0.375 | 0.398 | [-0.124, +0.101] |
| sport: NCAAB | 141 | 24 | 76-64-1 | 0.543 | 0.512 | [-0.054, +0.110] |
| sport: NHL | 11 | 7 | 4-7 | 0.364 | 0.495 | [-0.316, +0.097] |
| sport: WNCAAB | 37 | 13 | 15-22 | 0.405 | 0.509 | [-0.274, +0.070] |
| sport: soccer | 1 | 1 | 1-0 | -- | 0.517 | -- |
| full-game spreads | 59 | 34 | 21-38 | 0.356 | 0.462 | **[-0.197, -0.015]** |
| segment totals | 48 | 20 | 33-15 | 0.688 | 0.530 | **[+0.040, +0.260]** |

**The flags did not clear 0** (238 flags in 48 games, a light Thursday; 12-02 had 626 in 98). They were 0.7 pp below
fair on the point. The model's mean p was 0.587 against a 0.481 hit, ~11 pp over-confident on its own side (12-02:
~9 pp; #847). Across the 15 graded days 11-19..12-03, the flags are above fair on the point on 13; the CI clears 0
above on 4 days and below on none.

- **Full-game spreads lost:** 21-38, CI clears 0 below. NBA's were 0-8 and NCAAB's 15-23. 12-02 was also below fair
  (79-102).
- **Overs won and unders did not:** overs 25-7 (0.781 vs 0.489, CI clears 0), unders 47-56. Segment totals went 33-15.
- **NBA's long shots** went 1-13 (0.071 vs 0.254, CI clears 0 below), in only 3 NBA games.
- About 35 slices are graded each night, and many are nested, so two or three clearing 0 at 90% is what chance alone
  gives. None of these is a finding on one day.

### Pre-registered verdicts (standing P1-P6, P8)

| # | prediction | result | verdict |
|---|---|---|---|
| P1 | 0 rail-card contradictions | 0 at all 42 readings; 0 skew-consistent; 0 `ours_resim_tick` | **MET** |
| P2 | board publication gap median <= 600 s, none > 1,800 s, 5:30-10:30 PM | 57 publications, median **284 s**, max **584 s** (10:29-10:38 PM), 0 over 600 s (`p2_boardpub.py`) | **MET** |
| P3 | first-reading flags at or below fair | 0.594 vs 0.475, **+11.9 pp**, 65 flags / 28 games, CI [+0.009, +0.224] | **NOT MET, upward** (the first night its CI clears 0 above) |
| P4 | long shots (fair < 0.40) at most fair + 2 pp | 0.200 vs 0.174, +2.6 pp, 25 flags / 9 games | **NOT MET on the point, within noise** |
| P5 | report NCAAB calibrated live full totals | 45 / 21 games, 0.556 vs 0.503; under 40 (0.500) / over 5 (5-0); the flagged lines went over 25 of 45 | report |
| P6 | 0 pregame NCAAB / WNCAAB totals flags | 0 at all 42 readings | **MET** |
| P8 | score floor: 0 college calibrated full totals below the score | 0 of 1,820 rows | **MET** |

**P3 missed in the good direction.** First sightings beat fair, and the same population read another way agrees: the
flags with no earlier line in the day went 31-15 (CI [+0.066, +0.291]). Earlier nights were above fair on the point
but inside noise (11-19 to 11-23). This is the population the rail's green list v1.1 rule `G1_ncaab_totals_first`
reads (loaded 12:43 AM 12-04). One night is not a finding.

**P2 was the tightest evening yet** (12-02: median 434 s, max 1,548 s). The median evening build was ~185 s, and the
busiest reading had 57 live games (7:43 PM).

### Owned readings

- **The live buyer's tag fixes (`8869f8bad`): MET.** They were loaded at 11:29 AM by lane `live-verdict-price-paid` on
  the user's "proceed" (`27f5dead9`), and the workers that write the price loaded at the 1:31 PM host restart. So the
  load this lane asked about on 12-03 is already done. Read at 1:19 AM 12-04 from the served 12-03 board
  (`POST /api/intelligence/query`, 3,140 cards):
  - the one bought card reads "bought at Kalshi +117; bought at Polymarket +117 (as of 12:04 AM CT)";
  - 8 cards read "Not in the live buyer's last build (12:04 AM CT)";
  - 0 cards read "Picked after".
- **The probe:**
  - missed 0, held 12 rows in 7 games (all `end_game_state_stale`), and 0 drift from the page's limits;
  - **false 1** at 10:43 PM (UC Riverside @ UC Irvine, H2 spread, a 18.2 pp gap): its age was 180.5 s against the
    180 s limit. The probe stamps its clock a moment after the page judged the row, so this is a boundary case and not
    a page fault.
- **#873's European afternoon stack** is still owed, on Saturday 12-05.
- KC @ LAR (7:15 PM) was the NFL band game. The reading for its display-only spread belongs to lane
  `live-state-freshness-guard`. R-F (#850) was not owed.

### What the day found

- **Dark rows: 23** (12-02: 134), with a peak of 10 at 7:23 PM (56 live games).
- **Odds sweeps refused: 104 of 423 launched** by the row sum (12-02: 293 of 542).
- **Games with no live model: 23** (12-02: 47):
  - `in_intermission` 5 and `key_player_out` 5;
  - `no_margin_anchor` 4, WNCAAB (#870, 12-08 item Q);
  - one each: `resimmed_no_row_model`, `resimmed_few_priced_rows`, `uninformative_probability`,
    `resimmed_lane_joined_rows_withheld`, `not_in_resim`, `regulation_over`, `resimmed_model_by_helper_read`,
    `no_plays`, `on_floor_incomplete`;
  - 0 orientation-reversed (I-29).
- **The 12:40 AM drained down/up showed as expected.** The drain ran from 12:08 AM and stops board builds, so the 12:23 AM
  reading saw a 1,059 s publication gap and the NHL child 891 s old.
- **A game with no chip on 12-04's board:** NCAAF North Dakota State @ New Mexico (8 PM CST 12-04). It has 3 shortlist
  rows and no chip in the 4 readings from 12:03 to 1:03 AM. Without a chip it gets no card. It will be read again at the
  12-04 close.

### Loads (12-03 slate, through the close)

| time | change | betting change | how |
|---|---|---|---|
| 10:12 AM | Past-date NBA finals get their score; live NFL down & distance (PR #151) | no | ff to `209827712` + reload-web |
| 10:18 AM | The daily cheat-sheet review judges the rules in force (#862; a report script) | no | ff to `e08895c22` only |
| 10:23 AM | Model scorecard: the fill for finals with no score is held to shadow | no | ff to `e84cdc32a` only |
| 11:29 AM | **This lane's live tag fixes**: the order's price on bought / resting, and the new not-judged-yet wording (lane live-verdict-price-paid, user "proceed") | no | ff to `27f5dead9` + reload-web |
| 1:31 PM, 3:28-3:34 PM | Unplanned: two WSL down/ups during the user's disk compaction. The workers loaded `27f5dead9` (default-off switches, logging, display); env unchanged | no | host restart |
| 11:52 PM | Rail colours: yellow borderline, red no bet, NBA uncoloured, no green until a forward grade | no | ff to `ca060eed5` + reload-web |
| 12:03 AM 12-04 | Rail green by graded group with a reason: SIM EDGE vs PRICE EDGE; new `/api/model-scorecard/rail-cells` | no | ff to `72a96bdb2` + reload-web |
| 12:40 AM 12-04 | The nightly data backup keeps 2 snapshots; all three roles on `72a96bdb2` | no | drained down/up, no ff |
| 12:41 AM 12-04 | A PRICE EDGE badge on live prop groups whose price return holds | no | ff to `834e8d7b9` + reload-web |
| 12:43 AM 12-04 | Rail green list v1.1 (NCAAB first-sighting totals rule, p band 0.10-0.90) | no | ff to `22e1231e6` + reload-web |

Not loads: PR #150 and PR #162 (merged to main, loaded with a later ff) and the 1:10 AM #880 attempt (aborted, nothing
loaded).

**Owed at the 12-04 close.** The three rail-colour loads (11:52 PM, 12:03 AM, 12:43 AM) were recorded under this
lane's name. Each owes a reading on the 12-04 live slate:
- NBA cards carry no colour;
- college flagged cards show yellow or red;
- a flagged WNCAAB total shows the teal PRICE EDGE;
- nothing is green outside the graded groups.

The 12:43 AM entry also names a float follow-up: a gap of exactly 0.60-0.50 computes as 9.999 points and misses the
>= 10 rules.

### Open user decisions

- **The 12-08 window:** the LOAD YES ask for items A-Q comes 12-07 2:00 PM CST.
