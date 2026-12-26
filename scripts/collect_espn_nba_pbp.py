"""One-off research collector: ESPN public NBA scoreboard + summary play-by-play for finished games in a date range, compact JSONL.gz, resumable, rate-limited.
Writes ONLY to --out (use a scratch folder, never the live data root). Idle-priority friendly (`nice -n 19`).
  python scripts/collect_espn_nba_pbp.py --start 2026-10-20 --end 2026-12-25 --out /path/scratch/nba_pbp.jsonl.gz --rate 2"""
from __future__ import annotations

import argparse
import gzip
import json
import time
import urllib.request
from datetime import date, timedelta

SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}"
SUM = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={e}"


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "syndicate-research/1"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            time.sleep(2 * (i + 1))
    return None


def secs(display):
    try:
        m, s = display.split(":")
        return float(m) * 60 + float(s)
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--rate", type=float, default=2.0)
    a = ap.parse_args()
    done = set()
    try:
        for line in gzip.open(a.out, "rt"):
            done.add(json.loads(line)["game_id"])
    except FileNotFoundError:
        pass
    gap = 1.0 / a.rate
    d0, d1 = date.fromisoformat(a.start), date.fromisoformat(a.end)
    n = 0
    with gzip.open(a.out, "at") as out:
        d = d0
        while d <= d1:
            sb = get(SB.format(d=d.strftime("%Y%m%d")))
            time.sleep(gap)
            for ev in (sb or {}).get("events", []):
                eid = ev["id"]
                if eid in done or ev["status"]["type"]["name"] != "STATUS_FINAL":
                    continue
                s = get(SUM.format(e=eid))
                time.sleep(gap)
                if not s:
                    continue
                comp = s["header"]["competitions"][0]["competitors"]
                tm = {c["homeAway"]: {"id": c["team"]["id"], "name": c["team"]["displayName"], "score": int(c.get("score") or 0)} for c in comp}
                plays = [[p["period"]["number"], secs(p["clock"]["displayValue"]), p.get("homeScore"), p.get("awayScore"), p["type"]["text"], (p.get("team") or {}).get("id"),
                          1 if p.get("scoringPlay") else 0, p.get("wallclock")] for p in s.get("plays", []) if p.get("clock")]
                out.write(json.dumps({"game_id": eid, "date": d.isoformat(), "home": tm["home"], "away": tm["away"], "plays": plays}, separators=(",", ":")) + "\n")
                out.flush()
                done.add(eid)
                n += 1
            d += timedelta(days=1)
    print("games written", n)


if __name__ == "__main__":
    main()
