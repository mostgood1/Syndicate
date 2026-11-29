#!/usr/bin/env bash
# SessionStart hook — v3.
#
# Design (unchanged from v2): this hook does NOT deliver the ledger. Hook stdout
# is capped (~2KB) by the harness, and v1 spent the entire budget cat-ing
# state.md, so the operational sections never reached context at all.
#
# The job is to deliver the OBLIGATION to read the ledger, plus the few facts
# too costly to miss. Reading files is cheap for the session; forgetting that
# it must is what the hook prevents. Everything here is bounded.
#
# v3 fixes three defects measured in v2 (2026-08-13):
#   1. The lane test was the substring /OPEN/, so
#      "### render-yaml-web-block-hygiene — DONE — **NO LANE WAS EVER OPENED**"
#      was reported as an open lane. It now requires " — OPEN" not followed by
#      another letter, which excludes OPENED/REOPENED.
#   2. Every cap truncated in silence. Silent truncation is the exact failure
#      this file exists to prevent, so each cap now announces itself, and the
#      overflow marker prints FIRST — the tail is what gets cut, so a warning
#      at the bottom is a warning that cannot be read.
#   3. BUDGET was 1500 against a body that had legitimately grown to ~1590B.
#      Raised to 1800, which still leaves ~200B of margin under the harness
#      cap. Raising it is only defensible because (2) now makes the real
#      ceiling visible instead of quietly eating content.
#
# Fails open: any error exits 0 silently.
set -uo pipefail

BUDGET=1800          # hard cap on body bytes; harness cap is ~2000
LANE_CAP=600
RULE_CAP=450

cd "${CLAUDE_PROJECT_DIR:-$(pwd)}" 2>/dev/null || exit 0
[ -d .syndicate ] || exit 0

NOTES=""

# PRINTS a note if the text would be cut, otherwise nothing. It must print
# rather than assign to NOTES: every caller runs it inside $(...), which is a
# subshell, so an assignment made in here would be discarded and the guard
# would be permanently silent. (It was, on the first attempt at this fix.)
#
# Byte counts come from wc -c, not ${#var}: the ledger is full of em-dashes and
# ${#} counts characters, which would under-count by 2 bytes each and cap late.
over_note() {  # $1=label  $2=cap  $3=text
  local n
  n=$(printf '%s' "$3" | wc -c | tr -d ' ')
  [ "${n:-0}" -gt "$2" ] && printf '[%s truncated: %sB > %sB cap] ' "$1" "$n" "$2"
  return 0
}

# --- Every python check STARTS HERE, side by side (lane session-start-hook-runtime, 2026-11-16) ---
#
# MEASURED 2026-11-16 on the PRIMARY tree, where sessions load this file: 5 untraced runs took
# 16.1-25.1 s (median 19.3) against the 20 s SessionStart timeout in .claude/settings.json. Three of
# five went over, and a hook the harness kills delivers NO digest at all, which is the worst outcome
# this file can have. Per-section xtrace timings (.syndicate/findings_2026-11-16_session_start_runtime.md)
# put the time in two places:
#   * the nine python calls ran ONE AFTER ANOTHER. The five coherence checkers alone took 5.5-14 s,
#     check_lane_invariants 2.7-6.8 s of it (CPU-bound in lane_claims.sections_are_disjoint);
#   * every helper process is a fork, 0.15-0.45 s each on this host, and the state-size loop forked 30
#     of them (wc + tr per file): 3.6-13.7 s spent adding up file sizes.
#
# So `scripts/session_start_jobs.py` starts EVERY python check at once, here, and hands back each one's
# exit code and its stdout exactly as `X=$(python ... | head -c N)` used to assign it. Each result is
# read further down, where its serial call used to stand, so every section still reads top to bottom.
# The cost is now the SLOWEST check, not the sum. EVERY CHECK STILL RUNS: none dropped, none cached.
# `--budget-digest` now runs every time; its text is still used only when lanes.md is over its cap.
#
# The coherence list lives HERE now (it used to sit in the coherence section below), because the checks
# start here and one list cannot drift from itself.
#
# FAILS OPEN as before: no python leaves every python line off, and a missing check script is skipped,
# as its `[ -f ]` guard did. NEW, and LOUD on purpose: if the runner is missing or dies, or a check is
# still running at the runner's 13 s deadline, DIGEST NOTES names it. A check that silently did not run
# reads as a check that passed, and that is the failure this file exists to prevent.
COHERENCE_CHECKS=("lane_identity_check.py:lanes.md" \
                  "check_lane_invariants.py:lanes.md" \
                  "check_lane_claims.py:lanes.md (claims name no file)" \
                  "state_key_check.py:state.md" \
                  "todo_id_reconcile.py --no-history:todo.md")
declare -A JOB_RC=() JOB_OUT=()
RUNNER_FD=""
RUNNER_STATE="off"   # off: no python | missing: no runner script | started | collected
if command -v python >/dev/null 2>&1; then
  if [ -f scripts/session_start_jobs.py ]; then
    JOBS=("census|${LANE_CAP}|scripts/lane_census.py --digest" \
          "budget|0|scripts/lane_census.py --budget-digest" \
          "primary_ff|400|scripts/primary_tree_ff.py --digest" \
          "betting|260|scripts/betting_change.py digest" \
          "owners|400|scripts/check_area_owners.py --digest")
    for c in "${COHERENCE_CHECKS[@]}"; do
      JOBS+=("${c%%:*}|-1|scripts/${c%%:*}")
    done
    exec {RUNNER_FD}< <(exec python scripts/session_start_jobs.py "${JOBS[@]}" </dev/null 2>/dev/null) \
      && RUNNER_STATE=started
  else
    RUNNER_STATE=missing
    NOTES="${NOTES}[python checks NOT RUN: scripts/session_start_jobs.py is missing] "
  fi
fi

