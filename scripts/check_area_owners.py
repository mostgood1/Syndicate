#!/usr/bin/env python3
"""Every area has exactly one owner lane, and every OPEN lane names one area.

User decision 2026-11-29 ("Yes, as drawn", project thread "Assign one owner per
sport, endpoint and feature"): the app is split into the areas listed in
`.syndicate/owners.md`; each has ONE owner lane, and every other OPEN lane in
`.syndicate/lanes.md` is a child of one area via an `- Area: <slug>` line.

WHY THE OWNER IS A LANE AND THIS IS A CHECK, not a role or a message. The
coordinator role sat on one session; that session was archived and the guard
built on it became a silent total block (2026-08-18). A lane outlives its
session, and a check at session start outlives everyone's memory.

Findings (each one line):

  NO_OWNER        area's owner lane is not OPEN under `## OPEN` (or is absent)
  BAD_CARETAKER   area has no owner lane and its caretaker is not a known area
  TWO_AREAS       one lane is named owner by two areas
  NO_AREA         OPEN lane carries no `- Area:` line
  UNKNOWN_AREA    OPEN lane names an area owners.md does not define
  OWNER_MISMATCH  an owner lane's `- Area:` names a different area than its row
  CROSS_AREA      a lane claims a path in ANOTHER area's scope and none of its own
                  areas' scope, with no `- Cross-area: <slug>` line naming it
  OWNER_OVERLOAD  one session drives more than MAX_OWNER_LANES owner lanes
  TOO_MANY_KIDS   an area has more than MAX_CHILDREN open child lanes
  OWNER_QUIET     an owner lane's newest dated entry is older than QUIET_DAYS

Advisories (full report and --json only; never counted, never enforced, never in --digest):

  STALE_CHILD      a child lane's newest dated entry is older than STALE_CHILD_DAYS:
                   its owner reads it, closes it, or folds it into the owner block
  LEAD_UNCONFIRMED an open `area:` lead in leads.md still carries the ledger's
                   "ledger guess <date> ... owner confirm" tag after LEAD_CONFIRM_DAYS
                   (tags added 2026-12-03, PR #154); counted per area

Claims are read with lane-guard's OWN parser (`lane_claims._claims`), never a
copy: on 2026-08-18 a simplified copy saw 70 claims where the guard saw 102.

EXIT. 0 when clean. With findings: 0 while WARN-ONLY (today before
ENFORCE_FROM, or SYNDICATE_AREA_OWNERS_ENFORCE=off), else 1, which the
session-start digest reports as LEDGER INCOHERENT. It never blocks an edit, a
reading or a deploy; lane-guard and the deploy locks do that.

Usage:
    python scripts/check_area_owners.py            # full report
    python scripts/check_area_owners.py --digest   # one line for session start
    python scripts/check_area_owners.py --json
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import json
import os
import pathlib
import re
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
OWNERS = REPO / ".syndicate" / "owners.md"
LANES = REPO / ".syndicate" / "lanes.md"

ENFORCE_FROM = dt.date(2026, 12, 7)   # warn-only for the first week (plan, 2026-11-29)
MAX_OWNER_LANES = 2
MAX_CHILDREN = 4
QUIET_DAYS = 7
STALE_CHILD_DAYS = 7
LEAD_CONFIRM_DAYS = 7
LEAD_STALE_DAYS = 21
LEAD_DATE_RE = re.compile(r"^- \[ \] (20\d\d-\d\d-\d\d)")
LEAD_AREA_RE = re.compile(r"\barea:([a-z0-9][a-z0-9-]*)")
LEADS = REPO / ".syndicate" / "leads.md"
GUESS_RE = re.compile(r"area:([a-z0-9][a-z0-9-]*) \(ledger guess (20\d\d-\d\d-\d\d)")

# Built from a codepoint so this source stays ASCII (same reason as lane_open.py).
EM = chr(0x2014)
HEADER_RE = re.compile(r"^###\s")
LANE_HDR_RE = re.compile(r"^###\s+(\S+)\s+(?:" + EM + r"|-)\s*(.*)$")
# The FIRST word of the status decides: "CLOSED 2026-11-29 (BLOCKED since ...)" is closed.
STATUS_OPEN_RE = re.compile(r"^\s*\**(OPEN|BLOCKED)\b")
SESSION_RE = re.compile(r"\bsession\s+(\S+)")
AREA_RE = re.compile(r"^\s*-\s*\*{0,2}Area\*{0,2}\s*:\s*`?([a-z0-9][a-z0-9-]*)`?", re.I)
CROSS_RE = re.compile(r"^\s*-\s*\*{0,2}Cross-area\*{0,2}\s*:\s*(.+)$", re.I)
DATE_RE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
TICK_RE = re.compile(r"`([^`]+)`")


# ---------------------------------------------------------------- parsing

def parse_owners(text: str) -> dict[str, dict]:
    """Rows of the table under `## Areas`. Keyed by area slug, in file order."""
    areas: dict[str, dict] = {}
    in_section = False
    header: list[str] | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = line.strip().lower().startswith("## areas")
            header = None
            continue
        if not in_section or not line.lstrip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            header = [c.lower() for c in cells]
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        row = dict(zip(header, cells))
        slug = row.get("area", "").strip("`")
        if not slug:
            continue

        def items(col: str) -> list[str]:
            raw = row.get(col, "")
            got = TICK_RE.findall(raw)
            return got if got else [x.strip() for x in raw.split(";")
                                    if x.strip() and x.strip() != "-"]

        def single(col: str) -> str | None:
            v = row.get(col, "").strip().strip("`")
            return None if v in ("", "-") else v

        areas[slug] = {
            "routes": items("routes"),
            "paths": items("paths"),
            "owner": single("owner lane"),
            "caretaker": single("caretaker"),
            "since": row.get("since", ""),
        }
    return areas


def _open_section(text: str) -> str:
    m = re.search(r"^##\s+OPEN\b.*$", text, re.M)
    if not m:
        return ""
    nxt = re.search(r"^##\s", text[m.end():], re.M)
    return text[m.start(): m.end() + (nxt.start() if nxt else len(text))]


def parse_lanes(text: str) -> dict[str, dict]:
    """OPEN/BLOCKED blocks under `## OPEN`: slug -> session, area, cross, dates."""
    lanes: dict[str, dict] = {}
    cur: dict | None = None
    for line in _open_section(text).splitlines():
        if HEADER_RE.match(line):
            cur = None
            m = LANE_HDR_RE.match(line)
            if not m:
                continue
            slug, rest = m.group(1), m.group(2)
            status = rest.split(EM)[0] if EM in rest else rest
            if not STATUS_OPEN_RE.match(status):
                continue
            sm = SESSION_RE.search(rest)
            cur = lanes.setdefault(slug, {
                "session": sm.group(1) if sm else "",
                "area": None, "cross": set(), "dates": [], "header": line,
            })
            cur["dates"] += DATE_RE.findall(line)
            continue
        if cur is None:
            continue
        am = AREA_RE.match(line)
        if am and cur["area"] is None:
            cur["area"] = am.group(1).lower()
        cm = CROSS_RE.match(line)
        if cm:
            cur["cross"].update(SLUG_RE.findall(cm.group(1).lower()))
        if not (am or cm):   # the Area/Cross-area lines' own dates are not activity
            cur["dates"] += DATE_RE.findall(line)
    return lanes


def lane_claims(text: str) -> dict[str, list[str]]:
    """slug -> claimed paths, via lane-guard's own parser (fails open to {})."""
    sys.path.insert(0, str(REPO / ".claude" / "hooks"))
    try:
        import lane_claims as lc  # type: ignore
    except Exception:
        return {}
    out: dict[str, list[str]] = {}
    for slug, path in lc._claims(_open_section(text)):
        out.setdefault(slug, []).append(path.replace("\\", "/").lstrip("./"))
    return out


