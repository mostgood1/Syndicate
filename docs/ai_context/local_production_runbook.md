# Local production runbook: Syndicate on one machine

Lane `local-production-host`, 2026-09-30. On 2026-09-30 at 06:37:51Z Render suspended all three services for billing: web `srv-d88ahvrbc2fs73eodu30`, refresh-worker `srv-d91dpertqb8s73co8ls0` and live-odds-worker `srv-d91dpertqb8s73co8lt0`. This runbook moves production onto one machine you own. The tool that does it is `scripts/local_production.py`.

---

## 1. Assessment: what production is, and what changes locally

### What Render ran (render.yaml plus the dashboard)

| Render service | plan | start command | local role |
|---|---|---|---|
| `syndicate` (web) | standard, 2 GB | gunicorn `wsgi:application`, 2 workers × 4 threads | `web`: gunicorn on Linux/WSL2, waitress on native Windows |
| `refresh-worker` | pro, 4 GB | `scripts/run_refresh_worker.py` | `refresh-worker` |
| `live-odds-worker` | standard, 2 GB | `scripts/run_live_odds_refresh_worker.py` | `live-odds-worker` |
| `syndicate-refresh-state` | keyvalue | Redis | local `redis-server` (or Memurai), started by `up` |
| `model-scorecard` cron (dashboard only) | `30 11 * * *` UTC | `publish_model_scorecard.py --publish --verify` | a scheduled job inside `up` |
| `sim-input-reports` cron (dashboard only) | `0 7 * * *` UTC | `publish_sim_input_reports.py --publish --verify` | a scheduled job: `--no-pull` (inputs are already on the shared disk) |
| `ci-suite` cron (dashboard only) | `0 8 * * *` UTC | `run_ci_suite.py --pytest-chunks 8 --pytest-workers 0` | a scheduled job: `local_production.py ci-run`, in `<home>/ci-checkout` with a scrubbed env |
| `mlb-season-artifacts` cron (dashboard only) | `0 9 * * 1` UTC | `publish_mlb_season_artifacts.py --publish --verify` | a scheduled job (Mondays), builds straight into the data root; needs `pybaseball` in the venv |
| Render's per-service disks | — | — | `data-backup` job, `09:15` UTC daily: `local_production.py backup` (section 4) |
| three 50 GB disks, one per service | — | — | **one** shared data root |

The three services run the **same code** with **different environments**. The environment decides which loops run where. For example, the intelligence loop runs only on refresh-worker, the live-odds loop and the MLB refresh tick only on live-odds-worker, and the MLB sim, weekly sports and look-ahead only on refresh-worker.

So the local tool does not hand-write any run-mode. At every `up` it builds each role's env from three layers, a later one winning: `scripts/fleet_role_spec.json` (the keys each role declares, frozen 2026-11-17 from what `render.yaml` declared), then the role's env snapshot `<home>/fleet_env/<role>.json` (section 3), then your local overrides in `local_production.env`. **Nothing reads `render.yaml` or `render_env/` any more** (lane `render-config-retirement`, 2026-11-17; `.syndicate/findings_2026-11-17_render_config_retirement.md`).

### Changes from Render, and why each one is there

| Change | Why |
|---|---|
| `{data_root}/*` becomes `<home>/data/*` (and `{repo_root}/*` the checkout), the same path for all three roles. These placeholders replaced Render's `/opt/render/project/{data,src}` prefixes when the snapshot moved to `fleet_env/` | There is one disk. Readers resolve artifacts from `data_root()` directly. |
| `SYNDICATE_WEB_PUBLISH_URL` is **removed** | On Render, workers pushed files to web and pulled them back over HTTP because the disks were separate. On one disk that path is **harmful**, not merely redundant: the publish receiver `os.replace`s and merges the very file the worker is appending to, so rows appended during a merge are lost. With the URL unset, the publisher logs `*_SKIP_NOT_CONFIGURED` and does nothing, which is correct here. |
| `SYNDICATE_INTERNAL_WEB_BASE_URL`, `SYNDICATE_WNBA_LIVE_BOX_BASE_URL` and `SYNDICATE_BASE_URL` point at `http://127.0.0.1:<port>` | Unset, the code falls back to the public `syndicate-an21.onrender.com`, which is suspended. |
| `SYNDICATE_HOSTED=true`, plus `SYNDICATE_SERVICE_NAME`, `SYNDICATE_SERVICE_ID`, `SYNDICATE_INSTANCE_ID` and `SYNDICATE_GIT_COMMIT` per role, and, since 2026-11-17 (lane `render-config-retirement`), NOT under the Render-era names (`RENDER`, `RENDER_SERVICE_NAME`, ...): no role carries them, and no code reads them. Readers ask these names only (`syndicate/features/shared/service_identity.py`). Take the before/after reading of any drained `down`/`up` with `scripts/fleet_role_env_reading.py snapshot` (before `down`) and `compare` (after `up`) | The code branches on these. They turn on the request-path compute guard, required portfolio login and disk compaction. Most importantly, without a marker **web starts the intelligence and live-refresh loops on its first request whatever their flags say** (`syndicate/app.py _start_background_loops`), and you get a second board builder on the same disk. |
| State store: a local Redis on `127.0.0.1:6379` | Production is keyvalue. With `SYNDICATE_HOSTED=true`, the workers refuse a file backend. |
| Bootstrap runs **once** in `up`, before any role starts, and `SYNDICATE_BOOTSTRAP_ON_START=0` inside the roles | This is the same seed-only copy of the checkout mirror that Render ran at boot. Existing files are never overwritten. It runs once instead of racing on one disk. |
| Money is **always paper** unless you pass `up --allow-live-execution` | The live services ran `SYNDICATE_EXECUTION_MODE=live` and `LIVE_ARMED=1` with real Kalshi and Polymarket keys. Importing that env must not, by itself, arm real orders on a new machine. |
| `RENDER_API_KEY` is never passed to any role | A local fleet must not act on the Render account. |
| The `model-scorecard` job runs **without** `--publish` | `--publish` self-publishes over HTTP onto the file its own `write()` already wrote to disk. |

