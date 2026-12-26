"""Keep the NBA forward-test inputs current on this laptop, with NO odds credits and no new fleet job. Plain script; run it by hand or from cron.

  python scripts/nba_forward_inputs_refresh.py [--since 2026-12-24] [--dry-run]

1. Quotes: copies the fleet's per-book quote log for each NBA day >= --since to ~/ledgers/nba_q/q_<date>.jsonl.gz, one file at a time, only when the remote
   file has not been written for 3 hours (so a day is copied once, complete). Read-only over `ssh syndicate-ro`; the remote command is a plain `cat`.
2. Play-by-play: for each of those days, the final games' ESPN play timelines (free public endpoint, same record shape as scripts/nba_line_form_study.py:
   {"t","per","left","h","a","txt"}) into ~/ledgers/nba_espn/<espn game id>.json.
Skips whatever is already there, so re-running is cheap. Prints one line per thing it did.
"""
from __future__ import annotations

import argparse
import gzip
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
REMOTE = "/home/mostgood/syndicate-prod/data/nba_source/tracking/book_quotes"
QDIR = HOME / "ledgers" / "nba_q"
ECACHE = HOME / "ledgers" / "nba_espn"
WAIT = 3 * 3600


def ssh(cmd: str, binary: bool = False):
    p = subprocess.run(["ssh", "syndicate-ro", cmd], capture_output=True, timeout=900)
    if p.returncode != 0:
        raise RuntimeError(f"ssh failed: {p.stderr.decode()[:200]}")
    return p.stdout if binary else p.stdout.decode()


def remote_days(since: str):
    out = ssh(f"ls -l --time-style=+%s {REMOTE}")
    days = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 7:
            continue
        name = parts[-1]
        if not (name.endswith(".jsonl") or name.endswith(".jsonl.gz")) or name.startswith("."):
            continue
        day = name[:10]
        if day >= since:
            days[day] = (name, int(parts[5]))
    return days


def get(u: str):
    for i in range(3):
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "syndicate-forward-test"}), timeout=25))
        except Exception:  # noqa: BLE001
            time.sleep(2 + i * 3)
    return None


def timeline(eid: str):
    s = get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eid}")
    if not s or not s.get("plays"):
        return None
    out = []
    for p in s["plays"]:
        if not p.get("wallclock"):
            continue
        txt = str((p.get("clock") or {}).get("displayValue", ""))
        try:
            if ":" in txt:
                m, sec = txt.split(":")[:2]
                left = int(m) * 60 + float(sec)
            else:
                left = float(txt)
        except Exception:  # noqa: BLE001
            left = 0.0
        out.append({"t": datetime.fromisoformat(p["wallclock"].replace("Z", "+00:00")).timestamp(), "per": int((p.get("period") or {}).get("number") or 0), "left": left,
                    "h": int(p.get("homeScore") or 0), "a": int(p.get("awayScore") or 0), "txt": str(p.get("text", ""))[:60]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", default="2026-12-24")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    QDIR.mkdir(parents=True, exist_ok=True)
    ECACHE.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for day, (name, mtime) in sorted(remote_days(a.since).items()):
        dest = QDIR / f"q_{day}.jsonl.gz"
        if dest.exists():
            print(f"quotes {day}: already have it")
        elif now - mtime < WAIT:
            print(f"quotes {day}: remote file written {int((now - mtime) / 60)} min ago, waiting until it has been quiet 3 h")
        elif a.dry_run:
            print(f"quotes {day}: would copy {name}")
        else:
            raw = ssh(f"cat {REMOTE}/{name}", binary=True)
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(raw if name.endswith(".gz") else gzip.compress(raw))
            tmp.replace(dest)
            print(f"quotes {day}: copied {name} ({len(raw) / 1e6:.0f} MB)")
        # play-by-play for the games of that calendar day and the next UTC day (late tips cross midnight)
        ymd = day.replace("-", "")
        sb = get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={ymd}")
        for e in (sb or {}).get("events", []):
            f = ECACHE / f"{e['id']}.json"
            if f.exists() or e["status"]["type"]["state"] != "post":
                continue
            if a.dry_run:
                print(f"timeline {e['id']} {e['shortName']}: would fetch")
                continue
            tl = timeline(e["id"])
            if tl:
                f.write_text(json.dumps(tl))
                print(f"timeline {e['id']} {e['shortName']}: {len(tl)} plays")
            time.sleep(0.4)


if __name__ == "__main__":
    sys.exit(main())
