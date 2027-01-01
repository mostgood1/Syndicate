"""Keep every version of the fleet's pregame projection files, so a later overwrite cannot take our own history with it.

OFF BY DEFAULT and manual (an installer adds the cron line). Reads the fleet's data folder READ-ONLY over the ``syndicate-ro`` login (find / stat / cat only),
writes only under ``--out-dir`` (default ``~/projection_snapshots``). Nothing on the live side changes, nothing is restarted.

For each watched file family (see WATCH) it lists the files modified in the last ``--since-minutes``, skips any whose (size, modified time) is unchanged
since the last copy, and stores each NEW version gzip-compressed as

    <out-dir>/<family>/<YYYY-MM-DD of the copy>/<file name>.<modified time UTC>.gz

plus one line per copy in ``<out-dir>/index.jsonl``: family, path, size, modified (the file's own time), seen_at (when we saw it), stored, sha256 of the
uncompressed bytes. ``seen_at`` is our clock, so a version is never treated as older than when we saw it. Disk cap: ``--cap-gb`` (default 4); past it the
OLDEST day folders are deleted first, never today's, and the index keeps a "pruned" line. Every run ends with one summary line (files copied, bytes, folder size).

    ~/venv/bin/python scripts/snapshot_projections.py --since-minutes 1500          # first run: the last day
    ~/venv/bin/python scripts/snapshot_projections.py --since-minutes 90 --cron     # every 30 minutes
    --dry prints what would be copied and changes nothing.

Live re-sim numbers are not copied here: the app already keeps ``live_resim_history`` (NBA) and the women's live ledger as dated, appended files, which are not
overwritten. ``--families`` limits a run to some families.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = "/home/mostgood/syndicate-prod/data"
# family -> (directory under ROOT, find depth, regex on the FILE NAME)
WATCH = {
    "nfl": ("nfl_source", 2, r"^(smartsim2_projections_.*\.csv|nfl_prop_projections_.*\.json|smartsim2_segment_distributions_.*\.json)$"),
    "ncaaf": ("ncaaf_source/data", 1, r"^(smartsim2_projections_.*\.csv|ncaaf_prop_projections_.*\.json|smartsim2_segment_distributions_.*\.json)$"),
    "nba": ("nba_source/data/processed", 1, r"^(smart_sim_.*\.json|props_predictions_.*\.csv|props_edges_.*\.csv|props_recommendations.*\.(csv|json)|predictions_.*\.csv)$"),
    "nhl": ("nhl_source/data/processed", 1, r"^(predictions_.*\.csv|recommendations_sim_.*\.csv|props_recommendations.*\.csv|smart_sim_.*\.json|starting_goalies_.*\.csv|lineup_exclusions_.*\.json)$"),
    "ncaab": ("ncaab_source/data/pregame_sim", 1, r"^pregame_sim_.*\.json$"),
    "wncaab": ("wncaab_source/data/pregame_sim", 1, r"^pregame_sim_.*\.json$"),
    "soccer": ("soccer_source", 4, r"^(recommendations_.*\.json|game_markets_.*\.json|\d{4}-\d{2}-\d{2}\.csv)$"),
}
MAX_FILE_BYTES = 40_000_000
SSH_RO = "syndicate-ro"


def ro(cmd: str, binary: bool = False):
    r = subprocess.run(["ssh", SSH_RO, cmd], capture_output=True, timeout=300)
    if r.returncode != 0:
        return None
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")


def list_family(family: str, since_min: int) -> list:
    sub, depth, rx = WATCH[family]
    out = ro(f"find {ROOT}/{sub} -maxdepth {depth} -type f -mmin -{since_min}")
    if not out:
        return []
    pat = re.compile(rx)
    paths = [p for p in out.splitlines() if pat.match(os.path.basename(p))]
    res = []
    for i in range(0, len(paths), 40):
        chunk = paths[i:i + 40]
        # the login refuses some punctuation, so stat prints size, epoch and name with no separator; the epoch is always 10 digits
        st = ro("stat -c %s%Y%n " + " ".join(chunk))
        for line in (st or "").splitlines():
            m = re.match(r"^(\d+?)(\d{10})(/.+)$", line)
            if m:
                res.append((m.group(3), int(m.group(1)), int(m.group(2))))
    return res


def folder_bytes(p: Path) -> int:
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def prune(out_dir: Path, cap_bytes: int, today: str) -> list:
    removed = []
    days = sorted({d for fam in out_dir.iterdir() if fam.is_dir() for d in [x.name for x in fam.iterdir() if x.is_dir()]})
    for day in days:
        if folder_bytes(out_dir) <= cap_bytes or day >= today:
            break
        for fam in [f for f in out_dir.iterdir() if f.is_dir()]:
            d = fam / day
            if d.is_dir():
                shutil.rmtree(d)
        removed.append(day)
    return removed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out-dir", type=Path, default=Path.home() / "projection_snapshots")
    ap.add_argument("--since-minutes", type=int, default=90)
    ap.add_argument("--families", default=",".join(WATCH))
    ap.add_argument("--cap-gb", type=float, default=4.0)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--cron", action="store_true", help="quiet: print only the summary line")
    a = ap.parse_args()
    out = a.out_dir
    out.mkdir(parents=True, exist_ok=True)
    state_p = out / "state.json"
    state = json.loads(state_p.read_text()) if state_p.exists() else {}
    now = datetime.now(timezone.utc)
    copied = nbytes = 0
    for fam in [f for f in a.families.split(",") if f in WATCH]:
        files = list_family(fam, a.since_minutes)
        for path, size, mtime in files:
            key = f"{fam}|{path}"
            if state.get(key) == [size, mtime] or size > MAX_FILE_BYTES or size == 0:
                continue
            stamp = datetime.fromtimestamp(mtime, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            dest_dir = out / fam / now.strftime("%Y-%m-%d")
            dest = dest_dir / f"{os.path.basename(path)}.{stamp}.gz"
            if a.dry:
                print(f"[dry] {fam} {path} {size} B modified {stamp}")
                continue
            raw = ro(f"cat {path}", binary=True)
            if raw is None or len(raw) != size:   # the file changed while we read it: the next run takes it
                continue
            dest_dir.mkdir(parents=True, exist_ok=True)
            with gzip.open(dest, "wb", compresslevel=9) as fh:
                fh.write(raw)
            with open(out / "index.jsonl", "a") as ix:
                ix.write(json.dumps({"family": fam, "path": path.replace(ROOT + "/", ""), "size": size, "modified": stamp, "seen_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                     "stored": str(dest.relative_to(out)), "sha256": hashlib.sha256(raw).hexdigest()}) + "\n")
            state[key] = [size, mtime]
            copied += 1
            nbytes += dest.stat().st_size
    if not a.dry:
        state_p.write_text(json.dumps(state))
        pruned = prune(out, int(a.cap_gb * 1e9), now.strftime("%Y-%m-%d"))
        if pruned:
            with open(out / "index.jsonl", "a") as ix:
                ix.write(json.dumps({"pruned_days": pruned, "at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}) + "\n")
    print(f"{now.strftime('%Y-%m-%dT%H:%M:%SZ')} snapshot_projections copied {copied} files, {nbytes} bytes gz; folder {folder_bytes(out)} bytes", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