### What does NOT carry over (read before trusting anything)

1. **Data that existed only on Render's disks.**
   - Examples: `mlb_source/tracking/book_quotes` (about 330 MB/day, the only line-movement record), the evaluation and execution ledgers, `reports/intelligence/opportunity_population/*`, `reports/live_gameline_accuracy/history.jsonl` and `feed_live`.
   - The git `data/**` tree is a *lossy, per-family-windowed mirror* (CLAUDE.md). Everything local starts from it, and history rebuilds from today onward.
   - The only way to recover the disk-only data is `/api/ops/artifacts/export`, which needs the web service **running**. That means paying the bill and unsuspending long enough to export. **Decide this first. It is a billing decision only you can make.** If you do it, pull over the private path or accept the egress (August egress was about 2.1 TB against a 25 GB allowance, so scope the export with `names_only=1` and explicit families).
2. **The Render keyvalue contents** (run manifests, watermarks, lane state). A fresh Redis starts empty. Everything in it is rebuildable state, not records.
3. **Memory ceilings.**
   - Render's 2/4/2 GB cgroup limits were what the memory guards read.
   - **CORRECTED 2026-09-30 (first native-Windows run):** with no cgroup limit, those guards did NOT "let everything through". Every headroom gate treats unmeasurable as insufficient and failed CLOSED: game-chip publishing skipped 34/34, MLB overview isolation was refused, and the MLB daily sim starved on `intelligence_pipeline_busy_and_no_headroom`.
   - `up` now gives each role `SYNDICATE_LOCAL_MEMORY_LIMIT_MB` = its old Render plan (2048/4096/2048). Where no cgroup limit is readable, `memory_observability` measures the role's process-tree RSS (psutil) against that ceiling, so each gate trips where it did on Render. Render never sets the key. Override it in `local_production.env`.
   - `status` shows each role's RSS next to its old plan size so you can watch the ratchet.
   - Web's gunicorn `--max-requests` and anon-memory recycle still apply under gunicorn.
4. **Native Windows** (use WSL2 instead, section 2):
   - Process liveness and the file locks are no longer a Windows gap (fixed `67b5f471`, lane `windows-process-liveness`). Every liveness check goes through `syndicate/features/shared/process_liveness.py`, which uses OpenProcess on Windows instead of `os.kill(pid, 0)` (that is CTRL_C_EVENT there). The book-quote and portfolio-books locks take an `msvcrt` lock instead of being skipped.
   - Install psutil (`requirements-dev.txt`) on a native Windows host. Without it the PID-reuse check cannot read a process's command line, and it assumes a match (fails open).
   - `os.replace` onto an open file fails intermittently.
   - Gunicorn does not run, so web is served by waitress.

---

## 2. Setup (Windows host, WSL2 recommended)

WSL2 is the supported host. Everything in section 1's Windows row goes away, gunicorn runs exactly as on Render, and Redis is native.

```powershell
# PowerShell (admin), once
wsl --install -d Ubuntu
```

```bash
# Inside Ubuntu (WSL2)
# Ubuntu 24.04 ships Python 3.12 and has no python3.11 package: add deadsnakes first.
# Run this INSIDE Ubuntu; Windows PowerShell 5.1 rejects `&&` (the 2026-10-01 setup hit that).
sudo add-apt-repository -y ppa:deadsnakes/ppa && sudo apt update && sudo apt install -y python3.11 python3.11-venv python3.11-dev build-essential redis-server
# Clone INSIDE the Linux filesystem, not /mnt/c (10x faster I/O, and not OneDrive):
git clone https://github.com/mostgood1/Syndicate.git ~/Syndicate && cd ~/Syndicate
python3.11 -m venv ~/.venvs/syndicate && . ~/.venvs/syndicate/bin/activate
pip install -r requirements.txt psutil waitress pyyaml
```

