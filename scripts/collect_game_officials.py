#!/usr/bin/env python3
"""Who worked each finished game, plus the game's whistle and pace numbers, from ESPN's public summaries.

One row per game: officials (names joined with |, in ESPN's order), final score, fouls, free-throw attempts, field-goal
attempts, offensive rebounds, turnovers per side, technicals, estimated possessions. Sports: nba (game ids from the 30
team schedules for the given seasons), mens / womens (college basketball, game ids from the daily scoreboard).
One request a game, --pause seconds between (default 3), generic user agent, stops on HTTP 403/429, never refetches a
saved game. Off by default; run by hand.
  collect_game_officials.py --sport nba --seasons 2025,2026,2027 --out-dir DIR      (ESPN season = year the season ENDS)
  collect_game_officials.py --sport mens --start 2026-11-02 --end 2027-01-01 --out-dir DIR
NOTE: ESPN does not say WHEN a crew was published; the knowable-before-tip flag is a property of the sport (NBA posts
about 9:00 ET game day; college crews are not published reliably). Use scripts/collect_nba_referee_assignments.py to
capture the publish time going forward.
"""
import argparse, csv, json, os, sys, time, urllib.error, urllib.request
from datetime import date, datetime, timedelta, timezone

LG = {"nba": "nba", "mens": "mens-college-basketball", "womens": "womens-college-basketball"}
B = "https://site.api.espn.com/apis/site/v2/sports/basketball/{lg}/{what}"
COLS = ["game_id", "game_start_utc", "sport", "season_label", "home_id", "away_id", "home_score", "away_score", "fouls_home",
        "fouls_away", "fta_home", "fta_away", "fga_home", "fga_away", "oreb_home", "oreb_away", "to_home", "to_away",
        "technicals", "poss_est", "officials", "fetched_at"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-collector/1.0", "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=40) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            import gzip
            raw = gzip.decompress(raw)
        return json.loads(raw)


def _num(s, part=None):
    try:
        s = str(s)
        return float(s.split("-")[part] if part is not None else s)
    except (ValueError, IndexError):
        return None


def row_for(d, sport, fetched):
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    side = {c.get("homeAway"): c for c in comp.get("competitors", [])}
    stats = {}
    for t in (d.get("boxscore") or {}).get("teams", []):
        m = {s.get("name"): s.get("displayValue") for s in t.get("statistics", [])}
        stats[t.get("homeAway")] = m
    h, a = stats.get("home", {}), stats.get("away", {})
    if not h or not a:
        return None
    g = lambda m, k, p=None: _num(m.get(k), p)
    fga_h, fga_a = g(h, "fieldGoalsMade-fieldGoalsAttempted", 1), g(a, "fieldGoalsMade-fieldGoalsAttempted", 1)
    fta_h, fta_a = g(h, "freeThrowsMade-freeThrowsAttempted", 1), g(a, "freeThrowsMade-freeThrowsAttempted", 1)
    or_h, or_a, to_h, to_a = g(h, "offensiveRebounds"), g(a, "offensiveRebounds"), g(h, "totalTurnovers"), g(a, "totalTurnovers")
    try:
        poss = round(((fga_h - or_h + to_h + 0.44 * fta_h) + (fga_a - or_a + to_a + 0.44 * fta_a)) / 2, 1)
    except TypeError:
        poss = None
    offs = "|".join(o.get("fullName") or o.get("displayName") or "" for o in ((d.get("gameInfo") or {}).get("officials") or []))
    return {"game_id": (d.get("header") or {}).get("id"), "game_start_utc": comp.get("date"), "sport": sport,
            "season_label": ((d.get("header") or {}).get("season") or {}).get("year"),
            "home_id": ((side.get("home") or {}).get("team") or {}).get("id"), "away_id": ((side.get("away") or {}).get("team") or {}).get("id"),
            "home_score": (side.get("home") or {}).get("score"), "away_score": (side.get("away") or {}).get("score"),
            "fouls_home": g(h, "fouls"), "fouls_away": g(a, "fouls"), "fta_home": fta_h, "fta_away": fta_a, "fga_home": fga_h,
            "fga_away": fga_a, "oreb_home": or_h, "oreb_away": or_a, "to_home": to_h, "to_away": to_a,
            "technicals": (g(h, "technicalFouls") or 0) + (g(a, "technicalFouls") or 0), "poss_est": poss, "officials": offs,
            "fetched_at": fetched}


def nba_ids(seasons):
    teams = [str(t["team"]["id"]) for t in get(B.format(lg="nba", what="teams"))["sports"][0]["leagues"][0]["teams"]]
    out = {}
    for s in seasons:
        for st in (2, 3):
            for tid in teams:
                try:
                    d = get(B.format(lg="nba", what="teams/%s/schedule" % tid) + "?season=%s&seasontype=%d" % (s, st))
                except urllib.error.HTTPError as e:
                    if e.code in (403, 429):
                        raise
                    continue
                for ev in d.get("events", []):
                    if ((ev.get("competitions") or [{}])[0].get("status") or {}).get("type", {}).get("completed"):
                        out[str(ev["id"])] = ev.get("date")
                time.sleep(1)
    return sorted(out, key=lambda i: out[i])


def cbb_ids(lg, start, end):
    out, day = [], start
    while day <= end:
        try:
            sb = get(B.format(lg=lg, what="scoreboard") + "?dates=%s&groups=50&limit=400" % day.strftime("%Y%m%d"))
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):
                raise
            sb = {}
        out += [str(ev["id"]) for ev in sb.get("events", []) if ev["status"]["type"].get("completed")]
        day += timedelta(days=1)
        time.sleep(2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", choices=list(LG), required=True)
    ap.add_argument("--seasons")
    ap.add_argument("--start")
    ap.add_argument("--end")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--pause", type=float, default=3.0)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    path = os.path.join(a.out_dir, "officials_games_%s.csv" % a.sport)
    done = set()
    if os.path.exists(path):
        done = {r["game_id"] for r in csv.DictReader(open(path, newline=""))}
    ids = nba_ids(a.seasons.split(",")) if a.sport == "nba" else cbb_ids(LG[a.sport], date.fromisoformat(a.start), date.fromisoformat(a.end))
    todo = [i for i in ids if i not in done]
    print("games %d to fetch %d" % (len(ids), len(todo)), flush=True)
    new = not os.path.exists(path)
    out = open(path, "a", newline="")
    w = csv.DictWriter(out, COLS)
    if new:
        w.writeheader()
    for n, gid in enumerate(todo, 1):
        try:
            d = get(B.format(lg=LG[a.sport], what="summary") + "?event=" + gid)
        except urllib.error.HTTPError as e:
            print("HTTP", e.code, gid, flush=True)
            if e.code in (403, 429):
                break
            continue
        except Exception as e:  # noqa: BLE001
            print("error", gid, repr(e), flush=True)
            continue
        r = row_for(d, a.sport, datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
        if r:
            w.writerow(r)
            out.flush()
        if n % 100 == 0:
            print("fetched %d/%d" % (n, len(todo)), flush=True)
        time.sleep(a.pause)
    out.close()


if __name__ == "__main__":
    main()
