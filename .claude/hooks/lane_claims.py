#!/usr/bin/env python3
"""The lane-claim parser, shared. Extracted from `lane-guard.py` 2026-09-03.

WHY IT MOVED. `learnings.md` carries a standing rule from 2026-08-20: when a
guard defect is about something all the guards share, fix it in a SHARED module
and migrate the others, or the next guard written will re-make it. This parser
is that thing. Every comment in here is a past incident -- a disclaimer read as
a claim, a bold `- **Files:**` header matching nothing, an ASCII-hyphen header
that parsed as no lane at all, a leading dot stripped so every `.syndicate/`
claim guarded nothing.

THE DUPLICATION WAS ACTIVE, NOT THEORETICAL, and it cost something the same day
this moved. Commit f57a02f2 added the `never` marker because two lanes both
wrote "**never `render.yaml`**" -- a PROHIBITION -- and were reported as
CONTESTING the repo's highest-blast-radius file. Its own message records the
tax: "Added to BOTH the script and .claude/hooks/lane-guard.py, which are kept
verbatim-identical". Two files, hand-synced, on a parser whose every line is a
past incident. `lane-postwrite-check.py` and `scripts/check_lane_claims.py`
were about to make that four. They import this instead.

`scripts/check_lane_invariants.py` HAS BEEN MIGRATED, 2026-09-04. This note used
to say it "still holds its own copy and should be migrated when its OPEN lane
(`ncaaf-live-cadence`) closes -- editing it now would be the cross-lane write
these guards exist to prevent." That blocker was a PHANTOM: `ncaaf-live-cadence`
never claimed the file, it mentioned it in prose inside its `- Files:` block
("caught by `check_lane_invariants.py`"), which the parser below reads as a
claim. So the deferral was real, correctly observed, and rested on nothing.
Cleared by splicing a top-level bullet before that lane's trailing prose; its
four declared paths were untouched and are still guarded.

What the delay cost is worth recording, because it is the argument for this
module: the copy had drifted in four ways by the time it was migrated, and the
test that was supposed to catch drift had ITSELF been broken since this
extraction -- it scraped `lane-guard.py` for definitions that had moved here.
Worst case, a `- Files:` line naming `scripts/archive_released_lanes.py` yielded
the checker ZERO claims, so its two-holder invariant passed vacuously and
printed INVARIANTS HOLD.

THE MOVE WAS VERBATIM. The functions below are byte-for-byte what
`lane-guard.py` held, comments included, so this extraction changes no
enforcement decision. That was checked, not assumed: the claim set parsed from
the live `lanes.md` before and after the move is IDENTICAL, and
`test_lane_guard_hyphen.py` is green either side.

NOTHING IN HERE DOES I/O, reads an env var, or knows what a hook is. Callers
own the tree, the marker and the exit code -- which is the half of `lane-guard`
that has been wrong three separate times (relpath vs. the worktree, the shared
marker slot, the `.syndicate`/`.claude` exemption) and is deliberately NOT
shared, because each caller wants a different answer to it.
"""
import functools
import os
import re

HEADER_RE = re.compile(r"^###\s")
# Status is the field between the 1st and 2nd em-dash, and it is FREE TEXT.
# Reading it as one word (the old `(\w+)`) silently unprotected a live lane:
# `memory-guard-reclaimable` was relabelled "— DEPLOYED, MEASUREMENT OPEN —",
# whose first word is DEPLOYED, so its four claimed files stopped being
# guarded with nothing reporting it. Match the WORD anywhere in the field:
# accepts "DEPLOYED, MEASUREMENT OPEN", rejects "OPENED"/"REOPENED"/"CLOSED".
LANE_RE = re.compile(r"^###\s+(\S+)\s+—\s*([^—]*)")
OPEN_RE = re.compile(r"\bOPEN\b")
# THE SAME HEADER WRITTEN WITH ASCII HYPHENS. LANE_RE requires U+2014, so a
# header written `### slug - OPEN - ...` did not parse AT ALL -- and an unparsed
# header is an UNGUARDED lane, silently. Measured 2026-08-17: one live lane sat
# in that state with three claimed files unprotected, one of them contended with
# a lane closed minutes earlier; by day's end the digest reported FIVE of them.
#
# The fix is deliberately two-sided, because rejecting alone leaves the gap open:
# these headers are PARSED, so their claims are enforced like any other lane, AND
# reported loudly, and the owning session is blocked from editing until it fixes
# the separator. Protection first, pressure second.
ASCII_LANE_RE = re.compile(r"^###\s+(\S+)\s+-\s*([^-]*)")
# `- Files:` and `- **Files (...):**` are the same field. Measured 2026-08-18:
# 32 of 37 Files declarations used the bare form and 5 used the bold one, and
# those 5 matched NOTHING -- they declared files that no hook could see, which is
# the worst state available: the ledger says a file is held and the guard lets
# anyone edit it.
#
# THE COLON IS OPTIONAL, because two of the five wrap the header across lines and
# the colon lands on the second ("- **Files (all NEW -- collision-checked ...").
# `[^:]*` cannot span a newline, so requiring it would still miss those two.
# Continuation lines are picked up by the `in_files` loop either way.
FILES_RE = re.compile(r"^\s*-\s*\*{0,2}Files\b[^:]*:?(.*)$")
# FIELD_RE MUST learn the bold form at the same time, and this is the dangerous
# half. It is what ENDS a claim block. Teaching FILES_RE about `- **Files` while
# leaving this bare would start the block and never stop it: the fields in these
# blocks run `- **Goal:**`, `- **Files:**`, `- **DELIBERATELY OUT OF SCOPE**`
# with no blank line between them, so the parser would read every later bullet as
# a claim. Over-claiming blocks sessions from files nobody holds, which is a
# different failure and not a smaller one.
FIELD_RE = re.compile(r"^-\s*\*{0,2}\w")
# The extension must START WITH A LETTER. `\w{1,5}` accepted `15.0`, `1.5` and
# every other version-shaped token as a claimed path -- the phantom class
# `learnings.md` named on 2026-08-31 ("reject tokens that do not look like
# paths: catches `1/p`, `15.0`") and which was written up but never fixed here.
# Real extensions are alphabetic; nothing in the repo has a digit-leading one.
# Tokens containing a separator are unaffected -- `_paths_in` accepts those on
# the "/" arm without consulting this pattern at all.
PATHISH_RE = re.compile(r"^[\w.\-]+\.[A-Za-z]\w{0,4}$")


