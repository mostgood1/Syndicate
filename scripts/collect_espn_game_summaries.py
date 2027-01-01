#!/usr/bin/env python3
"""Save ESPN public game summaries for finished NFL / college football games, and build a drives table and a lines table.

Free public endpoint (site.api.espn.com .../summary?event=<id>), one request a game, 2 s pause, generic user agent,
stops on the first refusal (HTTP 403/429). Raw summaries are kept gzip'd, one file per game; a game already saved is
never fetched again. Off by default: run by hand or from a schedule someone installs.

  collect_espn_game_summaries.py --sport nfl   --season 2026 --out-dir DIR
  collect_espn_game_summaries.py --sport ncaaf --season 2026 --out-dir DIR --games-json games_2026.json [--fbs-only]

Outputs under DIR: raw/<sport>/<season>/<id>.json.gz ; drives_<sport>_<season>.json.gz (same column names as the
fleet's ncaaf_source/historical_truth/drives_<year>.json.gz, plus season/sport) ; lines_<sport>_<season>.csv
(provider, open/close spread, total, moneylines as ESPN shows them AFTER the game: the provider's own close).
"""
import argparse, csv, glob, gzip, json, os, sys, time, urllib.error, urllib.request

BASE = "https://site.api.espn.com/apis/site/v2/sports/football/{lg}/{what}"
LG = {"nfl": "nfl", "ncaaf": "college-football"}
UA = "research-collector/1.0"


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read())


def nfl_game_ids(season):
    ids = []
    for st, weeks in ((2, range(1, 19)), (3, range(1, 6))):
        for wk in weeks:
            try:
                d = get(BASE.format(lg="nfl", what="scoreboard") + "?dates=%d&seasontype=%d&week=%d" % (season, st, wk))
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    raise
                continue
            for ev in d.get("events", []):
                if ev["status"]["type"].get("completed"):
                    ids.append(str(ev["id"]))
            time.sleep(2)
    return sorted(set(ids))


def cfb_game_ids(path, fbs_only):
    g = json.load(open(path))
    return sorted({str(x["id"]) for x in g if x.get("completed") and (not fbs_only or "fbs" in (x.get("homeClassification"), x.get("awayClassification")))})


def _mmss(s):
    try:
        m, sec = str(s).split(":")
        return {"minutes": int(m), "seconds": int(sec)}
    except (ValueError, AttributeError):
        return None


def drives_rows(d, sport, season, gid, confs=None):
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    teams = {}
    for c in comp.get("competitors", []):
        t = c.get("team") or {}
        teams[str(t.get("id"))] = {"name": t.get("location") or t.get("displayName"), "home": c.get("homeAway") == "home"}
    out, prev = [], (0, 0)  # (home, away) score before the drive
    for i, dr in enumerate((d.get("drives") or {}).get("previous", []), 1):
        tid = str((dr.get("team") or {}).get("id"))
        me = teams.get(tid) or {"name": (dr.get("team") or {}).get("displayName"), "home": None}
        opp = next((v for k, v in teams.items() if k != tid), {"name": None})
        plays = dr.get("plays") or []
        last = plays[-1] if plays else {}
        hs, as_ = last.get("homeScore"), last.get("awayScore")
        end = (hs, as_) if hs is not None and as_ is not None else prev
        home = me["home"]

        def own(pair):  # (offense score, defense score)
            return (pair[0], pair[1]) if home else (pair[1], pair[0])

        st, en = dr.get("start") or {}, dr.get("end") or {}
        sy, ey = st.get("yardLine"), en.get("yardLine")
        out.append({
            "id": str(dr.get("id")), "gameId": int(gid), "sport": sport, "season": season,
            "offense": me["name"], "offenseConference": (confs or {}).get(tid), "defense": opp["name"],
            "driveNumber": i, "scoring": bool(dr.get("isScore")),
            "startPeriod": (st.get("period") or {}).get("number"),
            "startYardline": (None if sy is None else (100 - sy if home else sy)),
            "startYardsToGoal": sy, "startTime": _mmss((st.get("clock") or {}).get("displayValue")),
            "endPeriod": (en.get("period") or {}).get("number"),
            "endYardline": (None if ey is None else (100 - ey if home else ey)),
            "endYardsToGoal": ey, "endTime": _mmss((en.get("clock") or {}).get("displayValue")),
            "elapsed": _mmss((dr.get("timeElapsed") or {}).get("displayValue")),
            "plays": dr.get("offensivePlays"), "yards": dr.get("yards"),
            "driveResult": dr.get("shortDisplayResult") or dr.get("result"), "isHomeOffense": home,
            "startOffenseScore": own(prev)[0], "startDefenseScore": own(prev)[1],
            "endOffenseScore": own(end)[0], "endDefenseScore": own(end)[1],
        })
        prev = end
    return out


