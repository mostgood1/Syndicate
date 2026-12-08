"""Rail Watch NIGHTLY CLOSE, automated (2026-12-07).

The close used to be a Claude session cron (b0d262f9). Session crons die with their session, and the last close
graded 12-03; 12-04..12-06 went ungraded. This is the scripted part of the close, run by the Windows task
SyndicateRailClose (daily 2:40 AM CT) or by hand:

    py -3 close_auto.py                 -> closes yesterday (CT)
    py -3 close_auto.py 2026-12-04 ...  -> closes those days (backfill)

Per day D:
  1. fetch D's finals by date (game-chips?date=D) -> final_<D>\\chips.json
  2. grade_day.py --pop-start <D>T16:00 -> grade_<D>_out.json
  3. dash\\perf_build.py (picks up every grade_*_out.json) and a render-only Rail Watch tick
Read-only against the fleet. Writes only under C:\\SyndicateProd\\railmon. Logs to close_auto.log.
The findings summary / ledger checkpoint stays a Claude step (it needs judgement and git).
"""
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.request
from zoneinfo import ZoneInfo

R = r"C:\SyndicateProd\railmon"
PY = sys.executable
CT = ZoneInfo("America/Chicago")
SPORTS = "mlb,nba,wnba,nhl,nfl,ncaaf,ncaab,wncaab,soccer"
LOG = os.path.join(R, "close_auto.log")


def log(msg):
    line = f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%dT%H:%M:%SZ} {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as fh:
        fh.write(line + "\n")


def run(args, timeout, cwd=R):
    p = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def close_day(day):
    fdir = os.path.join(R, f"final_{day}")
    os.makedirs(fdir, exist_ok=True)
    chips = os.path.join(fdir, "chips.json")
    url = f"http://127.0.0.1:10000/api/board/game-chips?sports={SPORTS}&date={day}"
    raw = urllib.request.urlopen(url, timeout=120).read()
    doc = json.loads(raw)
    with open(chips, "wb") as fh:
        fh.write(raw)
    states = {}
    for c in doc.get("chips") or []:
        states[c.get("state")] = states.get(c.get("state"), 0) + 1
    log(f"{day} finals fetched: {len(doc.get('chips') or [])} chips {states}")
    out = os.path.join(R, f"grade_{day}_out.json")
    rc, so, se = run([PY, os.path.join(R, "grade_day.py"), chips, "--day", day, "--pop-start", f"{day}T16:00",
                      "--json", out], 900)
    with open(os.path.join(R, f"grade_{day}_stdout.txt"), "w", encoding="utf-8") as fh:
        fh.write(so + ("\n--- stderr ---\n" + se if se else ""))
    if rc != 0 or not os.path.exists(out) or os.path.getsize(out) == 0:
        log(f"{day} grade FAILED rc={rc} {se.strip()[-300:]}")
        return False
    g = json.load(open(out, encoding="utf-8"))
    log(f"{day} graded: unique_flags={g.get('unique_flags')} graded={g.get('graded')} skipped={g.get('skipped')}")
    return True


def main(days):
    ok = all([close_day(d) for d in days])
    rc, so, se = run([PY, os.path.join(R, "dash", "perf_build.py")], 600, cwd=os.path.join(R, "dash"))
    log(f"perf_build rc={rc} {se.strip()[-200:]}")
    rc2, so2, se2 = run([PY, os.path.join(R, "railwatch", "tick.py"), "--render-only"], 600,
                        cwd=os.path.join(R, "railwatch"))
    log(f"render-only tick rc={rc2} {se2.strip()[-200:]}")
    # nightly watch on the NCAAB live totals green cell (coordinator 12-07): first sightings graded on finals
    rc3, so3, se3 = run([PY, os.path.join(R, "evcheck", "green_cell.py")], 600, cwd=os.path.join(R, "evcheck"))
    for line in so3.splitlines():
        if line.startswith("full "):
            log("green_cell " + line)
    return 0 if ok and rc == 0 and rc2 == 0 else 1


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        args = [(dt.datetime.now(CT).date() - dt.timedelta(days=1)).isoformat()]
    sys.exit(main(args))
