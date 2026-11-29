# Findings -- board-split memory guard (lane `board-split-memory-guard`, todo #850)

Opened 2026-11-19 ~04:10Z (10:10 PM CST 11-18) by session 1f9c9a40, a side session of local_62433e58 (lane
`layer2-rail-monitor`). Every fleet read below is READ-ONLY (`nice -n 19`): `~/syndicate-prod/logs/refresh-worker.log`
and `.log.1`, `/proc` of the live refresh-worker tree, and the role env. Times are CST (UTC-6), with UTC where it
matters. Scripts: `C:\tmp\bmg\` (`bmg_series.py` = the per-minute series, `bmg_sum.py` = the hourly table).

## 1. What happened on 11-18 (the first live evening under the board split, BC-042)

- `MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint floor_mb=1900`, per UTC hour from 15Z 11-18:
  17Z 1, 21Z 2, 22Z 2, **23Z 7, 00Z 5, 01Z 5, 02Z 3, 03Z 6** (to 03:53Z). That is **26 in 5-10 PM CST** (5.2 an hour).
  The 11-17 evening, in-thread, 23Z-05Z: **0**.
- **4 child recycles** (`[worker_recycle] RECYCLE_EXIT reason=heavy_build_refused ... threshold 3`):

  | CST | UTC | pid | child uptime |
  |---|---|---|---|
  | 6:29:18 PM | 00:29:18Z | 152953 | 31,813 s |
  | 7:52:39 PM | 01:52:39Z | 363665 | 4,955 s |
  | 8:42:57 PM | 02:42:57Z | 477538 | 2,977 s |
  | 9:25:30 PM | 03:25:30Z | 549989 | 2,518 s |

  The interval between recycles shrank: 83, 50, 42 min.
- **4 of 4 exited rc -6**, each logging `Fatal Python error: _enter_buffered_busy: could not acquire lock for
  <_io.BufferedReader name='<stdin>'> at interpreter shutdown, possibly due to daemon threads` after `RECYCLE_EXIT`.
  Each was respawned 5 s later (attempt=2..5).
- Gaps between consecutive `BOARD_BUILD_TIMING` lines from 5 PM CST on 11-18: n 28 (29 builds), p50 543 s,
  **max 1,580 s (26.3 min)**, 5 of 28 over 900 s. The respawned children's cold first builds ran 359-526 s.

- **Addendum from the rail monitor** (lane `layer2-rail-monitor`, reading 21, read 10:09 PM CST; by message 11-19
  ~04:25Z; not re-read here):
  - a **5th recycle at 9:58:38 PM**, child 613542 at 1,960 s uptime, rc -6 again. The intervals are now
    83 / 50 / 42 / 33 min.
  - Headroom at the 3 refusals before recycles 2-5: 1,545-1,867 MB. The tree was 5.30-5.62 GB at each refusal.
  - Each new child is back at 2.40-2.88 GB 9-15 min after its respawn, while the parent held ~2.0-2.3 GB.
  - Board publication gaps around the 5 recycles: 26.3, 16+, 22, 17 and 15.7 min.
  - This is finding 3 below, measured from the other side. The 5-10 PM refusal total is therefore >= 26: my count
    stops at 03:53Z, and the 5th recycle's streak ended after it.
  - The suggested-picks lane's refresh-worker restart after 10:31 PM resets the parent, so 11-19's evening starts
    from a fresh baseline without the fix.

## 2. Where the memory is (the cause)

The guard (`intelligence_state._abort_if_memory_critical`) reads `memory_headroom_snapshot(1,900 MB)`. On the fleet,
with no cgroup ceiling, that is the declared `SYNDICATE_LOCAL_MEMORY_LIMIT_MB=7168` minus the RSS of the ROLE TREE
(`SYNDICATE_LOCAL_MEMORY_ROOT_PID` = the parent, so parent + board child + any job). `basis=reclaimable_cache` only
means no `memory.stat` is read; nothing is credited back. The guard refuses once the tree passes 7,168 - 1,900 =
**5,268 MB**.

**Is RSS miscounting the child?** No. The 03:52Z reading gave:
- parent 152916: RSS 2,254 MB, anon 2,215, PSS 2,220;
- child 613542: RSS 3,123 MB, anon 3,061, PSS 3,072.

RSS over PSS is 85 MB of 5,377 (1.6%). The memory is real anonymous memory, not shared pages counted twice.

**Per CST hour** (`ALL_PROCESS_MEMORY`, every 60 s, n about 60 an hour; parent / child / tree p50 in MB; refused
= minutes with headroom under 1,900):

| hour | parent | child | tree | tree max | minutes refused |
|---|---|---|---|---|---|
| 11-17 7 PM (in-thread) | 4,266 (whole worker) | - | 4,343 | 5,207 | 0/60 |
| 11-17 9 PM (in-thread) | 4,572 | - | 4,595 | 5,192 | 0/60 |
| 11-18 3 AM | 746 | 2,914 | 3,838 | 4,391 | 0/61 |
| 11-18 noon | 977 | 3,742 | 4,879 | 5,366 | 2/61 |
| 11-18 3 PM | 1,020 | 3,854 | 4,943 | 5,763 | 10/60 |
| 11-18 5 PM | 1,100 | 3,942 | 5,054 | 5,611 | 18/60 |
| 11-18 6 PM | 1,598 | 3,446 | 4,919 | 5,762 | 22/60 |
| 11-18 7 PM | 1,881 | 3,405 | 5,301 | 5,800 | 33/60 |
| 11-18 8 PM | 1,984 | 2,706 | 4,714 | 6,045 | 16/59 |
| 11-18 9 PM | 2,167 | 2,932 | 5,216 | 6,194 | 24/54 |

Three findings, each with its denominator:
1. **The split added a second interpreter.** The parent's calm RSS (3-11 AM CST 11-18, with a child running) was
   p50 **777 MB** (p10 698, p90 1,193; n 476). That is the base a process pays to import this code and warm its
   module caches, and the child pays it again. At matched evening hours the tree is about 0.4-0.9 GB above the
   in-thread worker of 11-17.
2. **The parent grows in the evening.** p50 1,100 MB at 5 PM -> 2,167 MB at 9 PM (+1,067 MB). The parent runs the
   book-grid / in-play overlay tick, the venue odds loop and the chip publisher; the child did not grow over the
   same hours. The in-thread worker of 11-17 grew +1.4 GB over 4-9 PM, so this growth is the tick side, not new.
   - It is never trimmed: all 696 `MALLOC_TRIM` lines since 09Z 11-18 carry one of five board-build guard reasons,
     so they come from the child.
   - In the child, a trim releases p50 250-290 MB (`pre_build_candidate_pool_start_guard` n 198, p50 250 MB;
     `post_layer2_fast_refresh` n 47, p50 290 MB).
   - Whether the parent's +1.1 GB is trimmable, freed heap is NOT measured: that needs a trim in the live parent.
     The parent-trim switch below measures it on its first evening.
3. **A child recycle cannot return the parent's memory.** A child starts small, so the first build after a respawn
   passes the guard (cold, 359-526 s). Its working set then returns to about 2.9 GB, and with the parent still
   growing, refusals resume. That is why the recycle intervals shrank, 83 -> 50 -> 42 min. Each recycle buys one
   publication for one cold build.

**Is the 1,900 MB floor right for the stage?** It was sized for the overview pass's transient, and it still roughly
is. The child's RSS rise from a build's start to its peak, sampled at 60 s, over n 101 builds (9:40 AM-9:53 PM CST):
p50 4 MB, p90 259 MB, **max 1,136 MB** (a cold build after a recycle: +1,026 MB). The 2 s watchdog of 2026-09-12/13
measured up to +1,416 MB, and 60 s sampling under-reads a peak. So the floor carries a 1.3-1.7x margin over the
largest measured stage cost. **It is not lowered.** What changed is not the stage but the accounting: one more
interpreter in the tree that the floor is measured against.

**The VM can afford a credit.** WSL is 15,746 MB total, with 6,811 MB available at 03:52Z (`free -m`) and 4 GB of
swap. The declared role ceilings are web 2,048 + live-odds 3,072 + refresh-worker 7,168 = 12,288 MB. With a 768 MB
credit they are 13,056 MB, plus redis (258 MB RSS).

## 3. The exit (rc -6) -- H2 CONFIRMED

`_start_lifeline`'s daemon thread blocks in `sys.stdin.buffer.read(1)`. At interpreter shutdown, closing `sys.stdin`
needs that BufferedReader's lock, and CPython aborts. Reproduced outside the fleet with the fleet's own interpreter
(Python 3.11.16, a throwaway script with stdin held open, then `sys.exit(75)`):
- buffered read: rc 134 (SIGABRT, = Popen rc -6);
- `os.read(0, 1)`: rc 75.

Windows Python 3.11.9 gives the same split (buffered crashes with 0xC0000005; raw exits 75). The respawn happened
anyway, so the cost was the crash capture and a misleading `reason=exit`, not extra board time.

## 4. The fixes -- on main, each DEFAULT-OFF (absent = the split as loaded at BC-042)

All are in `pipeline/board_build_process.py`, on a loan of three regions from lane `layer2-board-process-split`, plus
a read-only accessor in `worker_recycle.py`. Tests: `tests/test_board_split_memory_guard.py`. They are 33 tests, each
switch reachability-tested off != on through the real code path. They pass with
`tests/test_board_build_process_split.py`: 60 passed under the fleet's Python 3.11.16 and 33 + 47 on Windows.
`test_memory_observability*` and `test_intelligence_overview_memory_guard` pass too (58).

| switch (`REFRESH_WORKER__` prefix in `local_production.env`) | does | proves it loaded |
|---|---|---|
| `SYNDICATE_BOARD_PROCESS_RAW_LIFELINE=1` | the lifeline reads fd 0 with `os.read`; a recycle exits 75 | `BOARD_PROCESS_EXITED ... rc=75 reason=recycle`; 0 `Fatal Python error` |
| `SYNDICATE_BOARD_PROCESS_CEILING_CREDIT_MB=768` | in process mode only, the parent adds 768 MB (the measured p50 second-interpreter base) to the declared ceiling before spawning the child; both processes' gates read 7,936 | `BOARD_PROCESS_CEILING_CREDIT from_mb=7168 to_mb=7936`; `ALL_PROCESS_MEMORY` `container_memory_max_mb: 7936.0` |
| `SYNDICATE_BOARD_PROCESS_PARENT_TRIM_SECONDS=300` | the parent `malloc_trim`s every 300 s, with no gc (11-66 ms per trim in the child's lines) | `MALLOC_TRIM {... "reason": "board_split_parent_periodic"}` |
| `SYNDICATE_BOARD_PROCESS_RECYCLE_AFTER_BUILD=1` | right after a completed build, if the next build would be refused (the guard's own snapshot and floor, re-read under the build guard after a trim), the child takes the build guard and exits 75. The respawn's cold build then starts right after a publication, not after 3 refused cycles. | `BOARD_PROCESS_RECYCLE pid=... reason=post_build_headroom` |

The post-build recycle holds in these cases:
- `transient_jobs`: the parent + child pair alone leaves the floor free, so someone else's odds or sim job made the
  shortfall;
- `min_uptime`: under 1,800 s, the existing minimum;
- `children_running` / `children_unknown`;
- `drain_requested`;
- `disabled`: `SYNDICATE_REFRESH_WORKER_RECYCLE_AFTER_REFUSALS=0` turns this off too.

The refusal-streak recycle stays as the fallback. Simulated on 11-18's own 5-10 PM minutes, the share of minutes
over the guard's line would have been:

| credit | minutes over the line |
|---|---|
| 0 | 113 of 293 |
| 512 MB | 5 of 293 |
| 768 MB | 2 of 293 |
| 1,024 MB | 0 of 293 |

768 is the measured median, not a fit to that table.

## 5. PRE-REGISTERED PREDICTION -- the first live evening after all four keys load (written 2026-11-19 04:17Z = 10:17 PM CST 11-18, before any load)

Window: 5-10 PM CST of the first evening after the load (23:00-04:00Z). The baseline is 11-18's same window (§1).

| # | metric | 11-18 baseline | predicted | falsified if |
|---|---|---|---|---|
| P1 | `MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint` per UTC hour | 7/5/5/3/6 = 26 | <= 1 in every hour, <= 3 total | > 2 in any hour, or > 6 total |
| P2 | child recycles (`BOARD_PROCESS_EXITED`) and their rc | 4, all rc -6 | <= 2, all rc 75 `reason=recycle` | any rc -6 or any `Fatal Python error` |
| P3 | longest gap between consecutive `BOARD_BUILD_TIMING` lines | 1,580 s; 5 of 28 > 900 s | <= 900 s; <= 1 gap > 900 s | > 1,200 s |

- Load checks, which must hold first or the reading is VOID: `container_memory_max_mb: 7936.0` in
  `ALL_PROCESS_MEMORY`, `BOARD_PROCESS_CEILING_CREDIT` in the log, and
  `BOARD_PROCESS_CHILD_SWITCHES raw_lifeline=1 recycle_after_build=1 ceiling_credit=7168+768`.
- Each metric's verdict is PREDICTED, FALSIFIED or NEITHER.
- **Exploratory, not pass/fail:**
  - parent RSS p50 at 9 PM CST vs 11-18's 2,167 MB;
  - parent-trim `rss_released_mb` p50 (n);
  - post-build recycles vs streak recycles;
  - refresh-worker tree max vs 11-18's 6,194 MB.
- **Comparability:** state live games at 7 PM CST (NCAAB + NBA + NHL + NFL). If it is under 70% of 11-18's count (as
  the 10:15 PM 11-18 board-split reading reports it), the reading is CONFOUNDED.
- Any refresh-worker restart, drain or deploy in the window is named. A restart resets the parent's growth and makes
  P1-P3 easier, so a reading with one in the window is CONFOUNDED.
- **Safety:** refresh-worker tree max <= 7,936 - 1,000 MB (= 6,936); 0 OOM kills in `dmesg`/the role log; WSL
  `MemAvailable` >= 1,500 MB at the evening's minimum.

## 6. The load -- the user's decision

- **It is a betting change by BC-042's own rule.** BC-042 was classified yes because "the portfolio plan's cadence
  follows the board build, and live-odds-worker executes that plan". These switches change that cadence (fewer
  refused builds, shorter gaps), so `--betting-change yes`.
  - The brief from the rail session assumed "not a betting change (board cadence)". Cadence is exactly what BC-042
    was counted for, so this says yes; the user decides.
  - The RAW_LIFELINE switch alone only changes an exit code and is not a betting change.
- **Window:** outside every window (`betting_change.py window`; next 2026-11-24 08:00-13:00Z = Tue 2-7 AM CST).
  - **Option A, recommended:** load 11-19 in a calm midday slot, outside the window, with
    `--outside-window "broken money path: since BC-042 the board refuses builds 5/h in the live evening; 26-min
    plan gaps; this restores BC-042's own cadence"`.
    - The gate clock was at 8 of 800 on BC-052 (portfolio-monitor reading 56), so a restart costs about 8 graded
      events.
    - It is one ff to the exact SHA, the four `REFRESH_WORKER__` keys in `local_production.env`, and a drained full
      down/up. That is an env change, so it needs three claims and a joint preflight CLEAR from a worktree at
      origin/main.
  - **Option B:** queue for the 11-24 window, where the four keys join that night's batch down/up. The cost is five
    more evenings of 16-26-min gaps (11-19..11-23).
- **Rollback:** delete the four keys and do a drained down/up. Each key is independent.

## 7. READING 1 -- the first evening after the load, 11-19 5-10 PM CST (23:00-04:00Z), against §5

Taken by the rail monitor (lane `layer2-rail-monitor`, `findings_2026-11-19_layer2_rail_monitor.md` reading 22, main
`6b9e9e9f0`). The P1-P3 counts and the post-build checks were re-derived here from `refresh-worker.log{,.1}` at
04:06Z 11-20, read-only (`C:\tmp\bmg\load\read1.sh`); they match.

| # | 11-18 | 11-19 evening | predicted | verdict |
|---|---|---|---|---|
| P1 refusals per UTC hour 23/00/01/02/03Z | 7/5/5/3/6 = 26 | 0/0/0/2/2 = **4** | <= 1 every hour, <= 3 total | **NEITHER** (over the prediction, short of > 2 in an hour or > 6 total) |
| P2 child exits | 4, all rc -6 | **0** exits, 0 `RECYCLE_EXIT`, 0 `Fatal Python error` | <= 2, all rc 75 | **PREDICTED** |
| P3 longest gap between `BOARD_BUILD_TIMING` lines | 1,580 s; 5 of 28 > 900 s | **807 s**, then 662 and 585 s; 0 of 53 > 900 s (54 builds) | <= 900 s | **PREDICTED** |

- **P1 detail.** The 4 refusals were at 02:42:11, 02:43:19, 03:05:53 and 03:07:01Z, with headroom 1,898 / 1,885 /
  1,785 / 1,886 MB against the 1,900 floor. Each pair of refusals was 68 s apart, and the next attempt built; no
  refusal streak reached 3.
- **Load checks: MET.** `CHILD_SWITCHES raw_lifeline=1 recycle_after_build=1 ceiling_credit=7168+768`; the ceiling
  reads 7,936.
- **No confound from the fleet:** no restart, drain or deploy in the window. Parent 1011283 has been up since
  17:00:29Z, and the fleet ran `38c3a6905` all day.
- **CONFOUNDED by the slate, under §5's own 70% rule.** Live NCAAB + NBA + NHL + NFL was 21 at 7:06 PM (28 at
  7:31 PM), against 46 at 7:06 PM on 11-18: 46% (61%). So P1-P3 are recorded, but they cannot pass the prediction.
- **Safety: MET.** Tree max 6,295 MB <= 6,936; 0 OOM lines; `MemAvailable` 6.47 GB at 10:03 PM (the evening's
  minimum was not sampled).
- **Exploratory:**
  - **Parent RSS:** 785 MB (11:23 AM), 1.04 GB (6:15 PM), 1.55-1.60 GB (9 PM; 11-18: 2,167 MB), 1.52 GB (10:03 PM).
  - **Parent trims:** 60 in the window, released p50 142 MB, max 258 MB. That is freed heap the parent never
    returned before the switch. The parent's 9 PM figure is ~0.6 GB under 11-18, but the slate was lighter, so
    the trim's share of that is not separable.
  - **Child:** 4.35-4.57 GB. It was never recycled (up ~10.6 h at 03:45Z); on 11-18 the child was recycled from
    6:29 PM on.
  - **Post-build recycles: 0.** All 4 `BOARD_PROCESS_POST_BUILD_CHECK` lines were `held=transient_jobs`, with
    `pair_rss_mb` 5,857-6,009, i.e. 27-180 MB under the 6,036 MB line. The rest of the tree (odds and other
    jobs, ~260-290 MB) took headroom to 1,641-1,793 MB.
  - **Streak recycles: 0.**
  - **Board cadence (rail monitor), 5:30-10:03 PM:** 31 publications, gap median 313 s, max 585 s. On 11-18 the
    median was 572 s and the max 26.3 min.
- **What the shape says.**
  - The design did what it says: no crash exits, no 3-refusal streaks, no gap over 15 min. The 4 refusals each
    cost one 68-s retry.
  - **Lead (not built):** the `transient_jobs` hold uses a 0 MB margin. But the "transient" jobs recur through
    every evening cycle, so the board pair sat a few tens of MB under the line while the tree kept tipping over
    it. A margin equal to the evening's typical other-process RSS (~300 MB) would let the post-build recycle
    reset the child before those near-misses. The child's own 12-hour ratchet (4.4-4.6 GB) is the larger half
    of the pair now.
  - Either change is a betting change, by the same rule as BC-053.
- **Owed:** the same §5 thresholds on the next evening that passes the 70% slate rule (>= 33 live NCAAB + NBA +
  NHL + NFL at 7 PM CST), with no restart in the window. Until then the lane's goal is NOT MET.

## 8. Since the load, to 2026-11-20 9:28 AM CST -- the parent's ratchet (written 15:35Z 11-20, before the 11-20 evening)

