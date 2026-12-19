"""Zero-AI dashboard sweep (lane dashboard-audit, 2026-12-19). Read-only.

Runs scripts/dashboard_aged_scan.py, keeps only the lines that need an owner (Needs attention,
OVERDUE, stale feeds, down-since gates, watchdog warn/fail, missing pages, open Portfolio
findings), and writes C:\\SyndicateProd\\dashboard_audit\\latest.json + latest.txt. The Owner
Watch ledger panel shows that file, so no Claude session is needed for a routine sweep.
Schedule: Windows task SyndicateDashboardSweep, every 3 h, Idle priority. Betting change: no.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path(r"C:\SyndicateProd\dashboard_audit")
KEEP = re.compile(r"Needs attention|OVERDUE|STALE FEED|\(stale: clock|^down · since|(warn|fail) since|MISSING|"
                  r"\d+ d old|no ledger row|first .* owner .* \| ")
SKIP = re.compile(r"^Needs attention \(0\)|^mlbbasketball")


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([sys.executable, "-X", "utf8", str(HERE / "dashboard_aged_scan.py")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    sections: dict[str, list[str]] = {}
    cur = "misc"
    for raw in proc.stdout.splitlines():
        line = raw.strip()
        if raw.startswith("== "):
            cur = raw[3:].strip()
            continue
        if line.startswith("!!"):
            sections.setdefault("pages", []).append(line[2:].strip())
        elif line and KEEP.search(line) and not SKIP.search(line):
            if "Needs attention (" in line:
                line = line[line.index("Needs attention ("):]
            sections.setdefault(cur, [])
            if line not in sections[cur]:
                sections[cur].append(line[:240])
    now = dt.datetime.now(dt.timezone.utc)
    doc = {"at": now.isoformat(timespec="seconds"), "rc": proc.returncode,
           "error": proc.stderr.strip().splitlines()[-1][:200] if proc.returncode else "",
           "count": sum(len(v) for v in sections.values()), "sections": sections}
    (OUT / "latest.json").write_text(json.dumps(doc, indent=1), encoding="utf-8")
    txt = [f"dashboard sweep {doc['at']} items {doc['count']} rc {doc['rc']}"]
    for k, v in sections.items():
        txt.append(f"== {k} ({len(v)})")
        txt += [f"  {x}" for x in v]
    (OUT / "latest.txt").write_text("\n".join(txt) + "\n", encoding="utf-8")
    print("\n".join(txt))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
