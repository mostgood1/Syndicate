#!/usr/bin/env python3
"""Pass 1 for the in-play test: (a) keep the IN-PLAY prop rows (captured at or after tip) from the fleet's change-only quote log, one day at a time over read-only ssh;
(b) cache ESPN play-by-play (with wallclock) and starters for every game of the window. Both go under ~/nba_universe_legs/inplay/. Free public data, 1 request/second.

    ulimit -v 3000000; python scripts/nba_inplay_pull.py quotes 2026-10-25 2026-12-24
    python scripts/nba_inplay_pull.py plays 2026-10-25 2026-12-24
"""
import csv, gzip, json, os, subprocess, sys, time, urllib.request
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(__file__))
import nba_leg_model as m  # noqa: E402

OUT = os.path.expanduser("~/nba_universe_legs/inplay")
QLOG = "/home/mostgood/syndicate-prod/data/nba_source/tracking/book_quotes/{d}.jsonl.gz"
MK = ("player_points", "player_rebounds", "player_assists")


def days(a, b):
    d = date.fromisoformat(a)
    while d <= date.fromisoformat(b):
        yield d.isoformat(); d += timedelta(days=1)


def quotes(a, b):
    os.makedirs(OUT, exist_ok=True)
    for day in days(a, b):
        path = f"{OUT}/quotes_{day}.csv"
        if os.path.exists(path):
            continue
        pr = subprocess.Popen(["ssh", "syndicate-ro", f"zcat {QLOG.format(d=day)}"], stdout=subprocess.PIPE, text=True, bufsize=1 << 20)
        n = tot = 0
        with open(path + ".tmp", "w", newline="") as f:
            w = csv.writer(f); w.writerow(["captured_at", "book_updated_at", "book", "market", "player", "line", "side", "price", "commence_time", "event_id", "home", "away"])
            for line in pr.stdout:
                if '"kind":"prop"' not in line:
                    continue
                tot += 1
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if r.get("market") in MK and r.get("segment") == "full" and r["captured_at"] >= r["commence_time"].replace("Z", "+00:00") and r.get("line") == r.get("line"):
                    w.writerow([r["captured_at"], r.get("book_updated_at"), r["bookmaker"], r["market"], r["player_name"], r["line"], r["selection"], r["price"], r["commence_time"], r["event_id"], r["home_team"], r["away_team"]]); n += 1
        pr.wait(); os.replace(path + ".tmp", path)
        print(day, "prop rows", tot, "in-play kept", n, flush=True)


def get(u):
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research-client/1.0"}), timeout=30))


def plays(a, b):
    os.makedirs(OUT + "/plays", exist_ok=True)
    for day in days(a, b):
        try:
            sb = get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=" + day.replace("-", ""))
        except Exception as exc:
            print(day, "scoreboard failed", exc); continue
        time.sleep(1)
        for e in sb.get("events", []):
            f = f"{OUT}/plays/{e['id']}.json.gz"
            if os.path.exists(f) or e["status"]["type"]["state"] != "post":
                continue
            s = get("https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=" + e["id"])
            starters = {}
            for t in (s.get("boxscore") or {}).get("players") or []:
                for a_ in (t["statistics"][0].get("athletes") or []):
                    if a_.get("starter"):
                        starters.setdefault(t["team"]["id"], []).append({"id": a_["athlete"]["id"], "name": a_["athlete"]["displayName"]})
            comp = e["competitions"][0]
            keep = [{"id": p["id"], "type": (p.get("type") or {}).get("text"), "text": p.get("text"), "period": p["period"]["number"], "clock": p["clock"]["displayValue"], "team": (p.get("team") or {}).get("id"),
                     "wallclock": p.get("wallclock"), "ath": [(x.get("athlete") or {}).get("id") for x in p.get("participants") or []], "away": p.get("awayScore"), "home": p.get("homeScore")} for p in s.get("plays") or []]
            doc = {"id": e["id"], "date": day, "tip": e["date"], "teams": {c["homeAway"]: {"id": c["team"]["id"], "name": c["team"]["displayName"]} for c in comp["competitors"]}, "starters": starters, "plays": keep}
            with gzip.open(f, "wt") as fh:
                json.dump(doc, fh)
            time.sleep(1)
        print(day, "games", len(sb.get("events", [])), flush=True)


if __name__ == "__main__":
    {"quotes": quotes, "plays": plays}[sys.argv[1]](sys.argv[2], sys.argv[3])