# A bullet inside a `- Files:` block that DISCLAIMS a path rather than claiming
# it. Measured 2026-08-15: `ask-sport-coverage` wrote
# "**NOT claimed, deliberately:** `ask_the_syndicate_adapter.py` -- held by OPEN
# lane `ask-headline-from-board`" and this parser turned that sentence into a
# CLAIM of that file, blocking the lane that actually owned it from editing it.
# The reverse fired at the same time between the same two lanes. `state.md`
# already recorded the defect ("a regex over a hand-written ledger read 'NOT
# claimed, deliberately' as a claim. Read the block, not a pattern match over
# it.") -- this is that fix.
#
# Deliberately matched on INTENT WORDS rather than on formatting: the ledger is
# hand-written and the same disclaimer appears as `**NOT claimed:**`,
# `NOT claimed, deliberately:`, `Collision check: CLEAR`, and
# `Read-only dependency:`. Erring toward skipping is the safe direction here --
# a missed claim leaves an edit unguarded, while a phantom claim blocks the
# lane's own owner and has no override short of editing someone else's ledger.
#
# "not touch" (present tense) was MISSING. Measured 2026-08-19:
# basketball-model-owner wrote "Does NOT touch board_enrichment.py,
# run_live_odds_refresh_worker.py, or wnba_fixture_identity.py (held by
# wnba-live-tier / wnba-phase2-migration)." -- the recognized marker "held by"
# sits AFTER the three filenames, so `_claimable_prefix` had nothing earlier to
# cut at and included all three as claims. That blocked `wnba-edge-263` from
# editing `board_enrichment.py`, a file the sentence explicitly disclaims and
# whose named would-be claimants were both already closed. "not touch" is a
# substring of the existing "not touched", so it subsumes that entry (covers
# both tenses) without changing where either function looks for it.
#
# "read-only reference" was ALSO MISSING. Measured 2026-08-19:
# `nfl-player-props-calibration-fix` wrote "Read-only reference:
# `docs/ai_context/todo.md`" -- an explicit disclaimer, phrased differently
# from the already-recognized "Read-only dependency:" -- and neither
# `_is_disclaimer` nor `_claimable_prefix` recognized it, so the path read as
# a genuine claim. That blocked `nhl-model-owner` from editing `todo.md`, a
# file every lane in this repo edits constantly as a shared append-only
# ledger.
#
# "not taken" was ALSO MISSING -- the third instance of the same class in one
# day. Measured 2026-08-19: `wnba-edge-263` wrote "**BLOCKED, not taken:**
# `scripts/refresh_wnba_oddsapi_props.py`. `lane-guard` caught this live --
# `basketball-model-owner`'s Files block ... explicitly holds WRITE on this
# exact file ... **Not editing it.**" -- a disclaimer stating the OPPOSITE of a
# claim, written specifically BECAUSE this hook had just enforced the real
# owner's claim correctly. Neither `_is_disclaimer` nor `_claimable_prefix`
# recognized "not taken", so the path re-read as `wnba-edge-263`'s OWN claim --
# and blocked `basketball-model-owner`, the file's actual, stated, correctly-
# enforced owner, from editing their own file. A correct block followed by a
# stale record of that block turning into a phantom counter-claim is a new
# failure shape, not a repeat of the first two: those were disclaimers about a
# file the writer never touched; this one is a disclaimer ABOUT THIS HOOK'S
# OWN PRIOR ENFORCEMENT, and it still needs the same fix.
#
# "released"/"claim released" was ALSO MISSING -- the fourth instance,
# measured 2026-08-19 while FIXING the third. `soccer-odds-capture-cadence-
# gap` released `basketball-model-owner`'s completed-but-unclosed claim on
# `artifact_publisher.py` (their own header already said "no further action
# identified as ready") and wrote "**`syndicate/features/shared/
# artifact_publisher.py` claim RELEASED 2026-08-19 by `soccer-odds-capture-
# cadence-gap`**..." into THEIR Files block as the release note. "released"
# was not a recognized marker, so that sentence's own path mention re-read as
# a claim under the still-OPEN `basketball-model-owner` header -- and blocked
# the very session that had just released it, in its own worktree, on the
# very next edit. Same shape as "not taken": a disclaimer about this hook's
# own prior state (here, a claim transfer) needs the same fix as a
# disclaimer about a file never touched.
_DISCLAIMER_MARKERS = (
    "not claimed",
    "collision check",
    "read-only dependency",
    "read-only reference",
    "not touched",
    "not touch",
    "not taken",
    "released",
    "held by",
    "claimed by",
    "ownership checked",
    "zero mentions",
    "no lane",
    # 2026-09-03: `render.yaml` was reported CONTESTED by the two lanes most
    # carefully avoiding it -- both wrote "**never `render.yaml`**", a
    # PROHIBITION, and every marker above spells the same idea a different way
    # ("not touch", "not taken", "released") while `never` was missing. On the
    # repo's highest-blast-radius file, that is the worst place to cry wolf.
    # Safe as a PREFIX cut: a path BEFORE the word is still claimed, so
    # "`a.py` (never deployed)" keeps claiming `a.py`.
    "never",
    # 2026-09-09: THE SAME BUG, SAME FILE, DIFFERENT PHRASING. `render.yaml` was
    # again reported CONTESTED -- held by `bandwidth-controlled-transfer`, whose
    # Files bullet ends "No production code, no deploy, no `render.yaml` -- this
    # lane cannot cause a `blueprint_sync`". A pure PROHIBITION, read as a claim,
    # because the 2026-09-03 fix added `never` and the ledger's other way of
    # spelling a prohibition is a bare negation. Two sessions in a row have now
    # been told the lane most carefully avoiding this file owns it.
    #
    # WHY NOT THE BARE "no ", WHICH IS THE OBVIOUS FIX. Measured over all 2,186
    # `- Files:`-block lines in lanes.md + lanes_closed.md + lanes_history.md:
    # bare "no " changes 13 lines and FIVE of them lose a real claim, because
    # the cut is a PREFIX and "no" is common mid-sentence --
    # "(`_meta` HRR note only -- no coefficient changes), `scripts/fit_mlb_prop_calibration.py`"
    # drops the very file the bullet is claiming. Losing a claim is the WORSE
    # direction: a false contest is loud and gets surfaced, an unclaimed file
    # lets two lanes edit it silently.
    #
    # These five change 4 lines out of 2,186 and every one is a genuine
    # disclaimer; the OPEN-lane claim map goes 70 -> 69 paths, the single
    # difference being `render.yaml` released. Nothing is newly claimed.
    # Re-measure the same way before adding a sixth.
    ", no ",
    ". no ",
    "no deploy",
    "no production code",
    "no code change",
)


