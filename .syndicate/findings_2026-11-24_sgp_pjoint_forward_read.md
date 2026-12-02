# SGP `p_joint` forward read (todo #743 (c), prereg §8): NOT SHOWN in every gated cell

**Read 2026-12-02 ~1:16 PM CST**, late. The registered 11-24 run (task `sgp-pjoint-forward-read-1124`) stopped on an
interrupted tool call and recorded nothing, and that task is no longer registered in the app. Amyn said "yes to all"
(12-02 1:13 PM CST, via the project coordinator), which included re-arming #743. The owner lane `syndicate-decision-engine`
(session 3ad51ed8) ran the registered procedure as written, in this session. READ-ONLY: nothing on the fleet changed,
and no model changed. Betting change: no.

The registration is unchanged by the late read: the window is bounded by FREEZE (below), so no ticket after it is in the
test. Tickets dated <= FREEZE may have been graded after 11-24; the graded files' mtimes are below.

## Verdict

**NOT SHOWN, under the registered §3 rule, in every gated cell. `gap_is_real` = FALSE.** Holm over {pooled, NHL, NBA,
NFL}: no rejection (smallest p_holm 0.289). The standing finding holds: **keep `p_joint` as built**.

| Cell (clean, primary) | Tickets / games | Mean `p_joint` | Realised | CITL = p - y [95% CI] | Cluster-bootstrap CI | MDE80 | p (Holm) | Verdict | 10-27 read |
|---|---|---|---|---|---|---|---|---|---|
| **Pooled** | 3,014 / 284 | 25.8% | 24.4% | **+1.4 [-1.3, +4.1]** | [-1.4, +4.2] | 3.9 | 0.31 (0.63) | NOT SHOWN | +1.7 [-3.1, +6.4] on 971 / 139 |
| NHL | 2,024 / 141 | 20.3% | 21.3% | **-1.1 [-4.2, +2.0]** | [-4.2, +1.9] | 4.4 | 0.49 (0.63) | NOT SHOWN | -1.6 [-7.1, +4.0] on 482 / 65 |
| NBA | 517 / 99 | 42.5% | 35.0% | **+7.5 [-0.7, +15.6]** | [-0.4, +15.3] | 11.6 | 0.072 (0.29) | NOT SHOWN | +4.8 [-7.2, +16.9] on 262 / 39 |
| NFL | 442 / 40 | 30.7% | 24.4% | **+6.2 [-0.6, +13.1]** | [-0.1, +12.3] | 9.8 | 0.075 (0.29) | NOT SHOWN | +3.6 [-5.5, +12.7] on 160 / 24 |
| WNBA (not gated) | 19 / 2 | 41.8% | 26.3% | +15.5 [-15.8, +46.8] | | 44.8 | | reported | +10.1 on 38 / 5 |
| MLB (not gated) | 12 / 2 | 42.7% | 83.3% | -40.7 [-120, +39] | | 114 | | reported | +5.2 on 29 / 6 |

All values are percentage points. Every gated sport passed §3's 20-game floor (NHL 141, NBA 99, NFL 40).

**Watch, as registered: NBA and NFL lean OVER.** Both point estimates grew from the 10-27 read (NBA +4.8 -> +7.5, NFL
+3.6 -> +6.2), and both 95% CIs now reach -0.7 / -0.6, just short of excluding 0. Neither passes Holm. NBA was the
registered watch: largest nudge contribution, weakest power (MDE80 now 11.6, was 17.2). This is a lead, not a finding;
§6 below is descriptive.

## Trigger and FREEZE (§8)

Clean settled games per sport, ticket date >= 2026-10-27: NHL 248 (30th on 10-31), NBA 194 (30th on 11-04), NFL 69
(30th on 11-15). **TRIGGER = 2026-11-15**: every sport reached 30, and TRIGGER <= 11-23, so **FREEZE = 2026-11-15**
(the trigger branch, not the 11-23 date leg). NFL bound, as projected on 10-28 (~11-15/16).

## Coverage (§9)

