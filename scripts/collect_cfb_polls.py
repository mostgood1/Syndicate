#!/usr/bin/env python3
"""Weekly college football AP and Coaches polls from ESPN's public core API, one row per ranked team.

Each poll carries its own release date (poll_date) so a game can be joined to the latest poll released BEFORE kickoff.
One request per poll-week, 2 s pause, generic user agent, stops on HTTP 403/429. Off by default; run by hand.
  collect_cfb_polls.py --seasons 2021-2026 --out polls_ncaaf.csv
"""
import argparse, csv, json, re, sys, time, urllib.error, urllib.request

URL = "https://sports.core.api.espn.com/v2/sports/football/leagues/college-football/seasons/{s}/types/{t}/weeks/{w}/rankings/{p}"
POLLS = {1: "AP", 2: "Coaches"}
COLS = ["season", "seasontype", "week", "poll", "poll_date", "rank", "team_id", "points", "first_place_votes", "previous", "trend", "record"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-collector/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def rows_for(d, season, st, wk, poll):
    out = []
    for r in d.get("ranks") or []:
        m = re.search(r"/teams/(\d+)", (r.get("team") or {}).get("$ref", ""))
        out.append({"season": season, "seasontype": st, "week": wk, "poll": poll, "poll_date": d.get("date"),
                    "rank": r.get("current"), "team_id": m.group(1) if m else None, "points": r.get("points"),
                    "first_place_votes": r.get("firstPlaceVotes"), "previous": r.get("previous"), "trend": r.get("trend"),
                    "record": (r.get("record") or {}).get("summary")})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seasons", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pause", type=float, default=2.0)
    a = ap.parse_args()
    lo, _, hi = a.seasons.partition("-")
    rows = []
    for s in range(int(lo), int(hi or lo) + 1):
        for st, weeks in ((2, range(1, 18)), (3, range(1, 3))):
            for wk in weeks:
                for pid, pname in POLLS.items():
                    try:
                        d = get(URL.format(s=s, t=st, w=wk, p=pid))
                        rows += rows_for(d, s, st, wk, pname)
                    except urllib.error.HTTPError as e:
                        if e.code in (403, 429):
                            print("refused: stopping", flush=True)
                            sys.exit(1)
                    except Exception as e:  # noqa: BLE001
                        print("error", s, st, wk, pname, repr(e), flush=True)
                    time.sleep(a.pause)
        print("season", s, "rows so far", len(rows), flush=True)
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