# Reads every result, ONCE, at the first place one is needed. It must run in THIS shell, never inside
# $(...): a subshell's assignments are discarded (see over_note above). The runner ends each run with an
# `@@END` line; without it the runner died part-way, and that is said, not read as a clean run.
collect_jobs() {
  [ "$RUNNER_STATE" = started ] || return 0
  RUNNER_STATE=collected
  local k st esc o ended=""
  while IFS=$'\t' read -r -t 16 -u "$RUNNER_FD" k st esc; do
    if [ "$k" = "@@END" ]; then ended=1; break; fi
    printf -v o '%b' "$esc"
    JOB_RC[$k]=$st
    JOB_OUT[$k]=$o
  done
  exec {RUNNER_FD}<&-
  [ -n "$ended" ] || NOTES="${NOTES}[python checks: runner ended with no result -- run scripts/session_start_jobs.py by hand] "
  return 0
}

# --- File sizes for every size alarm below: ONE wc, not one per file ---
# The loops below used to run `$(wc -c < "$f" | tr -d ' ')` per file: 30 forks for 15 files, 3.6-13.7 s
# measured 2026-11-16. Same byte counts, one process. A file wc cannot read keeps no entry and reads as
# 0, exactly as the old `${SZ:-0}` did.
declare -A FILE_BYTES=()
SIZED=()
for sf in .syndicate/state.md .syndicate/state_*.md .syndicate/lanes.md .syndicate/learnings.md; do
  case "$sf" in *state_archive*) continue;; esac
  [ -f "$sf" ] && SIZED+=("$sf")
done
if [ "${#SIZED[@]}" -gt 0 ]; then
  WC_OUT=$(wc -c -- "${SIZED[@]}" 2>/dev/null)
  while read -r sz name; do
    [ -n "${name:-}" ] && FILE_BYTES[$name]=$sz
  done <<< "$WC_OUT"
fi

# --- Open lanes: a CENSUS, not a truncated sample ---
#
# WHAT THIS REPLACED AND WHY, measured 2026-09-08. This block used to emit lane
# headers and Goal lines, then cut them to LANE_CAP=600 bytes. The section was
# **31,404 bytes**, so a starting session was shown **1.9% of the state** -- the
# first three lanes in FILE order -- and the other 50 were invisible. A
# truncated sample reads as the whole; that is the failure this whole file
# exists to prevent, and it was sitting in the file's own lane section.
#
# You cannot defer a lead to a lane you cannot see, and you cannot avoid a
# collision with a lane you were never shown. A count is strictly more
# informative than an arbitrary sample of the same budget, and costs ~126 bytes
# against 600 -- which also buys back headroom on a body that was overflowing
# BUDGET (1945 > 1800) at the time this changed.
#
# THE AWK THAT USED TO LIVE HERE IS GONE, deliberately, and not just because it
# was unused. It carried its OWN openness test (a third one, after `lane_claims`
# and the digest's own greps) and had been wrong twice: v3 required a literal
# " — OPEN" and rejected the live lane "— DEPLOYED, MEASUREMENT OPEN —",
# under-reporting 2 -> 1; v2's bare /OPEN/ counted "NO LANE WAS EVER OPENED" as
# open. `scripts/lane_census.py` mirrors `lane_claims._claims()` header for
# header, so the digest and `lane-guard` now answer this question the same way
# -- "a second tool answering the same question differently is worse than no
# second tool" (`pending_deploys.py`, quoted in `lane_claim_audit.py`).
#
# FAILS OPEN like every other python call in this file: no python, a missing
# script or a crash leaves the line off rather than blocking a session.
CENSUS=""
if [ -f .syndicate/lanes.md ]; then
  # The census is the runner's `census` job (`lane_census.py --digest`, cut to LANE_CAP), started at
  # the top and read under OPEN LANES below, where it is printed. Reading it HERE would wait for every
  # check before any of the bash work below had started.

  # A "### " header with no em-dash has no parseable status and is NOT counted
  # as open. That is the permissive direction, so it has to be visible: this
  # exact class of silence is what hid the DEPLOYED-lane hole for 20 minutes.
  H=$(grep -c '^###[[:space:]]' .syndicate/lanes.md 2>/dev/null || echo 0)
  P=$(grep -cE '^###[[:space:]][^—]*—' .syndicate/lanes.md 2>/dev/null || echo 0)
  UNPARSED=$(( ${H:-0} - ${P:-0} ))
fi

# --- Standing rules: headings only, never bodies ---
#
# MEASURED 2026-08-20: the pattern here was `^###`, but learnings.md entries are
# written at `##`. That matched 9 headings against 35 FORBIDDEN/EXONERATED rules
# at `##` -- so **35 of 44 standing rules reached no session at all**, including
# ones as load-bearing as "never point a worker publish URL at a public
# hostname". A rule nobody is shown is not a rule.
#
# Relaxing the pattern ALONE would have made it worse. 44 headings is ~4,800B
# against a 450B cap, and `head -c` takes them in FILE order, which is
# append-order, which is OLDEST-first -- so the digest would have shown ~7 of
# the most stale rules and silently dropped every lesson learned since. The
# selection matters as much as the match, so this takes the TAIL: the most
# recently written rules, which are the ones a session is most likely to be
# about to repeat.
#
# The count is printed because "showing 6" and "showing 6 of 44" are different
# claims, and only the second tells a session that reading learnings.md is
# still worth doing.
RULES=""
if [ -f .syndicate/learnings.md ]; then
  # Compacted, because 43 rules do not fit in 450B at full heading length and
  # `head -c` alone cuts the last one mid-word. Drop the `2026-` century prefix
  # and clip each to one line: measured, full headings fit 4 rules and clipped
  # ones fit ~7, all of them readable to the end.
  RULES_RAW=$(grep -E '^#{2,3}[[:space:]].*(FORBIDDEN|EXONERATED)' .syndicate/learnings.md 2>/dev/null \
    | sed -E 's/^#{2,3} //; s/^2026-//; s/[[:space:]]+—[[:space:]]+/ /' \
    | cut -c1-64)
  RULES_N=$(printf '%s\n' "$RULES_RAW" | grep -c . || true)
  # `tail -n 14 | head -c CAP` looked right and was WRONG: it keeps the FIRST 7
  # of the last 14, so it showed rules 30-36 of 43 -- neither the newest nor the
  # oldest, and the tail cut mid-word. Take exactly as many whole lines as the
  # cap holds: entries are clipped to 64 chars, so 6 lines is <=390B, under the
  # 450B cap with every line complete.
  RULES=$(printf '%s' "$RULES_RAW" | tail -n 6 | head -c "$RULE_CAP")
  RULES_SHOWN=$(printf '%s\n' "$RULES" | grep -c . || true)
  [ "${RULES_N:-0}" -gt "${RULES_SHOWN:-0}" ] && \
    NOTES="${NOTES}[STANDING RULES: showing ${RULES_SHOWN} most recent of ${RULES_N} — full list in learnings.md] "
