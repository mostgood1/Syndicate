"""`scripts/check_area_owners.py` and `lane_open.py --area` (user decision 2026-11-29).

One area, one owner lane; every OPEN lane names one area. These tests pin the
findings the session-start digest prints and the warn-only -> enforced switch.
"""
from __future__ import annotations

import datetime as dt
import os
import pathlib
import subprocess
import sys

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import check_area_owners as cao  # noqa: E402

EM = chr(0x2014)
TODAY = dt.date(2026, 11, 29)

OWNERS = """# owners

## Areas

| area | routes | paths | owner lane | caretaker | since |
|---|---|---|---|---|---|
| nhl | `/nhl` | `syndicate/features/nhl/*` | nhl-owner | - | 2026-11-29 |
| soccer | `/soccer` | `syndicate/features/soccer/*` | soccer-owner | - | 2026-11-29 |
| mlb | `/mlb` | `syndicate/features/mlb/*` | - | nhl | 2026-11-29 |
"""


def lane(slug, *, area=None, files="docs/x.md", date="2026-11-28", session="s1",
         status="OPEN", extra=""):
    lines = [f"### {slug} {EM} {status} {EM} opened {date} {EM} session {session}"]
    if area:
        lines.append(f"- Area: {area}")
    lines += [f"- Goal: g ({date})", f"- Files: {files}", "- Blocked by: none"]
    if extra:
        lines.append(extra)
    return "\n".join(lines) + "\n\n"


def lanes(*blocks, archived=""):
    return ("# Lanes\n\n## OPEN\n\n" + "".join(blocks)
            + "## Archived lanes\n\n" + archived)


def codes(owners, lanes_text, today=TODAY):
    return sorted(c for c, _ in cao.check(owners, lanes_text, today))


def test_clean_registry_has_no_findings():
    text = lanes(lane("nhl-owner", area="nhl"), lane("soccer-owner", area="soccer"),
                 lane("nhl-fix", area="nhl", files="syndicate/features/nhl/live.py"))
    assert codes(OWNERS, text) == []


def test_parse_owners_reads_columns_and_caretaker():
    areas = cao.parse_owners(OWNERS)
    assert list(areas) == ["nhl", "soccer", "mlb"]
    assert areas["nhl"]["paths"] == ["syndicate/features/nhl/*"]
    assert areas["mlb"]["owner"] is None and areas["mlb"]["caretaker"] == "nhl"


def test_owner_missing_or_archived_is_no_owner():
    archived = lane("soccer-owner", area="soccer", status="CLOSED 2026-11-01")
    text = lanes(lane("nhl-owner", area="nhl"), archived=archived)
    assert codes(OWNERS, text) == ["NO_OWNER"]


def test_closed_header_mentioning_blocked_is_not_open():
    text = lanes(lane("nhl-owner"), lane("soccer-owner"),
                 lane("old", status="CLOSED 2026-11-29 (BLOCKED since 2026-10-22)"))
    assert codes(OWNERS, text) == []


def test_lane_without_area_and_with_unknown_area():
    text = lanes(lane("nhl-owner"), lane("soccer-owner"),
                 lane("orphan"), lane("typo", area="hockey"))
    assert codes(OWNERS, text) == ["NO_AREA", "UNKNOWN_AREA"]


def test_owner_lane_needs_no_area_line_but_a_wrong_one_is_flagged():
    text = lanes(lane("nhl-owner", area="soccer"), lane("soccer-owner"))
    assert codes(OWNERS, text) == ["OWNER_MISMATCH"]


def test_two_areas_one_owner_lane():
    owners = OWNERS.replace("| soccer-owner |", "| nhl-owner |")
    text = lanes(lane("nhl-owner", area="nhl"))
    assert "TWO_AREAS" in codes(owners, text)


def test_bad_caretaker():
    owners = OWNERS.replace("| - | nhl |", "| - | cricket |")
    text = lanes(lane("nhl-owner"), lane("soccer-owner"))
    assert codes(owners, text) == ["BAD_CARETAKER"]


def test_cross_area_claim_needs_a_cross_area_line():
    files = "syndicate/features/soccer/cards.py"
    bare = lanes(lane("nhl-owner"), lane("soccer-owner"),
                 lane("nhl-fix", area="nhl", files=files))
    assert codes(OWNERS, bare) == ["CROSS_AREA"]
    declared = lanes(lane("nhl-owner"), lane("soccer-owner"),
                     lane("nhl-fix", area="nhl", files=files, extra="- Cross-area: soccer"))
    assert codes(OWNERS, declared) == []