Read-only, from `refresh-worker.log{,.1}` (scripts `C:\tmp\bmg\load\since_load.sh`, `fatal_after*.sh`).

- **Exits since the load: 1**, at 05:58:33Z 11-20 (11:58 PM CST 11-19): `RECYCLE_EXIT reason=heavy_build_refused`
  after 3 refusals, then `BOARD_PROCESS_EXITED rc=75 reason=recycle`. That is the RAW_LIFELINE fix working: a
  clean exit where 11-18 had 4 of 4 SIGABRTs.
  - "Fatal Python error" does appear twice in the log after the load, at 04:33:47Z. Both are inside an
    `ALL_PROCESS_MEMORY` line: the cmdline of another session's `grep "Fatal Python error" ...` that was running
    at the time (memory note: the heartbeat quotes greps).
  - **0 real fatal errors since the load.**
- **Refusals** after the 11-19 window:
  - 04Z 2, 05Z 5 (10-11:59 PM CST): the streak that recycled the child at 05:58Z;
  - 13Z 1 (7 AM CST).
- **Post-build checks: 11 of 11 `held=transient_jobs`** (02:50Z-05:52Z), with pair 5,825-6,009 MB against the
  6,036 MB line. **The post-build recycle has never fired.** The only recycle was the 3-refusal streak's.
- **The parent does not come back.**

  | when (CST) | parent RSS |
  |---|---|
  | 11-19 11:23 AM | 785 MB |
  | 11-19 6:15 PM | 1.04 GB |
  | 11-19 9 PM | 1.55-1.60 GB |
  | 11-20 9:28 AM | **1,610 MB** |

  - The 60 trims in the 11-19 evening released p50 142 MB each, but the floor after the evening stayed
    ~1.5-1.6 GB overnight: about +0.8 GB from one evening that is not returned.
  - Under the split the parent cannot recycle itself: its own refusal count is always 0, and the board child
    always counts as a running child (§4, owed item 3).
- **This morning:** tree 5,851 MB = parent 1,610 + child 3,890 (respawned 05:58Z) + jobs.
  - Headroom 2,085 MB, 185 MB over the floor, in QUIET hours.
- **Projection for the 11-20 evening, written before it** (not a new pass/fail, an expectation to check):
  - The parent adds +0.8-1.1 GB to reach 2.4-2.7 GB by 9 PM, and the child is at 4.0-4.5 GB. So the pair alone is
    over 6,036.
  - The post-build check should then read `recycle`, not `transient_jobs`, and the child should recycle after
    builds, at most every 30 min (the min uptime).
  - Expect P2's "<= 2 recycles" to be at risk (still rc 75), and refusals fewer than in 11-18's streaks.
- **If the parent's next-morning floor (11-21 ~9 AM CST) is >= 0.5 GB above today's 1,610 MB,** the parent ratchet
  is a multi-day trend. By the second or third evening, the pair with a FRESH child (~2.9 GB after one build) would
  sit over the line on its own, and the 11-18/19 overnight refuse-and-recycle loop returns. Two answers, neither
  built:
  1. **A refresh-worker restart:** a claimed TERM with no code or env change. It resets the parent, and it is not
     a betting change, because nothing that decides bets changes.
  2. **A parent self-recycle under the split:** in quiet hours, when the parent's own RSS is over a threshold and
     no job other than the board child runs, the whole worker exits and the supervisor restarts it. Behind a
     switch; a betting change by BC-053's rule, so the 11-24 window.

## 3a. Addendum 2026-11-20 16:00Z -- every rc -6 wrote a ~3 GB core dump to C: (lead from session local_313ab61c, confirmed here)

