# `scripts/lane_archive_tools/` — the LIVE copy (since 2026-12-03)

The scheduled task `archive-closed-lanes-0917` runs these three files from this directory, in a
worktree synced to `origin/main` (repointed 2026-12-03 by `basketball-owner`, `fa0149823`; first
runs 18:26Z and 20:38Z succeeded). **`C:\tmp\lane-archive-tools\` is no longer read by anything**:
`C:\tmp` was wiped on 2026-11-17 and is not a place for durable files. Change these tools here, by
commit, like any other script; there is no second copy to keep in step.

Until 2026-12-03 this directory was a byte-exact recovery MIRROR of the `C:\tmp` originals, which
were rewritten mid-run by other sessions with no history (2026-09-23). `verify_mirror.py`, which
compared the two, was retired with the mirror role (lane `ledger-owner`, 2026-12-03).

**The three do not agree on line endings, and `core.autocrlf` is `true` on the dev machine.**
`.gitattributes` therefore carries `scripts/lane_archive_tools/*.py -text`, which disables all
eol conversion. Without it these files check out rewritten and every hash comparison reports a
phantom revert. If you add a file here, add it to that rule's glob or the same trap returns.

## What is in them, as of 2026-09-23

- **`owner_liveness.py`** — the authoritative read-only gate. Prints SAFE/WAIT per CLOSED lane
  block on `origin/main`; last line `SAFE_SLUGS=`. Flags `--idle-min` (the task uses 240) and
  `--diff-stale-min` (default 4320 = 3 days).
- **`wait_owner_idle.py`** — a polling watcher around the same rules. **Its `SLUGS` list and its
  `IDLE_MIN, POLL_SEC, MAX_WAIT_MIN` are hardcoded to an old run.** Do not run it as-is: the task
  writes a private copy with substitutions. It is kept as-is; the task does not run this file directly.
- **`archive_closed_lanes_before.py`** — the only one that WRITES. Dry run unless `--apply`.

Three fixes are already in these copies and need no repeat: the 2026-09-23 `--diff-stale-min`
staleness bound; the 2026-09-23 `changed_lines_only()` fix (a slug matched against a diff's
unchanged CONTEXT lines blocked 15,508 B of archiving on a lane the diff never touched); and the
2026-09-24 `drop_upstream_echoes()` fix below.

## 2026-09-24 — `drop_upstream_echoes()`, and why the first two were not enough

A worktree's uncommitted `lanes.md` diff is taken against **its own HEAD**. On a checkout that is
behind, upstream's edits render as that worktree's `+`/`-` lines and are credited to its session.
Measured 2026-09-24: worktree `tripwire-applog-page-cap` (HEAD 143 commits behind) named **6 of the
8 CLOSED slugs** and blocked every one; of its 310 changed lines only **13 were novel**, and each of
the 3 slugs blocked solely by it was named by exactly one `+` line byte-identical to `origin/main`.
A second worktree only **18 commits behind** did the same to 5 slugs an hour earlier and had stopped
an hour later — so this is the ordinary, intermittent state of a large worktree pool.

Neither earlier fix can see it, and both are behaving correctly: the diff is genuinely FRESH (so the
staleness bound must not fire) and the lines are genuine `+`/`-` CHANGES (so the context narrowing
does not apply). **Do not widen `--diff-stale-min` to reach this** — that bound separates abandoned
WIP from live work and would discard true signals to suppress a false one.

Verified off != on against production state, both directions: the three slugs blocked only by the
echo cleared, while `polymarket-corners-btts-order-branch` and `nhl-ncaab-club-maps` stayed blocked
by the same worktree — correctly, since its 13 novel lines are older OPEN versions of exactly those
two lanes. Unit tests: `tests/test_lane_archive_tools.py` (18, both controls, mutation-checked).

**A trap this surfaced and did NOT fix (open lead).** The slug test is a substring match over the
whole changed line, so a lane block that merely MENTIONS another slug in its prose blocks it. The
lane that shipped this fix named its three target slugs in its own goal text and thereby blocked all
three until it landed. Harmless here — an uncommitted block stops mattering once committed — but it
is a fourth mechanism of the same family.

**`drop_upstream_echoes` takes and returns a STRING**, the same shape `changed_lines_only` produces,
because both callers then run `slug in text`. Its first draft took a list, iterated the string
character by character and returned single characters — on which `slug in text` is False for every
slug, silently disabling the worktree check entirely and making every CLOSED block archivable. That
is worse than the bug being fixed, and only the unit test caught it.

## 2026-09-24 — `archive_closed_lanes_before.py` REFUSES a worktree that is BEHIND

The two tools disagreed about which tree they were talking about. `owner_liveness.py` decides SAFE
by reading **`origin/main`**; this one resolved everything under `ARCHIVE_WORKTREE` and rewrote
**that** tree. Nothing compared them — although line 24 has always said "a worktree synced to
origin/main", which made the requirement documented and unenforced.

Measured in the primary tree, 133 commits behind: `lanes_closed.md` **998,153 B** against
`origin/main`'s **1,092,512 B**. A dry run there reported a clean
`eligible 0 | claims unchanged 143 | OPEN headers 37 unchanged`, and an `--apply` plus a commit
would have deleted **~94 KB** of archived lane bodies — including the three slugs archived that
same morning. The existing "both files unchanged on disk since read" check cannot see this: it
guards against a concurrent LOCAL writer, not a stale BASELINE.

`missing_upstream_lines()` is **containment, not equality**. A tree legitimately AHEAD (a lane
closed locally and not yet pushed) only ADDS lines and reverts nothing; refusing that would make
the tool unusable in the ordinary case, which is how a guard ends up switched off for good. Blank
lines are excluded because this script rewrites them at removal boundaries by design, so counting
them would refuse every tree including a synced one.

It runs in BOTH modes on purpose: a clean dry run followed by a refusing `--apply` sends the
operator after the wrong problem, and the dry run is the output that gets read and believed.
Exit **3**. `--allow-stale-worktree` waives it and prints exactly what will be lost.

Verified off != on against real state: it refuses the 133-behind primary tree, naming **206**
missing `lanes_closed.md` lines and **3** in `lanes.md`, where that same tree previously reported
a clean 0. Unit tests: `tests/test_lane_archive_tools.py` — 7 more, carrying both controls (a
synced tree and an AHEAD tree must NOT refuse) and a mutation check that the script ACTS on the
function rather than merely computing it.

**`verify_mirror.py` (2026-09-24 to 2026-12-03)** compared this directory with `C:\tmp\lane-archive-tools`. It was retired on 2026-12-03 when this directory became the live copy; see git history for its self-comparison guard.
