"""Bet slip forward record, per cell (lane product-optimization-program, 2026-12-10).

Amyn approved tracking every SHOWN Bet slip pick, graded at the book price it was shown at, with a per-cell record on
the daily panel. This reads the slip's own files on the data root (`reports/intelligence/bet_slip/`):

- `picks_<sport>_<date>.jsonl`: one record per pick the slip showed, at its shown book price;
- `track_<sport>_<date>.json`: the worker's grid-final results, pregame close (CLV) and live +300 s mark-out;
- `box_<sport>_<date>.json`: the nightly box-score grader's results (props), and its void reasons.

A cell is sport | market | segment | phase. ROI is per unit staked at the shown price, with a per-pick 95% interval
(the same estimator as `bet_slip.summarize`). It also counts the gaps: a shown pick with no book price, a pick still
ungraded more than `OVERDUE_HOURS` after its start, a void (DNP) that the slip's own record keeps as "open", and a
pregame pick first shown after its start. Shadow and paper rules are never shown, so they are left out, as the slip
does.

Read-only. `render(data_root, now)` is the evaluation Owner Watch panel's section; the CLI prints the same as JSON:

    py -3 scripts/evaluation_feeds/bet_slip_cells.py --data-root <root> [--json]

Betting change no.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import html
import json
import math
import os
from typing import Any

OVERDUE_HOURS = 12.0
NOT_SHOWN = ("shadow", "paper")
E = html.escape


def _iso(s: Any) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _dec(price: Any) -> float | None:
    try:
        a = float(price)
    except (TypeError, ValueError):
        return None
    if a >= 100:
        return 1.0 + a / 100.0
    if a <= -100:
        return 1.0 + 100.0 / -a
    return None


def _json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _jsonl(path: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def cell_of(p: dict[str, Any]) -> str:
    seg = str(p.get("segment") or "full").lower()
    seg = "full" if seg in ("game", "full_game", "") else seg
    return "|".join((str(p.get("sport") or "?").lower(), str(p.get("market") or "?").lower(), seg,
                     str(p.get("phase") or "?").lower()))


def collect(slip_dir: str, now: dt.datetime) -> dict[str, Any]:
    """Every shown pick on disk with its outcome and gap flags. A pure function of the files."""
    picks: list[dict[str, Any]] = []
    first_date = None
    for path in sorted(glob.glob(os.path.join(slip_dir, "picks_*_*.jsonl"))):
        name = os.path.basename(path)[len("picks_"):-len(".jsonl")]
        sport, _, day = name.rpartition("_")
        first_date = min(first_date or day, day)
        track = _json(os.path.join(slip_dir, f"track_{sport}_{day}.json")) or {}
        box = _json(os.path.join(slip_dir, f"box_{sport}_{day}.json")) or {}
        for p in _jsonl(path):
            if str(p.get("level") or "").lower() in NOT_SHOWN:
                continue
            pid = str(p.get("pick_id"))
            t, b = track.get(pid) or {}, box.get(pid) or {}
            res = t.get("result") if t.get("result") in ("won", "lost", "push") else b.get("result")
            res = res if res in ("won", "lost", "push") else None
            reason = None if res else (b.get("reason") or None)
            void = bool(reason and "void" in str(reason).lower())
            start = _iso(p.get("commence_time"))
            shown = _iso(p.get("shown_at") or p.get("first_shown_at"))
            picks.append({"cell": cell_of(p), "rule": str(p.get("rule_id")), "date": day, "pick_id": pid,
                          "event": str(p.get("event_id")), "dec": _dec(p.get("price")), "result": res,
                          "void": void, "reason": reason,
                          "overdue": bool(not res and not void and start is not None
                                          and (now - start).total_seconds() > OVERDUE_HOURS * 3600),
                          "late_shown": bool(str(p.get("phase") or "") == "pregame" and start is not None
                                             and shown is not None and shown >= start),
                          "clv": t.get("clv_pct"), "markout": t.get("markout_pct")})
    return {"picks": picks, "first_date": first_date}


def table(picks: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for p in picks:
        groups.setdefault("all" if key == "all" else p[key], []).append(p)
    out = {}
    for k, ps in groups.items():
        pnl: list[float] = []
        events: set[str] = set()
        won = lost = push = 0
        for p in ps:
            if p["result"] and p["dec"] is not None:
                events.add(p["event"])
                if p["result"] == "won":
                    won += 1
                    pnl.append(p["dec"] - 1.0)
                elif p["result"] == "lost":
                    lost += 1
                    pnl.append(-1.0)
                else:
                    push += 1
                    pnl.append(0.0)
        n = len(pnl)
        lo = hi = None
        if n >= 2:
            m = sum(pnl) / n
            se = math.sqrt(sum((x - m) ** 2 for x in pnl) / (n - 1) / n)
            lo, hi = 100 * (m - 1.96 * se), 100 * (m + 1.96 * se)
        clv = [float(p["clv"]) for p in ps if isinstance(p["clv"], (int, float))]
        mo = [float(p["markout"]) for p in ps if isinstance(p["markout"], (int, float))]
        out[k] = {"shown": len(ps), "graded": n, "won": won, "lost": lost, "push": push, "games": len(events),
                  "void": sum(p["void"] for p in ps),
                  "open": sum(1 for p in ps if not p["result"] and not p["void"]),
                  "overdue": sum(p["overdue"] for p in ps), "no_price": sum(p["dec"] is None for p in ps),
                  "late_shown": sum(p["late_shown"] for p in ps),
                  "units": round(sum(pnl), 2), "roi_pct": round(100 * sum(pnl) / n, 1) if n else None,
                  "roi_lo95": round(lo, 1) if lo is not None else None,
                  "roi_hi95": round(hi, 1) if hi is not None else None,
                  "clv_pct": round(sum(clv) / len(clv), 2) if clv else None, "clv_n": len(clv),
                  "markout_pct": round(sum(mo) / len(mo), 2) if mo else None, "markout_n": len(mo)}
    return out


def report(data_root: str, now: dt.datetime) -> dict[str, Any]:
    got = collect(os.path.join(data_root, "reports", "intelligence", "bet_slip"), now)
    picks = got["picks"]
    return {"generated_at": now.isoformat(), "first_date": got["first_date"],
            "all": table(picks, "all").get("all"), "cells": table(picks, "cell"), "rules": table(picks, "rule"),
            "gaps": [{k: p[k] for k in ("pick_id", "cell", "reason")} | {"kind": kind}
                     for p in picks for kind in ("overdue", "void", "late_shown") if p[kind]]
                    + [{"pick_id": p["pick_id"], "cell": p["cell"], "kind": "no_price"} for p in picks
                       if p["dec"] is None]}


def _f(x: Any) -> str:
    return "&ndash;" if x is None else f"{x:+.1f}%"


def render(data_root: str, now: dt.datetime) -> str:
    slip_dir = os.path.join(data_root, "reports", "intelligence", "bet_slip")
    if not os.path.isdir(slip_dir):
        return "<h4>Bet slip record</h4><p class='bad'>no bet_slip directory on the data root</p>"
    got = collect(slip_dir, now)
    picks = got["picks"]
    if not picks:
        return "<h4>Bet slip record</h4><p class='mute'>no shown picks logged yet</p>"
    a = table(picks, "all")["all"]
    gaps = a["overdue"] + a["no_price"]
    head = (f"<h4>Bet slip record: every shown pick at its book price <span class='mute'>since "
            f"{E(str(got['first_date']))}: {a['shown']} shown, {a['graded']} graded ({a['won']}-{a['lost']}-"
            f"{a['push']}) over {a['games']} games, {a['units']:+.2f} u, ROI {_f(a['roi_pct'])} "
            f"[{_f(a['roi_lo95'])}, {_f(a['roi_hi95'])}], CLV {_f(a['clv_pct'])} (n {a['clv_n']}) &middot; "
            f"<span class='{'bad' if gaps else 'ok'}'>gaps: {a['overdue']} ungraded &gt;{OVERDUE_HOURS:.0f} h after "
            f"start, {a['no_price']} without a book price</span>; {a['void']} void (DNP), {a['open']} not yet "
            f"final, {a['late_shown']} pregame shown after start</span></h4>")
    rows = []
    for cell, c in sorted(table(picks, "cell").items(), key=lambda kv: -kv[1]["shown"]):
        bad = "bad" if c["overdue"] or c["no_price"] else ""
        rows.append(f"<tr><td>{E(cell)}</td><td>{c['shown']}</td><td>{c['graded']}</td>"
                    f"<td>{c['won']}-{c['lost']}-{c['push']}</td><td>{c['games']}</td><td>{c['units']:+.2f}</td>"
                    f"<td>{_f(c['roi_pct'])} [{_f(c['roi_lo95'])}, {_f(c['roi_hi95'])}]</td>"
                    f"<td>{_f(c['clv_pct'])}</td><td>{_f(c['markout_pct'])}</td>"
                    f"<td>{c['open']}</td><td>{c['void']}</td><td class='{bad}'>{c['overdue']} / {c['no_price']}</td>"
                    "</tr>")
    return (head + "<table><tr><th>cell (sport | market | segment | phase)</th><th>shown</th><th>graded</th>"
            "<th>W-L-P</th><th>games</th><th>units</th><th>ROI [95%]</th><th>CLV</th><th>mark-out</th>"
            "<th>open</th><th>void</th><th>overdue / no price</th></tr>" + "".join(rows) + "</table>"
            "<p class='mute'>A cell's record is noise until about 30 games; cell_grades decides a cell, not this "
            "table.</p>")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT", "data"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rep = report(a.data_root, dt.datetime.now(dt.timezone.utc))
    if a.json:
        print(json.dumps(rep, indent=1, default=str))
    else:
        print(json.dumps({"all": rep["all"], "gaps": len(rep["gaps"]),
                          "gap_kinds": {k: sum(g["kind"] == k for g in rep["gaps"])
                                        for k in ("overdue", "void", "late_shown", "no_price")}}, default=str))
        for c, v in rep["cells"].items():
            print(c, json.dumps(v))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
