#!/usr/bin/env python3
"""Past college football lines from ESPN's public core API: every provider ESPN lists for a game, raw kept.

One request per game (.../events/<id>/competitions/<id>/odds), 2 s pause, generic user agent, stops on HTTP 403/429,
never refetches a saved game. Game ids come from a CFBD-style games json (fleet historical_truth/games_<year>.json.gz
unzipped) or, for seasons the fleet lacks, from ESPN's scoreboard (--from-scoreboard). Off by default; run by hand.
Output: raw/<season>/<id>.json.gz and lines_core_ncaaf_<season>.csv with provider, spread (home line as ESPN gives it),
total, moneylines, and the provider's own open/close blocks as compact json. fetched_at says when WE read it.
"""
import argparse, csv, glob, gzip, json, os, sys, time, urllib.error, urllib.request
from datetime import datetime, timezone

ODDS = "https://sports.core.api.espn.com/v2/sports/football/leagues/{lg}/events/{i}/competitions/{i}/odds"
SB = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates={s}&seasontype={t}&week={w}&groups=80&limit=300"
COLS = ["game_id", "season", "provider", "provider_id", "details", "spread_home", "over_under", "over_odds", "under_odds",
        "ml_home", "ml_away", "spread_odds_home", "spread_odds_away", "open_json", "close_json", "fetched_at"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "research-collector/1.0"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def scoreboard_ids(season):
    out = {}
    for t, weeks in ((2, range(1, 16)), (3, range(1, 2))):
        for w in weeks:
            try:
                d = get(SB.format(s=season, t=t, w=w))
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    raise
                continue
            for ev in d.get("events", []):
                if ev["status"]["type"].get("completed"):
                    out[str(ev["id"])] = ev.get("date")
            time.sleep(2)
    return sorted(out)


def rows_for(d, season, gid, fetched):
    rows = []
    for it in d.get("items") or []:
        h, a = it.get("homeTeamOdds") or {}, it.get("awayTeamOdds") or {}
        rows.append({"game_id": gid, "season": season, "provider": (it.get("provider") or {}).get("name"),
                     "provider_id": (it.get("provider") or {}).get("id"), "details": it.get("details"),
                     "spread_home": it.get("spread"), "over_under": it.get("overUnder"), "over_odds": it.get("overOdds"),
                     "under_odds": it.get("underOdds"), "ml_home": h.get("moneyLine"), "ml_away": a.get("moneyLine"),
                     "spread_odds_home": h.get("spreadOdds"), "spread_odds_away": a.get("spreadOdds"),
                     "open_json": json.dumps(it.get("open"), separators=(",", ":")) if it.get("open") else "",
                     "close_json": json.dumps(it.get("close"), separators=(",", ":")) if it.get("close") else "",
                     "fetched_at": fetched})
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--games-json")
    ap.add_argument("--from-scoreboard", action="store_true")
    ap.add_argument("--league", default="college-football", choices=["college-football", "nfl"])
    ap.add_argument("--ids-from-dir", help="a folder of <gameId>.json.gz files (e.g. raw/nfl/2024): use those ids")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--pause", type=float, default=2.0)
    a = ap.parse_args()
    if a.ids_from_dir:
        ids = sorted(os.path.basename(p)[:-8] for p in glob.glob(os.path.join(a.ids_from_dir, "*.json.gz")))
    elif a.games_json:
        ids = sorted({str(x["id"]) for x in json.load(open(a.games_json)) if x.get("completed") and "fbs" in (x.get("homeClassification"), x.get("awayClassification"))})
    elif a.from_scoreboard:
        ids = scoreboard_ids(a.season)
    else:
        sys.exit("give --games-json or --from-scoreboard")
    raw = os.path.join(a.out_dir, "raw", str(a.season))
    os.makedirs(raw, exist_ok=True)
    todo = [i for i in ids if not os.path.exists(os.path.join(raw, i + ".json.gz"))]
    if a.limit:
        todo = todo[: a.limit]
    print("games %d to fetch %d" % (len(ids), len(todo)), flush=True)
    for n, gid in enumerate(todo, 1):
        try:
            d = get(ODDS.format(lg=a.league, i=gid))
        except urllib.error.HTTPError as e:
            print("HTTP %s on %s" % (e.code, gid), flush=True)
            if e.code in (403, 429):
                print("refused: stopping", flush=True)
                break
            if e.code == 404:  # no odds page: remember as empty so it is not asked again
                d = {"items": [], "note": "404"}
            else:
                continue
        except Exception as e:  # noqa: BLE001
            print("error on %s: %r" % (gid, e), flush=True)
            continue
        d["_fetched_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with gzip.open(os.path.join(raw, gid + ".json.gz"), "wt") as f:
            json.dump(d, f)
        if n % 100 == 0:
            print("fetched %d/%d" % (n, len(todo)), flush=True)
        time.sleep(a.pause)
    with open(os.path.join(a.out_dir, "lines_core_%s_%d.csv" % ("nfl" if a.league == "nfl" else "ncaaf", a.season)), "w", newline="") as f:
        w = csv.DictWriter(f, COLS)
        w.writeheader()
        for p in sorted(glob.glob(os.path.join(raw, "*.json.gz"))):
            d = json.load(gzip.open(p, "rt"))
            w.writerows(rows_for(d, a.season, os.path.basename(p)[:-8], d.get("_fetched_at")))
    print("done", flush=True)


if __name__ == "__main__":
    main()
