"""Nightly in-play recording + stage-2 scoreboard (lane in-game-trading). Read-only.

Run by the Windows scheduled task "Syndicate inplay nightly" (user-approved
2026-10-22) from a stable copy in C:/tmp/inplay_runner/, NOT from a worktree:

  1. sync: refresh the runner's copies of RUNNER_FILES from the repo's
     `origin/main` (`git show`, read-only: no fetch, no checkout). A file not on
     origin/main keeps its current copy.
  2. read ESPN for tonight's slate (`dates=<date>`) per sport; no game -> exit.
  3. wait (Idle priority) until 30 min before the first scheduled start.
  4. run scripts/inplay_recorder.py into <root>/inplay_<date>/ until 30 min
     after the last final (hard cap: last start + 6 h). OddsAPI is polled for a
     sport only while one of its games is in play (6 credits/min/sport, regions us,eu).
  5. copy the fleet's NBA live re-sim ledger in (`wsl -- cp`; the UNC path
     fails for it), then run inplay_edge_report.py, inplay_fair_score.py and
     inplay_scoreboard.py: <dir>/scoreboard.md for the night and
     <root>/inplay_scoreboard.md for every night so far.
  6. replay the in-game ENTRY rule over every recorded night
     (inplay_rule_sweep.py, walk-forward by night), NHL then NBA spreads:
     <root>/inplay_rule_sweep.md.
  7. Test C, late-game cells (pre-registered, findings_2026-10-20_in_game_trading.md section 11):
     inplay_late_cells.py over every recorded night -> <root>/inplay_late_cells.txt / .json.

It sends no order, writes nothing on the fleet, and reads only ODDS_API_KEY.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNNER = HERE.parent
# The primary dev checkout, which moves out of OneDrive (docs/ai_context/repo_out_of_onedrive_plan.md, F6). The
# first candidate holding a .git wins, so this file works on either side of the move; SYNDICATE_PRIMARY_TREE
# overrides. Not derived from __file__: the task runs a COPY in C:/tmp/inplay_runner.
REPO_CANDIDATES = (r"C:\Users\tempadmin\Coding\Syndicate", r"C:\Users\tempadmin\OneDrive\Coding\Syndicate",
                   # LAPTOP (2026-12-22): the read-only bare mirror the repo-mirror timer fetches hourly (no working tree).
                   os.path.expanduser("~/repo-mirror.git"))


def _is_repo(path: str) -> bool:
    """A checkout (`.git`) or a BARE mirror (`HEAD` + `objects`); `git show origin/main:<path>` works on both."""
    p = Path(path)
    return (p / ".git").exists() or ((p / "HEAD").is_file() and (p / "objects").is_dir())


def default_repo() -> str:
    override = os.environ.get("SYNDICATE_PRIMARY_TREE", "").strip()
    if override:
        return override
    for cand in REPO_CANDIDATES:
        if _is_repo(cand):
            return cand
    return REPO_CANDIDATES[0]


def default_root() -> str:
    """Windows: `C:/tmp` (the task's historical root). Linux (the laptop): `~/inplay`, or SYNDICATE_INPLAY_ROOT."""
    override = os.environ.get("SYNDICATE_INPLAY_ROOT", "").strip()
    if override:
        return override
    return "C:/tmp" if os.name == "nt" else os.path.expanduser("~/inplay")


def default_date() -> str:
    """The slate date in the operator's day: this machine's local date on Windows, America/Chicago elsewhere."""
    if os.name == "nt":
        return datetime.now().strftime("%Y-%m-%d")
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Chicago")).strftime("%Y-%m-%d")
    except Exception:  # noqa: BLE001
        return datetime.now().strftime("%Y-%m-%d")


REPO = default_repo()
RUNNER_FILES = ["scripts/inplay_recorder.py", "scripts/inplay_edge_report.py", "scripts/inplay_fair_score.py",
                "scripts/inplay_scoreboard.py", "scripts/inplay_nightly.py", "scripts/inplay_rule_sweep.py",
                "syndicate/features/shared/venue_fees.py", "syndicate/features/shared/inplay_entries_paper.py",
                "scripts/inplay_dip_study.py", "scripts/inplay_late_cells.py"]
ESPN = "https://site.api.espn.com/apis/site/v2/sports/{path}/scoreboard?dates={ymd}{q}"
ESPN_PATH = {"nba": ("basketball/nba", ""), "nhl": ("hockey/nhl", ""), "nfl": ("football/nfl", ""),
             "ncaaf": ("football/college-football", "&groups=80&limit=400")}
LEDGER = "/home/amyn/syndicate-prod/data/nba_source/data/live_gameline_ledger/live_gameline_ledger_{date}.jsonl"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def env_file(root: Path, repo: str) -> str:
    """The file holding ODDS_API_KEY for the recorder. Windows: the primary tree's .env. Laptop: SYNDICATE_INPLAY_ENV, else
    `<root>/.env` (mode 600, written once from local_production.env; never in git)."""
    override = os.environ.get("SYNDICATE_INPLAY_ENV", "").strip()
    if override:
        return override
    return str(Path(repo) / ".env") if os.name == "nt" else str(root / ".env")


def log(root: Path, msg: str):
    line = f"{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} {msg}"
    print(line, flush=True)
    with open(root / "inplay_nightly.log", "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def idle():
    if os.name == "nt":
        k32 = ctypes.windll.kernel32
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        k32.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        if not k32.SetPriorityClass(k32.GetCurrentProcess(), 0x40):
            raise SystemExit("could not set Idle priority")
    elif hasattr(os, "nice"):
        os.nice(19)


def sync(root: Path, repo: str):
    if RUNNER == Path(repo) or (RUNNER / ".git").exists():
        log(root, "SYNC skipped: running from a checkout, not the runner")
        return
    if not _is_repo(repo):
        # Without this, `git -C <missing>` exits 128 for every file and reads as "SYNC_KEEP (not on origin/main)".
        log(root, f"SYNC_FAILED repo not found: {repo} (pass --repo or set SYNDICATE_PRIMARY_TREE)")
        return
    (RUNNER / "syndicate").mkdir(parents=True, exist_ok=True)
    init = RUNNER / "syndicate" / "__init__.py"
    if not init.exists():
        init.write_bytes(b"")  # the real one installs app-only hooks; venue_fees needs none
    changed = []
    for rel in RUNNER_FILES:
        try:
            blob = subprocess.run(["git", "-C", repo, "show", f"origin/main:{rel}"], capture_output=True,
                                  timeout=60, creationflags=NO_WINDOW)
        except Exception as e:  # noqa: BLE001
            log(root, f"SYNC_FAILED {rel} {e!r}")
            continue
        if blob.returncode != 0 or not blob.stdout:
            log(root, f"SYNC_KEEP {rel} (not on origin/main)")
            continue
        dst = RUNNER / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists() or dst.read_bytes() != blob.stdout:
            dst.write_bytes(blob.stdout)
            changed.append(rel)
    sha = subprocess.run(["git", "-C", repo, "rev-parse", "--short", "origin/main"], capture_output=True, text=True,
                         creationflags=NO_WINDOW).stdout.strip()
    log(root, f"SYNC origin/main={sha} changed={changed}")


def slate(sports, ymd):
    """{sport: [(start_utc, state)]} for games not final/postponed."""
    out = {}
    for s in sports:
        path, q = ESPN_PATH[s]
        req = urllib.request.Request(ESPN.format(path=path, ymd=ymd, q=q), headers={"User-Agent": "syndicate-inplay-nightly/1"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.loads(r.read().decode("utf-8"))
        games = []
        for ev in d.get("events", []):
            typ = (((ev.get("competitions") or [{}])[0].get("status") or ev.get("status") or {}).get("type") or {})
            if typ.get("state") == "post" or typ.get("name") in ("STATUS_POSTPONED", "STATUS_CANCELED"):
                continue
            games.append((datetime.fromisoformat(ev["date"].replace("Z", "+00:00")), typ.get("state")))
        if games:
            out[s] = games
    return out


def run(root: Path, args, out_path: Path, timeout=None):
    with open(out_path, "w", encoding="utf-8") as fh:
        p = subprocess.run(args, stdout=fh, stderr=subprocess.STDOUT, timeout=timeout, creationflags=NO_WINDOW,
                           cwd=str(RUNNER))
    log(root, f"RAN {Path(args[1]).name if len(args) > 1 else args[0]} rc={p.returncode} -> {out_path.name}")
    return p.returncode


def _after_ledger(root: Path, py: str, out: Path, date: str, rec_sports=None) -> int:
    """Stage-2 scoring, sweeps and late cells over every recorded night (unchanged logic, shared by both ledger paths)."""
    run(root, [py, str(RUNNER / "scripts" / "inplay_edge_report.py"), "--dir", str(out), "--json-out", str(out / "edge_report.json")],
        out / "edge_report.txt", timeout=3600)
    run(root, [py, str(RUNNER / "scripts" / "inplay_fair_score.py"), "--dir", str(out)], out / "fair_score.txt", timeout=3600)
    run(root, [py, str(RUNNER / "scripts" / "inplay_scoreboard.py"), "--root", str(root), "--nights", date,
               "--out", str(out / "scoreboard.md")], out / "scoreboard.stdout", timeout=3600)
    run(root, [py, str(RUNNER / "scripts" / "inplay_scoreboard.py"), "--root", str(root),
               "--out", str(root / "inplay_scoreboard.md"), "--json-out", str(root / "inplay_scoreboard.json")],
        root / "inplay_scoreboard.stdout", timeout=3600)
    nights = sorted(str(p.parent) for p in root.glob("inplay_*/kalshi.jsonl"))
    parts = []
    for sport in ("nhl", "nba"):
        so = root / f"inplay_rule_sweep_{sport}.stdout"
        run(root, [py, str(RUNNER / "scripts" / "inplay_rule_sweep.py"), "--nights", *nights, "--sports", sport],
            so, timeout=3 * 3600)
        body = so.read_text(encoding="utf-8", errors="replace")
        parts.append(f"## {sport.upper()} spreads\n\n```\n{body}```\n")
    names = ", ".join(Path(n).name.replace("inplay_", "") for n in nights)
    (root / "inplay_rule_sweep.md").write_text(
        f"# In-game entry-rule sweep (walk-forward by night)\n\nNights: {len(nights)} ({names}). Written by the {date} run.\n\n"
        + "\n".join(parts), encoding="utf-8")
    if (RUNNER / "scripts" / "inplay_late_cells.py").exists():
        run(root, [py, str(RUNNER / "scripts" / "inplay_late_cells.py"), "--nights", *nights,
                   "--json-out", str(root / "inplay_late_cells.json")], root / "inplay_late_cells.txt", timeout=3 * 3600)
    log(root, f"DONE {date}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", help="slate date YYYY-MM-DD (default: today, local)")
    ap.add_argument("--sports", default="nba,nhl,nfl,ncaaf")
    ap.add_argument("--root", default=default_root())
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--regions", default="us,eu")  # user 2026-10-24 via coordinator 332cb014: "Yes, us,eu" (drop uk: 9 -> 6 credits/poll)
    ap.add_argument("--kalshi-rate", type=float, default=None,
                    help="pass through to the recorder (requests/s ceiling); the laptop copy runs low while the PC records too")
    ap.add_argument("--lead-minutes", type=float, default=30.0)
    ap.add_argument("--tail-minutes", type=float, default=30.0)
    ap.add_argument("--no-sync", action="store_true")
    ap.add_argument("--no-wait", action="store_true")
    ap.add_argument("--score-only", action="store_true", help="skip recording; rescore an existing night")
    a = ap.parse_args()
    idle()
    root = Path(a.root)
    root.mkdir(parents=True, exist_ok=True)
    date = a.date or default_date()
    out = root / f"inplay_{date}"
    py = sys.executable
    if not a.no_sync:
        sync(root, a.repo)
    sports = [s.strip() for s in a.sports.split(",") if s.strip()]
    if not a.score_only:
        try:
            games = slate(sports, date.replace("-", ""))
        except Exception as e:  # noqa: BLE001
            log(root, f"SLATE_READ_FAILED {e!r}; recording every sport")
            games = {s: [(datetime.now(timezone.utc), "pre")] for s in sports}
        if not games:
            log(root, f"NO_GAMES {date} sports={sports}")
            return 0
        starts = [g[0] for v in games.values() for g in v]
        first, last = min(starts), max(starts)
        rec_sports = sorted(games)
        log(root, f"SLATE {date} " + " ".join(f"{s}={len(v)}" for s, v in sorted(games.items()))
            + f" first={first:%H:%MZ} last={last:%H:%MZ}")
        begin = first - timedelta(minutes=a.lead_minutes)
        while not a.no_wait and datetime.now(timezone.utc) < begin:
            time.sleep(min(300.0, (begin - datetime.now(timezone.utc)).total_seconds() + 1))
        until = last + timedelta(hours=6)
        out.mkdir(parents=True, exist_ok=True)
        run(root, [py, str(RUNNER / "scripts" / "inplay_recorder.py"), "--date", date, "--sports", ",".join(rec_sports),
                   "--out", str(out), "--until", until.strftime("%Y-%m-%dT%H:%M:%SZ"), "--regions", a.regions,
                   "--stop-after-final-minutes", str(a.tail_minutes), "--env", env_file(root, a.repo),
                   *(["--kalshi-rate", str(a.kalshi_rate)] if a.kalshi_rate else [])],
            out / "recorder.stdout")
    else:
        rec_sports = sports
    if "nba" in rec_sports:
        (out / "nba_live_gameline").mkdir(parents=True, exist_ok=True)
        dst = ("/mnt/c/" + str(out / "nba_live_gameline").replace("\\", "/").split(":", 1)[1].lstrip("/") + "/") if os.name == "nt" else ""
        # 2026-12-22: production moved to the laptop; this PC's WSL copy is frozen at 08:38Z, so there is NO fallback to it:
        # a failed laptop copy leaves a loud gap (LEDGER_COPY_FAILED) that is filled later, never stale data recorded as real.
        local_ledger = Path(os.path.expanduser(os.environ.get("SYNDICATE_HOME", "~/syndicate-prod"))) / LEDGER.split("syndicate-prod/", 1)[1].format(date=date)
        if os.name != "nt":
            # ON THE LAPTOP (12-22): the ledger is a local file; copy it, loudly flag a miss.
            try:
                import shutil
                shutil.copy2(local_ledger, out / "nba_live_gameline" / local_ledger.name)
                rc, err = 0, ""
            except OSError as e:
                rc, err = 1, repr(e)
            if rc != 0:
                msg = f"LEDGER_COPY_FAILED rc={rc} {err[:200]} -- gap"
                log(root, msg)
                print(msg, flush=True)
            log(root, f"LEDGER_COPY rc={rc} {err[:200]}")
            return _after_ledger(root, py, out, date, rec_sports)
        key = os.path.expanduser(os.environ.get("SYNDICATE_FLEET_SSH_KEY", r"~\.ssh\syndicate_box_ed25519"))
        host = os.environ.get("SYNDICATE_FLEET_SSH_HOST", "mostgood@100.121.106.115")
        if os.path.exists(key):
            r = subprocess.run(["scp", "-q", "-o", "BatchMode=yes", "-o", "ConnectTimeout=30", "-i", key,
                                f"{host}:{LEDGER.format(date=date)}", str(out / "nba_live_gameline") + os.sep],
                               capture_output=True, text=True, timeout=300, creationflags=NO_WINDOW)
        else:
            r = subprocess.CompletedProcess([], 1, "", f"no ssh key at {key}")
        if r.returncode != 0:
            msg = f"LEDGER_COPY_FAILED rc={r.returncode} {r.stderr.strip()[:200]} -- gap; copy it from the laptop later"
            log(root, msg)
            print(msg, flush=True)
        log(root, f"LEDGER_COPY rc={r.returncode} {r.stderr.strip()[:200]}")
    return _after_ledger(root, py, out, date, rec_sports)


if __name__ == "__main__":
    sys.exit(main())
