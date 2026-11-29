---
description: Open, close, or list Syndicate work lanes
argument-hint: open <slug> "<goal>" | close <slug> | list | block <slug> "<reason>"
allowed-tools: Read, Write, Edit, Grep, Glob, Bash(git status:*), Bash(git diff:*), Bash(echo:*)
---

Manage work lanes in `.syndicate/lanes.md`.

Request: `$ARGUMENTS`

## open

**FIRST: is this a LEAD rather than a lane?** A lead is something you noticed
while working on something else. It gets `/lead "<one line>"` and nothing more —
no slug, no collision check, no `Files:`, no verification design. Everything
below is the ceremony a real objective earns; spending it on a lead is how a
session ends up owning work it never meant to take. **53 open lanes and 27
UNOWNED (2026-09-08) is what the wrong answer to this question accumulates
into.** A lane is warranted when the work has its own testable outcome and you
intend to reach it now.

1. Read `.syndicate/lanes.md` and `.syndicate/learnings.md`.
1a. **Find the lane's AREA in `.syndicate/owners.md`** `[2026-11-29, user decision]`.
   Every lane files under ONE area, and each area has ONE owner lane. If you are
   not that owner, either send the work to it (`/lead area:<slug> ...`) or open
   this lane as its child with `--area <slug>` (the tool adds the pointer line to
   the owner block). A lane that edits another area's files also carries
   `- Cross-area: <slug>`. A NEW area needs the user's yes.
2. Determine the file set this lane will touch. Grep if unsure — do not guess.
3. Check for collisions against every OPEN lane. If any file overlaps, STOP
   and report the conflict. Do not open the lane.
4. Check `learnings.md` for a FORBIDDEN or EXONERATED rule covering this
   work. If one exists, surface it and ask for explicit override.
5. **Insert the lane at the END of the `## OPEN` section — NOT at the end of
   the file.** Find the `## OPEN` heading, scan to the next `## ` heading, and
   put the block immediately before it.

   **"Append the lane" is what this step used to say, and it is how `#466`
   happened.** A bare "append" lands at EOF, which in `lanes.md` is *below*
   `## Archived lanes` — and `lane-guard` reads `lanes.md` and nothing else, so
   the next archive pass moves that block to `lanes_closed.md` and the lane's
   file claims stop being enforced **silently**, with nothing reporting it.
   Measured 2026-08-18: **7 OPEN lanes** were sitting inside the two archived
   sections, three of them owned by sessions that were running at the time.

   If the invariant has already regressed, `py -3 scripts/hoist_open_lanes.py`
   moves stray OPEN blocks back under `## OPEN` (dry run by default; it verifies
   the claim set is unchanged before writing). `py -3
   scripts/check_lane_invariants.py` is the check, and it runs at session start.

   **USE THE TOOL. Do not hand-write the header.**

```
py -3 scripts/lane_open.py --slug <slug> --area <area> --goal "<single testable outcome>" \
    --files "<explicit paths>" [--hypothesis ...] [--falsification ...] \
    [--verification ...] [--blocked-by none] [--dry-run]
```

   It writes the block at the END of the `## OPEN` section (step 5's whole
   point), writes your per-session marker (step 6), refuses a duplicate slug or
   a missing session id, and REFUSES TO WRITE AT ALL unless the header it built
   matches `lane_claims.LANE_RE` — the regex `lane-guard` and the session-start
   digest actually parse on.

   **Why a tool and not the template below.** The template has always shown
   U+2014 and sessions keep typing an ASCII hyphen anyway: `tripwire-applog-page-cap`
   (opened `2d192e9a`, repaired `3e39e88b` 48 min later) and
   `live-gameline-game-identity` (opened `5dd126e7`, repaired `60fd67a8` ~18 h
   later) — two in nineteen hours on 2026-09-23. A hyphen header is not
   cosmetic: `lane-guard` blocks the owner until it is fixed, and until then the
   digest does not list the lane as OPEN, so **an arriving session sees no claim
   on those paths**. The repair also gets made in the primary shared tree and
   committed from a worktree, leaving dirt that aborts later fast-forwards.

   The shape it produces, for reading — not for copying:

