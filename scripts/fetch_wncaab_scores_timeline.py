#!/usr/bin/env python3
"""Offline: for women's college games listed in a CSV (event_id column), fetch ESPN's public per-game play feed (free, no key) and keep only the score timeline:
one line per game {id, home, away, conf, final_home, final_away, ot, tl: [[elapsed_seconds, home, away], ...]} for every play where the score changes. About 1 request every
0.6 s; resumes (skips ids already in the output). Reads and writes only the files named. Used to build the women's late-game table."""
from __future__ import annotations

import argparse
import csv
import json
import time
import urllib.request
from pathlib import Path

URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/summary?event={}"
QLEN, OTLEN, REG = 600, 300, 4          # --nba switches to 12-minute quarters


def elapsed(period: int, clock: str) -> float | None:
    try:
        m, s = clock.split(":")
        left = int(m) * 60 + float(s)
    except (ValueError, AttributeError):
        return None
    return (period - 1) * QLEN + (QLEN - left) if period <= REG else REG * QLEN + (period - REG - 1) * OTLEN + (OTLEN - left)


def game_line(eid: str, d: dict, meta: dict) -> dict | None:
    pl = d.get("plays") or []
    tl, last = [[0, 0, 0]], (0, 0)
    mx = 1
    for p in pl:
        per = ((p.get("period") or {}).get("number")) or 0
        e = elapsed(per, (p.get("clock") or {}).get("displayValue"))
        if e is None:
            continue
        mx = max(mx, per)
        sc = (int(p.get("homeScore") or 0), int(p.get("awayScore") or 0))
        if sc != last:
            tl.append([e, sc[0], sc[1]])
            last = sc
    if len(tl) < 20:
        return None
    return {"id": eid, "home": meta.get("home"), "away": meta.get("away"), "conf": meta.get("conference_game"), "final_home": last[0], "final_away": last[1], "ot": mx > REG, "tl": tl}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("out")
    ap.add_argument("--every", type=int, default=4, help="take every Nth game")
    ap.add_argument("--max", type=int, default=700)
    ap.add_argument("--nba", action="store_true", help="NBA: 12-minute quarters (the CSV needs an event_id column; ESPN ids)")
    a = ap.parse_args()
    global URL, QLEN
    if a.nba:
        URL = URL.replace("womens-college-basketball", "nba")
        QLEN = 720
    rows = list(csv.DictReader(open(a.csv)))[:: a.every][: a.max]
    out = Path(a.out)
    done = {json.loads(l)["id"] for l in out.read_text().splitlines()} if out.exists() else set()
    with out.open("a") as f:
        for r in rows:
            if r["event_id"] in done:
                continue
            try:
                req = urllib.request.Request(URL.format(r["event_id"]), headers={"Accept-Encoding": "gzip", "User-Agent": "syndicate-offline-research"})
                import gzip
                raw = urllib.request.urlopen(req, timeout=30).read()
                d = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
                g = game_line(r["event_id"], d, r)
                if g:
                    f.write(json.dumps(g, separators=(",", ":")) + "\n")
                    f.flush()
            except Exception as exc:  # noqa: BLE001
                print("skip", r["event_id"], type(exc).__name__, flush=True)
            time.sleep(0.6)


if __name__ == "__main__":
    main()