| sport | dates (first..last, n) | ledger rows | as graded | clean | clean games | after FREEZE |
|---|---|---|---|---|---|---|
| NHL | 10-27..11-15, 20 | 4,214 | 2,047 | 2,024 | 141 | 1,304 |
| NBA | 10-27..11-15, 19 | 1,588 | 558 | 517 | 99 (103 as graded) | 672 |
| NFL | 10-29..11-15, 8 | 1,130 | 460 | 442 | 40 | 451 |
| WNBA | 10-29..10-31, 2 | 57 | 19 | 19 | 2 | 0 |
| MLB | 10-27..10-28, 2 | 41 | 12 | 12 | 2 | 0 |

Every sport's first date >= 10-27 and last <= FREEZE. Reconstruction: 100% of priced tickets reproduced in every sport
(max abs error 5e-05).

## Censoring (as graded vs clean) and slope (§4)

- As graded, pooled: +2.1 [-0.6, +4.8] on 3,096 / 288. The censoring term G_censor is **+0.7 [+0.5, +1.1]** pooled, NHL
  +0.2, NBA +2.5, NFL +0.4. On 10-27 it was +2.4 pooled and +4.3 NHL, so the (a)+(b) grader fix (`84967f75`) removed most of it.
- Slope b (outcome on `p_joint`): pooled 0.92 [0.74, 1.10]; NHL 0.99 [0.79, 1.19]; NBA 1.10 [0.24, 1.95]; NFL 1.16
  [0.65, 1.67]. All are consistent with 1 (p 0.39 / 0.91 / 0.83 / 0.54).

## §6 decomposition (DESCRIPTIVE: §3 did not reject)

- NHL: G_A (the independence product) -4.4 [-7.6, -1.2], so the raw legs under-predict NHL tickets. Pairs: both-hit rate
  45.4% vs copula 43.0%, excess +2.4 [+0.05, +4.7] on 6,038 pairs / 141 games. The NHL correlation is mildly
  under-stated. Leg means are calibrated (g_m -0.4 [-1.8, +1.0]).
- NBA: G_A +1.1 [-6.8, +9.0]; leg g_q +2.7 [-0.4, +5.7]; pair excess -2.6 [-7.9, +2.7]. No single source stands out.
- NFL: leg g_m **+4.1 [+0.3, +7.9]** and g_q +5.0 [+1.1, +8.8] on 660 legs / 40 games. The NFL over-prediction sits in the
  legs, not the copula (pair excess -3.3 [-9.3, +2.7]).

## Provenance

- Fleet head at snapshot: `190ab973f`. The fleet contains `84967f75` (#743 (a)+(b)) and `f2062fb3` (#743 (d)).
- Snapshot 19:15:21-19:15:24Z (1:15 PM CST), sha256 prefixes: nhl ledger `693157c38a9514b2` / graded `45283dc56c98574d`; nba
  `815452222c5b9fd9` / `bd5b229e7f338766`; nfl `3d3cf9c0161af66a` / `7d0ba1d6f8c169c0`; wnba `ee35eadfb5e7e837` /
  `7dec465bfbf9b691`; mlb `7f13680c75215899` / `6541485095197591`. Every graded file's mtime is 2026-12-02 12:54Z, from
  that morning's nightly grader (healthy).
- Script: `scripts/sgp_pjoint_calibration.py` at origin/main `2dfcbf2ef` (also the PYTHONPATH worktree),
  scratch copy with exactly the two registered byte edits: `FREEZE = "2026-11-15"` and `SEEN_LAST = "2026-10-26"`. The
  breakdown label "unseen_10-26" means "forward window".
- Scratch: `C:\tmp\sgpfwd\` (`snap_manifest.txt`, `snap_full\`, `snap\`, `sgp_pjoint_calibration_fwd.py`, `report.json`,
  `run.log` exit 0, `run.err` empty).

## Recommendation

Keep `p_joint` as built; #743 (c) is done. The NBA and NFL over-lean is the open lead. If anyone wants it, it needs a NEW
pre-registration on tickets after 11-15 (1,123 NBA+NFL ledger rows after 11-15 already exist), with NFL leg calibration as the
named mechanism. It is not a model change now.
