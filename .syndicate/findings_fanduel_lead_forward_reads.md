# FanDuel-led stale-book forward reads (lane `fanduel-lead-forward`, todo #831)

Pre-registration: `.syndicate/findings_2026-11-17_fanduel_lead_forward_preregistration.md` (main `ae2051b10`).
Instrument check: `git diff ae2051b10 origin/main -- scripts/momentum_lag_study.py` was empty, so no amendment was needed.

## LOOK 1 -- 2026-12-16 (CST)

- **Ran:** 2026-12-16, about 10:00 AM CST (scheduled task `fanduel-forward-look1-1216`). The run finished about 9-10 minutes after it started. Output file: `/home/amyn/fanduel_forward/look1/summary_outcome.json` (WSL); stdout copied to `C:\tmp\fanduel_forward_look1_stdout.json`.
- **Command** (from the worktree `C:\tmp\syndicate-sessions\fanduel-lead-forward`):

```
MSYS_NO_PATHCONV=1 wsl -d Ubuntu-24.04 --cd / -- bash -c 'cd /mnt/c/tmp/syndicate-sessions/fanduel-lead-forward && nice -n 19 ionice -c3 python3 scripts/momentum_lag_study.py --pass outcome --sports nba,nhl,nfl,ncaaf,ncaab,soccer,mlb,wnba --theta 0.02 --e-min 0.01 --detected-after 2026-11-18T06:00:00Z --now 2026-12-16T12:00:00Z --forward-look 1 --out /home/amyn/fanduel_forward/look1'
```

- **Detection window read:** 2026-11-18T06:33:12Z to 2026-12-16T02:53:19Z.
- **Event gate:** arm A has 591 event clusters, which clears the registered minimum of 200 for look 1.

### Arms (EV vs consensus close, event-cluster bootstrap, 2,000 resamples)

| arm | n | events | mean EV vs close | 95% CI | z | vs boundary 2.797 |
|---|---|---|---|---|---|---|
| A: replication (FanDuel leader, EV at the move's fetch) | 2,934 | 591 | +0.88% | [+0.44%, +1.35%] | 3.70 | **crosses** (A REAL) |
| B: still there 5..30 min later | 1,096 | 310 | +1.01% | [+0.12%, +1.90%] | 2.19 | does not cross |

Arm B's bets, priced at the move's fetch: n 1,096, mean +0.98%, CI [+0.08%, +1.87%], z 2.12.

### Registered verdict

- Output verdict string: `A REAL (stop A); B not yet -> read B again at look 2`.
- Check against the registration: arm A's z of 3.70 is at or above the look-1 boundary of 2.797, so A is REAL and arm A stops. Arm B's z of 2.19 is below 2.797, so B has not crossed. PROCEED needs B to cross at look 1 or look 2, so it is not reached yet. The rule is "REAL, B not yet: read B at look 2", so the verdict matches the registered rule. This is CONTINUE, not FINAL.

### Arm A by re-read status (descriptive only, not decision-bearing)

| status | n | events | mean EV at move's fetch | 95% CI | z |
|---|---|---|---|---|---|
| confirmed (still there 5..30 min) | 1,096 | 310 | +0.98% | [+0.08%, +1.87%] | 2.12 |
| moved (price worse by re-read) | 288 | 158 | +3.82% | [+2.44%, +5.35%] | 5.26 |
| gone (key no longer quoted) | 9 | 9 | -1.31% | [-1.97%, -0.64%] | -3.92 |
| no fetch (no re-read in 30 min) | 1,541 | 303 | +0.26% | [-0.19%, +0.70%] | 1.17 |

Status counts sum to 2,934 (confirmed 1,096 + moved 288 + gone 9 + no_fetch 1,541).

### Arm A by sport (descriptive)

| sport | n | events | mean | 95% CI | z |
|---|---|---|---|---|---|
| nba | 1,338 | 170 | +0.59% | [+0.14%, +1.06%] | 2.44 |
| nfl | 565 | 58 | +1.89% | [+0.72%, +3.27%] | 2.90 |
| ncaaf | 376 | 74 | +1.96% | [-0.02%, +4.07%] | 1.86 |
| ncaab | 279 | 121 | +1.40% | [-0.20%, +3.19%] | 1.68 |
| nhl | 222 | 102 | -0.51% | [-1.04%, +0.08%] | -1.79 |
| soccer | 154 | 66 | -1.97% | [-4.21%, +0.25%] | -1.72 |

### Coverage by sport (top-level `coverage`)

| sport | shards | events | rows | dates with completed pregame | dates with heartbeat | intersection dates (first to last) |
|---|---|---|---|---|---|---|
| mlb | 23 | 36 | 843,820 | 23 | 3 | 3 (2026-10-26 to 2026-10-28) |
| nba | 69 | 449 | 29,103,610 | 68 | 49 | 49 (2026-10-25 to 2026-12-15) |
| ncaab | 46 | 1,908 | 5,816,590 | 45 | 45 | 45 (2026-11-01 to 2026-12-15) |
| ncaaf | 75 | 574 | 8,718,633 | 61 | 38 | 38 (2026-10-27 to 2026_wk9) |
| nfl | 83 | 160 | 10,562,037 | 73 | 45 | 45 (2026-10-25 to 2026_wk9) |
| nhl | 76 | 541 | 5,402,846 | 75 | 50 | 50 (2026-10-25 to 2026-12-15) |
| soccer | 95 | 1,176 | 15,204,467 | 76 | 51 | 51 (2026-10-25 to 2026-12-14) |
| wnba | 13 | 19 | 857,199 | 13 | 3 | 3 (2026-10-26 to 2026-10-31) |

MLB and WNBA have only 3 dates with a heartbeat, so their arm-A cells are thin. Recorded as-is.

### Next

- **Verdict: CONTINUE.** Arm A is REAL and stops. Arm B has not crossed the look-1 boundary, so it is read again at look 2.
- Look 2: `fanduel-forward-look2-0113`, on 2027-01-13, using `--now 2027-01-13T12:00:00Z --forward-look 2`. The backup task fires 2027-01-14.
- PROCEED is still possible if B crosses at look 2. PROCEED would mean designing an outcome-graded feed test, not building a feed. If B does not cross, the verdict is REAL_NOT_ACTIONABLE.
- Nothing was deployed, restarted, or changed in env or code. Read-only.