Native Windows fallback (no WSL):

- `py -3.11 -m pip install -r requirements.txt psutil waitress pyyaml`
- Install **Memurai Developer**, which is Redis-compatible and runs as a Windows service. Alternatively, run `up --state file`, which clears `SYNDICATE_HOSTED`; section 1 lists what that turns off.
- Keep `SYNDICATE_LOCAL_HOME` **out of OneDrive**. The default is `%LOCALAPPDATA%\SyndicateProd`.
- **Found on the first native-Windows run (2026-09-30, lane `local-production-first-run`):**
  - **Clone at least two directories below the drive root**, e.g. `C:\SyndicateProd\repo\Syndicate`. At `C:\Syndicate`, web crashes on import with `IndexError: 3`, because `pipeline/intelligence_state.py` calls `repo_root_from(__file__)` = `parents[3]` (`#313`). On Render that resolves to `/opt/render`, so the clone depth reproduces Render and the code is left alone. `doctor` now checks it.
  - **Do not use the `%LOCALAPPDATA%` default when running from the Claude desktop app** (or any MSIX-packaged shell). Writes there are redirected into `...\AppData\Local\Packages\<app>\LocalCache\Local\`, so the data root is invisible to your own shells and is deleted with the app. Set `SYNDICATE_LOCAL_HOME=C:\SyndicateProd\home` for every command.
  - `--state` is a **global** flag and goes before the subcommand: `local_production.py --state file doctor`.

## 3. Configure

```bash
python3 scripts/local_production.py init
```

- `init` creates `<home>`:
  - `~/syndicate-prod` on Linux/WSL, or `%LOCALAPPDATA%\SyndicateProd` on Windows.
  - Override with `SYNDICATE_LOCAL_HOME`, and pick it **once**: the Redis keys embed the absolute data-root path.
- It also writes `<home>/local_production.env`, a template listing every key the role spec declares without a value, plus the dashboard-only keys the code reads. It generates a fresh `ADMIN_TOKEN`.

**The role env snapshot, `<home>/fleet_env/{web,refresh-worker,live-odds-worker}.json`.** It holds each role's full live env (88 / 182 / 148 keys), imported ONCE from the Render API on 2026-10-01 into `render_env/` (when the blueprint was about 166 keys behind live), and moved to `fleet_env/` on 2026-11-17 by `scripts/fleet_env_snapshot.py migrate` (the only code that reads `render_env/`; that directory is left on disk as the rollback for older checkouts). **`up` refuses to start a role whose snapshot is missing** (absent is not off: the venue keys and most `*_AUTORUN` switches live here); `--allow-missing-env-snapshot` overrides. It is the fleet's own copy now: the import command (`import-render-env`) was removed 2026-11-15 with the rest of the Render tooling (lane `render-retirement`; `docs/ai_context/render_retirement.md`), because Render must not be needed for anything.
- The files hold real values, mode 600, outside the repo. **Never commit them, and never print a value.**
- Anything in `local_production.env` overrides them. Use it to change a single key (`ROLE__KEY` for one role), such as your own `ADMIN_TOKEN` or turning an autorun off; then a drained full `down`/`up`.
- **They are not in the DATA backup** (it copies `<home>/data`), and neither is `local_production.env`. Since 2026-11-16 they have their OWN encrypted backup instead -- see "Fleet secrets backup" below. Render is no longer a way back.

Without the snapshot, you must set these yourself in `local_production.env`. `doctor` lists what is absent per role.

**Fleet secrets backup** (`scripts/fleet_secrets_backup.py`; todo `#766` D5, option E1, user 2026-11-16 "Yes, build E1"). `fleet_env/` (`render_env/` before 2026-11-17) and `local_production.env` hold every live venue and API secret, and the data backup never carried them.
- **What runs:** `local_production.py backup` (the nightly `data-backup` job) runs the data snapshot and archive unchanged, THEN `fleet_secrets_backup.py backup --out <offdisk>/secrets`. That step tars both files IN MEMORY with a manifest (names, sizes, sha256, key COUNTS), encrypts it with `gpg --symmetric` (AES256, SHA512 S2K), and writes ONE `fleet-secrets-<UTC>.tar.gpg` into `SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR/secrets` (OneDrive on the fleet), `.partial` until complete. It then decrypts the file it wrote and checks it; one that does not read back is renamed `.bad` and the run fails. The newest 30 are kept. Plaintext never touches a disk. Nothing secret is printed.
- **The passphrase** is a file on the fleet host, `~/.syndicate-secrets-passphrase` (mode 600, at least 16 characters; `SYNDICATE_SECRETS_PASSPHRASE_FILE` moves it). **The same passphrase must also be in the user's password manager: that is the only copy off this machine, and without it every backup is unreadable.** Created by the user, never by a session:
  ```bash
  ( umask 077; openssl rand -base64 33 > ~/.syndicate-secrets-passphrase )
  cat ~/.syndicate-secrets-passphrase   # copy it into the password manager, then clear the terminal
  ```
