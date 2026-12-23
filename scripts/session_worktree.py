"""One worktree per session, so `git add` stops being a global mutation.

THE PROBLEM THIS REMOVES. Every session shares one working tree and one git
index. `git add` writes that index for everybody, which is the root of a whole
family of incidents this repo has already paid for:

  * 4,993 staged deletions sat in the shared index while the working tree
    matched HEAD -- a bare `git commit` from ANY session would have un-shipped
    six files of `ask_the_syndicate` M1 work without touching one file on disk.
    `commit-guard.py` exists solely to catch this.
  * Hours later the same index staged the deletion of the ONLY copy of the
    pre-collapse ledger, plus truncations of two more files. Caught by
    inspection, not by any guard.
  * 2026-08-18: a working copy of `todo.md` would have dropped five open items
    (`#448`, `#449`, `#454`, `#455`, `#456`) to zero copies. Caught by a diff
    that was only run because something else looked odd.

Every one of those is the same bug: two sessions, one index. Git already solved
it -- `git worktree` gives each checkout its OWN index at
`.git/worktrees/<name>/index`. With a worktree per session, `git add -A` is
safe, cross-session staging accidents are structurally impossible rather than
caught by review, and `commit-guard.py` becomes belt-and-braces instead of the
only thing standing between a tidy and a silent revert.

THE COST, MEASURED, AND WHY IT IS SMALLER THAN IT LOOKS. Worktrees SHARE the
object store: the 1.83 GiB pack is not copied. The per-worktree cost is the
checkout alone. And 34,690 of 37,745 tracked files -- 92% -- are under `data/`,
which `CLAUDE.md` calls a cold-start safety net and "a lossy mirror", explicitly
NOT what production computed. So the default here excludes it: ~3,000 files
instead of ~37,700.

That exclusion is not only a size trick. It removes, structurally, the error
this repo keeps making -- drawing a conclusion about production from a local
`data/` tree of unknown vintage. A session that needs the mirror asks for it
with `--with-data` and thereby says so out loud.

    python scripts/session_worktree.py open --lane my-lane
    python scripts/session_worktree.py list
    python scripts/session_worktree.py land --lane my-lane --dry-run
    python scripts/session_worktree.py close --lane my-lane
    python scripts/session_worktree.py prune             # --apply to delete

STATUS: PROTOTYPE. `land` changes what is shared: against a GitHub origin it pushes a branch, opens a PR, waits
for its checks and merges it (main is protected, 2026-12-23); against any other origin it pushes `main`. It lands LEDGER paths only (`.syndicate/`, `docs/`, `reports/`) and
refuses code, which goes through a PR (`--allow-code \"<reason>\"` is the break-glass); it refuses on a dirty tree and prints what it would do
under `--dry-run`. It REPORTS the ledger checkers rather than gating on them --
see `_run_checkers`. `close` deletes only its own worktree's record. `prune`
deletes other stale admin dirs under `.git/worktrees/` and is a dry run unless
given `--apply`.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROOT = Path(os.environ.get("SYNDICATE_SESSION_ROOT") or r"C:/tmp/syndicate-sessions")
BRANCH_PREFIX = "session/"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,60}$")

# Everything except the artifact mirror. Non-cone mode: `/*` takes the root,
# `!/data/` drops the 34,690-file tree under it.
SPARSE_PATTERNS = ("/*", "!/data/")

# `--with-test-data`: the mirror MINUS its four heaviest leaves.
#
# WHY THIS EXISTS. The default worktree has no `data/`, and **92 tests fail
# there for that reason alone** -- measured 2026-09-03, holding data constant
# and varying only its presence. They are not broken: their SUBJECT is the
# data. `test_ncaaf_team_registry_reachability` says so itself -- "a value
# assertion over a fixture cannot catch either; the fixture is the thing that
# lied" -- and stubbing them would recreate the vacuous-pass defect this repo
# has already paid for. Skipping the modules instead would drop **601 passing
# tests**, 353 of them in `test_archives.py`, the file CI runs. The tests are
# right; the ENVIRONMENT was wrong.
#
# `SYNDICATE_DATA_ROOT` does NOT solve it. Nine of these read
# `REPO_ROOT/data/...` directly and ignore the variable entirely, which is why
# they stayed invisible to a differential built on that env var. Only a real
# checkout reaches them.
#
# MEASURED, both numbers from this tree:
#     full mirror            34,690 files / 3,547.5 MB
#     with these exclusions   6,013 files / 2,071.2 MB
# and the 24 files that carried all 118 sweep failures go to
# **1,031 passed, 0 failed**.
#
# THE EXCLUSIONS ARE THE FOUR BIGGEST LEAVES, none of which any test opened:
#     source_artifacts/data/cache            27,287 files / 833.1 MB
#     source_artifacts/data/daily_pitcher_props  720 files / 283.3 MB
#     source_artifacts/data/daily_hitter_props   709 files / 282.7 MB
#     data/daily/ladders                          17 files / 221.0 MB
# `source_artifacts/data/daily` (1,977 files / 903.3 MB) is deliberately KEPT:
# `test_archives.py` opens 26 of its `daily_summary_*.json`, and they are
# date-stamped, so a narrower pattern would rot as the mirror advances.
#
# STILL OPT-IN, not the default. 2 GB per worktree across 20+ concurrent
# worktrees is real disk, and most sessions never run these tests. Ask for it
# when you intend to.
SPARSE_PATTERNS_TEST_DATA = (
    "/*",
    "!/data/mlb_source/source_artifacts/data/cache/",
    "!/data/mlb_source/source_artifacts/data/daily_pitcher_props/",
    "!/data/mlb_source/source_artifacts/data/daily_hitter_props/",
    "!/data/mlb_source/data/daily/ladders/",
)


def git(*args, cwd: Path | None = None, check: bool = False,
        input: str | None = None) -> subprocess.CompletedProcess:
    # UTF-8, not the locale: git emits UTF-8, and the cp1252 default has no
    # mapping for 0x9D -- the last byte of a right double quote -- so a single
    # curly quote in a commit subject would raise UnicodeDecodeError here.
    result = subprocess.run(["git", *args], cwd=str(cwd or REPO_ROOT), input=input,
                            capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=900)
    if check and result.returncode != 0:
        sys.stderr.write((result.stderr or result.stdout).strip() + "\n")
        raise SystemExit(f"FATAL: git {' '.join(args)} failed ({result.returncode})")
    return result


def _slug(value: str) -> str:
    if not SLUG_RE.match(value):
        raise SystemExit(f"FATAL: '{value}' is not a lane slug (lowercase, digits, hyphens)")
    return value


def _path_for(slug: str, root: Path) -> Path:
    return root / slug


def _worktrees() -> list[dict]:
    """Parse `git worktree list --porcelain` into records."""
    out, records, current = git("worktree", "list", "--porcelain").stdout, [], {}
    for line in out.splitlines():
        if not line.strip():
            if current:
                records.append(current)
                current = {}
            continue
        key, _, value = line.partition(" ")
        current[key] = value
    if current:
        records.append(current)
    return records


def _session_worktrees() -> list[dict]:
    return [w for w in _worktrees()
            if w.get("branch", "").startswith("refs/heads/" + BRANCH_PREFIX)]


def cmd_open(args) -> int:
    slug = _slug(args.lane)
    path, branch = _path_for(slug, args.root), BRANCH_PREFIX + slug

    if path.exists():
        print(f"already exists: {path}\n  cd {path}")
        return 0

    print("fetching origin ...")
    git("fetch", "origin", check=True)

    exists = git("rev-parse", "--verify", "--quiet", branch).returncode == 0
    path.parent.mkdir(parents=True, exist_ok=True)

    add = ["worktree", "add", "--no-checkout", str(path)]
    add += [branch] if exists else ["-b", branch, "origin/main"]
    git(*add, check=True)

    if not args.with_data:
        # Non-cone: cone mode cannot express "everything except this directory".
        git("sparse-checkout", "init", "--no-cone", cwd=path, check=True)
        patterns = SPARSE_PATTERNS_TEST_DATA if args.with_test_data else SPARSE_PATTERNS
        git("sparse-checkout", "set", *patterns, cwd=path, check=True)
    git("checkout", cwd=path, check=True)

    # `ls-files` lists the INDEX, which sparse-checkout does not shrink -- it
    # reported 37,745 while 3,055 files were on disk. `-t` tags each entry: H =
    # present, S = skipped by sparse-checkout. Count what actually exists.
    tagged = git("ls-files", "-t", cwd=path).stdout.splitlines()
    count = sum(1 for line in tagged if line.startswith("H "))
    skipped = sum(1 for line in tagged if line.startswith("S "))
    print(f"\nworktree ready   {path}")
    print(f"branch           {branch}" + ("" if exists else "  (new, from origin/main)"))
    print(f"files on disk    {count:,}"
          + (f"   ({skipped:,} skipped -- data/ excluded)" if skipped else ""))
    print(f"index            its own -- `git add` here touches no other session")
    if args.with_test_data and not args.with_data:
        print("\nNOTE: data/ is present MINUS its four heaviest leaves (cache,")
        print("daily_pitcher_props, daily_hitter_props, ladders) -- ~6,013 files /")
        print("~2.1 GB against the full mirror's 34,690 / 3.5 GB. This is what the 92")
        print("data-dependent tests need; without it they fail for the environment")
        print("rather than for a defect. It is still a LOSSY MIRROR and never")
        print("evidence about production -- check Render before diagnosing a gap.")
    elif not args.with_data:
        print("\nNOTE: data/ is absent by design. It is a lossy mirror, never evidence")
        print("about production. Re-run with --with-data if you genuinely need it.")
        print("**92 tests fail in this tree for that absence alone** -- they are not")
        print("broken. `--with-test-data` provisions what they read (~2.1 GB).")
    print(f"\n  cd {path}")
    return 0


def _lane_claims(slug: str) -> set[str]:
    """Paths `lanes.md` says this lane holds, via lane-guard's own parser.

    Reusing the hook rather than re-parsing: it is what actually enforces claims,
    and a second parser that disagreed would hand a session the wrong file list
    at exactly the moment it is deciding what to commit.
    """
    import importlib.util
    guard_path = REPO_ROOT / ".claude" / "hooks" / "lane-guard.py"
    spec = importlib.util.spec_from_file_location("lane_guard_adopt", guard_path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except SystemExit:
        pass                                   # it is a hook: importing runs it
    if not hasattr(module, "_claims"):
        return set()
    lanes = (REPO_ROOT / ".syndicate" / "lanes.md").read_text(encoding="utf-8-sig")
    return {p for s, p in module._claims(lanes) if s == slug}


def cmd_adopt(args) -> int:
    """What is uncommitted in the PRIMARY tree that belongs to this lane.

    THE MIGRATION HAZARD THIS EXISTS FOR. Moving to per-session worktrees does
    not carry the primary tree's uncommitted work with it. Measured 2026-08-18 at
    adoption: 47 modified tracked files there, including real code from at least
    two lanes -- NHL hockeysim (`loaders.py`, `projection.py`,
    `test_hockeysim_loaders.py`) and the MLB/NBA/WNBA vendor trees -- plus new
    untracked files. A session that opens a fresh worktree and carries on leaves
    all of it behind, in a tree everyone has agreed to stop looking at.

    So: land your files from the primary tree FIRST, then open a worktree. This
    lists what is yours by lane claim, and says plainly that it cannot see
    untracked files or work your lane never declared.
    """
    slug = _slug(args.lane)
    claims = _lane_claims(slug)
    dirty = [l[3:] for l in git("status", "--porcelain").stdout.splitlines() if l[:2] != "??"]
    untracked = [l[3:] for l in git("status", "--porcelain").stdout.splitlines() if l[:2] == "??"]

    def owned(path):
        rel = path.replace("\\", "/").strip('"')
        return any(rel == c or rel.endswith("/" + c) or c.endswith("/" + rel) for c in claims)

    mine = sorted(p for p in dirty if owned(p))
    others = len(dirty) - len(mine)

    print(f"lane {slug}: {len(claims)} claimed path(s) in lanes.md")
    print(f"primary tree: {len(dirty)} modified, {len(untracked)} untracked\n")
    if mine:
        print(f"YOURS by lane claim ({len(mine)}) -- land these before you move:")
        for p in mine:
            print(f"  {p}")
        print("\n  git add " + " ".join(mine[:6]) + (" ..." if len(mine) > 6 else ""))
        print("  git commit      # then: session_worktree.py open --lane " + slug)
    else:
        print("nothing modified in the primary tree matches this lane's claims.")
    print(f"\n{others} modified path(s) belong to other lanes or no lane. NOT yours to commit.")
    print(f"{len(untracked)} untracked path(s) are INVISIBLE to this check -- a new file")
    print("your lane never declared in `Files:` cannot be matched to you. Check")
    print("`git status --porcelain` yourself before concluding you are done.")
    return 0


def cmd_list(args) -> int:
    sessions = _session_worktrees()
    if not sessions:
        print("no session worktrees")
        return 0
    print(f"{'lane':<32} {'ahead':>5} {'behind':>6} {'dirty':>5}  path")
    for w in sessions:
        path = Path(w["worktree"])
        branch = w.get("branch", "").replace("refs/heads/", "")
        lane = branch[len(BRANCH_PREFIX):]
        counts = git("rev-list", "--left-right", "--count", f"origin/main...{branch}").stdout.split()
        behind, ahead = (counts + ["?", "?"])[:2]
        dirty = len(git("status", "--porcelain", cwd=path).stdout.splitlines()) if path.exists() else "?"
        print(f"{lane:<32} {ahead:>5} {behind:>6} {dirty:>5}  {path}")
    return 0


def _run_checkers(cwd: Path) -> None:
    """Report ledger coherence. REPORTS, does not gate -- deliberately.

    Both checkers exit non-zero on the repo TODAY (6 duplicated todo ids, 7
    duplicated OPEN lanes, 3 lanes open-and-filed). Gating `land` on them would
    block every session on day one over damage they did not cause, and a gate
    that blocks all work is removed within the afternoon. Report, name the tool,
    let the human decide.
    """
    duplicated: list = []
    for script, label in ((("scripts/lane_identity_check.py",), "lanes"),
                          (("scripts/todo_id_reconcile.py", "--no-history"), "todo ids")):
        result = subprocess.run([sys.executable, *script], cwd=str(cwd),
                                capture_output=True, text=True, timeout=900)
        state = "clean" if result.returncode == 0 else "PROBLEMS"
        print(f"  ledger/{label:<9} {state}"
              + ("" if result.returncode == 0 else f"   (run {script[0]})"))

        # A DUPLICATE TODO ID BLOCKS THE PUSH. Everything else here still only
        # reports, deliberately -- see this function's own docstring.
        #
        # WHY THIS ONE IS DIFFERENT, measured 2026-08-26. `#581` was declared
        # twice about half an hour apart by `mlb-chip-live-state` and
        # `open-bet-live-status`. The reconciler CAUGHT it and exited 1, this
        # function printed `PROBLEMS`, and land pushed anyway. **Both sessions
        # then read that warning and dismissed it, independently**, because the
        # unfiltered reconciler prints twelve lines of ancient `#65`-`#81` noise
        # and a real finding arrives in the same format inside the same block.
        # A warning that is usually nothing gets trained out -- the same
        # argument the resting-orders banner won on. The list's own rule is
        # that ids are stable and never reused, and nothing was enforcing it.
        #
        # ASKED VIA `--json`, NOT BY TRUSTING THE EXIT CODE. With
        # `--no-history` the universe is built only from the two files, so
        # `missing` is empty by construction and exit 1 does currently mean
        # duplicates -- but that is a property of today's implementation, not a
        # contract, and a future check that also exits 1 must not silently
        # start blocking every session's push.
        if label == "todo ids" and result.returncode != 0:
            probe = subprocess.run(
                [sys.executable, "scripts/todo_id_reconcile.py", "--no-history", "--json"],
                cwd=str(cwd), capture_output=True, text=True, timeout=900,
            )
            try:
                duplicated = json.loads(probe.stdout).get("duplicated_in_todo") or []
            except Exception:
                # Unreadable means UNKNOWN, and unknown does not block -- a
                # broken probe must not become an outage for every session.
                duplicated = []
    return duplicated


def _carries_lane(tree: Path, slug: str) -> bool:
    """Does `tree`'s `.syndicate/lanes.md` hold a block headed `### <slug> `?"""
    try:
        text = (tree / ".syndicate" / "lanes.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return re.search(rf"^###\s+{re.escape(slug)}\s", text, re.M) is not None


def _land_target(slug: str, root: Path, cwd: Path | None = None) -> tuple[Path, str]:
    """The (worktree, branch) that `land --lane <slug>` pushes.

    A worktree is named after the lane that OPENED it, but a session can open a
    second lane inside it. `land` used to accept only `<root>/<slug>`, so the
    second lane could be landed only under the first lane's name. Measured
    2026-09-28: `land --lane lane-open-marker-primary-tree` -> `FATAL: no
    worktree at .../lane-open-marker-primary-tree`, from inside the worktree
    that held that lane's commit.

    Order: `<root>/<slug>` if it exists (unchanged). Otherwise, the session
    worktrees whose `lanes.md` carries a `### <slug> ` block. The one containing
    `cwd` wins, because that is the session running `land`. Exactly one
    candidate is used. Several with none containing `cwd` REFUSE, because every
    worktree rebased after the lane reached main carries its block, and
    guessing among them would push someone else's branch.
    """
    path = _path_for(slug, root)
    if path.exists():
        return path, BRANCH_PREFIX + slug
    here = (cwd or Path.cwd()).resolve()
    candidates = []
    for w in _session_worktrees():
        tree = Path(w.get("worktree", "")).resolve()
        if _carries_lane(tree, slug):
            candidates.append((tree, w["branch"][len("refs/heads/"):]))
    for tree, branch in candidates:
        if here == tree or tree in here.parents:
            return tree, branch
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise SystemExit(f"FATAL: no worktree at {path}, and no session worktree's "
                         f".syndicate/lanes.md carries lane '{slug}' -- open it first")
    names = ", ".join(str(t) for t, _ in candidates)
    raise SystemExit(f"FATAL: lane '{slug}' is in {len(candidates)} session worktrees "
                     f"({names}). Run land from inside the one to push, or pass "
                     f"that worktree's own lane name.")


# What `land` may push straight to main: the ledger, findings and docs, and generated reports. Anything else is
# CODE (or tests, scripts, templates, workflows, config) and reaches main through a PR and its checks.
LANDABLE_PREFIXES = (".syndicate/", "docs/", "reports/")


def _paths_outside_the_ledger(path: Path, branch: str) -> list[str]:
    """Files the branch changes against origin/main that are not under LANDABLE_PREFIXES."""
    out = git("diff", "--name-only", f"origin/main...{branch}", cwd=path).stdout.splitlines()
    return sorted(f for f in out if f and not f.startswith(LANDABLE_PREFIXES))


# main is protected (ruleset "Protect Main", 2026-12-23): changes reach it through a pull request only, with no bypass.
# So against a GitHub origin `land` pushes a branch, opens a PR, waits for its checks and merges it. A ledger-only PR
# runs only the cheap `plan` + `test` jobs (scripts/ci_select_tests.py). Against any other origin (a local or test
# remote, no ruleset) it still pushes `branch:main`.
_OK_CONCLUSIONS = {"success", "skipped", "neutral"}


def _github_slug(path: Path) -> str:
    url = git("remote", "get-url", "origin", cwd=path).stdout.strip()
    m = re.search(r"github\.com[:/]+([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return m.group(1) if m else ""


def _gh(*args: str, stdin: str | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(["gh", "api", *args], capture_output=True, text=True, input=stdin, timeout=120)
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(args, 127, "", str(exc))


def _land_by_pull_request(path: Path, branch: str, slug: str, repo: str, wait_minutes: int) -> int:
    import time
    head = git("rev-parse", "HEAD", cwd=path).stdout.strip()
    pr_branch = f"claude/land-{slug}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    push = git("push", "origin", f"{branch}:refs/heads/{pr_branch}", cwd=path)
    if push.returncode != 0:
        print("\nPUSH OF THE PR BRANCH FAILED")
        print((push.stderr or push.stdout).strip()[:400])
        return 1
    subject = git("log", "-1", "--format=%s", cwd=path).stdout.strip()[:120]
    body = (f"Ledger land from lane `{slug}` (session_worktree.py land). Opened and merged by the tool once its "
            f"checks pass; main is protected, so this is the only way in.")
    made = _gh("-X", "POST", f"repos/{repo}/pulls", "-f", f"title=land: {subject}", "-f", f"head={pr_branch}",
               "-f", "base=main", "-f", f"body={body}", "--jq", ".number")
    if made.returncode != 0 or not made.stdout.strip().isdigit():
        print(f"\nCOULD NOT OPEN THE PR (is `gh` signed in?). The branch is pushed: {pr_branch}")
        print((made.stderr or made.stdout).strip()[:300])
        return 1
    number = made.stdout.strip()
    print(f"opened PR {number} from {pr_branch}; waiting up to {wait_minutes} min for its checks")
    deadline = time.time() + wait_minutes * 60
    while True:
        runs = _gh(f"repos/{repo}/commits/{head}/check-runs", "--jq",
                   '[.check_runs[]|[.name,.status,(.conclusion//"")]]')
        rows = json.loads(runs.stdout) if runs.returncode == 0 and runs.stdout.strip() else []
        if rows and all(r[1] == "completed" for r in rows):
            bad = [r for r in rows if r[2] not in _OK_CONCLUSIONS]
            if bad:
                print(f"\nCHECKS FAILED on PR {number}: " + ", ".join(f"{r[0]}={r[2]}" for r in bad))
                print("Not merged. Fix on the PR branch, or close the PR.")
                return 1
            break
        if time.time() > deadline:
            print(f"\nSTILL WAITING on PR {number}; not merged. Re-run `land` or merge it when its checks are green.")
            return 1
        time.sleep(20)
    merged = _gh("-X", "PUT", f"repos/{repo}/pulls/{number}/merge", "-f", "merge_method=squash", "-f", f"sha={head}")
    if merged.returncode != 0:
        print(f"\nMERGE REFUSED on PR {number}: {(merged.stderr or merged.stdout).strip()[:300]}")
        return 1
    git("fetch", "origin", cwd=path)
    git("reset", "--hard", "origin/main", cwd=path)       # the squash is on main; the tree was clean, so nothing is lost
    git("push", "origin", "--delete", pr_branch, cwd=path)
    print(f"\nlanded {branch} -> main through PR {number}")
    return 0


def cmd_land(args) -> int:
    slug = _slug(args.lane)
    path, branch = _land_target(slug, args.root)
    if path != _path_for(slug, args.root):
        print(f"lane '{slug}' lands from worktree {path} ({branch})")

    dirty = git("status", "--porcelain", cwd=path).stdout.splitlines()
    if dirty:
        print(f"REFUSING: {len(dirty)} uncommitted change(s) in {path}")
        for line in dirty[:10]:
            print(f"  {line}")
        print("\nCommit or discard them first. Landing a dirty tree is how a")
        print("half-finished edit reaches main under someone else's message.")
        return 1

    git("fetch", "origin", check=True)
    ahead = git("rev-list", "--count", f"origin/main..{branch}", cwd=path).stdout.strip()
    if ahead in ("", "0"):
        print(f"nothing to land -- {branch} has no commits beyond origin/main")
        return 0

    print(f"landing {ahead} commit(s) from {branch}")
    print("  rebasing onto origin/main ...")
    rebase = git("rebase", "origin/main", cwd=path)
    if rebase.returncode != 0:
        print("\nREBASE CONFLICT -- resolve it in the worktree, then re-run land:")
        print(f"  cd {path}")
        print((rebase.stdout + rebase.stderr).strip()[:600])
        return 1

    duplicated = _run_checkers(path)
    if duplicated and not args.allow_duplicate_ids:
        print("")
        print("REFUSING: a todo id is declared twice in docs/ai_context/todo.md")
        for item_id, n in duplicated:
            print(f"  #{item_id}: {n} item headers")
        print("")
        print("Ids are stable and never reused, so two items under one number make")
        print("every later reference ambiguous -- lane blocks and deploys.md entries")
        print("included. Renumber YOURS to a free id (check todo.md AND")
        print("todo_closed.md), update the lane block and any deploys.md reference,")
        print("then re-run land. If the other declaration landed first, theirs keeps")
        print("the number.")
        print("")
        print("  --allow-duplicate-ids   push anyway, if you are the one fixing it")
        return 1

    code = _paths_outside_the_ledger(path, branch)
    reason = str(getattr(args, "allow_code", "") or "").strip()
    if code and not reason:
        print("")
        print(f"REFUSING: {len(code)} path(s) outside .syndicate/, docs/ and reports/ -- that is code, and `land`")
        print("pushes straight to main with no checks (2026-12-23: a land command put runtime code and a")
        print("test fix on main unseen). Code reaches main through a pull request:")
        for f in code[:12]:
            print(f"  {f}")
        if len(code) > 12:
            print(f"  ... and {len(code) - 12} more")
        print("")
        print(f"  git push -u origin {branch}:claude/{slug}-$(date +%s)   # then open a PR from that branch")
        print("")
        print("Land only the ledger part: move the code commits to a PR branch first. Break-glass for a")
        print("revert, a risk reduction or a broken money path:")
        print("  --allow-code \"<revert | risk reduction | broken money path: why>\"   (printed and recorded)")
        return 1
    if code:
        print(f"ALLOW-CODE: pushing {len(code)} code path(s) straight to main on the stated reason: {reason}")

    if args.dry_run:
        print(f"\n--dry-run: would push {branch} -> main")
        print(git("log", "--oneline", f"origin/main..{branch}", cwd=path).stdout.rstrip())
        return 0

    if code and reason:
        # RECORD IT in the ledger, riding in the same push, so a code push straight to main cannot pass unnoticed.
        head = git("rev-parse", "--short", "HEAD", cwd=path).stdout.strip()
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%MZ")
        log = path / ".syndicate" / "land_allow_code.md"
        log.parent.mkdir(parents=True, exist_ok=True)
        # The ledger's own byte-safe reader/writer (tests/test_ledger_writers_byte_safe.py): no platform newline
        # translation, so a CRLF log stays CRLF on Windows.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from ledger_io import read_ledger, write_ledger
        if log.exists():
            text, eol = read_ledger(log)
        else:
            text, eol = ("# `session_worktree.py land --allow-code` -- code pushed straight to main\n\n"
                         "One line per use: when, lane, the head commit the code was in, the stated reason, "
                         "the code paths. Written by `land` itself.\n\n"), "\n"
        text += (f"- {stamp} lane `{slug}` head `{head}` reason: {reason} -- paths: "
                 f"{', '.join(code[:8])}{' ...' if len(code) > 8 else ''}\n")
        write_ledger(log, text, eol)
        git("add", ".syndicate/land_allow_code.md", cwd=path)
        git("commit", "-q", "-m", f"ledger: land --allow-code by lane {slug} ({head}): {reason}"[:200], cwd=path)

    repo_slug = _github_slug(path)
    if repo_slug:
        return _land_by_pull_request(path, branch, slug, repo_slug, int(getattr(args, "wait_minutes", 30) or 30))

    push = git("push", "origin", f"{branch}:main", cwd=path)
    if push.returncode != 0:
        print("\nPUSH REJECTED -- origin/main moved again. Re-run land; the rebase")
        print("is idempotent and this is expected with several sessions active.")
        print((push.stderr or push.stdout).strip()[:400])
        return 1
    print(f"\npushed {branch} -> main")
    print((push.stderr or "").strip()[-200:])
    return 0


def _main_root() -> Path:
    """The PRIMARY worktree -- the one tree `close` can never be deleting.

    `REPO_ROOT` is wherever THIS FILE lives, and sessions run their worktree's
    own copy (`py -3 C:/tmp/syndicate-sessions/<lane>/scripts/session_worktree.py
    close --lane <lane>`). There `REPO_ROOT` IS the tree being closed, and it was
    the default `cwd` of every `git()` call. Measured 2026-09-10: `close --lane
    census-rescue-0910-land` deleted the directory in its fallback, then raised
    `NotADirectoryError: [WinError 267]` on the next call and never deleted the
    branch. `git worktree list` names the main worktree first -- still true if
    `.git` is moved out of the checkout (`move_git_store.py`), where the parent
    of `--git-common-dir` would not be.
    """
    records = _worktrees()
    main = Path(records[0]["worktree"]) if records and "worktree" in records[0] else None
    if main is None or "bare" in records[0] or not main.is_dir():
        raise SystemExit("FATAL: cannot find the main worktree in `git worktree list`")
    return main


def _admin_dir(path: Path) -> Path | None:
    """`.git/worktrees/<id>` for the worktree at `path` -- read BEFORE removing it."""
    found = git("rev-parse", "--absolute-git-dir", cwd=path)
    admin = Path(found.stdout.strip()) if found.returncode == 0 else None
    return admin if admin is not None and admin.parent.name == "worktrees" else None


def _clear_readonly(root: Path) -> int:
    """Clear FILE_ATTRIBUTE_READONLY on `root` and everything under it.

    WHY. OneDrive sets READONLY on every `.git/worktrees/<id>` directory and its
    subdirectories a few minutes after git creates them -- measured 2026-09-10 on
    a fresh one: clear at +70 s, set at ~6 min; 188 of 188 admin dirs carry it.
    Windows refuses `rmdir` on a read-only directory, so git deletes the files,
    stops at the first read-only subdirectory and reports `failed to delete
    '.git/worktrees/<id>': Permission denied` -- exit 255 from `worktree remove`,
    and again from every `worktree prune`. Reproduced OUTSIDE OneDrive with the
    attribute alone. `attrib -R <dir> /S /D` does not clear it (with /S it
    matches the NAME `<dir>`, not its contents); `os.chmod(S_IWRITE)` does, and
    on POSIX it only adds owner-write. Returns how many entries had it.
    """
    cleared = 0
    for entry in (root, *root.rglob("*")):
        try:
            mode = entry.lstat().st_mode
            if not mode & stat.S_IWRITE:
                os.chmod(entry, stat.S_IMODE(mode) | stat.S_IWRITE)
                cleared += 1
        except OSError:
            continue
    return cleared


def _unlanded(branch: str, cwd: Path) -> int | None:
    """Commits on `branch` that origin/main lacks; None when git cannot say.

    Callers must treat None as NOT zero. This used to be `.stdout.strip()`, and
    a failed `rev-list` prints nothing -- so "could not count" read as "nothing
    unlanded" and the branch went with `-D`.
    """
    counted = git("rev-list", "--count", f"origin/main..{branch}", cwd=cwd)
    try:
        return int(counted.stdout.strip()) if counted.returncode == 0 else None
    except ValueError:
        return None


def _delete_branch(branch: str, main: Path, force: bool) -> int:
    """Delete `branch` only if origin/main already has every commit on it.

    Checked against origin/main explicitly rather than trusting `git branch -d`,
    whose reference is the branch's upstream when one is set and otherwise the
    HEAD of whichever tree runs it -- from the primary tree, a checkout that is
    routinely hundreds of commits behind.
    """
    if git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=main).returncode != 0:
        return 0
    unlanded = _unlanded(branch, main)
    if unlanded != 0 and not force:
        why = ("git could not count its commits" if unlanded is None
               else f"{unlanded} commit(s) not on origin/main")
        print(f"KEPT branch {branch}: {why}. Land them, or re-run with --force to discard.")
        return 1
    deleted = git("branch", "-D", branch, cwd=main)
    if deleted.returncode != 0:
        print(f"could not delete branch {branch}: {(deleted.stderr or deleted.stdout).strip()[:300]}")
        return 1
    return 0


def _own_admin_dir(path: Path, main: Path) -> Path | None:
    """The `.git/worktrees/<id>` whose `gitdir` names `path` -- for when `path` is gone.

    With the checkout deleted, `rev-parse` inside it cannot answer, so match the
    record git keeps: `gitdir` holds `<path>/.git`. A husk whose `gitdir` is
    already gone matches nothing and is left for `cmd_prune`. Nothing records
    whose it was, and a basename guess could name another tree's record.
    """
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=main)
    if common.returncode != 0:
        return None
    want = os.path.normcase(os.path.abspath(path / ".git"))
    for gitdir in (Path(common.stdout.strip()) / "worktrees").glob("*/gitdir"):
        try:
            named = gitdir.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            continue
        if named and os.path.normcase(os.path.abspath(named)) == want:
            return gitdir.parent
    return None


def _remove_own_admin(admin: Path | None) -> None:
    """Delete THIS worktree's admin dir, and nothing else under `.git/worktrees/`."""
    if admin is None or not admin.exists():
        return
    _clear_readonly(admin)
    shutil.rmtree(admin, ignore_errors=True)
    if admin.exists():
        print(f"note: could not delete this worktree's own record {admin} -- "
              "something holds a handle in it; `session_worktree.py prune` clears it later.")


def _report_stale(main: Path) -> None:
    """COUNT the stale admin dirs other worktrees left. Never delete them.

    WHY close no longer runs `git worktree prune`. A real prune is repo-global:
    it deletes EVERY record git judges stale, not this worktree's. That call came
    in with `7e8715e8a` (2026-09-10), a week before learnings.md 2026-09-17 made
    a session's `git worktree prune` FORBIDDEN, so every close by the book did
    the forbidden step. Measured 2026-11-17 and again 2026-11-18: one close's
    prune reached the same 20 other sessions' records, and only OneDrive's
    READONLY bits stopped it, with exit 0. Close now removes its own record
    (`_remove_own_admin`). The rest are `cmd_prune`'s, which holds any dir that
    is a commit's last pointer or still has a checkout folder.
    """
    dry = git("worktree", "prune", "--dry-run", "--verbose", cwd=main)
    stale = len(re.findall(r"^Removing worktrees/", dry.stdout + dry.stderr, re.M))
    if stale:
        print(f"note: {stale} stale admin dir(s) left by other worktrees -- close does not "
              "touch them; `session_worktree.py prune` says which are safe to remove.")


def cmd_close(args) -> int:
    slug = _slug(args.lane)
    path, branch = _path_for(slug, args.root), BRANCH_PREFIX + slug
    main = _main_root()                  # resolved while REPO_ROOT still exists
    if not path.exists():
        print(f"nothing to close at {path}")
        # A close that died after deleting the directory left its record and its
        # branch here.
        _remove_own_admin(_own_admin_dir(path, main))
        _report_stale(main)
        return _delete_branch(branch, main, args.force)

    here = Path.cwd().resolve()
    if here == path.resolve() or path.resolve() in here.parents:
        print(f"REFUSING: this process is running inside {path}, and Windows will not")
        print("delete a directory that is a process's working directory. Run close")
        print("from the primary tree.")
        return 1

    status = git("status", "--porcelain", cwd=path)
    dirty = status.stdout.splitlines()
    git("fetch", "origin", cwd=main)
    unlanded = _unlanded(branch, main)

    if (status.returncode != 0 or dirty or unlanded != 0) and not args.force:
        print(f"REFUSING to close {slug}:")
        if status.returncode != 0:
            print(f"  `git status` failed in {path} -- its state is unknown, not clean")
        if dirty:
            print(f"  {len(dirty)} uncommitted change(s)")
        if unlanded is None:
            print(f"  could not count {branch} against origin/main -- unknown is not zero")
        elif unlanded:
            print(f"  {unlanded} commit(s) not on origin/main")
        print("\nLand them, or pass --force to discard. Nothing here is recoverable")
        print("from another session -- this worktree's index is its own.")
        return 1

    admin = _admin_dir(path)
    if admin is not None:
        cleared = _clear_readonly(admin)
        if cleared:
            print(f"note: cleared READONLY on {cleared} entr{'y' if cleared == 1 else 'ies'} of "
                  f"{admin} -- OneDrive sets it, and git cannot delete the admin dir under it.")

    # EVERY git call from here on runs from the main worktree: this one so git's
    # own cwd is not inside the tree it is deleting (Windows refuses, exit 255,
    # and a retry exits 128 "is not a working tree"), and the ones after the
    # fallback because `path` -- possibly REPO_ROOT itself -- is gone.
    #
    # Falling back to deleting the directory and THIS worktree's own record is
    # safe because the refusal checks above have already passed: the tree is
    # clean and its commits are on origin/main, so there is nothing in it that
    # git needs. `admin` was read before the remove, so it names this tree only.
    removed = git("worktree", "remove", "--force", str(path), cwd=main)
    if removed.returncode != 0:
        shutil.rmtree(path, ignore_errors=True)
        if path.exists():
            print(f"could not delete {path} -- something is holding it open.")
            print("Close anything using it and re-run; the branch is left intact.")
            return 1
        said = (removed.stderr or removed.stdout).strip().splitlines()
        print(f"note: `git worktree remove` failed ({removed.returncode})"
              + (f": {said[-1][:200]}" if said else "")
              + "; deleted the directory and its own admin dir instead.")
    _remove_own_admin(admin or _own_admin_dir(path, main))
    _report_stale(main)
    code = _delete_branch(branch, main, args.force)
    print(f"closed {slug}" + ("" if code == 0 else " -- but its branch was KEPT (above)"))
    return code


_SHA = re.compile(r"\b[0-9a-f]{40}\b")


def _lost_commits(shas: set[str], cwd: Path) -> set[str] | None:
    """The commits in `shas` that nothing else keeps. None = could not tell.

    Kept means reachable from a ref, OR rebased onto one: `land` rebases, so a
    closed lane's reflog is full of pre-rebase SHAs whose content is on main
    under another id. A twin is a reachable commit with the same author time,
    email and subject. Measured 2026-09-10 over 122 husks: 1,461 SHAs, 413
    unreachable, 388 of those with a twin on origin/main, 25 with none.
    """
    reach = git("rev-list", "--all", cwd=cwd)
    if reach.returncode != 0:
        return None
    left = sorted(shas - set(reach.stdout.split()))
    if not left:
        return set()
    kinds = git("cat-file", "--batch-check=%(objectname) %(objecttype)", cwd=cwd,
                input="\n".join(left) + "\n")
    if kinds.returncode != 0:
        return None
    # An object that is already gone, or is not a commit, has nothing left to keep.
    commits = [line.split()[0] for line in kinds.stdout.splitlines() if line.endswith(" commit")]
    if not commits:
        return set()
    fmt = "--format=%H%x09%at%x09%ae%x09%s"
    known = git("log", "--all", fmt, cwd=cwd)
    mine = git("log", "--no-walk=unsorted", "--stdin", fmt, cwd=cwd, input="\n".join(commits) + "\n")
    if known.returncode != 0 or mine.returncode != 0:
        return None
    twins = {tuple(line.split("\t")[1:]) for line in known.stdout.splitlines()}
    return {line.split("\t")[0] for line in mine.stdout.splitlines()
            if tuple(line.split("\t")[1:]) not in twins}


def cmd_prune(args) -> int:
    """Delete the stale admin dirs `git worktree prune` wants gone and cannot remove.

    GIT decides which dirs are stale (`prune --dry-run`). This decides only
    whether deleting one could lose something: a husk's leftover `ORIG_HEAD` and
    `logs/HEAD` can be the last pointer to a commit. Git no longer counts them as
    reachability roots (405 of the 413 unreachable SHAs were outside `rev-list
    --all --reflog`), so a husk keeps the RECORD of a SHA, not the object -- but
    that record is the only way back to it. So a husk naming a lost commit is
    HELD and printed, never deleted.

    Deletes directly rather than clearing READONLY and re-running `git worktree
    prune`, because that prune would take the HELD dirs too.

    A dir is also HELD while a CHECKOUT FOLDER BY ITS NAME still exists. Once git
    has deleted a husk's `gitdir` file nothing records where its checkout lived,
    and git calls it stale whatever is on disk. Measured 2026-09-10:
    `arm2-denominator-wt2` was stale while `C:\\tmp\\arm2-denominator-wt2` still
    existed -- emptied by a `git worktree remove` that could not delete the folder
    a shell was sitting in. The name is the only clue left, so look where
    worktrees get made: the session root, the directory above it (ad-hoc
    `C:\\tmp\\<name>` checkouts), and beside the main worktree.
    """
    main = _main_root()
    common = git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=main, check=True)
    admin_root = Path(common.stdout.strip()) / "worktrees"
    dry = git("worktree", "prune", "--dry-run", "--verbose", cwd=main)
    ids = re.findall(r"^Removing worktrees/(.+?): ", dry.stdout + dry.stderr, re.M)
    ids = [d for d in ids if d not in (".", "..") and not re.search(r"[\\/]", d)]   # one dir name
    if not ids:
        print("nothing to prune -- git reports no stale admin dirs")
        return 0

    shas: dict[str, set[str]] = {}
    for dir_id in ids:
        found: set[str] = set()
        for entry in (admin_root / dir_id).rglob("*"):
            if entry.is_file() and entry.name != "index":
                try:
                    found |= set(_SHA.findall(entry.read_text(encoding="utf-8", errors="replace")))
                except OSError:
                    continue
        found.discard("0" * 40)
        shas[dir_id] = found
    lost = _lost_commits(set().union(*shas.values()), main)
    if lost is None:
        print("could not tell which commits are reachable -- deleting nothing")
        return 1
    held = {d: sorted(s & lost) for d, s in shas.items() if s & lost}
    session_root = Path(getattr(args, "root", DEFAULT_ROOT))
    roots = (session_root, session_root.parent, main.parent)
    present: dict[str, Path] = {}
    for dir_id in ids:
        folder = next((root / dir_id for root in roots if (root / dir_id).exists()), None)
        if folder is not None:
            present[dir_id] = folder
    free = [d for d in ids if d not in held and d not in present]

    print(f"{len(ids)} stale admin dir(s) under {admin_root}: {len(free)} free, "
          f"{len(held)} HELD (the last pointer to a commit), "
          f"{len(present)} HELD (a checkout folder by that name still exists)")
    for dir_id, commits in sorted(held.items()):
        print(f"  HELD {dir_id}: {len(commits)} commit(s) nothing else keeps")
        shown = git("log", "--no-walk=unsorted", "--format=%H %s", *commits[:3], cwd=main)
        for line in shown.stdout.splitlines():
            print(f"      {line[:12]}{line[40:110]}")
    for dir_id, folder in sorted(present.items()):
        try:
            entries = sum(1 for _ in folder.iterdir()) if folder.is_dir() else 0
            what = "empty" if folder.is_dir() and not entries else f"{entries} entries"
        except OSError:
            what = "unreadable"
        what += ", has .git" if (folder / ".git").exists() else ", no .git"
        print(f"  HELD {dir_id}: {folder} still exists ({what})")
    if not args.apply:
        print("\ndry run -- re-run with --apply to delete the free ones. A HELD dir stays")
        print("until its commits are rescued (`git branch rescue/<id> <sha>`) or judged")
        print("disposable, or its checkout folder is gone, and is then deleted by hand.")
        return 0

    failed = []
    for dir_id in free:
        target = admin_root / dir_id
        _clear_readonly(target)
        shutil.rmtree(target, ignore_errors=True)
        if target.exists():
            failed.append(dir_id)
    print(f"\ndeleted {len(free) - len(failed)} of {len(free)} free admin dir(s); "
          f"{len(set(held) | set(present))} held")
    for dir_id in failed:
        print(f"  could not delete {admin_root / dir_id} -- something holds a handle in it")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT,
                    help=f"where session worktrees live (default {DEFAULT_ROOT})")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("open", help="create this session's worktree")
    p.add_argument("--lane", required=True)
    p.add_argument("--with-data", action="store_true",
                   help="check out data/ too (+34,690 files); say why in your lane")
    p.add_argument("--with-test-data", action="store_true",
                   help="check out the mirror MINUS its 4 heaviest leaves "
                        "(~6,013 files / ~2.1GB). This is what the 92 "
                        "data-dependent tests read; without it they fail for the "
                        "environment, not for a defect.")
    p.set_defaults(func=cmd_open)

    p = sub.add_parser("adopt", help="what this lane must land from the primary tree first")
    p.add_argument("--lane", required=True)
    p.set_defaults(func=cmd_adopt)

    p = sub.add_parser("list", help="show session worktrees")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("land", help="rebase onto origin/main and push")
    p.add_argument("--lane", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--allow-duplicate-ids", action="store_true",
                   help="push even though a todo id is declared twice")
    p.add_argument("--wait-minutes", type=int, default=30,
                   help="how long to wait for the PR's checks before giving up (GitHub origin only)")
    p.add_argument("--allow-code", default="", metavar="REASON",
                   help="break-glass: push code straight to main (revert, risk reduction or a broken "
                        "money path). Without it `land` refuses any path outside .syndicate/, docs/, reports/")
    p.set_defaults(func=cmd_land)

    p = sub.add_parser("close", help="remove the worktree and its branch")
    p.add_argument("--lane", required=True)
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_close)

    p = sub.add_parser("prune", help="delete stale .git/worktrees admin dirs git cannot remove")
    p.add_argument("--apply", action="store_true",
                   help="delete the free ones (default: report only)")
    p.set_defaults(func=cmd_prune)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