def _mask_backticked(line):
    """`line` with every backtick-quoted span blanked out, same length.

    A MARKER INSIDE A PATH IS PART OF THE FILENAME, NOT A DISCLAIMER. Found
    2026-09-03 by a lane that tried to claim `scripts/archive_released_lanes.py`
    -- whose NAME contains "released" -- and got `scripts/archive` instead,
    because `_claimable_prefix` cut at the marker it found inside the filename.
    The cut is a PREFIX, so it did not merely mangle that one token: every path
    listed AFTER it on the same line was dropped too. A three-file Files line
    became one broken token, and both the lane and the guard read that as normal.

    The ledger writes paths in backticks by convention, and every disclaimer
    incident on record puts its marker in PROSE, outside them:
    "**NOT claimed, deliberately:** `x.py`", "Collision check: CLEAR",
    "held by OPEN lane `other`", "**never `render.yaml`**". So blanking the
    quoted spans before looking for markers keeps every one of those working and
    stops the parser reading a filename as a sentence about a filename.

    Positions are preserved (same length) so the caller can cut the ORIGINAL
    string at an index found in the mask.

    SPLIT, NOT A CHARACTER LOOP (lane `lane-claims-parse-memo`, 2026-11-17).
    Splitting on the backtick gives the outside text at even indices and the
    quoted text at odd ones, an unclosed quote included: it is the last, odd
    piece. Joining back on the backtick keeps every backtick and the length.
    That is the per-character toggle this replaced, exactly. The loop was the
    largest self-time in `check_lane_invariants.py` under cProfile: 1.46 s of
    5.85 s (2026-11-16) on Files lines that run to several KB.
    `tests/test_lane_claims_parse_memo.py` compares the two over every line of
    the ledger files and over edge cases.
    """
    parts = line.split("`")
    for i in range(1, len(parts), 2):
        parts[i] = "\x00" * len(parts[i])
    return "`".join(parts)


def _is_disclaimer(line):
    """True when this Files-block bullet talks ABOUT a path instead of claiming it.

    NOT CALLED BY `_claims()` -- kept because `archive_released_lanes.py` reads
    it, and because it documents the predicate `_claimable_prefix` implements
    positionally. It was ALSO named in a comment inside `_claims` that claimed
    it did the skipping; it never has, and that comment is now corrected.
    """
    text = _mask_backticked(line.lstrip("- ").strip().strip("*_")).lower()
    return any(marker in text for marker in _DISCLAIMER_MARKERS)


def _claimable_prefix(line):
    """The part of a Files line that still claims, i.e. everything BEFORE any
    disclaimer marker.

    A DISCLAIMER GOVERNS WHAT FOLLOWS IT, and treating it as a veto over the
    whole line loses real claims. The ledger writes them in one breath:

        - **Files (exclusive to this lane):** `live_refresh_loop.py`,
          `tests/test_pregame_cadence_fixture_aware.py` (new). Collision check
          RUN 2026-08-15 against all OPEN lanes: both CLEAR.

    "Collision check ... CLEAR" is a marker, so a whole-line veto silently
    dropped the test file sitting in front of it -- a file the lane plainly
    claims. Cutting at the marker keeps that path and still discards everything
    the sentence goes on to mention.

    The 2026-08-15 incident is preserved exactly: "**NOT claimed, deliberately:**
    `ask_the_syndicate_adapter.py`" puts the marker at the front, so the
    claimable prefix is empty and the file stays unclaimed -- which is the whole
    reason this machinery exists.
    """
    # Markers are located in the BACKTICK-MASKED copy so a marker word occurring
    # inside a quoted path (`scripts/archive_released_lanes.py`) is not read as a
    # sentence about that path -- see `_mask_backticked`. The mask is the same
    # length as the line, so the index found there cuts the ORIGINAL correctly.
    low = _mask_backticked(line).lower()
    positions = [low.find(m) for m in _DISCLAIMER_MARKERS]
    positions = [p for p in positions if p != -1]
    return line[:min(positions)] if positions else line


def _norm(p):
    """Normalise a claim token, KEEPING a trailing slash as a directory marker.

    `.strip("/")` used to take both ends, which silently turned the ledger's
    own directory notation into a file path that can never exist.
    `mlb-settlement-props-join` wrote `tests/fixtures/settlement_player_box/`
    -- trailing slash, plainly "this directory" -- and it became
    `tests/fixtures/settlement_player_box`, matching NONE of the 6 tracked
    files inside it (measured 2026-09-23). The author used the conventional
    spelling and the parser threw the convention away.

    THE LEADING STRIP STAYS, and the empty result is load-bearing: a bare `/`
    token (prose punctuation reaches this function -- there are 4 such tokens
    in the live ledger) normalises to "" and `_paths_in` drops it. Without
    that, `/` would become a directory claim on the entire repository, held by
    whichever lane's prose contained a stray slash. The dangerous reading of a
    permissive marker is the one to design against.
    """
    p = p.replace("\\", "/")
    trailing = p.endswith("/")
    p = p.strip("/")
    return (p + "/") if (p and trailing) else p


def _paths_in(text):
    """Pull path-looking tokens out of a claim line."""
    out = []
    for tok in re.split(r"[,\s]+", text or ""):
        # STRIP ASYMMETRICALLY. The right side keeps the original set; the
        # left side is the same set MINUS the dot, because a LEADING dot is
        # part of the path, not punctuation.
        #
        # Measured 2026-08-31: the symmetric strip turned `.syndicate/x.md`
        # into `syndicate/x.md`, and since matching is `rel.endswith("/" + f)`,
        # `.syndicate/x.md`.endswith("/syndicate/x.md") is FALSE -- so EVERY
        # claim under a dot-directory (`.syndicate/`, `.claude/`) named a file
        # it could never match and guarded nothing, silently. One live instance:
        # `exchange-join-refusals` on a findings doc.
        #
        # The right side must keep the dot so a trailing sentence period still
        # goes; dropping it there leaves a token like ``x.py`.`` ending in a
        # backtick, which is how the first cut of this fix broke a DIFFERENT
        # claim while repairing this one.
        tok = tok.strip().rstrip("`<>*_()[].,;").lstrip("`<>*_()[],;")
        if not tok or tok.lower() in ("n/a", "none", "fill", "in", "tbd"):
            continue
        if "/" in tok or "\\" in tok or PATHISH_RE.match(tok):
            norm = _norm(tok)
            if norm:
                out.append(norm)
    return out


_BULLET_RE = re.compile(r"^[-*+•]\s+")

# A SHORT label introducing a path list -- `Tests:`, `Also:`, `New:`. Bounded at
# 24 characters ON PURPOSE: `soccer-corners-model-rebuild` writes "Engine files
# are claimed only when stage 2 begins, after stage 1 picks an estimator:" and
# that sentence ends in a colon too. A label is a word or three; a sentence is
# not a label, and the bound is the only thing that tells them apart.
_FILES_LABEL_RE = re.compile(r"^[*_]{0,2}[A-Za-z][\w ()/-]{0,24}[*_]{0,2}:\s*")