def test_a_path_in_its_own_area_and_another_is_fine():
    owners = OWNERS.replace("`syndicate/features/soccer/*`",
                            "`syndicate/features/soccer/*`; `syndicate/features/nhl/shared.py`")
    text = lanes(lane("nhl-owner"), lane("soccer-owner"),
                 lane("nhl-fix", area="nhl", files="syndicate/features/nhl/shared.py"))
    assert codes(owners, text) == []


def test_owner_quiet_after_seven_days():
    text = lanes(lane("nhl-owner", date="2026-11-10"), lane("soccer-owner"))
    assert codes(OWNERS, text) == ["OWNER_QUIET"]


def test_overload_and_too_many_children():
    kids = [lane(f"k{i}", area="nhl") for i in range(cao.MAX_CHILDREN + 1)]
    text = lanes(lane("nhl-owner", session="same"), lane("soccer-owner", session="same"), *kids)
    assert codes(OWNERS, text) == ["TOO_MANY_KIDS"]
    owners = OWNERS.replace("| - | nhl |", "| mlb-owner | - |")
    text = lanes(lane("nhl-owner", session="same"), lane("soccer-owner", session="same"),
                 lane("mlb-owner", session="same"))
    assert codes(owners, text) == ["OWNER_OVERLOAD"]


def _run(tmp_path, lanes_text, today, env=None):
    (tmp_path / "owners.md").write_text(OWNERS, encoding="utf-8")
    (tmp_path / "lanes.md").write_text(lanes_text, encoding="utf-8")
    e = dict(os.environ)
    e.pop("SYNDICATE_AREA_OWNERS_ENFORCE", None)
    e.update(env or {})
    return subprocess.run(
        [sys.executable, str(REPO / "scripts" / "check_area_owners.py"),
         "--owners", str(tmp_path / "owners.md"), "--lanes", str(tmp_path / "lanes.md"),
         "--today", today, "--digest"],
        capture_output=True, text=True, encoding="utf-8", env=e)


def test_warn_only_before_enforce_date_then_fails(tmp_path):
    bad = lanes(lane("nhl-owner"), lane("soccer-owner"), lane("orphan"))
    before = _run(tmp_path, bad, "2026-11-30")
    assert before.returncode == 0 and "1 NO_AREA" in before.stdout and "warn-only" in before.stdout
    after = _run(tmp_path, bad, cao.ENFORCE_FROM.isoformat())
    assert after.returncode == 1 and "ENFORCED" in after.stdout
    off = _run(tmp_path, bad, cao.ENFORCE_FROM.isoformat(), {"SYNDICATE_AREA_OWNERS_ENFORCE": "off"})
    assert off.returncode == 0
    clean = _run(tmp_path, lanes(lane("nhl-owner"), lane("soccer-owner")), "2026-12-01")
    assert clean.returncode == 0 and clean.stdout == "", clean.stdout


def test_the_real_registry_is_well_formed():
    """Every row of the checked-in owners.md parses, and owner/caretaker resolve."""
    areas = cao.parse_owners((REPO / ".syndicate" / "owners.md").read_text(encoding="utf-8"))
    assert len(areas) == 16
    owners = [r["owner"] for r in areas.values() if r["owner"]]
    assert len(owners) == len(set(owners))
    for slug, row in areas.items():
        assert row["paths"], slug
        if row["owner"] is None:
            assert row["caretaker"] in areas and row["caretaker"] != slug


# ------------------------------------------------------------ lane_open --area

