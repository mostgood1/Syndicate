"""Amendment 5, part 1: the 5:00-left floor read split CONF (regular-season conference) / NONCONF (regular, non-conference) / CONFT (conference tournament); postseason excluded and counted.
Descriptive, no pass rule. Same spot and clock-only baseline as ncaab_late_game_floor.py."""
import argparse
import gzip
import json

import ncaab_late_game_floor as f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    a = ap.parse_args()
    key = {}
    for line in gzip.open(a.corpus, "rt"):
        d = json.loads(line)
        if d["phase"] == "regular":
            key[d["game_id"]] = "CONF" if d["conference_game"] else "NONCONF"
        elif d["phase"] == "conf_tournament":
            key[d["game_id"]] = "CONFT"
    rows = [dict(r, k=key[r["id"]]) for r in f.build(a.corpus) if r["id"] in key]
    print("games with a spot:", len(rows), {k: sum(1 for r in rows if r["k"] == k) for k in ("CONF", "NONCONF", "CONFT")}, "(postseason excluded)")
    cuts = (("close (<=5)", lambda r: r["margin"] <= 5), ("close, both in bonus", lambda r: r["margin"] <= 5 and r["fh"] >= 7 and r["fa"] >= 7),
            ("close, not both in bonus", lambda r: r["margin"] <= 5 and not (r["fh"] >= 7 and r["fa"] >= 7)),
            ("margin 6-14", lambda r: 6 <= r["margin"] <= 14), ("margin 20+", lambda r: r["margin"] >= 20), ("all", lambda r: True))
    for name, fn in cuts:
        print(f"-- {name}")
        for k in ("CONF", "NONCONF", "CONFT"):
            print(f.cell(f"  {k}", [r for r in rows if r["k"] == k and fn(r)]))


if __name__ == "__main__":
    main()