```
### <slug> — OPEN — opened <date> — session <id or name>
- Area: <area slug from .syndicate/owners.md>
- Goal: <single testable outcome>
- Files: <explicit paths>
- Hypothesis: <if diagnostic; else "n/a">
- Falsification test: <what result would prove the hypothesis wrong>
- Verification: <how we will know this is done>
- Blocked by: <lane slug or none>
```

   If you must write it by hand (the tool is unavailable), **copy the separator
   from an existing OPEN header rather than typing it**, then verify with
   `bash .claude/hooks/session-start.sh | grep -i guarded`.

6. **`lane_open.py` already did this** unless you passed `--no-marker`; read on
   only if you wrote the block by hand, and keep reading either way — the reason
   below is why the tool writes the per-session file and never the bare one.

   Write the lane slug to **your own per-session marker**,
   `.syndicate/.current-lane.<your session id>` — resolve the id with
   `Bash: echo $CLAUDE_CODE_SESSION_ID`, then `Write` the slug to
   `.syndicate/.current-lane.<that value>`. Both `lane-guard.py` and
   `deploy-guard.py` read this file FIRST and only fall back to the bare
   `.syndicate/.current-lane` when it's absent — their own docstrings say
   so, because the bare file is a single shared slot and whichever session
   wrote it last silently answers "your lane" for every OTHER session that
   has no marker of its own.

   **Do NOT also write the bare `.syndicate/.current-lane` file.** That
   used to be this step's whole instruction, and it is the confirmed cause
   of a real cross-session misattribution: measured 2026-08-19, a
   `refresh-worker` deploy claim was acquired under a lane-slug holder name
   that belonged to a DIFFERENT session — the acquiring session had no
   per-session marker, fell back to the bare file, read whichever lane a
   third session had most recently opened via this exact step, and (most
   likely) copied that misattributed name straight out of the guard's own
   printed remedy text into `deploy_claim.py --holder`. Twice, with two
   different lane names, both traced back to this step writing the shared
   file. Writing only the per-session marker removes the leak: a session
   with no marker of its own now correctly reads as "no lane" (safe,
   forces a real `/lane open`) instead of silently inheriting someone
   else's identity.

7. Report the lane and the first concrete step. Nothing else.

## close
1. Confirm the verification step actually ran and state the result.
   If it did not run, refuse to close and say what is missing.
2. Flip status to CLOSED with the date and a one-line outcome.
3. If the lane produced a wrong belief or a broken deploy, invoke
   `/postmortem <slug>` before closing.
4. Empty your per-session marker if it holds this slug:
   `Bash: echo $CLAUDE_CODE_SESSION_ID` to get the id, then `Write` an
   empty string to `.syndicate/.current-lane.<that value>`. Also check the
   bare `.syndicate/.current-lane` — if it happens to hold this slug
   (e.g. left over from before this step changed), empty that too, but do
   not write a NEW value into it.

## list
Run `py -3 scripts/lane_census.py` and report what it prints. It computes the
census with `lane_claims._claims()`'s OWN header logic, so it cannot disagree
with what `lane-guard` enforces — and it reads `origin/main` as well as the
worktree, which matters because the primary tree was **435 commits behind** on
2026-09-08 and a census taken from it describes a tree nobody else has.

Do NOT hand-count from `lanes.md`. Measured 2026-09-08: a `grep '— OPEN'` over
the same file returned **47** against the parser's **53**, because it missed
bold `**OPEN` headers — and a prose reading returned 47 a third way, by counting
three lanes as closed whose status field still says OPEN and whose claims
`lane-guard` is still enforcing.

Then flag any lane open more than 48h without a checkpoint (the census marks
these `quiet Nd`).

## block
Mark the lane BLOCKED with the reason and what would unblock it.
