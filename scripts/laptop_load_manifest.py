#!/usr/bin/env python3
"""Manifest-driven page load for the laptop (stdlib only). DRAFT: nothing here has been installed or run on the laptop.

Why. `~/bin/syndicate-load` loads EVERYTHING under `syndicate/` between `~/.load_base` and a commit, then stops if any changed .py is
off a short allowlist. Main moves ahead of the live files all day, so every current main commit is refused. A small reviewed load needs
a way to say "exactly these files, and nothing else".

How. A LOAD BUNDLE is a reviewed PR that adds ONE folder to main:
    loads/<name>/manifest.json        what to change and what must be live now
    loads/<name>/files/<path>.bundle  the exact new bytes of each file (binary included), reviewed on main like any change
    loads/<name>/tests/<path>.bundle  optional: test/script files the assembled-tree CI lays down (never copied to the laptop)
The `.bundle` suffix keeps the copies out of every repo-wide scan (a test that lists a function's callers, a linter, an import check).
The manifest names: `base_commit` (what the live files are: e.g. 6f175d3c0), `overlays` (path -> commit, for files live from a later
commit: the four PR 384 files), and per file `path`, `new_sha256`, `live_sha256` (the blob at the overlay or base commit, or "absent"
for a new file). Every .py a worker can import must also say `worker_roles`, `worker_reason` and `worker_test`: the new file must behave
exactly the same inside that worker, because workers restart on their own within hours; the test that proves it is named, and runs in
the assembled-tree CI.

What the tool refuses (nothing is changed on any refusal):
  * not run by the app user at a terminal, or another load is running
  * the commit is not on origin/main, or does not ADD exactly one bundle
  * no green full run (`full-baseline` or `pytest-baseline`) on that commit, or no green `load-tree` job on it (the full suite on the
    ASSEMBLED tree: base + overlays + the bundle's files, never main)
  * a file's bytes do not match new_sha256, or a live file is neither the expected live version nor the new one (it prints the path
    and both hashes, then refuses)
  * a .py a worker can import without worker_roles + worker_test, or a manifest that understates the worker closure
It then prints every file, asks for the first 8 characters of the commit, and LOAD YES for any .py. It backs up, copies ONLY the listed
files (the whole apply step rolls back on any failure, not just the reload), reloads web, checks the pages and the web log, rolls back
on any failure, writes a receipt and appends to ~/.deployed_commit_log. It does not move ~/.load_base: it is a different mechanism.

    laptop_load_manifest.py plan <commit>        what a load would do; changes nothing
    laptop_load_manifest.py load <commit>        the real load (Amyn only, at a terminal)
    laptop_load_manifest.py build ...            author side: hashes come from git, never typed
    laptop_load_manifest.py assemble <commit> <dir>   the tree that would run after the load, for the tests
"""
import argparse
import ast
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Optional