fi

BODY=""
add() { BODY="${BODY}$1
"; }

add "=== SYNDICATE PROTOCOL (auto-loaded, bounded digest) ==="
add "/lane before editing (EM-DASH headers only). /checkpoint before ending."
add "Do NOT state system facts from memory — read .syndicate/state.md first."
# DEPLOYS, 2026-08-18: the coordinator ROLE is retired. It was a session, and a
# session can be archived -- which happened, with two requests queued into it and
# none ever granted, leaving a guard whose allow-branch was unreachable. Deploys
# are now self-serve behind two locks that cannot be archived. Printed
# unconditionally: there is no register left to gate on.
add "DEPLOYS: yours, behind two locks. deploy_claim.py acquire + deploy_preflight.py (CLEAR, <15min), then deploy."
# Which tree am I in? A session cannot answer this by looking at the files --
# a worktree is a normal-looking checkout -- and the answer decides whether
# `git add` is safe. `git rev-parse --git-dir` returns a path under
# `.git/worktrees/<name>` in a linked worktree and plain `.git` in the primary.
GITDIR=$(git rev-parse --git-dir 2>/dev/null || echo "")
case "$GITDIR" in
  *worktrees*) add "TREE: your own worktree — its index is yours; \`git add\` touches no other session." ;;
  *)           add "TREE: the PRIMARY, SHARED tree — \`git add\` here writes the index EVERY session shares. Move: scripts/session_worktree.py adopt --lane <slug>, then open." ;;
esac
add ""

if [ -f .syndicate/lanes.md ]; then
  collect_jobs
  CENSUS=${JOB_OUT[census]-}
  add "--- OPEN LANES ---"
  add "${CENSUS:-(census unavailable)}"
  add "Full list: py -3 scripts/lane_census.py  —  a lead is NOT a lane: /lead \"<one line>\""
  [ "${UNPARSED:-0}" -gt 0 ] && add "(${UNPARSED} lane header(s) have no parseable status and are NOT guarded)"
  # AREA OWNERS (user decision 2026-11-29, `.syndicate/owners.md`): one owner lane per area, every
  # lane files under one area. Find your task's area BEFORE claiming; not its owner -> `/lead
  # area:<slug>` or a child lane via `lane_open.py --area`. One line, only when something is off.
  [ -f .syndicate/owners.md ] && add "AREAS: .syndicate/owners.md -- one owner lane per area; open lanes with scripts/lane_open.py --area <slug>"
  OWNERS_LINE=${JOB_OUT[owners]-}
  [ -n "$OWNERS_LINE" ] && add "$OWNERS_LINE"
  add ""
fi

if [ -f .syndicate/learnings.md ]; then
  add "--- STANDING RULES (headings only; read learnings.md for evidence) ---"
  add "${RULES:-(none)}"
  add ""
fi

# --- Open obligations: a count, not the rows ---
#
# 2026-08-17: the raw marker count COULD ONLY EVER GO UP. deploys.md is
# append-only by its own convention ("Appended, not edited into the row above"),
# so a `Measured:` pending marker is never cleared -- the MEASUREMENT row that
# closes it is appended BELOW it. Measured that day: the hook reported 14 while
# 12 were already discharged, including seven closed by rows carrying the words
# "closes the ... row" a few hundred lines further down. A number that cannot
# fall is not an obligation count, it is a high-water mark, and it was being
# read at every session start as if a fix were owed.
#
# Each discharged marker is now declared by exactly one `- RECONCILED:` line
# (see "OBLIGATION RECONCILIATION" in deploys.md), so subtract those. The
# reconciliation section deliberately never writes the literal marker string --
# describing the markers used to inflate the count of them.
if [ -f .syndicate/deploys.md ]; then
  PENDING=$(grep -c '<pending>' .syndicate/deploys.md 2>/dev/null); PENDING=${PENDING:-0}
  RECONCILED=$(grep -c '^- RECONCILED:' .syndicate/deploys.md 2>/dev/null); RECONCILED=${RECONCILED:-0}
  OWED=$(( PENDING - RECONCILED ))
  [ "$OWED" -lt 0 ] && OWED=0
  if [ "$OWED" -gt 0 ]; then
    add "OPEN OBLIGATIONS: $OWED deploy(s) with no measurement ($RECONCILED of $PENDING markers reconciled). Not evidence of a fix."
  elif [ "$PENDING" -gt 0 ]; then
    add "OPEN OBLIGATIONS: none owed ($RECONCILED of $PENDING markers reconciled). A discharged obligation is not a healthy service."
  fi
fi

