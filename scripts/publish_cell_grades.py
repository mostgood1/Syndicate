"""Publish the shared per-cell grade in SHADOW (`syndicate/features/shared/cell_grades.py`; design
`docs/ai_context/unified_cell_grade_design.md`; user 2026-12-08 05:35Z "Yes do it").

Reads each grading system's published artifact on the data root and writes
`<data root>/evaluation/cell_grades/cell_grades_latest.json` (+ a dated copy and a short `.md` disagreement list).
Re-grades nothing; nothing reads its output. Renices itself to 19. Betting change: no.

    python scripts/publish_cell_grades.py [--data-root DIR] [--out-dir DIR]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared import cell_grades as cg  # noqa: E402


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=path.name + ".", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def collect(root: Path) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    sources: dict = {}

    def note(name: str, path: Path | None, n: int, why: str | None = None) -> None:
        sources[name] = {"artifact": str(path) if path else None, "rows": n, **({"missing": why} if why else {})}

    sc_path = root / "reports" / "model_scorecard" / "model_scorecard_latest.json"
    sc = cg.load_json(sc_path)
    calib = cg.load_json(root / "reports" / "model_scorecard" / "model_cell_calibration.json")
    if isinstance(sc, dict):
        got = cg.rows_from_scorecard(sc, calib if isinstance(calib, dict) else None, str(sc_path))
        rows += got
        note("scorecard", sc_path, len(got))
    else:
        note("scorecard", sc_path, 0, "unreadable")

    try:
        from syndicate.features.shared.measured_market_skill import MEASURED_MARKET_SKILL
        got = cg.rows_from_registry(MEASURED_MARKET_SKILL)
        rows += got
        note("registry", None, len(got))
    except Exception as exc:  # noqa: BLE001
        note("registry", None, 0, f"import failed: {type(exc).__name__}")

    tdir = root / "reports" / "intelligence" / "cell_tournament"
    boards = sorted(tdir.glob("scoreboard_*.json"))
    if boards:
        sb = cg.load_json(boards[-1])
        got = cg.rows_from_tournament(sb, str(boards[-1])) if isinstance(sb, dict) else []
        rows += got
        note("tournament", boards[-1], len(got))
    else:
        note("tournament", tdir, 0, "no scoreboard")

    sh_path = root / "cheatsheets" / "scorecard" / "latest.json"
    sh = cg.load_json(sh_path)
    if isinstance(sh, dict):
        got = cg.rows_from_sheets(sh, str(sh_path))
        rows += got
        note("sheets", sh_path, len(got))
    else:
        note("sheets", sh_path, 0, "unreadable")

    slip_path = root / "reports" / "intelligence" / "bet_slip" / "record.json"
    slip = cg.load_json(slip_path)
    if isinstance(slip, dict):
        got = cg.rows_from_slip(slip, str(slip_path))
        rows += got
        note("slip", slip_path, len(got))
    else:
        note("slip", slip_path, 0, "no record yet")
    return rows, sources


def load_tier_history(out_dir: Path, today: str, days: int = cg.RAIL_STABLE_DAYS - 1) -> dict[str, list[str | None]]:
    """Shared tier per cell on the previous `days` dated files strictly older than `today` (YYYYMMDD), newest first.
    Unreadable files are skipped; a cell absent from a file reads None for that day."""
    files = sorted((p for p in out_dir.glob("cell_grades_[0-9]*.json")
                    if p.stem.rsplit("_", 1)[-1].isdigit() and p.stem.rsplit("_", 1)[-1] < today), reverse=True)
    docs: list[dict[str, str]] = []
    for p in files:
        if len(docs) >= days:
            break
        doc = cg.load_json(p)
        if not isinstance(doc, dict) or not isinstance(doc.get("rows"), list):
            continue
        docs.append({r["cell_key"]: cg.unified_tier(r) for r in doc["rows"]
                     if isinstance(r, dict) and r.get("rule") == "model" and r.get("cell_key")})
    keys = {k for d in docs for k in d}
    return {k: [d.get(k) for d in docs] for k in keys}


def render_md(doc: dict) -> str:
    d = doc["disagreements"]
    out = [f"# Shared cell grade (SHADOW) {doc['generated_at']}", "", "Sources:"]
    for k, v in doc["sources"].items():
        out.append(f"- {k}: {v['rows']} rows" + (f" (missing: {v['missing']})" if v.get("missing") else ""))
    out += ["", "Status counts per source:"]
    for k, c in doc["counts"].items():
        out.append(f"- {k}: " + ", ".join(f"{s} {n}" for s, n in c.items() if n))
    out += ["", f"## Rail colour would change on {len(d['rail_tier_changes'])} game cells"]
    out += [f"- {r['cell_key']}: {r['rail_today']} -> {r['shared']} ({r['status']}; {r['basis']})"
            for r in d["rail_tier_changes"]]
    pend = d.get("rail_tier_pending", [])
    out += ["", f"## Rail colour change pending (not yet stable {doc['rule'].get('rail_stable_days')} days): {len(pend)} game cells"]
    out += [f"- {r['cell_key']}: {r['rail_today']} -> {r['shared']} ({r['days_stable']}/{r['needed']} days)"
            for r in pend[:20]]
    out += ["", f"## Prop PRICE EDGE badge would change on {len(d['prop_badge_changes'])} cells"]
    out += [f"- {r['cell_key']}: badge {'on' if r['badge_today'] else 'off'} -> {r['shared']} ({r['basis']}; "
            f"{r['games']} games)" for r in d["prop_badge_changes"]]
    out += ["", f"## Registry (stakes by it) vs scorecard: {len(d['registry_vs_scorecard'])} cells disagree"]
    out += [f"- {r['cell_key']}: registry {r['registry']} vs scorecard {r['scorecard']}"
            for r in d["registry_vs_scorecard"]]
    out += ["", f"## Stake multiplier (skill_reliability) if it read the shared grade: {len(d['stake_multiplier_changes'])} cells change"]
    out += [f"- {r['cell_key']}: x{r['today']} -> x{r['shared']} (registry {r['registry']}, scorecard {r['scorecard']}, "
            f"{r['scorecard_games']} games)" for r in d["stake_multiplier_changes"]]
    out += ["", f"## Conflicts (accuracy or close says win, money says lose): {len(d['conflicts'])}"]
    out += [f"- {r['rule']} {r['cell_key']}: {r['metrics']}" for r in d["conflicts"]]
    out += ["", f"## CLV proven one way, ROI pointing the other (not a status change): {len(d['clv_roi_diverge'])}"]
    out += [f"- {r['rule']} {r['cell_key']} ({r['bets']} bets): {r['metrics']}" for r in d["clv_roi_diverge"]]
    out += ["", f"## Live greens today vs the strict read (state no newer than the quote): {len(d['live_greens_vs_strict'])}"]
    out += [f"- {r['cell_key']} ({r['green_by']}): strict {r['strict']}" for r in d["live_greens_vs_strict"]]
    out += ["", f"## EV overstated: {len(d['overstated'])}"]
    out += [f"- {r['cell_key']}: claimed {r['ev_claimed']}% vs realised {r['roi']}%" for r in d["overstated"]]
    return "\n".join(out) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", default=None)
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args(argv)
    try:
        os.nice(19)
    except (AttributeError, OSError):
        pass
    if args.data_root:
        root = Path(args.data_root).expanduser()
    else:
        from syndicate.features.shared.refresh_state_store import data_root
        root = Path(data_root())
    out_dir = Path(args.out_dir).expanduser() if args.out_dir else root / "evaluation" / "cell_grades"
    rows, sources = collect(root)
    # Strict live reads (live_state_as_of <= quote_updated_at), keyed by cell_key and by rail rule id. Absent = every
    # live PROVEN_BEATS stays UNPROVEN (`strict_unverified`), never assumed to pass.
    strict_path = out_dir / "strict_live_cells.json"
    strict = cg.load_json(strict_path)
    sources["strict_live"] = {"artifact": str(strict_path),
                              "rows": len((strict or {}).get("cells") or {}) + len((strict or {}).get("rail_rules") or {})
                              if isinstance(strict, dict) else 0, **({} if isinstance(strict, dict) else
                                                                     {"missing": "no strict read yet"})}
    if isinstance(strict, dict):
        # The certified rail / Bet slip live rules, one row each, graded on the strict read itself.
        rows += cg.rows_from_rail_rules(strict, str(strict_path))
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    history = load_tier_history(out_dir, day)
    doc = cg.build(rows, sources, strict=strict if isinstance(strict, dict) else None, tier_history=history)
    text = json.dumps(doc, indent=1, sort_keys=False, default=str)
    _atomic_write(out_dir / "cell_grades_latest.json", text)
    _atomic_write(out_dir / f"cell_grades_{day}.json", text)
    md = render_md(doc)
    _atomic_write(out_dir / "cell_grades_latest.md", md)
    d = doc["disagreements"]
    print(f"[cell_grades] rows={len(rows)} sources=" + ",".join(f"{k}:{v['rows']}" for k, v in sources.items())
          + f" rail_changes={len(d['rail_tier_changes'])} rail_pending={len(d['rail_tier_pending'])}"
          f" stake_changes={len(d['stake_multiplier_changes'])} badge_changes={len(d['prop_badge_changes'])}"
          f" registry_vs_scorecard={len(d['registry_vs_scorecard'])} conflicts={len(d['conflicts'])}"
          f" -> {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