MANIFEST_DIR = "loads"
BUNDLE_SUFFIX = ".bundle"
ALLOWED_PREFIX = "syndicate/"
FULL_JOBS = ("full-baseline", "pytest-baseline")
TREE_JOB = "load-tree"
WORKER_ENTRIES = ("scripts/run_refresh_worker.py", "scripts/run_live_odds_refresh_worker.py")
PAGES = ("/healthz", "/", "/intelligence", "/cheatsheets", "/nba/props", "/nfl/props", "/ask", "/syndicate")   # urlopen follows the /syndicate -> /ask redirect, so both must end 200
ABSENT = "absent"
SHA40 = re.compile(r"^[0-9a-f]{40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class LoadRefused(Exception):
    """A rule stopped the load. The message is what the person at the terminal reads."""


def git(repo: Path, *args: str) -> bytes:
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if out.returncode != 0:
        raise LoadRefused(f"git {' '.join(args)} failed: {out.stderr.decode(errors='replace').strip()}")
    return out.stdout


def blob(repo: Path, commit: str, path: str) -> Optional[bytes]:
    """Exact bytes of `path` at `commit` (binary-safe; no diff, no text mode), or None when absent."""
    out = subprocess.run(["git", "-C", str(repo), "show", f"{commit}:{path}"], capture_output=True)
    return out.stdout if out.returncode == 0 else None


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_ancestor(repo: Path, sha: str, of: str) -> bool:
    return subprocess.run(["git", "-C", str(repo), "merge-base", "--is-ancestor", sha, of], capture_output=True).returncode == 0


# ---------------------------------------------------------------------------------------------- the manifest

def validate(manifest: Mapping[str, Any]) -> list[str]:
    """Every problem with the manifest's own shape. Pure."""
    errors: list[str] = []
    if not str(manifest.get("name") or "").strip():
        errors.append("name is missing")
    if not SHA40.match(str(manifest.get("base_commit") or "")):
        errors.append("base_commit must be a full 40-hex commit")
    if not isinstance(manifest.get("betting_change"), bool):
        errors.append("betting_change must be true or false")
    overlays = manifest.get("overlays") or {}
    if not isinstance(overlays, Mapping) or any(not SHA40.match(str(v)) for v in overlays.values()):
        errors.append("overlays must map a path to a full 40-hex commit")
    files = manifest.get("files")
    if not isinstance(files, list) or not files:
        return errors + ["files must be a non-empty list"]
    seen: set[str] = set()
    for entry in files:
        path = str(entry.get("path") or "") if isinstance(entry, Mapping) else ""
        if not path:
            errors.append("a file entry has no path")
            continue
        if path in seen:
            errors.append(f"{path}: listed twice")
        seen.add(path)
        if path.startswith("/") or ".." in Path(path).parts or "\\" in path or not path.startswith(ALLOWED_PREFIX):
            errors.append(f"{path}: only plain relative paths under {ALLOWED_PREFIX} are allowed")
        if not SHA256.match(str(entry.get("new_sha256") or "")):
            errors.append(f"{path}: new_sha256 must be 64 hex")
        live = str(entry.get("live_sha256") or "")
        if live != ABSENT and not SHA256.match(live):
            errors.append(f"{path}: live_sha256 must be 64 hex or 'absent'")
        also = entry.get("also_live_sha256") or []
        if not isinstance(also, list) or any(not SHA256.match(str(a)) for a in also):
            errors.append(f"{path}: also_live_sha256 must be a list of 64-hex hashes")
        after = entry.get("after_bundles") or []
        if not isinstance(after, list) or any(not re.fullmatch(r"[A-Za-z0-9._-]+", str(a)) for a in after):
            errors.append(f"{path}: after_bundles must be a list of bundle names")
        if path.endswith(".py") and not isinstance(entry.get("worker_imported"), bool):
            errors.append(f"{path}: a .py needs worker_imported true/false")
        if entry.get("worker_imported"):
            if not entry.get("worker_roles") or not str(entry.get("worker_reason") or "").strip() or not str(entry.get("worker_test") or "").strip():
                errors.append(f"{path}: a worker-imported file needs worker_roles, worker_reason and worker_test")
    return errors


def bundle_dir(name: str) -> str:
    return f"{MANIFEST_DIR}/{name}"


def read_manifest(repo: Path, commit: str) -> dict[str, Any]:
    """The ONE manifest the commit added under loads/*/manifest.json."""
    added = git(repo, "diff-tree", "--no-commit-id", "--name-only", "--diff-filter=A", "-r", "-m", "--first-parent", commit).decode().split("\n")
    names = [n for n in added if re.fullmatch(rf"{MANIFEST_DIR}/[^/]+/manifest\.json", n)]
    if len(names) != 1:
        raise LoadRefused(f"commit {commit[:8]} must add exactly one {MANIFEST_DIR}/<name>/manifest.json (it adds {len(names)})")
    try:
        manifest = json.loads((blob(repo, commit, names[0]) or b"").decode("utf-8"))
    except ValueError as exc:
        raise LoadRefused(f"{names[0]} is not valid JSON: {exc}")
    problems = validate(manifest)
    if problems:
        raise LoadRefused("manifest is not well formed:\n  " + "\n  ".join(problems))
    if names[0] != f"{bundle_dir(str(manifest['name']))}/manifest.json":
        raise LoadRefused("the manifest's name does not match its folder")
    return manifest


def live_commit(manifest: Mapping[str, Any], path: str) -> str:
    return str((manifest.get("overlays") or {}).get(path) or manifest["base_commit"])


# ---------------------------------------------------------------------------------------------- worker import closure

def _module_file(root: Path, module: str) -> Optional[str]:
    parts = module.split(".")
    for candidate in (Path(*parts).with_suffix(".py"), Path(*parts) / "__init__.py"):
        if (root / candidate).is_file():
            return candidate.as_posix()
    return None


def worker_closure(root: Path, entries: Iterable[str] = WORKER_ENTRIES) -> dict[str, set[str]]:
    """Static import closure of each worker entry: {repo .py -> the entries that reach it}. Imports anywhere in a file count, function
    bodies included. An import by a string at run time (importlib) is invisible here, so a manifest author must declare those."""
    reached: dict[str, set[str]] = {}
    for entry in entries:
        if not (root / entry).is_file():
            continue
        todo, seen = [entry], set()
        while todo:
            rel = todo.pop()
            if rel in seen:
                continue
            seen.add(rel)
            try:
                tree = ast.parse((root / rel).read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            package = Path(rel).parent.as_posix().replace("/", ".")
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    base = node.module or ""
                    if node.level:
                        pieces = package.split(".") if package != "." else []
                        pieces = pieces[: len(pieces) - (node.level - 1)] if node.level > 1 else pieces
                        base = ".".join([*pieces, base] if base else pieces)
                    names = [base] + [f"{base}.{a.name}" for a in node.names]
                for name in names:
                    for candidate in (name, name.rsplit(".", 1)[0] if "." in name else name):
                        target = _module_file(root, candidate)
                        if target:
                            todo.append(target)
                            parent = Path(target).parent
                            while parent.as_posix() not in (".", ""):
                                init = (parent / "__init__.py").as_posix()
                                if (root / init).is_file():
                                    todo.append(init)
                                parent = parent.parent
        for rel in seen:
            reached.setdefault(rel, set()).add(entry)
    return reached


def worker_declaration_errors(manifest: Mapping[str, Any], closure: Mapping[str, set[str]]) -> list[str]:
    """A .py a worker can import must be declared worker_imported with the roles that reach it (a superset is fine)."""
    problems = []
    for entry in manifest["files"]:
        path = str(entry["path"])
        if path.endswith(".py") and path in closure:
            if not entry.get("worker_imported"):
                problems.append(f"{path}: reached by {sorted(closure[path])} but the manifest says worker_imported=false")
            elif not set(closure[path]) <= {*map(str, entry.get("worker_roles") or [])}:
                problems.append(f"{path}: worker_roles must name {sorted(closure[path])}")
    return problems


# ---------------------------------------------------------------------------------------------- assemble, plan, apply

def assemble(repo: Path, commit: str, manifest: Mapping[str, Any], dest: Path, without_data: bool = False) -> None:
    """The tree that will run after the load: base_commit + overlays + the bundle's files, plus the bundle's tests. NOT main."""
    dest.mkdir(parents=True, exist_ok=True)
    pathspec = [":(exclude)data", ":(exclude)reports", ":(exclude)vendor"] if without_data else []   # LOCAL checks only: data/ is thousands of files
    archive = subprocess.run(["git", "-C", str(repo), "archive", str(manifest["base_commit"]), "--", ".", *pathspec], capture_output=True, check=True)
    subprocess.run(["tar", "-x", "-C", str(dest)], input=archive.stdout, check=True)
    for path, at in (manifest.get("overlays") or {}).items():
        data = blob(repo, str(at), path)
        if data is not None:
            (dest / path).parent.mkdir(parents=True, exist_ok=True)
            (dest / path).write_bytes(data)
    root = bundle_dir(str(manifest["name"]))
    for entry in manifest["files"]:
        data = blob(repo, commit, f"{root}/files/{entry['path']}{BUNDLE_SUFFIX}")
        if data is None or sha256(data) != entry["new_sha256"]:
            raise LoadRefused(f"{entry['path']}: the bundle's bytes are missing or do not match new_sha256")
        (dest / entry["path"]).parent.mkdir(parents=True, exist_ok=True)
        (dest / entry["path"]).write_bytes(data)
    listing = git(repo, "ls-tree", "-r", "--name-only", commit, f"{root}/tests").decode().split()
    for rel in listing:
        name = rel[len(f"{root}/tests/"):]
        target = dest / (name[: -len(BUNDLE_SUFFIX)] if name.endswith(BUNDLE_SUFFIX) else name)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob(repo, commit, rel) or b"")
    _make_git_checkout(dest)


def _make_git_checkout(dest: Path) -> None:
    """Make the assembled tree a git checkout with one commit. The suite's guards read `git` (a test that wrote into a tracked data/ mirror
    is an error, `provenance` is recorded, a contract file is read from HEAD); in a bare folder they misfire, and 77 tests failed that way."""
    env = {**os.environ, "GIT_AUTHOR_NAME": "load-tree", "GIT_AUTHOR_EMAIL": "load-tree@invalid",
           "GIT_COMMITTER_NAME": "load-tree", "GIT_COMMITTER_EMAIL": "load-tree@invalid"}
    for args in (["init", "-q", "-b", "main"], ["add", "-A", "-f"], ["commit", "-q", "-m", "assembled tree"]):
        subprocess.run(["git", "-C", str(dest), *args], check=True, capture_output=True, env=env)


def after_bundle_hashes(repo: Path, commit: str, entry: Mapping[str, Any]) -> set[str]:
    """The bytes this file has once an EARLIER bundle (named in `after_bundles`) is loaded: that bundle's own new_sha256 for the path, read from
    the same commit. A file may therefore be loaded either before or after that bundle, and any other live state is still refused."""
    out: set[str] = set()
    for name in entry.get("after_bundles") or []:
        raw = blob(repo, commit, f"{bundle_dir(str(name))}/manifest.json")
        if raw is None:
            continue
        try:
            other = json.loads(raw.decode("utf-8"))
        except ValueError:
            continue
        out |= {str(f["new_sha256"]) for f in other.get("files", []) if f.get("path") == entry.get("path")}
    return out


def plan(repo: Path, commit: str, manifest: Mapping[str, Any], live_root: Path) -> dict[str, Any]:
    """What a load would do and every reason it could not. Reads only."""
    problems: list[str] = []
    steps: list[dict[str, Any]] = []
    root = bundle_dir(str(manifest["name"]))
    for entry in manifest["files"]:
        path = str(entry["path"])
        new = blob(repo, commit, f"{root}/files/{path}{BUNDLE_SUFFIX}")
        if new is None or sha256(new) != entry["new_sha256"]:
            problems.append(f"{path}: the bundle's bytes are missing or do not match new_sha256")
            continue
        if entry["live_sha256"] != ABSENT:
            expected = blob(repo, live_commit(manifest, path), path)
            if expected is None or sha256(expected) != entry["live_sha256"]:
                problems.append(f"{path}: live_sha256 is not the blob at {live_commit(manifest, path)[:8]}")
                continue
        live_file = live_root / path
        live = live_file.read_bytes() if live_file.is_file() else None
        live_hash = sha256(live) if live is not None else ABSENT
        # also_live_sha256: other live versions the file is KNOWN to be in (measured on the machine), e.g. a hand patch that no commit holds
        accepted_live = {str(entry["live_sha256"]), *map(str, entry.get("also_live_sha256") or []), *after_bundle_hashes(repo, commit, entry)}
        if live_hash == entry["new_sha256"]:
            state = "already_loaded"
        elif live_hash in accepted_live:
            state = "will_change" if live is not None else "will_add"
        else:
            problems.append(f"{path}: live file is neither the expected live version nor the new one: live {live_hash}, "
                            f"expected live {' or '.join(sorted(accepted_live))}, new {entry['new_sha256']}. Someone loaded something else; nothing changed")
            continue
        steps.append({"path": path, "state": state, "new": new, "py": path.endswith(".py"), "entry": entry})
    return {"steps": steps, "problems": problems}


def render(manifest: Mapping[str, Any], result: Mapping[str, Any]) -> str:
    lines = [f"load bundle {manifest['name']}  (betting_change={manifest['betting_change']})"]
    for s in result["steps"]:
        mark = {"will_change": "CHANGE ", "will_add": "ADD    ", "already_loaded": "same   "}[s["state"]]
        entry = s["entry"]
        extra = ""
        if s["py"]:
            extra = (f"\n      WORKER-IMPORTED by {', '.join(entry['worker_roles'])}: {entry['worker_reason']}\n      proof: {entry['worker_test']}"
                     if entry.get("worker_imported") else "   [.py; no worker imports it]")
        lines.append(f"  {mark}{s['path']}  ({len(s['new'])} bytes){extra}")
    lines += [f"  REFUSED: {p}" for p in result["problems"]]
    return "\n".join(lines)


def apply(steps: list[Mapping[str, Any]], live_root: Path, backup_dir: Path) -> list[tuple[str, bool]]:
    """Copy each file that changes. On ANY failure restore everything touched so far and re-raise. Returns [(path, existed_before)]."""
    touched: list[tuple[str, bool]] = []
    try:
        for s in steps:
            if s["state"] == "already_loaded":
                continue
            target = live_root / s["path"]
            existed = target.is_file()
            if existed:
                backup = backup_dir / s["path"]
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, backup)
            touched.append((s["path"], existed))
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".load-tmp")
            tmp.write_bytes(s["new"])
            os.replace(tmp, target)
    except BaseException:
        rollback(touched, live_root, backup_dir)
        raise
    return touched