# --- Ledger health ---
# A warning that always fires is ignored, so these thresholds are set where the
# file actually stops being readable in one pass, not at "bigger than tiny".
# 2026-08-15: state.md was 120KB/51 sections stacking contradictions (#387 in
# six of them) and lanes.md was 79% closed lanes. Both are read at every session
# start, so their size is a tax on every session, not just on the writer.
#
# state.md 60000 -> 180000, 2026-08-18 [USER DECISION]. The old figure was set
# when state.md carried far fewer subjects, and by its own principle above it had
# stopped being a threshold: it fired continuously through two full collapses
# (2026-08-15 and 2026-08-18, both archived verbatim) and was back to 2.77x the
# same evening. A warning that cannot be satisfied is one people learn to scroll
# past, which costs more than the warning was ever worth.
#
# 180000 IS SUBJECT-COUNT-DRIVEN, NOT REVERSE-ENGINEERED FROM TODAY'S SIZE:
# 40 keyed subjects x ~4,500 B. `state_key_check.py` enforces one-subject-one-
# section, so the subject count is what actually drives this file's size, and a
# cap that tracks it says something. A cap set to whatever the file measures
# today would be a rubber stamp -- it would pass on the day it is written and
# never fail again.
#
# THE RIGHT RESPONSE TO EXCEEDING THIS IS NOT ANOTHER RAISE. It is collapse by
# the SUBJECT'S OWNER: measured 2026-08-18, only 923 B of state.md's 163,412 was
# self-declared archival, and the rest is live current-truth at 8-19% dated
# measurement lines -- so there is nothing mechanical to reclaim, and a
# non-owner compressing it is deciding which of someone else's measured numbers
# stop mattering. lanes.md and learnings.md were both brought under cap the same
# evening by MOVING blocks, which is verifiable; state.md has no such operation.
#
# SIZE WAS ALWAYS A PROXY HERE. The failure it stood in for -- stacked
# contradictory sections -- is caught directly and better by
# `state_key_check.py` in the coherence loop below, which is why loosening this
# number does not loosen the thing that matters.
BLOAT=""
# RAISED 2026-09-01, after the reduction below made the old numbers unreachable
# rather than aspirational. learnings.md went 416,515 -> 232,351 chars in one
# evening (compaction through 09-01, pre-08-20 entries archived, and the
# evidence file deduped) and STILL sat at 1.94x of 120,000. A cap that cannot
# be met by any non-destructive operation is not a budget, it is a permanent red
# light -- and a warning that is always on is one nobody reads.
#
# The new numbers are current size + ~15% headroom, so this stays a GROWTH
# ALARM: it goes off when a file starts running away again, which is the only
# question it was ever able to answer. Sizes when set: state 638,208,
# lanes 201,022, learnings 240,442.
#
# state.md gets MORE headroom than the others, not less: it is the fastest
# grower (617 KB -> 638 KB in roughly two hours on 2026-08-31 with three
# sessions appending) and it is the one file here with NO trim tool at all --
# `state_key_check.py` is a checker. 10% headroom would have fired again the
# same night.
#
# lanes.md HAD no lever when this was written -- `trim_lane_blocks.py` reported
# "nothing to move -- every block is claim-bearing or reads OPEN", so its size
# was lanes not being CLOSED. THAT IS NO LONGER TRUE, and the reason is worth
# keeping: the lever was not broken, it was WAITING ON LANES TO CLOSE. By
# 2026-09-03 nineteen had, and one --apply moved 235,998 -> 150,869 B (86,823 B
# off the working file), 48 blocks -> 29, claims unchanged at 17, every moved
# block verified present in lanes_history.md and absent from lanes.md.
#
# So do not read "no lever" here as permanent. Re-run the dry run before
# concluding this file cannot be trimmed -- its trimmability is a function of
# how many lanes are closed today, not of the tool.
#
# learnings.md RAISED AGAIN 2026-09-02, 280,000 -> 400,000, and the reason is
# that "current size + 15% headroom" IS THE WRONG SIZING RULE FOR THIS FILE.
# That headroom was set on 2026-09-01 at 240,442 bytes and was CONSUMED IN
# UNDER A DAY -- 278,051 by 21:09 the same evening, +37,609. Measured growth
# over ten hours of that day, from the file's own commit sizes: 243,973 ->
# 274,066, about 3 KB/hour with several sessions appending.
#
# The structural reason, and it is not "the file grows fast": THE LEVER LAGS BY
# A DAY BY DESIGN. `compact_learnings.py --keep-from <date>` compacts entries
# strictly BEFORE that date, so today's rules are never compactable and
# yesterday's only become so tomorrow. Measured today: cutoffs through
# 2026-09-01 reclaimed 0 bytes (everything older was already compacted) while
# `--keep-from 2026-09-02` reclaimed 27,669. So the file always carries an
# UNCOMPACTABLE WORKING SET of one to two days on top of its compacted floor,
# and a cap pinned to a percentage of the compacted floor fires on normal work
# every single day.
#
# 400,000 is that floor (~249 KB after compacting through 09-01) plus roughly
# three days of net growth -- enough that the alarm survives a weekend nobody
# compacts, and still goes off if the file genuinely runs away. This is NOT the
# lanes.md case: learnings.md has a WORKING tool with real bytes to reclaim, so
# raising the cap here buys time for a lever that exists rather than silencing
# one that does not.
# state.md RAISED 2026-09-03, 750,000 -> 920,000, AND THIS IS AN EXPLICIT
# OVERRIDE OF THE PARAGRAPH ABOVE THAT SAYS "THE RIGHT RESPONSE TO EXCEEDING
# THIS IS NOT ANOTHER RAISE." User ordered the raise after the archival pass
# below came up short. Logged here rather than applied silently, because the
# standing position it overrides is still the correct default.
#
# What was tried first, and what it actually yielded. A hand archival pass on
# 2026-09-03 moved two dead regions out of the MLB gameline cell -- a completed
# landing narrative and the retracted n=98 / +0.06104 reading -- into
# state_archive_2026-09-03.md. That cell was 11,108 chars, NINE TIMES the next
# largest line in the file, so it was the best single target available. It
# reclaimed 3,086 B. At the measured growth rate that is ONE HOUR AND TWENTY
# MINUTES of headroom. Hand archival is real but it does not scale to the rate.
#
# This CONFIRMS the 2026-08-18 measurement above ("only 923 B of 163,412 was
# self-declared archival, nothing mechanical to reclaim") at 5x the file size,
# and an earlier draft of this comment guessed the opposite. scripts/
# compact_state.py was written, and every superseded marker in the file was
# then audited BY HAND: 9 candidates, of which ONE was archivable (1,460 B,
# moved) and EIGHT were not. Six had no dead body -- the superseded claim was
# deleted when its correction was written and survives only as a quotation
# inside that correction, so the flagged paragraph IS the record. Two keep
# their old block deliberately and say so ("kept because the diagnosis chain in
# them is still the right one"), and both carry post-correction content.
#
# So: 0.2% of state.md was reclaimable superseded prose, and it is now gone.
# THE FILE IS NOT BLOATED, IT IS BIG -- it is live current truth, and it grows
# because the system does. Raise the cap or split the file; do not send anyone
# looking for fat that has already been measured and is not there.
#
# Where 920,000 comes from -- MEASURED, not chosen. Over 133 first-parent
# commits touching state.md since 08-28: +292,472 B in 143.5 h = 2,038 B/h.
# Last 24 h alone: 683,018 -> 736,532, i.e. 2,253 B/h across 40 commits.
# Busiest window: +62,250 B in 4.7 h = 13,244 B/h. Those are git blob (LF)
# bytes; the check below reads the CRLF working file, ~1.55% larger, so call
# it 2,290 B/h sustained. 920,000 - 747,959 = 172,041 B = ~3.1 days sustained,
# or one full day of burst. Three days is the same survives-a-weekend rule
# used for learnings.md above.
#
# WHAT THIS DOES NOT FIX, stated plainly so the next raise is not a surprise:
# state.md has NO trim tool and only grows, so any cap is consumed on a
# schedule. 920,000 buys ~3 days. It is a RUNAWAY DETECTOR and nothing more --
# it can tell you the file doubled overnight, it can never tell you the file
# is healthy. The thing that catches the failure size was always a proxy for
# is state_key_check.py in the coherence loop below, which this raise does not
# touch. The real fix is a compact_state.py that does for cells what
# compact_learnings.py does for entries: rule stays, superseded reading moves.
# SPLIT 2026-09-03. state.md is now an INDEX plus cross-cutting subjects
# (61,985 B); the bodies live in nine `state_<domain>.md` parts. So the single
# 920,000 cap above no longer describes anything -- state.md would sit at 7% of
# it forever while a part grew without limit, which is a cap that cannot fire.
#
# Three alarms now, each answering a different question:
#   state.md:120000   the index must stay CHEAP -- it is what every session
#                     reads first, and it grows one row per new subject.
#   part:250000       one domain running away. Largest today is venues at
#                     154,682, so this is ~1.6x the current worst.
#   total:1675000     aggregate growth, the question the old 920,000 asked.
#                     Was 1,100,000 when the total stood at 774,933 across ten
#                     files -- the split ADDED ~28 KB in part headers and the
#                     index, which is the price of the structure and is counted
#                     here honestly. RAISED 2026-10-05, see below.
#
# total 1100000 -> 1675000, 2026-10-05 [USER DECISION], AFTER archiving.
# Same ORDER as the learnings raise below, and the order is again the whole
# justification: archiving ran FIRST and was then shown SPENT, by measurement.
#
# What ran first: `[web-oom-leak]`'s UPDATE 1..36 (79,826 B) to
# state_archive_2026-10-04.md, and `[mlb-ladders-native-builder]`'s two
# `>>> (superseded) <<<` blocks (10,354 B) to state_archive_2026-10-05.md.
# Both verbatim, both verified line-by-line against pre-cut copies, both with
# the live section left pointing at the archive.
#
# WHY NO MORE IS AVAILABLE, censused over all 277 subjects in the 15 counted
# files rather than estimated:
#   * 12 subjects have >=3 `###` sub-blocks -- the only shape with a boundary
#     to cut at -- holding 148,775 B between them.
#   * 265 subjects are FLAT: 1,287,367 B with no superseded region at all.
#   * exactly 8 sub-blocks carry a superseded/retracted marker in their own
#     heading (19,638 B), and MOST ARE NOT ARCHIVABLE ON READING -- they are
#     the CORRECTION ("THE SUPERSEDED CORRECTION'S TWO ACTIONABLE CLAIMS ARE
#     VOID") or say so outright ("kept visible because it is actionable and
#     WRONG", "superseded header, kept for the file/line map").
# This reproduces `compact_state.py`'s own 2026-09-03 audit one level down --
# it measured paragraphs and found 0.2% reclaimable; this measured sub-blocks
# and found ~11 KB against a 353 KB overage. The corpus is not bloated, it is
# LIVE CURRENT TRUTH, which is what that tool's docstring already says.
#
# 1,675,000 = 1,453,542 (post-archive) + 15.2%, the `current size + ~15%
# headroom` rule the 2026-09-01 block states and the learnings raise followed.
#
# WHAT THAT HEADROOM BUYS, measured instead of hoped: the corpus grew
# +151,515 B over the 13 days 2026-09-20..10-03 (1,362,521 -> 1,514,036), i.e.
# ~11,655 B/day, so 218,031 B of headroom is ~19 days.
#
# AND THAT IS THE HONEST LIMIT OF THIS ALARM. At ~11.7 KB/day against a corpus
# that cannot be compacted, the TOTAL will need raising roughly monthly, which
# makes it a ratchet rather than a brake. **The per-file caps are the ones that
# earn their keep**: `state.md:120000` is what caught the real defect on
# 2026-10-04 -- `[web-oom-leak]` had put 105,318 B of body inside the INDEX
# with no `##` section and no index row, so the largest subject in the file was
# invisible to the index meant to find it. A total-bytes alarm would never have
# said that. If this needs revisiting, the question is whether the total should
# be a growth-RATE alarm rather than an absolute; that is a redesign and was
# not taken here.
STATE_TOTAL=0
for sf in .syndicate/state.md .syndicate/state_*.md; do
  case "$sf" in *state_archive*) continue;; esac
  [ -f "$sf" ] || continue
  SZ=${FILE_BYTES[$sf]:-0}
  STATE_TOTAL=$((STATE_TOTAL + ${SZ:-0}))
  case "$sf" in
    .syndicate/state.md) [ "${SZ:-0}" -gt 120000 ] && BLOAT="${BLOAT}state.md index $((SZ/1024))KB>117KB, ";;
    *) [ "${SZ:-0}" -gt 250000 ] && BLOAT="${BLOAT}$(basename "$sf") $((SZ/1024))KB>244KB, ";;
  esac