- `C:\Users\tempadmin\AppData\Local\Temp\wsl-crashes\` holds 10 files, 27.1 GB. WSL's crash capture keeps the latest 10.
- Nine of them are `wsl-crash-<epoch>-<pid>-_usr_bin_python3.11-6.dmp` (signal 6), **3.06-3.54 GB each**, written on
  11-19 at 12:11:39, 12:47:20, 13:24:03, 14:03:04, 14:33:42, 15:09:26, 15:42:13, 16:21:07 and 16:52:00Z.
  - Their pids match the board child's `BOARD_PROCESS_EXITED ... rc=-6` lines: 844647 at 12:11:39Z, 853119 at
    12:47:20Z and 860765 at 13:24:03Z. 869307 was the board child that `check_deploy_safety` listed at ~13:48Z.
  - So each crash exit also wrote the child's whole memory (~3 GB) to C:, every 31-39 min, on the shared host.
- The series stops at 16:52Z, 8 min before the #850 load (17:00:09Z). Since then the only child exit is the clean
  rc 75 at 05:58Z 11-20, with no dump.
- **One small dump is unexplained:** 25 MB, pid 1406840, at 08:19:56Z 11-20. It is NOT the board child, which had no
  exit then. Its pid appears in no role log line except other sessions' greps quoted in `ALL_PROCESS_MEMORY`.
- The 9 board-child dumps carry nothing the reproduction (§3) did not already show. Deleting them is the user's
  call; it would free ~27 GB.
- **DELETED 2026-11-20 ~16:05Z on the user's "Yes, delete them"** (answering "Delete the nine board-child crash dumps (27 GB)?").
  - Each of the 9 pids was first matched to a `BOARD_PROCESS_STARTED` / `BOARD_PROCESS_EXITED ... rc=-6` pair in the role log.
  - 9 files, 27.0 GB; C: free went from 147.3 to 178.9 GB.
  - The 25 MB pid-1406840 dump was kept.

## 9. READING 2 -- the second evening after the load, 11-20 5-10 PM CST (23:00-04:00Z), against §5 (written 2026-11-21 07:15Z = 1:15 AM CST)

The rail monitor took it (R-F in its nightly close, main `f9f59594e`, `findings_2026-11-20_layer2_rail_monitor.md` DAILY
SUMMARY). It was re-derived here read-only from `refresh-worker.log{,.1}` at 07:03Z 11-21 (`C:\tmp\bmg\load\read2.sh`,
`read2b.sh`, `read2c.sh`, nice 19).

**Load checks: MET.**
- All 300 refresh_worker heartbeats in the window read `container_memory_max_mb: 7936.0`.
- The 3 children started in the window (23:08, 01:36 and 03:29Z) each logged
  `BOARD_PROCESS_CHILD_SWITCHES raw_lifeline=1 recycle_after_build=1 ceiling_credit=7168+768`.

| # | 11-18 (before) | 11-19 (READING 1) | 11-20 (READING 2) | verdict |
|---|---|---|---|---|
| P1 refusals per UTC hour 23/00/01/02/03Z | 7/5/5/3/6 = 26 | 0/0/0/2/2 = 4 | **3/3/3/1/3 = 13** | **FALSIFIED** (> 6 total, and 3 in four of the hours) |
| P2 child exits and rc | 4, all rc -6 | 0 | **3, all rc 75** `reason=recycle`, 0 `Fatal Python error` | NEITHER (more than 2, none rc -6) |
| P3 longest `BOARD_BUILD_TIMING` gap | 1,580 s; 5 of 28 > 900 s | 807 s; 0 of 53 | **1,062 s**; 1 of 47 > 900 s (p50 330 s, 48 builds) | NEITHER (over 900, under 1,200) |

- **P1's count.** The rail monitor reported 15 because it counts every `MEMORY_GUARD_ABORT` stage. §5 counts
  `stage=pre_source_state_fingerprint` only, which is 13. The other 2 are one `build_candidate_pool_start` and one
  `post_pull_hot_artifacts`. The verdict is the same on either count.
  - Headroom at the 13 refusals was 1,575.8-1,890.9 MB against the 1,900 floor. 7 of the 13 were within 100 MB of it.
- **P2's exits.** All 3 are `RECYCLE_EXIT reason=heavy_build_refused` after 3 refusals, at 23:07:53Z, 01:36:01Z and
  03:29:38Z. Each was followed by `BOARD_PROCESS_EXITED rc=75 reason=recycle` and a 5 s respawn.
  - There are 0 real fatal errors since the load. All 26 untimestamped `Fatal Python error` lines in the log sit
    before 16:52Z 11-19, one per pre-load crash.
- **P3's 1,062 s gap is one of those recycles.**
  - The last build before it was at 01:26:22Z.
  - Refusals followed at 01:30:43, 01:33:59 and 01:35:17Z, then the recycle at 01:36:01Z and the respawn at 01:36:13Z.
  - The fresh child's first build landed at 01:44:04Z, a cold build of ~8 min.

**Comparability.**
- **The slate, by the letter, is CONFOUNDED.** Core live games (NCAAB + NBA + NHL + NFL, the rail monitor's p7count)
  were 26 at 7:03 PM CST (NCAAB 22, NBA 4). That is 57% of 11-18's 46, under the 70% rule (33).
  - After that they read 37 (80%) at 7:23 PM, 36 at 7:43 PM and 29 at 8:03 PM.
  - **The confound runs against the failure.** A lighter slate makes refusals rarer, so it cannot explain 13 of them.
    P1's falsification stands. A light slate would only have discounted a pass.
- **No refresh-worker restart, drain or deploy in the window.** Parent 1011283 has been up since 17:00:29Z 11-19, with
  0 `BOOTED` lines since 13Z 11-20. The day's 3 loads were web-only reload-webs before 5 PM (betting change no).
- **Not a confound, but the difference from READING 1:** this was the parent's second evening. It entered the window at
  1,697 MB; READING 1's parent was ~1.04 GB at 6:15 PM.

**Safety.**
- **Tree max: 6,939 MB at 01:24:33Z,** 3 MB over §5's 6,936 line. That is 1 of 300 samples; the next highest is
  6,569 MB. A marginal breach, with no OOM.
- **OOM:** 0 in the role log in the window.
  - `dmesg` holds one OOM kill on this boot, at ~08:46Z 11-20 (2:46 AM CST): a host-wide (`global_oom`) kill of an
    8.8 GB anon-RSS python.
  - It happened while the nightly ci-suite pytest was running; the watchdog logged `ci-suite ... exited rc=1` at
    08:50:55Z. Every fleet role pid was unchanged across it.
  - It is not a fleet role and falls outside both evening windows. Listed as a lead, not chased.
- **WSL `MemAvailable` at the evening's minimum: NOT MEASURED.** No heartbeat field carries it. It read 6.1 GB at
  07:05Z 11-21.

**Exploratory.**
- **Parent RSS, half-hour p50:**

  | 11-20 CST | 5:00 PM | 6:30 PM | 7:00 PM | 8:00 PM | **9:00 PM** | 11:00 PM | 1:00 AM (11-21) |
  |---|---|---|---|---|---|---|---|
  | parent | 1,697 | 1,998 | 2,090 | 2,188 | **2,224** | 2,293 (peak) | 2,094 |

  - At 9 PM that is +0.62-0.67 GB over READING 1's 1.55-1.60 GB, one day later. The rail monitor's 9 PM p50 was 2,255 MB
    and its peak sample 2,396 MB at 10:03 PM.
- **Parent trims:** 60, releasing p50 234 MB (max 260). READING 1: 60 trims, p50 142 MB. They release more, and the
  floor still rises.
- **Child RSS:** p50 3.1-4.1 GB.
- **Post-build checks in the window: 3 of 3 `held=transient_jobs`.** Pair 5,859-5,955 MB against the 6,036 line;
  headroom 1,668-1,856 MB.
  - **Each hold was followed by refusals and a streak recycle:** 23:01 hold -> recycle 23:07; 00:51 -> 01:36;
    02:26 -> 03:29.
  - So the hold turned what could have been a clean post-build recycle into 3 refused builds and the same recycle.
- **Over the slate day (13Z 11-20 to 07Z 11-21):**
  - 1 post-build recycle fired: `reason=post_build_headroom` at 04:14:05Z, pair 6,064 MB, headroom 1,872 MB. It was
    the first ever.
  - There were 6 streak recycles (18:32, 23:07, 01:36, 03:29, 05:47 and 06:46Z), all rc 75.
- **The overnight refuse-and-recycle loop is back, at a lower rate.**
  - Refusals after the window: 04Z 1, 05Z 4, 06Z 5, with streak recycles at 05:47 and 06:46Z. 11-19's overnight ran
    3-8 every hour.

**Against §8's projection (written 15:35Z 11-20, before this evening).**
- **"The parent reaches 2.4-2.7 GB by 9 PM": LOW.** It read 2,224 MB at 9 PM and peaked at 2,293 MB (half-hour p50).
  The rise within the window was +0.53 GB.
- **"The post-build check reads `recycle`": WRONG.** 3 of 3 checks in the window held. The streak recycles keep
  resetting the child (3.1-3.6 GB after a respawn), so the pair stays 80-180 MB under the line and the hold repeats.
  It fired once, at 04:14Z.
- **"P2's <= 2 recycles at risk, still rc 75": RIGHT.** 3 exits, all rc 75.
- **"Fewer refusals than 11-18": RIGHT, but well over §5:** 13 vs 26.

**What it says.**
- **Each of the four switches does what it was built to do.**
  - 3 of 3 exits in the window and 7 of 7 over the slate day were rc 75, not rc -6, and wrote no core dump.
  - The ceiling credit is counted.
  - The evening published 48 builds vs 11-18's 28, and its longest gap was 1,062 s vs 1,580 s.
- **They do not hold the line past the first evening.**
  - The parent keeps ~+0.6 GB a day that trims do not return. The parent cannot recycle itself under the split (§8).
  - So by the second evening the tree runs 1,575-1,890 MB of headroom against the 1,900 floor, and the refusals come
    back.
- **The `held=transient_jobs` rule now costs refused builds.** The jobs it treats as transient recur every cycle.
  That is the recurring-jobs margin lead (the user, 11-20: "Wait for a busy night"). From 7:23 PM this evening was busy
  by the slate rule.

**Owed.**
- **The 11-21 9 AM CST floor reading** (task `board-memory-parent-reset-1121`, rule: restart if the parent p50 is
  >= 2,110 MB).
  - The parent read 2,094 MB at 07:00Z, falling ~40-70 MB per half hour since its 05Z peak. The 9 AM reading may land
    under 2,110, though this evening shows the multi-day rise the rule was set to detect.
- **The lasting fix** (§8 answer 2: a parent self-recycle in quiet hours, plus the recurring-jobs margin). Both are
  betting changes, so the 11-24 window. That is the user's decision after the floor reading.

## 10. 11-21 morning floor and the conditional reset (task `board-memory-parent-reset-1121`, written 2026-11-21 15:05Z = 9:05 AM CST)

(The task named this section 9; section 9 is already READING 2, so it is 10.)

**Floor reading** (`floor.sh`, read 15:01:02Z = 9:01 AM CST):
- parent pid 1011283 (still the 11-19 load's process, etimes 165,637 s); parent RSS p50 **2,166 MB** (n 40 heartbeats, ~40 min);
  child p50 3,425 MB; tree p50 5,620 MB; ceiling 7,936 MB.
- **The condition is MET: 2,166 >= 2,110 MB** (`DECISION_RESTART=yes`). Up +556 MB on 11-20's 1,610 MB floor.
- fleet_head `0d20a69191b7b952cdf00d3dd767a1005abd4fc8`; **runtime_files_changed_since_38c3a6905 = 71**.

**Outcome: NOT restarted.** The task's rule: a non-zero runtime-file count means a TERM would load code other
lanes put on disk, and the user decides. The fleet checkout was fast-forwarded three times since the 11-19 load
(reflog: 3c8ba5b14 at 11:03 AM CST 11-20, eeeb62a63 at 11:38 AM, 0d20a6919 at 2:13 PM; 268 commits on
38c3a6905). refresh-worker has not loaded any of them. Among the 71 files (10,881+/48-):
- money-path / betting code: `syndicate/features/shared/execution_exits.py`, `execution_ledger.py`,
  `exit_hold_value.py` (new, 663 lines), `pipeline/execute_portfolio.py`, `pipeline/intelligence_state.py`,
  `syndicate/features/shared/board_enrichment.py`, `live_gameline_orientation.py`, `live_player_status.py`,
  `combined_board_shared_copy.py`;
- sim: `syndicate/features/ncaaf/live_resim.py`, `live_total_dispersion.py`, `live_blowout_damping.py`,
  `.../sim_engine/smartsim2/game_simulator.py`, `calibration_profile.py`;
- entrypoints: `scripts/run_refresh_worker.py` (+10), `scripts/run_live_odds_refresh_worker.py` (+119),
  `gunicorn.conf.py` (+137);
- the rest are offline/monitor scripts (`scripts/rail_monitor/*`, `scripts/portfolio_watch/*`, `scripts/s6/s7/s8_*`, ...).
Whether each of these is default-off was NOT checked. A TERM now would be a load of 268 commits, possibly a
betting change outside a window -- not the no-code restart the user approved.

No claim, no drain, no preflight, no TERM. Nothing on the fleet was changed.

**For the user.** The parent ratchet is a multi-day trend: 785 MB (11-19 11 AM) -> 1,610 MB (11-20 9:30 AM) ->
2,166 MB (11-21 9 AM). Options: (a) approve the TERM with the 268-commit load (needs each runtime change classified,
and a betting-change window or an `--outside-window` reason if any is a betting change); (b) leave it and accept
a third evening of refusals; (c) the lasting fix, a quiet-hours parent self-recycle -- a betting change for the
11-24 window, not built. The college slate starts at 11 AM CST, so (a) today is only before then.

## 11. The restart that loaded code -- 2026-11-21 16:35:42Z (10:35 AM CST), user "Yes, restart now" (written 16:50Z)

The full entry is deploys.md `## 2026-11-21 16:35:42Z`. Here are the classification and the readings.

**Why it was a decision.** §10's task met its condition but would have loaded 268 commits. So the user was asked "Restart
refresh-worker before 10:45 AM CST, loading those 268 commits?" and answered "Yes, restart now".

**Classification of what refresh-worker loaded** (`git diff 38c3a6905 0d20a6919`; 24 runtime files once offline
monitor/study scripts are left out, 17 of them reachable from refresh-worker):

| commit | what | absent = |
|---|---|---|
| `f29c53e91`, `56e132d40` | #835 NCAAF live total calibration (`SYNDICATE_NCAAF_LIVE_TOTAL_CALIBRATION*`) | off |
| `44184da1e` | #852 NCAAF live blowout damping (`SYNDICATE_NCAAF_LIVE_BLOWOUT_DAMPING`) | off |
| `42af6a923` | #855 smartsim2 college overtime (a `CalibrationProfile` field) | off |
| `c37bdeab3` | #814 basketball off-floor exit (`SYNDICATE_LIVE_EXIT_OFF_FLOOR`) | off |
| `ace2020d3` | #856 hold-value exits (`SYNDICATE_EXIT_HOLD_VALUE`) | off gate + shadow log |
| `9931a787b` | #853 shared combined-board copy (`SYNDICATE_COMBINED_BOARD_SHARED_COPY`) | off |
| `e5a267c1d`, `6c1a3ecee` | college live join orientation (`SYNDICATE_COLLEGE_LIVE_JOIN_ORIENTATION`) | shadow: serves what the board served, counts only |
| `eeeb62a63` | the combined read leaves the Layer 2 shortlist encoded (`SYNDICATE_COMBINED_READ_SKIP_LAYER2_SHORTLIST`) | skip; nothing on that path reads it |
| `3d636d88e` | fill-quote logging, ledger fields only | on; its lane: NOT a betting change |
| `3c8ba5b14`, `0d20a6919`, `ed5ed7581` | `gunicorn.conf.py` | web only |
| `8f0d73a2e` | #851 slate sweep thread | live-odds-worker only, off |

- All 12 env keys named above were absent from refresh-worker's environ before and after the TERM (checked by name
  only). The TERM reuses the env built at the 11-19 17:00Z up, so nothing could switch on.
- Verdict: **betting change no.**

**Readings.**
- **TERM 16:35:42Z, new pid 2313049, BOOTED 16:35:49Z.** Every load check was MET: ceiling credit, parent trim,
  child switches, healthz 200, 0 Traceback.
- **New parent 1,113-1,174 MB at 16:43-16:47Z.** The expectation was <900, so it is **NOT MET**; 11-19's fresh parent
  was 785 MB.
  - It is still 1.08-1.14 GB under the 2,249 MB baseline.
  - Headroom is 3,795-3,949 MB vs ~1,860.
- **First build 16:47:16Z.** The board went unbuilt from 16:07:28Z, 2,388 s, because the drain stopped builds from
  16:04Z.
  - The drain never read CLEAR: its last-named jobs were all live-odds-worker's (Saturday live soccer). For a
    refresh-worker-only TERM it gated nothing and only stopped the board.
  - A lesson for the next such restart: preflight, then TERM, without the 30 min drain wait, when refresh-worker's own
    jobs are idle.
- **Tonight is the parent's first evening again**, so the same §5 thresholds apply and READING 1's slate rule.

## 12. The lasting fix -- built default-off; PRE-REGISTERED PREDICTION for its 11-24 load (written 2026-11-21 ~17:45Z = 11:45 AM CST, before any load)

**User:** "Yes, build it" (2026-11-21 ~11:00 AM CST, typed in session 1f9c9a40). It answered "Build the lasting fix,
switched off, to load in the 11-24 window?" The code is in `pipeline/board_build_process.py` ("THE PARENT'S RATCHET")
and `syndicate/features/shared/worker_recycle.py` (`register_recycle_check`). Tests:
`tests/test_board_split_memory_guard.py` section (d), 42 new tests, 75 in the file. They pass on Windows and on the
fleet's Python 3.11.16, with 124 across the split's suites there.

**Two switches, each absent = today**, both REFRESH_WORKER__-scoped:

| key | value to load | what it does |
|---|---|---|
| `SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_MB` | 1500 | the split's parent exits at the worker main loop's own recycle point when its RSS >= 1,500 MB inside 09-12Z (3:00-5:59 AM CST), up >= 6 h, with no job child, the board child idle, no drain, and the checkout HEAD unchanged since its boot |
| `SYNDICATE_BOARD_PROCESS_RECURRING_JOBS_MARGIN_MB` | 400 | the post-build check recycles the child when parent + child + 400 MB of recurring jobs would leave less than the 1,900 MB floor |

**Why these values.**
- **1,500 MB:**
  - A fresh parent reads 0.8-1.2 GB (785 MB 11-19, 1,113-1,174 MB 11-21).
  - After one live evening it is 1.55-2.3 GB, and the morning floors were 1,610 and 2,166 MB.
  - So 1,500 resets it every morning after a live evening, and never after a quiet one.
- **400 MB:** the role's other processes read p90 288-427 MB (11-20 day, evening and night); they run about half
  the time.
- **The 09-12Z window and the 6 h minimum:** at most one recycle a morning, never in an evening. The 11-24 load
  itself (~08:30Z) cannot self-recycle that morning, because it will not have been up 6 h.

**It is a betting change** (the board's build cadence, BC-053's rule), so it loads only in the window. It is queued as
droppable CHANGE J of batch task `nfl-level-refit-load-1120`.

**Load checks** (the reading is VOID without them):
- after the up, one `BOARD_PROCESS_PARENT_RECYCLE_ARMED ... threshold_mb=1500 window_utc=09-12 min_uptime_s=21600
  boot_head=<TARGET's first 12>`;
- `BOARD_PROCESS_CHILD_SWITCHES ... jobs_margin_mb=400`;
- `kit_role_env.py` showing refresh-worker carrying both keys.

| # | what | window | predicted | falsified if |
|---|---|---|---|---|
| P1 | parent self-recycle fires | 11-25 and 11-26, 09:00-11:59Z | on each morning whose 09Z parent RSS is >= 1,500 MB: exactly 1 `BOARD_PROCESS_PARENT_RECYCLE`, then `RECYCLE_EXIT reason=board_parent_rss` and a new supervised pid | 0 recycles on a qualifying morning for a reason other than a legitimate hold (`children_running` / `board_building` / `drain_requested` / `code_on_disk_changed` throughout); or >1 in a morning; or any outside 09-12Z |
| P2 | it costs nothing it should not | each self-recycle | the new parent reads < 1,300 MB 30 min later; the board gap across it (the last `BOARD_BUILD_TIMING` before to the first after) <= 900 s; the RECYCLE line reads `children: 0` | gap > 1,200 s; or any job child killed; or any rc -6 / `Fatal Python error` |
| P3 | refusals per evening | 11-24 and 11-25, 5-10 PM CST | `MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint` <= 3 an evening (11-19: 4, 11-20: 13) | > 6 on any comparable evening |
| P4 | streak recycles per evening | same | `RECYCLE_EXIT reason=heavy_build_refused` <= 1 an evening (11-20: 3) | >= 3 on any comparable evening |
| P5 | board cadence | same | longest `BOARD_BUILD_TIMING` gap <= 900 s; gap p50 <= 360 s (11-20: 1,062 / 330 s) | longest > 1,200 s, or p50 > 420 s (the margin's extra cold builds costing more than the refusals they save) |

- **Exploratory, not pass/fail:**
  - the parent RSS at 9 PM CST each evening (expected <= 2.0 GB: never more than a day old);
  - post-build `held=transient_jobs` lines per evening (11-20: 3 in the window);
  - post-build recycles vs streak recycles;
  - every `BOARD_PROCESS_PARENT_RECYCLE_CHECK held=` reason seen.
- **Comparability:** the §5 rule per evening (core live NCAAB + NBA + NHL + NFL at ~7 PM CST >= 70% of 11-18's 46 = 33).
  An evening under it is CONFOUNDED for P3-P5. Thanksgiving (11-26 Wed NBA/NCAAB; 11-27 NFL) changes the slate.
- **Confounds named now:**
  - The same down/up loads CHANGES A-I. C (look-ahead lane wait), D (book-grid stamp), G (college orientation join)
    and I (off-floor exits) also run in refresh-worker or its board child, and may move its memory or build time.
  - So P3-P5 rest on the batch, not on J alone. P1-P2 are J's own.
  - A manual refresh-worker restart or deploy in a window resets the parent and is named; an evening with one is
    CONFOUNDED.
- **Safety:** tree max <= 6,936 MB; 0 OOM; 0 rc -6; no job child killed by a self-recycle.
- **Revert:** remove the two env lines, then a drained full down/up. A revert is allowed outside a window.
- **Reading:** owed in this lane, after the 11-26 morning. Scheduled task `board-parent-recycle-reading-1126`.
- **Amended 2026-11-21 ~18:00Z, before any load:** P3-P5 read the 11-24 and 11-25 evenings (the task fires 11-26 7:30 AM CST,
  so the 11-26 evening is outside it). The reader is `C:\tmp\bmg\w1124\read_850j.py`. Dry-run on the 11-20 logs, it
  reproduced READING 2 exactly (13 refusals 3/3/3/1/3, 3 streak recycles, 3 holds, 48 builds, gaps p50 330 s / max 1,062 s, tree max 6,939 MB).

## 13. A busy Saturday on a fresh parent -- the slate, not the ratchet (written 2026-11-22 ~00:30Z = 6:30 PM CST 11-21)

The hypothesis went into the lane first (H1 code, H2 slate). The readers were all read-only, at nice 19: `C:\tmp\bmg\w1124\tonight.sh`, `parents.sh`, `same_clock.sh`, `build_wall.sh` and `stage_cmp.sh`, over `refresh-worker.log` and `.1`/`.2` (11-18 18:11Z on).

**Every split parent's RSS by age** (MB; median of the refresh_worker heartbeats within 15 min of each age):

| pid | first heartbeat (CST) | checkout then | +10 min | +1 h | +3 h | +6 h | +12 h | +24 h | last |
|---|---|---|---|---|---|---|---|---|---|
| 152916 | Wed 11-18 6:12 PM, live evening | a3104a5b6 | 1,569 | 1,797 | 2,136 | 2,345 | 2,292 | - | 2,273 at 16.8 h |
| 1011283 | Thu 11-19 11:01 AM, quiet morning | 38c3a6905 + the 4 switches | 731 | 761 | 764 | 845 | 1,490 | 1,677 | 2,286 at 47.6 h |
| 2313049 | Sat 11-21 10:37 AM, NCAAF day | 0d20a6919 | 1,175 | 1,335 | - | - | - | - | 1,554 at 1.6 h |
| 2397127 | Sat 11-21 12:16 PM, NCAAF day | b07e80882 | 1,328 | 1,538 | 1,528 | 1,665 | - | - | 1,671 at 6.0 h |

**The same clock window, 12:30-6:00 PM CST (18:30-24:00Z), on three days:**

| day | live games the builds saw (median, all sports) | builds | build wall p50 / p90 s | gap p50 / max s | gaps > 900 s | pre_source refusals | post_build_overview refusals |
|---|---|---|---|---|---|---|---|
| Thu 11-19 | 2 | 77 | 168 / 210 | 249 / 355 | 0 | 0 | 0 |
| Fri 11-20 | 4 | 60 | 207 / 250 | 290 / 828 | 0 | 11 | 0 |
| Sat 11-21 | 28 (NCAAF 14, NCAAB 10) | 32 | 371 / 479 | 575 / 1,098 | 4 | 14 | 5 |

- **Saturday's builds are CPU-bound:** cpu p50 337 s, off-CPU 6.4% on the latest.
- **Where the time went, Fri -> Sat** (stage medians, same window):
  - `board_publication` 209 -> 371 s;
  - `layer2_shortlist_build` 96 -> 153 s;
  - `portfolio_commit` 20 -> 61 s;
  - `build_intelligence_overview` 2 -> 37 s (its NCAAF overview 17 -> 35 s);
  - `kalshi_odds_refresh` 42 -> 43 s.

**Verdict.**
- **H2 (slate) SUPPORTED.** A parent's RSS follows what is live while it runs:
  - Booted into a quiet morning, it stays at 730-850 MB until the evening slate: 1011283 read 845 MB at 5 PM CST and 1,490 by 11 PM.
  - Booted into a live slate, it reaches 1,500-1,800 MB within an hour: 152916 on Wednesday evening on older code, and 2397127 on Saturday.
  - It then keeps its high-water mark. That is the ratchet: 1011283 read 2,286 MB at 47.6 h.
- **H1 (code) NOT ESTABLISHED, NOT EXCLUDED.** Both 11-21 parents booted into a Saturday slate.
  - **The decisive reading is Sunday's 4 AM reset**, whose new parent runs b07e80882 on a quiet board.
  - PREDICTION, written now: H2 holds if it reads 700-900 MB at +10 min and +1 h. H1 holds if it reads >= 1,100 MB at either. The task's `wait_first_build2.sh` records it.
- **Tonight's long gaps are mostly build COST, not memory.**
  - 32 builds against 60-77 in the same hours, with each build 1.8-2.2x longer. The 14 refusals come on top of that.
  - Neither CHANGE J nor the morning resets touch build cost. It is not this lane's mechanism; the stage deltas above name where the cost is.
- **Section 12 is unchanged.**
  - Its P3-P5 read the 11-24/11-25 weekday evenings under the comparability rule.
  - Its line "a fresh parent reads 0.8-1.2 GB" holds only for a boot at a quiet hour, as here. J fires only 09-12Z, which is a quiet hour.
- **The morning task:** the parent read 1,657 MB at 00:12Z, so Sunday's 4 AM reset will very likely run (threshold 1,500).

## 14. Side reading: live-odds-worker's 150% "container" memory (written 2026-11-22 ~01:00Z = 7:00 PM CST 11-21)

Sent by the fleet-watcher on the user's "yes, send the memory overshoot to the memory-guard lane". The hypothesis went into the lane first. Readers: `C:\tmp\bmg\w1124\low_peak.sh`, `low_tree.sh` and `low_gates.sh`, read-only at nice 19, over `live-odds-worker.log` (from the 06:13Z restart).

- **What the number is.** On the fleet, `container_memory_mb` is `_local_process_tree_rss_bytes`
  (`memory_observability.py:115-157`): psutil RSS summed over the role's tree, against `SYNDICATE_LOCAL_MEMORY_LIMIT_MB` (3,072).
  There is no cgroup, so it is not page cache.
- **The peak, 20:36:19Z:** container 4,632 MB and tree sum 4,619. The worker held 1,452 MB and 26 children held 3,167:
  - `refresh_odds_sources.py` 1,283;
  - `poll_soccer_live_state.py` 769;
  - `run_refresh_odds_job.py` 176;
  - `live_resim_workers` 174;
  - fetchers ~300.
- **The other top peaks:** 20:18Z read 4,669 / 4,657 with 27 children, and 20:04Z read 4,597 / 4,573 with 26.
- **Per hour (p50):** container 1,257 MB with 1 child at 08Z; 3,031 with 15 at 16Z; 3,088 with 16 at 20Z; 2,376 with 9 at 23Z.
  The worker itself stays at 1.25-1.48 GB, so the overshoot is the children, and they scale with the live slate.
- **PSS vs RSS, the live tree at 00:23Z** (13 processes; the worker had self-recycled to pid 2685796): RSS 2,379 MB, PSS 1,940 MB (-18%).
  The forked children share 35-50% of their pages (a `refresh_odds_sources.py` read 145 RSS / 92 PSS).
  This reading is from now, not the peak, so the peak's unique memory is an estimate (~3.7-3.9 GB).
- **Gates:** 384 `[LIVE_LENS_TICK_DIAG] ok=False reason=low_headroom` (needs 300 MB) between 14Z and 00Z: soccer 135, wnba 131, mlb 118.
  No other gate line was found. (The `MEMORY_GUARD_ABORT` and `no_headroom` hits were key names inside `ALL_PROCESS_MEMORY` payloads, not gate lines.)
- **Verdict.** It is real RSS, inflated about 18% by shared pages, against a declared budget that nothing enforces.
  The host itself had 5.3 GB available at 00:23Z. The gate already acts on it, at the cost of soccer's 135 live-lens ticks.
  **It belongs to lane `layer2-rail-monitor`**, whose open hypothesis is exactly this gate. It is not refresh-worker's board.

## 15. The 11-20 host OOM and the small crash dumps (written 11:16 AM CST 11-22 (17:16Z))

Chased on the user's "Yes, chase it" (the section 9 lead). The hypothesis went into the lane first (main `25f092342`). Readers, read-only at nice 19: `C:\tmp\bmg\w1124\oom_chase.sh`, `oom_ci.sh`, `oom_rss.sh`, `oom_series.sh`, `oom_files.sh`, `oom_chunks.py`.

- **H-O1 MET: the victim was the nightly ci-suite's pytest chunk 6/8, not a fleet role.**
  - dmesg: `global_oom`, `Killed process 30203 (python) total-vm:12533896kB, anon-rss:8806248kB`, `oom_score_adj` 0.
    (30203 is the VM's global pid; the distro's own pids differ.)
  - `job-ci-suite.log`, the 11-20 run on tree 38c3a6905e2: chunk 6/8 (257 files, first `tests/test_alert_mailer.py`) started at
    2:40:22 AM CST and stopped at ~82% of its tests with `produced NO JUNIT REPORT`; the pytest step read `rc=3 2861s`.
    The run ended at 08:49:33Z, after 50 min, against 61-71 min on 11-19, 11-21 and 11-22.
  - refresh-worker's `ALL_PROCESS_MEMORY` lists every host process. It had the chunk (distro pid 1411860) at 8,386 MB at
    08:49:26Z, its last sample. So the kill was at 08:49:26-33Z. **dmesg's 08:46:27Z (section 9) runs ~3 min behind:** its
    wall time is boot time plus a monotonic clock, like `ps lstart`, and is not a clock.
  - Fleet effect: one slow build. No role pid changed, there was no guard refusal and no child exit. The build across the
    squeeze took 205.8 s (off-CPU 19.6%), against 159.1 s and 142.0 s either side.
- **H-O2 PARTLY MET: a ~3 GB test process runs every night; 11-20 was a runaway.**
  - Peak RSS per chunk, MB (heartbeat samples about every 12 s, 08-09Z, so true peaks are higher):

    | chunk | 11-19 | 11-20 | 11-21 | 11-22 |
    |---|---|---|---|---|
    | 1 | 434 | 2,012 | 1,156 | 1,207 |
    | 2 | 666 | 542 | 537 | 532 |
    | 3 | 499 | 432 | 752 | 742 |
    | 4 | 861 | 578 | 2,742 | 705 |
    | 5 | **3,052** | 1,318 | **3,366** | 2,042 |
    | 6 | 574 | **8,386, killed** | 522 | **3,229** |
    | 7 | 560 | (not run) | 628 | 1,328 |
    | 8 | 1,959 | (not run) | 450 | 548 |

  - The heaviest chunk each night holds the same 30 files, which move between chunks together: positions 147-176 of 257 in
    11-20's chunk 6, `test_ncaaf_player_stats_refresh.py` through `test_paper_ladder.py` (the NCAAF / NFL / NHL / odds / ops block).
    Rebuilt from `pytest_baseline._split_test_files` (sorted `tests/**/test_*.py`, round-robin over 8) and each night's tree;
    the file counts match the log (2,059 / 2,061 / 2,074 / 2,077). The log line itself is cut, so it cannot be read directly.
  - Shape: on 11-19, 11-21 and 11-22 that chunk climbs ~2.5 GB in 2-3 min, then sits at 3.05-3.37 GB. On 11-20 it climbed from
    852 MB at 08:44:40Z to 8,386 MB at 08:49:26Z, about 1.6 GB a minute, with no plateau.
  - None of the 30 test files changed between the three trees, so the runaway came from code under test (21 commits
    d78a448c463..38c3a6905e2) or from input. **Which test: NOT IDENTIFIED.** That needs the 30 files run one at a time under an
    RSS sampler, which puts multi-GB test processes on the fleet host.
  - Host margin: the listed-RSS total peaked at 14,168 MB on 11-20 (host 15,746), and at 12,080 / 11,997 on 11-21 / 11-22.
- **H-O3 MET, and the dumps are this lane's own test.** The four 25-27 MB dumps in `wsl-crashes` are signal 6 from a
  `python -c "import sys, threading, time ..."` child, at 08:19:56Z 11-20, 08:30:49Z 11-21, 17:22:16Z 11-21 and 08:33:39Z 11-22.
  - Each image carries `PYTEST_CURRENT_TEST=tests/test_board_split_memory_guard.py::test_lifeline_off_is_not_on_through_a_real_exit (call)`
    and the `Fatal Python error: _enter_buffered_busy` it reproduces. It is the lifeline switch's off != on test, which makes a
    real child abort on purpose. Three are the nightly suite; 17:22Z 11-21 was a run outside it.
  - Cost: 25 MB a night. WSL keeps the latest 10, so within ~10 nights this test's dumps push any real crash dump out of the folder.
- **The exposure, and this lane's reason to care.** Every role and the suite run at `oom_score_adj` 0 (read 17:08Z 11-22,
  `oom_score`: board child 808, refresh-worker 716, live-odds-worker 704, redis 694). A global OOM kills the largest process.
  - On 11-20 that was the 8.4 GB test. A runaway that stops at ~3.5 GB, on a night when the board child is at 4.1 GB, would kill the
    board child instead (a cold rebuild, ~8 min) or a worker.
  - `_ci_run_suite` (`scripts/local_production.py:2108-2139`) runs the suite at `nice -n 15` with no memory cap and no `oom_score_adj`.
- **Levers, none applied:**
  1. Run the suite at `oom_score_adj` 1000 (`choom -n 1000 --` ahead of `nice` in `_ci_run_suite`). An unprivileged process may
     raise its own score and its children inherit it, so the kernel kills a test before any role. Not a betting change. The job
     spawns the code from the checkout, so it takes effect at the first 08:00Z run after an ff, with no restart.
  2. Make the lifeline test's child non-dumpable (`prctl(PR_SET_DUMPABLE, 0)` before it aborts), so it stops writing a dump a night.
  3. Find the heavy test: run the 30 files one at a time under an RSS sampler, at Idle. Needs the user's OK.

## 16. The 11-21 evening, 5-10 PM CST: the rail monitor's R-F reading, re-derived; it amends section 13 (written 11:40 AM CST 11-22 (17:40Z))

From the rail monitor's nightly close (main `4655c7ae7`, `findings_2026-11-21` "Owned readings"), sent to this lane as R-F #850.
Re-derived read-only from `refresh-worker.log{.2,.1}`, 23:00Z 11-21 to 04:00Z 11-22 (`C:\tmp\bmg\w1124\eve1121.sh`, nice 19).

- **The evening, by the monitor:**
  - Qualifier: 34 core live at 7:03 PM (threshold 33).
  - The parent was FRESH: pid 2397127, restarted at 12:14 PM CST, not a third-day parent. The monitor marks it VOID for section 12.
  - P1: 10 refusals at `pre_source_state_fingerprint` (23Z 2, 00Z 4, 01Z 0, 02Z 3, 03Z 1); 12 at every stage. 11-20 had 13, on a third-day parent.
  - P2: 2 `BOARD_PROCESS_EXITED`, both rc 75, 0 `Fatal Python error`; 1 `RECYCLE_EXIT heavy_build_refused`, at 02:28:39Z.
  - P3: 26 builds; longest gaps 1,555, 1,344 and 1,221 s; 4 over 900 s.
  - Parent RSS 8-10 PM CST: p50 ~1,914 MB (n 7, 1,838-1,954), against 1.55-1.60 GB on 11-19's fresh-parent evening.
- **Re-derived here:**
  - 28 `BOARD_BUILD_TIMING ok=True` builds (the monitor counts 26) and 12 `MEMORY_GUARD_ABORT` lines. Gap p50 621 s, build wall p50 393 s.
  - 3 gaps over 900 s (the monitor counts 4). Each holds 2 refusals and ends in a slow build:
    - 00:20:30 -> 00:46:25Z, 1,555 s: refusals at 00:29:49 and 00:34:30Z, then a 473 s build;
    - 00:46:25 -> 01:06:46Z, 1,221 s: refusals at 00:48:00 and 00:52:55Z, then a 567 s build;
    - 02:24:29 -> 02:43:12Z, 1,123 s: refusals at 02:27:01 and 02:28:27Z, the recycle at 02:28:39Z (child 2761177 rc 75,
      respawned as 2805672 at 02:28:53Z), then a 612 s cold build.
  - The parent read 1,819 MB at 02:05:30Z (`next_check.sh`), in line with the monitor's p50.
- **What it amends.** Section 13 called Saturday's gaps "mostly build cost, not memory". That holds for its window, 12:30-6 PM CST.
  After 6 PM the long gaps were refusals plus build cost: each refusal costs a cycle, and the build that ends the gap runs
  473-612 s (CPU ~92% of wall, the NCAAF slate).
- **What it means for the lane.**
  - With this morning's reset reading (a new parent at 657-727 MB 4-8 min after boot), the parent's RSS follows the slate, not its age (H2).
  - A fresh parent on a busy slate reaches the refusal zone by evening. So the morning resets, and CHANGE J (a self-recycle only
    in 09-12Z), cannot cover a busy evening. Section 12's weekday prediction is untouched: Saturday is outside its comparability rule.
  - The guard refuses against the declared credit (7,936 MB less the 1,900 floor), not the host. At 00:23Z, 6 min before the
    longest gap's first refusal, the host had 5,348 MB available (section 14).
  - So the next lever is in the guard's budget (host-aware headroom, or a larger credit), not in when the parent restarts.
    Any such change is a betting change and goes to a window. Not built.

## 17. The two 11-22 levers, built; not loaded (written 8:15 AM CST 11-23 (14:15Z))

On the user's "Yes, build both" (section 15, levers 1 and 2). The plan and predictions went into the lane first (main `25fedae19`).

- **Lever 1: the ci-suite runs at `oom_score_adj` 1000.**
  - `scripts/local_production.py`: `CI_SUITE_OOM_SCORE_ADJ_ENV` and `ci_suite_oom_score_adj` (~2115); `spawn_ci_suite` (~2153), which
    `_ci_run_suite` now calls in place of `subprocess.run` (~2201).
  - The child writes `/proc/self/oom_score_adj` in a `preexec_fn`, before it execs `nice`. The value survives the exec, and the pytest
    chunks inherit it. A failed write is swallowed, so it never stops the suite.
  - Switch `SYNDICATE_CI_SUITE_OOM_SCORE_ADJ`. **Absent = ON (1000)**, and so is an unparseable value. `0` / `off` / `false` / `no` /
    a negative = the old behaviour (the inherited value). Unlike this lane's board switches, absent is on: this is not a betting
    change, it touches no role, and an absent-off switch would need a drained `down`/`up` to do anything.
  - It prints `CI_SUITE_OOM_SCORE_ADJ switch=<v|off> pid=<pid> read=<value>`. The value is read back from the child's `/proc`
    after the exec, so the line shows what the suite actually runs at.
- **Lever 2: the lifeline test's child is non-dumpable.**
  - `tests/test_board_split_memory_guard.py` `_CHILD_SCRIPT`: on Linux it calls `prctl(PR_SET_DUMPABLE, 0)` and prints the value of
    `PR_GET_DUMPABLE`. `test_lifeline_off_is_not_on_through_a_real_exit` asserts `LIFELINE_TEST_DUMPABLE=0` alongside rc -6.
  - `core_pattern` on the host is `|/wsl-capture-crash %t %E %p %s`. A pipe pattern ignores RLIMIT_CORE, so a core limit would
    not have stopped the dump. The kernel writes no dump at all for a non-dumpable process.
- **Tests.**
  - `tests/test_local_production_ci_oom.py` (NEW). Reachability first: off != on through a real child and the process it forks,
    behind `nice`. Then the absent switch reaching `_ci_run_suite` with 1000, no `preexec_fn` when off or on Windows, the rules, and
    a failed write.
  - Windows: 54 passed, 1 skipped (the Linux-only reachability test).
  - The fleet host's Linux (fleet venv, nice 19, a scrubbed env shaped like `ci_env`, the worktree on /mnt/c): 28 passed, 0 skipped.
    `wsl-crashes` held 5 files before and after, with the same newest file, so the lifeline test's abort wrote no dump.
  - `tests/test_local_production.py` and the source-scan suites: 201 passed, 2 skipped.
  - Runner: `C:\tmp\bmg\w1124\wsl_tests.sh`.
- **This morning, before any ff:** the nightly wrote the fifth dump, `wsl-crash-1795422460-4077505-...-6.dmp`, at 08:27:40Z 11-23
  (2:27 AM CST). That is the one-a-night pattern, as expected without the fix.
- **Shipping.** Both changes run at the fleet checkout's HEAD: `_ci_run_suite` fetches `git_commit()` into `ci-checkout`, and the
  ScheduledJob spawns `local_production.py ci-run` from the checkout each night. So they load at the first 08:00Z run after a fleet ff
  past this commit, with no role restart. Not a betting change. An ff ships ALL of main, so whoever ffs next carries them.
- **Predictions (pre-registered in the lane, `25fedae19`), for that first run:**
  - P-O1: `job-ci-suite.log` reads `CI_SUITE_OOM_SCORE_ADJ switch=1000 ... read=1000`.
  - P-O2: no new `wsl-crash-*` dump between 08:00Z and the run's end.
  - P-O3: every role still reads `oom_score_adj` 0.
- **Ledger side-fix (`575330331`).** `syndicate-decision-engine`'s scope note on `scripts/local_production.py` held commas. The
  claim parser splits on every comma, so it saw no section, and the file read as contested. The lane guard blocked this edit on
  that. Commas became "and", with the scope unchanged, per the 2026-11-17 learnings rule. `check_lane_invariants`: 4 -> 3
  contested files.

## 18. The host headroom switch: built default-off; PRE-REGISTERED PREDICTION for its load (written 9:52 AM CST 11-23 (15:52Z), before any load)

User "Yes, build it" (11-23), answering "Build the host-aware guard budget now, off by default, for the 12-08 window?".
Section 16 named the lever: the guard refuses against the DECLARED ceiling, not the host. Plan in the lane first (`c454f3798`).

**The evidence it rests on** (read-only, nice 19; `C:\tmp\bmg\w1124\guard_shortfall.py` over `refresh-worker.log{.3,.2,.1,}`,
which reach back to 11-20 ~01:00Z):
- 149 heavy-build refusals from 11-20 to 11-23 03:09Z. Every one was floor 1,900 against max 7,936.
- The declared shortfall (floor - headroom) per UTC day: 11-20 n 23, p50 157, max 486; 11-21 n 91, p50 129, p90 394, max 940;
  11-22 n 24, p50 85, max 398; 11-23 n 11, p50 145, max 303 MB.
- Over 512 MB: 4 of 149. Over 768: 1. Over 1,024: 0.
- The host (the WSL VM: 15,746 MB, swap 4 GB with 1.9 GB used at 15:41Z 11-23) had 5,348 MB available at 00:23Z 11-21
  (section 14), 6.47 GB at 10:03 PM CST 11-19 (rail monitor) and 5,354-10,928 MB in the ask monitor's 11-17 samples.
  **The evening minimum was never sampled**, so this section cannot say how many of the 149 the host would have covered.
  The switch logs the host at every refusal it sees, so the first evening after a load measures it.

**The change** (`pipeline/board_build_process.py` "THE HOST'S HEADROOM"; `memory_observability.py` "THE HOST HEADROOM HOOK"):
- `SYNDICATE_BOARD_PROCESS_HOST_OVERDRAFT_MB=<n>` (absent / 0 / junk = off; capped at 2,048). In the board CHILD only,
  a headroom gate the declared ceiling refuses is allowed when the shortfall is at most n MB AND `/proc/meminfo` MemAvailable is
  at least the gate's floor + `SYNDICATE_BOARD_PROCESS_HOST_RESERVE_MB` (default 2,048; 0 / junk = the default).
  An unreadable host refuses.
- Mechanism: `memory_headroom_snapshot` asks a registered hook about an INSUFFICIENT snapshot only. It flips the verdict only on
  `host_override: True`, and a hook that raises grants nothing. Only `_serve_main` registers it, and only with the child marker.
  So the parent, web, live-odds-worker and the in-thread loop never reach it, and with the key absent nothing changes.
- It covers every gate the child runs: the heavy guard (1,900), the Layer 2 shortlist floor (600) and the post-build recycle check.
- Lines: `[board_process] BOARD_PROCESS_HOST_HEADROOM installed pid= overdraft_mb= reserve_mb= host_available_mb=` at each child
  boot; `host_overdraft_mb= host_reserve_mb=` on `BOARD_PROCESS_CHILD_SWITCHES`; per grant `MEMORY_GUARD_HOST_OVERRIDE stage=
  caller= floor_mb= headroom_mb= shortfall_mb= host_available_mb= overdraft_mb= reserve_mb=`. A grant is NOT a
  `MEMORY_GUARD_ABORT`, so every counter of refusals keeps its meaning. A refusal's snapshot gains `host_available_mb`,
  `host_override_reason` (host_unreadable / no_declared_headroom / overdraft_exceeded / host_below_floor_plus_reserve),
  `declared_shortfall_mb` and `declared_sufficient`.

**Tests** (`tests/test_board_host_headroom.py`, 28): off != on through the real `_abort_if_memory_critical` (11-23 02:39Z's refusal
on 11-21's evening host), through `_serve_main` (the switches line), and in a real `--serve` dry-run child process; every refusal
rule with its boundaries; the 11-21 22:23Z case (short 571) still refused under 512; a sufficient snapshot never asks the hook;
a broken or malformed hook grants nothing; outside the child it never installs. With the neighbours (`test_board_split_memory_guard`,
`test_memory_observability`, `..._local_limit`, `test_intelligence_overview_memory_guard`, `test_board_build_process_split`):
Windows 186 passed / 2 skipped; the fleet host's Linux Python (nice 19, scrubbed env) 188 passed, no new `wsl-crash` dump.

**It is a betting change** (it decides whether the board builds; BC-042's rule). Default-off on main, so the 11-24 batch's ff
carries the code and loads nothing. Earliest load: the 12-08 window, as ONE `REFRESH_WORKER__` line in that window's drained
down/up, on the user's yes. Proposed value: `REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_HOST_OVERDRAFT_MB=1024` (covers 149 of the
149 measured shortfalls), reserve left at its default 2,048. The load decision should wait for section 12's Thursday reading
(CHANGE J, the parent self-recycle) and the weekday evenings after 11-24: if J alone keeps refusals <= 3 an evening, this may
not be needed.

### 18.1 PRE-REGISTERED (before any load)

Window: 5-10 PM CST (23:00-04:00Z) of the FIRST evening after the load with >= 33 core live at 7 PM (section 5's rule).
Load checks first: every child boot logs `BOARD_PROCESS_HOST_HEADROOM installed ... overdraft_mb=1024 reserve_mb=2048`, and
the switches line carries `host_overdraft_mb=1024 host_reserve_mb=2048`. Without both, nothing below is read.

| # | quantity (refresh-worker log, the window) | before (11-20 / 11-21 evenings) | PREDICTED | FALSIFIED |
|---|---|---|---|---|
| P-H1 | `MEMORY_GUARD_ABORT stage=pre_source_state_fingerprint` | 13 / 10 | <= 3 | > 6 |
| P-H2 | `MEMORY_GUARD_HOST_OVERRIDE` grants | 0 (no switch) | >= 1, each shortfall <= 1,024 and host >= 3,948 | a grant breaking either rule |
| P-H3 | longest gap between `BOARD_BUILD_TIMING ok=True` | 1,062 / 1,555 s | <= 900 s | > 1,200 s |
| P-H4 | host OOM kills (`dmesg` oom-kill lines in the window) | 0 / 0 | 0 | any |
| P-H5 | board child exits rc -9 or a role restart not on purpose | 0 / 0 | 0 | any |

- P-H1's remaining refusals each carry a `host_override_reason`; their split (overdraft vs host) is recorded, not predicted.
- P-H4 and P-H5 are the safety half: any one of them FALSIFIES the change whatever P-H1..P-H3 read, and is a revert
  (an allowed outside-window exception: drop the line in a drained down/up).
- If the evening's refusals carry `host_below_floor_plus_reserve` in most cases, the host is the limit and the lever is not
  the guard; that is a NEITHER, not a pass.
- Confound: CHANGE J loads 11-24. The comparison is to 11-20 / 11-21 and to the J-only evenings that section 12's reading
  records; a P-H1 pass that J-only evenings also meet is NEITHER.

### 18.2 The host's evening memory: a sampler (started 1:11 PM CST 11-23 (19:11Z), user "Yes, start it")

Section 18's weak point: the switch grants only while MemAvailable >= floor + 2,048 MB (3,948 for the heavy guard), and the
evening low was never sampled. Nothing on the host records it (no sysstat / atop; Rail Watch's probe has no memory field).
Two midday reads 11-23 show how fast it moves: 4,852 MB at 19:03Z and 5,986 MB at 19:05Z (swap 1.2-1.3 GB used).
- The sampler: a READ-ONLY host memory sampler, `C:\tmp\w1208_hosthead\hostmem_sampler.sh` (pid 347935, nice 19, setsid, outside the supervisor; launched 19:08:54Z 11-23, self-exits 2026-11-26T05:00:00Z): every 30 s from 22:00Z to 05:00Z (4-11 PM CST) it appends UTC, MemAvailable MB and SwapFree MB to `C:\tmp\w1208_hosthead\hostmem_samples.tsv`. It reads `/proc/meminfo` only and touches no role.
- The replay: `C:\tmp\w1208_hosthead\hostmem_replay.py` (fleet host, nice 19). It applies a copy of
  `host_headroom_decision` at 9a9a0b207 to every refusal with a host sample within 45 s, for overdraft 1024 / 512 / 2048
  (reserve 2048) and 1024 / reserve 1024. Its "granted" is an UPPER bound (a grant spends memory the next gate sees);
  `host_below_floor_plus_reserve` is the share the switch cannot reach. Dry run 19:06Z: 268 refusals across 6 logs, 0 samples.
- Read by Thursday's `board-parent-recycle-reading-1126` (STEP 0b), separately for 11-23 (before J) and 11-24 / 11-25.
  If most evening refusals land in `host_below_floor_plus_reserve`, the 12-08 load case is weak.

## 19. Per-test memory lines for the nightly ci-suite: built, on a branch; PRE-REGISTERED (written 1:49 PM CST 11-23 (19:49Z))

User "Yes, build it" (11-23), answering "Build a per-test memory line for the nightly test run, landing after Tuesday's
batch?". Plan in the lane first (`2d29768e8`). Section 16 H-O2 left it open: one chunk climbs ~2.5 GB in 2-3 min and sits at
3.05-3.37 GB every night, and on 11-20 it ran away to 8,386 MB and was killed; the 12 s heartbeat names the chunk (30 files,
`test_ncaaf_player_stats_refresh.py` .. `test_paper_ladder.py`), not the test. Running those files one by one would put
multi-GB processes on the fleet host, and at 1:24 PM CST 11-23 Windows had 399 MB available (WSL VM 13.6 GB, 29 Claude
processes 5.5 GB, Chrome 4.1 GB).

**The change** (branch `ci-test-rss-850` (`32e865723`); lands on main after the 11-24 batch has finished, then reaches the suite at the
next fleet ff; tooling only, NOT a betting change; no role imports it):
- `scripts/pytest_rss_watch.py`, loaded only by `run_ci_suite._pytest_step` (`-p scripts.pytest_rss_watch`); GitHub CI
  calls `pytest_baseline.py` directly and never loads it. `pytest_baseline._split_test_files` keeps the flag in every chunk.
- Per test (setup + call + teardown): start VmRSS, the peak (VmHWM after a `/proc/self/clear_refs` 5 reset, and the
  watchdog's highest sample) and end VmRSS. `TEST_RSS_JUMP nodeid= start_mb= peak_mb= end_mb= seconds=` when the peak is
  >= 256 MB over the start. A watchdog thread (every 2 s) writes `TEST_RSS_CLIMB nodeid= rss_mb= start_mb= test_elapsed_s=`
  while a test runs, at >= 2,048 MB and each 512 MB it grows, so a test the kernel kills is still named. At the end:
  `TEST_RSS_TOP` (10 by peak - start), `TEST_RSS_FILE_TOP` (10 by file peak), `TEST_RSS_FILE_GROWTH_TOP` (10 by the
  file's retained growth), `TEST_RSS_SUMMARY tests= jumps= climbs= start_mb= session_peak_mb= end_mb=`; first
  `TEST_RSS_WATCH on pid= ... hwm_reset=yes|no`. Every line starts with a UTC timestamp, then `[pytest_rss_watch]`.
- It writes through a dup of fd 1 taken when `-p` imports it, before pytest's capture starts, so the watchdog's lines
  reach the log during a captured test. It never fails a test: the first error writes `TEST_RSS_WATCH off reason=error`
  and it goes quiet. In an xdist worker it does nothing (execnet's channel); with `-n` > 0 it says `off reason=xdist_workers`.
  The fleet suite runs `-n 0`. It sees THIS process only: memory spent in a child process is invisible to it.

**Tests** (`tests/test_pytest_rss_watch.py`): the wiring (the flag pair survives the chunk split; GitHub CI does not
load it), the knobs, the bookkeeping with injected readers (jump, climb steps and no climb on a plateau, the sampled
peak without an HWM reset, the summary ranks, an error goes quiet), and real pytest processes on Linux: off != on (off
prints nothing; on writes JUMP, a CLIMB from a test whose output pytest captured, TOP and SUMMARY, all timestamped), a
run SIGKILLed mid-climb that still names its test, and `-n 1` passing with only the `off` line. Windows 46 passed /
2 skipped; the fleet host's Linux (nice 19, scrubbed env) 47 passed / 1 skipped. Through the real chunked step
(`pytest_baseline.py --chunks 2 ... -n 0 -p scripts.pytest_rss_watch`) both chunks printed their lines, collected 47 / 47.
Overhead on `test_board_split_memory_guard.py` (75 tests), off / on / off / on: 22.3 / 20.2 / 17.9 / 18.3 s, within
noise. No new `wsl-crash` dump.

### 19.1 PRE-REGISTERED (before the fleet carries it)

Reading: the first nightly ci-suite (08:00Z) on a fleet HEAD that contains `scripts/pytest_rss_watch.py`
(`git -C ~/Syndicate cat-file -e HEAD:scripts/pytest_rss_watch.py`), from `~/syndicate-prod/logs/job-ci-suite.log`.
Baselines, the three runs before (11-21 / 11-22 / 11-23): collected 30,615 / 30,705 / 30,705, failing 6 / 22 / 21, the
pytest step 3,830.8 / 4,133.1 / 3,475.9 s (rc 1 each night, the baseline gate).

| # | quantity | PREDICTED | FALSIFIED |
|---|---|---|---|
| P-T1 | chunks printing `TEST_RSS_WATCH on ... hwm_reset=yes` | 8 of 8 | fewer than 8 on a carrying HEAD (the code did not run) |
| P-T2 | the suite unchanged | collected within -0.5% of the night before; no new failure in `test_pytest_rss_watch.py`; step <= 4,550 s | a lost chunk, a new failure from the plugin, or step > 4,550 s |
| P-T3 | the heavy chunk is named | on a night its `session_peak_mb` >= 2,500: TOP rank 1 has peak - start >= 1,000 MB (one test), or FILE_GROWTH_TOP rank 1 >= 1,000 MB (one file leaking) | NEITHER: `session_peak_mb` < 1,500 while the heartbeat saw >= 2,500 for that chunk (the memory is in a child process) |
| P-T4 | safety | no new `wsl-crash` dump in the run; every role still reads `oom_score_adj` 0 | any |

- What P-T3 is for: the named test or file, and then whether the code it tests is something a live role also runs.
- A CLIMB line in a chunk that never wrote its SUMMARY = a killed run, with its test named: record it whatever P-T3 says.
- Owed: this reading. Thursday's `board-parent-recycle-reading-1126` reads it only if the fleet carries the file by then
  (likely NOT YET); otherwise it is owed at the first run after the next fleet ff that carries it.

## 20. The 11-24 evening, 5-10 PM CST: the rail monitor's R-F reading, the first qualifying evening since the batch (written 1:07 AM CST 11-25 (07:07Z))

The rail monitor's owed R-F reading (§5 thresholds). The owner session local_d0f83044 is archived, so it goes here.

- **The qualifier is met:** 38 core games (NCAAB, NBA, NHL, NFL) were live at the 7:03 PM reading, and 42 at 7:23 PM. The threshold is 33. Counted from the `state == "live"` chips in `C:\tmp\railmon\readings\20261125T010302Z` and `...T012302Z`.
- **No refresh-worker restart, drain or deploy happened in 5-10 PM.** The parent was pid 753771 at every reading, booted by the window batch at 08:30:36Z 11-24.
- **A caveat on what this evening is.** It is not a repeat evening on the 11-19 code. It is the first evening of change J (#850, the parent self-recycle and the 400 MB recurring-jobs margin) on a parent that started fresh at 2:30 AM. Read the verdicts as J's first evening.

| # | threshold (§5) | 11-24, 23:00Z-04:00Z | verdict |
|---|---|---|---|
| P1 | `MEMORY_GUARD_ABORT` at `stage=pre_source_state_fingerprint`: <= 1 an hour and <= 3 total (falsified > 2 an hour or > 6 total) | **0** (all stages: 2, both in the 02Z hour; `post_collect_candidates_with_fallback_merge` 1, `post_build_overview` 1) | **PREDICTED** |
| P2 | <= 2 exits, all rc 75 (falsified on any rc -6 or `Fatal Python error`) | **0 exits**, 0 `RECYCLE_EXIT`, 0 Fatal | **PREDICTED** |
| P3 | longest `BOARD_BUILD_TIMING` gap <= 900 s (falsified > 1,200 s) | 59 builds; longest gaps 536 s (02:59:55Z), 428 s, 372 s; 0 over 900 s | **PREDICTED** |

- **Exploratory:**
  - `POST_BUILD_CHECK` by held reason: `{}`. `BOARD_PROCESS_RECYCLE` by reason: `{}`, so no `post_build_headroom` recycle fired.
  - **Parent RSS 8-10 PM p50: 1,756 MB** (n 7, 1,682-1,824, rising every reading). For comparison: 1,994 MB on 11-23 and 1,974 MB on 11-22, both on a 4:17 AM reset.
  - **Board child RSS 8-10 PM p50: 4,118 MB** (n 7, 3,922-4,203). On 11-23 it was 4,000 MB and on 11-22 3,977 MB.
  - Board publication cadence, 5:30-10:30 PM (`p2_boardpub.py`): 57 publications, median 314 s, max 536 s, 0 over 600 s. 11-23: median 384 s, max 901 s.
- **What comes next:** the parent was at 1,824 MB at 10:03 PM, above J's 1,500 MB threshold. So J's first parent self-recycle is due in the 09-12Z window on 11-25 (3-6 AM CST), its 21,600 s minimum uptime having long passed. Task `board-parent-recycle-reading-1126` owns that reading. This section only reads the evening.
- **Commands (read-only, nice 19):** `p7count.py 2026-11-24T23:00:00 2026-11-25T04:00:00` (output `C:\tmp\railmon\p7count_1124.txt`); parent and child RSS from the `ps` lines in `C:\tmp\railmon\railwatch\extra_2026-11-24.jsonl`.

## 21. READING -- CHANGE J's first two mornings and evenings, the ci-suite levers, and the host memory replay (written 2026-11-27 04:25Z = 10:25 PM CST 11-26)

Re-run of scheduled task `board-parent-recycle-reading-1126` by session 644b05ff (started by session e32fef1a on the user's
"no you do it", ~9:55 PM CST). The task's four attempts (7:39-8:37 AM CST) failed at the API with ENOTFOUND during the host's
DNS outage, and the task disabled itself. Read-only, nice 19; nothing changed on the fleet.

**How it was read.**
- `refresh-worker.log` rotated at 7:07 PM CST 11-26. Re-measured spans:
  - `.3`: 11-23T12:03Z..11-24T13:38Z, so it holds DOWN (08:30:10Z 11-24);
  - `.2`: 11-24T13:38Z..11-25T15:44Z;
  - `.1`: 11-25T15:44Z..11-27T01:07Z;
  - `.log`: from 11-27T01:07Z.
- `read_850j.py` opens only `.2`, `.1` and `.log`, and it keeps every line since DOWN in memory (about 450 MB of text on
  the live host). So it was NOT run as-is. A streaming copy ran instead,
  `C:\Users\TEMPAD~1\AppData\Local\Temp\claude\7fa9867aaa01e58b\644b05ff-8e16-489f-920a-326e5ade9a57\scratchpad\read_850j_stream.py`.
  Its logic is the same; it keeps only the lines it matches and adds `.3`. It read 1,293,296 timestamped lines and 4,032
  heartbeats, `--since 2026-11-24T08:30:10`.
- The load checks therefore come from `.3`: the task prompt's own fallback, re-derived here.

**Load checks: MET (the reading is not VOID).**
- `2026-11-24T08:30:38.965Z [board_process] BOARD_PROCESS_PARENT_RECYCLE_ARMED pid=753771 threshold_mb=1500 window_utc=09-12 min_uptime_s=21600 boot_head=672a18e87021`
  is the only ARMED line for that boot. A second one came at 17:12:11Z 11-26 (pid 469, `boot_head=e37a9697f677`), from the
  unplanned Windows restart.
- `BOARD_PROCESS_CHILD_SWITCHES ... jobs_margin_mb=400`: 25 of 25 child boots since DOWN.
- The role env: the batch's DEPLOY entry read both keys in refresh-worker's /proc at 08:31-08:36Z ("J: refresh-worker 1500 /
  400; live-odds-worker ABSENT"). Not re-read here.
- refresh-worker `BOOTED` since DOWN: 08:30:37Z 11-24 and 17:12:09Z 11-26 only. `role_restarts.jsonl` holds only the
  batch's own claimed `down` (08:30:10Z).

| # | 11-19 (§7) | 11-20 (§9) | 11-24 / 11-25 mornings, 11-24 / 11-25 evenings | verdict |
|---|---|---|---|---|
| P1 parent self-recycle | -- | -- | **0 and 0** on two qualifying mornings: parent p50 08:30-09Z 1,665 MB (n 30) on 11-25 and 2,010 MB (n 30) on 11-26. 0 `BOARD_PROCESS_PARENT_RECYCLE`, 0 `RECYCLE_EXIT reason=board_parent_rss`, 0 outside 09-12Z | **NEITHER** both mornings: every hold was one §12 lists as legitimate (detail below) |
| P2 cost of a self-recycle | -- | -- | nothing to measure (0 self-recycles) | **NEITHER** (not reached) |
| P3 refusals at `pre_source_state_fingerprint`, 5-10 PM | 4 | 13 | **11-24: 0** (2 at other stages); **11-25: 6** (01Z 2, 02Z 2, 03Z 2) | **11-24 PREDICTED**; 11-25 NEITHER (> 3, not > 6) and CONFOUNDED |
| P4 streak recycles `RECYCLE_EXIT heavy_build_refused` | 0 | 3 | **0 / 0** | **11-24 PREDICTED**; 11-25 within the prediction but CONFOUNDED |
| P5 `BOARD_BUILD_TIMING` gaps | max 807 s (54 builds) | max 1,062 / p50 330 s (48) | **11-24: max 536 / p50 304 s**, 59 builds, 0 over 900; **11-25: max 628 / p50 350 s**, 45 builds, 0 over 900 | **11-24 PREDICTED**; 11-25 within the prediction but CONFOUNDED |

**P1 in detail: why the parent never recycled.** A held check logs once per reason change, and the rules run in order:
threshold, window, uptime, children, board building, drain, then the checkout HEAD.
- **11-25, 09:00-11:59Z:** 80 `BOARD_PROCESS_PARENT_RECYCLE_CHECK` lines: `children_running` 36, `board_building` 40,
  `code_on_disk_changed` 4.
  - The 4 `code_on_disk_changed` lines came at 09:17:42, 09:21:42, 10:01:24 and 11:54:36Z. Each read `children: 0`,
    `boot_head 672a18e87021`, `disk_head 76a006f4550c`, with the parent at 1,575-1,722 MB. At each of those moments every
    other rule said recycle.
  - **The binding hold was J's own HEAD rule, 4 times of 4.** The shared checkout `~/Syndicate` was ff'd for web-only
    deploys after refresh-worker booted: `2b191302f` at 15:43:17Z and `76a006f45` at 15:57:59Z 11-24, then `e37a9697f`
    at 13:54:07Z 11-25. §12 lists the hold as legitimate: by design, a self-recycle never loads code.
- **11-26, 09:00-11:59Z:** 5 CHECK lines. `children_running` at 09:06:04Z, `board_building` at 09:41:19Z, `children_running`
  at 09:49:49Z (it held for 1 h 53 min), `board_building` at 11:43:08Z, `children_running` at 11:51:22Z, then
  `outside_window` at 12:02:18Z.
  - The parent was never free in the window. Heartbeats with a non-board child: 128 of 180, against 76 of 180 on 11-25.
    Mostly `run_refresh_odds_job.py` and `fetch_espn_live_status_for_date.py` (network fetches).
  - The whole window sat inside the host's DNS outage (about 06:00-17:10Z). If the parent had been free, the HEAD rule would
    have held it too (`e37a9697f` on disk, `672a18e87` at boot).
- **What it means: as built, J's self-recycle can fire only on a morning with no fleet ff since refresh-worker last booted.**
  - The fleet was ff'd 6 times in the 3 days after the 11-24 boot: 15:43Z and 15:57Z 11-24, 13:54Z 11-25, 17:28Z and 17:40Z
    11-26, 03:56Z 11-27.
  - The current parent (pid 469, booted 17:12:09Z 11-26 with `boot_head e37a9697f677`) is already held: the checkout has
    moved 3 times since.
  - So the parent's ratchet is uncovered again. It read 2,010 MB at 08:30-09Z 11-26 (up 48.6 h). The unplanned Windows
    restart reset it at 17:12Z.
  - The lever is not built. Any change to the HEAD rule is a betting change (the 12-08 window, the user's decision). One
    option: hold only when the ff touched a file refresh-worker loads.

**Comparability.**
- **(a) The slate**, core live NCAAB + NBA + NHL + NFL at ~7 PM CST. Counted with `C:\tmp\railmon\rf_count.py` from the rail
  monitor's saved `chips.json`; the 11-25 findings recorded no R-F count, so it was measured here.
  - 11-24: 38 at 7:03 PM and 42 at 7:23 PM. This reproduces §20. **Comparable.**
  - 11-25: **25** at 7:03 PM (54% of 46), 29 at 7:23 and 29 at 7:43 PM. **CONFOUNDED** for P3-P5, by §12's rule.
- **(b) No restart or deploy in either evening window.** No refresh-worker `BOOTED`, no deploys.md load and no fleet ff
  fell inside 23:00-04:00Z on 11-24 or 11-25.
  - **The DNS outage** (host DNS failed about 06:00Z-17:10Z 11-26) is a confound for the 11-26 morning (P1). It is named
    there.
  - The 17:10Z 11-26 Windows restart came after both mornings and both evenings.
- **(c) P3-P5 rest on the batch.** The same down/up loaded C, D, G and I, which run in refresh-worker or its child. P1-P2
  are J's own.
- **(d) §16.** The parent's 9 PM p50 was 1,753 MB (n 30) on 11-24, a first-day parent. On 11-25 it was **2,225 MB** (n 30):
  at or above 1,800 MB, a second-day parent, since J never recycled it. That equals 11-20's 2,224 MB.

**Safety.**
- **Tree max:** 6,467 MB (11-24) and 6,784 MB (11-25), both under 6,936. MET.
- **Child exits and fatal errors:** 23 child exits since DOWN, all `rc=75 reason=recycle`. 0 rc -6, 0 rc -9, 0 timestamped
  `Fatal Python error`. 0 `RECYCLE_EXIT` of any reason.
- **No job child killed by a self-recycle:** none ran.
- **OOM:** `dmesg` holds 0 `Killed process` lines, but it starts at the 17:10Z 11-26 reboot, so it cannot see 11-24..11-26.
  The role-side evidence (above) shows no kill.
- **Host:** on the 11-24 evening the sampler read MemAvailable **1,120 MB at 00:13:04Z (6:13 PM CST)** and 1,261 MB at
  00:09:03Z. That is 2 of 600 samples in 5-10 PM under §5's 1,500 MB line; swap free bottomed at 1,883 MB. The refresh-worker
  tree that evening stayed at or under 6,467 MB, so the dip came from elsewhere on the host. Not chased (a lead).

**Exploratory.**
- **J's second key is doing visible work.**
  - `held=transient_jobs` in the windows: 0 and 0 (11-20: 3). Since DOWN: 4, none in an evening window.
  - Streak recycles: 0 and 0 (11-20: 3).
  - In its place, on 11-25 the child recycled after a build **8 times** in the window, all `reason=post_build_headroom`
    with basis `pair_plus_recurring_jobs`, all rc 75: 23:35:12, 00:11:27, 00:48:48, 01:22:01, 02:02:21, 02:36:51, 03:11:48 and
    03:46:59Z. That is one every 32-40 min, each child 1,979-2,414 s old. There were 16 `held=min_uptime` checks in between.
  - All 23 child recycles since DOWN are this kind.
- **The 6 refusals on 11-25 came in pairs about 70 s apart** (01:51:57 / 01:53:05, 02:26:37 / 02:27:47, 03:31:50 /
  03:32:58Z), with headroom 1,578.7-1,887.4 MB against the 1,900 floor.
  - Each pair fell while the child was under its 1,800 s minimum uptime, so the post-build check could not recycle it yet.
  - With a 2.2 GB parent, a fresh child reaches the margin's line within about one minimum uptime.
- **Against 11-20, on a similar slate.** This comparison is not a verdict. 11-20 had 26 core live at 7:03 PM and a 2,224 MB
  parent at 9 PM. 11-25 had 25 and 2,225 MB.
  - Refusals 13 -> 6, streak recycles 3 -> 0, longest gap 1,062 -> 628 s, builds 48 -> 45.
  - After 7:23 PM 11-25 was the lighter slate (29 vs 37), so this does not separate the margin from the slate.

**What it says.**
- The margin (J's second key) held both evenings with no streak recycle and no gap over 900 s. On the qualifying 11-24
  evening P3-P5 are PREDICTED.
- The parent self-recycle (J's first key) did not fire in two qualifying mornings. On 11-25 the only thing that stopped it,
  4 times of 4, was its own rule that the checkout HEAD must equal the boot HEAD. On this fleet, web-only ffs move that HEAD
  almost every day, so the switch as built cannot do its job between deliberate restarts.
- Until that is decided, the parent's multi-day ratchet is covered only by restarts: claimed ones, or today's unplanned
  reboot.

**STEP 0: the ci-suite levers (§17).**
- **The fleet carries `3be7fb2e6`:** rc 0 at HEAD `30b2be76e`. It first did at `3983309ce`, ff'd 20:08:50Z 11-23 (2:08 PM
  CST, deploys.md "2026-11-23 20:08:51Z"); `05a2ce65e` before it does not carry it. The three 08:00Z runs since:
  - **11-24, at `d845fe3457eb`:** `2026-11-24T08:01:13.693Z CI_SUITE_OOM_SCORE_ADJ switch=1000 pid=743117 read=1000`.
    - 9 steps rc 0. Pytest chunks 1-3 collected 3,303 / 4,060 / 4,387, failing 1 / 0 / 1.
    - The log ends inside chunk 4 of 8 (started 08:29:48Z), with no summary, 22 s before the batch's down at 08:30:10Z.
      The down likely killed it; no other log confirms it.
  - **11-25, at `76a006f4550c`:** `2026-11-25T08:01:27.966Z CI_SUITE_OOM_SCORE_ADJ switch=1000 pid=1545275 read=1000`.
    - It ended 09:01:39Z.
    - 9 of 10 steps rc 0; `pytest vs baseline` rc 1 in 3,579.9 s (30,997 collected, 13 failing, 13 new).
  - **11-26, at `e37a9697f677`:** `2026-11-26T08:01:10.094Z CI_SUITE_OOM_SCORE_ADJ switch=1000 pid=2207915 read=1000`.
    - It ended 10:15:11Z.
    - The archive suite took 829.1 s (28.7 s the night before). `pytest vs baseline` TIMED OUT, rc 124 at 7,210 s, in chunk
      4 of 8. This was inside the DNS outage.
- **P-O1 PREDICTED:** 3 of 3 runs on a carrying HEAD read `switch=1000 ... read=1000`, the first (11-24) included.
- **P-O2 PREDICTED:** 5 files in `wsl-crashes`. The newest is `wsl-crash-1795422460-4077505-_usr_bin_python3.11-6.dmp`
  (08:27:40Z 11-23). 0 files are newer than epoch 1795422460, and 0 fall inside each of the three runs.
  - The lifeline test sits in chunk 6 (the round-robin split, reproduced from each tree).
  - Only the 11-25 run reached it (it passed: it is not among the 13 new failures). So 11-25 is the run that exercises lever
    2. On 11-24 and 11-26 the zero says nothing about lever 2.
- **P-O3 PREDICTED.** Read 04:02Z 11-27. All 14 processes read `oom_score_adj` 0:
  - redis 170, the supervisor 310;
  - the web master 413 and workers 248847 / 249389;
  - refresh-worker 469 and its board child 535;
  - live-odds-worker 178096 and its live_resim workers 178144 / 178145;
  - jobs 245662, 245663, 249373 and 249452.

**STEP 0b: the host memory replay (§18.2). A measurement, not a verdict.**
- The sampler (pid 347935) has ended: `ps` prints nothing.
- **2,516 samples, 11-23 22:00Z .. 11-26 04:59Z:** 838 / 839 / 839 per evening, 4-11 PM CST.

| evening (replay day) | lowest MemAvailable | samples < 3,948 MB in 5-10 PM | refusals matched (of all in the day) | 1024 / reserve 2048 | 512 / 2048 | 2048 / 2048 | 1024 / reserve 1024 |
|---|---|---|---|---|---|---|---|
| 11-23 (before J) | 3,226 MB at 02:54:11Z (8:54 PM) | 48 of 599 | 30 | 30 granted | 30 granted | 30 granted | 30 granted |
| 11-24 (J) | **1,120 MB at 00:13:04Z (6:13 PM)** | 53 of 600 | 5 | 5 granted | 5 granted | 5 granted | 5 granted |
| 11-25 (J) | 2,681 MB at 02:34:37Z (8:34 PM) | 41 of 599 | 9 | 8 granted, 1 host_below_floor_plus_reserve | 7 granted, 1 host_below, 1 overdraft_exceeded | 8 granted, 1 host_below | 9 granted |

- In all, 64 refusals at every stage since 11-23 22:00Z. 44 of 64 matched a host sample within 45 s; the other 20 fell
  outside the sampling hours.
- At 1024 / 2048: 43 of 44 granted, 1 of 44 `host_below_floor_plus_reserve`. "Granted" is an upper bound: a grant spends
  memory the next gate sees, and the sample can be up to 45 s from the refusal.
- **For §18's 12-08 load:**
  - At nearly every refusal the host had the room, so the switch is the lever §18 says.
  - But after J the matched refusals fell from 30 to 5 and 9 an evening.
  - The 11-24 evening's host low (1,120 MB) shows the host can drop far under the 2,048 MB reserve for minutes.

**STEP 0c: per-test memory lines (§19.1).**
- The fleet carries `scripts/pytest_rss_watch.py` (rc 0). It first did at `2b191302f`, ff'd 15:43:17Z 11-24.
- **The reading: the 11-25 run, the first on a carrying HEAD.**
  - **P-T1 PREDICTED:** 8 of 8 chunks print `TEST_RSS_WATCH on ... hwm_reset=yes`.
  - **P-T2 PREDICTED:**
    - 30,997 collected (11-23: 30,705, +0.95%; the 11-24 run never finished);
    - 0 failures in `test_pytest_rss_watch.py`;
    - step 3,579.9 s, against the 4,550 s limit.
  - **P-T3 PREDICTED, one file named.** In the 76a006f45 tree, `test_ncaaf_player_stats_refresh.py` is in chunk 4. The split
    was reproduced from that tree's 2,088 files, which match the log's count and each chunk's first file. Chunk 4 read:
    - `2026-11-25T08:40:32Z [pytest_rss_watch] TEST_RSS_SUMMARY tests=3876 jumps=3 climbs=0 start_mb=37 session_peak_mb=2546 end_mb=2236`
    - `2026-11-25T08:40:32Z [pytest_rss_watch] TEST_RSS_TOP rank=1 nodeid=tests/test_ranking_records.py::test_chunk_over_the_old_64mb_ceiling_is_read_by_the_new_reader_only start_mb=2204 peak_mb=2546 end_mb=2237`
      (+342 MB, under 1,000)
    - `2026-11-25T08:40:32Z [pytest_rss_watch] TEST_RSS_FILE_GROWTH_TOP rank=1 file=tests/test_ops.py growth_mb=1827 peak_mb=2192 tests=125`
      (at least 1,000)
  - **What P-T3 names.** The file leaking is `tests/test_ops.py`. Its `OpsRefreshApiTests::test_build_refresh_plan_uses_*`
    tests step the process 685 -> 787 -> 914 -> 1,066 -> 1,266 -> 1,477 -> 1,748 -> 2,069 MB and keep each step. The code
    they test is `syndicate/features/shared/ops_refresh.py:959 build_refresh_plan`. Whether a live role keeps the same memory
    is the next question, not chased. That chunk had 0 `TEST_RSS_CLIMB` lines.
  - **Elsewhere that night:**
    - chunk 1's `TEST_RSS_CLIMB` x2 for `tests/test_soccer_team_ratings_as_of.py::test_every_caller_passes_as_of`: 2,269 then
      2,898 MB, from a 721 MB start, 28-38 s into the test. It is the night's session peak.
    - chunk 7's FILE_GROWTH_TOP rank 1: `tests/test_football_sim_engine.py`, 1,504 MB.
  - **P-T4 PREDICTED:** 0 new dumps; every role reads 0.
- **11-26 (after the reading):** 4 of 4 chunks that started printed `TEST_RSS_WATCH on ... hwm_reset=yes`, peaking at 693,
  747 and 460 MB (chunk 4 was killed before its summary, with 0 CLIMB lines).
  - The run TIMED OUT at 7,210 s, so chunks 5-8 never ran. In that tree the heavy file is in chunk 8.
  - By the letter P-T2 fails (step over 4,550 s, 4 chunks lost). But the archive step, which never loads the plugin, also ran
    28.9x slower (829.1 vs 28.7 s) in the DNS outage. So the night is CONFOUNDED; it is not a plugin result.

**Commands** (read-only, nice 19, scratchpad of session 644b05ff):
- `step0.sh` (HEAD, ancestry, reflog, dumps, sampler, roles' `oom_score_adj`) and `spans.sh`;
- `read_850j_stream.py 2026-11-25,2026-11-26 2026-11-24,2026-11-25 --since 2026-11-24T08:30:10`;
- `holds.sh` (every parent-recycle, recycle and exit line since DOWN) and `detail.py` (refusals, morning children);
- `/mnt/c/tmp/w1208_hosthead/hostmem_replay.py --since 2026-11-23T22:00:00Z`;
- `job-ci-suite.log` from line 40961;
- `C:\tmp\railmon\rf_count.py`.

## 22. J's checkout-HEAD hold: narrowed behind a switch, built default-off; PRE-REGISTERED for its load (written 2026-11-27 05:25Z = 11:25 PM CST 11-26, before any load)

User "Yes build it now" (~10:35 PM CST 11-26, typed in session e32fef1a and relayed word for word). It answered "Should
the board session build the J checkout-rule fix, switched off, for 12-08?". It approves building, not loading: adding it
to the 12-08 batch and loading it are the user's own calls in that window. Plan in the lane first (`51c2b7c9d`); code
`8e2149f0f`.

**Why J's rule held, and why a narrower one keeps its purpose.**
- §21: on 11-25 every moment J's other rules cleared, 4 of 4, was held by `code_on_disk_changed`. The range on disk,
  `672a18e87..76a006f45`, changed `gunicorn.conf.py`, `syndicate/app.py`, `syndicate/blueprints/rail_watch.py`,
  `scripts/pytest_rss_watch.py`, `scripts/run_ci_suite.py` and ledger files.
- No refresh-worker module imports `syndicate.app`. Only `syndicate.create_app()` does, lazily, and no worker calls it.
- **The board child and every job child already run whatever is on disk at each spawn** (`python -m
  pipeline.board_build_process --serve` with `cwd=REPO_ROOT`, a fresh interpreter). That is true by construction and
  not separately measured. There were 23 child recycles since 11-24, so an ff reaches the board child within its next
  recycle (about every 35 min on a 2.2 GB parent).
- So the only code a parent restart newly loads is the PARENT's own loaded modules, plus any non-Python file it reads.

**The switch:** `SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_HEAD_RULE` (`pipeline/board_build_process.py`,
`parent_recycle_head_rule`, `head_change_holds`, `_loaded_repo_files`, `_changed_paths`; the decision gains `head_rule` /
`head_diff`).
- Absent, empty or anything but `loaded` = `any`: today's rule. The decision and its detail are unchanged; the only
  difference is ` head_rule=any` at the end of the ARMED line.
- `loaded`: a moved HEAD holds only when `git diff --no-renames --name-only <boot> <disk>` names:
  - a `.py` file in the parent's `sys.modules` (`__main__` included; a relative `__file__` is tried against the repo
    and the cwd); or
  - a non-Python file outside the exempt paths.
- **Exempt paths:** `.syndicate/`, `docs/`, `tests/`, `.claude/`, `.github/`; `.md` outside `data/` and `reports/`;
  `reports/live_gameline_accuracy/history.jsonl` (committed nightly ~11:31 PM CST; only comments name it); and
  `syndicate/templates/` and `syndicate/static/` while `syndicate/app.py` is not loaded.
- **Each exemption is pinned by a source-scan test.** They run on `ast`, because Python 3.12 (`py -3` here, 3.12.10)
  tokenizes f-strings differently from the fleet's 3.11:
  - no path literal for `history.jsonl` in pipeline/, syndicate/ or the worker script;
  - `register_blueprint` / `template_folder=` / `static_folder=` appear only in `syndicate/app.py`;
  - the `.md` path literals in role code are only citations and seven generated outputs (MLB recaps, backfill recap,
    scorecard, sim-gap and agreement reports).
- **Fail closed:** a diff it cannot read, a reader that raises, or a loaded set it cannot read all hold
  (`code_diff_unknown`). A failed diff is retried next cycle; a successful one is cached per (boot, disk).
- **Lines:**
  - `BOARD_PROCESS_PARENT_RECYCLE_ARMED ... head_rule=<any|loaded>`;
  - a recycle on a moved HEAD carries `'head_rule': 'loaded'`, `boot_head`, `disk_head`, `changed_files` and
    `changed_ignored`;
  - a hold carries `changed_held_n` and up to 3 `changed_held` paths.

**Tests** (`tests/test_board_split_memory_guard.py`, 124 in the file, 49 new for this switch):
- Reachability first: the same moved HEAD and web-only diff through the real install / gather / recycler /
  `worker_recycle.maybe_recycle`. Off holds without reading the diff; `loaded` exits with `RECYCLE_EXIT
  reason=board_parent_rss`.
- Then: the parent's own main script still holds; three fail-closed cases; the parse rules; 22 path cases; templates hold
  once `syndicate/app.py` is loaded; the decision rules; the loaded-set reader (fake modules and this process); the git
  reader and its cache; a real `git diff` on the checkout; the three source scans.
- Results:
  - Windows: 124 passed; the split's neighbours (`test_board_build_process_split`, `test_board_host_headroom`,
    `test_worker_recycle`, `test_memory_observability{,_local_limit}`, `test_intelligence_overview_memory_guard`) 133
    passed / 2 skipped.
  - The fleet host's Linux (fleet venv, nice 19, scrubbed ci-shaped env, this worktree on /mnt/c): 258 passed / 1
    skipped (git refuses a /mnt/c worktree owned by another user, so the real-checkout diff test skips there). 0 new
    `wsl-crash` dumps (5 -> 5).

**Replay on the real ranges** (`head_rule_replay.py` in session 644b05ff's scratchpad).
- The loaded set is a PROXY: the 93 repo files imported when `scripts/run_refresh_worker.py` and
  `pipeline.board_build_process` are imported. The live parent also imports lazily, so the proxy is a lower bound on
  holds.

| morning | boot -> disk | changed | held (proxy) | changed .py outside the proxy | expected under `loaded` |
|---|---|---|---|---|---|
| 11-25 | 672a18e87 -> 76a006f45 | 13 | 0 | `gunicorn.conf.py`, `syndicate/app.py`, `syndicate/blueprints/rail_watch.py` (web-only) | **recycle at 09:17:42Z** |
| 11-26 | 672a18e87 -> e37a9697f | 58 | 1: `scripts/run_refresh_worker.py` (the parent's own script) | 8 | hold, correctly (children held it anyway, in the DNS outage) |
| 11-27 so far | e37a9697f -> 30b2be76e | 46 | 0 | 8, e.g. `layer2_board.py`, `execution_exits.py`, `board_game_picks.py` | unknown: holds if the parent imported any of the 8 |

**It is a betting change** (when the parent restarts moves the board's cadence, BC-053's rule). It is default-off on
main, so any ff carries the code and loads nothing.
- Earliest load: the 12-08 window, as ONE line `REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_HEAD_RULE=loaded`
  in that window's drained down/up, on the user's own call.
- Revert: remove the line, then a drained down/up (allowed outside a window).

### 22.1 PRE-REGISTERED (before any load)

Window: 09:00-11:59Z (3:00-5:59 AM CST) of the first two mornings after the load on which:
- the parent's p50 08:30-09Z is at least 1,500 MB;
- the checkout HEAD differs from the parent's boot HEAD;
- J's other rules clear at least once (a `code_on_disk_changed` or `code_diff_unknown` CHECK line, or a recycle, is
  the evidence).

Load checks first:
- `BOARD_PROCESS_PARENT_RECYCLE_ARMED ... head_rule=loaded`;
- refresh-worker's environ carries the key.

Without both, nothing below is read.

| # | quantity | PREDICTED | FALSIFIED |
|---|---|---|---|
| P-HR1 | the switch reaches the decision | the first cleared moment logs either `BOARD_PROCESS_PARENT_RECYCLE` with `'head_rule': 'loaded'`, or `held=code_on_disk_changed` with `'head_rule': 'loaded'` and `changed_held_n` | `held=code_on_disk_changed` without `head_rule` (the switch did not run), or `code_diff_unknown` while `git diff <boot> <disk>` reads fine on the fleet |
| P-HR2 | the holds are right | every `changed_held` path is a `.py` file the parent runs (its own script or a module it imports) or a non-exempt non-Python file | a held path under an exempt prefix (a rule bug) |
| P-HR3 | the recycle when nothing it loaded changed | on such a morning: exactly 1 self-recycle; `RECYCLE_EXIT reason=board_parent_rss`; a new ARMED line whose `boot_head` is the disk HEAD | 0 recycles with no hold other than `code_on_disk_changed`, or > 1 in a morning |
| P-HR4 | cost and safety (J's P2) | the new parent < 1,300 MB 30 min later; board gap across it <= 900 s; `children: 0`; 0 rc -6 / `Fatal Python error` | gap > 1,200 s, a job child killed, or any rc -6 |

- Recorded, not predicted: each `changed_held` list (it names which web/feature modules the parent really imports), and
  how many mornings a month the rule unblocks.
- **After a recycle on a moved HEAD,** `local_production.py role_code` reads refresh-worker's code as the disk HEAD (from
  the reflog at its start).
  - That is honest: every module it then runs is the disk version, byte-identical to the boot version for what it had
    loaded.
  - A reading records it in deploys.md as a self-recycle, not a deploy (betting change: no, by the rule's construction).
- **Confound:** on a morning where children or a build hold the parent through the window (11-26), the rule is never
  reached. That is NEITHER, not a pass.

## 23. J on the 11-27 morning: NEITHER, below threshold (read 2026-11-27 15:30Z = 9:30 AM CST, read-only)

- refresh-worker restarted at 2026-11-26 17:12:11Z (11:12 AM CST), pid 469, `ARMED ... boot_head=e37a9697f677`.
  The next J line is at 13:01:26Z 11-27 (`held=outside_window`, 1,567.3 MB).
- **The window, 09:00-11:59Z (3:00-5:59 AM CST):**
  - 0 J lines, from timestamped lines that are not `ALL_PROCESS_MEMORY` lines.
  - Below the threshold is silent by design (`_PARENT_RECYCLE_QUIET_REASONS`).
  - The parent's own `rss_mb` in the `ALL_PROCESS_MEMORY` samples stayed below the 1,500 MB threshold every hour:

    | hour (UTC) | samples | min RSS | max RSS |
    |---|---|---|---|
    | 09Z | 288 | 1,244 MB | 1,345 MB |
    | 10Z | 291 | 1,244 MB | 1,350 MB |
    | 11Z | 285 | 1,237 MB | 1,351 MB |

  - So J never reached its later rules: NEITHER, no recycle, correctly.
  - The 16-hour-old parent had not ratcheted yet.
- **After the window,** 13Z peaked at 2,963 MB. At 15:29Z: VmRSS 1,614 MB, VmHWM 3,145 MB, board child 3,218 MB, host
  MemAvailable 5,929 of 16,124 MB.
- **Expected from 11-28 under today's rule (`any`):**
  - The parent will be at or above 1,500 MB.
  - Its boot head `e37a9697f` differs from the checkout's `fe46fb249`.
  - So any morning that clears J's other rules is held by `code_on_disk_changed`, as on 11-25, until refresh-worker
    restarts or §22's `loaded` is loaded (12-08 at the earliest, on the user's call).
- Seen, not chased: `RECYCLE_EXIT reason=heavy_build_refused` at 15:21:12Z, `consecutive_refusals: 3`, stage
  `pre_source_state_fingerprint`, uptime 5,975 s. That is another process, not the parent, whose uptime was about 79,700 s.

## 24. QUEUED FOR THE 12-08 WINDOW: J's head-rule line (2026-11-27 ~10 AM CST, user "Queue it for 12-08")

- **The user's words.** The user typed "Queue it for 12-08" in session 644b05ff's chat, answering "Queue the
  head_rule=loaded line for the 12-08 betting window?". That message had said that queueing only adds the line to the
  window's list, and that loading it there is still the user's call on the day. So **the LOAD yes is still owed.**
- **The line:** `REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_HEAD_RULE=loaded`, one line in
  local_production.env. It loads in the window's one ff and drained down/up, with `--betting-change yes`.
- **Conditions:**
  - CHANGE J (`REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_MB=1500`) is still loaded. Without J the line is
    inert.
  - The window's ff carries `8e2149f0f`.
- **Kit:** `C:\tmp\w1208_headrule\kit_env_headrule.sh` (check | apply | restore <backup> | after_up <up_utc>).
  - Self-test 11 of 11 PASS at 16:19Z (10:19 AM CST) 11-27 (`kit_selftest_headrule.sh`).
  - Read-only `check` on the fleet 11-27:
    - 0 lines in local_production.env;
    - ABSENT on all 3 roles;
    - `fleet_checkout_has_code=8e2149f0f NO` (the fleet is at fe46fb249).
  - `after_up 2026-11-26T00:00:00Z` reads the current ARMED line (pid 469, 17:12:11Z 11-26) as
    `ARMED_HEAD_RULE_NOT_LOADED`, with the environ ABSENT. That is the reader's not-loaded path, measured.
- **After the up:** `after_up <up_utc>` prints `ARMED_HEAD_RULE=loaded`, and the environ carries the key; those are
  §22.1's load checks. Then P-HR1..P-HR4 apply.
- **Queue entry:** the fleet-watcher's 12-08 queue (memory `project_betting_window_queue.md`), beside the #850
  host-headroom switch. It has a different key, and either loads alone.
- **Revert:** kit `restore <backup>`, then a drained down/up (allowed outside a window).

## 25. QUEUED FOR THE 12-08 WINDOW: the host-headroom switch too (2026-11-27 ~12:15 PM CST, user "Queue it too")

- **The user's words.** The user typed "Queue it too" in session 644b05ff's chat, answering "Queue the host-headroom
  switch (1024 MB) for 12-08 as well?".
  - The message before it set out the evidence from §21 STEP 0b:
    - at 1024 / reserve 2048, 43 of 44 matched refusals would be granted (an upper bound);
    - J cut matched evening refusals from 30 to 5 and 9;
    - the unexplained 1,120 MB host low at 6:13 PM CST 11-24.
  - It said why they should share the window: one restart of the gate's count, and readings in different hours.
  - **The LOAD yes on the day is still owed.**
- **The line:** `REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_HOST_OVERDRAFT_MB=1024` (§18; code `9a9a0b207`; absent =
  off; the reserve stays at its default 2048). It loads in the same drained down/up as §24's head-rule line, with
  `--betting-change yes`.
- **Re-checked 18:18Z (12:18 PM CST) 11-27, read-only:**
  - kit `C:\tmp\w1208_hosthead\kit_env_hosthead.sh`, sha256 787198103fa165a3;
  - `kit_selftest_hosthead.sh` PASS on a dummy file: apply, idempotent re-apply, 3 bad values refused, restore exact,
    mode 600;
  - the key is ABSENT: 0 lines in local_production.env, ABSENT on all 3 roles, 0 in refresh-worker's environ (pid
    469);
  - the fleet checkout has `9a9a0b207`.
- **Correction to §24:** its `fleet_checkout_has_code=8e2149f0f NO` was true at 16:19Z. The fleet was ff'd to
  `8455f25c0` at 10:29:54 AM CST (16:29:54Z) and to `c2fb7f49b` at 10:42:19 AM CST 11-27, both of which carry
  `8e2149f0f`.
  - The code is on disk and unloaded: the parent booted on `e37a9697f`.
  - Any refresh-worker restart before 12-08 arms it as `head_rule=any`, today's rule.
- **Reading the two together after the load:**
  - The head rule acts 3-6 AM CST; this switch acts in the 5-10 PM CST evening.
  - A morning parent recycle frees host memory, so the evening refusal count can fall for that reason alone.
  - So P-H1..P-H5 (§18.1) are read with that day's recycle (yes or no) beside them, and a fall in refusals on a
    recycle day is not credited to this switch.
- **Revert:** kit `restore <backup>`, then a drained down/up (allowed outside a window). P-H4 / P-H5 (an OOM kill or
  rc -9) mean revert.

## 26. J on the 11-28 morning: held by the checkout rule as §23 expected; the `loaded` rule would have held too, mostly on rail-monitor tooling (read 2026-11-28 15:50Z = 9:50 AM CST, read-only)

**The morning, 09:00-11:59Z (3:00-5:59 AM CST).** Counts are of timestamped lines that are not `ALL_PROCESS_MEMORY`
lines.
- Parent pid 469 (boot `e37a9697f`, uptime 39.8-42.8 h): its own samples (n = 808) read 1,963-2,181 MB, apart from
  a 09Z low of 1,282 MB.
  - Every J line in the window carried 1,865-2,177 MB, above the 1,500 MB threshold.
- J logged 64 CHECK lines in the window, all holds, and 0 `RECYCLE_EXIT reason=board_parent_rss`:
  - 32 `board_building`;
  - 29 `children_running`;
  - 3 `code_on_disk_changed`. Those are the 3 moments J's other rules cleared (09:50:53Z, 11:30:52Z, 11:51:04Z), each
    with `boot_head` `e37a9697f677` and `disk_head` `4bfaa108af12`.
- **§23's expectation MET:** under today's rule (`any`), the moved checkout held J.
- At 15:50Z the parent is at 2,206 MB after 46.5 h.

**Replay of the `loaded` rule on this morning's range** (`e37a9697f..4bfaa108a`, the same proxy as §22):
- 189 files changed and 22 would hold, so the morning would still have been held. That is correct: 3 of the 22 are
  modules the parent loaded:
  - `pipeline/board_build_process.py`, the switch's own code, which the parent booted without;
  - `syndicate/features/shared/refresh_state_store.py`;
  - `syndicate/features/wnba/sources.py`.
- **The other 19 of 22 are rail-monitor tooling** under `scripts/rail_monitor/`: `.sh` and data files in
  `prior_live/`, `soccer_stale_1127/`, `ours_fix/`, `soccer_runs_1127/` and the folder itself. They hold because the
  rule holds on any non-Python file outside the exempt list.
- **No role reads that folder.** On origin/main, the 6 role files that name `rail_monitor` (pipeline/ and
  syndicate/) do so only in comments and docstrings:
  - `intelligence_state.py:10617`;
  - `rail_watch.py:5`;
  - `combined_board_shared_copy.py:6`;
  - `live_gameline_join.py:821,2324`;
  - `live_gameline_orientation.py:12`;
  - plus `intelligence.py:388`, which names a different script.
- **It lands often:** 45 commits touched `scripts/rail_monitor/` since 11-20, on 7 of 9 days. 31 non-Python files
  are there now.
- **So, as built, `loaded` would be held by rail-monitor tooling on most mornings,** whether or not anything the
  parent loaded changed. P-HR3 (a recycle when nothing it loaded changed) would rarely get its test.
- The narrow fix is to exempt `scripts/rail_monitor/`. A source-scan guard would then fail if any role code names it
  as a path, outside comments and docstrings. Not built: that is the user's call (asked 11-28).

## 27. J's head rule: `scripts/rail_monitor/` exempt (user "Yes, build it", 2026-11-28 ~10:15 AM CST); default-off, not loaded

- **The user's words.** The user typed "Yes, build it" in session 644b05ff's chat, answering "Exempt
  scripts/rail_monitor/ from the head rule before 12-07?" (after §26).
  - It approves the build only. Item A's 12-07+ LOAD YES is unchanged and still owed.
- **The change** is in `pipeline/board_build_process.py`, the parent self-recycle section, under the 11-21 loan from
  `layer2-board-process-split`. `scripts/rail_monitor/` joins `_HEAD_RULE_NON_RUNTIME_PREFIXES`.
  - It covers non-Python files only. A `.py` file there still holds once the parent has loaded it
    (`test_a_loaded_module_under_an_exempt_prefix_still_holds`).
  - Inert until item A loads: with the key absent, the rule is `any`, which never reads the diff.
- **Guard:** `test_no_role_code_names_the_rail_monitor_folder`.
  - It scans pipeline/, syndicate/ and every top-level `scripts/*.py` (the parent may import any of them).
  - It looks for a string literal with `rail_monitor` as a path part, leaving out docstrings and other bare string
    statements (`_string_literals(..., skip_bare_strings=True)`, which has its own test).
  - 0 hits today. The only literal containing the words is `layer2_rail_monitor_run.mjs`
    (`scripts/layer2_rail_monitor_probe.py:341`), a different file at the top of scripts/.
- **Tests** (`tests/test_board_split_memory_guard.py`, now 132; 8 new):
  - Windows: 132 passed.
  - The fleet host's Linux (fleet venv, nice 19, scrubbed ci-shaped env, this worktree on /mnt/c), the file plus its
    six neighbours: 266 passed / 1 skipped (the real-checkout git test: git refuses a /mnt/c worktree owned by another user), 0 new `wsl-crash` dumps (5 -> 5). Code commit `0cc34ecd0`.
- **Replay with the exemption** (same proxy as §22). Every morning's verdict is unchanged; on 11-28 the 19
  rail-monitor holds are gone:

  | morning | files held | why |
  |---|---|---|
  | 11-25 | 0 | — |
  | 11-26 | 1 | `scripts/run_refresh_worker.py` |
  | 11-27 | 0 | — |
  | 11-28 | 3 | all modules the parent loaded: `pipeline/board_build_process.py`, `refresh_state_store.py`, `wnba/sources.py` |

  So 11-28 still holds, correctly.
- **Item A in the batch** (`window-batch-load-1208`):
  - Its line, kit (sha16 `08f90d8cf1bc5d24`, unchanged) and load check are untouched.
  - This commit is class (a) in the batch's STEP 3: default-off behind a key the fleet does not set, and the batch's
    own item. So it never stops the window's ff early.
  - A requires only `8e2149f0f`. If TARGET carries this commit, A loads with the exemption; if not, it loads with the
    stricter rule. Either is safe.
  - Batch session 91b0c989 told.
- **P-HR2 after a load:** a held path under `scripts/rail_monitor/` would now be a rule bug, like the other exempt
  prefixes.

## 28. The parent's memory while J cannot recycle it (read 2026-11-28 ~16:40Z = 10:40 AM CST, read-only)

Under today's rule (`any`), J's self-recycle is held on every morning the checkout has moved since the parent's boot
(§23, §26). So until the 12-08 window, parent pid 469 (booted 2026-11-26 17:12Z on `e37a9697f`) restarts only for
some other reason.

- Its own `rss_mb` in the `ALL_PROCESS_MEMORY` samples, in 6-hour buckets from boot:

  | hours | samples | p50 MB | max MB | `container_memory_headroom_mb` min |
  |---|---|---|---|---|
  | 0-6 | 1,472 | 1,096 | 1,184 | 1,815 |
  | 6-12 | 1,548 | 1,181 | 1,352 | 1,584 |
  | 12-18 | 1,658 | 1,297 | 1,385 | 1,519 |
  | 18-24 | 1,621 | 1,550 | 2,963 | 1,264 |
  | 24-30 | 1,186 | 1,659 | 1,876 | 1,185 |
  | 30-36 | 1,042 | 2,166 | 2,616 | 783 |
  | 36-42 | 1,488 | 2,188 | 2,546 | 925 |
  | 42-48 | 1,211 | 2,170 | 3,397 | 1,047 |

- **The median has been FLAT at 2,166-2,188 MB for the last 18 hours,** after climbing from 1,096 MB in the first
  30. The spikes are larger (3,397 MB max in hours 42-48).
- The previous parent read 2,054.8 MB at 51.5 h uptime (11-26 12:02Z, §21's last CHECK line before its restart).
- **Not known:** how a parent behaves past about 2.5 days. Waiting for 12-08 means about 11.5 days of uptime. This
  reading cannot say whether the median stays flat.
- **What to watch until 12-08:**
  - the 6-hour median climbing above about 2,400 MB;
  - a `container_memory_headroom_mb` low under 500 MB (it was 783 MB in hours 30-36).
- If either happens, the lever is a drained refresh-worker restart under the restart rules (claim, idle after the
  save, preflight). It is the user's call, and it kills any in-flight sim. Loading item A early would not help: it
  changes only which checkout moves hold J.
- Reader: `C:\tmp\w1208_headrule\parent_trend.py <pid>`, read-only. Run it on the fleet with
  `wsl -- nice -n 19 python3 /mnt/c/tmp/w1208_headrule/parent_trend.py 469`. Its boot time is hard-coded for pid
  469.

## 29. What the held parent costs the board child (read 2026-11-28 ~19:35Z = 1:35 PM CST, read-only, nice 19)

**This corrects §28's second watch line.** On the fleet, `container_memory_headroom_mb` is not the VM's memory and not
page cache. It is the refresh-worker's DECLARED ceiling (7,936 MB, `SYNDICATE_LOCAL_MEMORY_LIMIT_MB`) minus the RSS of
the role's process tree (`_local_process_tree_rss_bytes`, `memory_observability.py:115`). Nothing enforces that
ceiling, but the board child's memory guard reads it. `container_memory_unreclaimable_mb` is None on the fleet, because
there is no cgroup.

- **The lows on 11-28:**
  - 58 MB at 16:43:49Z (10:43 AM CST). The tree was 7,878 MB: board child 5,275 MB, parent 469 at 2,266 MB.
  - 282 MB at 16:44:13Z, and 464 MB at 18:51:08Z.
- **The VM at 19:37Z:** MemAvailable 3,876 MB of 15,746 MB; 1,386 MB of the 4,096 MB swap in use.
- **The VM's one OOM kill since it booted (11-26 17:18Z):**
  - About 09:13Z 11-28 (3:13 AM CST). dmesg time is off by minutes.
  - The victim was a python process at 7,657 MB anon RSS, `oom_score_adj` 1000.
  - Only the CI suite runs at 1000 (`local_production.py` `CI_SUITE_OOM_SCORE_ADJ`, §15). Its janitor logged at
    09:06:03Z.
  - No role was killed: 469 is still up. The guard did its job. The runaway chunk is a lead.

**The tree split**, per 6-hour bucket from 469's boot (11-26 17:12Z). Columns:

- `tree`: the role tree's RSS (`container_memory_mb`).
- `rest`: tree minus parent. Mostly the board child, plus job children.
- `recycles`: `RECYCLE_EXIT reason=heavy_build_refused` lines. This is `worker_recycle`'s exit and not the parent's,
  because 469 is still up.
- `builds`: `BOARD_BUILD_TIMING` lines.

| hours | samples | tree p50 | tree p90 | tree max | parent p50 | rest p50 | recycles | builds | `MEMORY_GUARD_ABORT` |
|---|---|---|---|---|---|---|---|---|---|
| 0-6 | 1,472 | 5,233 | 5,465 | 6,121 | 1,096 | 4,150 | 0 | 64 | 0 |
| 6-12 | 1,548 | 5,522 | 5,796 | 6,352 | 1,181 | 4,357 | 0 | 68 | 2 |
| 12-18 | 1,658 | 5,415 | 5,880 | 6,417 | 1,297 | 4,115 | 0 | 75 | 1 |
| 18-24 | 1,621 | 5,643 | 6,081 | 6,672 | 1,550 | 4,184 | 2 | 71 | 7 |
| 24-30 | 1,186 | 5,451 | 6,086 | 6,751 | 1,659 | 3,785 | 0 | 42 | 4 |
| 30-36 | 1,042 | 5,666 | 6,385 | 7,153 | 2,166 | 3,639 | 6 | 30 | 28 |
| 36-42 | 1,488 | 5,794 | 6,252 | 7,011 | 2,188 | 3,615 | 2 | 56 | 22 |
| 42-48 | 1,394 | 5,788 | 6,359 | 7,878 | 2,189 | 3,620 | 7 | 45 | 47 |
| 48-54 (partial) | 449 | 5,797 | 6,530 | 7,472 | 2,260 | 3,532 | 2 | 14 | 12 |

- **The rest of the tree did not grow.** Its median fell from 4,150 to 3,532 MB.
- **The parent grew** from 1,096 to 2,189-2,260 MB. The tree's p90 rose by about the same amount, from 5,465 to
  6,250-6,530 MB.
- **The aborts and recycles followed the parent:**
  - Guard aborts went from 0-7 per 6 hours to 12-47 once the parent passed about 2,100 MB (hours 30 onward).
  - `heavy_build_refused` recycles per day, from every rotation (oldest line 11-22 12:31Z): 11-22: 1, 11-23: 1,
    11-24: 3, 11-25: 0, 11-26: 0, 11-27: 2, **11-28: 17** (01:09Z-18:27Z). Their `consecutive_refusals` sum to 76.
- **Completed board builds** went from 64-75 per 6 hours on day one to 30-56 since.
  - This is not a controlled comparison: the build count also moves with the slate.
  - But the same clock hours one day apart (hours 0-6 against 24-30) still fell, from 64 to 42.
- **So J's hold costs more than the parent's own memory.** It takes about 1.1 GB of the declared ceiling the board
  child builds in.
- **Item B, the host overdraft at 1,024 MB,** is the switch that lets the child build past the declared ceiling when
  the VM has room. It is queued for 12-08.
- **Before 12-08, the only lever is a refresh-worker restart, and that is a code load.**
  - The fleet checkout is at `3f50a330d`, 223 commits past 469's boot SHA `e37a9697f`.
  - At least 40 role-code `.py` files changed, among them `execution_exits.py`, `cell_calibration.py`,
    `optimizer_overlay.py`, `daily_optimizer.py` and `board_build_process.py`.
  - A restart needs a betting-change classification first. A `yes` outside a window needs `--outside-window` and the
    user's decision.
- **Leads not chased:**
  - live-odds-worker pid 1997705 booted about 18:12:33Z (from ps elapsed time); I saw no deploys.md entry for it.
  - Which CI chunk reached 7.7 GB at about 09:13Z.

## 30. What a refresh-worker restart would load: no betting change (classified 2026-11-28 ~2:10 PM CST = 20:10Z, read-only; user "Yes, classify them")

**The range.** A restart of the refresh-worker would load the fleet checkout `3f50a330d` into parent 469, which booted
on `e37a9697f`.

- The range has 223 commits. 51 touch runtime paths (everything outside `.syndicate/`, `docs/` and `tests/`); 15 of
  those touch only `scripts/rail_monitor/`, which leaves **36**.
- The board child and the job subprocesses already run the checkout. The child is a fresh `python -m
  pipeline.board_build_process --serve`, booted 19:05Z, after the 16:27Z ff to `3f50a330d`. So a restart changes only
  the code inside the parent.
- A role restart reuses the env built at `up`, so it changes no env.

**Each of the 36, by the same tests as a deploys.md `betting change:` line.** Sources:

- the commit message;
- `.syndicate/betting_changes.md` for the commits that loaded on another role;
- the batch file for the switched-off items;
- the fleet env, checked by key NAME only.

| class | commits | why it is not a betting change |
|---|---|---|
| tooling or data, no role runs it | `09ff0dd61` `90e7b6ff4` `1fb35fc7a` (`reports/live_gameline_accuracy/history.jsonl`), `21f4f25da` `343f8364f` (`.claude/skills`), `9bf09c85d` `af65dcac1` `df47956d6` `8a2e0f0c1` `13bc9bde7` (`scripts/` readers) | not role code |
| default-off, key absent on the fleet | `8e2149f0f` `0cc34ecd0` (item A), `fabdd54f7` (#865), `f69f7b6c8` `cc516f4b0` (#863), `a15d94bbc` `86fd3e943` `d3ec5b72e` (#847 (c)/(d) fixes; their A/B: byte-identical to main with the (c) and (d) keys absent) | the keys are unset (see below) |
| display or web-only | `3f50a330d` `5539173c6` `3231ee493` (BC-077) `9e6a68f43` (cheat sheets), `e250f9642` `d2ae632bf` `c641cc10d` `ad05b4ab0` (board pick first, display), `4bfaa108a` (NCAAF line index read streamed), `bcbb5465f` `fe46fb249` `8455f25c0` (templates and rail), `b709934b2` (gunicorn, BC-074) | display only, or web places no bets |
| worker behaviour, not betting | `ed8f85d50` (fair CLV fields on closing marks; BC-078 ride-along, "loads on refresh-worker at its next restart"), `a99dc4492` (BC-076), `c2fb7f49b` (BC-075), `82bfc6bbd` (exit-watch prune: "No exit rule reads a watch row"; loaded on live-odds-worker 11-26 17:40Z), `5b8f81085` (MLS ratings: identical through 2026, differs only from 2027-01-01) | measured or registered `no` |

10 + 8 + 13 + 5 = 36.

**The switch keys, by NAME only.** I counted the lines that name each key in `local_production.env`,
`fleet_env/refresh-worker.json`, the role spec and `/proc/469/environ`. That environ is readable: 194 `SYNDICATE_`
keys. All four counts are 0 for each of these keys:

- `SYNDICATE_CELL_CALIBRATION_RANK_STAKE`, `_LIVE_PROB`, `_DISPLAY`;
- `SYNDICATE_LIVE_GAMELINE_SOCCER_LANE_AGE`;
- `SYNDICATE_NBA_PREGAME_REUSE_MAX_AGE_SECONDS`, `_WINDOW_HOURS`;
- `SYNDICATE_BOARD_PROCESS_PARENT_RECYCLE_HEAD_RULE`.

**So a drained refresh-worker restart now is `betting change: no`, and it needs no window.**

- Under the batch's mechanical STEP 3, the non-switched commits that touch `syndicate/features/` would be class (c).
  STEP 3 gates an ff, though; it does not say whether a change is a betting change.
- The classification rests on the commit messages and the register. Only the key absence was re-measured.

**It is still a deploy, and it is the user's call:**

- the restart rules apply: claim, idle after the save, preflight `CLEAR` with `--betting-change no`;
- it kills any in-flight sim;
- this refresh-worker runs live work: `NCAAF_LIVE_RESIM`, `execute_portfolio`, and the paper ladder. So pick an hour
  with no live game.

**Its benefit is temporary.**

- The parent climbed from 1,096 to 2,166 MB in its first 30-36 hours (§29) and then went flat.
- J holds it again on any morning the checkout has moved, which is nearly every day.
- So one restart buys roughly 1.5 days at full build room.
- The batch's drained `down`/`up` on 12-08 restarts the parent anyway, and item B is the switch aimed at the child's
  build room.

## 31. The restart against six evenings: a fresh parent is back at the slate level within an hour, and aborts track the parent (read 2026-11-29 ~05:45Z = 11:45 PM CST 11-28, read-only, nice 19)

**Reader.** `C:\tmp\w1208_headrule\parent_curves.py`, over `refresh-worker.log.5` .. `.log` (11-22 12:31Z onward). It
reads timestamped lines only. Output: `C:\tmp\w1208_headrule\parent_curves_1129.txt`. For each UTC hour it prints:
- the refresh-worker parent's rss p50 (the process whose cmdline runs `scripts/run_refresh_worker.py`);
- its board child's rss p50;
- the declared headroom min;
- that hour's `MEMORY_GUARD_ABORT`, `heavy_build_refused` and `BOARD_BUILD_TIMING` counts.

**The same four hours each evening, 8 PM to midnight CST (02:00-05:59Z):**

| evening (CST) | parent | started | age (h) | parent p50 (MB) | aborts | refused | builds |
|---|---|---|---|---|---|---|---|
| Sun 11-22 | 3094013 | morning reset 4:37 AM | 13.5-16.5 | 1,927-2,034 | 7 | 1 | 49 |
| Mon 11-23 | 4109821 | morning reset 4:17 AM | 15.7-18.7 | 1,976-2,086 | 13 | 2 | 35 |
| Tue 11-24 | 753771 | window down/up 2:30 AM | 17.5-20.5 | 1,716-1,849 | 4 | 0 | 46 |
| Wed 11-25 | 753771 | same parent | 41.5-44.5 | 2,186-2,237 | 7 | 0 | 33 |
| Thu 11-26 (Thanksgiving) | 469 | boot 11:12 AM | 8.8-11.8 | 1,190-1,309 | 0 | 0 | 44 |
| Fri 11-27 | 469 | same parent | 32.8-35.8 | 2,190-2,441 | 27 | 4 | 19 |
| **Sat 11-28** | **2366959** | **restart 7:13 PM** | **0.8-3.8** | **1,790-1,834** | **3** | **1** | **25** |

**What it shows:**

- **The restart worked for this window.** 3 aborts and 1 refusal recycle, against 27 and 4 the night before in the same hours.
  - All 3 aborts came at 02:37-02:42Z (8:37-8:42 PM CST), 84 min after the restart, with declared headroom 1,690-1,865 MB
    against the 1,900 floor. Then there were none to 05:38Z.
  - Builds were 25, against 19 the night before. Build count also follows build cost, which a Saturday NCAAF slate raises
    (section 16: 473-612 s per build), so builds are not a clean memory reading.
- **H2 again (sections 13 and 16).** The new parent booted into Saturday's live slate and read 1,790 MB by its first full
  hour (p50, 02Z). That is the third such case, after 152916 and 2397127.
- **Aborts track the parent's size, across evenings.**
  - Parent p50 under about 1,850 MB: 0-4 aborts in these 4 h (11-24, 11-26, tonight).
  - Parent at 1,930 MB or more: 7-27 (11-22, 11-23, 11-25, 11-27).
  - The board child varied too (p50 3,300-4,400 MB in these hours), so this is a tendency over 7 evenings, not a rule.
- **A morning reset does not clear a busy evening.** 11-22 and 11-23 had a parent reset at about 4:30 AM CST. By 8 PM
  each was at 1,930-2,090 MB, with 7 and 13 aborts. This is what a daily J recycle (item A's aim) looks like, and it
  repeats section 16.

**What it corrects:**

- **Section 30's "one restart buys roughly 1.5 days at full build room" is wrong.** It extrapolated from 469's first 30 h,
  which began on Thanksgiving, the lightest evening in the table.
  - A restart into a slate is back at about 1,800 MB within an hour.
  - What a restart removes is the ratchet above that level: here 2,370-2,440 MB fell to 1,790-1,834, about 550-650 MB.
  - The parent keeps that gain until a heavier slate raises its high-water mark.
- **Section 29's framing is too strong.** It named J's held recycle as the reason for 11-28's refusals.
  - The ratchet made 11-27's evening the worst in the table.
  - But parents that were reset every morning still hit 7-13 aborts in these hours.
  - Section 16 already said J cannot cover a busy evening. Section 29 should have carried that forward.

**What it means for the lane:**

- **Item A (J's head rule)** keeps a parent off the ratchet. That is worth about 550-650 MB on day 2 onward, and on this
  table it is the difference between 13-27 aborts and 0-7.
- **Item B (host headroom)** is the switch aimed at the remaining refusals. The guard refuses against the declared
  ceiling, not the host (section 16, with section 14's host reading).
  - Tonight's 3 aborts read 1,690-1,865 MB, which is 35-210 MB short of the floor. Each shortfall is inside B's
    1,024 MB overdraft.
  - Whether B would have granted them depends on host MemAvailable at those instants, which this reader does not read.

**J tonight.**

- J has not recycled a parent since it loaded on 11-24. There is no boot in 09-12Z after 11-24 08:30Z, and both parents
  since lived 56-58 h.
- Parent 2366959 read 1,793 MB at 05Z, above J's 1,500 MB threshold. Its uptime passes 21,600 s at 07:13Z. The fleet
  HEAD read `ad43edc61` at 05:38Z, which equals its boot head.
- So under `head_rule=any`, J's first fleet recycle is due at 09Z (3 AM CST), unless an ff moves the checkout before then.
- A J recycle there gives Sunday's NFL evening a parent about 9-15 h old. That is the 11-22/11-23 shape above, with this
  code.

## 32. J on the 11-29 morning: no recycle, because #857's drained down/up replaced the parent at 2:23 AM CST (read 2026-11-29 12:05Z = 6:05 AM CST, read-only, nice 19)

**Readers.** All three are in `C:\tmp\w1208_headrule\`: `j_morning_1129.sh` (09:00-12:05Z), `boot_0823.sh` and
`abort_0711.sh`. They read `refresh-worker.log.1` + `.log`, on timestamped lines that are not `ALL_PROCESS_MEMORY`.

**What happened:**

- **Section 31's prediction did not get its test.** It said J's first fleet recycle was due at 09Z. Instead, lane
  `web-anon-limit-load-1129` (#857, deploys.md `2026-11-29 08:23:28Z`) ran a drained full `down`/`up` at 08:23:28Z.
  - That run had no ff. The checkout stayed `ad43edc61`, and its kit left the refresh-worker env without the web key.
  - Parent 2366959 had lived 7.2 h and read p50 1,698 MB in its last hour.
  - The new parent is 2724497: `BOOTED` 08:23:48Z, and `PARENT_RECYCLE_ARMED ... boot_head=ad43edc61c04 head_rule=any`
    08:23:50Z.
- **J could not act in 09-12Z.** The new parent was 0.6-3.7 h old, under J's 21,600 s minimum, and under its 1,500 MB
  threshold. 09-12Z logged 0 `PARENT_RECYCLE` lines.
- **So J has still not recycled a parent on the fleet** since it loaded on 11-24.
- **The 2:23 AM boot gives H2 its quiet-morning case on this code.** Parent 2724497 read hourly p50 795 / 825 / 817 / 888 MB
  (08-11Z), with a max of 1,067. Section 13's quiet-morning band was 730-850 MB.
- **The board, 07:00-12:05Z:**
  - 0 `MEMORY_GUARD_ABORT`, 0 `heavy_build_refused` and 0 Tracebacks.
  - One `BOARD_PROCESS_EXITED rc=75 reason=recycle` at 07:35:59Z.
  - 27 builds from 09:00Z, of 167-193 s each.

**What is next for this parent:**

- **Sunday's NFL evening.** At 8 PM-midnight CST (02-06Z 11-30) it will be 17.6-21.6 h old, booted into a quiet morning.
  That is the 11-22 / 11-23 morning-reset shape in section 31's table, on `ad43edc61`.
- **J's next chance.** At 09Z 11-30 it is 24.6 h old, and probably over 1,500 MB after the evening. Under `head_rule=any`,
  any ff during Sunday holds it.

## 33. The parent's 7 AM CST step is the daily accuracy summary, run inside the parent; and today's four ffs will hold J at 3 AM (read 2026-11-29 19:26-19:39Z = 1:26-1:39 PM CST, read-only, nice 19)

**Readers.** All are in `C:\tmp\w1208_headrule\`: `window_read.sh` (12:00-19:30Z), `step_13z.py` (per-minute parent RSS),
`tag_diff.py` (line kinds new at 13:00Z), `accsum3.sh` (the summary's own lines, every rotated log) and
`fleet_pulse.sh`. The `loaded` replay is `head_rule_replay_1130.py`, in session 644b05ff's scratchpad. Counts are of
timestamped lines that are not `ALL_PROCESS_MEMORY` lines.

**The step at 13:00Z 11-29 (7:00 AM CST):**
- Parent 2724497 read 981-1,104 MB in every minute from 12:50 to 12:59Z. It then read:
  - 1,623 MB at 13:00Z;
  - 2,726 MB at 13:03Z;
  - 2,040-2,083 MB at 13:04-13:07Z;
  - 1,585-1,646 MB by 13:16-13:19Z.
- Its hourly p50 has been 1,497-1,598 MB ever since (14-19Z). The first NFL kickoff was at 18Z, five hours after the step.
- **The job is `_launch_autorun_accuracy_summary` (`scripts/run_refresh_worker.py:3626`).** The parent's own main loop
  calls it inline (`:8831`), directly behind settlement.
  - Its gate (`ACCURACY_SUMMARY_TARGET_HOUR_CENTRAL`, default 7) refused for the last time at 12:59:45Z.
  - `[accuracy_summary] AUTORUN_DONE sports=8 elapsed_s=88.872 error=none` was logged at 13:04:13Z.
  - In between, the log has `LEDGER_CHUNKS_ACCEPTED count=45 bytes=4022021316 records=818757` (13:03:25Z), 8 sports
    scored (NBA `sample_size=378934`), and `PROJECTION_DONE bytes_in=318322228` (13:04:13Z).
- **It runs every day.** An NBA `SPORT_SCORED` line falls at 13:02-13:07Z on all 7 days the logs still hold
  (11-23..11-29).
- **Today's peak also cost the board child.** `BOARD_PROCESS_RECYCLE pid=2724549 reason=post_build_headroom` fired at
  13:03:10Z (headroom 1,742.2 MB, pair RSS 6,192.9 MB), and the child respawned at 13:03:24Z.

**The parent steps up at 13Z on every day of `parent_curves_1129.txt`, and again today:**

| day | parent age at 13Z | 12Z p50 | 13Z max | 14Z p50 | 12Z -> 14Z |
|---|---|---|---|---|---|
| 11-22 | 0.5 h | 906 | 2,611 | 1,265 | +359 |
| 11-23 | 2.7 h | 678 | 2,367 | 1,338 | +660 |
| 11-24 | 4.5 h | 687 | 2,386 | 982 | +295 |
| 11-25 | 28.5 h | 1,642 | 2,927 | 1,789 | +147 |
| 11-26 | 52.5 h | 2,027 | 2,484 | 2,098 | +71 (n 103-108 per hour, in the DNS outage) |
| 11-27 | 19.8 h | 1,315 | 2,963 | 1,585 | +270 |
| 11-28 | 43.8 h | 2,102 | 3,397 | 2,205 | +103 |
| 11-29 | 4.6 h | 998 | 2,726 | 1,505 | +507 |

- **At its peak the run adds 1,295-1,728 MB** to the parent's 12Z p50 (8 of 8 days; 11-22's run is before the oldest
  log, so its line is only the RSS).
- **What it leaves behind depends on the parent's age:**
  - parents under 5 h old kept +295 to +660 MB (4 of 4);
  - parents 19.8-52.5 h old kept +71 to +270 MB (4 of 4).
  - A plausible reading, not tested: an older heap already holds freed arenas that the run reuses, and a fresh heap has
    to grow.
- **What this changes:**
  - **H2 needs a third term.** Sections 13 and 32 read a quiet morning's parent at 730-890 MB, and section 31
    attributes the rise to the slate. A morning-reset parent also gains about +300-660 MB at 7 AM CST from the summary
    alone, before any NFL game.
  - **J recycles before the summary, not after it.** J's window is 09-12Z (3-6 AM CST), and the summary runs at 13Z
    (7 AM CST). So a J recycle hands the summary a fresh parent an hour later, and on the 4 young-parent days above the
    run kept +295 to +660 MB.
  - **A third lever, not built.** Running the summary in a child process that exits would return its residue every
    day, and its peak would still need room while it ran. It moves the parent's memory and therefore the board's
    cadence, so by BC-053's rule it is a betting change to classify when it is built. It would be default-off on main,
    and loaded in a window. That is the user's call.

**J at 3 AM CST 11-30: held by the checkout. PRE-REGISTERED (written before 09Z 11-30).**
- **The fleet checkout moved 4 times today**, all ffs:
  - `69b899bc4` at 12:24:42 PM CST (deploys.md `2026-11-29 18:24:43Z`, lane `surface-consistency-oversight`);
  - `0963b75db`, `f7ae4c3e4` and `e0fe19f7f` at 12:50:25, 12:57:32 and 1:03:52 PM CST (deploys.md
    `2026-11-29 18:50:41Z / 18:57:39Z / 19:03:54Z`, lane `past-date-chips-latency`).
- **Read at 19:26:12Z:** HEAD `e0fe19f7f`; parent 2724497 alive (etimes 39,758 s, 1,641 MB); boot head `ad43edc61`.
- **J is already past its threshold.** 51 `BOARD_PROCESS_PARENT_RECYCLE_CHECK held=outside_window` lines since 13Z
  carry `parent_rss_mb` 1,501-1,557 MB.
- **Prediction:** 0 `RECYCLE_EXIT reason=board_parent_rss` in 09-12Z 11-30.
  - Each check that J's other rules clear holds with `code_on_disk_changed` (boot `ad43edc61c04`, disk `e0fe19f7f625`),
    unless something replaces the parent first.
  - That makes two mornings in a row that J cannot act: 11-29 because of a down/up, and 11-30 because of four ffs.
  - Reader: `wait_j_1130.sh` (task bl15qs4qn), at 12:05Z 11-30.
- **Under `loaded`:** the replay ran on `fa83ec8d9`'s code, with the rail-monitor exemption, using section 22's 93-file
  proxy.
  - 53 files changed between boot and disk, and the proxy holds on 0 of them.
  - 9 changed `.py` files lie outside the proxy. Each would hold only if the parent had imported it lazily:
    - `pipeline/portfolio_commit.py`;
    - `syndicate/blueprints/ask_the_syndicate_adapter.py` and `intelligence.py`;
    - `syndicate/features/ncaab/live_resim.py`;
    - `syndicate/features/shared/`: `board_game_picks.py`, `game_chip_scoreboard.py`, `live_verdict.py`,
      `portfolio_commit.py` and `venue_scope.py`.
  - That is section 22's 11-27 shape: unknown.

**The day, 12:00-19:30Z (6 AM-1:30 PM CST):**
- 3 `MEMORY_GUARD_ABORT`, at 15:35:16, 15:45:30 and 18:11:09Z (9:35 AM, 9:45 AM and 12:11 PM CST). Headroom read
  1,832 / 1,819 / 1,896 MB.
- 0 `heavy_build_refused`, and 82 builds.
- 3 board exits:
  - 13:03:19Z, the post-build-headroom recycle above. Its line is interleaved with a `MEMORY_WATCHDOG` line.
  - 16:20:09Z, `rc=75 reason=recycle`.
  - 18:46:58Z, `rc=0 reason=exit` (uptime 8,803 s). That fits the board-child TERM in deploys.md `18:24:43Z`.
- 1 Traceback in 16Z, not chased.
- At 19:36Z the host had 2,730 MB available of 15,746 MB, with a load average of 13.4.
- **Fixed in the evening reader:** `evening_window.py` now matches `] MEMORY_GUARD_ABORT` and
  `[board_process] BOARD_PROCESS_EXITED`. On 02-06Z 11-29 and 12-19:30Z 11-29 its counts are identical to the old
  version's (copy at `evening_window.before_1129.py`).
- **Correction to section 31:** Saturday 11-28's row reads 25 builds; complete, it is 27. Section 31 was written while
  05Z was partial.

## 34. CORRECTION to section 33: settlement, not the accuracy summary, leaves most of the 7 AM CST step (read 2026-11-29 ~20:40Z = 2:40 PM CST, read-only, nice 19)

**The parent runs two jobs inline at 7 AM CST, back to back.**
- **Evaluation settlement** comes first: `_launch_autorun_evaluation_settlement`, `scripts/run_refresh_worker.py:3881`.
  - On 11-29 its gate passed after the 13:00:16.831Z `RECONCILIATION_AUTORUN_GATED` line.
  - It logged `SETTLE_PERSIST` for 11-27 at 13:00:58Z and for 11-28 at 13:01:35Z.
  - The loop resumed at 13:02:11Z (`BOOK_GRID_TICK`).
- **The accuracy summary** came next, from 13:02:44.8Z to 13:04:13Z (`AUTORUN_DONE`, `elapsed_s=88.872`).
- Section 33 credited the whole step to the summary. That was wrong: the parent was already at 1,550-1,637 MB at
  13:00-13:02Z, before the summary started.

**Per day.** Reader: `C:\tmp\w1208_headrule\settle_vs_summary.py` (refresh-worker.log.5 .. .log). Settlement's span runs
from its first to its last `[evaluation_settlement]` line. The summary's span is `AUTORUN_DONE` minus `elapsed_s`. All
figures are the parent's RSS in MB:
- pre: the median over the 10 min ending 60 s before settlement;
- mid: the median between the two jobs;
- peak: the maximum during the summary;
- post: the median 20-30 min after the summary.

| day | settlement | summary | pre (n) | mid (n) | peak | post (n) | settlement step | summary step |
|---|---|---|---|---|---|---|---|---|
| 11-23 | 13:00:37-13:01:07 | 13:01:59-13:03:11 | 679 (55) | 1,196 (2) | 2,367 | 1,528 (54) | +517 | +332 |
| 11-24 | 13:00:43 | 13:01:35-13:02:45 | 688 (54) | 957 (1) | 2,386 | 986 (54) | +269 | +29 |
| 11-25 | 13:00:51 | 13:01:48-13:03:01 | 1,605 (46) | 1,804 (3) | 2,927 | 1,845 (47) | +199 | +41 |
| 11-26 | 13:01:30-13:01:45 | 13:06:35-13:07:42 | 1,951 (17) | 2,148 (5) | 2,408 | 2,059 (21) | +197 | -89 |
| 11-27 | 13:00:50-13:01:06 | 13:02:35-13:04:01 | 1,316 (45) | 1,575 (3) | 2,963 | 1,713 (52) | +259 | +138 |
| 11-28 | 13:01:07-13:01:40 | 13:03:01-13:04:43 | 2,109 (52) | 2,436 (3) | 3,397 | 2,404 (46) | +327 | -32 |
| 11-29 | 13:00:58-13:01:35 | 13:02:44-13:04:13 | 1,004 (46) | 1,563 (3) | 2,726 | 1,587 (45) | +559 | +24 |

- **Settlement leaves +197 to +559 MB** (7 of 7 days).
- **The summary peaks at 2,367-3,397 MB, but keeps only -89 to +41 MB** on 5 of 7 days. On 11-23 it kept +332, and on
  11-27 +138.
- **Caveat:** `mid` rests on 1-5 samples a day, because the sampler thins while the loop is blocked. The two steps are
  therefore uncertain separately, but their sum (pre to post) is not.

**What still stands from section 33:**
- the daily 13Z step;
- its size by parent age;
- that J's window (09-12Z) comes before it;
- the summary's peak, which recycled the board child at 13:03:10Z on 11-29 (`post_build_headroom`, headroom 1,742.2 MB);
- the J pre-registration for 11-30.

**What changes:** "A third lever" now has two parts.
- Running the summary in a child process that exits removes the 1.3-1.7 GB peak. Its own residue is at most +41 MB
  on 5 of 7 days.
- The residue itself is mostly settlement's, so settlement in its own process is the other part.
- Both are betting changes by BC-053's rule, built default-off and loaded in a window.
- The user answered "Yes, build it" (11-29 ~1:45 PM CST) to "Build the accuracy summary into its own short-lived process,
  default off?". That was before this correction, so whether the scope should also cover settlement is owed to the user.
- **Nothing was built.** The ownership change of 2026-11-29 (session 644b05ff: ARCHIVE NOW) stopped the work before any
  edit. The owed item is in todo #850, area `board`, owner lane `board-memory-owner`.