def rollback(touched: list[tuple[str, bool]], live_root: Path, backup_dir: Path) -> None:
    for path, existed in reversed(touched):
        target = live_root / path
        try:
            target.with_name(target.name + ".load-tmp").unlink()
        except FileNotFoundError:
            pass
        if existed:
            shutil.copy2(backup_dir / path, target)
        else:
            try:
                target.unlink()
            except FileNotFoundError:
                pass


# ---------------------------------------------------------------------------------------------- CI and preflight

def job_states(commit: str, fetch_json: Callable[[str], Any]) -> dict[str, str]:
    """{job name: 'success' | 'running' | other conclusion} for the jobs GitHub has on exactly `commit`. 'success' wins over an older failure."""
    states: dict[str, str] = {}
    for run in fetch_json(f"actions/runs?head_sha={commit}").get("workflow_runs", []):
        for job in fetch_json(f"actions/runs/{run['id']}/jobs").get("jobs", []):
            state = "success" if job.get("conclusion") == "success" else (str(job.get("conclusion")) if job.get("conclusion") else "running")
            if states.get(str(job.get("name"))) != "success":
                states[str(job.get("name"))] = state
    return states


def green_jobs(commit: str, fetch_json: Callable[[str], Any]) -> set[str]:
    return {name for name, state in job_states(commit, fetch_json).items() if state == "success"}


