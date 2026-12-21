"""Plain-script board build watcher: alert when a board build takes longer than a threshold.

    python scripts/board_build_watch.py [--max-s 600] [--lookback-h 6] [--email]

Replaces the AI watcher that died 2026-12-15. Reads refresh-worker's log through the WSL share
(`\\\\wsl.localhost\\...`; no wsl.exe call, so the WSAETIMEDOUT flake cannot hit it), parses
`BOARD_BUILD_TIMING wall_s=<n> ... ok=<bool>` lines from the last N hours, and alerts when any build is slower than
--max-s or ended ok=False. Exit 0 = healthy, 1 = breach, 2 = log unreadable or no build in the window (unknown is not
healthy). Emails only when the newest breaching build is new since the last alert (state file), so an hourly task does not
repeat itself. Read-only apart from that state file.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))

if os.name == "nt":
    LOG = Path(r"\\wsl.localhost\Ubuntu-24.04\home\amyn\syndicate-prod\logs\refresh-worker.log")
    STATE = Path(r"C:\SyndicateProd\ops_status\board_build_watch_state.json")
else:  # the laptop: local paths (2026-12-21 laptop move)
    LOG = Path.home() / "syndicate-prod" / "logs" / "refresh-worker.log"
    STATE = Path.home() / "syndicate-prod" / "run" / "board_build_watch_state.json"
_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}T[\d:.]+Z)\s.*BOARD_BUILD_TIMING wall_s=([\d.]+).*?ok=(True|False)")


def parse(lines: list[str], now: dt.datetime, lookback_h: float) -> list[dict]:
    out = []
    for line in lines:
        m = _LINE.match(line)
        if not m:
            continue
        at = dt.datetime.fromisoformat(m.group(1).replace("Z", "+00:00"))
        if (now - at).total_seconds() <= lookback_h * 3600:
            out.append({"at": m.group(1), "wall_s": float(m.group(2)), "ok": m.group(3) == "True"})
    return out


def tail(path: Path, nbytes: int = 8_000_000) -> list[str]:
    with open(path, "rb") as fh:
        fh.seek(0, 2)
        fh.seek(max(0, fh.tell() - nbytes))
        return fh.read().decode("utf-8", "replace").splitlines()


def breaches(builds: list[dict], max_s: float) -> list[dict]:
    return [b for b in builds if b["wall_s"] > max_s or not b["ok"]]


def should_email(bad: list[dict], state: Path = STATE) -> bool:
    newest = max(b["at"] for b in bad)
    try:
        prev = json.loads(state.read_text()).get("newest")
    except Exception:
        prev = None
    if prev == newest:
        return False
    try:
        state.parent.mkdir(parents=True, exist_ok=True)
        state.write_text(json.dumps({"newest": newest}))
    except OSError:
        pass
    return True


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--max-s", type=float, default=600)
    p.add_argument("--lookback-h", type=float, default=6)
    p.add_argument("--email", action="store_true")
    p.add_argument("--log", default=str(LOG))
    a = p.parse_args(argv)
    now = dt.datetime.now(dt.timezone.utc)
    try:
        builds = parse(tail(Path(a.log)), now, a.lookback_h)
    except OSError as exc:
        print(f"UNKNOWN: cannot read {a.log}: {exc}")
        return 2
    if not builds:
        print(f"UNKNOWN: no BOARD_BUILD_TIMING line in the last {a.lookback_h:g} h")
        return 2
    bad = breaches(builds, a.max_s)
    slowest = max(b["wall_s"] for b in builds)
    print(f"{len(builds)} builds in {a.lookback_h:g} h, slowest {slowest:.0f} s, {len(bad)} over {a.max_s:.0f} s or failed")
    for b in bad:
        print(f"  BREACH {b['at']} wall_s={b['wall_s']:.0f} ok={b['ok']}")
    if bad and a.email and should_email(bad):
        import alert_mailer
        import local_production as lp

        body = f"Board builds over {a.max_s:.0f} s or failed (last {a.lookback_h:g} h):\n" + "\n".join(
            f"- {b['at']} wall_s={b['wall_s']:.0f} ok={b['ok']}" for b in bad)
        alert_mailer.deliver(lp.Settings(home=lp.default_home()),
                             [{"kind": "alert", "subject": f"board build slow: {len(bad)} over {a.max_s:.0f}s", "body": body}], now)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
