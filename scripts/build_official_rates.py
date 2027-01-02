#!/usr/bin/env python3
"""Crew whistle and pace rates from EARLIER games only, per game (no hindsight).

Input is a per-game table with `officials` (names joined with |) and numeric metric columns. For every game and every
metric: each official's average over the games he or she worked BEFORE this game (needs --min-n such games), minus the
league average over all earlier games; the crew feature is the mean of those gaps over the crew members that qualify.
Output columns per metric m: crew_<m>_vs_league (blank if nobody qualifies) plus crew_n_min (smallest prior-game count
among the qualifying crew). The crew itself is knowable before the game only where the league publishes it (NBA about
9:00 ET game day; NFL in the days before); see knowable_when in the output.

  build_official_rates.py --games officials_games_nba.csv --sport nba --out official_rates_nba.csv
  build_official_rates.py --nfl-pack ~/nfl_history_pack --out official_rates_nfl.csv
"""
import argparse, collections, csv, gzip, glob, os

METRICS = {"nba": ["fouls_total", "fta_total", "poss_est", "points_total"], "mens": ["fouls_total", "fta_total", "poss_est", "points_total"],
           "womens": ["fouls_total", "fta_total", "poss_est", "points_total"], "nfl": ["penalties", "penalty_yards", "points_total", "plays"]}
KNOWABLE = {"nba": "assigned_about_9am_ET_game_day", "mens": "not_reliably_published", "womens": "not_reliably_published",
            "nfl": "assigned_days_before"}


def f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def basketball_games(path):
    out = []
    for r in csv.DictReader(open(path, newline="")):
        hs, as_ = f(r["home_score"]), f(r["away_score"])
        fh, fa = f(r["fouls_home"]), f(r["fouls_away"])
        th, ta = f(r["fta_home"]), f(r["fta_away"])
        r["points_total"] = None if hs is None or as_ is None else hs + as_
        r["fouls_total"] = None if fh is None or fa is None else fh + fa
        r["fta_total"] = None if th is None or ta is None else th + ta
        out.append(r)
    return out


def nfl_games(pack):
    off = collections.defaultdict(list)
    with gzip.open(os.path.join(pack, "officials", "officials.csv.gz"), "rt", newline="") as fh:
        for r in csv.DictReader(fh):
            off[r["game_id"]].append(r["official_name"])
    games = {}
    for p in sorted(glob.glob(os.path.join(pack, "pbp", "play_by_play_*.csv.gz"))):
        with gzip.open(p, "rt", newline="") as fh:
            for r in csv.DictReader(fh):
                gid = r["game_id"]
                g = games.setdefault(gid, {"game_id": gid, "game_start_utc": r["game_date"], "sport": "nfl", "penalties": 0, "penalty_yards": 0.0,
                                           "points_total": 0.0, "plays": 0, "home": r["home_team"], "away": r["away_team"]})
                if r.get("play_deleted") == "1":
                    continue
                if r.get("penalty") == "1":
                    g["penalties"] += 1
                    g["penalty_yards"] += abs(f(r.get("penalty_yards")) or 0)
                if r.get("play_type") in ("pass", "run"):
                    g["plays"] += 1
                hs, as_ = f(r.get("total_home_score")), f(r.get("total_away_score"))
                if hs is not None and as_ is not None:
                    g["points_total"] = max(g["points_total"], hs + as_)
    out = []
    for gid, g in games.items():
        g["officials"] = "|".join(off.get(gid, []))
        out.append(g)
    return out


def rates(games, sport, min_n):
    mets = METRICS[sport]
    games = sorted(games, key=lambda g: (g["game_start_utc"], g["game_id"]))
    lg_sum, lg_n = collections.defaultdict(float), collections.defaultdict(int)
    o_sum = collections.defaultdict(lambda: collections.defaultdict(float))
    o_n = collections.defaultdict(lambda: collections.defaultdict(int))
    out = []
    day = None
    pending = []
    for g in games:
        crew = [o for o in (g.get("officials") or "").split("|") if o]
        row = {"game_id": g["game_id"], "game_start_utc": g["game_start_utc"], "sport": sport, "crew": "|".join(crew),
               "knowable_when": KNOWABLE[sport]}
        qn = []
        for m in mets:
            gaps = []
            for o in crew:
                n = o_n[o][m]
                if n >= min_n and lg_n[m]:
                    gaps.append(o_sum[o][m] / n - lg_sum[m] / lg_n[m])
                    qn.append(n)
            row["crew_%s_vs_league" % m] = round(sum(gaps) / len(gaps), 3) if gaps else ""
        row["crew_n_min"] = min(qn) if qn else 0
        out.append(row)
        for m in mets:  # only NOW does this game count, for games after it
            v = f(g.get(m))
            if v is None:
                continue
            lg_sum[m] += v
            lg_n[m] += 1
            for o in crew:
                o_sum[o][m] += v
                o_n[o][m] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games")
    ap.add_argument("--sport", choices=list(METRICS))
    ap.add_argument("--nfl-pack")
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-n", type=int, default=10)
    a = ap.parse_args()
    if a.nfl_pack:
        sport, games = "nfl", nfl_games(os.path.expanduser(a.nfl_pack))
    else:
        sport, games = a.sport, basketball_games(a.games)
    rows = rates(games, sport, a.min_n)
    cols = ["game_id", "game_start_utc", "sport", "crew", "knowable_when"] + ["crew_%s_vs_league" % m for m in METRICS[sport]] + ["crew_n_min"]
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, cols)
        w.writeheader()
        w.writerows(rows)
    print(sport, "games", len(rows), "with crew features", sum(1 for r in rows if r[cols[5]] != ""))


if __name__ == "__main__":
    main()
