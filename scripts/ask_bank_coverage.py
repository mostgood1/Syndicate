"""Run the Ask question bank through the current engines and print coverage by group, plus a ranked gap list. Offline, no network.

  ~/venv/bin/python scripts/ask_bank_coverage.py [--json out.json] [--misses]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.ask_bank import coverage as C  # noqa: E402
from syndicate.features.ask_bank import loader  # noqa: E402

EFFORT_W = {"S": 1, "M": 2, "L": 4}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    ap.add_argument("--misses", action="store_true")
    ap.add_argument("--set", default="dev", choices=["dev", "blind"])
    a = ap.parse_args()
    types = loader.load()
    bad = loader.problems(types)
    if bad:
        print("BANK PROBLEMS:\n" + "\n".join(bad))
        return 2
    out = C.evaluate(types, a.set)
    rows = out["rows"]
    for r in rows:
        r["verdict"] = C.verdict(r)
    byg = defaultdict(lambda: defaultdict(int))
    for r in rows:
        byg[r["group"]][r["verdict"]] += 1
        byg[r["group"]]["types"] += 1
    key = "phrasings" if a.set == "dev" else "blind"
    print(f"set={a.set}: {len(rows)} types, {sum(len(t[key]) for t in types)} phrasings")
    wr = [(r["id"], c, x) for r in rows for c, v in r["ctx"].items() for x in v["wrongs"]]
    runs = sum(v["n"] for r in rows for v in r["ctx"].values())
    und = sum(v["understood"] for r in rows for v in r["ctx"].values())
    print(f"engine runs {runs}, understood {und}, WRONG parses {len(wr)}")
    for i, c, (text, intent) in wr[:40]:
        print(f"  WRONG {i} [{c}] {text!r} -> {intent}")
    print()
    print(f"{'group':16}{'types':>6}{'parsed':>8}{'weak':>6}{'none':>6}{'no engine':>10}")
    tot = defaultdict(int)
    for g, d in byg.items():
        print(f"{g:16}{d['types']:>6}{d['parsed']:>8}{d['weak']:>6}{d['none']:>6}{d['no engine']:>10}")
        for k, v in d.items():
            tot[k] += v
    print(f"{'TOTAL':16}{tot['types']:>6}{tot['parsed']:>8}{tot['weak']:>6}{tot['none']:>6}{tot['no engine']:>10}")
    print("\nGaps ranked (freq x data availability / effort):")
    gaps = [r for r in rows if r["verdict"] != "parsed"]
    gaps.sort(key=lambda r: (-r["freq"] * (1.5 if r["data"] == "have" else 1.0 if r["data"] == "partial" else 0.6) / EFFORT_W[r["effort"]], r["id"]))
    for r in gaps[:40]:
        print(f"  {r['id']:8} f{r['freq']} {r['effort']} data={r['data']:8} {r['verdict']:9} {r['title']}")
    if a.misses:
        for r in rows:
            for c, v in r["ctx"].items():
                for text, intent in v["misses"]:
                    print(f"MISS {r['id']} [{c}] {text!r} -> {intent}")
    if a.json:
        Path(a.json).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
