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
