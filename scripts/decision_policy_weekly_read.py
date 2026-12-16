"""Weekly read of decision policy v1's paper track (#738) as ONE JSON file. PURE READ, 0 credits.

Lane `syndicate-decision-engine`. Replaces the numbers-gathering half of the Monday `decision-policy-paper-weekly-read`
session: it reads the paper store (`bets.jsonl`, `grades.json`, `looks.json`, `reads/<date>.json`) and the nightly's log,
reuses `decision_policy_paper.strategy_read` for every statistic (no second implementation of the gate), and writes one
JSON to --out. It never writes anything else: not `looks.json`, not a read (it does not call `run_evaluate`).

    python scripts/decision_policy_weekly_read.py --data-root ~/syndicate-prod/data --out paper_weekly.json
    python scripts/decision_policy_weekly_read.py --date 2026-12-21 --prev last_week.json --out paper_weekly.json

Omitted on purpose: the ev_lb funnel (`scripts/ev_lb_funnel_read.py` replays DecisionRecords, which is not cheap).
Projections are linear and labelled as projections. Exit 0 on success, 1 on any failure. Betting change: no.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import time
from collections import defaultdict
from datetime import date as date_cls, timedelta
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from syndicate.features.shared import decision_policy_paper as paper  # noqa: E402
from syndicate.features.shared import decision_policy_v1 as dp  # noqa: E402

NIGHTLY_LOG = "job-decision-policy-paper-nightly.log"
DAYS_WINDOW = 7
RATE_DAYS = 14
NCAAB_SPORTS = ("ncaab", "ncaam", "ncaa_basketball", "mens_college_basketball")


def _central(ts: float) -> str:
    return paper._central_date(ts)


def _epoch_date(value: Any) -> str | None:
    ts = paper._epoch(value)
    return _central(ts) if ts is not None else None


def _compact(read: dict[str, Any]) -> dict[str, Any]:
    g = read.get("gate_clv_sharp") or {}
    roi = read.get("roi_flat") or {}
    return {"bets": read.get("bets"), "graded": read.get("graded"),
            "sharp_n": g.get("n"), "sharp_games": g.get("games"), "clv_mean_pct": g.get("mean"),
            "clv_se": g.get("se"), "z": g.get("z"), "clv_ci95_boot": g.get("ci95_boot"),
            "roi_flat_n": roi.get("n"), "roi_flat_mean": roi.get("mean"), "roi_flat_ci95_boot": roi.get("ci95_boot"),
            "no_sharp_close": (read.get("no_sharp_close") or {}).get("n"),
            "no_sharp_close_reasons": (read.get("no_sharp_close") or {}).get("reasons")}


def _is_ncaab(bet: dict[str, Any]) -> bool:
    return str(bet.get("sport") or "").lower() in NCAAB_SPORTS


def _log_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def nightly_section(root: Path, d: str, log_path: Path | None) -> dict[str, Any]:
    reads = paper.store_dir(root) / "reads"
    out: dict[str, Any] = {"read_file_exists": (reads / f"{d}.json").is_file(),
                           "newest_read": max((p.stem for p in reads.glob("*.json")), default=None)}
    lines = _log_lines(log_path) if log_path else []
    out["log_path"] = str(log_path) if log_path else None
    out["log_readable"] = bool(lines)
    gate = [ln for ln in lines if "GATE_READ" in ln and f"date={d}" in ln]
    out["gate_read_lines_for_date"] = len(gate)
    graded = [ln for ln in lines if "PAPER_GRADED" in ln]
    out["paper_graded_lines_total"] = len(graded)
    out["paper_graded_last"] = graded[-3:]
    sums = defaultdict(int)
    for ln in graded:
        for k, v in re.findall(r"(bets|sharp_close|outcome)=(\d+)", ln):
            sums[k] += int(v)
    out["paper_graded_log_totals"] = dict(sums)
    out["ran"] = bool(out["read_file_exists"] and (gate or not lines))
    return out


def looks_section(root: Path, d: str, prev: dict[str, Any] | None) -> dict[str, Any]:
    try:
        state = json.loads((paper.store_dir(root) / "looks.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    rows = []
    for strategy, s in sorted(state.items()):
        for lk in (s or {}).get("looks") or []:
            rows.append({"strategy": strategy, **lk})
    prev_keys = {(r.get("strategy"), r.get("look")) for r in ((prev or {}).get("looks", {}).get("rows") or [])}
    if prev is not None:
        new = [r for r in rows if (r["strategy"], r.get("look")) not in prev_keys]
        basis = "not in --prev"
    else:
        cutoff = (date_cls.fromisoformat(d) - timedelta(days=DAYS_WINDOW)).isoformat()
        new = [r for r in rows if str(r.get("date") or "") > cutoff]
        basis = f"dated after {cutoff} (no --prev given)"
    return {"rows": rows, "new_look": bool(new), "new_look_rows": new, "new_look_basis": basis,
            "state": {k: {"passed": (v or {}).get("passed"), "closed": (v or {}).get("closed")}
                      for k, v in sorted(state.items())}}


def per_day(bets: list[dict[str, Any]], d: str) -> dict[str, dict[str, int]]:
    days = [(date_cls.fromisoformat(d) - timedelta(days=i)).isoformat() for i in range(DAYS_WINDOW - 1, -1, -1)]
    out = {s: {x: 0 for x in days} for s in dp.STRATEGIES}
    for b in bets:
        day = _epoch_date(b.get("booked_at"))
        if b.get("strategy") in out and day in out[b["strategy"]]:
            out[b["strategy"]][day] += 1
    return out


def sharp_rate(strategy: str, bets: list[dict[str, Any]], grades: dict[str, Any], d: str) -> dict[str, float]:
    """Sharp-graded bets and distinct games per day over the last RATE_DAYS (by the day the grade was written)."""
    lo = (date_cls.fromisoformat(d) - timedelta(days=RATE_DAYS)).isoformat()
    n, games = 0, set()
    for b in bets:
        if b.get("strategy") != strategy:
            continue
        g = grades.get(b["bet_id"]) or {}
        if g.get("clv_sharp_pct") is None:
            continue
        day = _epoch_date(g.get("graded_at"))
        if day and lo < day <= d:
            n += 1
            games.add(str(b["event_id"]))
    return {"n_per_day": n / RATE_DAYS, "games_per_day": len(games) / RATE_DAYS, "window_days": RATE_DAYS}


def next_look(strategy: str, state: dict[str, Any], gate: dict[str, Any], rate: dict[str, float], d: str
              ) -> dict[str, Any]:
    s = (state.get("state") or {}).get(strategy) or {}
    taken = [r for r in state["rows"] if r["strategy"] == strategy]
    if s.get("passed"):
        return {"status": "passed"}
    if s.get("closed") or len(taken) >= len(paper.LOOKS):
        return {"status": "closed"}
    name, n_need, g_need, bound = paper.LOOKS[len(taken)]
    n, games = int(gate.get("n") or 0), int(gate.get("games") or 0)
    out: dict[str, Any] = {"look": name, "need_n": n_need, "need_games": g_need, "boundary": bound,
                           "have_n": n, "have_games": games, "short_n": max(0, n_need - n),
                           "short_games": max(0, g_need - games)}
    days = []
    for short, per in ((out["short_n"], rate["n_per_day"]), (out["short_games"], rate["games_per_day"])):
        if short == 0:
            days.append(0.0)
        elif per > 0:
            days.append(short / per)
        else:
            days.append(math.inf)
    need = max(days)
    out["projection"] = {
        "label": "PROJECTION (linear, trailing sharp-graded rate; not a result)",
        "rate_n_per_day": round(rate["n_per_day"], 3), "rate_games_per_day": round(rate["games_per_day"], 3),
        "rate_window_days": rate["window_days"],
        "days_needed": None if math.isinf(need) else round(need, 1),
        "date": None if math.isinf(need) else (date_cls.fromisoformat(d) + timedelta(days=math.ceil(need))).isoformat(),
        "before_final_read": (None if math.isinf(need) else
                              (date_cls.fromisoformat(d) + timedelta(days=math.ceil(need))).isoformat()
                              <= paper.FINAL_READ_DATE),
        "final_read_date": paper.FINAL_READ_DATE}
    return out


def build(d: str, root: Path, prev: dict[str, Any] | None = None, log_path: Path | None = None) -> dict[str, Any]:
    bets, grades = paper.load_bets(root), paper.load_grades(root)
    if not bets:
        raise RuntimeError(f"no bets at {paper.store_dir(root)}")
    looks = looks_section(root, d, prev)
    strategies: dict[str, Any] = {}
    nightly_read: dict[str, Any] = {}
    try:
        nightly_read = json.loads((paper.store_dir(root) / "reads" / f"{d}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    rates = {s: sharp_rate(s, bets, grades, d) for s in dp.STRATEGIES}
    days = per_day(bets, d)
    for s in dp.STRATEGIES:
        c = _compact(paper.strategy_read(s, bets, grades))
        c["bets_per_central_day"] = days[s]
        c["bets_last_7_days"] = sum(days[s].values())
        stored = ((nightly_read.get("strategies") or {}).get(s) or {}).get("gate_clv_sharp") or {}
        c["matches_nightly_read"] = (None if not stored else
                                     (stored.get("n") == c["sharp_n"] and stored.get("games") == c["sharp_games"]))
        if s in dp.CANDIDATE_STRATEGIES:
            c["next_look"] = next_look(s, looks, {"n": c["sharp_n"], "games": c["sharp_games"]}, rates[s], d)
        strategies[s] = c
    ncaab_bets = [b for b in bets if _is_ncaab(b)]
    ncaab: dict[str, Any] = {"note": "no Pinnacle price: graded on the consensus close only; NOT in any look's count",
                             "bets_total": len(ncaab_bets)}
    for s in dp.STRATEGIES:
        r = paper.strategy_read(s, ncaab_bets, grades)
        cc = r["clv_consensus_all_graded"]
        ncaab[s] = {"bets": r["bets"], "graded": r["graded"], "games": cc.get("games"),
                    "consensus_clv_mean_pct": cc.get("mean"), "consensus_clv_z": cc.get("z"),
                    "sharp_graded_n": r["gate_clv_sharp"]["n"]}
    out: dict[str, Any] = {
        "generated_at": paper._utc(), "date": d, "preregistration": paper.PREREGISTRATION,
        "final_read_date": paper.FINAL_READ_DATE,
        "source": {"data_root": str(root), "store": str(paper.store_dir(root)), "bets": len(bets),
                   "grades": len(grades), "tool": "scripts/decision_policy_weekly_read.py"},
        "nightly": nightly_section(root, d, log_path),
        "looks": looks, "strategies": strategies, "ncaab_consensus_only": ncaab,
        "grading": {"graded": sum(1 for b in bets if b["bet_id"] in grades),
                    "no_sharp_close_reasons": {s: strategies[s]["no_sharp_close_reasons"] for s in dp.STRATEGIES}},
        "omitted": ["ev_lb funnel (scripts/ev_lb_funnel_read.py replays DecisionRecords; not cheap)"],
    }
    if prev:
        diff: dict[str, Any] = {"prev_date": prev.get("date"), "prev_generated_at": prev.get("generated_at")}
        for s in dp.STRATEGIES:
            a, b = strategies[s], (prev.get("strategies") or {}).get(s) or {}
            diff[s] = {k: (None if a.get(k) is None or b.get(k) is None else round(a[k] - b[k], 4))
                       for k in ("bets", "sharp_n", "sharp_games", "clv_mean_pct", "z")}
        out["diff_vs_prev"] = diff
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=None, help="Central date YYYY-MM-DD (default: today, US Central)")
    ap.add_argument("--data-root", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--prev", default=None, help="previous output JSON, to diff and to detect a new look")
    ap.add_argument("--log", default=None, help=f"nightly log (default: <data root>/../logs/{NIGHTLY_LOG})")
    args = ap.parse_args(argv)
    try:
        import os
        if hasattr(os, "nice"):
            os.nice(19)
    except OSError:
        pass
    try:
        root = Path(args.data_root).expanduser() if args.data_root else paper._data_root()
        d = args.date or _central(time.time())
        date_cls.fromisoformat(d)
        prev = json.loads(Path(args.prev).read_text(encoding="utf-8")) if args.prev else None
        log = Path(args.log) if args.log else root.parent / "logs" / NIGHTLY_LOG
        out = build(d, root, prev, log)
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(out, indent=1, sort_keys=True, default=str), encoding="utf-8")
        tmp.replace(path)
    except Exception as exc:  # noqa: BLE001 -- any failure is exit 1, with the reason on stderr
        print(f"decision_policy_weekly_read FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"decision_policy_weekly_read ok date={d} out={args.out} new_look={out['looks']['new_look']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