done
[ "$STATE_TOTAL" -gt 1675000 ] && BLOAT="${BLOAT}state total $((STATE_TOTAL/1024))KB>1636KB, "

# learnings.md 400000 -> 460000, 2026-09-05 [USER DECISION], AFTER compacting.
# The raise is second, not first, and that ORDER is the whole justification:
# `compact_learnings.py --keep-from 2026-09-05` was run first and reclaimed
# 64,557 B (462,498 -> 397,941), moving 40 entries' bodies to the evidence file
# while their headings and rule lines stayed here. Conservation verified
# independently of the tool: 896 headings before across learnings+evidence, 897
# after (the +1 is a peer appending mid-run), ZERO lost, and learnings.md itself
# still carries all 483 of its own headings.
#
# 460,000 = post-compaction 397,941 + 15.6%, which is the `current size + ~15%
# headroom` rule the 2026-09-01 block above states. Deliberately NOT based on
# the size right now (405,388): that number already includes ~7 KB peers
# appended DURING the compaction, and sizing a cap to a moment of load is the
# same error a peer made tonight reading an auto-managed pagefile mid-run and
# calling it a precondition.
#
# WHY A RAISE WAS STILL RIGHT WHEN COMPACTION ALONE CLEARED THE CAP. It cleared
# it by 2,059 B -- 0.5%. Measured this session, the file grew ~6 KB/hour across
# an active multi-session evening and ~7 KB during the compaction window alone,
# so a 0.5% margin is a red light again within the hour. That is the exact
# failure the 2026-09-01 block names: `a cap that cannot be met by any
# non-destructive operation is not a budget, it is a permanent red light -- and
# a warning that is always on is one nobody reads.` 460,000 leaves ~55 KB, i.e.
# 8-9 hours of fleet work, so it still FIRES on a runaway.
#
# WHAT THIS ALARM IS ACTUALLY MEASURING, because it is not sloppy writing:
# ~40 new FORBIDDEN-class rules were appended in 36 hours by parallel sessions.
# The number tracks the fleet's mistake-to-rule conversion rate. Read it that
# way before compacting again -- and note compaction is now nearly spent, since
# 369 of 432 dated entries are ALREADY stubs and re-moving them reclaims zero.
# The next lever is not a raise and not a compaction; it is fewer, better rules.
# lanes.md 240000 -> 550000, 2026-10-05 [USER DECISION], AFTER archiving and
# trimming. Same ORDER as the two raises documented above, and again the order
# is the justification: both non-destructive levers ran FIRST and were then
# measured as spent.
#
# What ran first, 2026-10-04/05:
#   * `archive_released_lanes.py --dest lanes_closed.md`: 59 CLOSED/ORPHANED
#     slugs out, 182,228 B reclaimed, one pointer left per slug so an ORPHANED
#     lane's "to resume" note stays reachable.
#   * `trim_lane_narrative.py` over all 74 OPEN lanes: 106,852 B of superseded
#     narrative to lanes_history.md, contract keys / claim lines / OWED lines
#     all kept, verified by `check_trimmed_contracts.py` (no contract key lost
#     even ONE child) and a claim set identical as a SET.
# The digest now reports `archivable 31KB` against a 237KB overage, and 35 of
# the 74 blocks already carried a TRIMMED pointer from earlier runs. Spent.
#
# WHAT IS LEFT IS NOT SLACK: ~326 KB is 75 OPEN lanes' bodies -- the contracts
# the protocol tells every session to read before touching a file. Cutting them
# is not a non-destructive operation, which is exactly the case the 2026-09-01
# block rules out: `a cap that cannot be met by any non-destructive operation is
# not a budget, it is a permanent red light -- and a warning that is always on
# is one nobody reads.` At 240,000 it had been always-on for weeks.
#
# THE CAP'S ORIGINAL RATIONALE IS GONE, and that matters more than the number.
# 240,000 was set when this digest EMITTED lane bodies and cut them to
# LANE_CAP=600 -- size caused real information loss, 1.9% of the state shown.
# The 2026-09-08 change above replaced that with a CENSUS, which costs ~126
# bytes and is SIZE-INDEPENDENT. So the digest is no longer degraded by this
# file's size at all; what remains is the per-session cost of reading it, which
# is real but is not truncation.
#
# 550,000 = 477,436 + 15.2%, the `current size + ~15% headroom` rule. The file
# SAWTOOTHS rather than accretes -- 512,114 (09-20) down to 357,536 (09-26), up
# to 681,655 (10-03), down to 466,094 (10-04) after the sweep -- so it is
# managed by periodic trims against a gross append rate of ~46,300 B/day
# (~1,930 B/h) measured 09-26..10-03. 72,564 B of headroom is ~1.5 days, which
# is MORE than the 8-9 hours the learnings raise accepted as still firing on a
# runaway.
#
# AND THE REAL LEVER IS NOT A RAISE. As the learnings block says of rules, say
# it here of lanes: the next lever is FEWER OPEN LANES. 75 are open, 18 of them
# untouched for over 7 days, and the census marks those `quiet Nd`. A raise buys
# ~1.5 days; closing 18 stale lanes would reclaim far more and is the thing the
# number is actually reporting. Read it that way before raising it again.
for f in lanes.md:550000 learnings.md:460000; do
  n=${f%%:*}; cap=${f##*:}
  if [ -f ".syndicate/$n" ]; then
    SZ=${FILE_BYTES[.syndicate/$n]:-0}
    if [ "${SZ:-0}" -gt "$cap" ]; then
      # WHERE the bytes are, for lanes.md only. Without it this line names a
      # size and no owner, and the LANE ARCHIVE OWED line below reads as its
      # remedy. Measured 2026-09-24: closed blocks were 45KB of a 245KB
      # overage and OPEN blocks 361KB, so archiving could not have closed the
      # gap -- a session archived nine blocks before measuring that. Worse,
      # ARCHIVE OWED fires only at CLOSED>12, so that same run took it to 10
      # and SILENCED it while the overage stood. `archivable` is stated as a
      # SIZE, not a remedy, so the two cannot be read as problem and solution.
      # +38B, deliberately: the body was 1664B against BUDGET=1800, and the
      # full sentence (~280B) overflows. That form is `--budget`, for a human.
      # FAILS OPEN like every python call here: no python, no script or a
      # non-zero exit leaves this line exactly as it read before.
      # The runner's `budget` job (`lane_census.py --budget-digest`, started at the top).
      WHERE=""
      if [ "$n" = "lanes.md" ]; then
        collect_jobs
        W=${JOB_OUT[budget]-}
        [ -n "$W" ] && WHERE=" ($W)"
      fi
      BLOAT="${BLOAT}${n} $((SZ/1024))KB>$((cap/1024))KB${WHERE}, "
    fi
  fi
done
[ -n "$BLOAT" ] && add "LEDGER OVER BUDGET: ${BLOAT%, } — these are read every session."

# --- Ledger COHERENCE (size is not health) ---
# Over-budget measures how BIG the ledgers are. It says nothing about whether
# they still mean anything, and 2026-08-18 showed the difference: todo.md was
# within nobody's definition of broken while #447 sat in NEITHER it nor the
# archive, and lanes.md had 7 slugs with two OPEN blocks each -- two sessions
# could each read themselves as the holder of the same files.
#
# Each checker is a one-liner here BECAUSE the detail belongs in the tool. The
# digest says only "something is wrong and here is what to run": a session-start
# banner that prints twelve findings is one people learn to scroll past.
#
# --no-history on the todo check: its default pass is `git log -p` over 738
# commits (~10s) to recover ids that were only ever legacy table rows. That is
# right for an audit and wrong for something on the session-start path.
#
# FAILS OPEN, like every other guard here: no python, a missing script, or a
# crashing checker leaves the line off entirely rather than blocking a session.
INCOHERENT=""
NOT_FINISHED=""
if [ "$RUNNER_STATE" != off ]; then
  # THE LIST IS `COHERENCE_CHECKS`, at the top of this file since 2026-11-16: the checks START there,
  # side by side, and this loop reads each one's exit code. A non-zero exit still flags the ledger,
  # exactly as `if ! python scripts/$script` did. A check the runner had to kill at its deadline is NOT
  # read as either verdict: it goes to DIGEST NOTES as not finished.
  #
  # check_lane_invariants.py was MISSING from this list until 2026-08-18, and
  # its absence is why `#466` ran unnoticed. lane_identity_check answers "does
  # one slug have two OPEN blocks"; it says nothing about WHERE a block sits or
  # whether two lanes claim one file. Both of those failed for days with a green
  # session-start banner over them: 7 OPEN lanes filed inside `## Archived
  # lanes` (whose claims a future archive pass drops silently, since lane-guard
  # reads lanes.md and nothing else) and 1 contested file.
  #
  # The lesson is the cheap half of the pair. `/lane` was also fixed to insert
  # under `## OPEN` instead of appending at EOF -- but that is PROSE in a slash
  # command, and prose is what failed here in the first place. A checker in this
  # loop is what makes the regression surface next session instead of next week.
  # check_lane_claims.py added 2026-09-03. The other three all ask whether the
  # ledger's STRUCTURE is intact -- one block per slug, blocks under the right
  # heading, one holder per claim. None of them asks whether a claim NAMES A
  # FILE, and a claim that names nothing satisfies every one of them while
  # guarding nothing. `learnings.md` 2026-08-31 prescribed this exact check
  # ("reject claims whose path is absent from git ls-files") and it was never
  # built; 8 of 44 live claims were in that state when it finally was.
  collect_jobs
  for c in "${COHERENCE_CHECKS[@]}"; do
    script=${c%%:*}; label=${c##*:}
    [ -f "scripts/${script%% *}" ] || continue
    rc=${JOB_RC[$script]-}
    case "$rc" in
      0) ;;
      timeout|error) NOT_FINISHED="${NOT_FINISHED}scripts/${script%% *} (${rc}), " ;;
      ''|missing) ;;   # no result: the runner note above already says why
      *) INCOHERENT="${INCOHERENT}${label} (scripts/${script%% *}), " ;;
    esac
  done
  # check_area_owners.py runs as the `owners` job (its digest line is printed above, so it is not
  # in COHERENCE_CHECKS, which discards stdout). It exits non-zero only once ENFORCED.
  case "${JOB_RC[owners]-}" in
    0|''|missing) ;;
    timeout|error) NOT_FINISHED="${NOT_FINISHED}scripts/check_area_owners.py (${JOB_RC[owners]}), " ;;
    *) INCOHERENT="${INCOHERENT}owners.md: areas and owner lanes (scripts/check_area_owners.py), " ;;
  esac
  [ -n "$NOT_FINISHED" ] && NOTES="${NOTES}[coherence checks NOT FINISHED, so not verdicts: ${NOT_FINISHED%, } -- run them by hand] "