def _files_bullet_continues(stripped):
    """True when a NESTED BULLET inside a Files block is still DECLARING paths.

    THE DEFECT THIS CLOSES, measured 2026-09-23. A Files block ended only at a
    blank line or a new top-level field, so every nested bullet under it was
    read as part of the declaration -- including narrative written ten bullets
    deep. `polymarket-ask-pricing` "claimed" `.syndicate/state_polymarket.md`,
    `venue_balance_history.json` and the token `i.e` purely by CITING them in
    prose, and that claim blocked a real edit. An accidental claim is not
    protection: `_claims`'s own comment already says it "moves the moment the
    prose does".

    A declaration is a path list, optionally behind a short label -- the ledger
    writes `- Tests: `test_x.py`, `test_y.py`.` and that IS a claim. Narrative
    starts with a word or a bolded sentence. Once narrative starts the block is
    over: a lane does not return to declaring files halfway down its history.

    NOT APPLIED TO WRAPPED (NON-BULLET) LINES, which keep counting exactly as
    before -- that is the `clv_join.py` shape `_claims` documents, where the
    declaration runs across three physical lines and none of the continuations
    begins with a bullet.

    THE FAILURE DIRECTION IS THE DANGEROUS ONE, so this was measured before it
    shipped, not after: on the live ledger it drops 8 of 138 claims and every
    one is correct BY THE OWNING LANE'S OWN WORDS -- three citations above,
    `- NOT `pipeline/kalshi_odds_refresh.py`, which `kalshi-precap-board-lines`
    holds:` (a disclaimer this parser had been reading as a claim), and four
    engine files their lane says are "claimed only when stage 2 begins". The
    three `- Tests: ...` claims in `book-quotes-splice-repair` SURVIVE, which
    is what the label branch is for -- an earlier cut without it dropped them,
    and dropping a real claim silently unguards a file.

    `check_lane_invariants.py` reports every bullet that ENDS a block while
    naming a path, so a real claim written as prose is visible rather than
    silently gone.
    """
    body = _BULLET_RE.sub("", stripped).strip().lstrip("*_").strip()
    body = _FILES_LABEL_RE.sub("", body, count=1).strip()
    if not body:
        return False
    if body.startswith("`"):
        return True
    token = body.split()[0].strip("`<>*_()[],;.")
    return "/" in token or "\\" in token or bool(PATHISH_RE.match(token))


_LOAN_RE = re.compile(r"\bLOAN\s+from\s+([A-Za-z0-9][A-Za-z0-9._-]*)", re.I)


def _loan_paths(segment):
    """{path: lender_slug} for the comma-fragments of a Files segment that carry a
    `LOAN from <lender>` marker.

    SPLIT ON COMMAS because that is how both real loans were written -- the marker is
    a parenthetical attached to its own path's fragment:

        - Files: a/b.py (LOAN from other-lane, reason...), c/d.py

    A fragment without the marker is an ordinary claim, so an unrelated path on the
    same line is unaffected.
    """
    out = {}
    for frag in str(segment).split(","):
        m = _LOAN_RE.search(frag)
        if not m:
            continue
        for f in _paths_in(frag):
            out[f] = m.group(1)
    return out


def loans(text):
    """Yield (borrower_slug, borrowed_path, lender_slug) for every OPEN lane.

    A loan is NOT a claim: `_claims` deliberately omits these, so the lender stays the
    single holder. `lane-guard` consults this to permit the borrower, and only when the
    lender genuinely claims the path -- see `loan_is_honoured`.
    """
    for slug, f, lender in _loan_entries(text):
        yield slug, f, lender


def loan_is_honoured(text, borrower, rel):
    """The lender slug if `borrower` may write `rel` under a recorded loan, else None.

    A loan is honoured only when the named lender is an OPEN lane that actually claims
    the path. Otherwise the marker is a SELF-GRANT: any lane could write
    `(LOAN from whoever)` and walk through the guard, which would make the guard
    decorative. Checked with `matches`, the same predicate the guard blocks with, so a
    bare-basename claim by the lender counts exactly as it does everywhere else.
    """
    return loan_is_honoured_among(_loan_entries(text), _claims(text), borrower, rel)


def loan_is_honoured_among(loan_entries, holders, borrower, rel):
    """`loan_is_honoured` over entries the caller already derived.

    `lane-guard` passes the claim set it BLOCKS with (origin/main + local additions,
    from `lane_claims_source`) as `holders`. Re-parsing the primary tree's copy here
    instead was the defect measured 2026-10-07: a loan recorded on main was refused
    because the stale primary copy lacked the borrower's block.
    """
    holders = [(slug, f) for slug, f in holders]
    for b_slug, b_path, lender in loan_entries:
        if b_slug != borrower or not matches(rel, b_path):
            continue
        for h_slug, h_path in holders:
            if h_slug == lender and matches(rel, h_path):
                return lender
    return None


# The parenthetical must END with `only` (trailing space/`.`/`;` allowed). MEASURED
# 2026-10-09 over lanes.md: of 432 parenthesised qualifiers on Files lines, 110 say
# ONLY without the word "section" and just 7 use both -- the convention is
# `(the nhl live-lens allowlist and pull entries ONLY)`, not `(... section only)`.
# ENDS-WITH rather than contains is what keeps prose out: `(was SCOPED, recorded
# 2026-09-18 ...)` and `(user decision there: "Take a scoped claim", pull watermark
# functions only; this lane's P2 ...)` are not scope declarations, and a contains
# check would accept the second. Rejecting is the safe direction -- an unrecognised
# qualifier leaves the file contested, which blocks.
# One level of balanced `(...)` is allowed INSIDE the qualifier, so a section
# that names a call -- `(FOOTBALL_WHOLE_LINES_ENV + football_whole_line_sports()
# + ... ONLY)` -- is a section. `[^()]*` rejected it (measured 2026-12-09,
# lane ncaaf-total-close-anchor on live_gameline_join.py), and the file read as
# a whole-file claim.
_SECTION_RE = re.compile(r"\(((?:[^()]|\([^()]*\))*\bonly)[\s.;]*\)", re.I)


def _section_of(fragment):
    """The declared section for a Files-line fragment, or None.

    THE QUALIFIER MUST END WITH `only`. This originally also required the word
    `section`, on the reasoning that a code-scoping `ONLY` is not a section
    declaration and accepting it would permit concurrent writes to code on the
    strength of a comment. MEASURED 2026-10-09, that was built on the RARE form: 110
    of 117 real scope declarations say ONLY without `section`, and the code-scoped
    ones are the most precise of all -- two different named functions in
    `scripts/refresh_nba_oddsapi_props.py`, two different call sites in
    `vendor/.../daily_update_multi_profile.py`. The old rule recognised 7 of 117 and
    produced 5 false contests whose holders had every one declared a distinct scope.

    What still protects this: the caller requires EVERY holder of the path to declare
    a scope and no two to declare the SAME one, and ENDS-WITH keeps prose out. A
    qualifier this does not recognise leaves the file contested, which blocks.
    """
    m = _SECTION_RE.search(str(fragment))
    if not m:
        return None
    return re.sub(r"\s+", " ", m.group(1)).strip().lower()


