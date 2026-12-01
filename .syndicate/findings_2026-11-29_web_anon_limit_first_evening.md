# Findings 2026-11-29 -- todo #857's first live evening after the 1,500 MB web recycle limit

Lane `web-anon-limit-evening-1129` (session 271cf17b, scheduled task `anon-limit-evening-read-1129`). READ-ONLY on the
fleet: nothing deployed, restarted or edited; no claim taken. Authority: the user, 2026-11-29 ~12:15 PM CST (18:15Z),
session 9ef6a9cf, "Yes, schedule it" to "Schedule the P1-P9 readings for 11:15 PM CST tonight?".

## Question

Did `WEB__SYNDICATE_WEB_WORKER_ANON_LIMIT_MB=1500` (LOADED 2026-11-29 08:23:28Z = 2:23 AM CST by a drained full down/up;
deploys.md entry `2026-11-29 08:23:28Z`, ledger `2bd2fc224`) do what
`findings_2026-11-20_web_recycle_anon_limit.md` "PRE-REGISTERED PREDICTION" says, on the first live evening,
2026-11-29 5-11 PM CST (23:00Z 11-29 .. 05:00Z 11-30)? The table in that file is the authority. The thresholds the task
prompt copied match it; no difference found.

## Instrument

All run in WSL at `nice -n 19`, `python3 -I`; sha16 checked before use, all MATCHED:

| script | sha16 |
|---|---|
| `C:\tmp\ncc_9ef6\p857\p857_evening.py` | 4a9fac2246d1b7a5 |
| `C:\tmp\ncc_9ef6\p857\vm_snap.sh` | 29b21835f87ca5da |
| `C:\tmp\ncc_9ef6\p857\oom_now.sh` | 2a7dd52db42b692e |
| `C:\tmp\w857\web_anon_curve.py` | 57a0647f54754991 |
| `C:\tmp\w1124_853\coldread_attrib.py` | f758c75dc4b0568c |

- Windows: after = 2026-11-29T23:00Z..2026-11-30T05:00Z (5-11 PM CST 11-29); base = 2026-11-28T23:00Z..2026-11-29T05:00Z
  (5-11 PM CST 11-28, pre-load).
- A second pass over the CLEAN part (my choice, same reader): after = 00:56Z..05:00Z (6:56-11:00 PM CST, 4.07 h, from
  2 min after the full restart); base = 01:14Z..05:00Z 11-29 (after the 11-28 refresh-worker TERM).