LINE_COLS = ["game_id", "sport", "season", "provider", "home_team", "away_team", "spread_home_open", "spread_home_close",
             "spread_home_odds_close", "spread_away_odds_close", "total_open", "total_close", "over_odds_close",
             "under_odds_close", "ml_home_open", "ml_home_close", "ml_away_open", "ml_away_close", "rank_home", "rank_away"]


def _line(x):
    try:
        return float(str(x).replace("o", "").replace("u", ""))
    except (TypeError, ValueError):
        return None


def line_rows(d, sport, season, gid):
    comp = ((d.get("header") or {}).get("competitions") or [{}])[0]
    cs = {c.get("homeAway"): c for c in comp.get("competitors", [])}
    name = lambda s: ((cs.get(s) or {}).get("team") or {}).get("location")
    rank = lambda s: ((cs.get(s) or {}).get("rank"))
    rows = []
    for p in d.get("pickcenter") or []:
        ps, tot, ml = p.get("pointSpread") or {}, p.get("total") or {}, p.get("moneyline") or {}
        g = lambda o, *k: __import__("functools").reduce(lambda a, b: (a or {}).get(b), k, o)
        rows.append({"game_id": gid, "sport": sport, "season": season, "provider": (p.get("provider") or {}).get("name"),
                     "home_team": name("home"), "away_team": name("away"),
                     "spread_home_open": _line(g(ps, "home", "open", "line")), "spread_home_close": _line(g(ps, "home", "close", "line")),
                     "spread_home_odds_close": g(ps, "home", "close", "odds"), "spread_away_odds_close": g(ps, "away", "close", "odds"),
                     "total_open": _line(g(tot, "over", "open", "line")), "total_close": _line(g(tot, "over", "close", "line")),
                     "over_odds_close": g(tot, "over", "close", "odds"), "under_odds_close": g(tot, "under", "close", "odds"),
                     "ml_home_open": g(ml, "home", "open", "odds"), "ml_home_close": g(ml, "home", "close", "odds"),
                     "ml_away_open": g(ml, "away", "open", "odds"), "ml_away_close": g(ml, "away", "close", "odds"),
                     "rank_home": rank("home"), "rank_away": rank("away")})
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", choices=list(LG), required=True)
    ap.add_argument("--season", type=int, required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--games-json")
    ap.add_argument("--fbs-only", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--pause", type=float, default=2.0)
    a = ap.parse_args(argv)
    rawdir = os.path.join(a.out_dir, "raw", a.sport, str(a.season))
    os.makedirs(rawdir, exist_ok=True)
    confs = {}
    if a.sport == "ncaaf":
        if not a.games_json:
            sys.exit("ncaaf needs --games-json (the game list)")
        ids = cfb_game_ids(a.games_json, a.fbs_only)
        for x in json.load(open(a.games_json)):
            confs[str(x["homeId"])], confs[str(x["awayId"])] = x.get("homeConference"), x.get("awayConference")
    else:
        ids = nfl_game_ids(a.season)
    todo = [i for i in ids if not os.path.exists(os.path.join(rawdir, i + ".json.gz"))]
    if a.limit:
        todo = todo[: a.limit]
    print("games %d, to fetch %d" % (len(ids), len(todo)), flush=True)
    for n, gid in enumerate(todo, 1):
        try:
            d = get(BASE.format(lg=LG[a.sport], what="summary") + "?event=" + gid)
        except urllib.error.HTTPError as e:
            print("HTTP %s on %s" % (e.code, gid), flush=True)
            if e.code in (403, 429):
                print("refused: stopping", flush=True)
                break
            continue
        except Exception as e:  # noqa: BLE001
            print("error on %s: %r" % (gid, e), flush=True)
            continue
        with gzip.open(os.path.join(rawdir, gid + ".json.gz"), "wt") as f:
            json.dump(d, f)
        if n % 50 == 0:
            print("fetched %d/%d" % (n, len(todo)), flush=True)
        time.sleep(a.pause)
    drives, lines = [], []
    for p in sorted(glob.glob(os.path.join(rawdir, "*.json.gz"))):
        gid = os.path.basename(p)[:-8]
        d = json.load(gzip.open(p, "rt"))
        drives += drives_rows(d, a.sport, a.season, gid, confs)
        lines += line_rows(d, a.sport, a.season, gid)
    with gzip.open(os.path.join(a.out_dir, "drives_%s_%d.json.gz" % (a.sport, a.season)), "wt") as f:
        json.dump(drives, f)
    with open(os.path.join(a.out_dir, "lines_%s_%d.csv" % (a.sport, a.season)), "w", newline="") as f:
        w = csv.DictWriter(f, LINE_COLS)
        w.writeheader()
        w.writerows(lines)
    print("drives %d lines %d" % (len(drives), len(lines)), flush=True)


if __name__ == "__main__":
    main()