def _top_level_fragments(segment):
    """A Files segment split on the commas and semicolons OUTSIDE parentheses.

    WHY (leads 2026-11-17 and 2026-12-03, lane ledger-owner). A plain
    `split(",")` cut every section qualifier that itself held a comma, so
    `(_a, _b, the x routes ONLY)` and `(status api + helpers, for PR #156, ONLY)`
    each parsed to NO section: the file read as a whole-file claim and
    contested disjoint section-scoped lanes. The `#` in the second lead was a
    red herring; its `, ONLY` comma was the cause. An unbalanced `)` resets the
    depth to 0 rather than going negative, so a stray bracket cannot swallow
    the rest of the line. Semicolons separate too: some lanes list their files
    with `;`, and a single fragment then carried ONE lane's qualifier onto
    every path in the line.
    """
    out, buf, depth = [], [], 0
    for ch in str(segment):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(depth - 1, 0)
        elif ch in ",;" and depth == 0:
            out.append("".join(buf))
            buf = []
            continue
        buf.append(ch)
    out.append("".join(buf))
    return out


def _section_entries(text):
    """(slug, path, section) for every OPEN lane claim carrying a section qualifier."""
    for slug, seg in _files_segments(text):
        for frag in _top_level_fragments(seg):
            section = _section_of(frag)
            if not section:
                continue
            for f in _paths_in(frag):
                yield slug, f, section


def section_scopes(text):
    """{(slug, path): section} -- the declared section per claim, where one is declared."""
    return {(slug, f): section for slug, f, section in _section_entries(text)}


def sections_are_disjoint(text, current, rel):
    """The current lane's declared section if it may write `rel` alongside other
    section-scoped holders, else None.

    Requires ALL of: this lane declares a section for a claim matching `rel`; every OTHER
    OPEN holder of `rel` also declares one; and no other holder's section equals this
    lane's. Anything else returns None and the caller blocks -- a holder without a
    declaration, or a second lane naming the same section, is a real collision.
    """
    entries, _holders = _section_view(text)
    return sections_are_disjoint_among(entries, _holders_that_can_match(text, rel), current, rel)


@functools.lru_cache(maxsize=4)
def claims_tuple(text):
    """`tuple(_claims(text))`, walked ONCE per text and shared by every reader in
    the process. Same safety argument as `_section_view`: the walk is pure, and
    the key is the text. `check_lane_invariants.claims` and `_section_view`
    both read it, so a run walks `lanes.md` for claims once, not twice (lane
    `lane-invariants-speed-2`, 2026-11-17)."""
    return tuple(_claims(text))


@functools.lru_cache(maxsize=4)
def _holder_index(text):
    """({basename: ((slug, claim), ...)} for file claims, (directory claims, ...)).

    A FILE claim can match `rel` only when their last path components are equal:
    every arm of `matches` is equality or a "/"-suffix. A DIRECTORY claim matches
    by prefix, so it is always a candidate. See `claim_groups` for the same
    argument.
    """
    by_base, dirs = {}, []
    for slug, claim in claims_tuple(text):
        if claim.endswith("/"):
            dirs.append((slug, claim))
        else:
            by_base.setdefault(claim.rsplit("/", 1)[-1], []).append((slug, claim))
    return {k: tuple(v) for k, v in by_base.items()}, tuple(dirs)


def _holders_that_can_match(text, rel):
    """The claims in `text` that can match `rel`: a SUPERSET of those that do.

    `sections_are_disjoint_among` skips every holder that does not match, and its
    answer does not depend on holder order. So passing these instead of all ~395
    claims gives the same answer, for 43 calls a run instead of 43 x 395
    `matches`. A `rel` ending in "/" has no basename, and only directory claims
    can match it.
    """
    by_base, dirs = _holder_index(text)
    base = "" if rel.endswith("/") else rel.rsplit("/", 1)[-1]
    return by_base.get(base, ()) + dirs


@functools.lru_cache(maxsize=4)
def _section_view(text):
    """(section entries, claims) for `text`, each parsed ONCE per text.

    WHY (lane `lane-claims-parse-memo`, 2026-11-17). `sections_are_disjoint`
    is asked once per holder of every contested file, and each call walked all
    of `lanes.md` twice: once for `_section_entries`, once for `_claims`.
    `check_lane_invariants.py` made 43 calls on a 563 KB `lanes.md`, so that was
    86 walks of one unchanged text. In-process, those calls took 1.17-1.59 s of
    a 2.6 s `main` (x64 python, primary tree). This was the critical path of the
    session-start hook.

    SAFE TO CACHE because both walkers are pure: they read only `text` and this
    module's constants, with no I/O and no clock. The key is the text itself, so
    an edited `lanes.md` is a different key and gets a fresh parse; nothing can
    serve a stale answer for a changed file. The values are TUPLES, so no caller
    can mutate the cached copy. `maxsize` is small on purpose: a caller holds
    one or two texts at a time (the primary copy and origin/main's), and each
    entry pins its text in memory.

    `lane-guard` never reaches this. It calls `sections_are_disjoint_among`
    directly, over the entries `lane_claims_source` derives.
    """
    return tuple(_section_entries(text)), claims_tuple(text)


def sections_are_disjoint_among(section_entries, holders, current, rel):
    """`sections_are_disjoint` over entries the caller already derived -- see
    `loan_is_honoured_among` for why `lane-guard` needs this form."""
    scopes = {(slug, f): section for slug, f, section in section_entries}
    mine = None
    for (slug, f), section in scopes.items():
        if slug == current and matches(rel, f):
            mine = section
            break
    if not mine:
        return None
    for slug, f in holders:
        if slug == current or not matches(rel, f):
            continue
        theirs = None
        for (s2, f2), section in scopes.items():
            if s2 == slug and matches(rel, f2):
                theirs = section
                break
        if theirs is None or theirs == mine:
            return None
    return mine


