"""Fail when a secret-named setting has a real value in a tracked file.

Looks at JSON entries, YAML-ish `key:`/`value:` pairs (render.yaml form) and
`NAME=value` / `NAME: value` lines. A setting is secret-named when its name ends
in API_KEY, _KEY, SECRET, TOKEN or PASSWORD. A value is a placeholder (and passes)
when it is empty, an env reference, or obviously fake.

IT NEVER PRINTS A VALUE, a prefix of one, or its length: only path, line and the
setting's NAME. Exit 0 clean, 1 findings, 2 cannot list files.

    python scripts/check_tracked_secrets.py [--root PATH]
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SECRET_NAME = re.compile(r"(API_?KEY|_KEY|SECRET|TOKEN|PASSWORD|PASSWD|PRIVATE_KEY)$", re.IGNORECASE)
# Names that end in KEY/TOKEN but hold no credential.
NAME_ALLOW = re.compile(r"(^ENV_KEY$|PUBLIC_KEY|KEY_ID|CACHE_KEY|SORT_KEY|SPORT_KEY|PRIMARY_KEY|MARKET_KEY|LANE_KEY|STATE_KEY|PREFIX|PATH|FILE|URL|TTL|TOKENS?_(PER|MAX|MIN|BUDGET|LIMIT|COUNT))", re.IGNORECASE)
PLACEHOLDER = re.compile(
    r"^(|<.*>|\$\{?.*|\{.*\}|%.*%|.*(changeme|change_me|example|redacted|placeholder|dummy|fake|your[-_ ]|xxx+|todo|none|null|false|true).*|test[-_a-z0-9]*|secret|token|password|\*+)$",
    re.IGNORECASE,
)
SKIP_DIRS = ("tests/", "data/", "vendor/", "reports/", "docs/")
SCAN_SUFFIX = (".json", ".yaml", ".yml", ".env", ".ini", ".cfg", ".toml", ".ps1", ".sh", ".bat", ".cmd", ".conf", ".properties", ".md", ".txt")
SKIP_SUFFIX = (".png", ".jpg", ".gif", ".ico", ".pdf", ".zip", ".gz", ".parquet", ".csv", ".jsonl", ".lock")
MAX_BYTES = 2_000_000
LINE_KV = re.compile(r"""^\s*(?:export\s+)?["']?([A-Za-z][A-Za-z0-9_.-]*)["']?\s*[:=]\s*["']?([^"'#\s,][^"'#]*?)["']?\s*,?\s*(?:#.*)?$""")
YAML_KEY = re.compile(r"""^\s*-?\s*key:\s*["']?([A-Za-z][A-Za-z0-9_]*)["']?\s*$""")
YAML_VALUE = re.compile(r"""^\s*value:\s*["']?([^"'#\s][^"'#]*?)["']?\s*(?:#.*)?$""")


def is_secret_name(name: str) -> bool:
    # UPPER_SNAKE only: that is how env/config settings are named. Lower-case and
    # camelCase names are code identifiers (`name_key`, `apiKey`), not settings.
    return bool(re.fullmatch(r"[A-Z][A-Z0-9_]*", name)) and bool(SECRET_NAME.search(name)) and not NAME_ALLOW.search(name)


def is_real_value(value: str) -> bool:
    value = str(value).strip()
    return not PLACEHOLDER.match(value) and len(value) >= 12


def scan_text(path: str, text: str) -> list[tuple[str, int, str]]:
    """[(path, line, setting name)] for each real-looking secret. Values are never returned."""
    found: list[tuple[str, int, str]] = []
    if path.endswith(".json"):
        try:
            doc = json.loads(text)
        except ValueError:
            doc = None
        if doc is not None:
            lines = text.splitlines()

            seen: dict[str, int] = {}

            def line_of(name: str) -> int:
                # The Nth hit of a name maps to its Nth occurrence, so the same
                # setting under three roles reports three lines, not one.
                skip = seen.get(name, 0)
                seen[name] = skip + 1
                for i, raw in enumerate(lines, 1):
                    if name in raw:
                        if skip == 0:
                            return i
                        skip -= 1
                return 0

            def walk(node):
                if isinstance(node, dict):
                    name = node.get("key") or node.get("name")
                    val = node.get("value")
                    if isinstance(name, str) and isinstance(val, str) and is_secret_name(name) and is_real_value(val):
                        found.append((path, line_of(name), name))
                    for k, v in node.items():
                        if isinstance(v, str) and is_secret_name(str(k)) and is_real_value(v):
                            found.append((path, line_of(str(k)), str(k)))
                        else:
                            walk(v)
                elif isinstance(node, list):
                    for item in node:
                        walk(item)

            walk(doc)
            return sorted(set(found))
    pending: tuple[str, int] | None = None
    for number, raw in enumerate(text.splitlines(), 1):
        m = YAML_KEY.match(raw)
        if m:
            pending = (m.group(1), number)
            continue
        if pending:
            v = YAML_VALUE.match(raw)
            if v and is_secret_name(pending[0]) and is_real_value(v.group(1)):
                found.append((path, pending[1], pending[0]))
            if v or raw.strip():
                pending = None
        kv = LINE_KV.match(raw)
        if kv and is_secret_name(kv.group(1)) and is_real_value(kv.group(2)):
            found.append((path, number, kv.group(1)))
    return sorted(set(found))


def tracked_files(root: Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8", "replace").split("\0") if p]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    root = ap.parse_args(argv).root
    try:
        files = tracked_files(root)
    except Exception as exc:  # noqa: BLE001
        print(f"check_tracked_secrets: cannot list files: {type(exc).__name__}", file=sys.stderr)
        return 2
    findings: list[tuple[str, int, str]] = []
    for rel in files:
        name = rel.rsplit("/", 1)[-1]
        if rel.startswith(SKIP_DIRS) or rel.endswith(SKIP_SUFFIX):
            continue
        if not (rel.endswith(SCAN_SUFFIX) or name.startswith(".env") or name.endswith(".env")):
            continue
        path = root / rel
        try:
            if not path.is_file() or path.stat().st_size > MAX_BYTES:
                continue
            findings += scan_text(rel, path.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
    for rel, line, name in findings:
        print(f"SECRET_VALUE {rel}:{line} setting={name} (value not shown)")
    print(f"check_tracked_secrets: {len(findings)} finding(s) in {len(files)} tracked files")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
