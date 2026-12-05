"""Append every fleet code load to Rail Watch's loads.json, read from the fleet checkout's own reflog. Idempotent.

Why (coordinator 12-04 18:38Z dashboard audit): loads.json was appended BY HAND at each night's close
(loads_append_<mmdd>.py), so a daytime load (12-04 7:06 AM G3 green, 12:12 PM spread-green pull) did not show
on the rail tab until the close ran. The source here is the fleet itself: every `git merge --ff-only <sha>` in
~/Syndicate leaves a reflog line with its local time, so no load can be missed by a ledger header format.

Not seen here (no reflog line): a down/up or role restart with no ff. Those still come from the close script.
Rows a close script already wrote (same SHA in `how`) are skipped; a row written here can be enriched later by
hand (the change text is the commit subject). Called from railwatch/tick.py publish() every tick; ~1 s.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from zoneinfo import ZoneInfo

P = r"C:\SyndicateProd\railmon\dash\loads.json"
CT = ZoneInfo("America/Chicago")
NOWIN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FMT = "%gd|%H|%gs|%s"


def fleet_reflog(n=40):
    cmd = ["wsl", "--", "bash", "-lc",
           f"cd ~/Syndicate && git reflog --date=iso-strict -n {n} --format='{FMT}'"]
    p = subprocess.run(cmd, capture_output=True, timeout=60, creationflags=NOWIN, text=True,
                       encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    out = []
    for line in (p.stdout or "").splitlines():
        parts = line.split("|", 3)
        if len(parts) != 4 or "Fast-forward" not in parts[2]:
            continue
        stamp = parts[0].strip()
        if not stamp.startswith("HEAD@{"):
            continue
        when = dt.datetime.fromisoformat(stamp[6:-1])
        out.append((when.astimezone(dt.timezone.utc), parts[1].strip(), parts[3].strip()))
    return out


def main():
    rows = json.load(open(P, encoding="utf-8"))
    hows = " ".join(str(r.get("how") or "") for r in rows)
    latest = max((r.get("at") or "" for r in rows), default="")
    # Only loads after the oldest row of the last 3 days: older ones belong to the closes that already ran.
    floor = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    added = []
    for when, sha, subject in fleet_reflog():
        at = when.strftime("%Y-%m-%dT%H:%M:%SZ")
        if at < floor or sha[:9] in hows:
            continue
        local = when.astimezone(CT)
        bc = "yes" if "betting change yes" in subject.lower() else ("no" if "betting change no" in subject.lower() else "see deploys.md")
        added.append({"at": at, "time": local.strftime("%-I:%M %p") if os.name != "nt" else local.strftime("%#I:%M %p"),
                      "change": subject, "betting_change": bc,
                      "how": f"ff to {sha[:9]} (fleet reflog; reload/restart per deploys.md)", "auto": True})
    if not added:
        print("added 0 total", len(rows), "latest", latest)
        return
    rows.extend(added)
    rows.sort(key=lambda r: r.get("at") or "")
    tmp = P + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(json.dumps(rows, indent=1, ensure_ascii=False))
    os.replace(tmp, P)
    print("added", len(added), "total", len(rows), [a["at"] for a in added])


if __name__ == "__main__":
    sys.exit(main())
