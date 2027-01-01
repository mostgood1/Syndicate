"""Table of the gap alerts ("our number vs the market"): per league and segment, how often the side we leaned on beat the line the alert showed, the line 45 s later,
and how often our number was closer to the final total than the line. Reads `scenario/blowout_alerts_log.jsonl` only (no network). Full games only are graded.

    PYTHONPATH=. python scripts/gap_alert_table.py [--log PATH] [--root DATA_ROOT]
"""
import argparse
import json
import os
from collections import defaultdict
from pathlib import Path


def rows(path):
    alerts, results, l45 = {}, {}, {}
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            e = json.loads(ln)
        except ValueError:
            continue
        k = str(e.get("key") or "")
        if not k.startswith("gap_total"):
            continue
        ev = e.get("event")
        if ev == "alert":
            alerts[k] = e
        elif ev == "result":
            results[k] = e
        elif ev == "gap_line_45":
            l45[k] = e
    return alerts, results, l45


def won(direction, total, line):
    if total == line:
        return None
    return (total < line) if direction == "under" else (total > line)


def table(alerts, results, l45):
    t = defaultdict(lambda: {"fired": 0, "graded": 0, "hit": 0, "push": 0, "hit45": 0, "n45": 0, "closer": 0})
    for k, a in alerts.items():
        key = (a.get("league") or k.split(":")[1], a.get("seg") or "g")
        t[key]["fired"] += 1
        r = results.get(k)
        tot = r.get("final_total") if r else None
        if tot is None or not a.get("line"):
            continue
        d, x = t[key], won(a["direction"], float(tot), float(a["line"]))
        d["graded"] += 1
        if x is None:
            d["push"] += 1
        elif x:
            d["hit"] += 1
        e = l45.get(k)
        if e and e.get("line") is not None:
            y = won(a["direction"], float(tot), float(e["line"]))
            if y is not None:
                d["n45"] += 1; d["hit45"] += int(y)
        if r.get("closer") == "ours":
            d["closer"] += 1
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.environ.get("SYNDICATE_DATA_ROOT", "data"))
    ap.add_argument("--log")
    a = ap.parse_args()
    path = a.log or str(Path(a.root) / "scenario" / "blowout_alerts_log.jsonl")
    al, rs, l45 = rows(path)
    t = table(al, rs, l45)
    print(f"gap alerts logged: {len(al)}; graded: {sum(d['graded'] for d in t.values())}")
    print(f"{'league':8} {'seg':4} {'fired':>5} {'graded':>6} {'hit@alert':>10} {'hit@45s':>9} {'ours closer':>12}")
    for (lg, sg), d in sorted(t.items()):
        g = d["graded"]
        pct = lambda n, m: f"{n}/{m} {100 * n / m:.0f}%" if m else "-"
        print(f"{lg:8} {sg:4} {d['fired']:>5} {g:>6} {pct(d['hit'], g - d['push']):>10} {pct(d['hit45'], d['n45']):>9} {pct(d['closer'], g):>12}")
    print("Half and quarter alerts are not graded (segment scores are not kept). A hit is the leaned side beating the line shown; pushes are left out.")


if __name__ == "__main__":
    main()
