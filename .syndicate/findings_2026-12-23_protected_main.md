# What breaks when main is protected (ruleset "Protect Main", 2026-12-23)

Rule: changes reach main only through a pull request, no force push, nobody on the bypass list. Read from the code on
origin/main at the time of this finding; nothing was run against the ruleset.

## Fixed in this PR
- `scripts/session_worktree.py land`: now pushes a branch, opens a PR, waits for its checks, squash-merges, and resets
  the lane branch to origin/main. Against a non-GitHub origin (tests, a local remote) it still pushes `branch:main`.
  A ledger-only PR runs only `plan` + `test` (pytest-baseline and targeted are skipped).

## Breaks, not fixed here (owner in brackets)
1. `scripts/todo_id_alloc.py` `_push` (line ~310) pushes a claim commit to `refs/heads/main` as a compare-and-swap.
   That is refused, so id reservation fails. Needs a design decision: claims on a dedicated ref that is not main (for
   example `refs/heads/todo-ids`, read by `high_water`), or ids reserved in the PR that uses them. [ledger]
2. `.github/workflows/daily-update.yml` line ~336 does `git push origin HEAD:$GITHUB_REF_NAME` with `contents: write`.
   On main this is refused; the daily pipeline commit will fail at the push step. Needs: push a branch and open or
   update a PR, or stop committing outputs to git. [fleet-ops]
3. `scripts/run_and_push.ps1` (default `$Branch = "main"`) and `scripts/unified_daily_update.ps1` (pushes the current
   branch, so main when run from main) fail the same way when run on main. [fleet-ops]
4. Fleet deploys are `git merge --ff-only <sha>` on the fleet checkout, which only reads from origin, so they keep
   working. `scripts/primary_tree_ff.py` also only reads.

## Fine
- `.github/workflows/pytest-baseline-update.yml` pushes a branch (`git push -u origin "$BRANCH"`), not main.
- `scripts/push_via_worktree.py` pushes to a branch the caller names.
- `scripts/publish_artifacts_2026_06_16.ps1` pushes `HEAD:$Branch`; fine unless `$Branch` is main.
