#!/usr/bin/env python3
"""College basketball box scores (men's or women's, Division I) from ESPN's public summaries, compact: one row per
player per game with starter flag, did-not-play flag and minutes. Feeds the absent-starter table.

Date by date: scoreboard (1 request a day) then summary (1 request a finished game), 2 s pause, generic user agent,
stops on HTTP 403/429, never refetches a saved game. Appends to OUT/cbb_box_<sport>.csv. Off by default; run by hand.
  collect_cbb_boxscores.py --sport mens --start 2026-11-02 --end 2026-12-31 --out-dir DIR
"""
import argparse, csv, json, os, sys, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta, timezone

LG = {"mens": "mens-college-basketball", "womens": "womens-college-basketball"}
B = "https://site.api.espn.com/apis/site/v2/sports/basketball/{lg}/{what}"
COLS = ["game_id", "game_start_utc", "sport", "team_id", "team", "opp_team_id", "home_away", "player_id", "player",
        "position", "starter", "did_not_play", "minutes", "points", "fetched_at"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-collector/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def rows_for(d, sport, fetched):
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    ha = {str((c.get("team") or {}).get("id")): c.get("homeAway") for c in comp.get("competitors", [])}
    ids = list(ha)
    out = []
    for t in (d.get("boxscore") or {}).get("players", []):
        tid = str((t.get("team") or {}).get("id"))
        opp = next((i for i in ids if i != tid), "")
        for st in t.get("statistics", []):
            keys = st.get("keys") or []
            for a in st.get("athletes", []):
                ath = a.get("athlete") or {}
                s = dict(zip(keys, a.get("stats") or []))
                out.append({"game_id": d["header"]["id"], "game_start_utc": comp.get("date"), "sport": sport, "team_id": tid,
                            "team": (t.get("team") or {}).get("displayName"), "opp_team_id": opp, "home_away": ha.get(tid),
                            "player_id": ath.get("id"), "player": ath.get("displayName"),
                            "position": (ath.get("position") or {}).get("abbreviation"), "starter": int(bool(a.get("starter"))),
                            "did_not_play": int(bool(a.get("didNotPlay"))), "minutes": s.get("minutes"),
                            "points": s.get("points"), "fetched_at": fetched})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", choices=list(LG), required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--pause", type=float, default=2.0)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    path = os.path.join(a.out_dir, "cbb_box_%s.csv" % a.sport)
    done = set()
    if os.path.exists(path):
        with open(path, newline="") as f:
            done = {r["game_id"] for r in csv.DictReader(f)}
    new_file = not os.path.exists(path)
    out = open(path, "a", newline="")
    w = csv.DictWriter(out, COLS)
    if new_file:
        w.writeheader()
    day, end, n = date.fromisoformat(a.start), date.fromisoformat(a.end), 0
    while day <= end:
        try:
            sb = get(B.format(lg=LG[a.sport], what="scoreboard") + "?dates=%s&groups=50&limit=400" % day.strftime("%Y%m%d"))
        except urllib.error.HTTPError as e:
            print("HTTP", e.code, "scoreboard", day, flush=True)
            if e.code in (403, 429):
                sys.exit(1)
            day += timedelta(days=1)
            continue
        time.sleep(a.pause)
        for ev in sb.get("events", []):
            gid = str(ev["id"])
            if gid in done or not ev["status"]["type"].get("completed"):
                continue
            try:
                d = get(B.format(lg=LG[a.sport], what="summary") + "?event=" + gid)
            except urllib.error.HTTPError as e:
                print("HTTP", e.code, gid, flush=True)
                if e.code in (403, 429):
                    out.close()
                    sys.exit(1)
                time.sleep(a.pause)
                continue
            except Exception as e:  # noqa: BLE001
                print("error", gid, repr(e), flush=True)
                continue
            w.writerows(rows_for(d, a.sport, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
            out.flush()
            done.add(gid)
            n += 1
            time.sleep(a.pause)
        print("day", day, "games so far", n, flush=True)
        day += timedelta(days=1)
    out.close()


if __name__ == "__main__":
    main()
