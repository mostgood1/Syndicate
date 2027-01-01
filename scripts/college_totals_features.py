"""Men's college game-total FEATURES as of each game's own morning (pre-registration .syndicate/prereg_2027-01-01_pregame_college_totals_reasons.md).
Builds features 1-7 only; feature 8 (line move) needs the quote log and is the price side's. Reads no line, no final total, no result of the game itself.

    python -I scripts/college_totals_features.py fetch  <workdir>            # ESPN scoreboards (public) -> <workdir>/sb/sb_<date>.json (cached)
    python -I scripts/college_totals_features.py build  <workdir> <out.csv>  # needs <workdir>/pgb_2026.csv, pgb_2027.csv (player_game_box_<season>.csv copies)
    python -I scripts/college_totals_features.py check  <workdir>            # no-look-ahead check, see check()

Definitions (all "as of the morning": only games on an EARLIER Eastern date of the same season count; a team needs >= 5 prior games or the feature is blank):
  pace_team_game  = team possessions (FGA - OREB + TO + 0.475 FTA) * 40 / game minutes (sum of player minutes / 5, so overtime is a longer game)
  f1_pace         = mean over the two teams of their season-to-date mean pace_team_game
  f2_form5/f3_form10 = mean over the two teams of (mean of the last 5 / 10 game totals (points scored + allowed) - season-to-date mean of game totals); the window is
                    the last min(N, games played) games, so a team with 6 games has the same last-10 and season-to-date mean (form = 0 by construction)
  f4_rest         = 1 if either team played on the Eastern date before the game (or the same date), else 0
  f5_travel_miles = away team's home city to the venue city, great-circle miles; neutral-site games blank
  f6_style_gap    = | season pace A - season pace B |
  f7_margin_gap   = | season mean scoring margin A - season mean scoring margin B |
Teams are ESPN team ids. Game date is the ESPN scheduled date in Eastern time."""
import csv, json, math, os, sys, time, urllib.request
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
SPAN = {2026: ("2025-11-03", "2026-03-15"), 2027: ("2026-11-03", "2026-12-31")}
MIN_GAMES = 5


def fetch(work):
    os.makedirs(f"{work}/sb", exist_ok=True)
    for lo, hi in SPAN.values():
        d, end = date.fromisoformat(lo), date.fromisoformat(hi)
        while d <= end:
            fn = f"{work}/sb/sb_{d}.json"
            if not os.path.exists(fn):
                url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d:%Y%m%d}&groups=50&limit=400"
                for _ in range(3):
                    try:
                        raw = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30))
                        break
                    except Exception as e:
                        print("retry", d, e, flush=True); time.sleep(3)
                else:
                    raw = None
                if raw is not None:
                    ev = []
                    for e in raw.get("events", []):
                        c = e["competitions"][0]
                        ev.append({"id": e["id"], "date": e["date"], "neutral": bool(c.get("neutralSite")), "venue": (c.get("venue") or {}).get("address") or {},
                                   "teams": [{"id": t["team"]["id"], "side": t["homeAway"], "name": t["team"].get("displayName")} for t in c["competitors"]]})
                    json.dump(ev, open(fn, "w"))
                time.sleep(0.4)
            d += timedelta(days=1)


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def team_games(work):
    """{(game_id, team_id): row} with pts, opp_pts, poss, minutes, date for every box game."""
    agg = {}
    for season in (2026, 2027):
        fn = f"{work}/pgb_{season}.csv"
        if not os.path.exists(fn):
            continue
        for r in csv.DictReader(open(fn, newline="")):
            if r["dnp"] == "1":
                continue
            k = (r["game_id"], r["team_id"])
            a = agg.setdefault(k, {"game_id": r["game_id"], "team_id": r["team_id"], "opp_id": r["opp_id"], "date": r["date"], "season": int(season), "pts": 0.0, "fga": 0.0, "oreb": 0.0, "tov": 0.0, "fta": 0.0, "min": 0.0})
            a["pts"] += _f(r["pts"]); a["fga"] += _f(r["fga"]); a["oreb"] += _f(r["oreb"]); a["tov"] += _f(r["tov"]); a["fta"] += _f(r["fta"]); a["min"] += _f(r["min"])
    for a in agg.values():
        a["poss"] = a["fga"] - a["oreb"] + a["tov"] + 0.475 * a["fta"]
        a["gmin"] = a["min"] / 5.0
        a["pace"] = a["poss"] * 40.0 / a["gmin"] if a["gmin"] >= 35 else None
    for (g, t), a in agg.items():
        o = agg.get((g, a["opp_id"]))
        a["opp_pts"] = o["pts"] if o else None
    return agg