- Receipts in `C:\tmp\ncc_9ef6\p857\`: `vm_noon1129.txt` (18:20:26Z), `vm_11pm1129.txt` (05:16:20Z), the extract dir
  `x_1129\` (87,315 web events, 32,387 memory snapshots, extract_rc 0), `reading_1129.json` (rc 0),
  `reading_1129_clean.json` (rc 0).
- **`vm_5pm1129.txt` was MISSING**, so the P5 start is the noon snapshot (18:20Z). The window is wider (10.9 h), so a 0
  there is still 0.
- dmesg is readable (rc 0, 1,876 lines), but its ring starts at [169957 s] after boot (~10:30 AM CST 11-28). That
  covers the whole evening; it no longer holds the known pre-load kill at [143695 s].

## Confounds

The whole evening is **CONFOUNDED** by the registered rule. Board queries were 244, so the < 30 rule does not apply. A
co-tenant is ruled out: `non_fleet_over_2GB=0` at noon and at 11 PM; the 5 PM snapshot is missing. Inside the window:

- master `Handling signal: hup` (reload-web, every worker replaced) at **23:31:39Z** (`ac0ef86ea`, cheat-sheets v7),
  **00:22:12Z** (`aa2b23e76`, rail stale-state hold) and **00:48:21Z** (`62cc5ca89`, cheat-sheets v8);
- a **drained full down/up**: `Handling signal: term` 00:54:14Z, then `Starting gunicorn` 00:54:23Z (`349675174`, NBA
  live re-sim workers=2; env compare: only the live-odds key added, so web kept 1500);
- deploys.md also has a live-odds-worker TERM at 23:12:35Z and an ff-only at 03:26:07Z (`75ff08ce2`, no restart).

After 00:56Z the window is clean: no master line, no deploy that restarts. The baseline is itself confounded: HUPs at
00:36:13Z and 00:45:55Z, and a refresh-worker TERM at 01:13Z 11-28/29.

## Readings

| # | reading, after (5-11 PM CST 11-29) | clean part (00:56-05:00Z) | 11-28 evening (context) | registered | verdict |
|---|---|---|---|---|---|
| P1 | 0 memory + 1 max-requests in 6 h = **0.17/h** | 0 + 1 in 4.07 h = 0.25/h | 244 memory (40.7/h), 199 hard | <= 2/h; FALSIFIED > 4 (baseline 13.7-28.5) | **PREDICTED** (whole window confounded; clean part also PREDICTED) |
| P2 | 2 workers held the full board >= 60 min; delta median **+206.8 MB** (n_deltas 2, max 206.8); 0 hard recycles | same 2 workers, +206.8 | 0 workers held it (all recycled) | <= +150; FALSIFIED > +300 or a slow hard recycle | **NEITHER** (n 2) |
| P3 | web workers RSS sum p50 **2,354 MB**, p90 2,460, max **2,770** (1,975 snapshots) | p50 2,359, max 2,528 | p50 834, max 2,126 | p50 2.0-2.5 GB, max <= 3.5; FALSIFIED > 3.6 | **PREDICTED** |
| P4 | accounted p50 **10,834 MB**, p90 11,490, max **12,909**; roles-only p50 10,010, max 11,168 | p50 10,790, max 12,720 | p50 10,037, max 12,585 (roles-only 8,840 / 11,385) | p50 <= base + 1.3 GB (11,337 on this reader; 8.7 GB on the registered 7.4); max <= 11.5; FALSIFIED > 12.5 | **FALSIFIED on max** (12,909 > 12,500); p50 within base + 1.3 on this reader, over on the registered 7.4 GB |
| P5 SAFETY | `oom_kill` 1 -> 1 (delta **0**, 18:20Z-05:16Z, 10.9 h); dmesg 0 OOM lines; gunicorn SIGKILL in window 0. pswpin +10,226,568 pages, pswpout +4,521,128 (no threshold) | -- | 0 | 0; any fleet victim = ROLL BACK | **OK (no rollback owed)** |
| P6 | boot-cold **1.6%** (4 of 244 queries) | 0.5% (1 of 183) | 19.2% (87 of 452) | <= 3%; FALSIFIED > 8% | **PREDICTED** |
| P7 | 0 `WORKER TIMEOUT`, 0 dumps in the window | 0 / 0 | 0 / 0 | kills 0, dumps <= pre-load rate (1 in 3 days); FALSIFIED by a kill of a worker > 20 min old | **PREDICTED in the evening; FALSIFIED on the day** (see below) |
| P8 (secondary) | game-chips p50 **902 ms** (n 541), p90 3,557 | 784 ms (n 382) | 2,581 ms (n 431) | <= 0.9x = 2,323 | **PREDICTED** (confounded: #871 changed past-date chips at 18:50Z) |
| P9 | 4 exit pairs < 30 s: 3 within 180 s of a HUP (reload) and 1 at 00:54:14Z (gap 0.6 s) that is the drained down/up's TERM, not a recycle | 0 pairs | 7 pairs, 3 non-reload (23:02, 00:44:50, 03:46:39Z) | 0; FALSIFIED by any | **PREDICTED** (0 genuine double recycles) |

**Since the load** (08:23:28Z .. last line 05:03:07Z, 20.66 h):
- 14 master lines: the load itself, then 8 HUPs and the 00:54Z restart.
- **6 `WORKER TIMEOUT` kills, all on the afternoon of 11-29**. Gunicorn SIGKILLed each one 2-60 s later, so these are
  timeout follow-ups, not OOM kills:
  - 19:53:14Z (1:53 PM CST), pid 3196061, age **49.4 min**;
  - 20:42:18Z, pid 3233786, age **49.0 min**;
  - 20:44:23Z, pid 3274068, age 1.0 min;
  - 20:45:25Z, pid 3274513, age 1.0 min;
  - 20:47:58Z, pid 3227851, age **62.7 min**;
  - 20:49:02Z (2:49 PM CST), pid 3276085, age 1.0 min.
- **3 loop-stall dumps** since the load, against 1 kill and 1 dump in the 3 days before it.

Three of those kills are of workers older than 20 min, which is P7's falsifier. They fall OUTSIDE the evening window.
P7 is stated per day, so the CST day 11-29 FALSIFIES it. The cause is unnamed: those hours also held five reload-web
HUPs (18:24-20:51Z), and three of the six kills were 1-minute-old workers, which is the cold-read path. This goes to lane
`web-silent-worker-kills` (named, not chased). That lane's last STATUS (13:51Z) called 11-28 kill-free; none of these
six is in the ledger yet.

**Night cost** (predicted ~2.2 GB web-workers night p50, not a falsifier): not read tonight; the night is after
05:00Z. The evening p50 of 2,354 MB is consistent with it.

## Verdict line

`#857 first evening: P1 PREDICTED (0.17/h), P2 NEITHER (+206.8 MB, n 2), P3 PREDICTED, P4 FALSIFIED on max (12,909 MB), P5 SAFETY OK, P6 PREDICTED (1.6% of 244), P7 PREDICTED in the evening / FALSIFIED on the day (3 afternoon kills of 49-63-min workers), P8 PREDICTED, P9 PREDICTED; CONFOUNDED: 3 reload-web HUPs (23:31, 00:22, 00:48Z) + a drained full down/up (00:54Z) inside the window`