- **Exit codes:** a missing or unsafe passphrase file is rc 3; gpg failing is 4; a failed read-back is 5. Any of them makes `backup` exit 7 when the data backup itself succeeded, so `status` and the watchdog's job check show it. `backup --no-secrets` skips the step.
- **Check a backup:** `python3 scripts/fleet_secrets_backup.py verify` decrypts the newest and reports, per file, `same as live` / `DIFFERS from live` with key counts.
- **Restore** (a lost disk or a bad edit): install gpg, put the passphrase from the password manager into a mode-600 file, then
  ```bash
  python3 scripts/fleet_secrets_backup.py --passphrase-file <file> restore --file <offdisk>/secrets/fleet-secrets-<ts>.tar.gpg --to /tmp/secrets-restore
  ```
  It refuses a non-empty target and the live home. A backup taken before 2026-11-17 holds `render_env/`: run `python3 scripts/fleet_env_snapshot.py migrate --home /tmp/secrets-restore` to produce `fleet_env/`. Move `local_production.env` and `fleet_env/` into `<home>` by hand, keep them mode 600 (the directory 700), then do a drained full `down`/`up`.
- **When it starts:** the nightly run uses the FLEET checkout, so it starts after the next fleet ff that carries it, and only once the passphrase file exists. Until then a run exits 7.

