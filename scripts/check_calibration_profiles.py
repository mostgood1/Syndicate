#!/usr/bin/env python3
"""Alarm: does a model that should run on a fitted calibration profile actually find it?

A missing profile file is silent by design (`load_versioned_profile` falls back to
the in-source default), and on 2026-12-22 the NCAAF and NFL profiles stopped being
found on the laptop fleet with no error anywhere. Run this before and after every
load and after any fleet restart. Exit 0 = every expected profile resolves to a file
that matches git; exit 1 = at least one is missing or differs.

    python scripts/check_calibration_profiles.py            # nfl + ncaaf expected
    python scripts/check_calibration_profiles.py --expect nfl,ncaaf,nhl --json
    python scripts/check_calibration_profiles.py --loaded   # also import the engine
                                                            # modules and read the
                                                            # source each one loaded

Read only. Changes nothing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Engines whose fitted profile is tracked in git at data/calibration/<engine>_profile.json.
DEFAULT_EXPECTED = ("nfl", "ncaaf")


def _git_blob_sha256(engine: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"HEAD:data/calibration/{engine}_profile.json"],
            capture_output=True, check=True, timeout=30,
        ).stdout
    except Exception:
        return None
    return hashlib.sha256(out).hexdigest()


def _live_path(engine: str, live_root: Path, data_root: Path | None) -> Path:
    """Where a running tree rooted at `live_root` would find the file: its checkout copy first, then the data root."""
    first = live_root / "data" / "calibration" / f"{engine}_profile.json"
    if first.exists() or data_root is None:
        return first
    second = data_root / "calibration" / f"{engine}_profile.json"
    return second if second.exists() else first


def check(expected: tuple[str, ...], *, loaded: bool = False, live_root: Path | None = None, data_root: Path | None = None) -> list[dict]:
    from syndicate.features.shared.calibration_profile_paths import calibration_profile_path

    rows = []
    for engine in expected:
        path = _live_path(engine, live_root, data_root) if live_root else calibration_profile_path(engine)
        row = {"engine": engine, "path": str(path), "exists": path.exists(), "problem": None}
        git_hash = _git_blob_sha256(engine)
        if not path.exists():
            row["problem"] = "file not found: the engine runs on its in-source default"
        elif git_hash is not None:
            row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            row["git_sha256"] = git_hash
            if row["sha256"] != git_hash:
                row["problem"] = "file differs from the copy in git"
        if loaded:
            row["loaded_source"] = _loaded_source(engine)
            if row["loaded_source"] not in ("artifact", None) and row["problem"] is None:
                row["problem"] = f"file exists but this process loaded source={row['loaded_source']}"
        rows.append(row)
    return rows


def _loaded_source(engine: str) -> str | None:
    try:
        if engine == "nfl":
            from syndicate.features.football.sim_engine.smartsim2 import calibration_profile as m
            return m.NFL_CALIBRATION_PROFILE_METADATA.get("source")
        if engine == "ncaaf":
            from syndicate.features.football.sim_engine.smartsim2 import ncaaf_calibration_profile as m
            return m.NCAAF_CALIBRATION_PROFILE_METADATA.get("source")
        if engine == "nhl":
            from syndicate.features.nhl.sim_engine.hockeysim import calibration_profile as m
            return m.NHL_CALIBRATION_PROFILE_METADATA.get("source")
    except Exception as exc:  # report, never hide
        return f"import failed: {type(exc).__name__}"
    return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--expect", default=",".join(DEFAULT_EXPECTED))
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--loaded", action="store_true")
    ap.add_argument("--live-root", type=Path, help="check the files a running tree at this path would find (for a load sitting, which runs from a different clone)")
    ap.add_argument("--data-root", type=Path)
    args = ap.parse_args(argv)
    expected = tuple(e.strip().lower() for e in args.expect.split(",") if e.strip())
    rows = check(expected, loaded=args.loaded, live_root=args.live_root, data_root=args.data_root)
    bad = [r for r in rows if r["problem"]]
    if args.json:
        print(json.dumps({"ok": not bad, "rows": rows}, indent=2))
    else:
        for r in rows:
            print(f"{'OK ' if not r['problem'] else 'BAD'} {r['engine']:<6} {r['path']}" + (f"  <- {r['problem']}" if r["problem"] else ""))
        print("calibration profiles: " + ("all found" if not bad else f"{len(bad)} of {len(rows)} MISSING OR WRONG"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
