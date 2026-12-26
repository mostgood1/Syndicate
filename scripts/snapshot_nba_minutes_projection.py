#!/usr/bin/env python3
"""Record-only copier: stamp the NBA per-player projected minutes (``min_mean``) with the time we first saw them.

The live NBA sim writes ``smart_sim_<date>_<away>_<home>.json`` (rewritten through the day, so earlier versions are
lost) and ``cards_sim_detail_<date>.json`` (once a day). This reads those files through the read-only login
(``ssh <host> "stat|cat <path>"``), and appends one row per player each time that player's ``min_mean`` changes, with
``first_seen_at`` and the file's own modified time. It never writes to the live app and calls no other service.

Output: ``<out>/nba_minutes_projection_<UTC date>.csv`` and ``poll_log.csv``; state in ``<out>/_state.json``.
Off unless run. ``--dry-run`` prints what it would write. Run every 30 minutes from cron.
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

DEFAULT_HOST = "syndicate-ro"
DEFAULT_DIR = "/home/mostgood/syndicate-prod/data/nba_source/data/processed"
COLUMNS = ["first_seen_at", "file", "file_mtime", "game_date", "away", "home", "side", "player_id", "player_name",
           "min_mean"]


def ssh_runner(host: str) -> Callable[[str], str]:
    def run(cmd: str) -> str:
        out = subprocess.run(["ssh", host, cmd], capture_output=True, text=True, timeout=120, check=True)
        return out.stdout
    return run


def wanted_files(listing: Iterable[str], dates: List[str]) -> List[str]:
    names = []
    for raw in listing:
        n = raw.strip()
        for d in dates:
            if n == f"cards_sim_detail_{d}.json" or (n.startswith(f"smart_sim_{d}_") and n.endswith(".json")):
                names.append(n)
    return sorted(set(names))


def _players(node, game: dict, out: list, side: str = "") -> None:
    if isinstance(node, dict):
        if "min_mean" in node and node.get("player_name"):
            out.append((game, node, side))
            return
        for k, v in node.items():
            _players(v, game, out, k if k in ("home", "away") else side)
    elif isinstance(node, list):
        for v in node:
            _players(v, game, out, side)


def extract(doc: dict) -> List[dict]:
    """Rows (side, game_date, away, home, player) from either file kind."""
    found: list = []
    if "games" in doc:
        for g in doc.get("games") or []:
            _players(g.get("sim"), {"away": g.get("away_tri"), "home": g.get("home_tri"), "date": doc.get("date")}, found)
    else:
        _players(doc.get("players"), {"away": doc.get("away"), "home": doc.get("home"), "date": doc.get("date")}, found)
    rows = []
    for g, p, side in found:
        rows.append({"side": side, "game_date": g["date"], "away": g["away"], "home": g["home"], "player_id": p.get("player_id"),
                     "player_name": p["player_name"], "min_mean": round(float(p["min_mean"]), 3)})
    return rows


def run_once(run: Callable[[str], str], now: datetime, out_dir: Path, remote_dir: str, dry_run: bool = False) -> Dict:
    dates = [(now + timedelta(days=d)).strftime("%Y-%m-%d") for d in (-1, 0, 1)]
    files = wanted_files(run(f"ls {remote_dir}").splitlines(), dates)
    state_path = out_dir / "_state.json"
    state: Dict[str, float] = json.loads(state_path.read_text()) if state_path.exists() else {}
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    new_rows: List[dict] = []
    seen_files = 0
    for name in files:
        path = f"{remote_dir}/{name}"
        mtime_s = run(f"stat -c %Y {path}").strip()
        if state.get(f"mtime|{name}") == mtime_s:
            continue
        seen_files += 1
        doc = json.loads(run(f"cat {path}"))
        mtime = datetime.fromtimestamp(int(mtime_s), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for r in extract(doc):
            key = f"{name}|{r['player_name']}|{r['home']}"
            if state.get(key) == r["min_mean"]:
                continue
            state[key] = r["min_mean"]
            new_rows.append({"first_seen_at": stamp, "file": name, "file_mtime": mtime, **r})
        state[f"mtime|{name}"] = mtime_s
    if not dry_run:
        out_dir.mkdir(parents=True, exist_ok=True)
        if new_rows:
            p = out_dir / f"nba_minutes_projection_{now.strftime('%Y-%m-%d')}.csv"
            fresh = not p.exists()
            with p.open("a", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
                if fresh:
                    w.writeheader()
                w.writerows(new_rows)
        state_path.write_text(json.dumps(state))
        lp = out_dir / "poll_log.csv"
        fresh = not lp.exists()
        with lp.open("a", newline="") as fh:
            w = csv.writer(fh)
            if fresh:
                w.writerow(["at", "files_listed", "files_changed", "rows_written"])
            w.writerow([stamp, len(files), seen_files, len(new_rows)])
    return {"files": len(files), "changed": seen_files, "rows": len(new_rows)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--remote-dir", default=DEFAULT_DIR)
    ap.add_argument("--now", default=None)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now.replace("Z", "+00:00")) if a.now else datetime.now(timezone.utc)
    print(json.dumps(run_once(ssh_runner(a.host), now, Path(a.out_dir), a.remote_dir, a.dry_run)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