def _claims(text):
    """Yield (slug, claimed_path) for every OPEN lane."""
    slug = None
    open_lane = False
    in_files = False
    for line in text.splitlines():
        # Every "### " line ends the previous lane, parseable or not. Without
        # this branch a header that fails LANE_RE (e.g. "### (superseded lane
        # detail...)") fell through and INHERITED the previous lane's open
        # state, attributing its Files block to the wrong slug.
        if HEADER_RE.match(line):
            m = LANE_RE.match(line)
            if not m:
                # Malformed separator: still a lane, still claims its files.
                m = ASCII_LANE_RE.match(line)
            if m:
                slug = m.group(1)
                open_lane = bool(OPEN_RE.search(m.group(2)))
            else:
                slug, open_lane = None, False
            in_files = False
            continue

        m = FILES_RE.match(line)
        if m:
            in_files = True
            if open_lane:
                # THE SAME DISCLAIMER-STRIPPING CONTINUATION LINES ALREADY GET.
                # Measured 2026-08-18: `basketball-model-owner`'s Files line ran
                # "- Files: <real paths>. ... Collision check: no other OPEN lane
                # claims any `data/wnba_source/**` path (grepped `lanes.md`,
                # clean)." all on ONE physical line (no colon before "Files:",
                # so [^:]* stops at the FIRST colon and (.*) swallows the whole
                # rest of the line, disclaimer included). `lanes.md` -- mentioned
                # only as the file that WAS grepped, not a claim -- got read as
                # this lane's own path and blocked an unrelated worktree session
                # from writing `.syndicate/lanes.md` at all. Continuation lines
                # already run through `_claimable_prefix` for exactly this
                # reason; the initial line never did, which is the gap.
                _seg = _claimable_prefix(m.group(1))
                _loaned = _loan_paths(_seg)
                for f in _paths_in(_seg):
                    # A BORROWED path is not a claim. Leaving it in the claim set is
                    # what deadlocked three lanes on 2026-10-06, including the owner.
                    if f in _loaned:
                        continue
                    yield slug, f
            continue

        if in_files:
            stripped = line.strip()
            # A new top-level field ("- Goal:", "- Hypothesis:") or a blank
            # run ends the claim block; nested bullets continue it.
            if not stripped or (FIELD_RE.match(line) and not line[:1].isspace()):
                in_files = False
                continue
            # WRAPPED CONTINUATION LINES COUNT, not just nested `-` bullets.
            # Requiring a leading "-" missed the commonest shape in this file --
            # a Files declaration wrapped across lines:
            #
            #   - Files (claimed 2026-08-15, collision check CLEAR via ...
            #     own `_claims()`): `syndicate/features/shared/clv_join.py`,
            #     `tests/test_clv_close_timing.py` (new).
            #
            # Both paths live on lines that begin with a word, so both were
            # invisible. `clv_join.py` looked guarded only because the SAME name
            # appears in prose further down under a `-`, which the block used to
            # run into; the real declaration never parsed. An accidental claim
            # from prose is not protection -- it moves the moment the prose does.
            #
            # Safe because the block is bounded: FIELD_RE ends it at the next
            # top-level field, so only the declaration's own lines are read, and
            # `_claimable_prefix` still cuts at "NOT claimed, deliberately".
            # (An earlier version of this comment credited `_is_disclaimer`,
            # which `_claims` has never called. Corrected 2026-09-03.)
            # NARRATIVE ENDS THE DECLARATION. See `_files_bullet_continues`:
            # nested bullets continue a Files block only while they are still
            # path lists, because everything below a lane's declaration is its
            # history and citing a file there is not claiming it.
            if _BULLET_RE.match(stripped) and not _files_bullet_continues(stripped):
                in_files = False
                continue
            if open_lane:
                _seg = _claimable_prefix(stripped).lstrip("- ")
                _loaned = _loan_paths(_seg)
                for f in _paths_in(_seg):
                    if f in _loaned:
                        continue
                    yield slug, f


def _malformed_headers(text):
    """Lane headers needing U+2014 that were written with ASCII hyphens.

    Returns [(slug, header_line)]. These DO parse for claim purposes (see
    `_claims`) so no lane goes unguarded -- but every other reader keyed on the
    em-dash, including the session-start digest, still disagrees about them.
    """
    out = []
    for line in text.splitlines():
        if not HEADER_RE.match(line):
            continue
        if LANE_RE.match(line):
            continue
        m = ASCII_LANE_RE.match(line)
        if m and OPEN_RE.search(m.group(2)):
            out.append((m.group(1), line.strip()))
    return out


# --- Convenience wrappers. These are the ONLY new code in this file. ---


def claims_by_path(text):
    """{claimed_path: {slug, ...}} over every OPEN lane."""
    out = {}
    for slug, f in _claims(text):
        out.setdefault(f, set()).add(slug)
    return out


def claims_lost_to_disclaimer(text, open_only=True):
    """Paths a Files line NAMES but `_claimable_prefix` cuts away.

    WHY THIS EXISTS, and why it reports rather than changes the cut.

    `_claimable_prefix` truncates a Files line at the first disclaimer marker,
    and the cut is a PREFIX -- so every path listed AFTER the marker is dropped
    too. That is correct for a prohibition ("no `render.yaml`") and silently
    wrong for a sentence that merely MENTIONS another lane before continuing to
    claim ("`a.py` (loop ONLY, no rate change), `b.py`" cuts at ", no ").

    `_DISCLAIMER_MARKERS` records its own blast radius as "4 lines out of 2,186
    and every one is a genuine disclaimer". RE-MEASURED 2026-09-24 against the
    live `lanes.md`: **18 Files lines lose a path and 17 of them are OPEN
    lanes** -- `web-memory-guard` keeps 0 of 3 (it loses `render.yaml`,
    `gunicorn.conf.py` and its own test), `soccer-live-fotmob-fixture-cache`
    keeps 0 of 3, `accuracy-assessment-0914` keeps 6 of 23. A lane can believe
    it holds files that every other session sees as free.

    THE CUT IS NOT CHANGED HERE, DELIBERATELY. Loosening it would newly contest
    files across seventeen lanes at once and could block sessions mid-work, and
    the marker list is the product of three measured incidents on `render.yaml`
    alone. This module's own reasoning says which direction to fail:

        "Losing a claim is the WORSE direction: a false contest is loud and
         gets surfaced, an unclaimed file lets two lanes edit it silently."

    So the loss is made LOUD instead. Callers resolve the dropped tokens
    against the worktree to separate real paths from the noise the extractor
    also picks up (`Yes/No`, `2b/3`, `origin/main`).

    Yields `(slug, open_lane, marker, lost_paths)`; `marker` is the disclaimer
    text that caused the cut, so a report can name the words to rewrite.
    """
    slug = None
    open_lane = False
    for line in text.splitlines():
        if HEADER_RE.match(line):
            m = LANE_RE.match(line) or ASCII_LANE_RE.match(line)
            if m:
                slug = m.group(1)
                open_lane = bool(OPEN_RE.search(m.group(2)))
            else:
                slug, open_lane = None, False
            continue
        fm = FILES_RE.match(line)
        if not fm:
            continue
        if open_only and not open_lane:
            continue
        body = fm.group(1)
        kept = set(_paths_in(_claimable_prefix(body)))
        lost = sorted(set(_paths_in(body)) - kept)
        if not lost:
            continue
        low = _mask_backticked(body).lower()
        hits = sorted((low.find(mk), mk) for mk in _DISCLAIMER_MARKERS if low.find(mk) != -1)
        yield slug, open_lane, (hits[0][1] if hits else ""), lost