def schedule(work):
    """{game_id: {date_et, neutral, home, away, venue_city, venue_state, start}} from the cached scoreboards."""
    out = {}
    for fn in sorted(os.listdir(f"{work}/sb")) if os.path.isdir(f"{work}/sb") else []:
        for e in json.load(open(f"{work}/sb/{fn}")):
            st = datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
            side = {t["side"]: t["id"] for t in e["teams"]}
            out[e["id"]] = {"date_et": st.astimezone(ET).date().isoformat(), "neutral": e["neutral"], "home": side.get("home"), "away": side.get("away"),
                            "city": e["venue"].get("city"), "state": e["venue"].get("state"), "start": e["date"]}
    return out


def campus_city(sched):
    """A team's home city = the venue city of its most common non-neutral home game."""
    cnt = defaultdict(lambda: defaultdict(int))
    for g in sched.values():
        if not g["neutral"] and g["home"] and g["city"]:
            cnt[g["home"]][(g["city"], g["state"])] += 1
    return {t: max(c, key=c.get) for t, c in cnt.items()}


def geocode(work):
    """{(city, state abbr): (lat, lon)} from the Census place gazetteer (public), cached in the workdir."""
    fn = f"{work}/gaz.txt"
    if not os.path.exists(fn):
        import io, zipfile
        z = zipfile.ZipFile(io.BytesIO(urllib.request.urlopen("https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2023_Gazetteer/2023_Gaz_place_national.zip", timeout=60).read()))
        open(fn, "wb").write(z.read(z.namelist()[0]))
    out = {}
    for ln in open(fn, encoding="latin-1"):
        p = ln.rstrip("\n").split("\t")
        if len(p) < 12 or p[0] == "USPS":
            continue
        name = p[3].strip()
        for suf in (" city", " town", " village", " CDP", " borough", " municipality", " (balance)"):
            if name.endswith(suf):
                name = name[: -len(suf)]
        try:
            out.setdefault((name.lower(), p[0]), (float(p[10]), float(p[11])))
        except ValueError:
            continue
    for k, v in MANUAL.items():
        out.setdefault(k, v)
    return out


# Cities the Census place file holds under a merged or CDP name (consolidated governments, boroughs, campus towns): city centre, two decimals.
MANUAL = {("south easton", "MA"): (42.03, -71.10), ("amherst", "MA"): (42.37, -72.52), ("university park", "PA"): (40.80, -77.86), ("athens", "GA"): (33.95, -83.36),
          ("nashville", "TN"): (36.16, -86.78), ("boise", "ID"): (43.62, -116.20), ("northridge", "CA"): (34.23, -118.54), ("lexington", "KY"): (38.04, -84.50),
          ("riverdale", "NY"): (40.90, -73.91), ("fairfield", "CT"): (41.14, -73.26), ("bronx", "NY"): (40.84, -73.87), ("piscataway", "NJ"): (40.55, -74.46),
          ("macon", "GA"): (32.84, -83.63), ("indianapolis", "IN"): (39.77, -86.16), ("saint charles", "MO"): (38.78, -90.48), ("chestnut hill", "MA"): (42.33, -71.17),
          ("hamden", "CT"): (41.40, -72.90), ("saint bonaventure", "NY"): (42.08, -78.48), ("saint paul", "MN"): (44.95, -93.09), ("honolulu", "HI"): (21.31, -157.86),
          ("moon township", "PA"): (40.52, -80.21), ("smithfield", "RI"): (41.92, -71.55), ("brooklyn", "NY"): (40.65, -73.95), ("north andover", "MA"): (42.70, -71.13),
          ("maui", "HI"): (20.80, -156.33), ("staten island", "NY"): (40.58, -74.15), ("lorman", "MS"): (31.83, -91.05)}