def path_areas(path: str, areas: dict[str, dict]) -> set[str]:
    return {a for a, row in areas.items()
            if any(fnmatch.fnmatch(path, g) for g in row["paths"])}


# ---------------------------------------------------------------- checks

def check(owners_text: str, lanes_text: str, today: dt.date) -> list[tuple[str, str]]:
    areas = parse_owners(owners_text)
    lanes = parse_lanes(lanes_text)
    claims = lane_claims(lanes_text)
    out: list[tuple[str, str]] = []

    owner_of: dict[str, str] = {}          # owner lane slug -> area
    for area, row in areas.items():
        own = row["owner"]
        if own is None:
            ct = row["caretaker"]
            if ct not in areas or ct == area:
                out.append(("BAD_CARETAKER", f"{area}: no owner lane and caretaker {ct!r} is not another area"))
            continue
        if own in owner_of:
            out.append(("TWO_AREAS", f"{own}: owner of both {owner_of[own]} and {area}"))
            continue
        owner_of[own] = area
        if own not in lanes:
            out.append(("NO_OWNER", f"{area}: owner lane {own} is not OPEN under ## OPEN"))

    per_session: dict[str, list[str]] = {}
    children: dict[str, list[str]] = {}
    for slug, ln in lanes.items():
        own_area = owner_of.get(slug)
        area = ln["area"] or own_area
        if own_area:
            if ln["area"] and ln["area"] != own_area:
                out.append(("OWNER_MISMATCH", f"{slug}: owns {own_area} but its Area line says {ln['area']}"))
            if ln["session"]:
                per_session.setdefault(ln["session"], []).append(slug)
            dates = sorted(ln["dates"])
            if dates:
                try:
                    newest = dt.date.fromisoformat(dates[-1])
                except ValueError:
                    newest = None
                if newest and (today - newest).days > QUIET_DAYS:
                    out.append(("OWNER_QUIET", f"{slug} ({own_area}): newest entry {newest}, {(today - newest).days} days ago"))
        elif ln["area"] is None:
            out.append(("NO_AREA", f"{slug}: no '- Area:' line"))
            continue
        elif ln["area"] not in areas:
            out.append(("UNKNOWN_AREA", f"{slug}: area {ln['area']!r} is not in owners.md"))
            continue
        else:
            children.setdefault(ln["area"], []).append(slug)

        allowed = {area} | ln["cross"]
        foreign: dict[str, set[str]] = {}
        for path in dict.fromkeys(claims.get(slug, [])):
            hit = path_areas(path, areas)
            if hit and not (hit & allowed):
                for h in hit:
                    foreign.setdefault(h, set()).add(path)
        if foreign:
            parts = ", ".join(f"{h} ({len(ps)} path{'s' if len(ps) > 1 else ''}, e.g. {sorted(ps)[0]})"
                              for h, ps in sorted(foreign.items()))
            out.append(("CROSS_AREA", f"{slug} ({area}): claims in {parts}; add '- Cross-area: "
                        f"{' '.join(sorted(foreign))}' and a pointer line in each owner block"))

    for sess, owned in per_session.items():
        if len(owned) > MAX_OWNER_LANES:
            out.append(("OWNER_OVERLOAD", f"session {sess}: drives {len(owned)} owner lanes ({', '.join(owned)})"))
    for area, kids in children.items():
        if len(kids) > MAX_CHILDREN:
            out.append(("TOO_MANY_KIDS", f"{area}: {len(kids)} open children (max {MAX_CHILDREN})"))
    return out


