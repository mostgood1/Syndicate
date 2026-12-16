#!/usr/bin/env python3
"""Read-only pre-deploy ride-along check for a fleet fast-forward.

Usage: python scripts/ride_along_check.py <from> <to> [--json]

A fleet ff from <from> to <to> ships ALL of main. This lists the code commits
in from..to, classifies the files, scans runtime diffs for new env reads and
prints a verdict. Exit 0 CLEAN, 3 REVIEW, 4 RISK (2 on a git error).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys

IGNORED_PREFIXES = (".syndicate/", "docs/", "reports/", "data/")
RUNTIME_PREFIXES = ("syndicate/", "pipeline/")
RUNTIME_FILES = ("app.py", "wsgi.py")
SUPERVISOR_FILES = ("scripts/local_production.py", "scripts/fleet_role_spec.json")
SUPERVISOR_RISK_MARKERS = ("derive_role_env", "fleet_env", "_build_env", "MEMORY_LIMIT",
                           "def up", "def down", "subprocess.Popen", "fleet_role_spec")
INFRA_KEYS = {"SYNDICATE_DATA_ROOT", "SYNDICATE_HOSTED", "SYNDICATE_SERVICE_NAME",
              "SYNDICATE_INSTANCE_ID", "SYNDICATE_GIT_COMMIT"}
LITERAL_RE = re.compile(r"""["'](SYNDICATE_[A-Z0-9_]+)["']""")
TRUTHY = {"1", "on", "true", "yes", "live"}

_STR = r"""(?:"[^"\n]*"|'[^'\n]*')"""
_DEFAULT = rf"(?:\s*,\s*({_STR}|True|False|None|-?\d+(?:\.\d+)?|[^,)\s][^,)]*))?"
ENV_PATTERNS = [
    re.compile(rf"""os\.environ\.get\(\s*["'](\w+)["']{_DEFAULT}"""),
    re.compile(rf"""os\.getenv\(\s*["'](\w+)["']{_DEFAULT}"""),
    re.compile(r"""os\.environ\[\s*["'](\w+)["']\s*\]"""),
    re.compile(rf"""\w+(?:\.\w+)*\(\s*["'](SYNDICATE_\w+)["']{_DEFAULT}"""),
]


def git(*args: str, cwd: str | None = None) -> str:
    p = subprocess.run(["git", *args], cwd=cwd, capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout


def classify(path: str) -> str | None:
    """Return the class of a path, or None when it is a ledger path."""
    if path.startswith(IGNORED_PREFIXES):
        return None
    if path.startswith("tests/"):
        return "tests"
    if path.startswith("scripts/"):
        return "scripts"
    if path.startswith("vendor/"):
        return "vendor"
    if (path.startswith(RUNTIME_PREFIXES) or path in RUNTIME_FILES
            or re.fullmatch(r"requirements[^/]*\.txt", path)):
        return "runtime"
    return "other"


def _clean_default(raw: str | None) -> str | None:
    if raw is None:
        return None
    raw = raw.strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        return raw[1:-1]
    return raw


def default_on(default: str | None, quoted_raw: str | None = None) -> bool:
    return default is not None and default.strip().lower() in TRUTHY


def scan_line(line: str) -> list[dict]:
    found: dict[str, dict] = {}
    for pat in ENV_PATTERNS:
        for m in pat.finditer(line):
            key = m.group(1)
            default = _clean_default(m.group(2)) if m.lastindex and m.lastindex >= 2 else None
            cur = found.get(key)
            if cur is None or (cur["default"] is None and default is not None):
                found[key] = {"key": key, "default": default}
    for m in LITERAL_RE.finditer(line):
        found.setdefault(m.group(1), {"key": m.group(1), "default": None})
    for k in INFRA_KEYS:
        found.pop(k, None)
    for rec in found.values():
        rec["default_on_risk"] = default_on(rec["default"])
    return list(found.values())


def scan_env_reads(diff_text: str) -> list[dict]:
    out: dict[str, dict] = {}
    for line in diff_text.splitlines():
        if not line.startswith("+") or line.startswith("+++"):
            continue
        for rec in scan_line(line[1:]):
            prev = out.get(rec["key"])
            if prev is None or (prev["default"] is None and rec["default"] is not None):
                out[rec["key"]] = rec
            elif rec["default_on_risk"]:
                prev["default_on_risk"] = True
    return list(out.values())


def analyse(frm: str, to: str, cwd: str | None = None) -> dict:
    log = git("log", "--no-merges", "--reverse", "--format=%H%x09%s", f"{frm}..{to}", cwd=cwd)
    commits = []
    for row in log.splitlines():
        sha, _, subject = row.partition("\t")
        files = git("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha, cwd=cwd).splitlines()
        classes: dict[str, str] = {}
        for f in files:
            c = classify(f)
            if c:
                classes[f] = c
        if not classes:
            continue
        runtime = sorted(f for f, c in classes.items() if c == "runtime")
        env: list[dict] = []
        notes: list[str] = []
        scan_files = runtime + [f for f in classes if f == "scripts/local_production.py"]
        for f in scan_files:
            if f.endswith(".py"):
                diff = git("show", "--format=", "-U0", sha, "--", f, cwd=cwd)
                for rec in scan_env_reads(diff):
                    rec = dict(rec, file=f)
                    env.append(rec)
        flags = []
        if any(re.fullmatch(r"requirements[^/]*\.txt", f) for f in runtime):
            flags.append("requirements")
        for f in classes:
            if f == "scripts/fleet_role_spec.json":
                flags.append(f"supervisor:{f}")
            elif f == "scripts/local_production.py":
                added = "\n".join(
                    ln[1:] for ln in git("show", "--format=", "-U0", sha, "--", f, cwd=cwd).splitlines()
                    if ln.startswith("+") and not ln.startswith("+++"))
                hits = [m for m in SUPERVISOR_RISK_MARKERS if m in added]
                if hits:
                    flags.append(f"supervisor:{f} ({', '.join(hits)})")
                else:
                    notes.append("supervisor (scheduled job)" if "ScheduledJob(" in added
                                 else "supervisor (other)")
        for rec in env:
            if rec["default_on_risk"]:
                flags.append(f"default_on_risk:{rec['key']}")
        commits.append({
            "sha": sha, "short": sha[:9], "subject": subject,
            "classes": sorted(set(classes.values())),
            "files": classes, "runtime_files": runtime,
            "env": env, "flags": flags, "notes": notes,
        })
    risk = any(c["flags"] for c in commits)
    review = any(c["runtime_files"] or c["env"] or c["notes"] for c in commits)
    verdict = "RISK" if risk else "REVIEW" if review else "CLEAN"
    return {"from": frm, "to": to, "verdict": verdict, "commits": commits}


EXIT = {"CLEAN": 0, "REVIEW": 3, "RISK": 4}


def render(res: dict) -> str:
    lines = [f"ride-along {res['from']}..{res['to']}: {len(res['commits'])} code commit(s)"]
    lines.append(f"{'sha':<9}  {'subject':<60}  {'classes':<22}  env keys")
    for c in res["commits"]:
        keys = ", ".join(
            f"{e['key']}" + (f"={e['default']!r}" if e["default"] is not None else "")
            + (" [DEFAULT-ON]" if e["default_on_risk"] else "")
            for e in c["env"]) or "-"
        subj = c["subject"] if len(c["subject"]) <= 60 else c["subject"][:57] + "..."
        lines.append(f"{c['short']:<9}  {subj:<60}  {','.join(c['classes']):<22}  {keys}")
    v = res["verdict"]
    lines.append("")
    if v == "CLEAN":
        lines.append("VERDICT: CLEAN (no runtime files, or none with new env keys / flags)")
    else:
        lines.append(f"VERDICT: {v}")
        for c in res["commits"]:
            if c["runtime_files"] or c["flags"] or c["notes"]:
                lines.append(f"  {c['short']} {c['subject'][:70]}")
                for f in c["runtime_files"]:
                    lines.append(f"    file: {f}")
                for e in c["env"]:
                    d = f" default={e['default']!r}" if e["default"] is not None else " (no literal default)"
                    lines.append(f"    env:  {e['key']}{d} in {e['file']}")
                for n in c["notes"]:
                    lines.append(f"    note: {n}")
                for fl in c["flags"]:
                    lines.append(f"    FLAG: {fl}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("frm", metavar="from")
    ap.add_argument("to")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--repo", default=None, help="repo directory (default: cwd)")
    a = ap.parse_args(argv)
    try:
        res = analyse(a.frm, a.to, cwd=a.repo)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if a.json else render(res))
    return EXIT[res["verdict"]]


if __name__ == "__main__":
    sys.exit(main())
