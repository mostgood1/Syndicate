
## Follow-up findings (ledger owner, 2026-12-23)
- `todo_id_alloc.py`: FIXED. Claims are now commits on a `todo-ids` branch (each built on the previous tip, so a push is
  still a compare-and-swap); the mark reads `origin/main` and `origin/todo-ids`. The first claim creates the branch from
  `origin/main`. Claim files already on main still count. Needs the ruleset to leave non-main branches alone.
- `.github/workflows/daily-update.yml`: manual only (`workflow_dispatch`); the schedule was removed 2026-08-20 and the
  last scheduled run was 2026-08-19. Its last manual run was 2026-07-12. Its push step (`HEAD:$GITHUB_REF_NAME`) is
  only reached by a manual run on main. Nothing reads what it pushes (`data/` in git is a lossy mirror; production is
  the laptop). Left as is; retirement is a question for Amyn.
- `scripts/run_and_push.ps1`: nothing calls it (no workflow, script, test, doc or scheduled-task reference in the repo).
  Not deleted. It pushes `main` by default, so it would fail on a protected main.
- `scripts/unified_daily_update.ps1`: called only by `scripts/daily_update.ps1` (which `daily-update.yml` runs on a
  manual dispatch, and README documents). It pushes the current branch unless `-SkipGitPush` is passed, so run on main
  it would fail. Nothing scheduled in the repo calls it. Windows scheduled tasks on the retired PC are not visible
  from the repo. Not deleted.
