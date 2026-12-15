"""Nightly self-tune runner (plan row 13a): every sport's row export, then run.py, REPORT-ONLY by default.

Supervisor job `self-tune-nightly` (scripts/local_production.py). Steps:
  1. every scripts/self_tune/*_rows.py exporter: `export --root <data root> --end <yesterday>` (an exporter that
     declares `--data-root` instead gets that flag), each in its own process with a time limit;
  2. run.py over every declaration, writing the report to <data root>/reports/self_tune/nightly/<date>.json and
     nightly_latest.json.
`--apply` is passed to run.py ONLY when SYNDICATE_SELF_TUNE_APPLY is truthy (absent = off). Even with it on, a betting
promotion only writes a kit line for Amyn's LOAD YES; only display tunables apply themselves.
Exit 0 when every exporter and run.py succeeded; 1 when any failed (the watchdog emails on a non-zero rc).
Betting change: no.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
APPLY_ENV = "SYNDICATE_SELF_TUNE_APPLY"
EXPORT_TIMEOUT_S = 1800


def exporters(directory: Path = HERE) -> list[Path]:
    return sorted(directory.glob("*_rows.py"))


def export_argv(path: Path, root: str, end: str) -> list[str]:
    flag = "--data-root" if '"--data-root"' in path.read_text(encoding="utf-8") else "--root"
    return [sys.executable, str(path), "export", flag, root, "--end", end]


def apply_on(env: dict[str, str] | None = None) -> bool:
    env = os.environ if env is None else env
    return str(env.get(APPLY_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT") or str(REPO / "data"))
    ap.add_argument("--today", default=dt.date.today().isoformat())
    args = ap.parse_args(argv)
    end = (dt.date.fromisoformat(args.today) - dt.timedelta(days=1)).isoformat()
    failures: list[str] = []
    steps: list[dict] = []
    for path in exporters():
        cmd = export_argv(path, args.data_root, end)
        started = dt.datetime.now(dt.timezone.utc)
        try:
            proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=EXPORT_TIMEOUT_S)
            rc, tail = proc.returncode, ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()[-3:]
        except subprocess.TimeoutExpired:
            rc, tail = 124, [f"TIMEOUT after {EXPORT_TIMEOUT_S}s"]
        secs = (dt.datetime.now(dt.timezone.utc) - started).total_seconds()
        print(f"export {path.name} rc={rc} {secs:.0f}s " + " | ".join(tail)[-400:], flush=True)
        steps.append({"exporter": path.name, "rc": rc, "seconds": round(secs, 1), "tail": tail})
        if rc != 0:
            failures.append(f"{path.name} rc={rc}")
    out_dir = Path(args.data_root) / "reports" / "self_tune" / "nightly"
    out_dir.mkdir(parents=True, exist_ok=True)
    report = out_dir / f"{args.today}.json"
    cmd = [sys.executable, str(HERE / "run.py"), "run", "--data-root", args.data_root, "--today", args.today,
           "--json", str(report)]
    if apply_on():
        cmd.append("--apply")
    proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=EXPORT_TIMEOUT_S)
    print((proc.stdout or "") + (proc.stderr or ""), flush=True)
    if proc.returncode != 0:
        failures.append(f"run.py rc={proc.returncode}")
    try:
        doc = json.loads(report.read_text(encoding="utf-8"))
        doc["exports"] = steps
        doc["failures"] = failures
        report.write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
        (out_dir / "nightly_latest.json").write_text(json.dumps(doc, indent=2, default=str), encoding="utf-8")
    except (OSError, ValueError) as exc:
        failures.append(f"report unreadable: {type(exc).__name__}")
    print(f"self-tune nightly {args.today}: {len(steps)} export(s), apply={'on' if apply_on() else 'off'}, "
          f"failures={failures or 'none'}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
