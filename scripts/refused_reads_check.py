"""Alert when a scheduled job's read of web over loopback is refused (lane `cheat-sheets`, 2026-12-31).

    python3 scripts/refused_reads_check.py                 # read the last hour of web.log, queue ONE alert email if any
    python3 scripts/refused_reads_check.py --dry-run       # print what it would send

WHY. With the whole-site sign-in on, web answers 401/403 to a script with no session. From 2026-12-30 16:10Z the cheat-sheet
builder, the 15-minute picks job, the 5-minute rail probe and three grading reads were refused, and nothing said so: the
Cheat Sheets page was blank on 12-31 with no message. A refused scheduled read now rings.

WHAT COUNTS. A web.log access line from 127.0.0.1 with status 401 or 403 and a script user agent (Python-urllib, curl,
python-requests, node/undici) -- never a browser (a person mistyping a password is not this). Grouped by method, path and
caller. `--min` refusals in `--minutes` raise the alert (default 3 in 60).

DELIVERY. One `alert` email through `scripts/alert_mailer.py`'s outbox and rate limit. It is queued again only when the set of
refused (path, caller) pairs CHANGES or `--repeat-hours` (default 6) have passed, so a standing failure does not flood.
Read-only on web.log; writes only the mailer's outbox and its own small state file under `<home>/run/`.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path

import os

# A copy run from outside the checkout (the scheduled task) points at the checkout with SYNDICATE_REPO_ROOT.
ROOT = Path(os.environ.get("SYNDICATE_REPO_ROOT") or Path(__file__).resolve().parents[1])
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LINE = re.compile(r'^(?P<ts>\d{4}-\d\d-\d\dT[\d:.]+Z) (?P<ip>\S+) \S+ \S+ \[[^\]]*\] "(?P<method>[A-Z]+) (?P<path>\S+)[^"]*" '
                  r'(?P<status>\d{3}) \S+ "[^"]*" "(?P<ua>[^"]*)"')
SCRIPT_UA = ("Python-urllib", "curl/", "python-requests", "node", "undici", "Python/")
TAIL_BYTES = 40 * 1024 * 1024


def read_tail(path: Path, nbytes: int = TAIL_BYTES) -> list[str]:
    with path.open("rb") as fh:
        fh.seek(0, 2)
        size = fh.tell()
        fh.seek(max(0, size - nbytes))
        data = fh.read().decode("utf-8", errors="replace")
    lines = data.splitlines()
    return lines[1:] if size > nbytes else lines


def refused(lines: list[str], now: dt.datetime, minutes: int) -> Counter:
    since = now - dt.timedelta(minutes=minutes)
    out: Counter = Counter()
    for line in lines:
        m = LINE.match(line)
        if not m or m["status"] not in {"401", "403"} or m["ip"] not in {"127.0.0.1", "::1"}:
            continue
        if not m["ua"].startswith(SCRIPT_UA):
            continue
        try:
            when = dt.datetime.strptime(m["ts"][:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=dt.timezone.utc)
        except ValueError:
            continue
        if when < since:
            continue
        out[(m["method"], m["path"].split("?", 1)[0], m["ua"].split(" ")[0][:24])] += 1
    return out


def compose(counts: Counter, minutes: int) -> tuple[str, str]:
    total = sum(counts.values())
    subject = f"Syndicate: {total} scheduled read(s) refused by web in the last {minutes} min"
    lines = ["A job on this machine read web over 127.0.0.1 and was refused (401/403). Pages or grading it feeds may be stale or empty.",
             ""]
    for (method, path, ua), n in counts.most_common(15):
        lines.append(f"  {n:4d}  {method} {path}  ({ua})")
    lines += ["", "Usual cause: the site sign-in is on and the caller sends no X-Admin-Token. The shared opener",
              "(syndicate/features/shared/http_compression.py) adds it for loopback calls; a caller outside it (curl, node, a",
              "Windows-side script) must send the header itself. Owner: cheat sheets / fleet ops."]
    return subject, "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--log", help="web.log (default: <home>/logs/web.log)")
    ap.add_argument("--home")
    ap.add_argument("--minutes", type=int, default=60)
    ap.add_argument("--min", type=int, default=3)
    ap.add_argument("--repeat-hours", type=float, default=6.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    from scripts import local_production as lp

    home = Path(args.home).expanduser().resolve() if args.home else lp.default_home()
    log = Path(args.log) if args.log else home / "logs" / "web.log"
    now = dt.datetime.now(dt.timezone.utc)
    try:
        counts = refused(read_tail(log), now, args.minutes)
    except OSError as exc:
        print(f"REFUSED_READS no reading: {type(exc).__name__}: {exc}")
        return 2
    total = sum(counts.values())
    print(f"REFUSED_READS window={args.minutes}min refused={total} pairs={len(counts)}")
    for (method, path, ua), n in counts.most_common(10):
        print(f"  {n:4d}  {method} {path}  ({ua})")
    if total < args.min:
        return 0
    subject, body = compose(counts, args.minutes)
    key = sorted(f"{m} {p} {u}" for (m, p, u) in counts)
    state_path = home / "run" / "refused_reads_state.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    last = state.get("sent_at")
    due = state.get("key") != key or not last or (now - dt.datetime.fromisoformat(last)).total_seconds() > args.repeat_hours * 3600
    if not due:
        print("ALERT already sent for this set; not repeating yet")
        return 1
    if args.dry_run:
        print(f"SUBJECT {subject}\n{body}")
        return 1
    from scripts import alert_mailer as mailer

    summary = mailer.deliver(lp.Settings(home=home), [{"kind": "alert", "subject": subject, "body": body}], now)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps({"key": key, "sent_at": now.isoformat()}), encoding="utf-8")
    print(f"ALERT queued enabled={summary.get('enabled')} sent={len(summary.get('sent') or [])} failed={len(summary.get('failed') or [])}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