fi

# --- Primary-tree auto fast-forward (lane primary-tree-auto-ff, 2026-11-13) ---
# Every session loads its hooks, its git hooks and this digest from the PRIMARY
# checkout, and nothing moved it: it was fast-forwarded BY HAND 12 times
# between 09-15 and 11-13, at 190-2,539 commits behind, and while it lagged
# a hook landed on main was not live and this digest read stale ledger content.
# `scripts/primary_tree_ff.py` keeps it on origin/main and REFUSES rather than
# risk anyone's uncommitted file. This prints ONE line, only when a human is
# needed (the last run refused or failed, or no run for 24 h); a healthy tree
# prints nothing. Emitted outside BUDGET, like LEDGER INCOHERENT, for the same
# reason. Fails open: no python or no script leaves the line off.
# The runner's `primary_ff` job (`primary_tree_ff.py --digest`, cut to 400 B).
collect_jobs
PRIMARY_FF=${JOB_OUT[primary_ff]-}

# --- Betting-change register (lane betting-change-session-check, 2026-11-16) ---
# The scale-up gate's 800-event count restarts at every live-betting change (user
# 2026-11-16: "Any betting change"), read from `.syndicate/betting_changes.md`. A
# load nobody classified leaves that clock wrong with nothing saying so. ONE line
# prints when a deploys.md load since the register's coverage start is unclassified,
# a `yes` has been pending its load for over 12 h, or the register does not parse.
# A clean register prints nothing. Emitted outside BUDGET, like PRIMARY_FF, and
# capped at 240 B (the tool caps itself; head -c is the backstop). ~0.8 s.
# Fails open: no python or no script leaves the line off.
# The runner's `betting` job (`betting_change.py digest`, cut to 260 B).
BETTING=${JOB_OUT[betting]-}
# NOT via `add`. The body is hard-capped (`head -c "$BUDGET"`) and this section
# sits at the tail, so the first version of this line was emitted as
# "LEDGER INCOHERENT: state.md (scripts/state_key_" -- cut mid-word. This file
# already states the principle for exactly that failure: "a truncation warning
# that gets truncated is worse than none: it reads as a clean run." A coherence
# warning has the same property, so it is emitted OUTSIDE the budget, next to
# DIGEST OVERFLOW.