def miles(a, b):
    (la1, lo1), (la2, lo2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def _mean(x):
    return sum(x) / len(x) if x else None


def build_rows(tg, sched, coords, home_city):
    """One feature row per box game whose two teams are both in the box data. Only rows with an EARLIER date count for a team (as of the morning)."""
    by_team = defaultdict(list)
    for a in tg.values():
        g = sched.get(a["game_id"])
        a["date_et"] = g["date_et"] if g else a["date"]
        by_team[(a["season"], a["team_id"])].append(a)
    for v in by_team.values():
        v.sort(key=lambda a: (a["date_et"], a["game_id"]))
    games = {}
    for a in tg.values():
        games.setdefault(a["game_id"], []).append(a)
    rows = []
    for gid, pair in sorted(games.items(), key=lambda kv: (kv[1][0]["date_et"], kv[0])):
        if len(pair) != 2:
            continue
        d = pair[0]["date_et"]; season = pair[0]["season"]
        info = sched.get(gid) or {}
        st = {}
        for a in pair:
            prior = [x for x in by_team[(season, a["team_id"])] if x["date_et"] < d and x["opp_pts"] is not None]
            n = len(prior)
            tot = [x["pts"] + x["opp_pts"] for x in prior]
            paces = [x["pace"] for x in prior if x["pace"] is not None]
            st[a["team_id"]] = {"n": n, "pace": _mean(paces), "tot_all": _mean(tot), "tot5": _mean(tot[-5:]), "tot10": _mean(tot[-10:]), "margin": _mean([x["pts"] - x["opp_pts"] for x in prior]),
                                "last": prior[-1]["date_et"] if prior else None}
        ids = [a["team_id"] for a in pair]
        s = [st[i] for i in ids]
        ok = all(x["n"] >= MIN_GAMES for x in s)
        def both(fn):
            return fn(s) if ok and all(x["pace"] is not None for x in s) else ""
        r = {"game_id": gid, "date_et": d, "season": season, "home_id": info.get("home", ""), "away_id": info.get("away", ""), "neutral": info.get("neutral", ""),
             "team_a": ids[0], "team_b": ids[1], "n_a": s[0]["n"], "n_b": s[1]["n"]}
        r["f1_pace"] = both(lambda s: round((s[0]["pace"] + s[1]["pace"]) / 2, 4))
        r["f2_form5"] = round(_mean([x["tot5"] - x["tot_all"] for x in s]), 4) if ok else ""
        r["f3_form10"] = round(_mean([x["tot10"] - x["tot_all"] for x in s]), 4) if ok else ""
        days = []
        for x in s:
            if x["last"]:
                days.append((date.fromisoformat(d) - date.fromisoformat(x["last"])).days)
        r["f4_rest"] = (1 if any(k <= 1 for k in days) else 0) if len(days) == 2 else ""
        trav = ""
        if info and not info.get("neutral") and info.get("home") and info.get("away") and info.get("city"):
            ac, vc = home_city.get(info["away"]), (info["city"], info["state"])
            ca, cv = coords.get((ac[0].lower(), ac[1])) if ac else None, coords.get((vc[0].lower(), vc[1]))
            if ca and cv:
                trav = round(miles(ca, cv), 1)
        r["f5_travel_miles"] = trav
        r["f6_style_gap"] = both(lambda s: round(abs(s[0]["pace"] - s[1]["pace"]), 4))
        r["f7_margin_gap"] = round(abs(s[0]["margin"] - s[1]["margin"]), 4) if ok else ""
        rows.append(r)
    return rows


COLS = ["game_id", "date_et", "season", "home_id", "away_id", "neutral", "team_a", "team_b", "n_a", "n_b", "f1_pace", "f2_form5", "f3_form10", "f4_rest", "f5_travel_miles", "f6_style_gap", "f7_margin_gap"]


def build(work, out):
    tg = team_games(work); sched = schedule(work)
    rows = build_rows(tg, sched, geocode(work), campus_city(sched))
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS); w.writeheader(); w.writerows(rows)
    have = lambda k: sum(1 for r in rows if r[k] != "")
    print(f"{len(rows)} games; features present:", {k: have(k) for k in COLS[10:]}, "; in scoreboard:", sum(1 for r in rows if r['home_id']))
    return rows


def check(work, sample=400):
    """NO-LOOK-AHEAD: for sampled games, drop EVERY box row on the game's date or later (and for the opponent/teams, everything after), rebuild, and require the
    game's features to be identical. Also require that no feature's source rows include the game itself or its own date."""
    import random
    tg = team_games(work); sched = schedule(work)
    coords, hc = geocode(work), campus_city(sched)
    full = {r["game_id"]: r for r in build_rows(tg, sched, coords, hc)}
    random.seed(20270101)
    gids = random.sample(sorted(full), min(sample, len(full)))
    bad = 0
    for gid in gids:
        d = full[gid]["date_et"]
        cut = {k: dict(v) for k, v in tg.items() if (sched.get(v["game_id"]) or {"date_et": v["date"]})["date_et"] < d or v["game_id"] == gid}
        for k, v in cut.items():                   # the game itself stays (it is the row being featured) but its RESULT is blanked: features must not read it
            if v["game_id"] == gid:
                v["pts"] = 10 ** 6; v["opp_pts"] = 10 ** 6; v["poss"] = 10 ** 6; v["pace"] = 10 ** 6
        sub = {r["game_id"]: r for r in build_rows(cut, sched, coords, hc)}
        if sub.get(gid) != full[gid]:
            bad += 1
            print("MISMATCH", gid, d, full[gid], sub.get(gid))
    print(f"no-look-ahead check: {len(gids)} games, {bad} mismatches")
    return bad


if __name__ == "__main__":
    cmd, work = sys.argv[1], sys.argv[2]
    if cmd == "fetch":
        fetch(work)
    elif cmd == "build":
        build(work, sys.argv[3])
    elif cmd == "check":
        sys.exit(1 if check(work) else 0)