def _need(states: Mapping[str, str], names: tuple[str, ...], commit: str, what: str) -> None:
    if any(states.get(n) == "success" for n in names):
        return
    running = [n for n in names if states.get(n) == "running"]
    if running:
        raise LoadRefused(f"{what} is still running on {commit[:9]} ({', '.join(running)}). Wait for it to finish (25-35 minutes after the merge); nothing was changed")
    raise LoadRefused(f"no green {' or '.join(names)} job on {commit[:9]} ({what}); found: {dict(states) or 'no CI jobs at all'}")


def github_json(url_path: str, repo_slug: str = "mostgood1/Syndicate") -> Any:
    request = urllib.request.Request(f"https://api.github.com/repos/{repo_slug}/{url_path}", headers={"User-Agent": "syndicate-laptop-load"})
    with urllib.request.urlopen(request, timeout=30) as response:   # nosec: fixed host
        return json.loads(response.read().decode())


def preflight(repo: Path, commit_arg: str, fetch_json: Callable[[str], Any] = github_json) -> tuple[str, dict[str, Any]]:
    git(repo, "fetch", "-q", "origin", "main")
    commit = git(repo, "rev-parse", f"{commit_arg}^{{commit}}").decode().strip()
    if not is_ancestor(repo, commit, "origin/main"):
        raise LoadRefused(f"{commit[:9]} is not on origin/main")
    manifest = read_manifest(repo, commit)
    states = job_states(commit, fetch_json)
    _need(states, FULL_JOBS, commit, "the full suite on main's tree")
    _need(states, (TREE_JOB,), commit, "the full suite on the assembled tree")
    for base in {str(manifest["base_commit"]), *map(str, (manifest.get("overlays") or {}).values())}:
        if not is_ancestor(repo, base, "origin/main"):
            raise LoadRefused(f"live-state commit {base[:9]} is not on origin/main")
    return commit, manifest