def matches(rel, claimed):
    """The claim-vs-path test, exactly as `lane-guard.main()` writes it.

    Shared so a second caller cannot invent a subtly different one. The
    suffix arms are what let a bare `check_lane_invariants.py` in the ledger
    guard `scripts/check_lane_invariants.py` on disk -- and `learnings.md`
    records a case where a suffix match hid a path bug by accident, so this
    is deliberately NOT tightened here without re-reading that entry.
    """
    if claimed.endswith("/"):
        # A DIRECTORY CLAIM GUARDS ITS SUBTREE. Trailing slash is how the
        # ledger already writes "this directory" (see `_norm`); before
        # 2026-09-23 it guarded nothing at all, which is worse than either
        # reading. Only claims WRITTEN with the slash take this branch, so no
        # existing file claim changes meaning -- measured blast radius on the
        # live ledger the day it shipped: one claim, six files.
        return rel.startswith(claimed)
    return rel == claimed or rel.endswith("/" + claimed) or claimed.endswith("/" + rel)


def same_file(a, b):
    """True when two CLAIM SPELLINGS guard the same file, by the guard's rule.

    `matches(rel, claimed)` answers "does this claim guard this PATH ON DISK",
    so it has a side that is a real path. A reader asking "do these two claims
    collide" has two claims and no path, and the arms are not symmetric as
    written -- so it must ask in both directions or it gets half an answer.

    WHY THIS EXISTS, measured 2026-09-23. `claims_by_path` keys on the path AS
    SPELLED, and `check_lane_invariants.contested_files` grouped on that key.
    So `state_polymarket.md` (claimed by `polymarket-ask-pricing`) and
    `.syndicate/state_polymarket.md` (claimed by
    `polymarket-corners-btts-order-branch`) were counted as TWO files with one
    holder each, and the contested-files check printed nothing while two OPEN
    lanes held one file. `lane-guard` was never fooled -- it calls `matches`
    and blocked correctly -- so the defect was entirely in the REPORT.

    That is the worse half to have wrong. Enforcement failing is loud: someone
    is stopped and comes looking. A census that under-reports is silent, and
    the census is what a session reads to decide a file is free to take. Same
    shape as `open_lanes_under_archived`'s docstring one file over, in the
    opposite direction: that one over-reported and "reads as vigilance", this
    one under-reports and reads as an all-clear.
    """
    return matches(a, b) or matches(b, a)


