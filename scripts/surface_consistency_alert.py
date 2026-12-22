"""Email the daily surface-consistency reading when it is not clean (lane surface-consistency-oversight, 2026-12-14).

Run from WSL by `surface_consistency_daily.ps1 -Alert`, after the check, when its RC is not 0:

    python3 scripts/surface_consistency_alert.py --rc 1 --root /mnt/c/SyndicateProd/surface_consistency

It replaces the Claude scheduled task that used to read the result and report it (the credit-cut table, user yes
2026-12-14 17:06Z). It reads `latest.txt` / `latest.json` / `history.jsonl` under --root and queues ONE `alert` email
through `scripts/alert_mailer.py` (its outbox, rate limit and config; the mailer never prints the password).

  rc 1        -> one line per OVER check (bad X of N), up to 3 examples each (200 chars), and whether it was OK last run.
  rc 2        -> the surfaces whose fetch failed; "incomplete two runs in a row" when the previous run was also rc 2.
  TIMEOUT/rc3 -> "no reading" and the tail of latest.txt.
  rc 0        -> nothing is sent (exit 0).

Read-only on the fleet. Writes only the mailer's own outbox and log. `--dry-run` prints the email instead of queueing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

OWNER = "Not diagnosed. Owner: lane surface-consistency-oversight (area surfaces)."


def _read_json(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {}
    except (OSError, ValueError):
        return {}


def _history(path: Path) -> list[dict]:
    rows: list[dict] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return rows


def _examples(latest: dict, name: str) -> list[str]:
    checks = latest.get("checks") if isinstance(latest.get("checks"), dict) else {}
    check = checks.get(name) if isinstance(checks.get(name), dict) else {}
    out = []
    for example in (check.get("examples") or [])[:3]:
        text = example if isinstance(example, str) else json.dumps(example, sort_keys=True, default=str)
        out.append(text[:200])
    return out


def default_root(*, windows: bool | None = None, wsl_mount: bool | None = None) -> str:
    """The PC ran this from WSL against the Windows root; the laptop (2026-12-22) keeps it under the home directory."""
    windows = os.name == "nt" if windows is None else windows
    wsl_mount = Path("/mnt/c").exists() if wsl_mount is None else wsl_mount
    return "/mnt/c/SyndicateProd/surface_consistency" if windows or wsl_mount else str(Path.home() / "surface_consistency")


def compose(rc: str, root: Path) -> tuple[str, str] | None:
    """(subject, body) for a non-clean run, or None for rc 0."""
    if rc == "0":
        return None
    latest = _read_json(root / "latest.json")
    history = _history(root / "history.jsonl")
    today = history[-1] if history else {}
    previous = history[-2] if len(history) >= 2 else {}
    day = latest.get("date") or today.get("date") or "today"
    lines: list[str] = []
    if rc == "1":
        checks = today.get("checks") if isinstance(today.get("checks"), dict) else {}
        over = [(name, c) for name, c in checks.items() if isinstance(c, dict) and c.get("verdict") == "OVER"]
        subject = f"Syndicate surfaces {day}: {len(over)} of {len(checks)} checks OVER"
        prev_checks = previous.get("checks") if isinstance(previous.get("checks"), dict) else {}
        for name, check in over:
            lines.append(f"{name}: bad {check.get('bad')} of {check.get('n')}")
            lines.extend(f"  e.g. {text}" for text in _examples(latest, name))
            before = prev_checks.get(name) if isinstance(prev_checks.get(name), dict) else {}
            lines.append(f"  previous run ({previous.get('date') or 'none'}): {before.get('verdict') or 'not read'}")
        lines.append(OWNER)
    elif rc == "2":
        errors = today.get("fetch_errors") if isinstance(today.get("fetch_errors"), dict) else {}
        subject = f"Syndicate surfaces {day}: reading INCOMPLETE ({len(errors)} fetch failed)"
        lines.extend(f"{name}: {str(err)[:200]}" for name, err in errors.items())
        lines.append("The reading is incomplete, not a pass.")
        if str(previous.get("rc")) == "2":
            lines.append("Incomplete two runs in a row.")
        lines.append(OWNER)
    else:
        subject = f"Syndicate surfaces {day}: NO READING (rc {rc})"
        try:
            tail = (root / "latest.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
        except OSError:
            tail = ["(latest.txt unreadable)"]
        lines.append("The daily surface check produced no reading. Last output lines:")
        lines.extend(f"  {line[:200]}" for line in tail)
        lines.append(OWNER)
    return subject, "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rc", required=True, help="the check's exit code, or TIMEOUT")
    parser.add_argument("--root", default=default_root())
    parser.add_argument("--home", help="local production home (default: as local_production.py)")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    message = compose(str(args.rc).strip(), Path(args.root))
    if message is None:
        print("ALERT none (rc 0)")
        return 0
    subject, body = message
    if args.dry_run:
        print(f"SUBJECT {subject}\n{body}")
        return 0
    from scripts import alert_mailer as mailer
    from scripts import local_production as lp

    home = Path(args.home).expanduser().resolve() if args.home else lp.default_home()
    summary = mailer.deliver(lp.Settings(home=home), [{"kind": "alert", "subject": subject, "body": body}],
                             dt.datetime.now(dt.timezone.utc))
    print(f"ALERT queued enabled={summary.get('enabled')} sent={len(summary.get('sent') or [])} "
          f"failed={len(summary.get('failed') or [])}")
    return 0 if not summary.get("failed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