## What it means, plainly

- **Recycles:** the limit did what it was for. Web workers recycled 0 times for memory (40.7/h the evening before) and
  1 time for max-requests. The clean 4 hours after the restart show the same thing.
- **Cold reads:** new-worker first reads fell from 19.2% to 1.6% of board queries, and to 0.5% in the clean part.
  game-chips p50 fell from 2.6 s to 0.9 s, though #871 also helped that.
- **Web memory:** web workers now hold ~2.35 GB instead of ~0.83 GB, inside the predicted 2.0-2.5 GB. The two workers
  that held the board an hour or more grew ~207 MB. That is more than the hoped 150 but under the 300 that would mean a
  ratchet, and n is only 2.
- **Fleet memory:** the fleet peak crossed the 12.5 GB falsifier (12.9 GB). The 11-28 pre-load evening on this same
  reader already peaked at 12.6 GB, and the board child alone is ~3.7-4.1 GB. So the peak is mostly not this change.
  The roles-only peak was 11.2 GB, under 11.5. The median rose 0.8 GB, within the allowed 1.3.
- **Safety:** no OOM kill of anything since noon, no gunicorn SIGKILL in the evening, and no rollback owed.
- **The one new worry:** six web worker timeout kills on 11-29 afternoon, three of them of long-lived workers. That is
  the failure a higher limit could plausibly cause, because workers live longer, but the hours were also full of
  reload-webs. It is not explained yet.

## Guards met while recording

- Nothing was refused. The lane-postwrite check WARNED that `docs/ai_context/todo.md` is listed by other open lanes. The
  task allows that one `#857` bullet as an addition, and this lane's `Files:` line declares it.
- The ledger-postwrite check caught 2 escape-damaged backslashes in a first deploys.md append (a Git Bash heredoc). I
  restored that file from HEAD and re-appended from a raw-string script; 0 TABs were added and the paths are intact.

## Owed next

1. **A clean re-read on Mon 11-30, 5-11 PM CST.** Lane `board-memory-owner` proposed it and set a FLEET HOLD on web and
   refresh-worker loads for that window (`5f95caab2`). Same readers. Also take a 5 PM `vm_snap` so P5 has its real
   start.
2. **Lane `web-silent-worker-kills`:** name the cause of the 6 kills (19:53-20:49Z 11-29) and the 3 dumps since the
   load. Until it does, P7 on the day counts against the change.
3. **The user decides** whether P4's max falsifier and P7's day falsifier count against keeping the limit. The table
   gives an automatic rule only for P2 (with P1 <= 4, keep) and for P5 (roll back), and neither fired. Nothing is
   rolled back and nothing is owed on Render.

## Clean re-read 11-30 (FLEET HOLD)

Lane `board-memory-owner` (coordinator session_016tfqQRh2zGHBzLobV7zMX5; read by a Remote Control session on the
fleet host). READ-ONLY: nothing deployed, restarted, ff'd or edited on the fleet; no claim taken; every reader at
`nice -n 19`, `python3 -I`. Window: **Mon 11-30 5-11 PM CST = 2026-11-30T23:00Z .. 2026-12-01T05:00Z**, under the
user's FLEET HOLD. Baseline: the SAME as the 11-29 reading, the 11-28 pre-load evening (23:00Z 11-28 .. 05:00Z 11-29),
same reader; the 11-29 clean part (01:14-05:00Z) is quoted where it differs.