# ---------------------------------------------------------------------------------------------- author side

def build_manifest(repo: Path, commit: str, name: str, paths: list[str], base_commit: str, overlays: Mapping[str, str],
                   betting_change: bool, worker_notes: Mapping[str, Mapping[str, str]], after_bundle: str = "") -> dict[str, Any]:
    """Hashes come from git. `commit` is where the new bytes are taken from (a branch tip is fine: the bytes are then COMMITTED into the
    bundle, so what is reviewed is the bundle). A worker-imported .py needs worker_notes[path] = {reason, test}."""
    files: list[dict[str, Any]] = []
    scratch = Path(os.environ.get("TMPDIR", "/tmp")) / f"lm-build-{commit[:8]}"
    shutil.rmtree(scratch, ignore_errors=True)
    scratch.mkdir(parents=True)
    try:
        archive = subprocess.run(["git", "-C", str(repo), "archive", commit, "scripts", "syndicate"], capture_output=True, check=True)
        subprocess.run(["tar", "-x", "-C", str(scratch)], input=archive.stdout, check=True)
        closure = worker_closure(scratch)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    for path in paths:
        new = blob(repo, commit, path)
        if new is None:
            raise LoadRefused(f"{path} is not at {commit[:8]}")
        old = blob(repo, overlays.get(path, base_commit), path)
        entry: dict[str, Any] = {"path": path, "new_sha256": sha256(new), "live_sha256": sha256(old) if old is not None else ABSENT}
        if after_bundle:
            other = json.loads((blob(repo, commit, f"{bundle_dir(after_bundle)}/manifest.json") or b"{}").decode("utf-8") or "{}")
            if any(f.get("path") == path for f in other.get("files", [])):
                entry["after_bundles"] = [after_bundle]
        if path.endswith(".py"):
            entry["worker_imported"] = path in closure
            if path in closure:
                note = worker_notes.get(path) or {}
                entry.update(worker_roles=sorted(closure[path]), worker_reason=note.get("reason", ""), worker_test=note.get("test", ""))
        files.append(entry)
    return {"name": name, "base_commit": base_commit, "overlays": dict(overlays), "betting_change": betting_change, "files": files}


