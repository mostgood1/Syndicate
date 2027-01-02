# Removing Syndicate from the Windows PC, and keeping the laptop dedicated

Decided 2026-12-22, Amyn: "work sessions run here - i want syndicate box truly dedicated". The laptop (`syndicate-box`) runs
Syndicate, records data and backs it up. Nothing else. Claude work sessions run on this PC against a small fresh clone.

## 1. What the laptop keeps, and what goes (nothing deleted without Amyn's yes)
Keeps: the fleet (`syndicate-prod`), the code copy `~/Syndicate`, `~/syndicate-tasks` + timers, `~/railmon`, `~/inplay` + `~/inplay_runner`
(recorder), `~/repo-mirror.git` (read by Rail Watch and the recorder), `~/syndicate-offdisk` (offsite staging), the `syndicate-ro` login,
Tailscale, the read-only deploy key, `nodejs` only while Rail Watch needs it.
Goes (scratch, measured 12-22): `syndicate-prod/data_rehearsal` 118 GB, `~/restore_drill` 23 GB, `syndicate-prod/redis_pre_keyfix_1222`
1.4 GB, `~/redis_drill`, `~/cutover`, `~/gap_sampler_1222.log`, `/tmp` scripts, `local_production.env.bak-1221`/`.pre-*` copies once the
01-05 update has settled; `intelligence.html.pre-*` backups after the greens/wording settle; the `ci-suite` scheduled job (at the next
restart, 01-05 window); the two fleet-ops SSH keys and `/etc/sudoers.d/90-fleetops` (Amyn's go). No tests, research jobs or dev
checkouts run there. `build-essential`/`gcc`/`tmux`/`git`: leave (system), they are not Claude sessions.

## 2. This PC after the move
- A fresh clone (no `data/`, no fleet, no WSL): `C:\Users\tempadmin\Coding\Syndicate` is replaced by a new `git clone` (the old tree is
  renamed `Syndicate-old-<date>` and kept as fallback until Amyn approves its delete). Sessions use `session_worktree.py open` as today.
- Stays: the Tailscale tunnel (`SyndicateLaptopTunnel`, `127.0.0.1:10000`) and the read-only `syndicate-ro` login for reading data.
- The old WSL fleet disk (429 GB) and `C:\SyndicateProd` (7 GB) go after the ports are verified. Fallback length: Amyn has not chosen
  (coordinator proposes 7 days after the last port is verified).

## 3. Moving an owner session without losing work in progress
1. Owner commits and pushes its branch (or `git bundle` is already in `~/syndicate-offdisk/pc_only_1222/`, which holds every ref at 12-22).
2. Owner runs `python scripts/session_worktree.py land --lane <slug>`, or leaves its branch pushed.
3. In the new clone: `git fetch origin && python scripts/session_worktree.py open --lane <slug>`; for an unpushed branch,
   `git fetch <bundle> <branch>:<branch>` from the bundle then `open`.
4. Uncommitted files: copy from the `pc_only_1222/primary_dirty.tar` or the per-worktree `.patch`/`.untracked.tar` (`git apply`).
5. Lane marker `.syndicate/.current-lane.<id>` is recreated by `lane_open.py`; no ledger change needed.
6. Scripts that read `C:\SyndicateProd\...` or the primary tree path move to the new path or the laptop (`~/inplay`, `~/railmon`).

## 4. Order (Amyn marked *)
1. Port the recorder (running on the laptop since 12-22 17:20Z, compare 12-23), rail close, surface consistency, ops status; live gameline
   accuracy is ported (timer on); lanes watch retired (task disabled).
2. Verify the PC-only backup: checksum + one small test restore (see below).
3. Owners move to the new clone (section 3).
4. * Amyn approves each delete: old tasks, WSL disk (429 GB), worktrees (88), `C:\SyndicateProd`, old tree; fresh OneDrive token; remove the
   two fleet-ops keys and the sudoers file on the laptop.