def claim_groups(by_spelling):
    """[(spellings, slugs)] -- claims grouped by the FILE they guard.

    TAKES THE {path: {slug}} MAPPING, NOT THE LEDGER TEXT. It only needs the
    mapping, and taking text would have forced every caller to re-parse -- or,
    worse, forced a SIGNATURE CHANGE on `contested_files`, which is how the
    first cut of this fix broke `test_lane_guard_prohibition_marker.py`: that
    file calls it with a claim set, and a caller I had already listed in a grep
    and not read. Callers with text pass `claims_by_path(text)`; callers with a
    claim set build the mapping themselves.

    `claims_by_path` remains the right answer for "who claimed this exact
    string"; this is the right answer for "how many lanes hold this file",
    which is the only question a contest check is asking.

    Grouping is transitive ON PURPOSE, and it is not over-merging. A BARE
    claim like `cards.py` genuinely guards `mlb/cards.py` AND `nba/cards.py`
    -- that is what `lane-guard` does with it -- so a group that pulls all
    three together is reporting the enforcement, not exceeding it. The
    spellings are returned alongside the slugs so a reader can see WHY three
    names became one file instead of having to re-derive it.
    """
    spellings = sorted(by_spelling)
    parent = {s: s for s in spellings}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    # ONLY PAIRS THAT CAN BE THE SAME FILE ARE COMPARED (lane
    # `lane-invariants-speed-2`, 2026-11-17). Comparing every pair cost 58 ms
    # (124-182 ms under load) for ~350 spellings, about 61,000 pairs.
    # The pruning keeps every edge:
    #   * Two FILE spellings (no trailing slash) are the same file only by
    #     equality or by one being a "/"-suffix of the other, and either way their
    #     last path components are equal. So they are compared only within one
    #     basename bucket.
    #   * A DIRECTORY spelling (trailing slash) matches by prefix, so it is still
    #     compared with every spelling.
    # That is the same edge set as before. Union-find gives the same components
    # whatever order the edges come in, and the result below is built from the
    # components alone: iterated in sorted order, with sorted names and slugs.
    buckets = {}
    for s in spellings:
        if not s.endswith("/"):
            buckets.setdefault(s.rsplit("/", 1)[-1], []).append(s)
    pairs = [(a, b) for group in buckets.values()
             for i, a in enumerate(group) for b in group[i + 1:]]
    pairs += [(d, s) for d in spellings if d.endswith("/") for s in spellings if s != d]
    for a, b in pairs:
        if same_file(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                parent[rb] = ra

    grouped = {}
    for s in spellings:
        root = find(s)
        names, slugs = grouped.setdefault(root, (set(), set()))
        names.add(s)
        slugs.update(by_spelling[s])
    return [(sorted(n), sorted(s)) for n, s in grouped.values()]


# WHERE A TREE CAN LIVE, by the shape of the path alone (this module does no
# I/O, so these are lexical). Each names a directory whose CHILD is a tree root:
#   <repo>/.claude/worktrees/<name>/   -- the Claude desktop app's session worktrees
#   <...>/syndicate-sessions/<lane>/   -- `scripts/session_worktree.py`'s DEFAULT_ROOT
# A worktree anywhere else is still judged correctly by `is_exempt`: see the
# no-tree fallback there.
_DESKTOP_WORKTREES = (".claude", "worktrees")
_SESSION_WORKTREES = "syndicate-sessions"
_ABS_RE = re.compile(r"^(?:[A-Za-z]:/|/)")


def _segments(path):
    return [s for s in path.replace("\\", "/").split("/") if s not in ("", ".")]


def _fold(path):
    """Slash-normalised, case-folded the way this OS compares paths."""
    return os.path.normcase(path.replace("\\", "/")).replace("\\", "/").rstrip("/")


def tree_relative(path, roots=()):
    """`path` relative to the root of the Syndicate TREE it lives in, or None.

    The tree is, in this order:
      1. the INNERMOST `.claude/worktrees/<name>/` or `syndicate-sessions/<lane>/`
         segment pair in the path -- a desktop-app or `session_worktree.py` tree;
      2. the longest of `roots` (absolute tree roots the caller knows, e.g.
         `CLAUDE_PROJECT_DIR`) that the path sits under;
      3. for a RELATIVE path with no `..` escape: the path is already
         tree-relative, which is how every `lanes.md` claim is written.
    None when none applies -- an absolute path in a tree the caller did not
    name, or a `../` escape.

    Rule 1 is lexical ON PURPOSE. A desktop worktree sits INSIDE the primary
    tree, so "relative to the primary root" gives `.claude/worktrees/<name>/...`
    for its every file -- the `.claude/` prefix the exemption keys on. And a
    filesystem walk for the nearest `.syndicate/lanes.md` falls through to the
    primary tree for a half-removed worktree (`learnings`: worktrees are left
    as empty dirs), with the same result. The path's own shape cannot be wrong
    in either way.
    """
    segs = _segments(path)
    folded = [s.lower() for s in segs]
    for i in range(len(segs) - 1, -1, -1):
        if (folded[i] == _DESKTOP_WORKTREES[0] and i + 2 < len(segs)
                and folded[i + 1] == _DESKTOP_WORKTREES[1]):
            return "/".join(segs[i + 3:])
        if folded[i] == _SESSION_WORKTREES and i + 1 < len(segs):
            return "/".join(segs[i + 2:])

    norm = path.replace("\\", "/")
    if _ABS_RE.match(norm):
        here = _fold(norm)
        best = None
        for root in roots or ():
            if not root:
                continue
            r = _fold(root)
            if r and (here == r or here.startswith(r + "/")) and (best is None or len(r) > len(best)):
                best = r
        if best is None:
            return None
        return "/".join(_segments(norm[len(best):]))

    if segs and segs[0] == "..":
        return None
    return "/".join(segs)


def _exempt_rel(rel):
    """The exemption, on a TREE-RELATIVE path: `.syndicate/**` and `.claude/**`,
    but never `.claude/worktrees/**`, which holds other trees' CODE."""
    r = rel.lower()
    if r == ".syndicate" or r.startswith(".syndicate/"):
        return True
    if r == ".claude" or r.startswith(".claude/"):
        return not (r == ".claude/worktrees" or r.startswith(".claude/worktrees/"))
    return False


def is_exempt(path, roots=()):
    """True for the ledger and the harness config, which are never lane-guarded.

    Same predicate `lane-guard.main()` applies, and it is load-bearing for any
    reconciliation built on top: `.syndicate/lanes.md` is claimed by an OPEN
    lane RIGHT NOW and is modified constantly by every session that
    checkpoints. A watcher without this exemption warns forever, and a warning
    that always fires is one people learn to scroll past -- which is how this
    repo has already lost two guards.

    JUDGED RELATIVE TO THE TREE THE PATH LIVES IN (`tree_relative`), as of
    2026-11-14 (lane `lane-guard-desktop-worktree-exempt`). This used to check
    for a `.syndicate`/`.claude` segment ANYWHERE in the path -- the 2026-08-18
    fix for `C:/tmp/syndicate-sessions/<lane>/` worktrees, whose root-relative
    path is a `../..` escape. But the Claude desktop app puts every session
    worktree at `<repo>/.claude/worktrees/<name>/`, so EVERY file in such a
    worktree has a `.claude` segment and was exempt. Measured 2026-11-14: an
    Edit of `scripts/live_totals_width_fit.py`, claimed by 2 OPEN lanes, from a
    `.claude/worktrees` session exited 0 with no message, while the same edit in
    the primary tree or a `syndicate-sessions` tree was BLOCKED. `lane-guard`
    and `scope-guard` were both inert there.

    A path in NO tree this can name (an absolute path under none of `roots`)
    keeps the old segment rule. That is safe because the one layout where the
    segment rule is wrong -- a tree living under a `.claude` directory -- is
    recognised by shape in `tree_relative` rule 1 and never reaches it; and it
    keeps paths outside every repo (`~/.claude/projects/.../memory/`) exactly
    as exempt as they were.
    """
    rel = tree_relative(path, roots)
    if rel is None:
        norm = _norm(path)
        return any(
            norm == marker or norm.startswith(marker + "/") or ("/" + marker + "/") in ("/" + norm)
            for marker in (".syndicate", ".claude")
        )
    return _exempt_rel(rel)


def _loan_entries(text):
    """(borrower_slug, borrowed_path, lender_slug) over OPEN lanes.

    Walks the SAME way `_claims` does -- header state, Files block bounds, the
    disclaimer prefix cut -- so a loan cannot be read out of a lane's narrative or
    out of a CLOSED lane. Duplicated structure rather than a shared generator because
    `_claims` is a public, heavily-called contract whose shape several callers depend
    on; a second small walker is cheaper than changing that shape.
    """
    slug = None
    open_lane = False
    in_files = False
    for line in text.splitlines():
        if HEADER_RE.match(line):
            m = LANE_RE.match(line) or ASCII_LANE_RE.match(line)
            if m:
                slug = m.group(1)
                open_lane = bool(OPEN_RE.search(m.group(2)))
            else:
                slug, open_lane = None, False
            in_files = False
            continue
        m = FILES_RE.match(line)
        if m:
            in_files = True
            if open_lane:
                for f, lender in _loan_paths(_claimable_prefix(m.group(1))).items():
                    yield slug, f, lender
            continue
        if in_files:
            stripped = line.strip()
            if not stripped or (FIELD_RE.match(line) and not line[:1].isspace()):
                in_files = False
                continue
            if _BULLET_RE.match(stripped) and not _files_bullet_continues(stripped):
                in_files = False
                continue
            if open_lane:
                seg = _claimable_prefix(stripped).lstrip("- ")
                for f, lender in _loan_paths(seg).items():
                    yield slug, f, lender


def _files_segments(text):
    """(slug, claimable_segment) for every OPEN lane's Files declaration lines.

    The same walk `_claims` performs, factored out for the readers that need the TEXT of
    a declaration rather than the paths in it (section qualifiers, loan markers).
    """
    slug = None
    open_lane = False
    in_files = False
    for line in text.splitlines():
        if HEADER_RE.match(line):
            m = LANE_RE.match(line) or ASCII_LANE_RE.match(line)
            if m:
                slug = m.group(1)
                open_lane = bool(OPEN_RE.search(m.group(2)))
            else:
                slug, open_lane = None, False
            in_files = False
            continue
        m = FILES_RE.match(line)
        if m:
            in_files = True
            if open_lane:
                yield slug, _claimable_prefix(m.group(1))
            continue
        if in_files:
            stripped = line.strip()
            if not stripped or (FIELD_RE.match(line) and not line[:1].isspace()):
                in_files = False
                continue
            if _BULLET_RE.match(stripped) and not _files_bullet_continues(stripped):
                in_files = False
                continue
            if open_lane:
                yield slug, _claimable_prefix(stripped).lstrip("- ")