def write_bundle(repo: Path, commit: str, manifest: Mapping[str, Any], out_root: Path, test_paths: Iterable[str] = ()) -> None:
    root = out_root / bundle_dir(str(manifest["name"]))
    for entry in manifest["files"]:
        target = root / "files" / (entry["path"] + BUNDLE_SUFFIX)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob(repo, commit, entry["path"]) or b"")
    for path in test_paths:
        target = root / "tests" / (path + BUNDLE_SUFFIX)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(blob(repo, commit, path) or b"")
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


# ---------------------------------------------------------------------------------------------- the load

def load(commit_arg: str, *, home: Path, dry_run: bool, repo: Optional[Path] = None, live_root: Optional[Path] = None,
         ask: Callable[[str], str] = input, reload_web: Optional[Callable[[], None]] = None,
         health: Optional[Callable[[], list[str]]] = None, now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.timezone.utc),
         fetch_json: Callable[[str], Any] = github_json, tty_required: bool = True) -> str:
    repo = repo or home / "load_repo"
    live_root = live_root or home / "Syndicate"
    if tty_required and not dry_run and not sys.stdin.isatty():
        raise LoadRefused("a load needs a person at a terminal")
    lock = open(home / ".syndicate-load.lock", "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise LoadRefused("another load is running")
    commit, manifest = preflight(repo, commit_arg, fetch_json)
    scratch = home / "load_scratch"
    shutil.rmtree(scratch, ignore_errors=True)
    try:
        assemble(repo, commit, manifest, scratch)
        wrong = worker_declaration_errors(manifest, worker_closure(scratch))
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    result = plan(repo, commit, manifest, live_root)
    result["problems"].extend(wrong)
    text = render(manifest, result)
    print(text)
    if result["problems"]:
        raise LoadRefused("the load is refused; nothing was changed")
    if dry_run:
        return "dry run: nothing changed"
    if ask(f"Type the first 8 characters of the commit ({commit[:8]}): ").strip() != commit[:8]:
        raise LoadRefused("confirmation did not match; nothing was changed")
    if any(s["py"] and s["state"] != "already_loaded" for s in result["steps"]):
        if ask("Python changes. Type LOAD YES to continue: ").strip() != "LOAD YES":
            raise LoadRefused("LOAD YES not given; nothing was changed")
    stamp = now().strftime("%Y%m%dT%H%M%SZ")
    backup_dir = home / "load_backups" / stamp
    backup_dir.mkdir(parents=True, exist_ok=True)
    touched: list[tuple[str, bool]] = []
    problem = ""
    try:
        touched = apply(result["steps"], live_root, backup_dir)
        if touched and reload_web is not None:
            reload_web()
        failures = health() if health is not None else []
        if failures:
            problem = "health check failed: " + "; ".join(failures)
    except Exception as exc:   # a failed copy already rolled itself back inside apply()
        problem = f"{type(exc).__name__}: {exc}"
    if problem:
        rollback(touched, live_root, backup_dir)
        if touched and reload_web is not None:
            try:
                reload_web()
            except Exception:
                problem += " (the second reload also failed: look at the web log)"
        receipt = home / "load_receipts" / f"{stamp}-ROLLED-BACK.md"
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.write_text(f"# Load {manifest['name']} {commit}\n\nROLLED BACK: {problem}\n\n{text}\n")
        raise LoadRefused(f"{problem}. Everything was restored. Receipt: {receipt}")
    receipt = home / "load_receipts" / f"{stamp}.md"
    receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt.write_text(f"# Load {manifest['name']} {commit}\n\nbetting_change: {manifest['betting_change']}\nfiles changed: {len(touched)}\n\n{text}\n")
    with open(home / ".deployed_commit_log", "a") as handle:
        handle.write(f"{stamp} {commit} bundle {manifest['name']}\n")
    return f"loaded {len(touched)} file(s); receipt {receipt}"


def real_reload(home: Path) -> None:
    subprocess.run([str(home / "venv/bin/python"), str(home / "Syndicate/scripts/local_production.py"), "reload-web"], check=True, timeout=300)


def _admin_token(home: Path) -> str:
    """The ops token, for the page check when the whole-site sign-in is on. Env first, then the fleet's env file.
    NEVER printed or logged. Empty when not found (the check then sends no token, as before)."""
    for key in ("ADMIN_TOKEN", "SYNDICATE_ADMIN_TOKEN"):
        if os.environ.get(key, "").strip():
            return os.environ[key].strip()
    try:
        for line in (home / "syndicate-prod/local_production.env").read_text(errors="replace").splitlines():
            if line.startswith(("ADMIN_TOKEN=", "SYNDICATE_ADMIN_TOKEN=")):
                return line.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    return ""


def real_health(home: Path, base: str = "http://127.0.0.1:10000") -> Callable[[], list[str]]:
    log = home / "syndicate-prod/logs/web.log"

    def tracebacks() -> int:
        try:
            return "\n".join(log.read_text(errors="replace").splitlines()[-2000:]).count("Traceback")
        except OSError:
            return 0

    before = tracebacks()

    def check() -> list[str]:
        failures: list[str] = []
        token = _admin_token(home)
        for page in PAGES:
            try:
                req = urllib.request.Request(base + page, headers={"X-Admin-Token": token} if token else {})
                with urllib.request.urlopen(req, timeout=60) as response:   # nosec: loopback
                    if response.status != 200:
                        failures.append(f"{page} {response.status}")
                    elif "/site/login" in str(response.geturl()) and page != "/site/login":
                        # With the sign-in on, a redirect to it ends in 200 too: a broken page would pass.
                        failures.append(f"{page} redirected to sign-in (no token?)")
            except Exception as exc:
                failures.append(f"{page} {type(exc).__name__}")
        if tracebacks() > before:
            failures.append("new Traceback in the web log")
        return failures

    return check


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "load"):
        sub.add_parser(name).add_argument("commit")
    b = sub.add_parser("build")
    b.add_argument("--repo", default=".")
    b.add_argument("--commit", required=True, help="where the new bytes are read")
    b.add_argument("--name", required=True)
    b.add_argument("--base-commit", required=True)
    b.add_argument("--overlay", action="append", default=[], metavar="PATH=COMMIT")
    b.add_argument("--worker-note", action="append", default=[], metavar="PATH=REASON|TEST")
    b.add_argument("--test", action="append", default=[], help="a tests/ path to carry for the assembled-tree CI")
    b.add_argument("--betting-change", action="store_true")
    b.add_argument("--after-bundle", default="", help="an earlier bundle whose bytes may already be live for the files both change")
    b.add_argument("--out", required=True, help="repo root to write loads/<name>/ into")
    b.add_argument("paths", nargs="+")
    a = sub.add_parser("assemble")
    a.add_argument("--repo", default=".")
    a.add_argument("--without-data", action="store_true", help="leave out data/, reports/, vendor/ (a quick local check only; CI assembles everything)")
    a.add_argument("commit")
    a.add_argument("dest")
    args = parser.parse_args(argv)
    try:
        if args.cmd in ("plan", "load"):
            home = Path.home()
            if args.cmd == "load" and (os.geteuid() == 0 or os.environ.get("USER") != "mostgood"):
                raise LoadRefused("run as the app user (mostgood), not root")
            print(load(args.commit, home=home, dry_run=args.cmd == "plan", reload_web=lambda: real_reload(home), health=real_health(home)))
        elif args.cmd == "build":
            repo = Path(args.repo)
            notes = {k: dict(zip(("reason", "test"), v.split("|", 1))) for k, v in (i.split("=", 1) for i in args.worker_note)}
            manifest = build_manifest(repo, args.commit, args.name, args.paths, args.base_commit,
                                      dict(i.split("=", 1) for i in args.overlay), args.betting_change, notes, args.after_bundle)
            write_bundle(repo, args.commit, manifest, Path(args.out), args.test)
            print(json.dumps(manifest, indent=2))
        elif args.cmd == "assemble":
            repo = Path(args.repo)
            commit = git(repo, "rev-parse", f"{args.commit}^{{commit}}").decode().strip()
            assemble(repo, commit, read_manifest(repo, commit), Path(args.dest), args.without_data)
            print(f"assembled tree in {args.dest}")
    except LoadRefused as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