def _lane_open(tmp_path, *args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run(
        [sys.executable, str(REPO / "scripts" / "lane_open.py"), "--lanes",
         str(tmp_path / "lanes.md"), "--session", "sess9", "--no-marker", *args],
        capture_output=True, text=True, encoding="utf-8", env=env)


def _setup(tmp_path):
    (tmp_path / "owners.md").write_text(OWNERS, encoding="utf-8")
    (tmp_path / "lanes.md").write_text(
        lanes(lane("nhl-owner", area="nhl"), lane("soccer-owner", area="soccer")),
        encoding="utf-8")


def test_lane_open_area_writes_line_and_owner_pointer(tmp_path):
    _setup(tmp_path)
    r = _lane_open(tmp_path, "--slug", "nhl-fix", "--area", "nhl", "--goal", "g",
                   "--files", "syndicate/features/nhl/live.py", "--date", "2026-11-30")
    assert r.returncode == 0, r.stderr
    text = (tmp_path / "lanes.md").read_text(encoding="utf-8")
    assert "- Area: nhl\n- Goal: g" in text
    owner_block = text.split("### nhl-owner", 1)[1].split("###", 1)[0]
    assert "CHILD 2026-11-30: lane nhl-fix" in owner_block
    assert "owned by lane 'nhl-owner'" in r.stdout
    assert codes(OWNERS, text, dt.date(2026, 11, 30)) == []


def test_lane_open_refuses_unknown_area(tmp_path):
    _setup(tmp_path)
    r = _lane_open(tmp_path, "--slug", "x", "--area", "hockey", "--goal", "g",
                   "--files", "a.py", "--date", "2026-11-30")
    assert r.returncode == 2 and "not in" in r.stderr


def test_lane_open_without_area_warns_then_refuses(tmp_path):
    _setup(tmp_path)
    r = _lane_open(tmp_path, "--slug", "x", "--goal", "g", "--files", "a.py",
                   "--date", "2026-11-30", "--dry-run")
    assert r.returncode == 0 and "WARNING: no --area" in r.stderr
    r = _lane_open(tmp_path, "--slug", "x", "--goal", "g", "--files", "a.py",
                   "--date", cao.ENFORCE_FROM.isoformat(), "--dry-run")
    assert r.returncode == 2 and "no --area" in r.stderr


def test_lane_open_caretaker_area_names_the_caretaker(tmp_path):
    _setup(tmp_path)
    r = _lane_open(tmp_path, "--slug", "mlb-fix", "--area", "mlb", "--goal", "g",
                   "--files", "syndicate/features/mlb/x.py", "--date", "2026-11-30", "--dry-run")
    assert r.returncode == 0 and "caretaker area 'nhl'" in r.stdout


def test_area_line_date_does_not_count_as_owner_activity():
    old = lane("nhl-owner", date="2026-11-10").replace(
        "- Goal:", "- Area: nhl (user decision 2026-11-29)\n- Cross-area: soccer (2026-11-29)\n- Goal:", 1)
    assert codes(OWNERS, lanes(old, lane("soccer-owner"))) == ["OWNER_QUIET"]


# ------------------------------------------------------------ advisories (12-03)

LEADS = """# Leads

## Open

- [ ] 2026-11-20 — from `x` — area:nhl (ledger guess 2026-11-20, owner confirm) — old guess
- [ ] 2026-12-02 — from `x` — area:nhl (ledger guess 2026-12-02, owner confirm) — fresh guess
- [x] 2026-11-20 — from `x` — area:soccer (ledger guess 2026-11-20, owner confirm) — done
- [ ] 2026-11-20 — from `x` — area:soccer — confirmed, no guess tag

## Promoted

- [ ] 2026-11-01 — area:soccer (ledger guess 2026-11-01, owner confirm) — not under Open
"""


def test_advisories_stale_child_and_unconfirmed_leads():
    text = lanes(lane("nhl-owner", date="2026-11-01"), lane("soccer-owner"),
                 lane("old-kid", area="nhl", date="2026-11-20"),
                 lane("new-kid", area="nhl", date="2026-11-28"))
    got = cao.advisories(OWNERS, text, LEADS, TODAY)
    assert [c for c, _ in got] == ["STALE_CHILD", "LEAD_UNCONFIRMED"]
    assert got[0][1].startswith("old-kid (nhl)")
    assert got[1][1] == "nhl: 1 open lead(s) still tagged 'ledger guess ... owner confirm'"
    # advisories never become findings, so they never flip the exit code
    assert "STALE_CHILD" not in codes(OWNERS, text)


def test_digest_never_prints_advisories(tmp_path):
    (tmp_path / "leads.md").write_text(LEADS, encoding="utf-8")
    r = _run(tmp_path, lanes(lane("nhl-owner"), lane("soccer-owner"),
                             lane("old-kid", area="nhl", date="2026-11-01")), "2026-12-01")
    assert r.returncode == 0 and r.stdout == "", r.stdout


def test_lead_stale_counts_old_open_leads_per_area():
    leads = LEADS.replace("## Promoted", "## Promoted-x").replace("## Open\n\n", "## Open\n\n" + (
        "- [ ] 2026-10-01 — from `y` — area:soccer — ancient\n"
        "- [ ] 2026-10-20 — from `y` — area:soccer — old\n"
        "- [x] 2026-09-01 — from `y` — area:soccer — closed, not counted\n"
        "- [ ] 2026-09-15 — from `y` — no tag at all\n"
        ""))
    got = [m for c, m in cao.advisories(OWNERS, lanes(lane("nhl-owner"), lane("soccer-owner")), leads, TODAY)
           if c == "LEAD_STALE"]
    # 2026-11-20 is 9 days before TODAY (11-29): not stale. Largest area first.
    assert got == [
        "soccer: 2 open lead(s) older than 21 days, oldest 2026-10-01; take, close or re-date each",
        "?: 1 open lead(s) older than 21 days, oldest 2026-09-15; take, close or re-date each",
    ]