**Instrument.** Same five scripts, sha16 re-checked, all MATCHED the table above (`p857_evening.py` 4a9fac2246d1b7a5,
`vm_snap.sh` 29b21835f87ca5da, `oom_now.sh` 2a7dd52db42b692e, `web_anon_curve.py` 57a0647f54754991,
`coldread_attrib.py` f758c75dc4b0568c). Receipts in `C:\tmp\ncc_9ef6\p857\`:
- extract FIRST, 05:11Z: `x_1130\` (87,507 web events, 31,205 memory snapshots, extract_rc 0, 15 s). live-odds-worker.log
  then held 11-29T22:01Z onward (`.1`) and 12-01T01:33Z onward (current), so the whole window was in the extract;
- `reading_1130.json` (rc 0; `--load-at 2026-11-30T06:00:00` so "since_load" = the 11-30 CST day),
  `reading_1130_cleanbase.json` (rc 0, baseline = the 01:14-05:00Z clean part);
- `vm_11pm1130.txt` (05:11:31Z), `oom_1130.sh` (dmesg -T), and the victim readers `oom_who*_1130.*`, `oom_pid*_1130.py`,
  `cotenant_1130.py`.
- **No 5 PM `vm_snap` was taken on 11-30.** The P5 start is the 11-29 11 PM snapshot (05:16:20Z 11-30), so the counter
  window is 23.9 h; the one kill in it is dated and attributed below.

**Code is NOT the baseline's.** The evening ran fleet code `f57fcd828` (loaded by the drained full down/up at 20:48:24Z,
todo #881) with the #877/#881 web env (`WEB__SYNDICATE_NHL_WEB_DISK_ONLY=on`, plus the 16:32:46Z up's keys) and the
1,500 MB limit; the 11-28 baseline is pre-load code and env. The evening was also quieter: 66 board queries against
452.

**Confounds: none.** No master line (`Handling signal`, `Starting gunicorn`) in the window. The last restart was the
20:48:56Z TERM / 20:49:07Z start (the 20:48:24Z down/up); the next master line is the reload-web HUP at 05:03:13Z,
after the window. 66 board queries (>= 30). Co-tenant: the largest single non-fleet process in any `ALL_PROCESS_MEMORY`
sample of the window was 1,747 MB (`reconcile_cheat_sheets.py`, 04:59Z), and `non_fleet_over_2GB=0` at 11 PM.

| # | 11-30 evening (clean, 6 h) | 11-28 baseline (11-29 clean part) | registered | verdict |
|---|---|---|---|---|
| P1 | 3 memory + 0 max-requests in 6 h = **0.50/h**; anon at recycle p10/p50/p90 1,455 / 1,485 / 1,521 MB, limit p50 1,446; 0 hard | 244 memory, 40.7/h, 199 hard (50.4/h) | <= 2/h; FALSIFIED > 4 | **PREDICTED** |
| P2 | 2 workers held the full board >= 60 min; delta median **+265.1 MB** (n 2, max 265.1); 0 hard recycles | 0 held it | <= +150; FALSIFIED > +300 or a slow hard recycle | **NEITHER** (n 2; up from +206.8 on 11-29) |
| P3 | web workers RSS sum p50 **2,666 MB**, p90 2,748, max **2,999** (1,945 snapshots) | p50 834, max 2,126 (1,019 / 2,126) | p50 2.0-2.5 GB, max <= 3.5; FALSIFIED max > 3.6 | **NEITHER** (p50 above the band; max inside) |
| P4 | accounted p50 **11,176 MB**, p90 12,003, max **13,100** (02:23:57Z: web 2,615, board child 4,318, refresh 1,593, live-odds 2,482, redis 211, other 1,881); roles-only p50 10,340, max **11,638** | accounted p50 10,037, max 12,585; roles-only 8,840 / 11,385 | p50 <= base + 1.3 GB (11,337 on this reader); max <= 11.5; FALSIFIED > 12.5 | **FALSIFIED on accounted max** (13,100 > 12,500), as on 11-29; roles-only max 11,638 is over 11.5 and under 12.5; accounted p50 within base + 1.3, roles-only p50 over it (10,340 > 10,140) |
| P5 SAFETY | `oom_kill` 1 -> 2 (05:16Z 11-30 .. 05:11Z 12-01). The one kill is **outside the evening**, at ~15:12Z 11-30 (9:12 AM CST), and its victim is a **co-tenant research script, not a fleet process** (below). 0 gunicorn SIGKILL in the window and on the day. pswpin +4,667,861 pages, pswpout +2,287,900 over the 23.9 h (no threshold) | 0 | 0; any fleet victim = ROLL BACK | **OK (no rollback owed)** |
| P6 | boot-cold **1.5%** (1 of 66 queries) | 19.2% (87 of 452); 14.4% clean | <= 3%; FALSIFIED > 8% | **PREDICTED** (n small) |
| P7 | 0 `WORKER TIMEOUT`, 0 stall dumps in the window; **CST day 11-30 (06:00Z .. last line 05:03:15Z): 0 kills, 0 dumps** | 0 / 0 | kills 0, dumps <= pre-load rate; FALSIFIED by a kill of a worker > 20 min old | **PREDICTED** (evening and day) |
| P8 (secondary) | game-chips p50 **1,844 ms** (n 43), p90 6,382 | 2,581 ms (n 431) | <= 0.9x = 2,323 | **PREDICTED** (0.71x; n 43) |
| P9 | 0 exit pairs < 30 s | 7 pairs, 3 non-reload | 0; FALSIFIED by any | **PREDICTED** |

**The 11-30 OOM kill (P5).** dmesg holds one `Out of memory: Killed process 18618 (python)`, anon-rss 8,226,060 kB,
memcg `/wsl-user/distro-951/non-systemd`, at [338475 s] after boot (dmesg -T: 9:19:28 AM CST). 18618 is a global pid, so
it does not match the distro's pids. Matched by size and time instead: `ALL_PROCESS_MEMORY` shows
`scripts/pinnacle_edge_deciles.py quotes --ledger /mnt/c/tmp/lcs/ledger_20261130.json` (distro pid 4091424) growing
444 MB (15:07:30Z) -> 6,545 (15:10:27Z) -> **8,242 MB (15:11:30Z)** and gone by 15:12:30Z, when accounted RSS fell from
14,122 to 5,753 MB. No fleet role restarted then: board child, refresh-worker, live-odds-worker and web are in every
sample on both sides, and a fresh `pinnacle_edge_deciles.py` run (new pid) appears at 15:19:30Z. The ~7 min between
the sample gap and dmesg's clock is the known WSL dmesg drift. So the victim is a co-tenant research job, the same
class as the 11-20 pytest. It is not this change's failure, and it is the co-tenant-memory-cap lead in the 11-20 file
again.

**Day counts for 11-30 CST** (06:00Z 11-30 .. 05:03:15Z 12-01): 0 `WORKER TIMEOUT`, 0 loop-stall dumps, 0
`was sent SIGKILL`. Master lines on the day: the 16:33:19Z TERM / 16:33:32Z start (fleet-ops' 16:32:46Z drained down/up),
the 20:48:56Z TERM / 20:49:07Z start (#881's down/up), and the 05:03:13Z HUP (v9). For comparison, the 3 days
11-27..11-30 06:00Z held 6 kills and 3 dumps, all on 11-29.

### Verdict line

`#857 clean re-read 11-30: P1 PREDICTED (0.50/h), P2 NEITHER (+265.1 MB, n 2), P3 NEITHER (p50 2,666 MB above the 2.0-2.5 band, max 2,999), P4 FALSIFIED on accounted max (13,100 MB; roles-only max 11,638), P5 SAFETY OK (1 OOM kill on the day, ~9:12 AM CST, a co-tenant research script, not fleet), P6 PREDICTED (1.5% of 66), P7 PREDICTED (0 kills / 0 dumps, window and day), P8 PREDICTED (0.71x, n 43), P9 PREDICTED; NOT confounded; code f57fcd828 + #877/#881 web env, not the baseline's`

### What it means, plainly

- **Recycles and cold reads held up on a clean evening.** Web workers recycled 3 times for memory in 6 hours, against
  41 an hour before the limit. New-worker first reads stayed at 1.5% of board queries.
- **No web kills on 11-30.** The 11-29 afternoon's six kills did not repeat, in the evening or across the CST day, so
  P7's day falsifier from 11-29 has no second instance. Its cause is still lane `web-silent-worker-kills`' to name.
- **Web memory is drifting up.** Workers that hold the board grew 265 MB over an hour (207 on 11-29), close to the 300
  MB ratchet line, and the web-workers sum sat at 2.67 GB, above the predicted 2.0-2.5. Both rest on n = 2 workers and a
  changed code base, so this is a watch item, not a verdict.
- **The fleet peak is over 12.5 GB again (13.1 GB)**, with the board child at 4.3 GB and web at 2.6 GB at that moment.
  The pre-load baseline already peaked at 12.6 GB on this reader. So P4's max falsifier is now two for two. Whether it
  counts against keeping the limit is the user's call; the table's automatic rules (P2 with P1 <= 4: keep; P5: roll
  back) did not fire.
- **Safety:** the only OOM kill of the day was a research script, at 9:12 AM CST. No rollback is owed.