| key | role | note |
|---|---|---|
| `EVALUATION_SETTLEMENT_ENABLE_REFRESH_WORKER_AUTORUN` | refresh-worker | Absent means OFF. Do NOT set `EVALUATION_SETTLEMENT_REFRESH_INTERVAL_SECONDS` at all: any value overrides the daily gate (CLAUDE.md #284). |
| `RECONCILIATION_ENABLE_REFRESH_WORKER_AUTORUN`, `RECONCILIATION_ENABLE_MLB_ACTUALS_WRITER` | refresh-worker | The ledger records `=true` on live. |
| `SYNDICATE_ENABLE_SOCCER_WEEKLY_REFRESH_AUTORUN` | refresh-worker | The ledger records `true`. |
| `SYNDICATE_ENABLE_SOCCER_PREGAME_REFRESH_AUTORUN` | live-odds-worker | The ledger records `true`. |
| `ANTHROPIC_API_KEY` | web | Ask the Syndicate. Absent means snapshot-only answers. |
| `KALSHI_*`, `POLYMARKET_US_*` | workers | Venue quotes. Orders happen only when live-armed. |
| `SYNDICATE_PORTFOLIO_USERNAME`, `SYNDICATE_PORTFOLIO_PASSWORD_HASH` | web | Required: with `SYNDICATE_HOSTED=true`, `/portfolio` returns 503 until they are set. |

## 4. Run

```bash
python3 scripts/local_production.py doctor   # must print READY
python3 scripts/local_production.py up       # foreground; Ctrl-C stops everything cleanly
```

`up` does the following:
1. Starts Redis if nothing answers (persistent, AOF, loopback only). If a Redis already answers (the WSL host's apt/systemd `redis-server`, which ships `appendonly no`), `up` turns AOF on with `CONFIG SET` + `CONFIG REWRITE` and prints `[redis] aof=...`.
2. Seeds the data root (first run: about 2 GB, a couple of minutes).
3. Starts web and waits for `/healthz` 200.
4. Starts both workers.
5. From then on:
   - restarts any role that exits, with backoff from 5 s up to 5 min;
   - rotates logs at 200 MB -- at spawn by rename, and every minute by copy+truncate for a role that never exits (refresh-worker);
   - runs `SCHEDULED_JOBS` (the four Render dashboard crons plus `data-backup`), each once on its UTC day at the first tick at or after its time. `status` lists each job's last run and rc, and compares each role's loaded commit with HEAD. A role is flagged `STALE -- N runtime file(s) changed` only when role code differs. A gap made only of ledger, docs, tests, reports, data, `*.md` or the supervisor's own `scripts/local_production.py` / `deploy/local/` reads `no role code changed -- nothing to load`. A gap git cannot diff reads `STALE?`. A gunicorn `HUP` loads new code but keeps the old `RENDER_GIT_COMMIT`, so `STALE` on web after a HUP means "stamp", not necessarily "code".

**Backups** (`local_production.py backup`, also the nightly `data-backup` job). It runs in two stages:
- **Snapshot:** rsync the data root, plus `redis-cli --rdb`, into `SYNDICATE_LOCAL_BACKUP_DIR` (default `<home>-backup`, the same filesystem as the data root). Each snapshot is hard‑linked against the previous one, so an unchanged file costs nothing. The newest 7 are kept (`--keep`). A snapshot stays `<ts>.partial` until its `manifest.json` (file counts, bytes, rsync rc, commit) is written.
- **Off‑disk archive:** the newest snapshot is `tar | gzip -1`'d into ONE file in `SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR` (default `/mnt/c/SyndicateBackup` on WSL). The newest 2 are kept (`--offdisk-keep`). The WSL disk is one VHDX file, so this archive survives a lost or unregistered distro. It is still the same physical disk, so for disk failure, copy `C:\SyndicateBackup` to a second drive or off the machine.
- **On the production fleet** `SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR=/mnt/c/Users/tempadmin/OneDrive/SyndicateBackup` since 2026-10-26 (user decision; OneDrive carries the archive off the machine). First run verified: 4.71 GB, rc 0. `deploys.md` 2026-10-26 17:30Z. The old `C:\SyndicateBackup` archives no longer rotate. Since 2026-10-30 the archive is written in `/mnt/c/Users/tempadmin/SyndicateBackup-staging` (beside OneDrive, same volume; `SYNDICATE_LOCAL_BACKUP_OFFDISK_STAGING_DIR` overrides) and moved in only when complete, and a failed write is retried once after 300 s (`--offdisk-retries`, `--offdisk-retry-delay`). The 10-30 09:21Z write had failed with `Cannot allocate memory`; the cause is not established. `deploys.md` 2026-10-30.
- **The archives are online-only in OneDrive** `[2026-11-17, lane c-drive-cleanup-record, user request]`. The two archives were set `attrib -P +U` once OneDrive showed them in sync, which freed 23.7 GB on C:. The Windows task `SyndicateBackupOnlineOnly` does the same to each new archive, hourly (`C:\SyndicateProd\backup_online_only\mark_online_only.ps1`, host-local and NOT in this repo; it rewrites `last_run.txt` every run and appends to `mark_online_only.log` per file it marks). The task is needed because a folder-level `+U` does not reach new files (measured: a new file synced in 5 s and stayed local). OneDrive frees a copy only after it has uploaded, and nothing in the backup job reads an archive's contents (retention only globs, stats and unlinks). **So a restore downloads ~12 GB first:** pin the archive (`attrib -U +P <file>`, "Always keep on this device"), wait until it is local, restore, then unpin it (`attrib -P +U <file>`). The task leaves a pinned file alone. The old `C:\SyndicateBackup` archives (10-25, 10-26) were deleted 11-17. **A full C: fails the backup with EIO:** on 2026-11-17 at 09:34Z, with C: nearly full (1.6 GB free that morning), the archive copy and `fleet_secrets_backup.py` both failed `OSError(5, 'Input/output error')` (`job-data-backup.log`). The secrets run left a 0-byte `.partial`, which its next run clears; the archive landed later that day.

**Why not rsync straight onto `/mnt/c`:** WSL mounts it as 9p with `uid=0` and no metadata, so every utime from the WSL user is refused. Measured 2026‑10‑01: 2,946 `failed to set times` errors in 4 minutes, with 2,768 of ~41k files copied. Without mtimes, `--link-dest` never matches. Secrets (`render_env/`, `local_production.env`) are deliberately not in it: they have their own encrypted backup ("Fleet secrets backup" above).

**Log lines and `fleet_logs.py`.** Every role (and scheduled job) starts with `scripts/local_logstamp` first on `PYTHONPATH`. Its `sitecustomize` prefixes each line the role prints with `2026-10-02T14:36:49.123Z `, the per-line time Render used to add. The prefix is added inside the role, not by piping through the supervisor, so a supervisor crash cannot break a role's stdout. The supervisor builds each role's env once, at `up`, and a role restart reuses it. So the prefix needs a full `down` + `up` of the supervisor; a role restart, including live-odds-worker's 6-hourly exit, is not enough. Off switch: `SYNDICATE_LOCAL_LOG_TIMESTAMPS=0`. `scripts/fleet_logs.py` reads these files, rotations included; they are its only source since 2026-11-15, when its Render logs path was removed, and asking it for Render now fails. It was `scripts/render_logs.py` until 2026-11-17, and that name still works as a shim. From Windows it reads them through `\\wsl.localhost`. A line carrying neither the prefix nor a web access-log stamp gets the time of the nearest earlier stamped line. That time is marked `~` and counted as APPROXIMATE (a lower bound); `--exact-only` drops such lines. Its callers (census scripts, watchers) need no change.

**Fleet events file** `[2026-12-08, lane fleet-ops-owner]`. The supervisor's own lines (in the file `up` writes to, often `supervisor.log`) carry no timestamp. So from the code that carries this note, `up` also appends one JSON line per event to `~/syndicate-prod/logs/fleet_events.jsonl`: `up` (commit, money, roles, `env_sha16` of `local_production.env`), `redis_start`, `role_start` (pid, restarts, instance id), `role_exit` (code, signal, ran_s, CLAIMED/UNCLAIMED), `job_start` / `job_finish` (rc) / `job_killed`, `down_begin` / `down_done`. Each line has a UTC `ts`. Read it to date a confounded window (a restart, a Redis restart, a job running) instead of guessing. It is written by the supervisor only; the print lines are unchanged. An OS-side Redis restart (apt) is NOT in it: check `/var/log/apt/history.log` for that.

live-odds-worker exits by design every 6 h (`SYNDICATE_LIVE_ODDS_WORKER_MAX_UPTIME_SECONDS`), and the supervisor restarts it. That is expected, not a crash.

Operations:

```bash
python3 scripts/local_production.py status            # pids, RSS vs old plan, /healthz, log tails
python3 scripts/local_production.py down              # from another shell
python3 scripts/local_production.py env --role refresh-worker   # exact env a role gets (secrets masked)
tail -f ~/syndicate-prod/logs/refresh-worker.log
```

Start at boot and restart on failure:

- **Windows, native** (measured 2026-09-30, lane `local-production-boot-task`: the task started the fleet, `/healthz` 200 in 85 s, same home reused): `powershell -ExecutionPolicy Bypass -File deploy\local\install_windows_task.ps1 -Mode Native -LocalHome C:\SyndicateProd\home -GlobalArgs '--state file' -Python <path to python311-x64\python.exe>`. All three flags are needed, and the script header says why. The trigger is **at logon**. Starting at boot with nobody signed in requires "Run whether user is logged on or not", which asks for your Windows password, so set it yourself in Task Scheduler.
- **Windows, running WSL2** (the production host since 2026-10-01, lane `local-production-wsl`): `powershell -ExecutionPolicy Bypass -File deploy\local\install_windows_task.ps1 -Mode Wsl -WslDistro Ubuntu-24.04 -WslRepo '~/Syndicate' -LocalHome '~/syndicate-prod'`. This uses the venv python (`-WslPython`, default `~/.venvs/syndicate/bin/python`); Ubuntu's own `python3` has none of the requirements. Measured: gunicorn 2x4 with `WEB_MEMORY_GUARD_ARMED`, `REFRESH_STATE_BACKEND = keyvalue` on both workers against apt's redis-server 7.0.15 (a systemd unit, so `up` finds it already answering), and `/healthz` reachable from Windows on `127.0.0.1:10000` through WSL localhost forwarding.
  - **WSL distros are per Windows account.** Install Ubuntu as the account the task runs as, or the task sees no distro.
  - **Cloning from a Windows checkout under `/mnt/c`** trips git's ownership check (`dubious ownership`), and `-c safe.directory` is NOT inherited by the clone's upload-pack. A throwaway `GIT_CONFIG_GLOBAL` file holding the exception works and leaves `~/.gitconfig` alone. Expect about 90 MB/min across `/mnt/c`.
  - **Updating the fleet checkout: fast-forward from `github`, never from `origin`.** Because of the clone above, `~/Syndicate`'s `origin` is the Windows checkout `/mnt/c/SyndicateProd/repo/Syndicate`, which nothing updates on a schedule; measured 2026-10-02 it sat at `80bdd00c`, 81 commits behind the fleet. `git merge --ff-only origin/main` there prints "Already up to date" and changes nothing. Use `git fetch github main && git merge --ff-only github/main`. Since 2026-10-02 `main`'s upstream is `github/main`, so `git status -sb` shows the real gap and `git merge --ff-only @{u}` works too. Code run by per-run subprocesses (the odds runs, vendor `predict-date`) is loaded from disk on its next start, so a fast-forward needs no restart for it; role code does.
  - **Migrating a native data home:** rsync it over and exclude `*.lock` and `*.pid`. A Windows PID in a lock would be checked against Linux processes. Seed-only bootstrap then fills in only what is missing, so the migrated files win.
  - This registers a logon task that runs `up` in WSL and restarts it every minute on failure.
  - Also run `powercfg /change standby-timeout-ac 0`. Modern Standby suspends scheduled-task children, so the workers silently stop.
- **Linux, or WSL with systemd:** use `deploy/local/syndicate-prod.service`. Install steps are in its header.

**Live money** needs *both* of these; neither alone arms it:
- the env (imported or local) says `SYNDICATE_EXECUTION_MODE=live` and `SYNDICATE_EXECUTION_LIVE_ARMED=1`;
- `up --allow-live-execution`.

`up` prints `money: LIVE` or `money: paper` on its first lines. Paper still RUNS: `SYNDICATE_EXECUTION_ENABLED` is 1 by default, so the paper books fill, live-odds-worker settles the real venue accounts (it reads them; it never places anything) and logs `ORDER_PATH`. Until 2026-10-02 it was forced to 0, and the fleet booked no paper fill and no settlement. `SYNDICATE_EXECUTION_ENABLED=0` in `local_production.env` turns it off. The day stake caps are stored in the execution store, not in env, and start fresh on a new Redis.

**Health watchdog** (`scripts/local_watchdog.py`, run every 5 minutes by `deploy/local/watchdog.ps1`). Render showed a dead service on its dashboard; here nothing did. It has two halves:
- **Inside WSL**, it checks:
  - the supervisor and each role process;
  - a crash loop (3 or more restarts since the last check);
  - `/healthz`;
  - each role's log written within 15 minutes, which catches a hung worker that hasn't exited;
  - missed, overrunning or failed scheduled jobs;
  - backup age under 30 hours;
  - at least 10 GB free.
- **On Windows**, `watchdog.ps1` shows a notification when the check says to, and alerts by itself when WSL doesn't answer.

Alerts fire when a problem is new, again while it persists (failures every 6 hours, warnings every 24), and once when it clears. Install it with `deploy\local\install_watchdog_task.ps1`. That copies `watchdog.ps1` into `C:\SyndicateProd\watchdog` and registers `SyndicateFleetWatchdog`, which runs whether or not you are logged on (LogonType Password, set by hand in Task Scheduler; re-running the installer keeps that and only refreshes the script copy). Notifications are Windows toasts, so they are only SEEN while you are logged on. Use `-TestToast` to prove notifications reach you. Logs: `C:\SyndicateProd\watchdog\watchdog.log` for Windows‑side runs, and `<home>/logs/watchdog.log` for transitions. **It can't alert while the laptop sleeps.** A missed run starts on wake, so an outage during sleep is reported late, not never.

**Auto-recovery** `[2026-10-04, lane fleet-watchdog-auto-recovery, after a 5 h 14 min outage]`: when the supervisor itself is down (no pidfile, or a dead supervisor) on two consecutive checks (>= 9 min), the watchdog runs `Start-ScheduledTask SyndicateLocalProduction`, at most 3 times an hour, then alerts only. It logs `RECOVERY_START` in `C:\SyndicateProd\watchdog\watchdog.log`. **For deliberate maintenance, create `~/syndicate-prod/watchdog_no_autostart` before `down` and delete it after**, or the watchdog will start the fleet back up within about 10 minutes. It runs whenever the watchdog task does, including while you are logged off.

**WSL unreachable emails you, and a dead-man's switch covers the machine itself** `[2026-10-20, lane watchdog-unreachable-email]`. While WSL is down the WSL-side mailer can't run, so `watchdog.ps1` emails you itself through the same Gmail account. It sends once WSL has failed to answer for 10 min (`-EmailAfterMinutes`), again every 6 h while it stays down, and once when it answers again. Shorter blips stay toast-only: 48 blips 10-02..10-19 all recovered on their own (longest 25.7 min). The SMTP settings are in `C:\SyndicateProd\watchdog\smtp_alerts.json`. The password is DPAPI-encrypted under your Windows account and the file is ACL'd to you. Run `watchdog.ps1 -SetupEmail` to re-copy them from `~/syndicate-prod/alerts.env` after changing the app password, or add `-PromptPassword` to type them instead. `-TestEmail` sends one test. Every run ends with a GET to the healthchecks.io URL in `C:\SyndicateProd\watchdog\heartbeat_url.txt` (set it with `-SetupHeartbeat <url>`), and healthchecks.io emails you when the pings stop. That covers sleep, power loss, network loss, and a watchdog that throws before it finishes. Log lines: `EMAIL_SENT` / `EMAIL_FAILED` / `EMAIL_OFF` / `HEARTBEAT_FAILED` in `C:\SyndicateProd\watchdog\watchdog.log`.

**Execution alerts by email** `[2026-10-19, lane execution-alerts]`. The same 5-minute watchdog checks live Kalshi/Polymarket execution (`scripts/execution_watchdog.py`) and emails you through Gmail (`scripts/alert_mailer.py`). It reads what live-odds-worker already writes and adds no writer to the money path.
- **Setup (once, by you):** create a Gmail app password (Google Account → Security → 2-Step Verification → App passwords), then inside WSL write `~/syndicate-prod/alerts.env` with `SYNDICATE_ALERT_SMTP_USER=<you>@gmail.com` and `SYNDICATE_ALERT_SMTP_PASSWORD=<app password>`, and run `chmod 600` on it. That file is NOT `local_production.env`, so the password never enters a role's environment. To check it, run `~/.venvs/syndicate/bin/python ~/Syndicate/scripts/alert_mailer.py status`; to send one test email, run `... alert_mailer.py test`.
- **What emails:** execution heartbeat stale (> 25 min), kill switch engaged, a live order unconfirmed for > 20 min (it blocks live runs), balance stamp > 30 min old, a balance read that isn't `ok`, spendable balance below $50 Kalshi / $25 Polymarket, a Polymarket pending deposit (a warning), an unknown submit, a burst of ≥ 3 order-adapter failure lines in one check (held 30 min, so one incident sends one email), and every fleet FAIL (live-odds-worker gone, crash loop, healthz, supervisor). Fleet WARNs (a nightly job's rc, backup age, disk) stay toast-only. Every threshold can be overridden in `alerts.env` (names in the `execution_watchdog.py` docstring).
- **Dedupe and rate limit:** same rules as the toasts (new, repeat every 6 h while failing, one CLEARED). One email per check, at most 6 an hour. Mail that fails to send waits in `<home>/run/alert_outbox.json` and is retried each check for 24 h. The log is `<home>/logs/alert_mailer.log`.
- **Daily digest** at or after 8 AM Central covers yesterday (Central): balances and their change, live and paper orders, fills, fees, settled W-L-P and P&L, execution ticks and refusals (counted per tick), and open findings. **If the digest stops arriving, the watchdog itself is down** (laptop asleep or WSL down). Nothing on this machine can email about its own death.
- **Prove it:** `scripts/execution_alert_drill.py --alerts-env ~/syndicate-prod/alerts.env` runs every trigger against its own redis and a temp home and sends five `[Syndicate DRILL]` emails. Off switch: `SYNDICATE_WATCHDOG_EXECUTION=0` in the watchdog's environment.

## 5. Exposing the site (optional)

Web binds `127.0.0.1` by default. Do not port-forward it. To serve the public:

1. Install `cloudflared` and create a named tunnel to `http://127.0.0.1:10000` in the Cloudflare dashboard.
2. Put `CLOUDFLARED_TUNNEL_TOKEN=...` and `SYNDICATE_PUBLIC_URL=https://your.host` in `local_production.env`. `up` then supervises the tunnel as a fourth role, and the URL becomes `SYNDICATE_EXTERNAL_URL`.
3. Set portfolio credentials first. `/api/syndicate/query` is public and capped by `SYNDICATE_ASK_LLM_MAX_CALLS`, as on Render.

`.github/workflows/daily-update.yml` (manual trigger) takes a `base_url` input. Point it at the tunnel URL; it still needs the `ADMIN_TOKEN` secret to match your local one.

### LAN access (other devices on the home network) `[lane lan-forward-guard, 2026-10-12]`

"Do not port-forward it" above means the ROUTER (internet -> host). Reaching the site from a phone or laptop on the
same network is a different thing: a Windows `portproxy` rule `<lan-ip>:10000 -> 127.0.0.1:10000`, which WSL
localhost forwarding then carries into the VM. The rule needs a Private-profile inbound firewall rule for TCP 10000,
and the IP Helper service (`iphlpsvc`) to serve it.

**The rule alone is not enough.** iphlpsvc binds a rule's listener only when the service starts. If the LAN address
is not up yet (boot before Wi-Fi/DHCP, resume from sleep), the bind fails silently and is never retried. Measured
2026-10-09: rule present, firewall rule present, iphlpsvc Running, and no listener on `10.0.0.199:10000`, so every
LAN connection was refused while `localhost:10000` worked.

The fix is a SYSTEM task, `SyndicateLanForward`. It runs at boot, on every network connect, and every 5 minutes. It
re-points the rule if DHCP moved the address, and restarts iphlpsvc if the listener is missing. Install once from an
**admin** PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File deploy\local\install_lan_forward_task.ps1
```

- **State lives in `C:\SyndicateProd\lan-forward\`.** `last_run.txt` is overwritten on every run, so a stale time
  there means the task is not firing. `lan_forward.log` records repairs only.
- **A repair blips Tailscale.** `Restart-Service iphlpsvc` needs `-Force`, because Tailscale depends on it, and
  `-Force` stops Tailscale too. The guard restarts any dependent that was running.
- **A non-admin session cannot read this task's status** (`Get-ScheduledTaskInfo` returns access denied). Read
  `last_run.txt` instead.

## 6. Verified in the lane session (Linux container, 2026-09-30)

This is what was measured, and what was not.

**Measured:**
- `init`, then `doctor`, reported READY.
- `up`:
  - Redis started.
  - Bootstrap seeded 1.9 GB in 136 s, rc 0.
  - Web ran under gunicorn 2×4 with `MALLOC_ARENA_INIT` and `WEB_MEMORY_GUARD_ARMED`, as on Render, and `/healthz` returned 200.
  - `/`, `/mlb`, `/nba`, `/nfl`, `/nhl`, `/wnba`, `/ncaaf` and `/intelligence` returned 200.
  - `/portfolio` returned 503, which is correct: `mode=required`, no credentials set.
- Both workers printed `REFRESH_STATE_BACKEND = keyvalue` and wrote about 40 state keys to the local Redis.
- The scorecard job started against `base=http://127.0.0.1:10000` and the local data root.
- RSS after about 3 minutes: web 292 MB, refresh-worker 235 MB, live-odds-worker 552 MB (children included). There were no unplanned restarts. A deliberate `kill -9` of refresh-worker was restarted by the supervisor in 10 s and reconnected to the state store.
- `down` stopped every role and Redis.

**Not measured:**
- Fresh data. That container's egress policy denied The Odds API, ESPN, statsapi and Kalshi, so no odds fetch or sim completed there.
- The first real measurement is on your machine: after about 15 minutes of `up`, check that `data/mlb_source/source_artifacts/data/...` has today's odds snapshot and that the board shows a fresh `generated_at`.
- Record that reading in `.syndicate/deploys.md`. Until then, "local production works end to end" is an unverified belief.