# The actionable half: closed lanes retained in lanes.md. Archiving them is
# mechanical and lossless (.syndicate/lanes_closed.md), unlike trimming prose.
if [ -f .syndicate/lanes.md ]; then
  # `grep -c` PRINTS 0 and EXITS 1 when nothing matches, so `|| echo 0` emitted
  # a second 0, so the next test saw two zeroes on two lines -- an integer
  # error on every clean session.
  # session. `|| true` swallows the exit status and keeps grep's own count.
  CLOSED=$(grep -c '^### .*—[^—]*\(CLOSED\|ORPHANED\|VOID\)' .syndicate/lanes.md 2>/dev/null || true)
  CLOSED=${CLOSED:-0}
  [ "${CLOSED:-0}" -gt 12 ] && add "LANE ARCHIVE OWED: $CLOSED closed/orphaned lanes still in lanes.md. Move to lanes_closed.md, leave a one-line pointer each (keep the file/line maps and any ORPHANED 'to resume' notes reachable)."
fi

# --- Emit. Overflow is announced BEFORE the body, because the tail is the
#     part that gets cut and a truncation warning that gets truncated is worse
#     than none: it reads as a clean run. ---
# Byte length and byte cut taken in the C locale, where ${#} and ${:0:N} count BYTES, as wc -c and
# head -c did (over_note above says why characters would be wrong). Same numbers, same cut, and four
# fewer forks than `printf | wc | tr` and `printf | head` (2026-11-16).
body_bytes() { local LC_ALL=C; LEN=${#BODY}; BODY_CUT=${BODY:0:$BUDGET}; }
body_bytes
if [ "${LEN:-0}" -gt "$BUDGET" ]; then
  echo "DIGEST OVERFLOW: ${LEN}B body > ${BUDGET}B budget — tail cut. Trim .syndicate/ or raise BUDGET."
fi
[ -n "$NOTES" ] && echo "DIGEST NOTES: ${NOTES}"
[ -n "$INCOHERENT" ] && echo "LEDGER INCOHERENT: ${INCOHERENT%, } — the file's own rules are being broken; run it before trusting what the file says."
[ -n "$PRIMARY_FF" ] && echo "$PRIMARY_FF"
[ -n "$BETTING" ] && echo "$BETTING"

printf '%s' "$BODY_CUT"
echo
echo "=== end digest — full ledger in .syndicate/ ==="

# --- Trigger for the primary-tree auto fast-forward (user decision 2026-11-13: "Push: session start") ---
# Starts `primary_tree_ff.py --apply` DETACHED, at Idle priority, after a 20 s delay, and at most once per
# 10 min across all sessions; it returns at once, so it adds no wait (a full run takes several seconds on
# the primary tree). It is LAST on purpose: the run can rewrite this very file, and bash reads a script as
# it executes it. Off switch: SYNDICATE_PRIMARY_FF=off. Fails open.
if [ "${SYNDICATE_PRIMARY_FF:-on}" != "off" ] && command -v python >/dev/null 2>&1 \
   && [ -f scripts/primary_tree_ff.py ]; then
  python scripts/primary_tree_ff.py --spawn >/dev/null 2>&1 </dev/null || true
fi
exit 0