def advisories(owners_text: str, lanes_text: str, leads_text: str,
               today: dt.date) -> list[tuple[str, str]]:
    """Owner to-dos that are not ledger faults: stale children, unconfirmed lead areas, stale leads."""
    areas = parse_owners(owners_text)
    owners = {r["owner"] for r in areas.values() if r["owner"]}
    out: list[tuple[str, str]] = []
    for slug, ln in parse_lanes(lanes_text).items():
        if slug in owners or not ln["dates"]:
            continue
        try:
            newest = dt.date.fromisoformat(max(d for d in ln["dates"] if d <= today.isoformat()))
        except ValueError:
            continue
        age = (today - newest).days
        if age > STALE_CHILD_DAYS:
            out.append(("STALE_CHILD", f"{slug} ({ln['area'] or '?'}): newest entry {newest}, {age} days ago"))
    per_area: dict[str, int] = {}
    stale: dict[str, list[str]] = {}
    in_open = False
    for line in leads_text.splitlines():
        if line.startswith("## "):
            in_open = line.strip() == "## Open"
            continue
        if not in_open or not line.startswith("- [ ]"):
            continue
        d = LEAD_DATE_RE.match(line)
        if d and (today - dt.date.fromisoformat(d.group(1))).days > LEAD_STALE_DAYS:
            a = LEAD_AREA_RE.search(line)
            stale.setdefault(a.group(1) if a else "?", []).append(d.group(1))
        m = GUESS_RE.search(line)
        if m and (today - dt.date.fromisoformat(m.group(2))).days > LEAD_CONFIRM_DAYS:
            per_area[m.group(1)] = per_area.get(m.group(1), 0) + 1
    for area, n in sorted(per_area.items()):
        out.append(("LEAD_UNCONFIRMED", f"{area}: {n} open lead(s) still tagged 'ledger guess ... owner confirm'"))
    for area, dates in sorted(stale.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        out.append(("LEAD_STALE", f"{area}: {len(dates)} open lead(s) older than {LEAD_STALE_DAYS} days, oldest {min(dates)}; take, close or re-date each"))
    return out


def enforcing(today: dt.date) -> bool:
    env = os.environ.get("SYNDICATE_AREA_OWNERS_ENFORCE", "").strip().lower()
    if env in ("off", "0", "false", "no"):
        return False
    if env in ("on", "1", "true", "yes"):
        return True
    return today >= ENFORCE_FROM


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--owners", default=str(OWNERS))
    p.add_argument("--lanes", default=str(LANES))
    p.add_argument("--leads", default=str(LEADS))
    p.add_argument("--today", default=None, help="YYYY-MM-DD, for tests")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--digest", action="store_true")
    g.add_argument("--json", action="store_true")
    a = p.parse_args(argv)

    owners_path, lanes_path = pathlib.Path(a.owners), pathlib.Path(a.lanes)
    if not owners_path.is_file():
        if not a.digest:
            print(f"{owners_path} is missing: no areas defined, nothing checked")
        return 0
    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()
    findings = check(owners_path.read_text(encoding="utf-8"),
                     lanes_path.read_text(encoding="utf-8") if lanes_path.is_file() else "",
                     today)
    leads_path = pathlib.Path(a.leads)
    advice = [] if a.digest else advisories(
        owners_path.read_text(encoding="utf-8"),
        lanes_path.read_text(encoding="utf-8") if lanes_path.is_file() else "",
        leads_path.read_text(encoding="utf-8") if leads_path.is_file() else "",
        today)
    enforce = enforcing(today)
    mode = "ENFORCED" if enforce else f"warn-only until {ENFORCE_FROM}"

    if a.json:
        print(json.dumps({"mode": mode, "findings": [{"code": c, "detail": d} for c, d in findings],
                          "advisories": [{"code": c, "detail": d} for c, d in advice]}, indent=2))
    elif a.digest:
        if findings:
            counts: dict[str, int] = {}
            for c, _ in findings:
                counts[c] = counts.get(c, 0) + 1
            summary = ", ".join(f"{n} {c}" for c, n in sorted(counts.items(), key=lambda kv: -kv[1]))
            print(f"AREA OWNERS ({mode}): {summary} -- python scripts/check_area_owners.py; areas: .syndicate/owners.md")
    else:
        areas = parse_owners(owners_path.read_text(encoding="utf-8"))
        print(f"{len(areas)} areas in {owners_path.name}; {len(findings)} finding(s); {mode}")
        for c, d in findings:
            print(f"  {c:<15} {d}")
        if advice:
            print(f"{len(advice)} advisory note(s), never enforced:")
            for c, d in advice:
                print(f"  {c:<16} {d}")
    return 1 if (findings and enforce) else 0


if __name__ == "__main__":
    raise SystemExit(main())
