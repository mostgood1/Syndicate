# Moving Syndicate to the MSI Cyborg 14 A13V (plan only; nothing moves without Amyn's go)

Fleet ops, 2026-12-20. Target: x86 laptop, 32 GB RAM, 1 TB SSD, running Syndicate only. Current host: Snapdragon ARM PC,
31.6 GB shared with Chrome/Claude, WSL capped at 15 GB, swapping ~100 MB/s (memory-stalled 31% of the time).

## 1. OS choice
| | Windows 11 + WSL2 (same stack) | Ubuntu 24.04 bare metal |
|---|---|---|
| Fleet (supervisor, workers, Redis) | identical to today | identical (the fleet is already Ubuntu 24.04) |
| 35+ `Syndicate*` Windows tasks (dashboards, janitor, freshness alarm, cheat sheets, rail watch, ops status) | work unchanged | must be ported to systemd timers (~2-3 days) |
| WSL flakes (WSAETIMEDOUT, vhdx compaction, DNS tunnel) | still there, far less with a 26 GB cap | gone |
| Usable RAM | cap ~26 GB of 32 | ~30 GB |
| Windows Update reboots | need active-hours + no-auto-restart policy | none |
**Recommendation: phase 1 = Windows + WSL2 on the laptop (fastest, lowest risk, keeps every task). Phase 2 (optional, before any public/cloud path) = Ubuntu bare metal once the tasks are ported.** Both reuse the same data and the same restore drill.

## 2. What Amyn does by hand
1. Plug the laptop into AC and wired Ethernet (USB-C adapter if needed); give the router a fixed address for it.
2. Windows: sign in to OneDrive (the data archive and encrypted secrets live there); install the password manager (the secrets passphrase is there).
3. Give the session access: Tailscale login (free), and approve the Claude desktop/remote session on the laptop.
4. Decide the cutover date and say "go" for each stage (restore drill, paper run, cutover).
Everything else is scripted by fleet ops.

## 3. Laptop 24/7 settings
- MSI Center: battery charge limit ("Best for battery", about 60%); never leave it at 100% on AC for months.
- Power plan: sleep Never on AC, hibernate off (`powercfg /h off`), lid close = do nothing, USB selective suspend off, PCIe link state off.
- BIOS: "restore on AC power loss" = on, if the A13V BIOS has it; otherwise a small UPS is the answer.
- Windows Update: active hours 6 AM-2 AM and "no auto-restart with logged-on users"; the fleet task set to run whether logged on or not, with auto-logon as the fallback (this is gap list #1 a/b, which the laptop gets right from day one).
- Fan profile Balanced, hard flat surface or cooling pad, dGPU not needed.
- Defender exclusions for the WSL disk and the data root (scanning 113 GB costs CPU and I/O).
- `.wslconfig`: memory=26GB, swap=8GB, autoMemoryReclaim=gradual; zswap trial from the 12-22 measurements.
- Windows tasks to install first: the janitor, feed freshness, board build watch, boot check, fleet watchdog, ops status.

## 4. Data, Redis and the secrets restore (this is the restore drill, gap #4)
1. Install WSL Ubuntu-24.04, clone the repo, rebuild the venv (amd64 wheels), install Redis.
2. **Secrets:** download the newest `fleet-secrets-*.tar.gpg` from OneDrive, decrypt with the passphrase from the password manager, restore `local_production.env` and `fleet_env/*.json`. Time every step and write the real steps into the runbook.
3. **Data:** copy the latest OneDrive `SyndicateBackup/<ts>.tar.gz` (about 25 GB) and untar into `~/syndicate-prod/data`. This tests that the off-disk archive is actually restorable. Then rsync the delta from the live fleet over Tailscale/LAN (hard-link style, like the nightly snapshot) so the first copy is not the final one.
4. **Redis:** restore from the snapshot inside that archive for the drill; for the cutover use a fresh `.rdb` dumped after the drain.
5. Pass criteria: healthz 200, board builds, Redis dbsize matches the source within the drain's own writes, a diff of artifact counts per sport, the fleet boot check green.

## 5. Side-by-side paper run, then cutover (live money on exactly one host at a time)
- **Side by side (about 7 days):** the laptop runs the full fleet in paper mode (the live arm switch unset; check it with `grep` of the env, not memory). The old PC stays LIVE. Compare daily: board rows, sim win probabilities, recommendations and CLV.
- **Cutover, in a betting-change window** (12-22 is too soon; next windows are 01-05 and 01-19): claims and preflight on the old host; drained `down`; final data rsync + a fresh Redis `.rdb`; start the laptop fleet with the arm switch ON; **disable the old PC's `SyndicateLocalProduction` and watchdog tasks first** so a reboot or watchdog can never bring a second live fleet up; run reconcile and confirm no duplicate or orphan orders; watch the first 3 live orders.
- **Rollback:** if reconcile disagrees in the first 4 hours, drain the laptop, copy state back, re-enable the old host. Keep the old PC's fleet data untouched for 14 days.
- Rule: never both armed. The arm switch is the single point; the cutover checklist reads it on both hosts and writes both readings.

## 6. x86 re-baseline
This PC is ARM64; the laptop is x86-64. Python code is portable, but numpy/scipy/BLAS differ, so sim outputs can shift in the last digits. During the paper week, compare per game: |delta win probability| median and 99th percentile, any recommendation that flips side, any CLV or calibration shift. Proposed tolerance (Amyn decides): median under 0.2 pp, 99th percentile under 1 pp, 0 side flips on live-eligible bets. Inside it the move is "betting change no"; outside it, the move counts as a betting change and the 800-event gate restarts, so it must be Amyn's call.

## 7. Remote access and the later public path
- **Now:** Tailscale on both PCs and the phone. RDP or the hub dashboards reach the laptop from anywhere; no ports opened on the router.
- **Later, public:** Cloudflare Tunnel (no open port) in front of the read-only `/ops` and board pages, with an access policy (email one-time codes or Google SSO) and rate limits; no ops actions or order endpoints are exposed. That is gap list #12. Betting keys stay on the laptop; nothing public can reach them. A full cloud host (not just a tunnel) would still need the venue location checks and the secrets plan.

## 8. Timeline
| Day | Step | Needs |
|---|---|---|
| 0 | Laptop prep: updates, power settings, WSL, repo, tasks | Amyn's hands, 2 h |
| 1-2 | Restore drill from OneDrive (timed), data copy | OneDrive sync, password manager |
| 3-9 | Side-by-side paper run | none |
| next window | Cutover | Amyn's go |
| +14 | Decommission the old fleet | Amyn |
